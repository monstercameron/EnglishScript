import unittest
from fractions import Fraction

from englishscript._migrations import Dataset, MigrationError, parse_upgrade, schema_pin


class MigrationCalculationTests(unittest.TestCase):
    def setUp(self):
        self.old_schema = "Previously, a invoice had permanent id (text) and amount (number)."
        self.source = f'''Upgrade invoice from version 1.0 to version 2.0 pinned "{schema_pin(self.old_schema)}":
  Previously, a invoice had permanent id (text) and amount (number).
  Now, a invoice has permanent id (text) and original amount (number) and amount (number).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "amount" to the migrated "original amount".
  Calculate the migrated "amount" as the previous "amount" * 100.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "original amount" is the previous "amount".
  By the end, the migrated "amount" is the previous "amount" * 100.
'''

    def test_proved_calculation_adds_field_and_preserves_identity_and_source_data(self):
        upgrade = parse_upgrade(self.source)
        self.assertTrue(all(status == "holds" for _, status in upgrade.proof))
        record = {"amount": Fraction(5, 4), "permanent id": "invoice-7"}
        dataset = Dataset("invoice", "1.0", schema_pin(self.old_schema), (record,))
        result = upgrade.apply(dataset)
        self.assertEqual(result.records, ({"permanent id": "invoice-7", "original amount": Fraction(5, 4), "amount": 125},))
        self.assertEqual(dataset.records, (record,))

    def test_calculation_can_add_multiple_previous_numeric_fields_exactly(self):
        old = "Previously, a measurement had permanent id (text) and width (number) and height (number)."
        source = f'''Upgrade measurement from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a measurement had permanent id (text) and width (number) and height (number).
  Now, a measurement has permanent id (text) and width (number) and height (number) and combined (number).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "width" to the migrated "width".
  Copy the previous "height" to the migrated "height".
  Calculate the migrated "combined" as the previous "width" + the previous "height".
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "width" is the previous "width".
  By the end, the migrated "height" is the previous "height".
  By the end, the migrated "combined" is the previous "width" + the previous "height".
'''
        result = parse_upgrade(source).apply(Dataset("measurement", "1.0", schema_pin(old), (
            {"height": Fraction(2, 3), "permanent id": "m-1", "width": Fraction(3, 5)},)))
        self.assertEqual(result.records[0]["combined"], Fraction(19, 15))

    def test_unproved_effects_untrusted_names_and_missing_invariant_are_refused(self):
        unsafe = self.source.replace(
            'Calculate the migrated "amount" as the previous "amount" * 100.',
            'Calculate the migrated "amount" as the previous "amount" * system(100).')
        missing = self.source.replace(
            '  By the end, the migrated "amount" is the previous "amount" * 100.\n', '')
        unknown = self.source.replace(
            'Calculate the migrated "amount" as the previous "amount" * 100.',
            'Calculate the migrated "amount" as old_0 * 100.')
        for source in (unsafe, missing, unknown):
            with self.subTest(source=source), self.assertRaises(MigrationError):
                parse_upgrade(source)

    def test_unproved_data_dependent_division_is_refused(self):
        source = self.source.replace(
            'the previous "amount" * 100', '1 / (the previous "amount" - 1)')
        with self.assertRaisesRegex(MigrationError, "System 3"):
            parse_upgrade(source)


if __name__ == "__main__":
    unittest.main()
