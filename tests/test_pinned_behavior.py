import tempfile
import subprocess
import sys
import unittest
from pathlib import Path

from englishscript._regression import compare_pinned_baseline
from englishscript.describe import compute_ast_sha256
from englishscript.lexer import EnglishError


class PinnedBehaviorTests(unittest.TestCase):
    def _pin(self, source, folder=None):
        return "sha256:" + compute_ast_sha256(source, folder=folder)

    def test_pinned_baseline_reports_equivalent_workout_behavior(self):
        old = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n"
        )
        new = (
            "To work out the fare (USD) of a purchase (USD):\n"
            "  The answer is the purchase.\n"
        )
        result = compare_pinned_baseline(old, new, self._pin(old))
        self.assertEqual(result["status"], "no_behavior_change_found")
        self.assertTrue(result["baseline_verified"])
        fare = next(item for item in result["behavior"]["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "equivalent")

    def test_pinned_baseline_finds_symbolic_counterexample(self):
        old = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n"
        )
        new = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order + $1.\n"
        )
        result = compare_pinned_baseline(old, new, self._pin(old))
        self.assertEqual(result["status"], "behavior_changed")
        fare = next(item for item in result["behavior"]["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "changed")
        self.assertEqual(fare["method"], "symbolic")
        self.assertIn("inputs", fare["witness"])

    def test_pin_mismatch_refuses_before_comparison(self):
        old = 'To greet:\n  Say "hello".\n'
        changed_baseline = 'To greet:\n  Say "welcome".\n'
        new = 'To greet:\n  Say "hi".\n'
        with self.assertRaisesRegex(EnglishError, "does not match its pinned AST hash"):
            compare_pinned_baseline(changed_baseline, new, self._pin(old))

    def test_pin_covers_imported_baseline_chapters(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = "Use the rules chapter.\n"
            chapter = 'This chapter shares only respond.\nTo respond:\n  Say "approved".\n'
            (root / "rules.english").write_text(chapter, encoding="utf-8")
            pin = self._pin(old, root)
            (root / "rules.english").write_text(chapter.replace("approved", "declined"), encoding="utf-8")
            with self.assertRaisesRegex(EnglishError, "does not match its pinned AST hash"):
                compare_pinned_baseline(old, old, pin, old_folder=root, new_folder=root)

    def test_matching_procedure_is_inconclusive_not_proved(self):
        old = 'To greet:\n  Say "hello".\n'
        result = compare_pinned_baseline(old, old, self._pin(old))
        self.assertEqual(result["status"], "inconclusive")
        greet = next(item for item in result["behavior"]["compared"] if item["name"] == "greet")
        self.assertEqual(greet["status"], "skipped")

    def test_bad_pin_is_rejected(self):
        with self.assertRaisesRegex(EnglishError, "exactly 64 hexadecimal digits"):
            compare_pinned_baseline("", "", "sha256:bad")

    def test_empty_behavior_scope_is_inconclusive(self):
        source = 'Say "hello".\n'
        result = compare_pinned_baseline(source, source, self._pin(source))
        self.assertEqual(result["status"], "inconclusive")

    def test_empirical_no_difference_is_inconclusive_for_pinned_comparison(self):
        source = (
            "To work out the basket total (USD) of a basket (list of USD):\n"
            "  Let subtotal be $0.\n"
            "  For each amount in the basket:\n"
            "    Set subtotal to subtotal + amount.\n"
            "  The answer is subtotal.\n"
        )
        result = compare_pinned_baseline(source, source, self._pin(source), samples=8)
        basket = next(item for item in result["behavior"]["compared"] if item["name"] == "basket total")
        self.assertEqual(basket["method"], "empirical")
        self.assertEqual(basket["status"], "no_difference_found")
        self.assertEqual(result["status"], "inconclusive")

    def test_top_level_behavior_change_is_inconclusive(self):
        definition = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n"
        )
        old = definition + 'Say "approved".\n'
        new = definition + 'Say "declined".\n'
        result = compare_pinned_baseline(old, new, self._pin(old))
        self.assertEqual(result["status"], "inconclusive")
        self.assertFalse(result["uncompared_source_unchanged"])
        fare = next(item for item in result["behavior"]["compared"] if item["name"] == "fare")
        self.assertEqual(fare["status"], "equivalent")

    def test_pinned_comparison_requires_positive_samples(self):
        source = 'Say "hello".\n'
        for samples in (0, -1):
            with self.subTest(samples=samples):
                with self.assertRaisesRegex(EnglishError, "at least one empirical sample"):
                    compare_pinned_baseline(source, source, self._pin(source), samples=samples)

    def test_public_cli_verifies_pin_and_reports_behavior_change(self):
        old = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n"
        )
        new = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order + $1.\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_path = root / "old.english"
            new_path = root / "new.english"
            old_path.write_text(old, encoding="utf-8")
            new_path.write_text(new, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--diff", str(old_path),
                       str(new_path), "--baseline-pin", self._pin(old), "--json"]
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn('"baseline_verified": true', result.stdout)
        self.assertIn('"status": "behavior_changed"', result.stdout)

    def test_public_cli_rejects_empty_pin(self):
        source = 'Say "hello".\n'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_path = root / "old.english"
            new_path = root / "new.english"
            old_path.write_text(source, encoding="utf-8")
            new_path.write_text(source, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--diff", str(old_path),
                       str(new_path), "--baseline-pin", ""]
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly 64 hexadecimal digits", result.stderr)

    def test_public_cli_fails_closed_for_empirical_equality(self):
        source = (
            "To work out the basket total (USD) of a basket (list of USD):\n"
            "  Let subtotal be $0.\n"
            "  For each amount in the basket:\n"
            "    Set subtotal to subtotal + amount.\n"
            "  The answer is subtotal.\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_path = root / "old.english"
            new_path = root / "new.english"
            old_path.write_text(source, encoding="utf-8")
            new_path.write_text(source, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--diff", str(old_path),
                       str(new_path), "--baseline-pin", self._pin(source), "--samples", "8", "--json"]
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn('"status": "inconclusive"', result.stdout)
        self.assertIn('"method": "empirical"', result.stdout)

    def test_public_cli_fails_closed_for_top_level_behavior_change(self):
        definition = (
            "To work out the fare (USD) of an order (USD):\n"
            "  The answer is the order.\n"
        )
        old = definition + 'Say "approved".\n'
        new = definition + 'Say "declined".\n'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_path = root / "old.english"
            new_path = root / "new.english"
            old_path.write_text(old, encoding="utf-8")
            new_path.write_text(new, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--diff", str(old_path),
                       str(new_path), "--baseline-pin", self._pin(old), "--json"]
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn('"status": "behavior_changed"', result.stdout)
        self.assertIn('"uncompared_source_unchanged": false', result.stdout)

    def test_public_cli_rejects_zero_samples(self):
        source = 'Say "hello".\n'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_path = root / "old.english"
            new_path = root / "new.english"
            old_path.write_text(source, encoding="utf-8")
            new_path.write_text(source, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--diff", str(old_path),
                       str(new_path), "--baseline-pin", self._pin(source), "--samples", "0"]
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--samples must be a positive whole number", result.stderr)


if __name__ == "__main__":
    unittest.main()
