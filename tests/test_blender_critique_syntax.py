import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

LAIR = (
    "A coin is a unit of treasure.\n"
    "A coin count is a whole number that is at least 0.\n"
    "A temper is a number between 0 and 10.\n"
    "A dragon has a hoard (coin count) and a temper (temper).\n"
    "A goblin has a loot (number), a nap duration (time) and a friend (goblin, if any).\n"
    "A goblin starts with a loot of 0.\n"
    "There is a dragon called Smaug whose hoard is 20 and whose temper is 0.\n"
    "There is a goblin called Nib whose nap duration is 3 seconds.\n"
    "There is a goblin called Pock whose nap duration is 1 second.\n"
)


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class CritiqueSyntaxTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaisesRegex(EnglishError, words):
            compile_source(source)

    def test_a_wait_takes_the_time_a_goblin_holds(self):
        self.assertEqual(said(LAIR + "Wait for Nib's nap duration.\nSay Nib's nap duration.\n"), ["3 seconds"])

    def test_a_closing_quote_ends_a_sentence(self):
        self.assertEqual(said('Say "Hello."\n'), ["Hello."])

    def test_a_unit_after_an_amount(self):
        source = (LAIR + "To pinch a sum (treasure):\n  Say \"{the sum shown in coins}\".\n"
                  "Pinch 20 coins.\n")
        self.assertEqual(said(source), ["20 coins"])

    def test_if_that_fails_comes_straight_after_its_try(self):
        self.refused(LAIR + 'Say "x".\nIf that fails, say "no".\n', "straight after")

    def test_the_total_and_a_named_problem(self):
        source = (LAIR + "A jam is a kind of problem.\nTo stick:\n"
                  '  Fail because of a jam, saying "stuck".\nTry, stick.\n'
                  "If that fails because of a jam, say the problem.\nSay the total loot of goblins.\n")
        self.assertEqual(said(source), ["stuck", "0"])

    def test_coins_are_whole_and_tempers_bounded(self):
        source = (LAIR + 'Try, subtract 21 from Smaug\'s hoard.\nIf that fails, say "no".\n'
                  'Try, set Smaug\'s hoard to 5 / 2.\nIf that fails, say "no".\n'
                  'Try, add 11 to Smaug\'s temper.\nIf that fails, say "no".\n'
                  'Say "{Smaug\'s hoard} {Smaug\'s temper}".\n')
        self.assertEqual(said(source), ["no", "no", "no", "20 0"])

    def test_a_missing_friend_must_be_asked_about(self):
        self.refused(LAIR + "Say Nib's friend's loot + 1.\n", "may be nothing")
        self.assertEqual(said(LAIR + "Say Nib's friend's loot.\n"), ["nothing"])

    def test_a_name_is_built_in_and_stays(self):
        self.assertEqual(said(LAIR + "Say Nib's name.\n"), ["Nib"])
        self.refused(LAIR + 'Set Nib\'s name to "Nob".\n', "isn't something that can be changed")

    def test_a_thing_is_shared_and_a_list_is_copied(self):
        source = (LAIR + "Let culprit be Nib.\nSet culprit's loot to 5.\nSay Nib's loot.\n"
                  "Let haul be a list of 1.\nLet kept be haul.\nAdd 2 to haul.\n"
                  "Say the number of items in kept.\n")
        self.assertEqual(said(source), ["5", "1"])

    def test_a_ruby_has_one_holder_and_a_goblin_one_ruby(self):
        source = (LAIR + "A ruby has a holder (goblin, if any).\nNo two rubies may have the same holder.\n"
                  "There is a ruby called Redstone whose holder is Pock.\nThere is a ruby called Bluestone.\n"
                  'Try, set Bluestone\'s holder to Pock.\nIf that fails, say "taken".\n'
                  "Say the number of Pock's rubies.\n")
        self.assertEqual(said(source), ["taken", "1"])

    def test_a_name_is_made_once_and_changed_with_set(self):
        self.refused(LAIR + "There is a goblin called Nib whose nap duration is 1 second.\n", "is already a goblin")
        source = LAIR + 'Let other be a new goblin called "Nib" whose nap duration is 1 second.\nSay the number of goblins.\n'
        self.assertEqual(said(source), ["3"])


if __name__ == "__main__":
    unittest.main()
