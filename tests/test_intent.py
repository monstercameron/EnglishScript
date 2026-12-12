import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import compile_source, verify_candidate
from englishscript._intent import synthesize_candidate


class IntentTests(unittest.TestCase):
    intent = '''To decoy:
    On success, 1 is 1.
    Let unused (number) be 1.
To welcome:
    This verb changes nothing.
    This verb produces no external effects.
    This verb never fails.
    On success, 1 is 1.
    Let original (number) be 1.
The purpose of welcome is \"Greet the visitor.\".
'''

    def test_public_compiler_parses_and_exposes_purpose(self):
        program = compile_source(self.intent)
        self.assertEqual(program.intents["welcome"].purpose, "Greet the visitor.")

    def test_candidate_changes_the_calculation_without_changing_the_promise(self):
        source = '''To increment a count (number), giving (number):
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  On success, the answer is the count + 1.
  The answer is the count + 1.
The purpose of increment is "Count the next arrival.".'''
        equivalent = verify_candidate(source, "  The answer is 1 + the count.", "increment")
        self.assertTrue(equivalent.proofs_hold, equivalent.reasons)
        for body in ('  The answer is the count + 2.', '  Fail because "No answer".'):
            with self.subTest(body=body):
                candidate = verify_candidate(source, body, "increment")
                self.assertFalse(candidate.proofs_hold)
                self.assertTrue(candidate.reasons)

    def test_proof_is_bound_to_named_verb_and_contracts_are_retained(self):
        result = verify_candidate(self.intent, "    Let replacement (number) be 1.\n", "welcome")
        self.assertTrue(result.proofs_hold, result.reasons)
        self.assertEqual(len(result.proofs), 2)
        self.assertIn("On success, 1 is 1.", result.source)
        self.assertIn("This verb changes nothing.", result.source)
        self.assertIn("This verb produces no external effects.", result.source)
        self.assertIn("This verb never fails.", result.source)
        self.assertIn("To decoy:", result.source)
        self.assertIn("The purpose of welcome is", result.source)
        self.assertNotIn("Let original (number) be 1.", result.source)

    def test_decoy_verb_proof_does_not_satisfy_target(self):
        intent = self.intent.replace("    This verb never fails.\n    On success, 1 is 1.\n    Let original (number) be 1.", "    This verb never fails.\n    Let original (number) be 1.")
        result = verify_candidate(intent, "    Let replacement (number) be 1.\n", "welcome")
        self.assertFalse(result.proofs_hold)
        self.assertIn("no success postcondition", result.reasons[0])

    def test_candidate_cannot_weaken_the_retained_success_contract(self):
        body = "    On success, 1 is 2.\n    Let replacement (number) be 1.\n"
        result = verify_candidate(self.intent, body, "welcome")
        self.assertFalse(result.proofs_hold)
        self.assertTrue(result.reasons)

    def test_candidate_cannot_run_side_effects_during_check(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = verify_candidate(self.intent, "    Say \"must not print\".\n", "welcome")
        self.assertFalse(result.proofs_hold)
        self.assertEqual(output.getvalue(), "")

    def test_public_cli_reports_checked_body_without_running_it(self):
        with tempfile.TemporaryDirectory() as temp:
            intent_path = Path(temp) / "intent.english"
            body_path = Path(temp) / "candidate-body.english"
            intent_path.write_text(self.intent, encoding="utf-8")
            body_path.write_text("    Let replacement (number) be 1.\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "englishscript", "--synthesize", str(intent_path),
                 "--target", "welcome", "--candidate", str(body_path)],
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("proof obligations hold", result.stdout)
        self.assertIn("Source was not run", result.stdout)
        self.assertNotIn("visitor", result.stdout)

    def test_missing_intent_target_fails_closed(self):
        result = verify_candidate(self.intent, "    Let replacement (number) be 1.\n", "missing")
        self.assertFalse(result.proofs_hold)
        self.assertIn("no compiled purpose", result.reasons[0])

    def test_failed_candidate_cannot_hide_behind_success_postcondition(self):
        body = "    Fail because \"not successful\".\n"
        result = verify_candidate(self.intent, body, "welcome")
        self.assertFalse(result.proofs_hold)
        self.assertTrue(result.reasons)

    def test_effect_bound_rejects_candidate_that_adds_output(self):
        result = verify_candidate(self.intent, "    Say \"outside the declared effect bound\".\n", "welcome")
        self.assertFalse(result.proofs_hold)
        self.assertTrue(result.reasons)

    def test_candidate_cannot_insert_assumptions_or_contracts(self):
        bodies = (
            "    Suppose the answer is 1.\n    Let replacement (number) be 1.\n",
            "    Assume the answer is 1.\n    Let replacement (number) be 1.\n",
            "    On success, 1 is 2.\n    Let replacement (number) be 1.\n",
            "    This verb works only when 1 is 2.\n    Let replacement (number) be 1.\n",
        )
        for body in bodies:
            with self.subTest(body=body):
                result = verify_candidate(self.intent, body, "welcome")
                self.assertFalse(result.proofs_hold)
                self.assertTrue(any("assumptions or contract clauses" in reason for reason in result.reasons))

    def test_candidate_cannot_omit_target_proof_results(self):
        from englishscript import compiler

        original_prove = compiler.prove_source
        calls = 0

        def omit_one_candidate_result(*args, **kwargs):
            nonlocal calls
            calls += 1
            results, rules, checker = original_prove(*args, **kwargs)
            if calls == 2:
                return results[:-1], rules, checker
            return results, rules, checker

        with patch.object(compiler, "prove_source", side_effect=omit_one_candidate_result):
            result = verify_candidate(self.intent, "    Let replacement (number) be 1.\n", "welcome")

        self.assertFalse(result.proofs_hold)
        self.assertIn("complete set of target proof obligations", result.reasons[0])

    def test_replacement_cannot_depend_on_a_false_helper_promise(self):
        source = '''To bump a count (number), giving (number):
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  On success, the answer is the count + 1.
  The answer is the count + 1.
To increment a count (number), giving (number):
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  On success, the answer is the count + 1.
  The answer is the count + 1.
The purpose of increment is "Count the next arrival.".'''
        body = "  Bump the count and let following be the result.\n  The answer is following."
        self.assertTrue(verify_candidate(source, body, "increment").proofs_hold)
        broken = source.replace("The answer is the count + 1.", "The answer is the count + 2.", 1)
        self.assertFalse(verify_candidate(broken, body, "increment").proofs_hold)

    def test_host_proposer_gets_only_target_context_and_returns_reviewable_source(self):
        seen = {}

        def proposer(context):
            seen.update(context)
            return "    Let replacement (number) be 1.\n"

        result = synthesize_candidate(self.intent, "welcome", proposer)

        self.assertTrue(result.proofs_hold, result.reasons)
        self.assertIn("To welcome:", result.source)
        self.assertNotIn("To decoy:", str(seen))
        self.assertNotIn("Let original", str(seen))
        self.assertIn("On success, 1 is 1.", seen["contracts"])
        json.dumps(seen)
        self.assertEqual(seen["target"], "welcome")
        self.assertEqual(seen["purpose"], "Greet the visitor.")
        self.assertEqual(seen["body_indentation"], "4")
        self.assertTrue(all(
            isinstance(value, str) or isinstance(value, list) and all(isinstance(item, str) for item in value)
            for value in seen.values()
        ))

    def test_proposer_failure_is_generic_and_does_not_leak_callback_details(self):
        def proposer(_context):
            raise RuntimeError("private token leaked here")

        result = synthesize_candidate(self.intent, "welcome", proposer)

        self.assertFalse(result.proofs_hold)
        self.assertNotIn("private token", " ".join(result.reasons))
        self.assertIn("proposer could not return", result.reasons[0])

    def test_synthesis_refuses_missing_target_before_calling_proposer(self):
        calls = []

        def proposer(_context):
            calls.append(True)
            return "    Let replacement (number) be 1.\n"

        result = synthesize_candidate(self.intent, "missing", proposer)

        self.assertFalse(result.proofs_hold)
        self.assertFalse(calls)
        self.assertIn("no compiled purpose", result.reasons[0])


if __name__ == "__main__":
    unittest.main()
