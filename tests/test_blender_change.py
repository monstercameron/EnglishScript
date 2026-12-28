import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError
from englishscript.__main__ import main
from englishscript._change import assess, format_assessment
from englishscript.compiler import prove_source
from englishscript.describe import compute_ast_sha256


OLD = '''A customer has a membership (number).
A customer's membership is never less than 0.

To work out the refund (USD) for a customer from a purchase (USD):
  This value works only when the purchase is at least $0.
  By the end, the answer is at most the purchase.
  The answer is 50% of the purchase.

There is a customer called Ann whose membership is 1.
For example, the refund for Ann from $100 is $50.
'''
STEPS = "  The answer is 50% of the purchase.\n"
NEW_STEPS = '''  If the customer's membership is at least 3:
    The answer is 55% of the purchase.
  Otherwise:
    The answer is 50% of the purchase.
'''
NEW = OLD.replace(STEPS, NEW_STEPS)
CHANGE = '''Change how the refund is worked out:
  If the customer's membership is at least 3, the answer is the old answer + 5% of the purchase.
  Keep everything else the same.
  In particular:
    The answer is at most the purchase.
    The answer is at least the old answer.
    A person should check that the new rate is on the price list.
'''
SAME = "Change how the refund is worked out:\n  Keep everything else the same.\n"
NUMBERS = '''To work out the score (number) of a level (number):
  The answer is the level * 2.
Let the bonus be 5.
Say the score of 3.
'''
SCORE = "Change how the score is worked out:\n  Keep everything else the same.\n"


def pin_of(source):
    return "sha256:" + compute_ast_sha256(source, program=prove_source(source)[2])


def check(new, change=CHANGE, old=OLD, **options):
    return assess(old, new, change, pin_of(old), **{"samples": 60, **options})


class Changes(unittest.TestCase):
    def only(self, report, status):
        return [row for row in report["requirements"] if row["status"] == status]

    def verdict(self, wanted, new, change=CHANGE, old=OLD):
        report = check(new, change, old)
        self.assertEqual(report["verdict"], wanted, format_assessment(report))
        return report

    def one(self, report, status):
        found = self.only(report, status)
        self.assertEqual(len(found), 1, format_assessment(report))
        return found[0]

    def test_what_was_asked_is_proved(self):
        report = self.verdict("awaiting review", NEW)
        proved = {row["requirement"] for row in self.only(report, "met") if row["evidence"] == "proved"}
        self.assertLessEqual({"Keep everything else the same.", "The answer is at least the old answer.",
                              "By the end, the answer is at most the purchase."}, proved)
        self.assertEqual(self.one(report, "note")["evidence"], "needs a person")

    def test_a_difference_outside_the_request_comes_with_an_input(self):
        row = self.one(self.verdict("rejected", NEW.replace("at least 3:", "at least 2:")), "broken")
        self.assertEqual(row["requirement"], "Keep everything else the same.")
        self.assertEqual(row["witness"]["inputs"]["customer's membership"], "2")

    def test_a_request_that_was_not_carried_out(self):
        self.assertIn("5% of the purchase", self.one(self.verdict("rejected", OLD), "broken")["requirement"])

    def test_the_sketch_in_plain_words_allows_nothing(self):
        sketch = '''Change how the refund is worked out:
  Customers who have been members for at least 3 years should receive an additional 5%.
  Keep everything else the same.
  In particular:
    Existing customers must never receive less.
'''
        report = self.verdict("rejected", NEW, sketch)
        self.assertEqual(len(self.only(report, "note")), 2)
        self.assertEqual(self.one(report, "broken")["evidence"], "counterexample")

    def test_inputs_refused_accepted_or_stopping(self):
        guard = "  This value works only when the purchase is at least $0.\n"
        narrow = NEW.replace(guard, guard + "  This value works only when the purchase is at most $10,000.\n")
        stops = NEW.replace("  If the customer's", '  If the purchase is $77:\n    Fail because "no".\n  If the customer\'s')
        for new, word in ((narrow, "refuses"), (stops, "stops: no")):
            row = self.one(self.verdict("rejected", new), "broken")
            self.assertIn("answers exactly the inputs", row["requirement"])
            self.assertIn(word, row["witness"]["new_value"])
        old = OLD.replace("at least $0", "at least $10").replace("  By the end, the answer is at most the purchase.\n", "")
        report = check(old.replace("at least $10", "at least $9"), SAME, old)
        self.assertEqual(report["verdict"], "rejected")
        self.assertTrue(any(row["witness"] and row["witness"]["old_value"] == "refuses" for row in self.only(report, "broken")))

    def test_new_steps_with_the_same_results(self):
        new = OLD.replace(STEPS, "  The answer is the purchase - 50% of the purchase.\n")
        self.verdict("accepted", new, SAME)

    def test_a_loop_is_only_sampled_and_not_accepted(self):
        new = NUMBERS.replace("  The answer is the level * 2.\n", '''  Let the tally be 0.
  Repeat 2 times:
    Add the level to the tally.
  The answer is the tally.
''')
        report = self.verdict("undecided", new, SCORE, NUMBERS)
        self.assertTrue(any(row["evidence"].startswith("tested on") for row in self.only(report, "undecided")))
        worse = new.replace("Repeat 2 times", "Repeat 3 times")
        self.assertTrue(any(row["witness"] for row in self.only(self.verdict("rejected", worse, SCORE, NUMBERS), "broken")))

    def test_other_sentences_may_not_differ(self):
        for before, after, needle in (
                ("Let the bonus be 5.", "Let the bonus be 6.", "Let the bonus be 5."),
                ("Say the score of 3.\n", "", "Say the score of 3."),
                ("Let the bonus be 5.\nSay the score of 3.\n", "Say the score of 3.\nLet the bonus be 5.\n", "")):
            report = self.verdict("rejected", NUMBERS.replace(before, after), SCORE, NUMBERS)
            self.assertTrue(any(needle in row["requirement"] for row in self.only(report, "broken")), report)

    def test_a_change_nobody_asked_for(self):
        old = NUMBERS + "To work out the rank (number) of a level (number):\n  The answer is the level + 1.\n"
        report = self.verdict("rejected", old.replace("the level + 1", "the level + 2"), SCORE, old)
        self.assertEqual(self.one(report, "broken")["requirement"], '"the rank" stays the same.')
        self.verdict("accepted", old.replace("the level + 1", "1 + the level"), SCORE, old)

    def test_a_value_measured_against_a_changed_one(self):
        old = '''To work out the cap (number) of a level (number):
  The answer is 10.
To work out the prize (number) of a level (number):
  By the end, if the cap of the level is 10, the answer is 4.
  The answer is 4.
'''
        report = self.verdict("undecided", old.replace("The answer is 10.", "The answer is 20."),
                              "Change how the cap is worked out:\n  The answer is 20.\n", old)
        self.assertIn('measured against "cap"', self.one(report, "undecided")["detail"])

    def test_a_verb_that_changes_things_is_not_called_the_same(self):
        old = '''A jar has a total (number).
There is a jar called Tin whose total is 0.
To fill a jar:
  Add 1 to the jar's total.
Fill Tin.
'''
        change = "Change how to fill a jar:\n  Keep everything else the same.\n"
        self.verdict("accepted", old, change, old)
        report = self.verdict("undecided", old.replace("Add 1 to", "Add 2 to"), change, old)
        self.assertIn("can't be compared", self.one(report, "undecided")["detail"])

    def test_the_goals_of_a_verb_are_kept(self):
        old = '''An order has a total (number) and a charge (number).
A successful check out of an order requires:
  the order's charge is the order's total.
Check out of an order must never:
  the order's charge is more than the order's total.
To check out an order:
  Set the order's charge to the order's total.
'''
        change = "Change how to check out an order:\n  Keep everything else the same.\n"
        report = self.verdict("accepted", old, change, old)
        proved = {row["requirement"] for row in self.only(report, "met") if row["evidence"] == "proved"}
        self.assertIn("On success, it is never true that the order's charge is more than the order's total.", proved)
        less = self.verdict("rejected", old.replace("to the order's total.", "to the order's total - 1."), change, old)
        self.assertEqual(self.one(less, "broken")["requirement"], "On success, the order's charge is the order's total.")
        cut = old[:old.index("Check out of")] + old[old.index("To check out"):]
        self.verdict("rejected", cut, change, old)

    def test_a_value_worked_out_from_a_changed_one(self):
        old = '''To work out the cut (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is 10% of the price.
To work out the rest (USD) of a price (USD):
  This value works only when the price is at least $0.
  The answer is the price - the cut of the price.
'''
        new = old.replace("10%", "20%")
        change = "Change how the cut is worked out:\n  The answer is 20% of the price.\n"
        self.verdict("accepted", new, change, old)
        asked = change + "Change how the rest is worked out:\n  If the price is more than $0, the answer is less than the old answer.\n"
        self.verdict("accepted", new, asked, old)
        self.verdict("rejected", new, asked.replace("less than the old", "more than the old"), old)

    def test_a_verb_that_only_answers_is_compared(self):
        old = "To double a level (number), giving (number):\n  The answer is the level * 2.\n"
        new = old.replace("the level * 2", "the level + the level")
        change = "Change how to double:\n  Keep everything else the same.\n"
        self.verdict("accepted", new, change, old)
        self.verdict("rejected", old.replace("* 2", "* 3"), change, old)

    def test_answers_that_are_words(self):
        old = '''A size is one of small or large.
To work out the fit (size) of a level (number):
  If the level is more than 10:
    The answer is large.
  The answer is small.
'''
        change = "Change how the fit is worked out:\n  If the level is 10, the answer is large.\n"
        self.verdict("accepted", old.replace("more than 10", "at least 10"), change, old)
        row = self.one(self.verdict("rejected", old.replace("more than 10", "at least 9"), change, old), "broken")
        self.assertEqual(row["requirement"], "Keep everything else the same.")

    def test_something_new_taken_for_granted(self):
        new = NEW.replace("  If the customer's membership", "  Assume the purchase is at most $5.\n  If the customer's membership")
        try:
            report = check(new)
        except EnglishError:
            return
        self.assertNotEqual(report["verdict"], "accepted")


class Files(unittest.TestCase):
    def refused(self, change, needle, line=None, old=OLD):
        with self.assertRaises(EnglishError) as caught:
            check(old, change, old)
        self.assertIn(needle, f"{caught.exception.message} {caught.exception.hint}")
        self.assertEqual(caught.exception.origin, "change")
        if line is not None:
            self.assertEqual(caught.exception.line.number, line)

    def test_a_file_that_cannot_be_read(self):
        self.refused("", "asks for nothing")
        self.refused("Change how we calculate refunds:\n  Keep everything else the same.\n", "says what may differ", 1)
        self.refused("Change how the fee is worked out:\n  Keep everything else the same.\n", '"the refund"', 1)
        self.refused(SAME + SAME, "already described")
        self.refused("Change how the refund is worked out:\n  The answer is at most the price.\n", "a person should check", 2)
        self.refused("Change how the refund is worked out:\n  No refund may exceed the purchase.\n", "a person should check", 2)
        self.refused(SAME + 'The example "the refund for Ann from $1 is $1" no longer applies.\n', "no such example", 3)

    def test_the_pin_is_needed_and_has_to_match(self):
        for pin in (None, "sha256:" + "0" * 64, "nonsense"):
            with self.assertRaises(EnglishError) as caught:
                assess(OLD, NEW, CHANGE, pin)
            self.assertIn(pin_of(OLD), caught.exception.hint)

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = {}
            for name, text in (("old", OLD), ("new", NEW), ("bad", NEW.replace("55%", "54%")), ("change", CHANGE)):
                paths[name] = str(Path(folder, f"{name}.english"))
                Path(paths[name]).write_text(text, encoding="utf-8")

            def run(new, *options):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = main(["--diff", paths["old"], paths[new], "--change", paths["change"], *options])
                return status, out.getvalue(), err.getvalue()

            pin = ("--baseline-pin", pin_of(OLD))
            status, out, _ = run("new", *pin)
            self.assertEqual(status, 4, out)
            self.assertTrue(out.startswith("Not accepted yet, with 1 point for a person to check."), out)
            code = out.split("--reviewed ")[1].split(".")[0]
            status, out, _ = run("new", *pin, "--reviewed", code)
            self.assertEqual((status, out.splitlines()[0]), (0, "Accepted."))
            status, out, _ = run("bad", *pin, "--json")
            report = json.loads(out)
            self.assertEqual((status, report["verdict"]), (1, "rejected"))
            self.assertEqual(report["counts"]["broken"], len([row for row in report["requirements"] if row["status"] == "broken"]))
            status, _, err = run("new")
            self.assertEqual(status, 1)
            self.assertIn(pin_of(OLD), err)


if __name__ == "__main__":
    unittest.main()
