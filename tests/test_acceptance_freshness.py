import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from englishscript._evolution import _accept_candidate, review_improvement


class ReviewAcceptanceFreshnessTests(unittest.TestCase):
    def test_spec_change_while_staging_refuses_acceptance(self):
        original = (
            "Let half (money) be purchase / 10.\n"
            "Let doubled (money) be half + half.\n"
            "The answer is doubled / 2.\n"
        )
        candidate = "The answer is 10% of the purchase.\n"
        spec = {
            "inputs": [{"name": "purchase", "type": "money", "bound": "at least $0"}],
            "return_type": "money",
            "proof_conds": ["the answer is at least $0", "the answer is at most 20% of the purchase"],
            "cases": [{"purchase": 100}, {"purchase": 800}],
            "rounds": 3,
            "iterations": 10,
        }
        fast_measurement = {
            "method": "test paired measurement",
            "rounds": 3,
            "iterations_per_case_per_round": 10,
            "case_count": 2,
            "calls_per_implementation_per_round": 20,
            "original_ns_per_case_median": 10.0,
            "candidate_ns_per_case_median": 5.0,
            "original_ns_per_case_samples": [10.0] * 3,
            "candidate_ns_per_case_samples": [5.0] * 3,
            "observed_speedup": 2.0,
            "candidate_measured_faster": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original_path = root / "original.english"
            candidate_path = root / "candidate.english"
            spec_path = root / "review.json"
            original_path.write_text(original, encoding="utf-8")
            candidate_path.write_text(candidate, encoding="utf-8")
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            with patch("englishscript._evolution._benchmark_pair", return_value=fast_measurement):
                review = review_improvement(
                    original, candidate, spec["inputs"], spec["return_type"], spec["proof_conds"], spec["cases"],
                    rounds=spec["rounds"], iterations=spec["iterations"], review_spec=spec,
                )
            self.assertTrue(review.accepted, review.reason)
            real_fsync = __import__("os").fsync

            def change_spec_after_staging(descriptor):
                spec["cases"] = [{"purchase": 30000}]
                spec_path.write_text(json.dumps(spec), encoding="utf-8")
                return real_fsync(descriptor)

            with patch("englishscript._evolution._benchmark_pair", return_value=fast_measurement), \
                    patch("englishscript._evolution.os.fsync", side_effect=change_spec_after_staging):
                applied, reason = _accept_candidate(
                    original_path, candidate_path, spec_path, original, candidate, spec, review,
                    review.review_sha256,
                )

            self.assertFalse(applied)
            self.assertIn("changed before acceptance", reason)
            self.assertEqual(original_path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
