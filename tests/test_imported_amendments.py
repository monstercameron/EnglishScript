import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._constitution import canonical_sha256


class AmendmentImportedDefinitionTests(unittest.TestCase):
    def check(self, root, cwd=None):
        old, new = root / "current.english", root / "proposed.english"
        command = "import sys; sys.path.insert(0, sys.argv.pop(1)); from englishscript.__main__ import main; sys.exit(main(sys.argv[1:]))"
        result = subprocess.run(
            [sys.executable, "-c", command, str(Path(__file__).resolve().parents[1]), "--check-amendment", str(old), str(new), "--json"],
            cwd=cwd or root, capture_output=True, text=True, check=False,
        )
        return result, json.loads(result.stdout)

    def write(self, root, name, guard, rules):
        (root / f"{guard.replace(' ', '_')}.english").write_text(rules, encoding="utf-8")
        (root / f"{name}.english").write_text(
            f'Use the {guard} chapter (pinned "{canonical_sha256(rules)}").\n', encoding="utf-8")

    def test_cli_rejects_removing_authority_law_from_changed_import(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_rules = "To purchase:\n    Stop.\nNobody may purchase.\n"
            new_rules = "To purchase:\n    Stop.\n"
            self.write(root, "current", "old guard", old_rules)
            self.write(root, "proposed", "new guard", new_rules)
            result, report = self.check(root)
            self.assertEqual(result.returncode, 1, report)
            self.assertFalse(report["accepted"])
            self.assertTrue(any("Nobody may purchase" in reason for reason in report["reasons"]), report)

    def test_cli_accepts_amendment_that_preserves_imported_law(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rules = "To purchase:\n    Stop.\nNobody may purchase.\n"
            self.write(root, "current", "old guard", rules)
            self.write(root, "proposed", "new guard", rules)
            result, report = self.check(root)
            self.assertEqual(result.returncode, 0, report)
            self.assertTrue(report["accepted"], report)

    def test_a_chapter_changed_in_place_cannot_pass_as_the_old_law(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("current", "proposed"):
                (root / f"{name}.english").write_text("Use the guard chapter.\n", encoding="utf-8")
            (root / "guard.english").write_text("To purchase:\n    Stop.\n", encoding="utf-8")
            result, report = self.check(root)
            self.assertEqual(result.returncode, 1, report)
            self.assertIn("has to pin every chapter it uses", report["reasons"][0])

    def test_the_files_are_read_beside_the_constitutions(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as elsewhere:
            root, rules = Path(folder), "To purchase:\n    Stop.\nNobody may purchase.\n"
            self.write(root, "current", "old guard", rules)
            self.write(root, "proposed", "new guard", rules)
            result, report = self.check(root, cwd=elsewhere)
            self.assertEqual(result.returncode, 0, report)


class PinnedLawTests(unittest.TestCase):
    RULES = "To purchase:\n    Stop.\nNobody may purchase.\n"

    def compile(self, folder, use, rules=RULES, extra=""):
        root = f"This chapter is a constitution.\n{use}\n"
        Path(folder, "guard.english").write_text(rules, encoding="utf-8")
        Path(folder, "law.english").write_text(root, encoding="utf-8")
        return compile_source(f'Use the law chapter as the constitution pinned to "{canonical_sha256(root)}".\n{extra}',
                              folder=folder, name="main.english")

    def test_a_pinned_constitution_does_not_accept_an_unpinned_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(EnglishError) as refused:
                self.compile(folder, "Use the guard chapter.")
            self.assertIn(canonical_sha256(self.RULES), refused.exception.message)

    def test_dropping_a_law_from_a_chapter_of_the_constitution_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder:
            use = f'Use the guard chapter (pinned "{canonical_sha256(self.RULES)}").'
            self.compile(folder, use)
            with self.assertRaisesRegex(EnglishError, "does not match its pinned content hash"):
                self.compile(folder, use, rules="To purchase:\n    Stop.\n")

    def test_laws_in_a_chapter_of_the_constitution_cannot_be_widened_by_the_program(self):
        rules = ("A clerk has a desk (text).\nThere is a clerk called Kim whose desk is \"A\".\n"
                 "A manager is a kind of clerk.\nTo purchase:\n    Stop.\nOnly a manager may purchase.\n")
        with tempfile.TemporaryDirectory() as folder:
            use = f'Use the guard chapter (pinned "{canonical_sha256(rules)}").'
            shared = f'Use the guard chapter (pinned "{canonical_sha256(rules)}").\n'
            self.compile(folder, use, rules, shared)
            with self.assertRaisesRegex(EnglishError, "outside the constitution"):
                self.compile(folder, use, rules, shared + "Kim may purchase.\n")


if __name__ == "__main__":
    unittest.main()
