import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import EnglishError
from englishscript._compression import format_report, simplify_report


CONTRADICTORY_BRANCH = """To work out the outcome (number) of a value (number):
  If the value is less than 0 and the value is at least 0:
    The answer is 1.
  Otherwise:
    The answer is value.
"""


class ProvenSimplificationTests(unittest.TestCase):
    def test_repeated_pure_branch_is_removed_after_symbolic_equivalence_check(self):
        source = """To work out the outcome (number) of a value (number):
  If the value is less than 0:
    The answer is value + 1.
  Otherwise:
    The answer is value + 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_repeated_branch_removed")
        self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertIn("The answer is (value + 1).", item["source_preview"])
        self.assertIn("duplicate pure branch removed", format_report(simplify_report(source)))

    def test_unequal_reachable_branches_are_not_removed(self):
        source = """To work out the outcome (number) of a value (number):
  If the value is less than 0:
    The answer is value + 1.
  Otherwise:
    The answer is value - 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "skipped")
        self.assertIn("exactly one unreachable branch", item["reason"])

    def test_effectful_branch_is_rejected(self):
        source = """To work out the outcome (number) of a value (number):
  If the value is less than 0:
    Say the value.
    The answer is value.
  Otherwise:
    The answer is value.
"""
        with self.assertRaisesRegex(EnglishError, "can't say anything"):
            simplify_report(source)

    def test_unsatisfiable_branch_is_removed_after_symbolic_equivalence_check(self):
        report = simplify_report(CONTRADICTORY_BRANCH)
        item = next(item for item in report["functions"] if item["name"] == "outcome")
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_unreachable_branch_removed")
        self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertEqual(item["source_preview"], "To work out the outcome (number) of a value (number):\n  The answer is value.\n")
        self.assertIn("proved unreachable branch removed", format_report(report))

    def test_constant_true_branch_removes_unreachable_otherwise(self):
        source = """To work out the outcome (number) of a value (number):
  If 1 is 1:
    The answer is value + 1.
  Otherwise:
    The answer is value - 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertIn("The answer is (value + 1).", item["source_preview"])

    def test_reachable_branches_are_not_pruned(self):
        source = """To work out the outcome (number) of a value (number):
  If the value is less than 0:
    The answer is 0 - the value.
  Otherwise:
    The answer is value.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "skipped")
        self.assertIn("exactly one unreachable branch", item["reason"])

    def test_non_returning_branch_is_refused(self):
        source = """To work out the outcome (number) of a value (number):
  If the value is less than 0 and the value is at least 0:
    Let the interim be 1.
    The answer is 1.
  Otherwise:
    The answer is value.
"""
        report = simplify_report(source)
        item = next(item for item in report["functions"] if item["name"] == "outcome")
        self.assertEqual(item["status"], "skipped")
        self.assertIn("pure, supported numeric returns", item["reason"])

    def test_public_cli_reports_proof_without_rewriting_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "outcome.english")
            path.write_text(CONTRADICTORY_BRANCH, encoding="utf-8")
            before = path.read_bytes()
            repo = Path(__file__).resolve().parents[1]
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "--simplify", str(path), "--json"],
                capture_output=True,
                text=True,
                cwd=repo,
                env={**os.environ, "PYTHONPATH": str(repo)},
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads(proc.stdout)
            item = next(item for item in report["functions"] if item["name"] == "outcome")
            self.assertEqual(item["status"], "candidate")
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
