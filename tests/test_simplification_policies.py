import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript._compression import format_report, simplify_report


class SimplificationPoliciesTests(unittest.TestCase):
    def test_removes_unused_let_and_chained_unused_lets(self):
        source = """To work out the total (number) of a cost (number):
  Let the first spare be cost + 5.
  Let the second spare be the first spare * 2.
  The answer is cost.
"""
        report = simplify_report(source)
        item = report["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_unused_let_removed")
        self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertEqual(item["broken_promises"], [])
        self.assertEqual(
            item["source_preview"],
            "To work out the total (number) of a cost (number):\n  The answer is cost.\n",
        )
        self.assertIn("unused local value removed", format_report(report))

    def test_keeps_used_let_while_removing_sibling_unused_let(self):
        source = """To work out the total (number) of a cost (number):
  Let the doubled be cost + cost.
  Let the spare be cost + 1.
  The answer is the doubled.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertIn("Let the doubled be cost + cost.", item["source_preview"])
        self.assertNotIn("spare", item["source_preview"])

    def test_refuses_to_remove_unused_let_that_can_fail(self):
        division_source = """To work out the safe (number) of a value (number):
  Let the risky be 10 / value.
  The answer is value.
"""
        refinement_source = """A positive count is a number that is at least 1.
To work out the checked (number) of a value (number):
  Let the verified (positive count) be value.
  The answer is value.
"""
        for src in (division_source, refinement_source):
            with self.subTest(src=src):
                item = simplify_report(src)["functions"][0]
                self.assertEqual(item["status"], "skipped")

    def test_keeps_let_referenced_by_inline_promise(self):
        source = """To work out the total (number) of a cost (number):
  This value works only when the cost is at least 0.
  Let the margin be cost + 1.
  In every case, the margin is at least 1.
  The answer is cost.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "skipped")

    def test_simplifies_check_entailed_by_precondition_preserving_postcondition(self):
        source = """To work out the fee (number) of an amount (number):
  This value works only when the amount is at least 10.
  By the end, the answer is at least 0.
  If the amount is at least 0:
    The answer is 5.
  Otherwise:
    The answer is 0.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertEqual(item["broken_promises"], [])
        self.assertEqual(
            item["source_preview"],
            "To work out the fee (number) of an amount (number):\n"
            "  This value works only when the amount is at least 10.\n"
            "  By the end, the answer is at least 0.\n"
            "  The answer is 5.\n",
        )

    def test_simplifies_nested_policy_conditions_and_dead_otherwise_if(self):
        source = """To work out the tier (number) of a score (number):
  If the score is at least 100 and the score is at least 50:
    If the score is at least 80:
      The answer is 3.
    Otherwise:
      The answer is 2.
  Otherwise if the score is at least 120:
    The answer is 9.
  Otherwise:
    The answer is 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_nested_conditions_simplified")
        self.assertEqual(
            item["source_preview"],
            "To work out the tier (number) of a score (number):\n"
            "  If the score is at least 100:\n"
            "    The answer is 3.\n"
            "  Otherwise:\n"
            "    The answer is 1.\n",
        )

    def test_collapses_nested_if_matching_outer_otherwise(self):
        source = """To work out the flat (number) of a score (number):
  If the score is at least 100:
    If the score is at least 50:
      The answer is 1.
    Otherwise:
      The answer is 2.
  Otherwise:
    The answer is 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(
            item["source_preview"],
            "To work out the flat (number) of a score (number):\n  The answer is 1.\n",
        )

    def test_simplifies_sequential_guard_and_redundant_or_clause(self):
        source = """To work out the badge (number) of a score (number):
  If the score is at least 100 or the score is at least 50:
    The answer is 3.
  If the score is at least 75:
    The answer is 9.
  The answer is 1.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(
            item["source_preview"],
            "To work out the badge (number) of a score (number):\n"
            "  If the score is at least 50:\n"
            "    The answer is 3.\n"
            "  The answer is 1.\n",
        )

    def test_preserves_between_clause_while_dropping_redundant_conjunct(self):
        source = """To work out the bracket (number) of a value (number):
  If the value is between 10 and 20 and the value is at least 5:
    The answer is 1.
  Otherwise:
    The answer is 0.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_redundant_check_removed")
        self.assertIn("If the value is between 10 and 20:", item["source_preview"])
        self.assertNotIn("at least 5", item["source_preview"])

    def test_simplifies_closed_policy_redundant_rule_and_clause(self):
        redundant_rule_source = """EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  However, if the person's amount is less than $100, the answer is yes.
  If the person's amount is less than $150, the answer is yes.
  Normally, the answer is no.
"""
        item = simplify_report(redundant_rule_source)["functions"][0]
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["transformation"], "proved_policy_simplified")
        self.assertEqual(
            item["source_preview"],
            "EnglishScript 1.28.\n"
            "A person has an amount (USD).\n"
            "Policy for whether eligible of a person:\n"
            "  If the person's amount is less than $150, the answer is yes.\n"
            "  Normally, the answer is no.\n",
        )

        redundant_clause_source = """EnglishScript 1.28.
A person has an amount (USD).
Policy for the rate (number) of a person:
  However, if the person's amount is at least $200, the answer is 10.
  If the person's amount is less than $200 and the person's amount is at least $100, the answer is 5.
  Normally, the answer is 0.
"""
        clause_item = simplify_report(redundant_clause_source)["functions"][0]
        self.assertEqual(clause_item["status"], "candidate")
        self.assertEqual(clause_item["transformation"], "proved_redundant_check_removed")
        self.assertIn("If the person's amount is at least $100, the answer is 5.", clause_item["source_preview"])
        self.assertNotIn("less than $200", clause_item["source_preview"])

    def test_refuses_policy_with_refusal_rule(self):
        source = """EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  Refuse when the person's amount is more than $200 because "Blocked".
  If the person's amount is less than $100, the answer is no.
  Normally, the answer is no.
"""
        item = simplify_report(source)["functions"][0]
        self.assertEqual(item["status"], "skipped")
        self.assertIn("refusal", item["reason"])

    def test_cli_simplify_handles_nested_policy_without_modifying_file(self):
        source = """To work out the fee (number) of an amount (number):
  This value works only when the amount is at least 10.
  Let the spare be amount + 1.
  If the amount is at least 0:
    The answer is 5.
  Otherwise:
    The answer is 0.
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "fee.english")
            path.write_text(source, encoding="utf-8")
            before = path.read_bytes()
            repo = Path(__file__).resolve().parents[1]
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "--simplify", str(path), "--json"],
                capture_output=True, text=True, cwd=repo,
                env={**os.environ, "PYTHONPATH": str(repo)},
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads(proc.stdout)
            item = report["functions"][0]
            self.assertEqual(item["status"], "candidate")
            self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
            self.assertNotIn("spare", item["source_preview"])
            self.assertIn("The answer is 5.", item["source_preview"])
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
