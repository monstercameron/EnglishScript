import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript._obligations import ObligationLedger, record
from englishscript.runtime import Thing, World


class DurableObligationIdentityRestartTests(unittest.TestCase):
    @staticmethod
    def identify(thing):
        return thing.fields['external id']

    def test_restart_rejects_ambiguous_or_name_only_rebinding(self):
        original = World(out=lambda text: None)
        store = Thing('party', 'Store', {'external id': 'party:store'}, serial=original.new_serial())
        alice = Thing('party', 'Alice', {'external id': 'party:alice'}, serial=original.new_serial())
        order = Thing('order', 'Order 17', {'external id': 'order:17'}, serial=original.new_serial())
        original.things['party'] = [store, alice]
        original.things['order'] = [order]
        record(original, store, alice, 'delivery', order, now=0, within=5)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'obligations.json')
            ObligationLedger(path, self.identify,
                             lambda key: {self.identify(t): t for t in (store, alice, order)}.get(key),
                             wall_clock=lambda: 1000).save(original)

            source = r'''
import sys
from englishscript._obligations import ObligationLedger, ObligationLedgerError, items
from englishscript.runtime import Thing, World

path, mode = sys.argv[1:]
world = World(out=lambda text: None)
store = Thing('party', 'Store', {'external id': 'party:store'}, serial=world.new_serial())
alice = Thing('party', 'Alice', {'external id': 'party:alice'}, serial=world.new_serial())
order = Thing('order', 'Order 17', {'external id': 'order:17'}, serial=world.new_serial())
world.things['party'] = [store, alice]
world.things['order'] = [order]
if mode == 'duplicate':
    world.things['party'].append(Thing('party', 'Different Alice',
        {'external id': 'party:alice'}, serial=world.new_serial()))
elif mode == 'same-name':
    fresh = Thing('party', 'Alice', {'external id': 'party:alice-new'},
                  serial=world.new_serial())
    world.things['party'].append(fresh)
else:
    raise AssertionError(mode)
by_id = {thing.fields['external id']: thing for group in world.things.values()
         for thing in group}
def resolve(identity):
    if mode == 'same-name' and identity == 'party:alice':
        return next(thing for thing in world.things['party']
                    if thing.fields['external id'] == 'party:alice-new')
    return by_id.get(identity)
ledger = ObligationLedger(path, lambda thing: thing.fields['external id'], resolve,
                          wall_clock=lambda: 1000)
try:
    ledger.load(world)
except ObligationLedgerError as error:
    assert 'identity' in str(error) or 'rebound' in str(error), str(error)
else:
    raise AssertionError('unsafe entity identity was accepted')
assert not items(world)
assert '\0obligations' not in world.globals.vars
print('rejected')
'''
            for mode in ('duplicate', 'same-name'):
                with self.subTest(mode=mode):
                    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', source,
                                             str(path), mode],
                                            cwd=Path(__file__).parents[1], check=True,
                                            capture_output=True, text=True)
                    self.assertEqual(result.stdout.strip(), 'rejected')


if __name__ == '__main__':
    unittest.main()
