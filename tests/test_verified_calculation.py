from dataclasses import FrozenInstanceError
from fractions import Fraction
import builtins
import unittest
from unittest.mock import patch

from englishscript import compiler
from englishscript._verified_calculation import VerifiedCalculation, verify_candidate_calculation


class VerifiedCalculationTests(unittest.TestCase):
    def make_calculation(self, source="subtotal divided by 4", proof_conds=None):
        return verify_candidate_calculation(
            source,
            [{"name": "subtotal", "type": "number", "bound": "at least 0"}],
            "number",
            proof_conds or ["the answer is at most subtotal"],
        )

    def test_verifies_and_evaluates_exactly(self):
        calculation, error = self.make_calculation()

        self.assertIsNone(error)
        self.assertIsInstance(calculation, VerifiedCalculation)
        self.assertEqual(calculation.evaluator({"subtotal": 601}), Fraction(601, 4))
        self.assertEqual(calculation.proof_summary["status"], "holds")
        self.assertGreaterEqual(calculation.proof_summary["checked"], 2)
        self.assertEqual(calculation.contract.params[0].name, "subtotal")
        self.assertEqual(calculation.contract.params[0].type, "number")
        self.assertEqual(type(calculation.contract.postcondition).__name__, "SCmp")
        with self.assertRaises(FrozenInstanceError):
            calculation.contract.params[0].name = "other"

    def test_calculation_and_proof_summary_are_immutable(self):
        calculation, error = self.make_calculation()

        self.assertIsNone(error)
        with self.assertRaises(FrozenInstanceError):
            calculation.source = "changed"
        with self.assertRaises(TypeError):
            calculation.proof_summary["status"] = "fails"
        with self.assertRaises(TypeError):
            calculation.proof_summary["obligations"][0]["status"] = "fails"

    def test_unknown_proof_is_rejected(self):
        calculation, error = verify_candidate_calculation(
            "subtotal divided by years",
            [
                {"name": "subtotal", "type": "number", "bound": "at least 0"},
                {"name": "years", "type": "number", "bound": "at least 1"},
            ],
            "number",
            ["the answer is at most subtotal"],
        )

        self.assertIsNone(calculation)
        self.assertIn("I can't tell", error)

    def test_input_bound_is_checked_at_evaluation(self):
        calculation, error = self.make_calculation()

        self.assertIsNone(error)
        with self.assertRaisesRegex(ValueError, "does not satisfy"):
            calculation.evaluator({"subtotal": -1})
        self.assertEqual(calculation.evaluator({"subtotal": 0}), Fraction(0))

    def test_candidate_never_uses_host_eval_or_exec(self):
        with patch.object(builtins, "eval", side_effect=AssertionError("eval called")), patch.object(
            builtins, "exec", side_effect=AssertionError("exec called")
        ):
            calculation, error = self.make_calculation()

        self.assertIsNone(error)
        self.assertEqual(calculation.evaluator({"subtotal": 8}), Fraction(2))

    def test_unsupported_world_effect_is_rejected(self):
        calculation, error = verify_candidate_calculation(
            "Ask the model whether subtotal is fair.\nThe answer is subtotal.",
            [{"name": "subtotal", "type": "number", "bound": "at least 0"}],
            "number",
            [],
        )

        self.assertIsNone(calculation)
        self.assertTrue(error)

    def test_proof_and_evaluator_use_fresh_compilers(self):
        original_compiler = compiler.Compiler
        compiler_instances = []

        def create_compiler(*args, **kwargs):
            instance = original_compiler(*args, **kwargs)
            compiler_instances.append(instance)
            return instance

        with patch.object(compiler, "Compiler", side_effect=create_compiler):
            calculation, error = self.make_calculation()

        self.assertIsNone(error)
        self.assertGreaterEqual(len(compiler_instances), 2)
        self.assertEqual(len({id(instance) for instance in compiler_instances}), len(compiler_instances))
        self.assertEqual(calculation.evaluator({"subtotal": 20}), Fraction(5))


if __name__ == "__main__":
    unittest.main()
