"""A reaction carried out "only the first time", and what a definition doesn't set off, in a native program."""

import unittest

from englishscript import compile_source
from englishscript.native.c_program import emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from tests.test_native_program_reactions import HAS_COMPILER, _run_both

CAVE = """A dragon has a hoard (number).
A dragon can be asleep.
A dragon can be awake.
There is a dragon called Smaug whose hoard is 1.
There is a dragon called Fafnir whose hoard is 2.
Let the naps be 0.
"""
YAWN = """Whenever Smaug becomes asleep, only the first time:
  Say "yawn".
  Add 1 to the naps.
"""
NAP = "Now Smaug is asleep.\nNow Smaug is not asleep.\n"
TOLD = 'Say "{the naps} naps".\n'


@unittest.skipUnless(HAS_COMPILER, "needs a C compiler")
class TheFirstTime(unittest.TestCase):
    def same(self, source, *lines):
        interpreted, built = _run_both(CAVE + source)
        self.assertEqual(interpreted, ("".join(line + "\n" for line in lines), "", 0))
        self.assertEqual(built, interpreted)

    def test_once_in_the_run(self):
        self.same(YAWN + NAP + NAP + TOLD, "yawn", "1 naps")

    def test_once_for_each(self):
        self.same('Whenever a dragon becomes asleep, only the first time for each dragon:\n  Say "{the dragon} yawns".\n'
                  + NAP + "Now Fafnir is asleep.\n" + NAP, "Smaug yawns", "Fafnir yawns")

    def test_a_time_that_a_failed_try_puts_back_does_not_count(self):
        self.same(YAWN + 'Try:\n  Now Smaug is asleep.\n  Fail because "noise".\nIf that fails:\n  Say "{the naps} naps".\n'
                  + NAP + NAP + TOLD, "yawn", "0 naps", "yawn", "1 naps")

    def test_a_reaction_that_fails_has_not_had_its_time(self):
        self.same("""Whenever Smaug becomes asleep, only the first time:
  Say "yawn".
  If the naps is 0, fail because "noise".
Try:
  Now Smaug is asleep.
If that fails:
  Say the problem.
Set the naps to 1.
""" + NAP + NAP, "yawn", "noise", "yawn")

    def test_one_that_sets_itself_off(self):
        self.same("Whenever Smaug's hoard changes, only the first time:\n  Add 5 to Smaug's hoard.\n"
                  "Add 1 to Smaug's hoard.\nAdd 1 to Smaug's hoard.\nSay Smaug's hoard.\n", "8")

    def test_two_triggers_share_one_time(self):
        self.same('Whenever Smaug becomes asleep or Smaug becomes awake, only the first time:\n  Say "turned".\n'
                  "Now Smaug is awake.\n" + NAP, "turned")

    def test_beside_others_on_the_same_change(self):
        self.same(YAWN + 'Whenever Smaug becomes asleep:\n  Say "snore".\n' + YAWN.replace("yawn", "sigh") + NAP + NAP + TOLD,
                  "yawn", "snore", "sigh", "snore", "2 naps")

    def test_a_definition_settles_nothing(self):
        self.same('Whenever everything has settled:\n  Say "settled".\n' + YAWN + 'Say "a".\n' + NAP,
                  "a", "yawn", "settled", "settled")

    def test_a_definition_does_not_end_a_turn_with_a_kept_value(self):
        self.same('Whenever everything has settled:\n  Say "settled {Smaug\'s hoard}".\n'
                  "Keep Smaug's hoard as the naps + 1.\n" + YAWN + 'Say "a".\n' + NAP,
                  "settled 1", "a", "yawn", "settled 2", "settled 2")


class StillRefused(unittest.TestCase):
    def test_in_a_waiting_try_and_beside_it(self):
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(compile_source(CAVE + YAWN.replace("  Add 1 to the naps.\n", "") + """Meanwhile:
  Now Smaug is asleep.
Try:
  Now Smaug is asleep.
  Wait for 1 second.
If that fails:
  Say "f".
"""))


if __name__ == "__main__":
    unittest.main()
