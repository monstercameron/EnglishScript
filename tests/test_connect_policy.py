import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = '''To dispatch a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 30.
  By the end, the weight is at most 30.
'''


class ConnectPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.source = self.folder / "source.english"
        self.target = self.folder / "target.english"

    def cli(self, source, target):
        self.source.write_text(source, encoding="utf-8")
        self.target.write_text(target, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-m", "englishscript", "--connect", str(self.source), str(self.target), "--json"],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )

    def test_public_scalar_contracts_report_clear_directional_policy(self):
        result = self.cli(CONTRACT, CONTRACT)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        candidate = report["candidates"][0]
        self.assertEqual(candidate["status"], "compatible")
        self.assertEqual(candidate["privacy"], {"source": None, "target": None})
        self.assertEqual(candidate["authority"], {"source": None, "target": None})

    def test_source_role_view_privacy_is_not_silently_ignored(self):
        source = '''A customer has a label (text).
A manager view of a customer shows:
  Its label.
''' + CONTRACT
        result = self.cli(source, CONTRACT)
        self.assertEqual(result.returncode, 1)
        candidate = json.loads(result.stdout)["candidates"][0]
        self.assertEqual(candidate["status"], "refused")
        self.assertIn("manager", candidate["privacy"]["source"])
        self.assertIsNone(candidate["privacy"]["target"])

    def test_target_role_view_privacy_is_reported_on_target_side(self):
        target = '''A customer has a label (text).
A manager view of a customer shows:
  Its label.
''' + CONTRACT
        result = self.cli(CONTRACT, target)
        self.assertEqual(result.returncode, 1)
        candidate = json.loads(result.stdout)["candidates"][0]
        self.assertEqual(candidate["status"], "refused")
        self.assertIsNone(candidate["privacy"]["source"])
        self.assertIn("manager", candidate["privacy"]["target"])

    def test_authority_policy_is_visible_and_refused(self):
        source = "An employee has an id (number).\nA manager is a kind of employee.\nOnly a manager may dispatch.\n" + CONTRACT
        result = self.cli(source, CONTRACT)
        self.assertEqual(result.returncode, 1)
        candidate = json.loads(result.stdout)["candidates"][0]
        self.assertEqual(candidate["status"], "refused")
        self.assertIn("Authority policy", candidate["authority"]["source"])
        self.assertIsNone(candidate["authority"]["target"])


if __name__ == "__main__":
    unittest.main()
