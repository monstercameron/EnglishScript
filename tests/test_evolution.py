import unittest
from unittest.mock import patch

from englishscript._evolution import OptimizationReport, _prove_equivalent, _source, verify_optimization
from englishscript.pgre import _extract_input_specs
from englishscript.prover import PathState
from englishscript.compiler import prove_source


class EvolutionTests(unittest.TestCase):
    inputs = [{"name": "purchase", "type": "money", "bound": "at least $0"}]
    promises = ["the answer is at least $0", "the answer is at most 20% of the purchase"]
    original = (
        "Let half (money) be purchase / 10.\n"
        "Let doubled (money) be half + half.\n"
        "The answer is doubled / 2."
    )
    optimized = "The answer is 10% of the purchase."

    def assess(self, candidate=None, original=None, promises=None):
        return verify_optimization(
            original if original is not None else self.original,
            candidate if candidate is not None else self.optimized,
            self.inputs,
            "money",
            promises if promises is not None else self.promises,
        )

    def test_accepts_proved_equivalent_rewrite_with_reduced_operation_count(self):
        report = self.assess()

        self.assertIsInstance(report, OptimizationReport)
        self.assertTrue(report.accepted, report.reason)
        self.assertEqual(report.proof_summary["backend"], "EnglishScript prover")
        self.assertEqual(report.proof_summary["equivalence"], "proved")
        self.assertEqual(report.proof_summary["original_guarantees"], 3)
        self.assertEqual(report.proof_summary["candidate_guarantees"], 3)
        self.assertEqual(report.original_operations, 5)
        self.assertEqual(report.candidate_operations, 1)
        self.assertEqual(len(report.candidate_sha256), 64)

    def test_rejects_behavior_change_even_when_guarantees_hold(self):
        report = self.assess("The answer is 20% of the purchase.")

        self.assertFalse(report.accepted)
        self.assertIn("results differ", report.reason)
        self.assertEqual(report.candidate_operations, 1)

    def test_rejects_candidate_that_weakens_the_contract(self):
        report = self.assess(
            "The answer is 20% of the purchase.",
            promises=self.promises + ["the answer is at most 10% of the purchase"],
        )

        self.assertFalse(report.accepted)
        self.assertIsNone(report.candidate_operations)
        self.assertIn("fails its verified contract", report.reason)

    def test_rejects_unknown_nonlinear_equivalence(self):
        report = self.assess("The answer is purchase * purchase.")

        self.assertFalse(report.accepted)
        self.assertIn("fails its verified contract", report.reason)

    def test_rejects_no_measurable_operation_reduction(self):
        report = self.assess(self.original)

        self.assertFalse(report.accepted)
        self.assertIn("does not reduce", report.reason)
        self.assertEqual(report.original_operations, report.candidate_operations)

    def test_rejects_control_flow_outside_the_counted_fragment(self):
        report = self.assess(
            "If the purchase is at least $1:\n"
            "  The answer is 10% of the purchase.\n"
            "Otherwise:\n"
            "  The answer is $0."
        )

        self.assertFalse(report.accepted)
        self.assertIn("operation count supports", report.reason)

    def test_rejects_effectful_candidate(self):
        report = self.assess("Ask the model whether the purchase is fair.\nThe answer is 10% of the purchase.")

        self.assertFalse(report.accepted)
        self.assertIsNotNone(report.reason)

    def assess_with_globals(self, original, candidate):
        return verify_optimization(
            original,
            candidate,
            self.inputs,
            "money",
            [],
            type_prelude="Let the tax be $2.\nLet the fee be $3.",
        )

    def test_distinct_global_values_cannot_alias_between_runs(self):
        report = self.assess_with_globals(
            "The answer is the purchase + the tax + the fee - the fee.",
            "The answer is the purchase + the fee.",
        )

        self.assertFalse(report.accepted)
        self.assertIn("results differ", report.reason)

    def test_same_repeated_global_reads_remain_correlated(self):
        report = self.assess_with_globals(
            "The answer is the purchase + the tax + the fee - the fee.",
            "The answer is the purchase + the tax.",
        )

        self.assertTrue(report.accepted, report.reason)

    def test_repeated_and_permuted_global_reads_preserve_identity(self):
        report = self.assess_with_globals(
            "The answer is the purchase + the tax + the fee + the tax - the tax.",
            "The answer is the purchase + the fee + the tax.",
        )

        self.assertTrue(report.accepted, report.reason)

    def test_locals_are_fresh_between_implementations(self):
        report = self.assess_with_globals(
            "Let scratch (money) be purchase + tax + fee - fee.\nThe answer is scratch.",
            "Let scratch (money) be purchase + tax.\nThe answer is scratch.",
        )

        self.assertTrue(report.accepted, report.reason)
        self.assertLess(report.candidate_operations, report.original_operations)

    def test_unknown_or_missing_sat_evidence_is_rejected(self):
        inputs = [{"name": "purchase", "type": "number"}]
        specs, error = _extract_input_specs(inputs)
        self.assertIsNone(error)
        paired = _source(
            "Let part (number) be purchase + purchase.\nThe answer is part + purchase.",
            "The answer is purchase + purchase + purchase.",
            specs,
            "number",
            [],
            "",
        )
        results, _, compiler = prove_source(paired)
        self.assertTrue(results)
        self.assertTrue(all(result.status == "holds" for result in results))
        original = compiler.workouts["original"]
        candidate = compiler.workouts["candidate"]
        for evidence in ((None, None), None):
            with patch.object(PathState, "check_sat", return_value=evidence):
                equivalent, reason = _prove_equivalent(compiler, original, candidate)

            self.assertFalse(equivalent)
            self.assertIn("definite SAT results", reason)


if __name__ == "__main__":
    unittest.main()
