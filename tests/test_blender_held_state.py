"""A failed "Try" that waited, a dropped race contender and a "Suppose:" leave the whole world as it was: each
program here is compared, part by part, with the same program whose block does nothing."""

import unittest

from englishscript import _held_state, compile_source
from englishscript.runtime import Thing, World

WORLD = '''Use structured English.
A ticket has a code (text).
No two tickets may have the same code.
A dial has a reading (number) and a level (number).
A dial can be lit.
A party has a title (text).
{keep}There is a ticket called T1 whose code is "A1".
There is a dial called Gauge whose reading is 1 and whose level is 2.
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
There is a party called Helper whose title is "Help".
To purchase an amount (money):
  This verb spends the amount.
  Say "bought".
Let picks be an empty list of numbers.
Let base be a snapshot of the world.
Do as a step called "first":
  Set Gauge's reading to 2.
'''
KEPT = WORLD.replace("{keep}", "Keep each dial's level as its reading * 2.\n")
PLAIN = WORLD.replace("{keep}", "")
RESTORES = ("restore", "restore and make")
BODIES = {
    "values": ["Add 5 to Gauge's reading.", "Now Gauge is lit.", "Add 1 to picks."],
    "uniqueness": ['Set T1\'s code to "A3".'],
    "made": ['Let extra be a new ticket whose code is "B1".', 'Let other be a new dial whose reading is 3 and whose level is 0.'],
    "undo": ['Undo the step called "first".'],
    "step": ['Do as a step called "second":', "  Add 1 to Gauge's reading."],
    "grant": ["Authorize Helper on behalf of Alice to purchase up to $50 until tomorrow."],
    "belief": ["According to Alice, Gauge is lit."],
    "obligation": ["Record that Store owes Alice a delivery within 30 seconds."],
    "restore": ["Restore the world to base.", "Set Gauge's reading to 7."],
    "restore and make": ["Restore the world to base.", 'Let extra be a new ticket whose code is "B1".'],
}


def indented(lines, by="  "):
    return "".join(by + line + "\n" for line in lines)


def tried(body):
    return ("Meanwhile:\n  Wait 9 seconds.\nTry:\n" + indented(body) + '  Wait 1 second.\n  Fail because "no".\n'
            'If that fails:\n  Say the problem.\n')


def raced(body):
    return ("To change things:\n" + indented(body or ['Say "".']) + "  Wait 5 seconds.\n"
            "Whichever finishes first:\n  Change things.\n  Wait 1 second.\n")


def supposed(body):
    return "Suppose:\n" + indented(body or ['Say "".'])


def shown(value, seen=()):
    if isinstance(value, Thing):
        if id(value) in seen:
            return value.name
        seen = (*seen, id(value))
        return (value.kind, value.name, value.removed, tuple(sorted(value.marks)),
                tuple((name, shown(each, seen)) for name, each in value.fields.items()))
    if isinstance(value, dict):
        return tuple(sorted((repr(shown(key, seen)), repr(shown(each, seen))) for key, each in value.items()
                            if each not in ({}, [], ())))
    if isinstance(value, (list, tuple)):
        return tuple(shown(each, seen) for each in value)
    if isinstance(value, (set, frozenset)):
        return tuple(sorted(repr(shown(each, seen)) for each in value))
    if callable(value):
        return "a function"
    if type(value).__name__.endswith("Snapshot"):
        return "a snapshot"
    return repr(value)


def parts(world):
    """Everything of the world that a block can change."""
    found = {name: shown(getattr(world, name)) for name in (*_held_state.MAPS, *_held_state.LISTS,
                                                           *_held_state.VALUES, *_held_state.COUNTERS)}
    found["things"] = shown({kind: items for kind, items in world.things.items() if items})
    found["globals"] = shown(world.globals.vars)
    found["past"] = shown(sorted(str(value) for value in world.past.values()))
    found["authorizations"] = shown(world.authorizations)
    found["unique_index"] = shown({rule: {key: thing.name for key, thing in holders.items()}
                                   for rule, holders in world.unique_index.items()})
    found["undo_steps"] = shown({name: step.reversed_done for name, step in getattr(world, "undo_steps", {}).items()})
    found["charges"] = shown(world.charges)
    return found


def ran(source):
    out = []
    world = compile_source(source).run(out=out.append, simulated=True, seed=1)
    return parts(world), out


class NothingLeft(unittest.TestCase):
    def check(self, block, name):
        start = PLAIN if name in RESTORES else KEPT
        changed, said = ran(start + block(BODIES[name]))
        untouched, expected = ran(start + block([]))
        self.assertEqual([line for line in said if line], [line for line in expected if line])
        for part in untouched:
            self.assertEqual(changed[part], untouched[part], part)

    def bodies(self, block, *skipped):
        for name in BODIES:
            if name not in skipped:
                with self.subTest(body=name):
                    self.check(block, name)

    def test_after_a_try_that_waited_and_failed(self):
        self.bodies(tried, "belief")

    def test_after_a_race_contender_is_dropped(self):
        self.bodies(raced, *RESTORES)

    def test_after_a_suppose(self):
        self.bodies(supposed, "step", "grant", "obligation")


class EveryPartIsClassified(unittest.TestCase):
    def test_no_attribute_of_the_world_is_left_out(self):
        program = compile_source(KEPT + tried(BODIES["values"] + BODIES["grant"]))
        world = program.run(out=[].append, simulated=True)
        for made in (World(out=[].append), world):
            self.assertEqual(sorted(set(vars(made)) - _held_state.CLASSIFIED), [],
                             "say in englishscript/_held_state.py how a dropped block leaves each of these")


if __name__ == "__main__":
    unittest.main()
