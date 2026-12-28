"""A change counts as setting off only the reactions whose condition reads what it changes. Where that can't be told,
every change to the kind still counts, so a charge for something that was said or sent is never given back."""

import unittest

from englishscript import EnglishError, compile_source

WORLD = '''A stall has a helper (number), a cap (number), some tags (list of text), a partner (stall, if any), and a boss (boss).
A boss has a mood (number).
A stall can be lit.
A boss can be cross.
There is a boss called Bo whose mood is 1.
There is a stall called Ann whose helper is 0, whose cap is 2, whose tags are an empty list of text, and whose boss is Bo.
'''

PAID = '''To work at a stall:
  This verb spends $1.
  {change}
Within an allowance of $5:
  Try:
    Work at Ann.
    Fail because "no".
  If that fails:
    Try:
      Pay $5.
      Say "given back".
    If that fails:
      Say "kept".
'''

PAY = '''To pay a total (money):
  This verb spends the total.
'''


def ran(source):
    out = []
    compile_source("Use structured English.\n" + source).run(out=out.append, simulated=True)
    return out


def charge(definitions, trigger, change):
    reaction = f'Whenever {trigger}:\n  Say "heard".\n'
    return ran(WORLD + PAY + definitions + reaction + PAID.format(change=change))[-1]


HELPER = "Set the stall's helper to 3."
CAP = "Set the stall's cap to 9."
LIGHT = "Now the stall is lit."
UNLIGHT = "Now the stall is not lit."
BUSY = "A stall is busy when its helper is at least 2.\n"


class AChargeForWhatCannotBeHeardComesBack(unittest.TestCase):
    def test_a_property_the_condition_does_not_read(self):
        self.assertEqual(charge(BUSY, "a stall becomes busy", CAP), "given back")
        self.assertEqual(charge(BUSY, "a stall becomes busy", LIGHT), "given back")
        self.assertEqual(charge("", "a stall's helper changes", CAP), "given back")

    def test_a_mark_turned_the_other_way(self):
        self.assertEqual(charge("", "a stall becomes not lit", LIGHT), "given back")
        self.assertEqual(charge("", "a stall becomes lit", UNLIGHT), "given back")
        self.assertEqual(charge("", "a stall becomes lit", HELPER), "given back")


class AChargeForWhatMayBeHeardStays(unittest.TestCase):
    def kept(self, definitions, trigger, change):
        self.assertEqual(charge(definitions, trigger, change), "kept")

    def test_what_the_condition_reads(self):
        self.kept(BUSY, "a stall becomes busy", HELPER)
        self.kept("", "a stall's helper changes", HELPER)
        self.kept("", "a stall becomes lit", LIGHT)
        self.kept("", "a stall becomes not lit", UNLIGHT)
        self.kept("A stall is busy when its helper is at least its cap.\n", "a stall becomes busy", CAP)
        self.kept("A stall is busy when its partner is nothing.\n", "a stall becomes busy",
                  "Set the stall's partner to nothing.")
        self.kept("A stall is busy when it is lit or its cap is 0.\n", "a stall becomes busy", LIGHT)

    def test_an_adjective_that_reads_an_adjective(self):
        dark = "A stall is dark when it is not lit.\n"
        self.kept(dark, "a stall becomes dark", UNLIGHT)
        self.kept(dark + "A stall is gloomy when it is dark.\n", "a stall becomes gloomy", LIGHT)

    def test_what_is_read_through_something_else_stays_cautious(self):
        for definitions in (
            "A stall is busy when its boss's mood is less than 0.\n",
            "A stall is busy when the number of items in its tags is more than 0.\n",
            'A stall is busy when its tags contains "x".\n',
            "The room of a stall is its cap minus its helper.\nA stall is busy when its room is 0.\n",
            "The room of a stall is its cap minus its helper.\nThe spare of a stall is its room.\n"
            "A stall is busy when its spare is 0.\n",
            "To work out the need (number) of a stall:\n  The answer is the stall's cap.\n"
            "A stall is busy when the need of the stall is 2.\n",
            "A boss is grim when its mood is less than 0.\nA stall is busy when its boss is grim.\n",
            "A stall is busy when its boss is cross.\n",
            "A stall is busy when its partner is not nothing and its partner is lit.\n",
            "Keep each stall's cap as the stall's helper plus 1.\nA stall is busy when its cap is at least 2.\n",
        ):
            with self.subTest(definitions=definitions):
                self.kept(definitions, "a stall becomes busy", "Add \"y\" to the stall's tags.")
                self.kept(definitions, "a stall becomes busy", LIGHT)

    def test_a_chain_of_reactions_is_followed(self):
        chain = BUSY + "Whenever a stall becomes busy:\n  Set the stall's cap to 7.\n"
        self.kept(chain, "a stall's cap changes", HELPER)
        other = BUSY + '''A bell has a count (number).
There is a bell called Tower whose count is 0.
Whenever a stall becomes busy:
  Add 1 to Tower's count.
'''
        self.kept(other, "a bell's count changes", HELPER)


class StrandsClashOnlyOverWhatCanBeSetOff(unittest.TestCase):
    PROGRAM = '''Let the errands be an empty list of stalls.
{definitions}Whenever a stall becomes {word}:
  Add the stall to the errands.
To help a stall by a count (number):
  {change}
Whichever finishes first:
  Help Ann by 1.
  Help Ann by 2.
Say the number of items in the errands.
'''

    def clashes(self, definitions, word, change):
        try:
            ran(WORLD + self.PROGRAM.format(definitions=definitions, word=word, change=change))
        except EnglishError as error:
            self.assertIn('could clash over "errands"', error.message)
            return True
        return False

    def test_a_change_to_what_is_not_read_is_accepted(self):
        self.assertFalse(self.clashes("", "not lit", "Set the stall's helper to the count."))
        self.assertFalse(self.clashes("", "not lit", LIGHT))
        self.assertFalse(self.clashes(BUSY, "busy", "Set the stall's cap to the count."))

    def test_a_change_to_what_is_read_is_still_refused(self):
        self.assertTrue(self.clashes("", "lit", LIGHT))
        self.assertTrue(self.clashes(BUSY, "busy", "Set the stall's helper to the count."))
        self.assertTrue(self.clashes("A stall is dark when it is not lit.\n", "dark", LIGHT))


if __name__ == "__main__":
    unittest.main()
