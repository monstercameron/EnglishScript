import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import prove_source

REPO = Path(__file__).resolve().parent.parent


def _cli_prove(source):
    with tempfile.NamedTemporaryFile("w", suffix=".english", delete=False) as handle:
        handle.write(source)
        path = Path(handle.name)
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", str(path), "--prove"],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stdout + proc.stderr
    finally:
        path.unlink(missing_ok=True)


class TestBug03CompensatorsAndUndo(unittest.TestCase):
    def test_compensator_breaking_provably_rule_is_caught(self):
        src = (
            "EnglishScript 1.41.\n"
            "A box has a count (number).\n"
            "A box's count is provably never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "Let flag be 0.\n"
            "To touch:\n"
            "  Set flag to 1.\n"
            "To compensate for touching:\n"
            "  Subtract 50 from B's count.\n"
            'Do as a step called "s":\n'
            "  Touch.\n"
            'Undo the step called "s".\n'
        )
        results, proved, _ = prove_source(src)
        self.assertNotIn("A box's count is provably never less than 0.", proved)
        self.assertTrue(any(r.status == "fails" for r in results))
        _, out = _cli_prove(src)
        self.assertIn("RULE MAY BREAK", out)
        self.assertNotIn("Proved rule:", out)

    def test_compensator_breaking_rule_without_undo_call_is_caught(self):
        src = (
            "EnglishScript 1.41.\n"
            "A box has a count (number).\n"
            "A box's count is provably never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "Let flag be 0.\n"
            "To touch:\n"
            "  Set flag to 1.\n"
            "To compensate for touching:\n"
            "  Subtract 50 from B's count.\n"
        )
        results, proved, _ = prove_source(src)
        self.assertNotIn("A box's count is provably never less than 0.", proved)
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_compensator_breaking_non_provably_rule_is_caught(self):
        src = (
            "EnglishScript 1.41.\n"
            "A box has a count (number).\n"
            "A box's count is never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "Let flag be 0.\n"
            "To touch:\n"
            "  Set flag to 1.\n"
            "To compensate for touching:\n"
            "  Subtract 50 from B's count.\n"
        )
        results, proved, _ = prove_source(src)
        self.assertNotIn("A box's count is never less than 0.", proved)
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_parameterized_compensator_breaking_rule_is_caught(self):
        src = (
            "EnglishScript 1.41.\n"
            "A box has a count (number).\n"
            "A box's count is provably never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "To touch a b (box):\n"
            "  Add 1 to the b's count.\n"
            "To compensate for touching a b (box):\n"
            "  Subtract 50 from the b's count.\n"
        )
        results, proved, _ = prove_source(src)
        self.assertNotIn("A box's count is provably never less than 0.", proved)
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_guarded_compensator_preserves_proved_rule(self):
        src = (
            "EnglishScript 1.41.\n"
            "A box has a count (number).\n"
            "A box's count is provably never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "To touch:\n"
            "  Add 1 to B's count.\n"
            "To compensate for touching:\n"
            "  If B's count is at least 1:\n"
            "    Subtract 1 from B's count.\n"
        )
        results, proved, _ = prove_source(src)
        self.assertIn("A box's count is provably never less than 0.", proved)
        self.assertFalse(any(r.status in ("fails", "unknown") for r in results))

    def test_compensator_with_opaque_mutation_marks_rule_unsettled(self):
        src = (
            "Use structured English.\n"
            "A grammar for codes matches:\n"
            "  A code is one or more digits.\n"
            "A box has a count (number).\n"
            "A box's count is provably never less than 0.\n"
            "There is a box called B whose count is 10.\n"
            "Let flag be 0.\n"
            "To touch:\n"
            "  Set flag to 1.\n"
            "To compensate for touching:\n"
            '  Let parsed be the parse of "1" with codes.\n'
            '  Set B\'s count to the character code of parsed\'s text.\n'
        )
        _, proved, _ = prove_source(src)
        self.assertNotIn("A box's count is provably never less than 0.", proved)


class TestBug07NeverFailsExpressions(unittest.TestCase):
    def test_out_of_bounds_list_position_in_verb_not_proved(self):
        src = (
            "EnglishScript 1.41.\n"
            "To safe pick from a xs (list of numbers), giving (number):\n"
            "  This verb never fails.\n"
            "  The answer is xs[5].\n"
            "Let nums be a list of 1 and 2.\n"
            "Safe pick from nums and let r be the result.\n"
            "Say r.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")
        rc, _ = _cli_prove(src)
        self.assertNotEqual(rc, 0)

    def test_out_of_bounds_list_position_in_workout_not_proved(self):
        src = (
            "EnglishScript 1.41.\n"
            "To work out the bad pick (number) of a xs (list of numbers):\n"
            "  This value never fails.\n"
            "  The answer is xs[5].\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")

    def test_dynamic_list_position_unguarded_not_proved_and_guarded_holds(self):
        unguarded = (
            "EnglishScript 1.41.\n"
            "To pick dyn from a xs (list of numbers) at a i (number), giving (number):\n"
            "  This verb never fails.\n"
            "  The answer is xs[i].\n"
        )
        results, _, _ = prove_source(unguarded)
        self.assertNotEqual(results[0].status, "holds")

        guarded_static = (
            "EnglishScript 1.41.\n"
            "To good pick from a xs (list of numbers), giving (number):\n"
            "  This verb works only when the number of items in xs is at least 5.\n"
            "  This verb never fails.\n"
            "  The answer is xs[5].\n"
        )
        results, _, _ = prove_source(guarded_static)
        self.assertEqual(results[0].status, "holds")

        guarded_dyn = (
            "EnglishScript 1.41.\n"
            "To good dyn from a xs (list of numbers) at a i (number), giving (number):\n"
            "  This verb works only when i is a whole number and i is at least 1 and i is at most the number of items in xs.\n"
            "  This verb never fails.\n"
            "  The answer is xs[i].\n"
        )
        results, _, _ = prove_source(guarded_dyn)
        self.assertEqual(results[0].status, "holds")

    def test_out_of_bounds_in_say_and_if_not_proved_but_try_holds(self):
        in_say = (
            "EnglishScript 1.41.\n"
            "To print bad from a xs (list of numbers):\n"
            "  This verb never fails.\n"
            "  Say xs[5].\n"
        )
        self.assertNotEqual(prove_source(in_say)[0][0].status, "holds")

        in_if = (
            "EnglishScript 1.41.\n"
            "To check bad from a xs (list of numbers), giving (number):\n"
            "  This verb never fails.\n"
            "  If xs[5] is 1:\n"
            "    The answer is 1.\n"
            "  Otherwise:\n"
            "    The answer is 2.\n"
        )
        self.assertNotEqual(prove_source(in_if)[0][0].status, "holds")

        in_try = (
            "EnglishScript 1.41.\n"
            "To safe catch from a xs (list of numbers), giving (number):\n"
            "  This verb never fails.\n"
            "  Try:\n"
            "    The answer is xs[5].\n"
            "  If that fails:\n"
            "    The answer is 0.\n"
        )
        self.assertEqual(prove_source(in_try)[0][0].status, "holds")

    def test_grammar_parse_not_proved_never_fails(self):
        src = (
            "Use structured English.\n"
            "A grammar for codes matches:\n"
            "  A code is one or more digits.\n"
            "To safe parse a raw (text), giving (text):\n"
            "  This verb never fails.\n"
            "  Let t be the parse of raw with codes.\n"
            "  The answer is t's text.\n"
            'Safe parse "not-digits" and let r be the result.\n'
            "Say r.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")
        rc, _ = _cli_prove(src)
        self.assertNotEqual(rc, 0)

    def test_current_knowledge_unwrap_not_proved_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            'Let debt be known no from "credit report" for 0 seconds.\n'
            "To read debt, giving (yes or no):\n"
            "  This verb never fails.\n"
            "  The answer is the current value of debt.\n"
            "Wait 1 second.\n"
            "Read debt and let v be the result.\n"
            "Say v.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")
        rc, _ = _cli_prove(src)
        self.assertNotEqual(rc, 0)

    def test_char_for_and_char_code_not_proved_never_fails(self):
        char_return = (
            "EnglishScript 1.41.\n"
            "To bad char for a n (number), giving (text):\n"
            "  This verb never fails.\n"
            "  The answer is the character for n.\n"
            "Bad char for -1 and let c be the result.\n"
            "Say c.\n"
        )
        self.assertNotEqual(prove_source(char_return)[0][0].status, "holds")
        rc, _ = _cli_prove(char_return)
        self.assertNotEqual(rc, 0)

        char_let = (
            "EnglishScript 1.41.\n"
            "To make char for a n (number), giving (text):\n"
            "  This verb never fails.\n"
            "  Let c be the character for n.\n"
            "  The answer is c.\n"
        )
        self.assertNotEqual(prove_source(char_let)[0][0].status, "holds")

        char_code = (
            "EnglishScript 1.41.\n"
            "To bad code for a s (text), giving (number):\n"
            "  This verb never fails.\n"
            "  The answer is the character code of s.\n"
        )
        self.assertNotEqual(prove_source(char_code)[0][0].status, "holds")

    def test_interval_range_fails_when_unguarded_and_holds_when_guarded(self):
        unguarded = (
            "EnglishScript 1.41.\n"
            "To bad range from a lo (number) to a hi (number), giving (interval of number):\n"
            "  This verb never fails.\n"
            "  Let r be from lo to hi.\n"
            "  The answer is r.\n"
            "Bad range from 10 to 1 and let r be the result.\n"
            "Say r.\n"
        )
        results, _, _ = prove_source(unguarded)
        self.assertEqual(results[0].status, "fails")
        rc, _ = _cli_prove(unguarded)
        self.assertNotEqual(rc, 0)

        guarded = (
            "EnglishScript 1.41.\n"
            "To good range from a lo (number) to a hi (number), giving (interval of number):\n"
            "  This verb works only when lo is at most hi.\n"
            "  This verb never fails.\n"
            "  Let r be from lo to hi.\n"
            "  The answer is r.\n"
        )
        self.assertEqual(prove_source(guarded)[0][0].status, "holds")

        constant = (
            "EnglishScript 1.41.\n"
            "To const range, giving (interval of number):\n"
            "  This verb never fails.\n"
            "  Let r be from 1 to 10.\n"
            "  The answer is r.\n"
        )
        self.assertEqual(prove_source(constant)[0][0].status, "holds")

    def test_nonfailing_let_then_return_holds_and_dividing_by_it_is_sound(self):
        safe_div = (
            "EnglishScript 1.41.\n"
            "To safe div a x (number), giving (number):\n"
            "  This verb works only when x is more than 0.\n"
            "  This verb never fails.\n"
            "  Let q be 10 / x.\n"
            "  The answer is q.\n"
        )
        self.assertEqual(prove_source(safe_div)[0][0].status, "holds")

        safe_mul = (
            "EnglishScript 1.41.\n"
            "To safe mul a x (number) by a y (number), giving (number):\n"
            "  This verb never fails.\n"
            "  Let p be x * y.\n"
            "  The answer is p.\n"
        )
        self.assertEqual(prove_source(safe_mul)[0][0].status, "holds")

        unsafe_div = (
            "EnglishScript 1.41.\n"
            "To unsafe div a x (number), giving (number):\n"
            "  This verb never fails.\n"
            "  Let q be 10 / x.\n"
            "  The answer is q.\n"
        )
        self.assertEqual(prove_source(unsafe_div)[0][0].status, "fails")

        chained_div = (
            "EnglishScript 1.41.\n"
            "To chain div a x (number), giving (number):\n"
            "  This verb works only when x is more than 0.\n"
            "  This verb never fails.\n"
            "  Let q be 10 / x.\n"
            "  The answer is 10 / q.\n"
        )
        self.assertNotEqual(prove_source(chained_div)[0][0].status, "holds")


class TestBug08NeverFailsStatements(unittest.TestCase):
    def test_pull_generator_loop_not_proved_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To bad stream, giving each (number):\n"
            "  Give the next value 1.\n"
            '  Fail because "stream failed".\n'
            "To safe consume:\n"
            "  This verb never fails.\n"
            "  For each n in bad stream:\n"
            "    Say n.\n"
            "Safe consume.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")
        rc, _ = _cli_prove(src)
        self.assertNotEqual(rc, 0)

    def test_map_entry_arithmetic_not_proved_and_map_set_holds(self):
        mutations = (
            '  Add 1 to the entry for "missing" in scores.\n',
            '  Subtract 1 from the entry for "missing" in scores.\n',
            '  Multiply the entry for "missing" in scores by 2.\n',
            '  Divide the entry for "missing" in scores by 2.\n',
        )
        for stmt in mutations:
            with self.subTest(stmt=stmt.strip()):
                src = (
                    "EnglishScript 1.41.\n"
                    "Let scores be an empty map from text to number.\n"
                    "To bump key:\n"
                    "  This verb never fails.\n"
                    + stmt
                    + "Bump key.\n"
                )
                results, _, _ = prove_source(src)
                self.assertEqual(len(results), 1)
                self.assertNotEqual(results[0].status, "holds")
                rc, _ = _cli_prove(src)
                self.assertNotEqual(rc, 0)

        safe_set = (
            "EnglishScript 1.41.\n"
            "Let scores be an empty map from text to number.\n"
            "To put key:\n"
            "  This verb never fails.\n"
            '  Set the entry for "a" in scores to 1.\n'
        )
        self.assertEqual(prove_source(safe_set)[0][0].status, "holds")

    def test_find_agreement_not_proved_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To bad agree for a step (number), giving (number, if any):\n"
            "  This verb never fails.\n"
            "  Find agreement for price from 1 through 10 in steps of step:\n"
            "    Alice wants the price to be at least 2.\n"
            "    Alice prefers the smallest price.\n"
            "    Call the result agreed price.\n"
            "    Call the conflicts objections.\n"
            "  The answer is agreed price.\n"
            "Bad agree for 0 and let r be the result.\n"
            "Say r.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")
        rc, _ = _cli_prove(src)
        self.assertNotEqual(rc, 0)


class UnmetConditionInAQuestion(unittest.TestCase):
    def test_it_is_reported_once(self):
        results = prove_source(
            "To work out the fee (money) for an order (money):\n"
            "  This value works only when the order is at least $0.\n"
            "  The answer is the order.\n"
            "If the fee for ($0 - $5) is at most $5:\n"
            '  Say "ok".\n'
        )[0]
        self.assertEqual(len([result for result in results if result.status == "fails"]), 1)


class ThingsAPromiseOnlySpeaksOf(unittest.TestCase):
    def test_a_message_names_no_thing_the_proof_made_up(self):
        result, = prove_source(
            "A stall has a price (money) and a count (number).\n"
            "A stall can be lit.\n"
            "There is a lit stall called One whose price is $3 and whose count is 0.\n"
            "To light a stall:\n"
            "  By the end, there is a lit stall whose price is $5.\n"
            "  Set the stall's price to $5.\n"
        )[0]
        self.assertNotIn("thing#", result.message)


if __name__ == "__main__":
    unittest.main()
