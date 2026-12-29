import unittest
import asyncio
from unittest.mock import patch
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._retention import (
    assert_writable,
    assert_snapshot_safe,
    assert_expiration_create_allowed,
    assert_expiration_write_allowed,
    declarations,
    epoch,
    expiring_fields,
    is_forgettable,
    is_forgotten,
    lower,
    mark_forgotten,
    redact_forgotten,
    retention_guard,
    register_forgettable_fields,
    register_expiring_fields,
    schedule_expiration,
    validate_snapshot_read,
    validate_restore,
)
from englishscript.runtime import Pause, Strands, Thing, World


class RetentionTests(unittest.TestCase):
    def test_forget_clears_an_optional_field_and_keeps_presence_check(self):
        source = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "private".
Forget Alice's note.
'''
        lowered = lower(source)
        self.assertNotIn('forgettable', lowered)
        self.assertIn("Set Alice's note to nothing.", lowered)
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(output, [])

    def test_nonoptional_fields_cannot_be_forgotten(self):
        with self.assertRaisesRegex(EnglishError, 'must be optional'):
            declarations('A person has a forgettable note (text).')

    def test_automatic_expiration_is_rejected_instead_of_ignored(self):
        source = 'A code has a value (text), expiring after 5 minutes.'
        self.assertEqual(expiring_fields(source), {('code', 'value'): Fraction(300)})
        self.assertIn('A code has a value (text, if any).', lower(source))
        with self.assertRaisesRegex(EnglishError, 'positive numeric duration'):
            declarations('A code has a forgettable value (text, if any), expiring after soon.')
        with self.assertRaisesRegex(EnglishError, 'positive amount of time'):
            declarations('A code has a forgettable value (text, if any), expiring after 0 seconds.')
        with self.assertRaisesRegex(EnglishError, 'exactly one forgettable field'):
            declarations('A code has a forgettable key (text, if any) and a forgettable value (text, if any), expiring after 1 minute.')
        with self.assertRaisesRegex(EnglishError, 'Historical fields cannot be forgettable'):
            declarations('A person has a historical forgettable note (text, if any).')
        with self.assertRaisesRegex(EnglishError, 'immutable records are unsupported'):
            declarations('A receipt is a record with a forgettable note (text, if any).')

    def test_private_forgettable_modifier_and_literal_text_are_preserved(self):
        source = '''Use structured English.
A person has a private forgettable note (text, if any).
There is a person called Alice whose note is "secret".
Forget Alice's note.
Say "a forgettable person".
'''
        lowered = lower(source)
        self.assertIn('a private note (text, if any)', lowered)
        self.assertIn('Say "a forgettable person".', lowered)
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(output, ['a forgettable person'])

    def test_cleaning_one_field_preserves_other_fields_and_kind_prefix(self):
        source = '''A person has a name (text), a private forgettable note (text, if any), and a city (text).
'''
        self.assertEqual(
            lower(source),
            'A person has a name (text), a private note (text, if any), and a city (text).\n',
        )
        self.assertEqual(lower('A city has a name (text).'), 'A city has a name (text).')

    def test_forget_rejects_unknown_and_ambiguous_fields(self):
        source = '''A person has a forgettable note (text, if any).
There is a person called Alice.
Forget Alice's password.
'''
        with self.assertRaisesRegex(EnglishError, 'not declared forgettable'):
            lower(source)
        ambiguous = '''A person has a forgettable note (text, if any).
A record has a forgettable note (text, if any).
There is an account called Alice.
Forget Alice's note.
'''
        with self.assertRaisesRegex(EnglishError, 'determine which'):
            lower(ambiguous)

    def test_declarations_and_presence_checks_remain_in_source_for_typed_compiler_checks(self):
        declaration = 'A person has a forgettable note (text, if any).'
        self.assertIn("If Alice's note is nothing:", lower("If Alice's note is nothing:\n  Say \"empty\".\n", declaration))

    def test_compiler_rejects_observer_and_storage_flows_from_forgettable_fields(self):
        statements = (
            "Say Alice's note.",
            'Say "Note {Alice\'s note}".',
            "Let saved be Alice's note.",
            'Ask the model "Summarize this" about Alice\'s note and let summary (text) be the reply.',
            "Set Alice's archive to Alice's note.",
        )
        for statement in statements:
            source = f'''Use structured English.
A person has a forgettable note (text, if any) and an archive (text, if any).
There is a person called Alice whose note is "secret".
{statement}
'''
            with self.subTest(statement=statement), self.assertRaises(EnglishError):
                compile_source(source)

    def test_forgettable_metadata_and_permanent_tombstone(self):
        declaration = 'A person has a forgettable note (text, if any).'
        self.assertTrue(is_forgettable(declaration, 'person', 'note'))
        self.assertFalse(is_forgettable(declaration, 'person', 'name'))
        world = World(testing=True)
        person = Thing('person', 'Alice', {'note': 'secret'}, serial=1)
        self.assertEqual(mark_forgotten(world, person, 'note'), 1)
        self.assertTrue(is_forgotten(world, person, 'note'))
        self.assertEqual(mark_forgotten(world, person, 'note'), 1)
        with self.assertRaisesRegex(EnglishError, 'cannot be restored'):
            assert_writable(world, person, 'note', 'secret')
        assert_writable(world, person, 'note', None)

    def test_snapshot_epoch_refuses_restore_after_forgetting(self):
        world = World(testing=True)
        person = Thing('person', 'Alice', {'note': 'secret'}, serial=1)
        captured = retention_guard(world)
        mark_forgotten(world, person, 'note')
        with self.assertRaisesRegex(EnglishError, 'predates forgetting'):
            validate_restore(world, captured)
        with self.assertRaisesRegex(EnglishError, 'cannot reveal erased data'):
            validate_snapshot_read(world, captured, person.serial, person.kind, 'note')
        validate_restore(world, retention_guard(world))
        validate_snapshot_read(world, retention_guard(world), person.serial, person.kind, 'note')

    def test_expiration_uses_simulated_strands_clock_and_replacement_resets_deadline(self):
        world = World(testing=True)
        world.strands = Strands(world, simulated=True)
        person = Thing('code', 'token', {'value': 'first'}, serial=1)
        world.things['code'] = [person]
        world.named['token'] = person
        register_forgettable_fields(world, (('code', 'value'),))
        register_expiring_fields(world, {(('code', 'value')): Fraction(10)})
        schedule_expiration(world, person, 'value')

        async def replace_value():
            await Pause(('time', Fraction(5)))
            person.fields['value'] = 'second'
            schedule_expiration(world, person, 'value')

        async def finish():
            return None

        world.strands.begin(replace_value())
        world.strands.begin(finish())
        world.strands.drive()
        self.assertEqual(world.strands.now(), Fraction(15))
        self.assertIsNone(person.fields['value'])
        self.assertTrue(is_forgotten(world, person, 'value'))

    def test_expiring_field_write_fails_closed_before_held_try_mutation(self):
        world = World(testing=True)
        person = Thing('code', 'token', {'value': 'original'}, serial=1)
        register_expiring_fields(world, {('code', 'value'): Fraction(10)})
        world.hold = object()
        with self.assertRaisesRegex(EnglishError, 'held or suspending Try'):
            assert_expiration_write_allowed(world, person, 'value')
        with self.assertRaisesRegex(EnglishError, 'cannot be created inside a held'):
            assert_expiration_create_allowed(world, 'code', {'value': 'tentative'})
        self.assertEqual(person.fields['value'], 'original')

    def test_public_source_expiration_uses_simulated_clock_without_sleeping(self):
        source = '''Use structured English.
A code has a forgettable digest (text, if any), expiring after 5 minutes.
There is a code called token whose digest is "secret".
'''
        world = compile_source(source).run(testing=True, out=lambda _: None)
        self.assertIsNone(world.named['token'].fields['digest'])
        self.assertEqual(world.strands.now(), Fraction(300))

    def test_public_source_replacing_value_resets_expiration_deadline(self):
        source = '''Use structured English.
A code has a forgettable digest (text, if any), expiring after 5 minutes.
There is a code called token whose digest is "first".
Wait for 4 minutes.
Set token's digest to "second".
Wait for 1 minute.
'''
        world = compile_source(source).run(testing=True, out=lambda _: None)
        self.assertIsNone(world.named['token'].fields['digest'])
        self.assertEqual(world.strands.now(), Fraction(9 * 60))

    def test_sync_failed_try_restores_original_absolute_expiration_deadline(self):
        source = '''Use structured English.
A code has a forgettable digest (text, if any), expiring after 5 minutes.
There is a code called token whose digest is "original".
Wait for 4 minutes.
Try:
  Set token's digest to "tentative".
  Fail because "rollback".
If that fails:
  Say "rolled back".
Wait for 1 minute.
'''
        observed = []
        class ObservedWorld(World):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.on_step.append(lambda world: observed.append(world.named['token'].fields['digest'])
                                    if world.strands.now() == Fraction(5 * 60) else None)
        with patch('englishscript.compiler.World', ObservedWorld):
            world = compile_source(source).run(out=lambda _: None, testing=True)
        self.assertIsNone(world.named['token'].fields['digest'])
        self.assertTrue(is_forgotten(world, world.named['token'], 'digest'))
        self.assertIn(None, observed)
        self.assertEqual(world.strands.now(), Fraction(5 * 60))

    def test_async_failed_try_restores_original_absolute_expiration_deadline(self):
        source = '''Use structured English.
A code has a forgettable digest (text, if any), expiring after 5 minutes.
There is a code called token whose digest is "original".
Wait for 4 minutes.
Try:
  Set token's digest to "tentative".
  Fail because "rollback".
If that fails:
  Say "rolled back".
Wait for 1 minute.
'''
        observed = []
        def on_world(world):
            world.on_step.append(lambda current: observed.append(current.named['token'].fields['digest'])
                                 if current.strands.now() == Fraction(5 * 60) else None)
        world = asyncio.run(compile_source(source).run_async(out=lambda _: None, simulated=True, on_world=on_world))
        self.assertIsNone(world.named['token'].fields['digest'])
        self.assertTrue(is_forgotten(world, world.named['token'], 'digest'))
        self.assertIn(None, observed)
        self.assertEqual(world.strands.now(), Fraction(5 * 60))

    def test_redaction_after_failed_rollback_preserves_the_tombstone(self):
        world = World(testing=True)
        person = Thing('person', 'Alice', {'note': 'secret'}, serial=1)
        world.things['person'] = [person]
        world.named['alice'] = person
        mark_forgotten(world, person, 'note')
        person.fields['note'] = 'secret'
        redact_forgotten(world)
        self.assertIsNone(person.fields['note'])
        with self.assertRaisesRegex(EnglishError, 'cannot be restored'):
            assert_writable(world, person, 'note', 'secret')

    def test_host_events_cannot_write_or_create_nonempty_forgettable_values(self):
        world = World(testing=True)
        person = Thing('person', 'Alice', {'note': 'first'}, serial=1)
        world.things['person'] = [person]
        world.named['alice'] = person
        register_forgettable_fields(world, (('person', 'note'),))
        with self.assertRaisesRegex(EnglishError, 'cannot modify forgettable fields'):
            world.event(lambda: person.fields.__setitem__('note', 'second'))
        self.assertEqual(person.fields['note'], 'first')

        def create_with_value():
            added = Thing('person', 'Bob', {'note': 'third'}, serial=2)
            world.things['person'].append(added)
            world.named['bob'] = added

        with self.assertRaisesRegex(EnglishError, 'cannot create entities'):
            world.event(create_with_value)
        self.assertNotIn('bob', world.named)

    def test_snapshot_refuses_any_program_with_forgettable_fields_without_disclosing_values(self):
        world = World(testing=True)
        world.things['person'] = [Thing('person', 'Alice', {'note': 'secret'}, serial=1)]
        register_forgettable_fields(world, (('person', 'note'),))
        with self.assertRaisesRegex(EnglishError, 'declared forgettable fields') as error:
            assert_snapshot_safe(world)
        self.assertNotIn('secret', error.exception.message)
        world.things['person'][0].fields['note'] = None
        with self.assertRaisesRegex(EnglishError, 'declared forgettable fields'):
            assert_snapshot_safe(world)

    def test_synchronous_try_rollback_cannot_restore_forgotten_data(self):
        source = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "secret".
Try:
  Forget Alice's note.
  Fail because "rollback".
If that fails:
  Say "rolled back safely".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(output, ['rolled back safely'])

    def test_async_entry_point_clears_forgettable_value(self):
        source = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "secret".
Forget Alice's note.
'''
        world = asyncio.run(compile_source(source).run_async(out=lambda _: None))
        self.assertIsNone(world.named['alice'].fields['note'])

    def test_async_try_rollback_cannot_restore_forgotten_data(self):
        source = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "secret".
Try:
  Forget Alice's note.
  Fail because "rollback".
If that fails:
  Say "rolled back safely".
'''
        output = []
        world = asyncio.run(compile_source(source).run_async(out=output.append))
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(output, ['rolled back safely'])


if __name__ == '__main__':
    unittest.main()
