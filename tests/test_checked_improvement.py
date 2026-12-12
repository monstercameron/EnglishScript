import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from englishscript.__main__ import main
from englishscript._evolution import _review_sha256, review_improvement


class CheckedImprovementTests(unittest.TestCase):
    inputs = [{"name": "purchase", "type": "money", "bound": "at least $0"}]
    proof_conds = [
        "the answer is at least $0",
        "the answer is at most 20% of the purchase",
    ]
    original = (
        "Let half (money) be purchase / 10.\n"
        "Let doubled (money) be half + half.\n"
        "The answer is doubled / 2.\n"
    )
    candidate = "The answer is 10% of the purchase.\n"
    cases = [{"purchase": 100}, {"purchase": 800}, {"purchase": 12500}]

    def spec(self):
        return {
            "inputs": self.inputs,
            "return_type": "money",
            "proof_conds": self.proof_conds,
            "cases": self.cases,
            "rounds": 5,
            "iterations": 1000,
        }

    def timer_values(self, sessions, candidate_faster=True):
        values = []
        now = 0
        for _ in range(sessions):
            for round_number in range(1, 6):
                order = ("original", "candidate")
                if round_number % 2:
                    order = tuple(reversed(order))
                for name in order:
                    faster = candidate_faster
                    duration = 500 if (name == "candidate") == faster else 1000
                    values.append(now)
                    now += duration
                    values.append(now)
        return values

    def test_main_cli_reviews_then_accepts_the_exact_digest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original_path = root / "original.english"
            candidate_path = root / "candidate.english"
            spec_path = root / "review.json"
            original_path.write_text(self.original, encoding="utf-8")
            candidate_path.write_text(self.candidate, encoding="utf-8")
            spec_path.write_text(json.dumps(self.spec()), encoding="utf-8")

            output = io.StringIO()
            with patch("englishscript._evolution.time.perf_counter_ns",
                       side_effect=iter(self.timer_values(1)).__next__), contextlib.redirect_stdout(output):
                code = main(["improve", str(original_path), str(candidate_path), "--spec", str(spec_path), "--json"])
            first_report = json.loads(output.getvalue())

            self.assertEqual(code, 0)
            self.assertTrue(first_report["accepted"])
            self.assertFalse(first_report["applied"])
            self.assertEqual(first_report["proof"]["unbounded_equivalence"], "proved")
            self.assertIn("all values permitted by each declared input type", first_report["input_scope"]["equivalence"])
            self.assertIn("cannot authenticate reviewer identity", first_report["reviewer_limits"])
            self.assertEqual(len(first_report["review_sha256"]), 64)
            self.assertIsNone(first_report["pinned_sha256"])
            self.assertEqual(original_path.read_text(encoding="utf-8"), self.original)

            output = io.StringIO()
            with patch("englishscript._evolution.time.perf_counter_ns",
                       side_effect=iter(self.timer_values(2)).__next__), contextlib.redirect_stdout(output):
                code = main([
                    "improve", str(original_path), str(candidate_path), "--spec", str(spec_path),
                    "--accept", first_report["review_sha256"], "--json",
                ])
            accepted_report = json.loads(output.getvalue())

            self.assertEqual(code, 0)
            self.assertTrue(accepted_report["accepted"])
            self.assertTrue(accepted_report["applied"])
            self.assertEqual(accepted_report["pinned_sha256"], accepted_report["candidate_sha256"])
            self.assertEqual(accepted_report["review_sha256"], first_report["review_sha256"])
            self.assertEqual(original_path.read_text(encoding="utf-8"), self.candidate)
            self.assertEqual(candidate_path.read_text(encoding="utf-8"), self.candidate)

    def test_bounded_only_equivalence_cannot_be_accepted_or_overwrite_source(self):
        original = "The answer is x * 2.\n"
        candidate = "The answer is 6.\n"
        inputs = [{"name": "x", "type": "number", "bounds": ["at least 3", "at most 3"]}]
        spec = {
            "inputs": inputs,
            "return_type": "number",
            "proof_conds": [],
            "cases": [{"x": 3}],
            "rounds": 3,
            "iterations": 10,
        }
        bounded = review_improvement(
            original, candidate, inputs, "number", [], spec["cases"], rounds=3,
            iterations=10, review_spec=spec,
        )
        self.assertFalse(bounded.accepted)
        self.assertEqual(bounded.report.proof_summary["equivalence"],
                         "not proved over all values in the declared types")
        self.assertEqual(bounded.report.proof_summary["bounded_equivalence"],
                         "proved only under explicit specification bounds")
        self.assertEqual(bounded.report.proof_summary["unbounded_equivalence"], "not proved")
        self.assertIn("only under the specification bounds", bounded.reason)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original_path = root / "original.english"
            candidate_path = root / "candidate.english"
            spec_path = root / "review.json"
            original_path.write_text(original, encoding="utf-8")
            candidate_path.write_text(candidate, encoding="utf-8")
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            digest = _review_sha256(original, candidate, spec)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([
                    "improve", str(original_path), str(candidate_path), "--spec", str(spec_path),
                    "--accept", digest, "--json",
                ])
            report = json.loads(output.getvalue())

            self.assertEqual(code, 1)
            self.assertFalse(report["accepted"])
            self.assertFalse(report["applied"])
            self.assertEqual(report["proof"]["equivalence"],
                             "not proved over all values in the declared types")
            self.assertEqual(report["proof"]["bounded_equivalence"],
                             "proved only under explicit specification bounds")
            self.assertEqual(report["proof"]["unbounded_equivalence"], "not proved")
            self.assertEqual(original_path.read_text(encoding="utf-8"), original)

    def test_main_cli_refuses_a_review_digest_after_spec_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original_path = root / "original.english"
            candidate_path = root / "candidate.english"
            spec_path = root / "review.json"
            original_path.write_text(self.original, encoding="utf-8")
            candidate_path.write_text(self.candidate, encoding="utf-8")
            old_spec = self.spec()
            spec_path.write_text(json.dumps(old_spec), encoding="utf-8")
            digest = _review_sha256(self.original, self.candidate, old_spec)
            changed_spec = dict(old_spec, cases=[{"purchase": 30000}])
            spec_path.write_text(json.dumps(changed_spec), encoding="utf-8")

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([
                    "improve", str(original_path), str(candidate_path), "--spec", str(spec_path),
                    "--accept", digest, "--json",
                ])
            report = json.loads(output.getvalue())

            self.assertEqual(code, 1)
            self.assertFalse(report["accepted"])
            self.assertFalse(report["applied"])
            self.assertIn("does not match", report["reason"])
            self.assertEqual(original_path.read_text(encoding="utf-8"), self.original)

    def test_main_cli_refuses_replaced_baseline_or_candidate(self):
        for changed_file in ("original", "candidate"):
            with self.subTest(changed_file=changed_file), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                original_path = root / "original.english"
                candidate_path = root / "candidate.english"
                spec_path = root / "review.json"
                original_path.write_text(self.original, encoding="utf-8")
                candidate_path.write_text(self.candidate, encoding="utf-8")
                spec = self.spec()
                spec_path.write_text(json.dumps(spec), encoding="utf-8")
                digest = _review_sha256(self.original, self.candidate, spec)
                changed_path = original_path if changed_file == "original" else candidate_path
                changed_source = changed_path.read_text(encoding="utf-8") + "\n"
                changed_path.write_text(changed_source, encoding="utf-8")

                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = main([
                        "improve", str(original_path), str(candidate_path), "--spec", str(spec_path),
                        "--accept", digest, "--json",
                    ])
                report = json.loads(output.getvalue())

                self.assertEqual(code, 1)
                self.assertFalse(report["accepted"])
                self.assertFalse(report["applied"])
                self.assertIn("does not match", report["reason"])
                self.assertEqual(changed_path.read_text(encoding="utf-8"), changed_source)

    def test_mocked_measurements_deterministically_refuse_a_slower_candidate(self):
        clock = iter(self.timer_values(1, candidate_faster=False))
        with patch("englishscript._evolution.time.perf_counter_ns", side_effect=clock.__next__):
            review = review_improvement(
                self.original, self.candidate, self.inputs, "money", self.proof_conds,
                self.cases, rounds=5, iterations=10,
            )

        self.assertFalse(review.accepted)
        self.assertIn("was not faster", review.reason)
        self.assertFalse(review.benchmark["candidate_measured_faster"])
        self.assertEqual(review.report.proof_summary["equivalence"], "proved")

    def test_real_measurement_evidence_is_reported_without_a_timing_outcome_assumption(self):
        review = review_improvement(
            self.original, self.candidate, self.inputs, "money", self.proof_conds,
            self.cases, rounds=3, iterations=50,
        )

        self.assertEqual(review.benchmark["method"], "perf_counter_ns paired repeated evaluator runs")
        self.assertEqual(review.benchmark["rounds"], 3)
        self.assertEqual(len(review.benchmark["original_ns_per_case_samples"]), 3)
        self.assertEqual(len(review.benchmark["candidate_ns_per_case_samples"]), 3)
        self.assertGreater(review.benchmark["original_ns_per_case_median"], 0)
        self.assertGreater(review.benchmark["candidate_ns_per_case_median"], 0)


if __name__ == "__main__":
    unittest.main()
