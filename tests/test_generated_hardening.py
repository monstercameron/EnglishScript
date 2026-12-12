import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class GeneratedExampleHardeningTests(unittest.TestCase):
    def run_source(self, source, seed=7):
        with tempfile.TemporaryDirectory(prefix="es-generated-hardening-") as folder:
            path = Path(folder) / "case.english"
            path.write_text(source, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "englishscript", str(path), "--test", "--seed", str(seed)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=10,
            )

    def test_recursive_record_unique_witness_is_valid_and_reproducible(self):
        source = (
            "EnglishScript 1.8.\n"
            "A code is a whole number between 0 and 100.\n"
            "A badge has a code (code).\n"
            "No two badges may have the same code.\n"
            "A node is a record with a mark (badge) and an optional child (node, if any).\n"
            "For 4 generated cases with a n (node):\n"
            "  For example, n's optional child is nothing.\n"
        )
        first = self.run_source(source)
        second = self.run_source(source)
        self.assertEqual(first.returncode, 1, first.stdout + first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertIn("after 2 generated cases, seed 7; shrunk to minimal case", first.stdout)
        self.assertIn(
            "n = node(mark=badge(code=0), optional child=node(mark=badge(code=1), optional child=nothing))",
            first.stdout,
        )
        self.assertIn("0 held, 1 did not", first.stdout)

    def test_recursive_record_and_unique_generation_is_not_a_vacuous_pass(self):
        source = (
            "EnglishScript 1.8.\n"
            "A code is a whole number between 0 and 100.\n"
            "A badge has a code (code).\n"
            "No two badges may have the same code.\n"
            "A node is a record with a mark (badge) and an optional child (node, if any).\n"
            "For 10 generated cases with a n (node):\n"
            "  For example, n's mark's code is n's mark's code.\n"
        )
        result = self.run_source(source, seed=1)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("held across 10 generated cases, seed 1", result.stdout)
        self.assertIn("1 held, 0 did not", result.stdout)

    def test_deep_acyclic_records_and_optional_recursive_edge_terminate(self):
        source = (
            "EnglishScript 1.8.\n"
            "A first level is a record with a second (second level).\n"
            "A second level is a record with a third (third level).\n"
            "A third level is a record with a fourth (fourth level).\n"
            "A fourth level is a record with a fifth (fifth level).\n"
            "A fifth level is a record with a sixth (sixth level).\n"
            "A sixth level is a record with a value (number).\n"
            "A node is a record with an optional child (node, if any).\n"
            "For 3 generated cases with a x (first level):\n"
            "  For example, x is x.\n"
            "For 3 generated cases with a n (node):\n"
            "  For example, n is n.\n"
        )
        result = self.run_source(source, seed=1)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("held across 3 generated cases, seed 1", result.stdout)
        self.assertIn("2 held, 0 did not", result.stdout)

    def test_required_recursive_edge_is_refused_even_with_nullable_sibling(self):
        source = (
            "EnglishScript 1.8.\n"
            "A node is a record with a required child (node) and an optional child (node, if any).\n"
            "For 3 generated cases with a n (node):\n"
            "  For example, 1 is 1.\n"
        )
        result = self.run_source(source, seed=1)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("properties cycle without a stopping point", result.stdout)
        self.assertIn("0 held, 1 did not", result.stdout)

    def test_impossible_unique_collection_fails_closed(self):
        source = (
            "EnglishScript 1.8.\n"
            "A code is a whole number between 0 and 0.\n"
            "A badge has a code (code).\n"
            "No two badges may have the same code.\n"
            "For 20 generated cases with a bs (list of badges):\n"
            "  For example, 1 is 1.\n"
        )
        result = self.run_source(source, seed=0)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Could not generate a valid \"badge\" satisfying its rules", result.stdout)
        self.assertIn("0 held, 1 did not", result.stdout)
        self.assertNotIn("held across 20 generated cases", result.stdout)

    def test_nested_unique_generation_refuses_without_retry_explosion(self):
        source = (
            "EnglishScript 1.8.\n"
            "A code is a whole number between 0 and 0.\n"
            "A badge has a code (code).\n"
            "No two badges may have the same code.\n"
            "A node is a record with a left (badge), a right (badge) and an optional child (node, if any).\n"
            "For 3 generated cases with a n (node):\n"
            "  For example, 1 is 1.\n"
        )
        result = self.run_source(source, seed=1)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Could not generate a valid \"node\" satisfying its rules after 100 attempts", result.stdout)
        self.assertIn("0 held, 1 did not", result.stdout)


if __name__ == "__main__":
    unittest.main()
