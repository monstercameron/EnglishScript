import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript._obligations import (
    ObligationLedger,
    ObligationLedgerError,
    export_state,
    items,
    mark_due,
    record,
    restore_state,
)
from englishscript.runtime import Thing, World


class DurableObligationTests(unittest.TestCase):
    def world_with_parties(self):
        world = World(out=lambda text: None)
        store = Thing('party', 'Store', {'external id': 'party:store'}, serial=world.new_serial())
        alice = Thing('party', 'Alice', {'external id': 'party:alice'}, serial=world.new_serial())
        order = Thing('order', 'Order 17', {'external id': 'order:17'}, serial=world.new_serial())
        world.things.setdefault('party', []).extend((store, alice))
        world.things.setdefault('order', []).append(order)
        return world, store, alice, order

    @staticmethod
    def identify(thing):
        return thing.fields['external id']

    @staticmethod
    def resolver_for(*things):
        by_id = {thing.fields['external id']: thing for thing in things}
        return by_id.get

    def test_file_ledger_rebinds_entities_and_keeps_an_absolute_exact_deadline(self):
        original, store, alice, order = self.world_with_parties()
        obligation = record(original, store, alice, 'delivery', order,
                            now=Fraction(1, 3), within=Fraction(2, 3))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'obligations.json')
            wall = [5000]
            first = ObligationLedger(path, self.identify, self.resolver_for(store, alice, order),
                                    wall_clock=lambda: wall[0])
            first.save(original)

            restarted, new_store, new_alice, new_order = self.world_with_parties()
            wall[0] = Fraction(20003, 4)
            ledger = ObligationLedger(path, self.identify,
                                      self.resolver_for(new_store, new_alice, new_order),
                                      wall_clock=lambda: wall[0])
            self.assertEqual(ledger.load(restarted), 1)

        restored = items(restarted)[0]
        self.assertIsNot(restored, obligation)
        self.assertIs(restored.fields['debtor'], new_store)
        self.assertIs(restored.fields['creditor'], new_alice)
        self.assertIs(restored.fields['subject'], new_order)
        self.assertEqual(restored.fields['due at'], Fraction(1, 4))
        mark_due(restarted, Fraction(249, 1000))
        self.assertEqual(restored.fields['status'], 'pending')
        mark_due(restarted, Fraction(1, 4))
        self.assertEqual(restored.fields['status'], 'overdue')

    def test_only_open_commitments_are_persisted(self):
        world, store, alice, order = self.world_with_parties()
        record(world, store, alice, 'delivery', order, now=0, within=2)
        text = export_state(world, self.identify)
        self.assertEqual(json.loads(text)['obligations'][0]['status'], 'pending')

    def test_a_new_process_rebinds_the_duty_and_marks_an_expired_deadline(self):
        original, store, alice, order = self.world_with_parties()
        record(original, store, alice, 'delivery', order, now=0, within=5)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'obligations.json')
            ObligationLedger(path, self.identify, self.resolver_for(store, alice, order),
                            wall_clock=lambda: 1000).save(original)
            source = '''
from englishscript._obligations import ObligationLedger, mark_due, items
from englishscript.runtime import Thing, World
world = World(out=lambda text: None)
store = Thing('party', 'Store', {'external id': 'party:store'}, serial=world.new_serial())
alice = Thing('party', 'Alice', {'external id': 'party:alice'}, serial=world.new_serial())
order = Thing('order', 'Order 17', {'external id': 'order:17'}, serial=world.new_serial())
world.things['party'] = [store, alice]
world.things['order'] = [order]
things = {thing.fields['external id']: thing for thing in (store, alice, order)}
ledger = ObligationLedger(PATH, lambda thing: thing.fields['external id'], things.get,
                         wall_clock=lambda: 1006)
assert ledger.load(world) == 1
item = items(world)[0]
assert item.fields['debtor'] is store and item.fields['creditor'] is alice
assert item.fields['subject'] is order
mark_due(world, 0)
print(item.fields['status'])
'''.replace('PATH', repr(str(path)))
            result = subprocess.run([sys.executable, '-c', source], cwd=Path(__file__).parents[1],
                                    check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), 'overdue')

    def test_identity_collisions_and_unsafe_rebinding_are_rejected_without_partial_restore(self):
        world, store, alice, order = self.world_with_parties()
        duplicate = Thing('party', 'Other', {'external id': 'party:alice'}, serial=world.new_serial())
        world.things['party'].append(duplicate)
        record(world, store, alice, 'delivery', order, now=0, within=2)
        with self.assertRaisesRegex(ObligationLedgerError, 'share a stable identity'):
            export_state(world, self.identify)

        raw = json.dumps({
            'version': 1,
            'saved_at': ['5000', '1'],
            'obligations': [{
                'creditor': 'party:alice', 'debtor': 'party:store', 'due_at': ['2', '1'],
                'kind': 'delivery', 'status': 'pending', 'subject': 'order:17',
            }],
        })
        fresh, new_store, new_alice, new_order = self.world_with_parties()
        resolver = self.resolver_for(new_store, new_alice, new_order)
        with self.assertRaisesRegex(ObligationLedgerError, 'safely rebound'):
            restore_state(fresh, raw, lambda key: new_store if key == 'party:alice' else resolver(key), self.identify)
        self.assertEqual(fresh.things.get('obligation', []), [])
        self.assertNotIn('\0obligations', fresh.globals.vars)

    def test_malformed_or_oversized_ledger_fails_closed(self):
        world, store, alice, order = self.world_with_parties()
        resolver = self.resolver_for(store, alice, order)
        for raw in ('{', '{"version":1,"version":1,"obligations":[]}', ' ' * (4 * 1024 * 1024 + 1)):
            with self.subTest(size=len(raw)), self.assertRaises(ObligationLedgerError):
                restore_state(world, raw, resolver, self.identify)
        self.assertEqual(world.things.get('obligation', []), [])

    def test_missing_store_is_not_mistaken_for_an_empty_ledger(self):
        world, store, alice, order = self.world_with_parties()
        with tempfile.TemporaryDirectory() as folder:
            ledger = ObligationLedger(Path(folder, 'missing.json'), self.identify,
                                      self.resolver_for(store, alice, order))
            with self.assertRaisesRegex(ObligationLedgerError, 'missing'):
                ledger.load(world)


if __name__ == '__main__':
    unittest.main()
