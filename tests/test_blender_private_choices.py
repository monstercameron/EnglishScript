"""Which snapshot or patch is kept, and what name work or a step goes by, can be seen later.
So private data may not choose either."""

import unittest

from englishscript import EnglishError, compile_source

WORLD = '''A pet has a private weight (number).
A lobby has a count (number).
There is a lobby called Front whose count is 0.
There is a pet called Rex whose weight is 9.
'''

PICTURES = '''Let saved be a snapshot of the world.
Add 1 to Front's count.
Let later be a snapshot of the world.
Add 1 to Front's count.
Let chosen be saved.
'''

PATCH = "Let change be the differences from saved to the world.\n"

SEEN = 'Write "{Front\'s count}" to the file "o".\n'

CHECK = "If Rex's weight is more than 5:\n"

BACK = "Restore the world to chosen.\n"


def refused(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    raise AssertionError("compiled")


class Snapshots(unittest.TestCase):
    def test_none_is_kept_under_a_private_check(self):
        for keep in (CHECK + "  Set chosen to later.\n",
                     CHECK + "  Set chosen to a snapshot of the world.\n",
                     CHECK + '  Say "big".\nOtherwise:\n  Set chosen to later.\n',
                     "Repeat Rex's weight minus 8 times:\n  Set chosen to later.\n",
                     "Try:\n  Let part be 1 divided by (Rex's weight minus 9).\n  Set chosen to later.\n"
                     'If that fails:\n  Say "no".\n'):
            self.assertIn("reveal private", refused(WORLD + PICTURES + keep + BACK + SEEN), keep)

    def test_nor_by_a_verb_a_reaction_or_work(self):
        verb = "To move the mark:\n  Set chosen to later.\n"
        for keep in (verb + CHECK + "  Move the mark.\n",
                     "Whenever Rex's weight changes:\n  Set chosen to later.\n",
                     'Meanwhile, as "w":\n  If Rex\'s weight is more than 5:\n    Set chosen to later.\n',
                     CHECK + '  Meanwhile, as "w":\n    Set chosen to later.\n'):
            self.assertIn("reveal private", refused(WORLD + PICTURES + keep + SEEN), keep)

    def test_nor_is_one_picked_by_a_private_value(self):
        for keep in ("Set chosen to saved if Rex's weight is more than 5, otherwise later.\n" + BACK,
                     "Let held be saved if Rex's weight is more than 5, otherwise later.\n"
                     "Restore the world to held.\n",
                     "Let held be saved if Rex's weight is more than 5, otherwise later.\n"
                     "Set Front's count to the count of Front in held.\n"):
            self.assertIn("by private data", refused(WORLD + PICTURES + keep + SEEN), keep)

    def test_a_patch_is_kept_the_same_way(self):
        keep = PATCH + "Let other be the differences from later to the world.\n" + CHECK + "  Set change to other.\n"
        self.assertIn("reveal private", refused(WORLD + PICTURES + keep + "Reverse change on the world.\n" + SEEN))

    def test_a_role_may_not_hand_the_choice_in(self):
        verb = '''To rewind a n (number):
  This verb changes only each lobby's count.
  Let held be a snapshot of the world.
  Add 1 to Front's count.
  Let other be a snapshot of the world.
  If n is more than 5:
    Set held to other.
  Restore the world to held.
'''
        self.assertIn("private data", refused(WORLD + verb + "Rewind Rex's weight.\n" + SEEN))
        compile_source(WORLD + verb + "Rewind 9.\n" + SEEN)

    def test_public_data_may_still_choose(self):
        for keep in ("If Front's count is more than 1:\n  Set chosen to later.\n",
                     "Set chosen to saved if Front's count is more than 1, otherwise later.\n",
                     "Set chosen to later.\n"):
            compile_source(WORLD + PICTURES + keep + BACK + SEEN)

    def test_one_may_be_taken_inside_a_private_check(self):
        compile_source(WORLD + PICTURES + CHECK + '  Let inner be a snapshot of the world.\n  Say "ok".\n' + SEEN)


class Names(unittest.TestCase):
    def test_a_step_is_not_named_by_private_data(self):
        self.assertIn("The name of a step can't hold private data", refused(
            WORLD + 'Do as a step called "a{Rex\'s weight}":\n  Add 1 to Front\'s count.\n'))
        for named in ("Let tally be 0.\nSet tally to Rex's weight.\n"
                      'Do as a step called "a{tally}":\n  Add 1 to Front\'s count.\n',
                      'Do as a step called "a9":\n  Add 1 to Front\'s count.\n'
                      "Let tally be 0.\nSet tally to Rex's weight.\n"
                      'Try:\n  Undo "a{tally}".\nIf that fails:\n  Say "no".\n'):
            self.assertIn("The name of a step can't hold private data", refused(WORLD + named + SEEN), named)

    def test_nor_through_a_role(self):
        for named in ('To start a n (number):\n  Do as a step called "a{the n}":\n    Add 1 to Front\'s count.\n'
                      "Start Rex's weight.\n",
                      'To drop a n (number):\n  Try:\n    Undo "a{the n}".\n  If that fails:\n    Say "no".\n'
                      "Drop Rex's weight.\n",
                      'To start a n (number):\n  Meanwhile, as "a{the n}":\n    Add 1 to Front\'s count.\n'
                      "Start Rex's weight.\n"):
            self.assertIn("private data", refused(WORLD + named + SEEN), named)

    def test_a_public_name_still_works(self):
        compile_source(WORLD + 'To start a n (number):\n  Do as a step called "a{the n}":\n'
                       '    Add 1 to Front\'s count.\nStart 5.\nUndo "a5".\n'
                       'Do as a step called "feed {Rex}":\n  Add 1 to Front\'s count.\n' + SEEN)


if __name__ == "__main__":
    unittest.main()
