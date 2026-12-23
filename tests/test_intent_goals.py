import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from englishscript import __main__, compile_source, explain, run_source
from englishscript._intent import synthesize_candidate, verify_candidate
from englishscript.compiler import prove_source
from englishscript.describe import analyze_questions, build_certificate, describe_program
from englishscript.lexer import EnglishError

GOALS = '''A stage is one of waiting, reserved or paid.
An order has a total (number), a charge (number) and a stage (stage).

The purpose of check out is to complete a valid purchase.

A successful check out of an order requires:
  the order's stage is paid.
  the order's charge is the order's total.
  a person should check that the receipt is easy to read.

Check out of an order must never:
  the order's charge is more than the order's total.
  use the network.
  sell unavailable stock.

'''
VERB = '''To check out an order:
  This verb works only when the order's total is more than 0.
  This verb changes only the order's charge and the order's stage.
'''
STEPS = '''  Set the order's charge to the order's total.
  Set the order's stage to paid.
'''
USE = '''
There is an order called Lunch whose total is 12 and whose charge is 0 and whose stage is waiting.
Check out Lunch.
Say "{Lunch's charge}".
'''
CHECKOUT = GOALS + VERB + STEPS + USE

FEE = '''The purpose of price up is to add a fair service fee to a bill.
A successful price up requires:
  the answer is the bill + 2.
Price up of a bill must never:
  fail.
  change anything.
  the answer is less than the bill.

To price up a bill (number), giving (number):
  This verb produces no external effects.
  Implement this to satisfy its purpose.
'''
RIGHT, WRONG = "  The answer is 2 + the bill.\n", "  The answer is the bill + 1.\n"


def verdicts(source):
    return {result.line.text: result.status for result in prove_source(source)[0] if result.line is not None}


class GoalTests(unittest.TestCase):
    def test_goals_written_before_the_verb_are_proved(self):
        out = []
        run_source(CHECKOUT, out=out.append)
        self.assertEqual(out, ["12"])
        self.assertEqual(verdicts(CHECKOUT), {
            "On success, the order's stage is paid.": "holds",
            "On success, the order's charge is the order's total.": "holds",
            "On success, it is never true that the order's charge is more than the order's total.": "holds",
            "On failure, it is never true that the order's charge is more than the order's total.": "holds",
        })

    def test_goals_may_come_after_the_verb(self):
        self.assertEqual(verdicts(VERB_LAST := GOALS.partition("\n\n")[0] + "\n" + VERB + STEPS
                                  + GOALS.partition("\n\n")[2]), verdicts(CHECKOUT), VERB_LAST)

    def test_steps_that_miss_a_requirement_are_refused_at_its_line(self):
        wrong = CHECKOUT.replace("Set the order's stage to paid.", "Set the order's stage to reserved.")
        with self.assertRaises(EnglishError) as caught:
            compile_source(wrong)
        self.assertEqual(caught.exception.line.number, 7)

    def test_steps_that_do_what_is_forbidden_are_refused(self):
        wrong = GOALS.replace("  the order's charge is the order's total.\n", "") + VERB + STEPS.replace(
            "the order's total.", "the order's total + 1.")
        with self.assertRaises(EnglishError) as caught:
            compile_source(wrong)
        self.assertIn("never true", caught.exception.line.text)

    def test_a_forbidden_state_is_also_checked_when_the_verb_fails(self):
        wrong = GOALS + VERB + ("  Set the order's charge to the order's total + 1.\n"
                                "  If the order's stage is waiting:\n    Fail because \"Not reserved.\".\n" + STEPS)
        self.assertEqual(verdicts(wrong)[
            "On failure, it is never true that the order's charge is more than the order's total."], "fails")

    def test_a_forbidden_effect_is_refused(self):
        source = 'Greet must never:\n  ask a model.\n\nTo greet:\n  Ask the model "Hello?" and let x (text) be the reply.\n  Say x.\n'
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "capability")

    def test_what_only_a_person_can_check_is_never_claimed_as_proved(self):
        certificate = build_certificate(CHECKOUT)
        notes = [item["claim"] for item in certificate.empirical if item["category"] == "review_note"]
        self.assertEqual(notes, ["A person should check that the receipt is easy to read.",
                                 "Check out must never sell unavailable stock."])
        self.assertNotIn("stock", " ".join(item["claim"] for item in certificate.unconditional))

    def test_an_inexact_requirement_has_to_be_marked_for_a_person(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(GOALS.replace("a person should check that the receipt is easy to read",
                                         "make the customer happy") + VERB + STEPS)
        self.assertIn("a person should check that", str(caught.exception.hint))

    def test_a_misspelt_condition_is_an_error_and_not_a_note(self):
        with self.assertRaises(EnglishError):
            compile_source(CHECKOUT.replace("the order's charge is more than", "the order's chrage is more than"))

    def test_goals_need_a_verb_and_one_of_its_roles(self):
        for source, said in ((GOALS, "does not teach a verb"),
                             (CHECKOUT.replace("check out of an order requires", "check out of a basket requires"),
                              'not taught with "a basket"'),
                             (CHECKOUT + "Check out must never:\n  fail.\n", "already written")):
            with self.subTest(said=said), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertIn(said, str(caught.exception))

    def test_descriptions_and_questions_show_the_purpose_and_notes(self):
        described = describe_program(CHECKOUT)
        self.assertIn("- Purpose: To complete a valid purchase.", described)
        self.assertIn("- For a person to check: A person should check", described)
        asked = [item["question"] for item in analyze_questions(CHECKOUT) if item["check"] == "goal_review"]
        self.assertEqual(len(asked), 2)
        self.assertIn("review note", explain(CHECKOUT))

    def test_questions_work_beside_a_proved_promise(self):
        self.assertEqual(analyze_questions('To welcome:\n  This verb never fails.\n  Say "hi".\nWelcome.\n'), [])


class PlaceholderTests(unittest.TestCase):
    def test_a_program_with_unwritten_steps_does_not_run(self):
        with self.assertRaises(EnglishError) as caught:
            run_source(FEE)
        self.assertIn("has no steps yet", str(caught.exception))

    def test_nothing_is_proved_about_unwritten_steps(self):
        self.assertEqual(set(verdicts(FEE).values()), {"unknown"})

    def test_a_placeholder_needs_a_purpose(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source("To greet:\n  Implement this to satisfy its purpose.\n")
        self.assertIn("no purpose", str(caught.exception))

    def test_only_steps_that_meet_every_goal_replace_the_placeholder(self):
        self.assertTrue(verify_candidate(FEE, RIGHT, "price up").proofs_hold)
        for body in (WRONG, "  Implement this to satisfy its purpose.\n", '  Fail because "No.".\n'):
            with self.subTest(body=body):
                self.assertFalse(verify_candidate(FEE, body, "price up").proofs_hold)

    def test_a_proposer_learns_why_its_last_body_was_rejected(self):
        proposer = Mock(side_effect=[WRONG, RIGHT])
        self.assertTrue(synthesize_candidate(FEE, "Price up", proposer, tries=3).proofs_hold)
        first, second = (call.args[0] for call in proposer.call_args_list)
        self.assertIn("On success, the answer is the bill + 2.", first["contracts"])
        self.assertNotIn("rejected", first)
        self.assertEqual(second["rejected"][0]["body"], WRONG)
        self.assertIn("the answer is 1", second["rejected"][0]["reasons"][0])


class WriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fee.english"
        self.path.write_text(FEE, encoding="utf-8")

    def invoke(self, replies, *extra):
        listener = Mock(side_effect=replies)
        out, err = io.StringIO(), io.StringIO()
        with patch("englishscript.models.connect", return_value=(listener, None)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = __main__.main(["--synthesize", str(self.path), "--target", "price up", "--model", "stub", *extra])
        return code, out.getvalue(), listener

    def test_checked_steps_are_written_into_the_file(self):
        code, out, listener = self.invoke([WRONG, RIGHT], "--write")
        self.assertEqual(code, 0)
        self.assertIn("3 proof obligations hold", out)
        self.assertEqual(self.path.read_text(encoding="utf-8"),
                         FEE.replace("  Implement this to satisfy its purpose.\n", RIGHT))
        self.assertIn("rejected", json.loads(listener.call_args.args[1]))

    def test_three_wrong_bodies_leave_the_file_alone(self):
        code, _, listener = self.invoke([WRONG] * 4, "--write")
        self.assertEqual(code, 1)
        self.assertEqual(listener.call_count, 3)
        self.assertEqual(self.path.read_text(encoding="utf-8"), FEE)

    def test_without_write_the_steps_are_only_shown(self):
        self.assertEqual(self.invoke([RIGHT])[:2], (0, RIGHT))
        self.assertEqual(self.path.read_text(encoding="utf-8"), FEE)


if __name__ == "__main__":
    unittest.main()
