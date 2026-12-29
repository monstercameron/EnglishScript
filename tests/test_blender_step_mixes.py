"""Named steps, transfers, races and tables of things, put inside each other."""

import unittest

from englishscript.lexer import EnglishError
from tests.test_blender_heist_family import CAST, COUNT, NOTHING_HAPPENED, told

CALM = CAST.replace("Whenever Smaug becomes awake, add 1 to the scares.\n", "")
KINDS = CAST[:CAST.index("There is a dragon")]
GRAB = '''Do as a step called "the grab":
  Transfer 5 from Smaug's hoard to Nib's loot.
'''
SNEAK = '''To sneak away {order}:
  Do as a step called "{order}":
    Transfer 4 from Smaug's hoard to {goblin}'s loot.
  Wait for {seconds} seconds.
  Undo "{order}".
  Transfer 1 from Smaug's hoard to {goblin}'s loot.
'''
ROWS = "There are goblins with a loot and a nap, in that order:\n  Nib has 1 and 2.\n"


def tally(nib=0, pock=0, smaug=20):
    return f"Nib {nib}, Pock {pock}, Grub 0, Smaug {smaug}, temper 0, scares 0."


class StepMixes(unittest.TestCase):
    def says(self, lines, source, cast=CAST):
        self.assertEqual(told(cast + source + COUNT), lines)

    def refused(self, message, source):
        with self.assertRaisesRegex(EnglishError, message):
            told(source)

    def race(self, first, second, after=""):
        return (f"{GRAB}To repent:\n  Undo \"the grab\".\n  Wait for {first} seconds.\nTo dig:\n  Wait for {second} seconds.\n"
                f"  Transfer 1 from Smaug's hoard to Pock's loot.\nWhichever succeeds first:\n  Repent.\n  Dig.\n{after}")

    def test_undo_of_transfers(self):
        more = "  Transfer 2 from Smaug's hoard to Pock's loot.\n"
        self.says([NOTHING_HAPPENED], GRAB + more + 'Undo "the grab".\n')
        self.says(["Too late.", tally(5, 2, 13)],
                  GRAB + more.strip() + '\nTry, undo "the grab".\nIf that fails, say "Too late.".\n')
        self.says(["Caught.", NOTHING_HAPPENED], GRAB + 'Try:\n  Undo "the grab".\n  Transfer 21 from Smaug\'s hoard to '
                  'Pock\'s loot.\nIf that fails, say "Caught.".\nUndo "the grab".\n')
        self.says(["20", tally(5, 0, 15)], GRAB + "Suppose:\n  Undo \"the grab\".\n  Say Smaug's hoard.\n")

    def test_a_strand_that_undoes_and_loses(self):
        self.says([tally(5, 1, 14)], self.race(5, 1))
        self.says([tally(0, 0, 20)], GRAB + 'To repent:\n  Undo "the grab".\n  Wait for 5 seconds.\nWhichever succeeds first:\n'
                  '  Repent.\n  Wait for 1 second.\nUndo "the grab".\n')

    def test_a_strand_that_undoes_and_wins(self):
        self.says(["Already undone.", NOTHING_HAPPENED],
                  self.race(1, 5, 'Try, undo "the grab".\nIf that fails, say "Already undone.".\n'))

    def test_a_step_in_each_strand(self):
        strands = SNEAK.format(order="first", goblin="Nib", seconds=3) + SNEAK.format(order="second", goblin="Pock", seconds=1)
        self.says([tally(0, 1, 19)], strands + "Whichever succeeds first:\n  Sneak away first.\n  Sneak away second.\n", CALM)
        self.says(['No step called "first" has been recorded.', tally(0, 1, 19)],
                  strands + "Whichever succeeds first:\n  Sneak away first.\n  Sneak away second.\n"
                  'Try, undo "first".\nIf that fails, say the problem.\n', CALM)

    def test_a_new_thing_of_a_losing_step(self):
        self.assertEqual(told(CALM + '''To hire slowly:
  Do as a step called "hiring":
    Let recruit be a new goblin whose loot is 0 and whose nap is 1.
    Transfer 1 from Smaug's hoard to recruit's loot.
  Wait for 5 seconds.
Whichever succeeds first:
  Hire slowly.
  Wait for 1 second.
Say "{the number of goblins}, {Smaug's hoard}".
'''), ["3, 20"])

    def test_a_race_inside_a_step(self):
        self.refused("A reversible step cannot wait", CALM + 'Do as a step called "the race":\n  Whichever succeeds first:\n'
                     "    Wait for 1 second.\n    Wait for 2 seconds.\n")

    def test_a_row_that_breaks_a_rule_stops_there(self):
        rule = "A goblin's loot is never more than 3.\n"
        self.assertEqual(told(KINDS + rule + 'Say "Night falls.".\n' + ROWS + "  Pock has 4 and 3.\n  Grub has 0 and 1.\n"),
                         ["Night falls.", 'stopped: Pock would break a rule: "A goblin\'s loot is never more than 3."'])

    def test_a_table_belongs_at_the_top_level(self):
        inside = "".join(f"  {line}\n" for line in ROWS.splitlines())
        for block in ("Suppose:\n", "To gather:\n"):
            with self.subTest(block):
                self.refused("belongs at the top level", KINDS + block + inside)
        self.refused("belongs at the top level", f'{KINDS}Try:\n{inside}If that fails, say "Caught.".\n')


if __name__ == "__main__":
    unittest.main()
