import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from englishscript import EnglishError
from englishscript.__main__ import main
from englishscript._merge_check import Tree, check_merge, combine_text, format_merge
from englishscript.compiler import prove_source
from englishscript.describe import compute_ast_sha256

FIXTURES = Path(__file__).parent / "fixtures" / "merge"
FEES = '''To work out the first fee (number) of a size (number):
  The answer is the size.

To work out the last fee (number) of a size (number):
  The answer is the size.
'''
ONE = '''To work out the fee (number) of a size (number):
  This value works only when the size is at least 0.
  By the end, the answer is at least 0.
  Let the start be the size.
  Let the middle be the start.
  Let the last be the middle.
  The answer is the last.
'''
SHOP = '''A purchase has a price (USD) and a discount (percent).
A purchase can be loyal.
A purchase's discount is never more than 40%.
There is a purchase called Lamp whose price is $100 and whose discount is 0%.

Whenever a purchase becomes loyal:
  Stop.

To celebrate a purchase:
  Now the purchase is loyal.

Celebrate Lamp.
'''
RULE = "A purchase's discount is never more than 40%.\n"
LOYAL = ("becomes loyal:\n  Stop.", "becomes loyal:\n  Add 20% to the purchase's discount.")
PARTY = ("celebrate a purchase:\n", "celebrate a purchase:\n  Add 30% to the purchase's discount.\n")
HELPER = '''To work out the net price (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is the price.

To work out the first bill (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at least 60% of the price.
  Let the net be the net price of the price.
  The answer is the net.
'''


def edited(text, *changes):
    for before, after in changes:
        assert text.count(before) == 1, before
        text = text.replace(before, after)
    return text


def tree(source, folder="."):
    return Tree(source, folder, "shop.english")


def pin_of(source, folder="."):
    return "sha256:" + compute_ast_sha256(source, folder=folder,
                                          program=prove_source(source, folder=folder, name="shop.english")[2])


def merged(base, left, right, combined=None, **options):
    options.setdefault("samples", 120)
    return check_merge(tree(base), tree(left), tree(right), combined and tree(combined), pin_of(base), **options)


def labels(report):
    return {row["requirement"]: row["label"] for row in report["findings"] if row["status"] == "broken"}


class Labels(unittest.TestCase):
    def test_changes_to_different_things_work_together(self):
        report = merged(FEES, edited(FEES, ("the size.\n\nTo", "the size + 1.\n\nTo")), FEES[:-2] + " + 2.\n")
        self.assertEqual(report["verdict"], "accepted", format_merge(report))
        self.assertEqual({row["evidence"] for row in report["findings"]}, {"checked statically"})

    def test_a_break_by_one_side_is_not_called_a_conflict(self):
        lower, double = ("be the size.", "be the size - 5."), ("be the middle.", "be the middle * 2.")
        promise = "By the end, the answer is at least 0."
        for left, right, label in ((lower, double, "left"), (double, lower, "right")):
            with self.subTest(label):
                report = merged(ONE, edited(ONE, left), edited(ONE, right))
                self.assertEqual((report["verdict"], labels(report)), ("rejected", {promise: label}))
                self.assertNotIn("These changes conflict", format_merge(report))

    def test_what_was_already_broken_is_named_and_not_blamed_on_the_changes(self):
        base = edited(ONE, ("be the start.", "be the start - 9."))
        report = merged(base, edited(base, ("be the size.", "be the size + 1.")), edited(base, ("be the middle.", "be the middle * 2.")))
        found = labels(report)
        self.assertEqual(found, {"By the end, the answer is at least 0.": "already"})
        self.assertEqual(report["counts"]["already"], 1)
        self.assertIn("Already broken in the base (1):", format_merge(report))

    def test_a_break_by_both_together(self):
        base = edited(ONE, ("be the size.", "be the size + 4."))
        report = merged(base, edited(base, ("be the start.", "be the start - 3.")), edited(base, ("is the last.", "is the last - 3.")))
        self.assertEqual(labels(report), {"By the end, the answer is at least 0.": "together"})
        text = format_merge(report)
        self.assertIn("These changes conflict.", text)
        self.assertIn("These changes disagree when the size is ", text)

    def test_no_break_where_both_change_one_answer_is_for_a_person(self):
        report = merged(ONE, edited(ONE, ("be the size.", "be the size + 1.")), edited(ONE, ("be the middle.", "be the middle * 2.")))
        self.assertEqual(report["verdict"], "awaiting review")
        again = merged(ONE, edited(ONE, ("be the size.", "be the size + 1.")), edited(ONE, ("be the middle.", "be the middle * 2.")),
                       reviewed=report["review"]["code"])
        self.assertEqual(again["verdict"], "accepted")
        other = merged(ONE, edited(ONE, ("be the size.", "be the size + 2.")), edited(ONE, ("be the middle.", "be the middle * 2.")),
                       reviewed=report["review"]["code"])
        self.assertEqual(other["verdict"], "awaiting review")


class CombinedByHand(unittest.TestCase):
    LEFT, RIGHT = edited(FEES, ("the size.\n\nTo", "the size + 1.\n\nTo")), FEES[:-2] + " + 2.\n"

    def test_a_lost_change_is_found(self):
        report = merged(FEES, self.LEFT, self.RIGHT, self.LEFT)
        self.assertEqual(report["verdict"], "rejected")
        self.assertIn('"the last fee" is as the changes leave it.', labels(report))

    def test_a_sentence_neither_side_wrote_is_found(self):
        report = merged(FEES, self.LEFT, self.RIGHT, edited(self.LEFT, ("the size.\n", "the size + 2.\n")) + "Say 3.\n")
        self.assertEqual(labels(report), {"Say 3.": "combining"})

    def test_changing_or_deleting_a_rule_does_not_hide_the_break(self):
        both = edited(SHOP, LOYAL, PARTY)
        for name, rule in (("deleted", ""), ("changed", RULE.replace("40%", "60%"))):
            with self.subTest(name):
                report = merged(SHOP, edited(SHOP, LOYAL), edited(SHOP, PARTY), edited(both, (RULE, rule)))
                text = format_merge(report)
                self.assertEqual(report["verdict"], "rejected", text)
                self.assertIn({"requirement": RULE.strip(), "label": "together", "evidence": "observed"},
                              [{each: row[each] for each in ("requirement", "label", "evidence")} for row in report["findings"]], text)

    def test_rules_put_in_another_order_are_found(self):
        base = SHOP.replace(RULE, RULE + RULE.replace("40%", "50%"))
        left, right = edited(base, ("is $100", "is $90")), base + "Say 1.\n"
        combined = edited(right, ("is $100", "is $90"))
        self.assertNotIn("combining", labels(merged(base, left, right, combined)).values())
        moved = edited(combined, (RULE + RULE.replace("40%", "50%"), RULE.replace("40%", "50%") + RULE))
        self.assertEqual(labels(merged(base, left, right, moved)).get(RULE.strip()), "combining")

    def test_a_promise_taken_out_with_its_value_is_for_a_person(self):
        promised = edited(FEES, ("last fee (number) of a size (number):\n",
                                 "last fee (number) of a size (number):\n  By the end, the answer is the size.\n"))
        report = merged(promised, promised.split("\nTo work out the last")[0], promised + "Say 1.\n")
        self.assertEqual(report["verdict"], "awaiting review", format_merge(report))
        self.assertIn('takes out "the last fee", and this promise with it', format_merge(report))


class Interactions(unittest.TestCase):
    def test_through_a_reaction(self):
        report = merged(SHOP, edited(SHOP, LOYAL), edited(SHOP, PARTY))
        self.assertEqual(labels(report), {"The combined program runs to its end.": "together"}, format_merge(report))
        observed = next(row for row in report["findings"] if row["status"] == "broken")
        self.assertEqual(observed["evidence"], "observed")
        self.assertIn("never more than 40%", observed["detail"])
        rule = next(row for row in report["findings"] if row["requirement"] == RULE.strip())
        self.assertEqual((rule["status"], rule["evidence"]), ("undecided", "unestablished"))

    def test_through_a_shared_helper(self):
        left = edited(HELPER, ("The answer is the price.", "The answer is 80% of the price."))
        right = edited(HELPER, ("The answer is the net.", "The answer is 70% of the net."))
        report = merged(HELPER, left, right)
        broken = next(row for row in report["findings"] if row["status"] == "broken")
        self.assertEqual(broken["label"], "together")
        self.assertEqual(broken["case"]["answers"], {"base": "$100", "left": "$80", "right": "$70", "combined": "$56"})
        self.assertEqual(broken["places"], ["base: the main file, line 7", 'left: "the net price", the main file, line 1',
                                            'right: "the first bill", the main file, line 5'])

    def test_steps_that_both_changes_reach_are_never_called_safe(self):
        base = edited(SHOP, (RULE, ""))
        report = merged(base, edited(base, LOYAL), edited(base, PARTY))
        self.assertEqual(report["verdict"], "undecided", format_merge(report))
        self.assertIn("can't be ruled out", format_merge(report))


class Text(unittest.TestCase):
    def test_edits_apart_are_combined_and_edits_together_are_not(self):
        self.assertEqual(combine_text("a\nb\nc\nd\n", "A\nb\nc\nd\n", "a\nb\nc\nD\n"), ("A\nb\nc\nD\n", None))
        self.assertEqual(combine_text("a\nb\nc\n", "a\nB\nc\n", "a\nX\nc\n"), (None, 2))
        self.assertEqual(combine_text("a\nb\n", "a\nB\n", "a\nB\n"), ("a\nB\n", None))

    def test_overlapping_edits_ask_for_the_combined_version(self):
        with self.assertRaises(EnglishError) as caught:
            merged(ONE, edited(ONE, ("be the size.", "be the size + 1.")), edited(ONE, ("be the size.", "be the size + 2.")))
        self.assertIn("at line 4 of the base", caught.exception.message)


class Commands(unittest.TestCase):
    maxDiff = None
    PATHS = [str(FIXTURES / name / "shop.english") for name in ("base", "left", "right", "combined")]
    PIN = pin_of((FIXTURES / "base" / "shop.english").read_text(encoding="utf-8"), FIXTURES / "base")

    def run_it(self, *options):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = main(["check-merge", *options])
        return status, out.getvalue()

    def test_two_discounts_in_two_files(self):
        before = {path: path.read_bytes() for path in FIXTURES.rglob("*") if path.is_file()}
        folders = sorted(FIXTURES.rglob("*"))
        for paths in (self.PATHS[:3], self.PATHS):
            with self.subTest(len(paths)):
                status, text = self.run_it(*paths, "--baseline-pin", self.PIN)
                self.assertEqual(status, 1)
                self.assertIn("These changes conflict.", text)
                self.assertIn('These changes disagree when the customer\'s membership is "premium", the price is $100 and '
                              'the season is "winter sale".', text)
                self.assertIn("Base:       $100\n      Left only:  $80\n      Right only: $70\n      Both:       $56\n", text)
                self.assertIn('left: "the loyal price", loyalty.english, line 4', text)
                self.assertIn('right: "the seasonal price", seasonal.english, line 2', text)
                again, data = self.run_it(*paths, "--baseline-pin", self.PIN, "--json")
                report = json.loads(data)
                self.assertEqual((again, report["format"], report["verdict"]), (1, 1, "rejected"))
                self.assertEqual(format_merge(report) + "\n", text)
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertEqual(sorted(FIXTURES.rglob("*")), folders)

    def test_each_change_alone_passes(self):
        for name in ("left", "right"):
            with self.subTest(name):
                sides = [self.PATHS[0]] * 2
                sides[name == "right"] = str(FIXTURES / name / "shop.english")
                status, text = self.run_it(self.PATHS[0], *sides, "--baseline-pin", self.PIN)
                self.assertEqual(status, 0, text)

    def test_the_wrong_base_is_refused(self):
        for options in ([], ["--baseline-pin", "sha256:" + "0" * 64]):
            status, text = self.run_it(*self.PATHS, *options, "--json")
            self.assertEqual((status, json.loads(text)["verdict"]), (1, "not checked"))
        status, text = self.run_it(self.PATHS[1], *self.PATHS[1:], "--baseline-pin", self.PIN)
        self.assertEqual(status, 1)
        self.assertIn("The base does not match its pin.", text)

    def test_the_other_exit_codes(self):
        cases = {3: (edited(SHOP, (RULE, "")), LOYAL, PARTY),
                 4: (ONE, ("be the size.", "be the size + 1."), ("be the middle.", "be the middle * 2."))}
        for wanted, (base, left, right) in cases.items():
            with self.subTest(wanted), tempfile.TemporaryDirectory() as folder:
                paths = []
                for name, source in (("a", base), ("b", edited(base, left)), ("c", edited(base, right))):
                    Path(folder, name).mkdir()
                    paths.append(str(Path(folder, name, "shop.english")))
                    Path(paths[-1]).write_text(source, encoding="utf-8")
                status, text = self.run_it(*paths, "--baseline-pin", pin_of(base), "--samples", "60")
                self.assertEqual(status, wanted, text)
                code = re.search(r"--accept ([0-9a-f]{16})", text)
                if code:
                    status, text = self.run_it(*paths, "--baseline-pin", pin_of(base), "--samples", "60", "--accept", code[1])
                    self.assertEqual(status, 0, text)


class PromisesOfVerbs(unittest.TestCase):
    BASE = '''A jar has a count (number).
There is a jar called Oak whose count is 1.
To fill a jar:
  By the end, the jar's count is at least 5.
  Let the first be 3.
  Let the second be 3.
  Set the jar's count to the first + the second.
Fill Oak.
'''

    def checked(self, left, right):
        both = edited(self.BASE, left, right)
        return format_merge(check_merge(tree(self.BASE), tree(edited(self.BASE, left)), tree(edited(self.BASE, right)),
                                        tree(both), pin_of(self.BASE)))

    def test_one_that_still_holds(self):
        self.assertIn("By the end, the jar's count is at least 5. (proved)",
                      self.checked(("first be 3", "first be 4"), ("second be 3", "second be 4")))

    def test_one_that_only_both_changes_break(self):
        text = self.checked(("first be 3", "first be 2"), ("second be 3", "second be 2"))
        self.assertIn("Broken only when both changes are in", text)
        self.assertIn("By the end, the jar's count is at least 5.", text)


if __name__ == "__main__":
    unittest.main()
