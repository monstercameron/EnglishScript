"""What was asked of the things of a loop still holds of each when its round begins, unless another round may change it."""
import unittest

from englishscript import EnglishError, compile_source

SHIPS = '''A ship stage is one of waiting, moored or gone.
A ship stage may move from waiting to moored.
A ship stage may move from waiting to gone.
A ship has a size (number) and a stage (ship stage).
A ship is idle when its stage is waiting.
There is a ship called Gull whose size is 1 and whose stage is waiting.
There is a ship called Tern whose size is 5 and whose stage is waiting.
Let limit be 3.
'''
CAST_OFF = '''To cast off a ship:
  This verb works only when the ship's stage is waiting.
  Set the ship's stage to gone.
'''
WAITING = SHIPS + CAST_OFF + "For each ship whose stage is waiting:\n  Cast off the ship.\n"
LEAVE = "  Set the ship's stage to gone.\n"


class ChosenThingsInLoops(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('has no "Each time round" promise', caught.exception.message)

    def test_each_thing_is_still_as_it_was_chosen(self):
        for heading in (
            "For each ship whose stage is waiting:",
            "For each idle ship:",
            "For each ship whose size is more than limit and whose stage is waiting:",
            "For each ship whose stage is waiting in order of size:",
            "For each ship in all ships where the ship's stage is waiting:",
        ):
            with self.subTest(heading):
                compile_source(SHIPS + heading + "\n" + LEAVE).run(out=lambda _: None)

    def test_a_verb_may_be_what_changes_each(self):
        compile_source(WAITING).run(out=lambda _: None)
        compile_source(WAITING + "  Add 1 to the ship's size.\n").run(out=lambda _: None)

    def test_a_thing_can_be_changed_step_by_step(self):
        compile_source(SHIPS + "For each ship whose stage is waiting:\n  If the ship's size is more than 1:\n"
                       "    Subtract 1 from the ship's size.\n  Otherwise:\n  " + LEAVE).run(out=lambda _: None)

    def test_nothing_is_taken_for_granted_without_a_choice(self):
        self.refused(SHIPS + "For each ship:\n" + LEAVE)
        self.refused(SHIPS + "For each ship whose size is more than 0:\n" + LEAVE)
        self.refused(SHIPS + CAST_OFF + "For each ship:\n  Cast off the ship.\n")

    def test_another_round_may_change_the_later_things(self):
        self.refused(WAITING + "  If Tern's stage is waiting:\n    Set Tern's stage to gone.\n")
        self.refused(WAITING + "  For each boat in all ships where the ship's stage is waiting:\n    Cast off the boat.\n")
        self.refused(SHIPS + "Let mate be Tern.\n" + CAST_OFF.replace("  Set", "  If mate's stage is waiting:\n"
                     "    Set mate's stage to gone.\n  Otherwise:\n    Set")
                     + "For each ship whose stage is waiting:\n  Cast off the ship.\n")

    def test_a_reaction_may_change_the_later_things(self):
        self.refused(SHIPS + "Whenever a ship's size changes:\n  If Tern's stage is waiting:\n"
                     "    Set Tern's stage to gone.\n" + CAST_OFF
                     + "For each ship whose stage is waiting:\n  Cast off the ship.\n  Add 1 to the ship's size.\n")

    def test_what_a_choice_compares_with_may_change(self):
        source = SHIPS + '''To shrink a ship:
  This verb works only when the ship's size is at least limit.
  Subtract 1 from the ship's size.
For each ship whose size is at least limit:
  Shrink the ship.
'''
        compile_source(source)
        self.refused(source + "  Add 1 to limit.\n")


if __name__ == "__main__":
    unittest.main()
