"""A wait ends the turn, so "Wait until" first looks at kept values that have been worked out."""

import unittest

from englishscript import compile_source

CARDS = '''A card has a size (number) and a rank (number).
There is a card called M whose size is 1 and whose rank is 2.
Keep each card's rank as its size * 2.
Meanwhile:
  Wait for 5 seconds.
  Say "late".
  Subtract 4 from M's size.
'''
OLD = '''  Add 4 to M's size.
  Wait until M's rank is 2.
  Say "seen {M's rank}".
'''
NEW = '''  Add 4 to M's size.
  Wait until M's rank is 10.
  Say "seen {M's rank}".
'''
PLACES = {
    "verb": "To go:\n{}Go.\n",
    "strand": "Meanwhile:\n{}",
    "race": "Whichever succeeds first:\n  To run it.\n",
    "held try": "Try:\n{}If that fails:\n  Say \"failed\".\n",
}


def program(place, steps):
    if place == "race":
        return CARDS + "To run:\n" + steps + "To idle:\n  Wait for 20 seconds.\nWhichever succeeds first:\n  Run.\n  Idle.\n"
    return CARDS + PLACES[place].format(steps)


def ran(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


class WaitUntilKept(unittest.TestCase):
    def test_a_condition_true_only_of_the_old_value_waits(self):
        for place in PLACES:
            with self.subTest(place):
                self.assertEqual(ran(program(place, OLD)), ["late", "seen 2"])

    def test_a_condition_true_of_the_new_value_goes_on_at_once(self):
        for place in PLACES:
            with self.subTest(place):
                self.assertEqual(ran(program(place, NEW)), ["seen 10", "late"])


if __name__ == "__main__":
    unittest.main()
