import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript.describe import compute_ast_sha256


class TransitiveBehaviorDiffTests(unittest.TestCase):
    def _project(self, folder, fare_expression):
        root = Path(folder)
        root.mkdir(parents=True)
        (root / "main.english").write_text("Use the rules chapter.\n", encoding="utf-8")
        (root / "rules.english").write_text("Use the details chapter.\n", encoding="utf-8")
        (root / "details.english").write_text(
            "To work out the fare (USD) of an order (USD):\n"
            f"  The answer is {fare_expression}.\n",
            encoding="utf-8",
        )
        return root

    def _diff(self, old_root, new_root, pin):
        return subprocess.run(
            [sys.executable, "-m", "englishscript", "--diff",
             str(old_root / "main.english"), str(new_root / "main.english"),
             "--baseline-pin", pin, "--json"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_detects_behavior_change_in_transitive_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = self._project(root / "old", "the order")
            new = self._project(root / "new", "the order + $1")
            source = (old / "main.english").read_text(encoding="utf-8")
            pin = "sha256:" + compute_ast_sha256(source, folder=old)

            result = self._diff(old, new, pin)

        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["baseline_verified"])
        self.assertEqual(report["status"], "behavior_changed")
        fare = next(item for item in report["behavior"]["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "changed")
        self.assertEqual(fare["method"], "symbolic")

    def test_cli_rejects_pinned_baseline_drift_in_transitive_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = self._project(root / "old", "the order")
            new = self._project(root / "new", "the order")
            source = (old / "main.english").read_text(encoding="utf-8")
            pin = "sha256:" + compute_ast_sha256(source, folder=old)
            (old / "details.english").write_text(
                "To work out the fare (USD) of an order (USD):\n"
                "  The answer is the order + $1.\n",
                encoding="utf-8",
            )

            result = self._diff(old, new, pin)

        self.assertEqual(result.returncode, 1)
        self.assertIn("does not match its pinned AST hash", json.loads(result.stdout)[0]["message"])
        self.assertNotIn('"baseline_verified": true', result.stdout)


if __name__ == "__main__":
    unittest.main()
