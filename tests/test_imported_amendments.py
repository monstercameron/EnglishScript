import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AmendmentImportedDefinitionTests(unittest.TestCase):
    def check(self, root):
        old, new = root / "current.english", root / "proposed.english"
        command = "import sys; sys.path.insert(0, sys.argv.pop(1)); from englishscript.__main__ import main; sys.exit(main(sys.argv[1:]))"
        result = subprocess.run(
            [sys.executable, "-c", command, str(Path(__file__).resolve().parents[1]), "--check-amendment", str(old), str(new), "--json"],
            cwd=root, capture_output=True, text=True, check=False,
        )
        return result, json.loads(result.stdout)

    def test_cli_rejects_removing_authority_law_from_changed_import(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old_rules = "To purchase:\n    Stop.\nNobody may purchase.\n"
            new_rules = "To purchase:\n    Stop.\n"
            (root / "old_guard.english").write_text(old_rules, encoding="utf-8")
            (root / "new_guard.english").write_text(new_rules, encoding="utf-8")
            (root / "current.english").write_text("Use the old guard chapter.\n", encoding="utf-8")
            (root / "proposed.english").write_text("Use the new guard chapter.\n", encoding="utf-8")
            result, report = self.check(root)
            self.assertEqual(result.returncode, 1, report)
            self.assertFalse(report["accepted"])
            self.assertTrue(any("Nobody may purchase" in reason for reason in report["reasons"]), report)

    def test_cli_accepts_amendment_that_preserves_imported_law(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rules = "To purchase:\n    Stop.\nNobody may purchase.\n"
            (root / "old_guard.english").write_text(rules, encoding="utf-8")
            (root / "new_guard.english").write_text(rules, encoding="utf-8")
            (root / "current.english").write_text("Use the old guard chapter.\n", encoding="utf-8")
            (root / "proposed.english").write_text("Use the new guard chapter.\n", encoding="utf-8")
            result, report = self.check(root)
            self.assertEqual(result.returncode, 0, report)
            self.assertTrue(report["accepted"], report)


if __name__ == "__main__":
    unittest.main()
