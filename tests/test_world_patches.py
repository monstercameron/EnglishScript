import unittest
from dataclasses import replace
from types import SimpleNamespace

from englishscript import _patches, _snapshots
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing, World


def allow(world, target, key, action, change):
    return True


def world_with_thing():
    world = World()
    world._forgettable_fields = frozenset()
    world.history_slots = frozenset()
    thing = Thing('account', 'Ada', {'balance': 10, 'note': 'private'}, serial=1)
    world.things['account'] = [thing]
    world.named['ada'] = thing
    world.made['account'] = 1
    world.serials = 1
    world.globals.vars['held'] = thing
    return world, thing


class PatchTests(unittest.TestCase):
    def test_round_trip_with_aliases_and_unrelated_changes(self):
        for amount in (0, 1, 7):
            for marked in (False, True):
                with self.subTest(amount=amount, marked=marked):
                    world, thing = world_with_thing()
                    before = _snapshots.capture(world)
                    thing.fields['balance'] = amount
                    if marked:
                        thing.marks.add('open')
                    after = _snapshots.capture(world)
                    patch = _patches.differences(before, after)
                    _snapshots.restore(world, before)
                    thing.fields['note'] = 'unrelated'
                    _patches.apply(world, patch, authorize=allow)
                    self.assertEqual(thing.fields['balance'], amount)
                    self.assertEqual('open' in thing.marks, marked)
                    self.assertIs(world.globals.vars['held'], thing)
                    _patches.apply(world, _patches.reverse(patch), authorize=allow)
                    self.assertEqual(thing.fields['balance'], 10)
                    self.assertEqual(thing.fields['note'], 'unrelated')
                    self.assertFalse(thing.marks)
                    self.assertIs(world.globals.vars['held'], thing)

    def test_unrelated_claim_ledger_remains_current_and_aliased(self):
        world, thing = world_with_thing()
        world.beliefs['initial'] = ('claim', 1)
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        world.beliefs['later'] = ('new claim', 2)
        ledger = world.beliefs
        _patches.apply(world, patch, authorize=allow)
        self.assertIs(world.beliefs, ledger)
        self.assertEqual(world.beliefs['later'], ('new claim', 2))
        _patches.apply(world, _patches.reverse(patch), authorize=allow)
        self.assertIs(world.beliefs, ledger)
        self.assertEqual(world.beliefs['later'], ('new claim', 2))
        self.assertEqual(thing.fields['balance'], 10)

    def test_small_state_space_round_trips(self):
        for initial in range(3):
            for final in range(3):
                for initial_mark in (False, True):
                    for final_mark in (False, True):
                        world, thing = world_with_thing()
                        thing.fields['balance'] = initial
                        if initial_mark:
                            thing.marks.add('open')
                        before = _snapshots.capture(world)
                        thing.fields['balance'] = final
                        if final_mark:
                            thing.marks.add('open')
                        else:
                            thing.marks.discard('open')
                        after = _snapshots.capture(world)
                        patch = _patches.differences(before, after)
                        _snapshots.restore(world, before)
                        _patches.apply(world, patch, authorize=allow)
                        self.assertEqual(thing.fields['balance'], final)
                        self.assertEqual('open' in thing.marks, final_mark)
                        _patches.apply(world, _patches.reverse(patch), authorize=allow)
                        self.assertEqual(thing.fields['balance'], initial)
                        self.assertEqual('open' in thing.marks, initial_mark)
                        self.assertIs(world.globals.vars['held'], thing)

    def test_conflict_and_authorization_are_atomic(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 15
        thing.marks.add('open')
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        thing.fields['balance'] = 12
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(thing.fields['balance'], 12)
        self.assertNotIn('open', thing.marks)
        thing.fields['balance'] = 10
        calls = []
        def denied(world, target, key, action, change):
            calls.append((target, key, action))
            return len(calls) == 1
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=denied)
        self.assertEqual(thing.fields['balance'], 10)
        self.assertNotIn('open', thing.marks)
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch)

    def test_reverse_reauthorizes_and_world_identity_is_checked(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        with self.assertRaises(EnglishError):
            _patches.apply(world, _patches.reverse(patch), authorize=lambda *args: False)
        self.assertEqual(thing.fields['balance'], 20)
        other, _ = world_with_thing()
        with self.assertRaises(EnglishError):
            _patches.apply(other, patch, authorize=allow)

    def test_rules_roll_back_both_fields_and_marks(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        thing.marks.add('open')
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        world.rules['account'] = [SimpleNamespace(fn=lambda w, t: t.fields['balance'] <= 10)]
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(thing.fields['balance'], 10)
        self.assertNotIn('open', thing.marks)

    def test_unique_rule_conflict_rolls_back(self):
        world, thing = world_with_thing()
        second = Thing('account', 'Bea', {'balance': 20, 'note': 'other'}, serial=2)
        world.things['account'].append(second)
        world.named['bea'] = second
        world.serials = 2
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        world.add_unique_rule('account', 'balance', 'Balances are unique.', 'number')
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(thing.fields['balance'], 10)
        self.assertEqual(second.fields['balance'], 20)
        self.assertIs(world.unique_index[('account', 'balance')][10], thing)

    def test_absent_and_empty_global_are_distinct(self):
        world, _ = world_with_thing()
        before = _snapshots.capture(world)
        world.globals.vars['memo'] = ''
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        world.globals.vars['memo'] = ''
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(world.globals.vars['memo'], '')

    def test_hidden_handle_in_global_is_not_treated_as_missing(self):
        world, _ = world_with_thing()
        before = _snapshots.capture(world)
        world.globals.vars['memo'] = 'text'
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        world.globals.vars['memo'] = patch
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertIs(world.globals.vars['memo'], patch)

    def test_entity_creation_and_reverse_keep_identity_and_aliases(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        added = Thing('account', 'Bea', {'balance': 7, 'note': 'new'}, serial=2)
        world.things['account'].append(added)
        world.named['bea'] = added
        world.made['account'] = 2
        world.serials = 2
        world.globals.vars['new account'] = added
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        calls = []
        def authorized(world, target, key, action, change):
            calls.append((target, key, action, change))
            return True
        _patches.apply(world, patch, authorize=authorized)
        self.assertIs(world.named['bea'], added)
        self.assertIs(world.globals.vars['new account'], added)
        self.assertTrue(any(target is added and key == ('thing', None) and action == 'create'
                            for target, key, action, _ in calls))
        calls.clear()
        _patches.apply(world, _patches.reverse(patch), authorize=authorized)
        self.assertTrue(any(target is added and key == ('thing', None) and action == 'remove'
                            for target, key, action, _ in calls))
        self.assertNotIn('bea', world.named)
        self.assertNotIn('new account', world.globals.vars)
        self.assertIs(world.named['ada'], thing)
        self.assertGreaterEqual(world.serials, 2)

    def test_entity_removal_and_reversal(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        del world.globals.vars['held']
        world.things['account'].remove(thing)
        del world.named['ada']
        thing.removed = True
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        _patches.apply(world, patch, authorize=allow)
        self.assertNotIn('ada', world.named)
        self.assertTrue(thing.removed)
        _patches.apply(world, _patches.reverse(patch), authorize=allow)
        self.assertIs(world.named['ada'], thing)
        self.assertIs(world.globals.vars['held'], thing)
        self.assertFalse(thing.removed)

    def test_changed_existing_identity_conflicts_before_write(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        del world.named['ada']
        thing.name = 'renamed'
        world.named['renamed'] = thing
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(thing.fields['balance'], 10)
        self.assertIs(world.named['renamed'], thing)

    def test_changed_removed_entity_cannot_be_reintroduced(self):
        world, _ = world_with_thing()
        before = _snapshots.capture(world)
        added = Thing('account', 'Bea', {'balance': 7, 'note': 'new'}, serial=2)
        world.things['account'].append(added)
        world.named['bea'] = added
        world.serials = 2
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        added.name = 'changed'
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertNotIn('bea', world.named)

    def test_erasure_after_patch_blocks_apply_and_reverse(self):
        from englishscript._retention import mark_forgotten
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        _snapshots.restore(world, before)
        mark_forgotten(world, thing, 'note')
        thing.fields['note'] = None
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        with self.assertRaises(EnglishError):
            _patches.apply(world, _patches.reverse(patch), authorize=allow)
        self.assertIsNone(thing.fields['note'])
        self.assertEqual(thing.fields['balance'], 10)

    def test_mutable_host_aliases_are_not_silently_broken(self):
        world, thing = world_with_thing()
        shared = []
        world.globals.vars['first'] = shared
        world.globals.vars['second'] = shared
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        thing.fields['balance'] = 10
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertIs(world.globals.vars['first'], world.globals.vars['second'])
        self.assertEqual(thing.fields['balance'], 10)

    def test_reactive_worlds_are_rejected(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        patch = _patches.differences(before, _snapshots.capture(world))
        thing.fields['balance'] = 10
        world.keepers.append((None, lambda world: []))
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        with self.assertRaises(EnglishError):
            _patches.differences(before, _snapshots.capture(world))
        self.assertEqual(thing.fields['balance'], 10)

    def test_snapshots_refuse_forgettable_field_worlds(self):
        world, thing = world_with_thing()
        world._forgettable_fields = frozenset({('account', 'note')})
        with self.assertRaises(EnglishError):
            _snapshots.capture(world)
        thing.fields['note'] = None
        with self.assertRaises(EnglishError):
            _snapshots.capture(world)

    def test_internal_globals_and_registered_obligations_cannot_be_patched(self):
        world, _ = world_with_thing()
        clean = _snapshots.capture(world)
        hidden = replace(clean, globals=clean.globals + (('\0page:route', '/secret'),))
        with self.assertRaises(EnglishError):
            _patches.differences(clean, hidden)
        obligation = Thing('obligation', 'obligation 2', {'status': 'pending'}, {'pending'}, serial=2)
        reference = _snapshots.ThingRef(2, 'obligation', clean.world_id, clean._token)
        ledger = _snapshots.FrozenContainer('tuple', (reference,))
        pending = _snapshots.ThingSnapshot(2, 'obligation', 'obligation 2', (('status', 'pending'),), frozenset({'pending'}), False)
        fulfilled = replace(pending, fields=(('status', 'fulfilled'),), marks=frozenset({'fulfilled'}))
        additions = {'globals': clean.globals + (('\0obligations', ledger),),
                     '_entity_refs': clean._entity_refs + ((2, obligation),)}
        before = replace(clean, things=clean.things + (pending,), **additions)
        after = replace(clean, things=clean.things + (fulfilled,), **additions)
        for left, right in ((before, after), (after, before)):
            with self.subTest(left=left, right=right), self.assertRaises(EnglishError):
                _patches.differences(left, right)
        world.globals.vars['\0page:route'] = '/secret'
        with self.assertRaises(EnglishError):
            _snapshots.capture(world)

    def test_history_guard_prevents_stale_patch_without_name_heuristics(self):
        world, thing = world_with_thing()
        world.history_slots = frozenset({'ledger'})
        world.globals.vars['ledger'] = ('first event',)
        world.globals.vars['account history'] = 1
        before = _snapshots.capture(world)
        thing.fields['balance'] = 20
        world.globals.vars['account history'] = 2
        patch = _patches.differences(before, _snapshots.capture(world))
        thing.fields['balance'] = 10
        world.globals.vars['account history'] = 1
        world.globals.vars['ledger'] = ('first event', 'second event')
        with self.assertRaises(EnglishError):
            _patches.apply(world, patch, authorize=allow)
        self.assertEqual(world.globals.vars['ledger'], ('first event', 'second event'))
        self.assertEqual(thing.fields['balance'], 10)
        with self.assertRaises(EnglishError):
            _patches.differences(before, _snapshots.capture(world))
        world.globals.vars['ledger'] = ('first event',)
        _patches.apply(world, patch, authorize=allow)
        self.assertEqual(world.globals.vars['account history'], 2)
        self.assertEqual(world.globals.vars['ledger'], ('first event',))

    def test_summary_is_deterministic_and_redacted(self):
        world, thing = world_with_thing()
        before = _snapshots.capture(world)
        thing.fields['note'] = 'secret-value'
        patch = _patches.differences(before, _snapshots.capture(world))
        self.assertEqual(_patches.summary(patch), _patches.summary(patch))
        self.assertNotIn('secret', _patches.summary(patch))
        self.assertNotIn('Ada', _patches.summary(patch))


if __name__ == '__main__':
    unittest.main()
