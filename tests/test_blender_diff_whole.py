import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from englishscript.__main__ import main
from englishscript._chapter_pin import canonical_chapter_pin
from englishscript._regression import compare_pinned_baseline
from englishscript.compiler import prove_source
from englishscript.describe import build_certificate, compute_ast_sha256, semantic_diff
from englishscript.lexer import EnglishError

SHAPES = '''To move a price (number) to a place (text), giving (number):
  The answer is the price.
To move a price (number) from a place (text), giving (number):
  The answer is the price.
'''
POT = '''A pot has a size (number) and a mark (text).
There is a pot called Pan whose size is 6 and whose mark is "a".
'''
KNIGHT = '''A knight has a purse (number).
A knight can be sworn.
There is a knight called Kay whose purse is 1.
'''
INVOICE = '''An invoice has a subtotal (USD) and a total (USD).
There is an invoice called Bill whose subtotal is $5 and whose total is $0.
'''
CONCEPT = '''EnglishScript 1.22.
A message has a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by a delay".
  Examples:
    "I called three times.".
'''
FEE = '''To work out the fee (number) of a size (number):
  This value works only when the size is at least 5.
  By the end, the answer is at least 5.
  For example, the fee of 6 is 6.
  The answer is the size.
'''


def diff(old, before, after, **options):
    assert before in old, before
    return semantic_diff(old, old.replace(before, after, 1), samples=20, **options)


def pin(source, **options):
    return "sha256:" + compute_ast_sha256(source, **options)


def chapter(name):
    return (f"This chapter shares only {name} fee.\n"
            "To work out the cost (number) of a size (number):\n  The answer is the size.\n"
            f"To work out the {name} fee (number) of a size (number):\n  The answer is the cost of the size.\n")


class WholeDiffTests(unittest.TestCase):
    def test_each_shape_of_a_verb_is_compared(self):
        for before, after in ((SHAPES.splitlines()[0], ""), (SHAPES.splitlines()[2], "")):
            changed = SHAPES.replace(before + "\n  The answer is the price.", before + "\n  The answer is the price + 1.")
            report = semantic_diff(SHAPES, changed)
            self.assertEqual(sorted(item["status"] for item in report["compared"]), ["changed", "equivalent"])
            self.assertEqual(report["verdict"], "changed")
        self.assertEqual({item["shown"] for item in report["compared"]}, {"move (to)", "move (from)"})

    def test_a_shape_that_was_added_or_removed_is_told(self):
        one = SHAPES.split("To move a price (number) from")[0]
        self.assertEqual(semantic_diff(one, SHAPES)["added_verbs"], ["move (from)"])
        self.assertEqual(semantic_diff(SHAPES, one)["removed_verbs"], ["move (from)"])

    def test_the_same_name_in_two_chapters_is_compared_in_each(self):
        source = "Use the paint chapter.\nUse the wood chapter.\nSay the left fee of 1.\nSay the right fee of 1.\n"
        for touched in ("paint", "wood"):
            with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
                for folder in (old, new):
                    for name, file in (("left", "paint"), ("right", "wood")):
                        text = chapter(name)
                        if folder == new and file == touched:
                            text = text.replace("The answer is the size.", "The answer is the size + 1.")
                        Path(folder, f"{file}.english").write_text(text, encoding="utf-8")
                report = semantic_diff(source, source, old_folder=old, new_folder=new)
            self.assertEqual([item["file"] for item in report["compared"]
                              if item["name"] == "cost" and item["status"] == "changed"], [f"{touched}.english"])

    def test_every_other_sentence_is_compared(self):
        cases = {
            "step": (POT + "Say 1.\n", "Say 1.", "Say 2."),
            "starting fact": (POT, "size is 6", "size is 7"),
            "variable": ("Let the rate be 5.\nSay the rate.\n", "be 5", "be 6"),
            "adjective": (POT + "A pot is big when its size is more than 5.\n", "than 5", "than 9"),
            "choice": ("A mood is one of calm or cross.\n", "calm or cross", "calm, glad or cross"),
            "refinement": ("A crew size is a whole number that is at least 1.\n", "least 1", "least 2"),
            "permission": (POT + "A cook is a kind of pot.\nOnly a cook may stir.\nTo stir a pot:\n"
                                 "  Set the pot's size to 1.\n", "Only a cook", "Only a pot"),
            "example": (POT + "For example, Pan's size is 6.\n", "For example, Pan's size is 6.\n", ""),
            "private": (POT, "a mark (text)", "a private mark (text)"),
            "purpose": ("The purpose of go is to win.\nTo go:\n  Say 1.\n", "to win", "to lose"),
            "reaction": (KNIGHT + 'Whenever a knight becomes sworn:\n  Say "yes".\n', '"yes"', '"no"'),
            "keep": (INVOICE + "Keep each invoice's total as its subtotal + $1.\n", "+ $1", "+ $2"),
            "concept": (CONCEPT, "by a delay", "by a fee"),
            "order": ("Say 1.\nSay 2.\n", "Say 1.\nSay 2.\n", "Say 2.\nSay 1.\n"),
            "capitals in a text": ('Say "Hi".\n', '"Hi"', '"HI"'),
            "capitals in a name": (POT, "Pan", "PAN"),
        }
        for name, case in cases.items():
            with self.subTest(name):
                report = diff(*case)
                self.assertTrue(report["sentence_changes"])
                self.assertNotEqual(report["verdict"], "equivalent")
                self.assertEqual(semantic_diff(case[0], case[0])["verdict"], "equivalent")

    def test_what_a_definition_says_besides_its_steps_is_compared(self):
        cases = {
            "example": ("  For example, the fee of 6 is 6.\n", ""),
            "wider inputs": ("at least 5.\n  By", "at least 4.\n  By"),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.assertNotEqual(diff(FEE.replace("is at least 5.\n  For", "is at least 1.\n  For"),
                                         before, after)["verdict"], "equivalent")

    def test_accepting_more_inputs_is_a_change(self):
        old = FEE.replace("  By the end, the answer is at least 5.\n", "")
        item, = diff(old, "at least 5", "at least 4")["compared"]
        self.assertEqual((item["status"], item["change"]), ("changed", "precondition"))
        self.assertIn("rejected", item["witness"]["old_value"])

    def test_a_promise_dropped_from_one_value_is_seen_while_another_keeps_its_words(self):
        old = FEE + FEE.replace("the fee", "the toll")
        report = diff(old, "  By the end, the answer is at least 5.\n", "")
        self.assertEqual(report["unstated_promises"], ["By the end, the answer is at least 5."])
        self.assertEqual(report["verdict"], "changed")

    def test_the_order_of_what_a_program_declares_counts(self):
        door = "A door has a size (number) and a depth (number).\n"
        people = "A person has a size (number).\nA clerk is a kind of person.\nTo act a size (number):\n  Say 1.\n"
        fee = "To work out the fee (number) of a size (number):\n"
        for name, start, first, second in (
                ("rules", door, "A door's size is never more than 5.\n", "A door's size is never more than 9.\n"),
                ("adjectives", door, "A door is big when its size is more than 5.\n", "A door is deep when its depth is more than 9.\n"),
                ("stored adjectives", door, "A door can be open.\n", "A door can be shut.\n"),
                ("kinds", "", door, "A cat has an age (number).\n"),
                ("kinds of a kind", door, "A gate is a kind of door.\n", "A hatch is a kind of door.\n"),
                ("unique values", door, "No two doors may have the same size.\n", "No two doors may have the same depth.\n"),
                ("permissions", people, "Only a clerk may act.\n", "Only a person may act.\n"),
                ("reactions", door + "A door can be open.\n", "Whenever a door becomes open:\n  Say 1.\n",
                 "Whenever a door becomes open:\n  Say 2.\n"),
                ("rows", 'The fees give a fee (number) for a service (text):\n', '  "a" gives 1.\n', '  "b" gives 2.\n'),
                ("choices", "A rating is one of:\n", "  low.\n", "  high.\n"),
                ("conditions", fee, "  This value works only when the size is at least 1.\n",
                 "  This value works only when the size is at least 0.\n"),
                ("promises", fee + "  This value works only when the size is at least 1.\n",
                 "  By the end, the answer is at least 1.\n", "  By the end, the answer is at least 0.\n")):
            with self.subTest(name):
                end = "  The answer is the size.\n" if fee in start else "Say 1.\n"
                report = semantic_diff(start + first + second + end, start + second + first + end, samples=20)
                self.assertEqual(report["verdict"], "not_settled")

    def test_two_broken_rules_name_the_first_one_so_their_order_is_told(self):
        rules = POT + "A pot's size is never more than 10.\nA pot's size is never more than 20.\n"
        lines = rules.splitlines(keepends=True)
        change, = semantic_diff(rules, "".join((*lines[:2], lines[3], lines[2])))["sentence_changes"]
        self.assertEqual((change["sort"], change["old"], change["new"]),
                         ("order", "A pot's size is never more than 10.", "A pot's size is never more than 20."))

    def test_a_renamed_input_and_layout_stay_equivalent(self):
        self.assertEqual(semantic_diff(FEE, FEE.replace("a size", "an amount").replace("the size", "the amount"))
                         ["verdict"], "equivalent")
        self.assertEqual(semantic_diff(FEE, "# A note\n\n" + FEE)["verdict"], "equivalent")

    def test_a_value_that_may_be_missing_is_not_different_from_itself(self):
        source = ('A case has a draft (text, if any).\nTo work out the line (text) of a case (case, if any):\n'
                  '  If the case is nothing:\n    The answer is "".\n  If the case\'s draft is nothing:\n'
                  '    The answer is "none".\n  The answer is "some".\n')
        report = semantic_diff(source, source, samples=20)
        self.assertEqual(report["verdict"], "equivalent")
        self.assertNotEqual(report["compared"][0]["status"], "changed")

    def test_steps_that_were_not_compared_are_named(self):
        report = diff("To go:\n  Say 1.\n", "Say 1", "Say 2")
        self.assertEqual((report["verdict"], [item["name"] for item in report["not_compared"]]), ("not_settled", ["go"]))

    def test_only_identical_programs_are_equivalent_when_something_was_not_compared(self):
        source = FEE + """Let the count be 0.
To bump a size (number):
  Add the size to the count.
Bump 3.
"""
        same = semantic_diff(source, "# A note\n" + source, samples=20)
        self.assertEqual((same["verdict"], same["identical"], same["not_compared"]), ("equivalent", True, []))
        other = diff(source, "  The answer is the size.\n", "  Let the last be the size.\n  The answer is the last.\n")
        self.assertEqual((other["verdict"], other["identical"], [item["name"] for item in other["not_compared"]]),
                         ("not_settled", False, ["bump"]))
        alone = diff(FEE, "  The answer is the size.\n", "  Let the last be the size.\n  The answer is the last.\n")
        self.assertEqual((alone["verdict"], alone["identical"]), ("equivalent", False))

    def test_a_definition_that_moved_to_a_chapter_is_told(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "paint.english").write_text(FEE, encoding="utf-8")
            report = semantic_diff(FEE, "Use the paint chapter.\n", new_folder=folder)
        self.assertEqual(report["moved"], [{"name": "fee", "old_file": None, "new_file": "paint.english"}])
        self.assertEqual(report["verdict"], "not_settled")

    def test_the_command_prints_a_conclusion_and_the_sentences(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new = Path(folder, "old.english"), Path(folder, "new.english")
            old.write_text(POT, encoding="utf-8")
            new.write_text(POT.replace("is 6", "is 7"), encoding="utf-8")
            told = io.StringIO()
            with contextlib.redirect_stdout(told):
                self.assertEqual(main(["--diff", str(old), str(new)]), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--diff", str(old), str(old)]), 0)
        self.assertIn("Conclusion: changed.", told.getvalue())
        self.assertIn("At the end, Pan's size was 6 and is 7.", told.getvalue())
        self.assertIn('+ There is a pot called Pan whose size is 7 and whose mark is "a".', told.getvalue())


REASON = '''Let the payout be 0.
In every case, the payout is 0 because "One approver paid it out." [verified by "one.jsonl"].
'''


class RecordedReasonTests(unittest.TestCase):
    def test_a_recorded_reason_can_be_read_and_is_part_of_what_is_compared(self):
        for changed in (REASON.replace("One approver", "Nobody"), REASON.replace("one.jsonl", "two.jsonl")):
            self.assertNotEqual(pin(REASON), pin(changed))
            self.assertNotEqual(canonical_chapter_pin(REASON), canonical_chapter_pin(changed))
            self.assertEqual(semantic_diff(REASON, changed)["verdict"], "not_settled")
        self.assertEqual(semantic_diff(REASON, "# A note\n" + REASON)["verdict"], "equivalent")
        self.assertEqual(pin(REASON), pin("# A note\n" + REASON))

    def test_a_certificate_can_be_made_for_a_program_with_recorded_reasons(self):
        self.assertTrue(build_certificate(REASON).ast_sha256)


class WholePinTests(unittest.TestCase):
    def test_capitals_that_can_be_seen_are_pinned(self):
        self.assertNotEqual(pin(POT), pin(POT.replace("Pan", "PAN")))
        self.assertEqual(pin("Say 1.\n"), pin("say 1.\n"))
        with self.assertRaisesRegex(EnglishError, "does not match its pinned"):
            compare_pinned_baseline(POT.replace("Pan", "PAN"), POT, pin(POT))

    def test_the_project_file_and_its_resources_are_pinned_either_way(self):
        source = "Say 1.\n"
        project = "Project Shop.\nVersion 1.0.0.\nThe main program is app.\n"
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "app.english").write_text(source, encoding="utf-8")
            pins = []
            for text in (project, project.replace("1.0.0", "2.0.0")):
                Path(folder, "project.english").write_text(text, encoding="utf-8")
                compiler = prove_source(source, folder=folder, name="app.english")[2]
                self.assertIsNotNone(compiler.project)
                pins.append(pin(source, folder=folder, name="app.english", program=compiler))
                self.assertEqual(pins[-1], pin(source, folder=folder, name="app.english"))
        self.assertNotEqual(*pins)

    def test_moved_line_numbers_do_not_mark_unchanged_sentences(self):
        source = ("Use structured English.\nTo work out the fee (number) of a size (number):\n"
                  "  Require the size to be at least 0.\n  The answer is the size.\nSay 1.\n")
        changed = source.replace("is the size.\nSay", "is the size + 1.\nSay")
        self.assertNotEqual(source, changed)
        result = compare_pinned_baseline(source, changed, pin(source))
        self.assertTrue(result["uncompared_source_unchanged"])
        self.assertEqual(result["status"], "behavior_changed")


if __name__ == "__main__":
    unittest.main()
