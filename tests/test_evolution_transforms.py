import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from englishscript.__main__ import main
from englishscript._evolution import verify_optimization


class EvolutionTransformTests(unittest.TestCase):
    def timer_values(self, sessions, rounds=5, candidate_faster=True):
        values = []
        now = 0
        for _ in range(sessions):
            for round_number in range(1, rounds + 1):
                order = ("original", "candidate")
                if round_number % 2:
                    order = tuple(reversed(order))
                for name in order:
                    duration = 500 if (name == "candidate") == candidate_faster else 1000
                    values.append(now)
                    now += duration
                    values.append(now)
        return values

    def test_accepts_piecewise_nested_branch_simplification(self):
        original = (
            "If the amount is at least $100:\n"
            "  If the amount is at least $50:\n"
            "    The answer is $10.\n"
            "  Otherwise:\n"
            "    The answer is $20.\n"
            "Otherwise if the amount is at least $150:\n"
            "  The answer is $30.\n"
            "Otherwise:\n"
            "  The answer is $0.\n"
        )
        candidate = (
            "If the amount is at least $100:\n"
            "  The answer is $10.\n"
            "Otherwise:\n"
            "  The answer is $0.\n"
        )
        report = verify_optimization(
            original, candidate,
            [{"name": "amount", "type": "money", "bound": "at least $0"}],
            "money",
            ["the answer is at least $0"],
        )
        self.assertTrue(report.accepted, report.reason)
        self.assertEqual(report.original_operations, 6)
        self.assertEqual(report.candidate_operations, 2)
        self.assertEqual(report.proof_summary["unbounded_equivalence"], "proved")

    def test_accepts_boolean_and_between_decision_optimizations(self):
        original = (
            "If the value is at least 10 and the value is at most 20 and the value is at least 0:\n"
            "  The answer is yes.\n"
            "Otherwise:\n"
            "  The answer is no.\n"
        )
        candidate = (
            "If the value is between 10 and 20:\n"
            "  The answer is yes.\n"
            "Otherwise:\n"
            "  The answer is no.\n"
        )
        report = verify_optimization(
            original, candidate,
            [{"name": "value", "type": "number"}],
            "yes or no",
            [],
        )
        self.assertTrue(report.accepted, report.reason)
        self.assertLess(report.candidate_operations, report.original_operations)

    def test_accepts_choice_set_and_text_branch_optimization(self):
        prelude = "A tier is one of basic, silver, or gold."
        original = (
            "If the tier is gold:\n"
            "  The answer is \"priority\".\n"
            "Otherwise if the tier is silver:\n"
            "  The answer is \"standard\".\n"
            "Otherwise:\n"
            "  The answer is \"standard\".\n"
        )
        candidate = (
            "If the tier is gold:\n"
            "  The answer is \"priority\".\n"
            "Otherwise:\n"
            "  The answer is \"standard\".\n"
        )
        report = verify_optimization(
            original, candidate,
            [{"name": "tier", "type": "tier"}],
            "text",
            [],
            type_prelude=prelude,
        )
        self.assertTrue(report.accepted, report.reason)
        self.assertLess(report.candidate_operations, report.original_operations)

    def test_rejects_inequivalent_boolean_or_choice_branch(self):
        bool_report = verify_optimization(
            "If the score is at least 10:\n  The answer is yes.\nOtherwise:\n  The answer is no.\n",
            "If the score is at least 20:\n  The answer is yes.\nOtherwise:\n  The answer is no.\n",
            [{"name": "score", "type": "number"}],
            "yes or no",
            [],
        )
        self.assertFalse(bool_report.accepted)
        self.assertIn("results differ", bool_report.reason)

        choice_report = verify_optimization(
            "If the tier is gold:\n  The answer is \"priority\".\nOtherwise:\n  The answer is \"standard\".\n",
            "If the tier is silver:\n  The answer is \"priority\".\nOtherwise:\n  The answer is \"standard\".\n",
            [{"name": "tier", "type": "tier"}],
            "text",
            [],
            type_prelude="A tier is one of basic, silver, or gold.",
        )
        self.assertFalse(choice_report.accepted)
        self.assertIn("results differ", choice_report.reason)

    def test_accepts_abs_and_minmax_rewrites(self):
        abs_report = verify_optimization(
            "If the value is less than 0:\n  The answer is 0 - value.\nOtherwise:\n  The answer is value.\n",
            "The answer is the absolute value of value.\n",
            [{"name": "value", "type": "number"}],
            "number",
            ["the answer is at least 0"],
        )
        self.assertTrue(abs_report.accepted, abs_report.reason)
        self.assertEqual(abs_report.original_operations, 3)
        self.assertEqual(abs_report.candidate_operations, 1)

        min_report = verify_optimization(
            "If the value is at most 100:\n  The answer is value.\nOtherwise:\n  The answer is 100.\n",
            "The answer is the smaller of value and 100.\n",
            [{"name": "value", "type": "number"}],
            "number",
            ["the answer is at most 100"],
        )
        self.assertTrue(min_report.accepted, min_report.reason)
        self.assertEqual(min_report.original_operations, 2)
        self.assertEqual(min_report.candidate_operations, 1)

    def test_accepts_proved_helper_workout_inlining_and_rejects_weak_helper(self):
        strong_prelude = (
            "To work out the markup (money) of an amount (money):\n"
            "  This value never fails.\n"
            "  By the end, the answer is amount / 10.\n"
            "  Let half (money) be amount / 10.\n"
            "  Let doubled (money) be half + half.\n"
            "  The answer is doubled / 2.\n"
        )
        report = verify_optimization(
            "The answer is the markup of purchase.\n",
            "The answer is 10% of the purchase.\n",
            [{"name": "purchase", "type": "money", "bound": "at least $0"}],
            "money",
            ["the answer is at least $0"],
            type_prelude=strong_prelude,
        )
        self.assertTrue(report.accepted, report.reason)
        self.assertEqual(report.original_operations, 6)
        self.assertEqual(report.candidate_operations, 1)

        weak_prelude = (
            "To work out the markup (money) of an amount (money):\n"
            "  This value never fails.\n"
            "  By the end, the answer is at least $0.\n"
            "  The answer is $0.\n"
        )
        weak_report = verify_optimization(
            "The answer is the markup of purchase.\n",
            "The answer is 10% of the purchase.\n",
            [{"name": "purchase", "type": "money", "bound": "at least $0"}],
            "money",
            ["the answer is at least $0"],
            type_prelude=weak_prelude,
        )
        self.assertFalse(weak_report.accepted)
        self.assertIn("results differ", weak_report.reason)

    def test_cli_improve_reviews_and_accepts_piecewise_optimization(self):
        original = (
            "If the amount is at least $100:\n"
            "  If the amount is at least $50:\n"
            "    The answer is $10.\n"
            "  Otherwise:\n"
            "    The answer is $20.\n"
            "Otherwise:\n"
            "  The answer is $0.\n"
        )
        candidate = (
            "If the amount is at least $100:\n"
            "  The answer is $10.\n"
            "Otherwise:\n"
            "  The answer is $0.\n"
        )
        spec = {
            "inputs": [{"name": "amount", "type": "money", "bound": "at least $0"}],
            "return_type": "money",
            "proof_conds": ["the answer is at least $0"],
            "cases": [{"amount": 25}, {"amount": 100}, {"amount": 250}],
            "rounds": 5,
            "iterations": 200,
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            orig_path = root / "fee.english"
            cand_path = root / "fee_fast.english"
            spec_path = root / "spec.json"
            orig_path.write_text(original, encoding="utf-8")
            cand_path.write_text(candidate, encoding="utf-8")
            spec_path.write_text(json.dumps(spec), encoding="utf-8")

            out = io.StringIO()
            with patch("englishscript._evolution.time.perf_counter_ns",
                       side_effect=iter(self.timer_values(1)).__next__), contextlib.redirect_stdout(out):
                code = main(["improve", str(orig_path), str(cand_path), "--spec", str(spec_path), "--json"])
            review = json.loads(out.getvalue())
            self.assertEqual(code, 0)
            self.assertTrue(review["accepted"])
            self.assertFalse(review["applied"])
            self.assertEqual(orig_path.read_text(encoding="utf-8"), original)

            out = io.StringIO()
            with patch("englishscript._evolution.time.perf_counter_ns",
                       side_effect=iter(self.timer_values(2)).__next__), contextlib.redirect_stdout(out):
                code = main([
                    "improve", str(orig_path), str(cand_path), "--spec", str(spec_path),
                    "--accept", review["review_sha256"], "--json",
                ])
            applied = json.loads(out.getvalue())
            self.assertEqual(code, 0)
            self.assertTrue(applied["accepted"])
            self.assertTrue(applied["applied"])
            self.assertEqual(orig_path.read_text(encoding="utf-8"), candidate)


if __name__ == "__main__":
    unittest.main()
