import unittest
from dataclasses import replace
from fractions import Fraction
from unittest.mock import patch

from englishscript import compile_source
from englishscript.runtime import RecordValue
from englishscript._migrations import Dataset, MigrationError, schema_pin
from englishscript._staged_migration import (
    StagedMigrationError,
    activate_migration,
    make_record_set,
    stage_migration,
)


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


def make_case(records=None):
    program = compile_source('Say "ready".\n' + SOURCE)
    world = program.run(out=lambda _: None, testing=True)
    records = records if records is not None else (
        RecordValue("customer", (("permanent id", "c-1"), ("address", "North"))),
        RecordValue("customer", (("permanent id", "c-2"), ("address", "South"))),
    )
    record_set = make_record_set("customer", "1.0", schema_pin(OLD), records)
    world.globals.vars["records"] = record_set
    dataset = Dataset("customer", "1.0", schema_pin(OLD),
                      tuple(dict(record.fields) for record in records))
    return program, world, dataset, record_set, records


class StagedMigrationTests(unittest.TestCase):
    def test_stage_then_activate_as_one_typed_world_change(self):
        program, world, dataset, original, source_records = make_case()
        proposal = stage_migration(program, world, "records", dataset, "2.0")
        self.assertIs(world.globals.vars["records"], original)
        result = activate_migration(proposal)
        self.assertIs(world.globals.vars["records"], result)
        self.assertEqual(result.kind, "EnglishScript staged migration data")
        self.assertEqual(result.field("version"), "2.0")
        self.assertEqual(result.field("schema pin"), schema_pin(NEW))
        self.assertEqual(tuple(record.kind for record in result.field("records")), ("customer", "customer"))
        self.assertEqual(tuple(dict(record.fields) for record in result.field("records")), (
            {"permanent key": "c-1", "location": "North"},
            {"permanent key": "c-2", "location": "South"},
        ))
        self.assertEqual(len(result.field("records")), len(source_records))
        self.assertTrue(proposal.consumed)

    def test_failed_post_commit_check_uses_world_snapshot_rollback(self):
        program, world, dataset, original, _ = make_case()
        world.globals.vars["unrelated"] = "before"
        proposal = stage_migration(program, world, "records", dataset)
        with patch("englishscript._staged_migration._check_commit", side_effect=RuntimeError("injected check failure")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                activate_migration(proposal)
        self.assertIs(world.globals.vars["records"], original)
        self.assertEqual(world.globals.vars["unrelated"], "before")
        self.assertFalse(proposal.consumed)

    def test_replacing_the_records_inside_the_original_container_invalidates_review(self):
        program, world, dataset, original, records = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        copies = tuple(RecordValue(item.kind, item.fields) for item in records)
        original.fields = (*original.fields[:-1], ("records", copies))
        original._map["records"] = copies
        with self.assertRaisesRegex(StagedMigrationError, "changed after"):
            activate_migration(proposal)
        self.assertIs(original.field("records"), copies)
        self.assertFalse(proposal.consumed)

    def test_any_world_change_makes_the_proposal_stale(self):
        program, world, dataset, original, _ = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        world.globals.vars["another value"] = 5
        with self.assertRaisesRegex(StagedMigrationError, "changed after"):
            activate_migration(proposal)
        self.assertIs(world.globals.vars["records"], original)

    def test_equal_but_replaced_source_records_are_stale(self):
        program, world, dataset, original, source_records = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        world.globals.vars["records"] = make_record_set("customer", "1.0", schema_pin(OLD),
                                                         tuple(RecordValue(item.kind, item.fields)
                                                               for item in source_records))
        with self.assertRaisesRegex(StagedMigrationError, "changed after"):
            activate_migration(proposal)

    def test_unknown_aliases_and_effectful_worlds_are_refused(self):
        program, world, dataset, original, source_records = make_case()
        world.globals.vars["alias"] = source_records[0]
        with self.assertRaisesRegex(StagedMigrationError, "aliased"):
            stage_migration(program, world, "records", dataset)
        del world.globals.vars["alias"]
        world.reactions.append(object())
        with self.assertRaisesRegex(StagedMigrationError, "callbacks"):
            stage_migration(program, world, "records", dataset)

    def test_bad_pin_or_dataset_mismatch_refuses(self):
        program, world, dataset, original, _ = make_case()
        bad = replace(dataset, schema_pin="sha256:" + "0" * 64)
        with self.assertRaises(MigrationError):
            stage_migration(program, world, "records", bad)
        bad_rows = replace(dataset, records=({"permanent id": "wrong", "address": "North"},
                                             {"permanent id": "c-2", "address": "South"}))
        with self.assertRaisesRegex(StagedMigrationError, "exact data"):
            stage_migration(program, world, "records", bad_rows)
        self.assertIs(world.globals.vars["records"], original)

    def test_fabricated_proof_and_changed_program_are_refused(self):
        program, world, dataset, _, _ = make_case()
        unit = next(iter(program.compiler.migrations_by_unit))
        original = program.compiler.migrations_by_unit[unit][0]
        program.compiler.migrations_by_unit[unit] = (replace(original, proof=(("forged", "holds"),)),)
        with self.assertRaisesRegex(StagedMigrationError, "proof does not match"):
            stage_migration(program, world, "records", dataset)

    def test_program_replacement_after_staging_is_refused(self):
        program, world, dataset, _, _ = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        unit = next(iter(program.compiler.migrations_by_unit))
        original = program.compiler.migrations_by_unit[unit][0]
        program.compiler.migrations_by_unit[unit] = (replace(original),)
        with self.assertRaisesRegex(StagedMigrationError, "compiled migration changed"):
            activate_migration(proposal)

    def test_rekinded_proposal_copy_is_not_an_issued_proposal(self):
        program, world, dataset, _, source_records = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        forged = replace(proposal, record_kinds=("other", "other"))
        with self.assertRaisesRegex(StagedMigrationError, "unknown or has already"):
            activate_migration(forged)
        self.assertEqual(tuple(record.kind for record in source_records), ("customer", "customer"))

    def test_equal_numeric_type_replacement_after_staging_is_stale(self):
        old = "Previously, a reading had amount (number)."
        source = f'''Upgrade reading from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a reading had amount (number).
  Now, a reading has value (number).
  Copy the previous "amount" to the migrated "value".
  By the end, the migrated "value" is the previous "amount".
'''
        program = compile_source('Say "ready".\n' + source)
        world = program.run(out=lambda _: None, testing=True)
        record = RecordValue("reading", (("amount", 1),))
        dataset = Dataset("reading", "1.0", schema_pin(old), ({"amount": 1},))
        world.globals.vars["reading rows"] = make_record_set("reading", "1.0", schema_pin(old), (record,))
        proposal = stage_migration(program, world, "reading rows", dataset)
        record.fields = (("amount", Fraction(1, 1)),)
        record._map["amount"] = Fraction(1, 1)
        with self.assertRaisesRegex(StagedMigrationError, "changed|source records"):
            activate_migration(proposal)

    def test_numeric_boolean_is_not_equal_to_integer_data(self):
        old = "Previously, a reading had amount (number)."
        source = f'''Upgrade reading from version 1.0 to version 2.0 pinned "{schema_pin(old)}":
  Previously, a reading had amount (number).
  Now, a reading has value (number).
  Copy the previous "amount" to the migrated "value".
  By the end, the migrated "value" is the previous "amount".
'''
        program = compile_source('Say "ready".\n' + source)
        world = program.run(out=lambda _: None, testing=True)
        record = RecordValue("reading", (("amount", 1),))
        world.globals.vars["reading rows"] = make_record_set("reading", "1.0", schema_pin(old), (record,))
        dataset = Dataset("reading", "1.0", schema_pin(old), ({"amount": True},))
        with self.assertRaises(MigrationError):
            stage_migration(program, world, "reading rows", dataset)

    def test_proposal_is_single_use(self):
        program, world, dataset, _, _ = make_case()
        proposal = stage_migration(program, world, "records", dataset)
        activate_migration(proposal)
        with self.assertRaisesRegex(StagedMigrationError, "already been used"):
            activate_migration(proposal)


if __name__ == "__main__":
    unittest.main()
