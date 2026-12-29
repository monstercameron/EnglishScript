"""A verb or a reaction that crosses to another place by itself is built into the part of the place it runs at."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source

try:
    from test_blender_place_chapters import MAIN, Parts, built, changed, part, put
except ImportError:
    from tests.test_blender_place_chapters import MAIN, Parts, built, changed, part, put

KINDS = '''A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
'''
SAFE = '''This chapter shares only charge, vault and Prime.
A vault has a code (number).
A vault lives on the bank.
There is a vault called Prime whose code is 0.
To charge:
  On the bank:
    Add 10 to Prime's code.
'''
REACTION = '''Whenever a tally's count changes:
  Try:
    On the bank:
      Add 1 to Prime's code.
  If that fails because of a network outage:
    Say "lost".
'''
RECORD = '''To record a given (number):
  On the server:
    Add the given to Log's count.
    Try:
      Charge.
    If that fails because of a network outage:
      Say "no bank".
'''
GO = '''To go:
  On the customer device:
    Try:
      Record 1.
    If that fails because of a network outage:
      Say "lost".
  Say "done".
Go.
'''
ONE = {MAIN: SAFE.split("\n", 1)[1] + KINDS + REACTION + RECORD + GO}
SEVERAL = {MAIN: "Use the ledger chapter.\n" + GO, "safe.english": SAFE,
           "ledger.english": "This chapter shares only record.\nUse the safe chapter.\n" + KINDS + REACTION + RECORD}


def things(worlds):
    return {thing.name: {name: int(value) for name, value in thing.fields.items()}
            for world in worlds for each in world.things.values() for thing in each}


class Calls(unittest.TestCase):
    def whole(self, files):
        out = []
        with TemporaryDirectory() as folder:
            put(files, folder)
            world = compile_source(files[MAIN], folder=folder).run(out.append)
        return out, things([world])

    def parts(self, files):
        out = []
        with TemporaryDirectory() as folder:
            put(built(files).files, folder)
            own, parts = Path(folder, "customer_device"), Parts(folder, ("bank", "server"))
            program = compile_source((own / MAIN).read_text(encoding="utf-8"), folder=own)
            world = program.run(out.append, places=parts)
            return out, things([world, *(state.world for state in parts.states.values())])

    def test_a_called_verb_and_a_reaction_cross_from_where_they_run(self):
        for files in (ONE, SEVERAL):
            self.assertEqual(self.whole(files), (["done"], {"Log": {"count": 1}, "Prime": {"code": 11}}))
            self.assertEqual(self.parts(files), self.whole(files))

    def test_a_change_at_the_bank_stays_there(self):
        before = built(SEVERAL)
        after = built(changed(SEVERAL, ("safe.english", "Add 10", "Add 12"), ("safe.english", "code is 0", "code is 7")))
        for place in ("server", "customer_device"):
            self.assertEqual(part(after, place), part(before, place))
        self.assertNotEqual(part(after, "bank"), part(before, "bank"))

    def refusal(self, source):
        with self.assertRaises(EnglishError) as raised:
            built({MAIN: source})
        return raised.exception

    def test_a_verb_called_from_several_places_is_refused(self):
        source = ONE[MAIN]
        warehouse = source + GO.replace("go:", "stock:").replace("customer device", "warehouse").replace("Go.", "Stock.")
        error = self.refusal(warehouse)
        self.assertIn('"record" crosses to the server here, and it is called from the customer device and the warehouse.',
                      error.message)
        self.assertEqual(source.splitlines()[error.line.number - 1], "  On the server:")
        self.assertIn("called from outside every place and the customer device", self.refusal(source + "Record 5.\n").message)


if __name__ == "__main__":
    unittest.main()
