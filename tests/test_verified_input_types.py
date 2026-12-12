from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
import unittest
from unittest.mock import patch

from englishscript._evolution import review_improvement
from englishscript._verified_calculation import verify_candidate_calculation


class VerifiedHostInputTypeTests(unittest.TestCase):
    def make(self, source, inputs, return_type, conditions=(), type_prelude=""):
        calculation, error = verify_candidate_calculation(
            source, inputs, return_type, list(conditions), type_prelude=type_prelude
        )
        self.assertIsNone(error)
        return calculation

    def test_proved_boolean_partition_rejects_values_outside_declared_domain(self):
        calculation = self.make(
            "If the flag is yes:\n  The answer is 1.\nOtherwise:\n  The answer is 0.",
            [{"name": "flag", "type": "yes or no"}],
            "number",
            ["the answer is at most 1"],
        )
        self.assertEqual(calculation.evaluator({"flag": True}), Fraction(1))
        self.assertEqual(calculation.evaluator({"flag": False}), Fraction(0))
        for invalid in (None, "yes", "", 1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculation.evaluator({"flag": invalid})

    def test_exact_numeric_inputs_are_preserved_and_boolean_or_text_are_rejected(self):
        calculation = self.make(
            "The answer is amount.",
            [{"name": "amount", "type": "number"}],
            "number",
            ["the answer is amount"],
        )
        self.assertEqual(calculation.evaluator({"amount": 7}), Fraction(7))
        self.assertEqual(calculation.evaluator({"amount": Fraction(2, 3)}), Fraction(2, 3))
        self.assertEqual(calculation.evaluator({"amount": Decimal("1.25")}), Fraction(5, 4))
        self.assertEqual(calculation.evaluator({"amount": 0.1}), Fraction(1, 10))
        for invalid in (True, "2", float("inf")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculation.evaluator({"amount": invalid})

    def test_calendar_date_requires_date_object_and_rejects_datetime_and_strings(self):
        calculation = self.make(
            "The answer is start.",
            [{"name": "start", "type": "date"}],
            "date",
            ["the answer is start"],
        )
        today = date(2026, 12, 12)
        self.assertEqual(calculation.evaluator({"start": today}), today)
        for invalid in (datetime(2026, 12, 12), "2026-12-12", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculation.evaluator({"start": invalid})

    def test_choice_input_is_checked_and_normalized_to_declared_display(self):
        calculation = self.make(
            "If the mood is calm:\n  The answer is 1.\n"
            "Otherwise if the mood is alert:\n  The answer is 2.\n"
            "Otherwise:\n  The answer is 3.",
            [{"name": "mood", "type": "mood"}],
            "number",
            ["the answer is at most 3"],
            "A mood is one of calm, alert or fierce.",
        )
        self.assertEqual(calculation.evaluator({"mood": "ALERT"}), Fraction(2))
        self.assertEqual(calculation.evaluator({"mood": "fierce"}), Fraction(3))
        for invalid in ("purple", None, 1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculation.evaluator({"mood": invalid})

    def test_proved_refinement_is_enforced_on_every_host_call(self):
        calculation = self.make(
            "The answer is score.",
            [{"name": "score", "type": "grade"}],
            "number",
            ["the answer is at most 5"],
            "A grade is a whole number between 1 and 5.",
        )
        for score in (1, 3, 5):
            self.assertEqual(calculation.evaluator({"score": score}), score)
        for invalid in (0, 6, Fraction(5, 2), None, True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculation.evaluator({"score": invalid})

    def test_optimizer_rejects_wrong_typed_case_before_benchmark_timing(self):
        with patch("englishscript._evolution._benchmark_pair") as benchmark:
            review = review_improvement(
                "The answer is amount + 0.",
                "The answer is amount.",
                [{"name": "amount", "type": "number"}],
                "number",
                ["the answer is amount"],
                [{"amount": True}],
                rounds=3,
                iterations=1,
            )
        self.assertFalse(review.accepted)
        self.assertTrue(review.report.accepted)
        self.assertEqual(dict(review.benchmark), {"status": "not-run"})
        benchmark.assert_not_called()

    def test_none_is_accepted_only_for_optional_input_type(self):
        optional = self.make(
            "The answer is 1.", [{"name": "amount", "type": "number?"}], "number"
        )
        self.assertEqual(optional.evaluator({"amount": None}), Fraction(1))
        required = self.make(
            "The answer is 1.", [{"name": "amount", "type": "number"}], "number"
        )
        with self.assertRaises(ValueError):
            required.evaluator({"amount": None})


if __name__ == "__main__":
    unittest.main()
