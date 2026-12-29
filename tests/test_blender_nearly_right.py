"""Messages for sentences that are nearly right, each with the sentence to write instead (findings 890, 893, 896, 897)."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

KINDS = """A dragon has a hoard (number).
A goblin has a loot (number).
A dragon can be awake.
"""
THINGS = """There is a dragon called Smaug whose hoard is 15.
There is a goblin called Nib whose loot is 0.
"""
STEAL = """To steal some coins (number) from a dragon for a goblin:
  This verb works only when the coins is at most the dragon's hoard.
{promise}  Subtract the coins from the dragon's hoard.
  Add the coins to the goblin's loot.
"""


class NearlyRight(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        return caught.exception

    def runs(self, source):
        said = []
        compile_source(source).run(said.append, simulated=True)
        return said

    def test_adjectives_that_lead_back_to_each_other(self):
        error = self.refused(KINDS + "A dragon is loud when it is grumpy.\nA dragon is grumpy when it is loud.\n")
        self.assertIn('"grumpy", on line 5, leads back to "loud"', error.message)
        self.assertNotIn("Define it first", error.hint)

    def test_through_a_third_one(self):
        error = self.refused(KINDS + "A dragon is loud when it is grumpy.\nA dragon is grumpy when it is cross.\n"
                             "A dragon is cross when it is loud.\n")
        self.assertIn('leads back to "loud"', error.message)

    def test_an_adjective_from_itself(self):
        error = self.refused(KINDS + "A dragon is loud when it is loud.\n")
        self.assertIn("can't be worked out from itself", error.message)

    def test_an_adjective_defined_further_down(self):
        source = KINDS + THINGS + "Say whether Smaug is rich.\nA dragon is rich when its hoard is more than 9.\n"
        self.assertEqual(self.refused(source).message, '"rich" is defined further down, on line 7.')

    def test_an_adjective_defined_nowhere(self):
        error = self.refused(KINDS + "A dragon is loud when it is grumpy.\n")
        self.assertIn("Define it first", error.hint)

    def test_a_reaction_to_what_is_worked_out(self):
        before = KINDS + "To work out the fury (number) of a dragon:\n  The answer is its hoard times 2.\n"
        error = self.refused(before + THINGS + "Whenever Smaug's fury changes:\n  Say \"x\".\n")
        self.assertIn("A dragon's fury is worked out", error.message)
        self.assertIn('"A dragon is ... when its fury is ..."', error.hint)
        self.assertEqual(self.runs(
            before + "A dragon is furious when its fury is at least 40.\n" + THINGS
            + "Whenever Smaug becomes furious:\n  Say \"x\".\nSet Smaug's hoard to 30.\n"), ["x"])

    def test_once_shows_both_meanings(self):
        for opening in ("Once Smaug is awake:", "When Smaug becomes awake:", "Every time Smaug becomes awake:"):
            hint = self.refused(KINDS + THINGS + opening + '\n  Say "x".\n').hint
            self.assertIn('"Whenever Smaug becomes awake:"', hint, opening)
            self.assertIn('"Whenever Smaug becomes awake, only the first time:"', hint, opening)
        for right in ("", ", only the first time"):
            self.assertEqual(self.runs(KINDS + THINGS + f'Whenever Smaug becomes awake{right}:\n  Say "x".\n'
                                       "Now Smaug is awake.\n"), ["x"])

    def test_after_something_has_lasted(self):
        error = self.refused(KINDS + THINGS + 'After Smaug has been awake for 5 seconds:\n  Say "x".\n')
        self.assertEqual(error.hint, 'Write "Whenever Smaug has been awake for 5 seconds:".')
        self.assertIn("Wait for 1 second", self.refused(KINDS + THINGS + 'After 5 seconds:\n  Say "x".\n').hint)

    def test_keep_in_a_block(self):
        error = self.refused(KINDS + THINGS + "While Smaug is awake:\n  Keep Smaug's hoard as 3.\n")
        self.assertIn("write \"Set Smaug's hoard to 3.\"", error.hint)

    def test_keep_without_a_condition(self):
        for source in ("While Smaug is awake:\n  Keep Smaug awake.\n", "Keep Smaug awake.\n"):
            hint = self.refused(KINDS + THINGS + source).hint
            self.assertIn('"Keep Smaug awake when ..."', hint)
            self.assertIn('"Now Smaug is awake."', hint)
        self.assertEqual(self.runs(KINDS + THINGS + "Keep Smaug awake when Smaug's hoard is more than 3.\n"
                                   "Say whether Smaug is awake.\n"), ["yes"])

    def test_suppose_with_what_is_imagined(self):
        for said, right in (("Smaug is awake", "Now Smaug is awake."), ("Smaug's hoard is 3", "Set Smaug's hoard to 3.")):
            error = self.refused(KINDS + THINGS + f'Suppose {said}:\n  Say "x".\n')
            self.assertIn(f"Suppose:\n      {right}", error.hint)
            compile_source(KINDS + THINGS + f"Suppose:\n  {right}\n")

    def test_an_imagined_value_by_its_own_name(self):
        imagined = KINDS + THINGS + ("In an imaginary world, giving (number) and let the haul be the result:\n"
                                     "  The answer is 3.\n")
        error = self.refused(imagined + "Set Smaug's hoard to the haul.\n")
        self.assertIn('"Adapt the haul to reality and let the amount be the result where:"', error.hint)
        self.assertEqual(self.runs(
            imagined + "Adapt the haul to reality and let the amount be the result where:\n  the amount is at most 100.\n"
            "Set Smaug's hoard to the amount.\nSay Smaug's hoard.\n"), ["3"])

    def test_what_a_verb_leaves_behind(self):
        twice = THINGS + "Steal 5 from Smaug for Nib.\nSteal 5 from Smaug for Nib.\nSay Smaug's hoard.\n"
        error = self.refused(KINDS + STEAL.format(promise="") + twice)
        self.assertIn('"Steal" changes Smaug\'s hoard, and what it leaves there is known here only', error.message)
        self.assertIn("By the end, the dragon's hoard is ...", error.hint)
        promise = "  By the end, the dragon's hoard is the dragon's hoard as it was - the coins.\n"
        self.assertEqual(self.runs(KINDS + STEAL.format(promise=promise) + twice), ["5"])

    def test_a_value_the_program_sets_itself_blames_no_verb(self):
        error = self.refused(KINDS + STEAL.format(promise="") + THINGS + "Steal 5 from Smaug for Nib.\n"
                             "Set Smaug's hoard to 2.\nSteal 5 from Smaug for Nib.\n")
        self.assertIn("Smaug's hoard is 2.", error.message)
        self.assertNotIn("leaves there", error.message)

    def test_the_thing_that_breaks_a_condition_about_every_one(self):
        source = ("A goblin has a loot (number).\nThere is a goblin called Nib whose loot is 3.\n"
                  "There is a goblin called Zog whose loot is {loot}.\nTo feast:\n"
                  "  This verb works only when {condition}.\n  Say \"yum\".\nFeast.\n")
        for condition in ("every goblin's loot is less than 10", "no goblin's loot is 14"):
            error = self.refused(source.format(loot=14, condition=condition))
            self.assertIn("This fails when Zog's loot is 14.", error.message)
            self.assertEqual(self.runs(source.format(loot=4, condition=condition)), ["yum"])


if __name__ == "__main__":
    unittest.main()
