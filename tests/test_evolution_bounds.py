import unittest
from unittest.mock import patch

from englishscript._evolution import review_improvement
from englishscript._verified_calculation import _build_input_checker, _calculation_source
from englishscript.pgre import _extract_input_specs


class EvolutionBoundsTests(unittest.TestCase):
    inputs = [{"name": "purchase", "type": "money", "bound": "at least $0"}]
    original = (
        "Let half (money) be purchase / 10.\n"
        "Let doubled (money) be half + half.\n"
        "The answer is doubled / 2."
    )
    candidate = "The answer is 10% of the purchase."

    def test_input_checker_accepts_in_domain_and_rejects_out_of_domain(self):
        specs, error = _extract_input_specs(self.inputs)
        self.assertIsNone(error)
        source = _calculation_source(self.original, specs, "money", [], "")
        check_inputs = _build_input_checker(source)
        check_inputs({"purchase": 250})
        with self.assertRaisesRegex(ValueError, "does not satisfy"):
            check_inputs({"purchase": -1})

    def test_measured_review_rejects_out_of_domain_case_before_timing(self):
        cases = [{"purchase": -1}]
        with patch("englishscript._evolution._benchmark_pair") as benchmark:
            review = review_improvement(
                self.original, self.candidate, self.inputs, "money", [], cases,
                rounds=3, iterations=1,
            )

        self.assertFalse(review.accepted)
        self.assertIn("does not satisfy", review.reason)
        self.assertEqual(review.benchmark["status"], "not-run")
        benchmark.assert_not_called()


if __name__ == "__main__":
    unittest.main()
