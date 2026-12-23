import unittest
import math
from fractions import Fraction

from englishscript import compile_source, lint
from englishscript._migrations import Dataset, MigrationError, extract_upgrades, parse_upgrade, schema_pin


ENTITY = "customer"
OLD = "Previously, a customer had permanent id (text) and address (text)."
NEW = "Now, a customer has permanent key (text) and location (text)."
SOURCE = f'''Upgrade customer from version 1.0 to version 2.0 pinned "{schema_pin(OLD)}":
  Previously, a customer had permanent id (text) and address (text).
  Now, a customer has permanent key (text) and location (text).
  Copy the previous "permanent id" to the migrated "permanent key".
  Copy the previous "address" to the migrated "location".
  By the end, the migrated "permanent key" is the previous "permanent id".
  By the end, the migrated "location" is the previous "address".
'''


class MigrationTests(unittest.TestCase):
    def test_compiler_extracts_checked_upgrade_without_shifting_source_lines(self):
        source = 'Say "before".\n' + SOURCE + 'Say "after".\n'
        program = compile_source(source)
        compiler = program.compiler
        self.assertEqual(len(compiler.migrations_by_unit[compiler.main]), 1)
        prepared = compiler.prepare_source(source, compiler.main)
        self.assertEqual(source.count("\n"), prepared.count("\n"))

    def test_bad_upgrade_reports_its_source_line_and_plain_text_is_untouched(self):
        source = 'Say "before".\n' + SOURCE.replace(schema_pin(OLD), "sha256:" + "0" * 64)
        with self.assertRaises(MigrationError) as caught:
            extract_upgrades(source)
        self.assertIsNone(caught.exception.line)
        self.assertEqual(caught.exception.line_number, 2)
        self.assertIn("line 2", caught.exception.render("sample.english"))
        problems = lint(source)
        self.assertEqual(len(problems), 1)
        self.assertIn("line 2", problems[0].message)
        plain = 'Say "Upgrade customer from version 1.0 to version 2.0".\n'
        self.assertEqual(extract_upgrades(plain), (plain, ()))

    def test_a_kind_that_starts_with_a_vowel(self):
        old = OLD.replace("a customer", "an order")
        source = SOURCE.replace(schema_pin(OLD), schema_pin(old)).replace("a customer", "an order")
        self.assertEqual(parse_upgrade(source.replace("Upgrade customer", "Upgrade order")).entity, "order")

    def test_pinned_typed_mapping_transforms_entire_dataset(self):
        upgrade = parse_upgrade(SOURCE)
        original = Dataset(ENTITY, "1.0", schema_pin(OLD), (
            {"permanent id": "c-1", "address": "North"},
            {"permanent id": "c-2", "address": "South"},
        ))
        migrated = upgrade.apply(original)
        self.assertEqual(migrated.version, "2.0")
        self.assertEqual(migrated.records, (
            {"permanent key": "c-1", "location": "North"},
            {"permanent key": "c-2", "location": "South"},
        ))
        self.assertEqual(original.records[0]["address"], "North")
        self.assertTrue(all(status == "holds" for _, status in upgrade.proof))

    def test_compiled_program_migration_api_requires_one_pinned_match(self):
        program = compile_source(SOURCE)
        original = Dataset(ENTITY, "1.0", schema_pin(OLD), ({"permanent id": "c-1", "address": "North"},))
        migrated = program.migrate(original, to_version="2.0")
        self.assertEqual(migrated.version, "2.0")
        self.assertEqual(migrated.records, ({"permanent key": "c-1", "location": "North"},))
        self.assertEqual(original.records, ({"permanent id": "c-1", "address": "North"},))
        with self.assertRaisesRegex(MigrationError, "No compiled migration"):
            compile_source('Say "no migrations".').migrate(original)
        ambiguous = compile_source(SOURCE + SOURCE.replace("2.0", "3.0"))
        with self.assertRaisesRegex(MigrationError, "More than one"):
            ambiguous.migrate(original)

    def test_one_field_migration_and_prefix_independent_schema_pin(self):
        old = "Previously, a token had text value (text)."
        new = "Now, a token has label (text)."
        source = f'''Upgrade token from version 3.0 to version 4.0 pinned "{schema_pin(old)}":
  Previously, a token had text value (text).
  Now, a token has label (text).
  Copy the previous "text value" to the migrated "label".
  By the end, the migrated "label" is the previous "text value".
'''
        upgrade = parse_upgrade(source)
        self.assertEqual(schema_pin(old), schema_pin("Now, a token has text value (text)."))
        result = upgrade.apply(Dataset("token", "3.0", schema_pin(old), ({"text value": "v"},)))
        self.assertEqual(result.records, ({"label": "v"},))
        self.assertEqual(result.schema_pin, schema_pin(new))

    def test_wrong_version_or_exact_schema_pin_refuses_before_transform(self):
        upgrade = parse_upgrade(SOURCE)
        for dataset in (
            Dataset(ENTITY, "1.1", schema_pin(OLD), ()),
            Dataset(ENTITY, "1.0", "sha256:" + "0" * 64, ()),
            Dataset("other", "1.0", schema_pin(OLD), ()),
        ):
            with self.subTest(dataset=dataset), self.assertRaises(MigrationError):
                upgrade.apply(dataset)

    def test_failed_record_refuses_whole_batch_without_mutation(self):
        upgrade = parse_upgrade(SOURCE)
        rows = ({"permanent id": "ok", "address": "Place"},
                {"permanent id": "bad", "address": 7})
        dataset = Dataset(ENTITY, "1.0", schema_pin(OLD), rows)
        with self.assertRaises(MigrationError):
            upgrade.apply(dataset)
        self.assertEqual(dataset.records, rows)

    def test_nonfinite_number_is_not_a_valid_number_field(self):
        old = "Previously, a reading had amount (number)."
        new = "Now, a reading has value (number)."
        source = f'''Upgrade reading from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a reading had amount (number).
  Now, a reading has value (number).
  Copy the previous "amount" to the migrated "value".
  By the end, the migrated "value" is the previous "amount".
'''
        upgrade = parse_upgrade(source)
        for number in (math.inf, -math.inf, math.nan):
            with self.subTest(number=number), self.assertRaises(MigrationError):
                upgrade.apply(Dataset("reading", "1.0", schema_pin(old), ({"amount": number},)))

    def test_exact_fraction_number_is_preserved_without_float_coercion(self):
        old = "Previously, a reading had amount (number)."
        source = f'''Upgrade reading from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a reading had amount (number).
  Now, a reading has value (number).
  Copy the previous "amount" to the migrated "value".
  By the end, the migrated "value" is the previous "amount".
'''
        upgrade = parse_upgrade(source)
        amount = Fraction(1, 3)
        result = upgrade.apply(Dataset("reading", "1.0", schema_pin(old), ({"amount": amount},)))
        self.assertEqual(result.records[0]["value"], amount)
        self.assertIs(type(result.records[0]["value"]), Fraction)

    def test_optional_scalar_lifts_to_empty_or_singleton_list_with_both_branches_proved(self):
        for scalar, item_kind, values in (
            ("text", "text", (None, "North")),
            ("number", "numbers", (None, 12.5)),
        ):
            old = f"Previously, a contact had former address ({scalar}, if any)."
            source = f'''Upgrade contact from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a contact had former address ({scalar}, if any).
  Now, a contact has addresses (list of {item_kind}).
  Copy the previous "former address" to the migrated "addresses".
  By the end, if the previous "former address" is not nothing, the migrated "addresses" has 1 item.
  By the end, if the previous "former address" is nothing, the migrated "addresses" has 0 items.
'''
            with self.subTest(scalar=scalar):
                upgrade = parse_upgrade(source)
                self.assertEqual(upgrade.proof, ((f'"former address" -> "addresses" ({scalar}, if any)', "holds"),))
                migrated = upgrade.apply(Dataset("contact", "1.0", schema_pin(old), (
                    {"former address": values[0]}, {"former address": values[1]})))
                self.assertEqual(migrated.records, ({"addresses": []}, {"addresses": [values[1]]}))
                missing_branch = source.replace(
                    '  By the end, if the previous "former address" is nothing, the migrated "addresses" has 0 items.\n', "")
                with self.assertRaisesRegex(MigrationError, "present and absent"):
                    parse_upgrade(missing_branch)
                wrong_count = source.replace(
                    '  By the end, if the previous "former address" is not nothing, the migrated "addresses" has 1 item.',
                    '  By the end, if the previous "former address" is not nothing, the migrated "addresses" has 0 items.')
                with self.assertRaisesRegex(MigrationError, "one item when present"):
                    parse_upgrade(wrong_count)

    def test_pin_covers_exact_old_schema_and_requires_sha256(self):
        altered = SOURCE.replace(schema_pin(OLD), "sha256:" + "0" * 64)
        with self.assertRaisesRegex(MigrationError, "pin"):
            parse_upgrade(altered)
        with self.assertRaisesRegex(MigrationError, "pin"):
            parse_upgrade(SOURCE.replace("pinned ", "pinned " + '"sha256:bad" # '))

    def test_unknown_effect_or_unproved_shape_is_refused(self):
        for altered in (
            SOURCE.replace('Copy the previous "address" to the migrated "location".',
                           'Ask the web about the address.'),
            SOURCE.replace('Copy the previous "address" to the migrated "location".',
                           'Copy the previous "address" to the migrated "missing".'),
            SOURCE.replace('Copy the previous "address" to the migrated "location".',
                           'Set the migrated "location" to "unknown".'),
            SOURCE.replace('Copy the previous "address" to the migrated "location".',
                           'Copy the previous "address" to the migrated "location".\n'
                           '  Copy the previous "address" to the migrated "location".'),
        ):
            with self.subTest(source=altered), self.assertRaises(MigrationError):
                parse_upgrade(altered)

    def test_type_change_and_missing_invariant_are_refused(self):
        altered = SOURCE.replace("location (text)", "location (number)")
        with self.assertRaisesRegex(MigrationError, "type"):
            parse_upgrade(altered)
        altered = SOURCE.replace('  By the end, the migrated "location" is the previous "address".\n', "")
        with self.assertRaisesRegex(MigrationError, "invariant"):
            parse_upgrade(altered)

    def test_swapped_mapping_must_match_its_invariant_but_reordering_is_valid(self):
        swapped = SOURCE.replace('Copy the previous "permanent id" to the migrated "permanent key".',
                                 'Copy the previous "address" to the migrated "permanent key".')
        swapped = swapped.replace('Copy the previous "address" to the migrated "location".',
                                  'Copy the previous "permanent id" to the migrated "location".')
        with self.assertRaisesRegex(MigrationError, "System 3"):
            parse_upgrade(swapped)
        matching_swap = swapped.replace(
            '  By the end, the migrated "permanent key" is the previous "permanent id".\n'
            '  By the end, the migrated "location" is the previous "address".',
            '  By the end, the migrated "permanent key" is the previous "address".\n'
            '  By the end, the migrated "location" is the previous "permanent id".')
        upgrade = parse_upgrade(matching_swap)
        migrated = upgrade.apply(Dataset(ENTITY, "1.0", schema_pin(OLD), (
            {"permanent id": "id", "address": "place"},)))
        self.assertEqual(migrated.records, ({"permanent key": "place", "location": "id"},))
        reverse_invariants = SOURCE.replace(
            '  By the end, the migrated "permanent key" is the previous "permanent id".\n'
            '  By the end, the migrated "location" is the previous "address".',
            '  By the end, the migrated "location" is the previous "address".\n'
            '  By the end, the migrated "permanent key" is the previous "permanent id".')
        reordered = parse_upgrade(reverse_invariants)
        self.assertTrue(all(status == "holds" for _, status in reordered.proof))
        reverse_mappings = SOURCE.replace(
            '  Copy the previous "permanent id" to the migrated "permanent key".\n'
            '  Copy the previous "address" to the migrated "location".',
            '  Copy the previous "address" to the migrated "location".\n'
            '  Copy the previous "permanent id" to the migrated "permanent key".')
        reverse_mappings = reverse_mappings.replace(
            '  By the end, the migrated "permanent key" is the previous "permanent id".\n'
            '  By the end, the migrated "location" is the previous "address".',
            '  By the end, the migrated "location" is the previous "address".\n'
            '  By the end, the migrated "permanent key" is the previous "permanent id".')
        self.assertTrue(all(status == "holds" for _, status in parse_upgrade(reverse_mappings).proof))


if __name__ == "__main__":
    unittest.main()
