import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript._migrations import schema_pin


V1_OLD = "Previously, a bill had id (text) and balance (money) and note (text, if any)."
V2_OLD = "Previously, a bill had id (text) and balance (money) and credit (money) and note (text) and status (text)."

UPGRADES_SOURCE = f'''Upgrade bill from version 1 to version 2 pinned "{schema_pin(V1_OLD)}":
  {V1_OLD}
  Now, a bill has id (text) and balance (money) and credit (money) and note (text) and status (text).
  Copy the previous "id" to the migrated "id".
  Copy the previous "balance" to the migrated "balance".
  Calculate the migrated "credit" as the previous "balance" * 2.
  Copy the previous "note" to the migrated "note", or "none" if nothing.
  Default the migrated "status" to "open".
  By the end, the migrated "id" is the previous "id".
  By the end, the migrated "balance" is the previous "balance".
  By the end, the migrated "credit" is the previous "balance" * 2.
  By the end, the total migrated "balance" is the total previous "balance".
  By the end, if the previous "note" is not nothing, the migrated "note" is the previous "note".
  By the end, if the previous "note" is nothing, the migrated "note" is "none".
  By the end, the migrated "status" is "open".

Upgrade bill from version 2 to version 3 pinned "{schema_pin(V2_OLD)}":
  {V2_OLD}
  Now, a bill has id (text) and balance (money) and credit (money) and note (text) and status (text) and reviewed (yes or no).
  Copy the previous "id" to the migrated "id".
  Copy the previous "balance" to the migrated "balance".
  Copy the previous "credit" to the migrated "credit".
  Copy the previous "note" to the migrated "note".
  Copy the previous "status" to the migrated "status".
  Default the migrated "reviewed" to no.
  By the end, the migrated "id" is the previous "id".
  By the end, the migrated "balance" is the previous "balance".
  By the end, the migrated "credit" is the previous "credit".
  By the end, the migrated "note" is the previous "note".
  By the end, the migrated "status" is the previous "status".
  By the end, the migrated "reviewed" is no.
'''


class MigrateCliTests(unittest.TestCase):
    def run_cli(self, *args):
        repo = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", "migrate", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def test_chained_migration_writes_exact_dataset_json_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            upgrades = root / "upgrades.english"
            data = root / "data.json"
            out = root / "new.json"
            upgrades.write_text(UPGRADES_SOURCE, encoding="utf-8")
            payload = {
                "entity": "bill",
                "version": "1",
                "schema_pin": schema_pin(V1_OLD),
                "records": [
                    {"id": "B-1", "balance": 125.5, "note": "rush"},
                    {"id": "B-2", "balance": 40, "note": None},
                ],
            }
            data.write_text(json.dumps(payload), encoding="utf-8")

            code, stdout, stderr = self.run_cli(str(upgrades), str(data), "--to", "3", "--output", str(out))
            self.assertEqual(code, 0, stdout + stderr)
            self.assertIn("Migrated 2 bill records from version 1 to version 3", stdout)

            migrated = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(migrated["entity"], "bill")
            self.assertEqual(migrated["version"], "3")
            self.assertTrue(migrated["schema_pin"].startswith("sha256:"))
            self.assertEqual(migrated["records"][0], {
                "id": "B-1", "balance": 125.5, "credit": 251, "note": "rush", "status": "open", "reviewed": False,
            })
            self.assertEqual(migrated["records"][1], {
                "id": "B-2", "balance": 40, "credit": 80, "note": "none", "status": "open", "reviewed": False,
            })

            code_same, _, err_same = self.run_cli(str(upgrades), str(data), "--to", "3", "--output", str(data))
            self.assertEqual(code_same, 1)
            self.assertIn("must not overwrite", err_same)

            code_exists, _, err_exists = self.run_cli(str(upgrades), str(data), "--to", "3", "--output", str(out))
            self.assertEqual(code_exists, 1)
            self.assertIn("already exists", err_exists)

    def test_refuses_bad_pin_bad_value_and_unproved_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            upgrades = root / "upgrades.english"
            data = root / "data.json"
            out = root / "out.json"
            upgrades.write_text(UPGRADES_SOURCE, encoding="utf-8")

            bad_pin = {
                "entity": "bill",
                "version": "1",
                "schema_pin": "sha256:" + "0" * 64,
                "records": [{"id": "B-1", "balance": 10, "note": None}],
            }
            data.write_text(json.dumps(bad_pin), encoding="utf-8")
            code, _, stderr = self.run_cli(str(upgrades), str(data), "--to", "2", "--output", str(out))
            self.assertEqual(code, 1)
            self.assertIn("Migration refused", stderr)
            self.assertFalse(out.exists())

            bad_value = {
                "entity": "bill",
                "version": "1",
                "schema_pin": schema_pin(V1_OLD),
                "records": [{"id": "B-1", "balance": "not-a-number", "note": None}],
            }
            data.write_text(json.dumps(bad_value), encoding="utf-8")
            code, _, stderr = self.run_cli(str(upgrades), str(data), "--to", "2", "--output", str(out))
            self.assertEqual(code, 1)
            self.assertIn("wrong type", stderr)
            self.assertFalse(out.exists())

            broken_upgrade = root / "broken.english"
            broken_upgrade.write_text(
                f'''Upgrade bill from version 1 to version 2 pinned "{schema_pin(V1_OLD)}":
  {V1_OLD}
  Now, a bill has id (text) and balance (money) and note (text, if any).
  Copy the previous "id" to the migrated "id".
  Copy the previous "balance" to the migrated "balance".
  Copy the previous "note" to the migrated "note".
  By the end, the migrated "id" is the previous "id".
  By the end, the migrated "balance" is the previous "balance" + 1.
  By the end, the migrated "note" is the previous "note".
''',
                encoding="utf-8",
            )
            good_data = {
                "entity": "bill",
                "version": "1",
                "schema_pin": schema_pin(V1_OLD),
                "records": [{"id": "B-1", "balance": 10, "note": None}],
            }
            data.write_text(json.dumps(good_data), encoding="utf-8")
            code, _, stderr = self.run_cli(str(broken_upgrade), str(data), "--to", "2", "--output", str(out))
            self.assertEqual(code, 1)
            self.assertIn("Migration refused", stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
