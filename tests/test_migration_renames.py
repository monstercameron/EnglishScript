import unittest
from unittest.mock import patch

from englishscript import compile_source
from englishscript.runtime import RecordValue
from englishscript._migrations import Dataset, MigrationError, parse_upgrade, schema_pin
from englishscript._staged_migration import activate_migration, make_record_set, stage_migration


OLD_SCHEMA = "Previously, a customer had legal name (text) and loyalty points (number)."
SOURCE = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(OLD_SCHEMA)}":
  Previously, a customer had legal name (text) and loyalty points (number).
  Now, a customer has display name (text) and reward balance (number).
  Copy the previous "legal name" to the migrated "display name".
  Copy the previous "loyalty points" to the migrated "reward balance".
  By the end, the migrated "display name" is the previous "legal name".
  By the end, the migrated "reward balance" is the previous "loyalty points".
'''


class RenamedFieldMigrationTests(unittest.TestCase):
    def test_explicit_same_type_renames_preserve_old_data(self):
        upgrade = parse_upgrade(SOURCE)
        original = Dataset("customer", "1.0", schema_pin(OLD_SCHEMA), (
            {"legal name": "Ada", "loyalty points": 6},
        ))

        migrated = upgrade.apply(original)

        self.assertEqual(migrated.records, ({"display name": "Ada", "reward balance": 6},))
        self.assertEqual(original.records, ({"legal name": "Ada", "loyalty points": 6},))

    def test_renamed_fields_require_explicit_mapping_and_collision_free_targets(self):
        missing = SOURCE.replace('  Copy the previous "loyalty points" to the migrated "reward balance".\n', "")
        collision = SOURCE.replace(
            '  Copy the previous "loyalty points" to the migrated "reward balance".',
            '  Copy the previous "loyalty points" to the migrated "display name".')

        with self.assertRaisesRegex(MigrationError, "Every old field"):
            parse_upgrade(missing)
        with self.assertRaisesRegex(MigrationError, "Every old field"):
            parse_upgrade(collision)

    def test_optional_scalar_rename_keeps_absent_and_present_values(self):
        old_schema = "Previously, a profile had former name (text, if any)."
        source = f'''Upgrade profile from version 1.0 to version 2.0 pinned "{schema_pin(old_schema)}":
  Previously, a profile had former name (text, if any).
  Now, a profile has display name (text, if any).
  Copy the previous "former name" to the migrated "display name".
  By the end, the migrated "display name" is the previous "former name".
'''
        original = Dataset("profile", "1.0", schema_pin(old_schema), (
            {"former name": None},
            {"former name": "Ada"},
        ))

        migrated = parse_upgrade(source).apply(original)

        self.assertEqual(migrated.records, ({"display name": None}, {"display name": "Ada"}))
        self.assertEqual(original.records, ({"former name": None}, {"former name": "Ada"}))

    def test_invalid_late_old_record_refuses_the_whole_migration(self):
        upgrade = parse_upgrade(SOURCE)
        rows = (
            {"legal name": "Ada", "loyalty points": 6},
            {"legal name": "Grace", "loyalty points": "invalid"},
        )
        original = Dataset("customer", "1.0", schema_pin(OLD_SCHEMA), rows)

        with self.assertRaises(MigrationError):
            upgrade.apply(original)

        self.assertEqual(original.records, rows)
        self.assertEqual(rows[0]["loyalty points"], 6)

    def test_failed_activation_rolls_back_to_the_old_version(self):
        old_schema = "Previously, a customer had legal name (text)."
        source = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(old_schema)}":
  Previously, a customer had legal name (text).
  Now, a customer has display name (text).
  Copy the previous "legal name" to the migrated "display name".
  By the end, the migrated "display name" is the previous "legal name".
'''
        program = compile_source('Say "ready".\n' + source)
        world = program.run(out=lambda _: None, testing=True)
        original = make_record_set("customer", "1.0", schema_pin(old_schema), (
            RecordValue("customer", (("legal name", "Ada"),)),
        ))
        world.globals.vars["customers"] = original
        dataset = Dataset("customer", "1.0", schema_pin(old_schema), ({"legal name": "Ada"},))
        proposal = stage_migration(program, world, "customers", dataset, "2.0")

        with patch("englishscript._staged_migration._check_commit", side_effect=RuntimeError("injected")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                activate_migration(proposal)

        self.assertIs(world.globals.vars["customers"], original)
        self.assertEqual(original.field("version"), "1.0")
        self.assertEqual(original.field("records")[0].field("legal name"), "Ada")
        self.assertFalse(proposal.consumed)


if __name__ == "__main__":
    unittest.main()
