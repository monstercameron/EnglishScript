from fractions import Fraction
import unittest

from englishscript import compile_source
from englishscript._migrations import Dataset, MigrationError, parse_upgrade, schema_pin


class MigrationEvolutionTests(unittest.TestCase):
    def test_default_new_fields_optional_defaults_and_at_least_one_lift(self):
        old = "Previously, a customer had permanent id (text) and address (text, if any) and nickname (text, if any)."
        source = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a customer had permanent id (text) and address (text, if any) and nickname (text, if any).
  Now, a customer has permanent id (text) and addresses (list of text) and display name (text) and status (text) and tags (list of text).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "address" to the migrated "addresses".
  Copy the previous "nickname" to the migrated "display name", or "guest" if nothing.
  Default the migrated "status" to "active".
  Default the migrated "tags" to an empty list of text.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, if the previous "address" is not nothing, the migrated "addresses" has at least 1 item.
  By the end, if the previous "address" is nothing, the migrated "addresses" has 0 items.
  By the end, if the previous "nickname" is not nothing, the migrated "display name" is the previous "nickname".
  By the end, if the previous "nickname" is nothing, the migrated "display name" is "guest".
  By the end, the migrated "status" is "active".
  By the end, the migrated "tags" has 0 items.
'''
        program = compile_source('Say "ready".\n' + source)
        original = Dataset("customer", "1.0", schema_pin(old), (
            {"permanent id": "c-1", "address": "10 Main", "nickname": "Ada"},
            {"permanent id": "c-2", "address": None, "nickname": None},
        ))
        migrated = program.migrate(original, to_version="2.0")
        self.assertEqual(migrated.records, (
            {"permanent id": "c-1", "addresses": ["10 Main"], "display name": "Ada", "status": "active", "tags": []},
            {"permanent id": "c-2", "addresses": [], "display name": "guest", "status": "active", "tags": []},
        ))
        self.assertEqual(original.records[1]["nickname"], None)

    def test_money_calculation_and_total_conservation_proved_and_enforced(self):
        old = "Previously, a ledger had permanent id (text) and balance (money)."
        source = f'''Upgrade ledger from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a ledger had permanent id (text) and balance (money).
  Now, a ledger has permanent id (text) and original balance (money) and balance (money) and doubled (money).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "balance" to the migrated "original balance".
  Calculate the migrated "balance" as the previous "balance".
  Calculate the migrated "doubled" as the previous "balance" * 2.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "original balance" is the previous "balance".
  By the end, the migrated "balance" is the previous "balance".
  By the end, the migrated "doubled" is the previous "balance" * 2.
  By the end, the total migrated "balance" is the total previous "balance".
  By the end, the total migrated "doubled" is the total previous "balance" * 2.
'''
        program = compile_source(source)
        dataset = Dataset("ledger", "1.0", schema_pin(old), (
            {"permanent id": "a-1", "balance": Fraction(25, 2)},
            {"permanent id": "a-2", "balance": Fraction(75, 2)},
        ))
        migrated = program.migrate(dataset, to_version="2.0")
        self.assertEqual(migrated.records[0]["doubled"], 25)
        self.assertEqual(migrated.records[1]["doubled"], 75)

        broken = source.replace(
            'Calculate the migrated "balance" as the previous "balance".',
            'Calculate the migrated "balance" as the previous "balance" + $1.',
        ).replace(
            'By the end, the migrated "balance" is the previous "balance".',
            'By the end, the migrated "balance" is the previous "balance" + $1.',
        )
        with self.assertRaisesRegex(MigrationError, "System 3"):
            parse_upgrade(broken)

    def test_conditional_text_and_boolean_derivations_proved_by_system_3(self):
        old = "Previously, a member had permanent id (text) and points (number)."
        source = f'''Upgrade member from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a member had permanent id (text) and points (number).
  Now, a member has permanent id (text) and points (number) and tier (text) and vip (yes or no).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "points" to the migrated "points".
  Calculate the migrated "tier" as "gold" if the previous "points" is at least 100, otherwise "standard".
  Calculate the migrated "vip" as yes if the previous "points" is at least 100, otherwise no.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "points" is the previous "points".
  By the end, if the previous "points" is at least 100, the migrated "tier" is "gold".
  By the end, if the previous "points" is less than 100, the migrated "tier" is "standard".
  By the end, if the previous "points" is at least 100, the migrated "vip" is yes.
  By the end, if the previous "points" is less than 100, the migrated "vip" is no.
'''
        program = compile_source(source)
        dataset = Dataset("member", "1.0", schema_pin(old), (
            {"permanent id": "m-1", "points": 120},
            {"permanent id": "m-2", "points": 40},
        ))
        migrated = program.migrate(dataset, to_version="2.0")
        self.assertEqual(migrated.records, (
            {"permanent id": "m-1", "points": 120, "tier": "gold", "vip": True},
            {"permanent id": "m-2", "points": 40, "tier": "standard", "vip": False},
        ))

        wrong_branch = source.replace(
            'By the end, if the previous "points" is less than 100, the migrated "tier" is "standard".',
            'By the end, if the previous "points" is less than 100, the migrated "tier" is "gold".',
        )
        with self.assertRaisesRegex(MigrationError, "System 3"):
            parse_upgrade(wrong_branch)

    def test_chained_multi_step_migration_follows_exact_schema_pins(self):
        v1 = "Previously, a customer had permanent id (text) and address (text, if any)."
        v2 = "Previously, a customer had permanent id (text) and addresses (list of text)."
        source = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(v1)}":
  Previously, a customer had permanent id (text) and address (text, if any).
  Now, a customer has permanent id (text) and addresses (list of text).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "address" to the migrated "addresses".
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, if the previous "address" is not nothing, the migrated "addresses" has 1 item.
  By the end, if the previous "address" is nothing, the migrated "addresses" has 0 items.

Upgrade customer from version 2.0 to version 3.0 pinned "{schema_pin(v2)}":
  Previously, a customer had permanent id (text) and addresses (list of text).
  Now, a customer has permanent id (text) and addresses (list of text) and active (yes or no).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "addresses" to the migrated "addresses".
  Default the migrated "active" to yes.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "addresses" is the previous "addresses".
  By the end, the migrated "active" is yes.
'''
        program = compile_source(source)
        dataset = Dataset("customer", "1.0", schema_pin(v1), (
            {"permanent id": "c-1", "address": "North"},
            {"permanent id": "c-2", "address": None},
        ))
        migrated = program.migrate(dataset, to_version="3.0")
        self.assertEqual(migrated.version, "3.0")
        self.assertEqual(migrated.records, (
            {"permanent id": "c-1", "addresses": ["North"], "active": True},
            {"permanent id": "c-2", "addresses": [], "active": True},
        ))
        self.assertEqual(dataset.version, "1.0")

    def test_refuses_dropping_old_field_even_with_default(self):
        old = "Previously, a customer had permanent id (text) and address (text)."
        source = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a customer had permanent id (text) and address (text).
  Now, a customer has permanent id (text) and status (text).
  Copy the previous "permanent id" to the migrated "permanent id".
  Default the migrated "status" to "active".
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "status" is "active".
'''
        with self.assertRaisesRegex(MigrationError, "Every old field must be retained"):
            parse_upgrade(source)


if __name__ == "__main__":
    unittest.main()
