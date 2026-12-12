import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript._compression import format_report, simplify_report


SOURCE = """To work out the total (number) of a cost (number) with a tax (number):
  The answer is cost + 0.
"""


class CompressionReportTests(unittest.TestCase):
    def test_candidate_is_read_only_and_independently_proved(self):
        report = simplify_report(SOURCE)
        self.assertFalse(report["rewrites_source"])
        self.assertFalse(report["finite_samples_used"])
        item = next(item for item in report["functions"] if item["name"] == "total")
        self.assertEqual(item["status"], "candidate")
        self.assertEqual(item["proposed"], "The answer is cost.")
        self.assertEqual(item["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertEqual(item["broken_promises"], [])
        self.assertIn("of a cost (number) with a tax (number)", SOURCE)

    def test_unsupported_division_and_locals_are_skipped(self):
        source = """To work out the quotient (number) of a top (number) over a bottom (number):
  The answer is top / bottom.

To work out the staged (number) of a value (number):
  Let the named amount be value + 0.
  The answer is the named amount.
"""
        report = simplify_report(source)
        skipped = {item["name"]: item for item in report["functions"]}
        self.assertEqual(skipped["quotient"]["status"], "skipped")
        self.assertEqual(skipped["staged"]["status"], "skipped")

    def test_other_empirical_comparisons_are_counted_not_used_as_proof(self):
        source = SOURCE + """
To work out the quotient (number) of a top (number) over a bottom (number):
  The answer is top / bottom.
"""
        report = simplify_report(source)
        total = next(item for item in report["functions"] if item["name"] == "total")
        self.assertEqual(total["status"], "candidate")
        self.assertEqual(total["verification"], "symbolically_proved_by_existing_behavior_diff")
        self.assertTrue(report["finite_samples_used"])
        self.assertGreater(report["finite_sample_cases_run"], 0)
        self.assertIn("samples never establish equivalence", format_report(report))

    def test_chapter_import_is_refused_before_source_resolution(self):
        source = """Use the Helpers chapter.
To work out the total (number) of a cost (number):
  The answer is cost + 0.
"""
        with tempfile.TemporaryDirectory() as directory:
            chapter_dir = Path(directory, "chapters")
            chapter_dir.mkdir()
            Path(chapter_dir, "Helpers.english").write_text(
                "\nTo work out the total (number) of a cost (number):\n  The answer is cost + 0.\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "refuses chapter imports"):
                simplify_report(source, folder=directory)

    def test_source_size_is_bounded_before_compile(self):
        with self.assertRaisesRegex(ValueError, "1,000,000-byte limit"):
            simplify_report(" " * 1_000_001)

    def test_budget_limit_is_explicitly_inconclusive(self):
        report = simplify_report(SOURCE, budget=1)
        item = next(item for item in report["functions"] if item["name"] == "total")
        self.assertEqual(item["status"], "search_truncated")
        self.assertTrue(item["search_truncated"])

    def test_cli_rejects_ignored_combinations(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "total.english")
            path.write_text(SOURCE, encoding="utf-8")
            for extra in (("--samples", "500"), ("--seed", "0"), ("--prove",), ("--lint",), ("--style", "mixed"),
                          ("--describe",), ("--certificate",), ("--mine-specs", str(path)),
                          ("--synthesize", str(path), "--candidate", str(path), "--target", "total")):
                with self.subTest(extra=extra):
                    proc = subprocess.run(
                        [sys.executable, "-m", "englishscript", "--simplify", str(path), *extra],
                        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1],
                        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_real_cli_is_read_only_and_reports_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "total.english")
            path.write_text(SOURCE, encoding="utf-8")
            before = path.read_bytes()
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "--simplify", str(path), "--json"],
                capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1],
                env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["rewrites_source"])
            self.assertEqual(report["functions"][0]["status"], "candidate")
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
