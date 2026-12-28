"""References and collections with the heist's dragon and goblins (issues #186 and #192)."""

import unittest

from englishscript import EnglishError, compile_source

DRAGON = '''A dragon has a hoard (number) and a temper (number).
A dragon is awake when its temper is at least 3.
A goblin has a loot (number), a nap (number) and a tribe (text).
A goblin is sleeping when its nap is more than 1.
A goblin can be scared.
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
'''
HEIST = DRAGON + '''There is a goblin called Nib whose loot is 0 and whose nap is 3 and whose tribe is "moss".
There is a goblin called Pock whose loot is 7 and whose nap is 1 and whose tribe is "rock".
There is a goblin called Grub whose loot is 7 and whose nap is 2 and whose tribe is "moss".
'''


class Heist(unittest.TestCase):
    def said(self, source, *lines, world=HEIST):
        out = []
        compile_source(world + source + "\n").run(out=out.append)
        self.assertEqual(out, list(lines), source)

    def refused(self, source, *words, world=HEIST):
        with self.assertRaises(EnglishError, msg=source) as caught:
            compile_source(world + source + "\n")
        said = f"{caught.exception.message} {caught.exception.hint or ''}"
        for word in words:
            self.assertIn(word, said, source)


class References(Heist):
    def test_a_pronoun_with_two_things_in_view_is_refused(self):
        both = ("can be read two ways", "the dragon", "the goblin")
        self.refused("For each goblin:\n  For each dragon:\n    Say its hoard.", *both)
        self.refused("For each goblin:\n  For each dragon:\n    Say it.", *both)
        self.refused('To wake a dragon for a goblin:\n  Say "{it}".', *both)
        self.refused("For each goblin:\n  For each pal in goblins:\n    Say its loot.", "the pal's loot", "the goblin's loot")

    def test_a_pronoun_with_nothing_in_view_is_refused(self):
        for sentence in ("Say it.", "Set Smaug's temper to 5.\nSay its temper.",
                         'Whenever a goblin becomes scared or a dragon becomes awake:\n  Say "{it}".'):
            self.refused(sentence, "doesn't refer to anything here")

    def test_a_pronoun_follows_the_only_thing_in_view(self):
        self.said("For each goblin:\n  For each dragon:\n    Say \"x\".\n  Say its loot.", "x", "0", "x", "7", "x", "7")
        self.said('Whenever a goblin\'s loot changes:\n  Say "{it} has {its loot}".\nSet Nib\'s loot to 5.', "Nib has 5")

    def test_nothing_refers_back_to_a_sentence(self):
        for sentence in ("Set Nib's loot to 5.\nAdd 1 to that.", "If Nib is sleeping, say 1.\nIf so, say 2.",
                         "Do as a step called \"grab\":\n  Add 1 to Nib's loot.\nUndo that."):
            self.refused(sentence)

    def test_a_verb_may_share_its_word_with_a_name_or_a_property(self):
        self.said("To loot a goblin:\n  Set the goblin's loot to 1.\nLoot Pock.\nSay Pock's loot.", "1")
        self.said('Let the guard be 3.\nTo guard a goblin:\n  Say "{the goblin}: {the guard}".\nGuard Pock.', "Pock: 3")

    def test_a_word_of_the_language_is_refused_in_a_name(self):
        self.refused('There is a goblin called It whose loot is 0 and whose nap is 0 and whose tribe is "".', "pronoun")
        self.refused("A sack has a set (number).", '"set" already has a meaning')
        self.said("Let the first be 8.\nLet total be 3.\nSay the first.\nSay total.", "8", "3")

    def test_possessives_chain(self):
        gang = ("A gang has a chief (goblin) and a rival (goblin).\n"
                "There is a gang called Moss whose chief is Nib and whose rival is Pock.\n")
        self.said(gang + "Say Moss's rival's loot.\nSay the rival of Moss.\nFor each gang, say its chief's nap.",
                  "7", "Pock", "3")

    def test_an_irregular_plural_is_stated_with_the_kind(self):
        self.said("A wolf (plural wolves) has an age (number).\nThere is a wolf called Bo whose age is 3.\n"
                  "Say the number of wolves.", "1")

    def test_two_things_cannot_be_given_one_name(self):
        self.refused('There is a goblin called Nib whose loot is 3 and whose nap is 1 and whose tribe is "x".',
                     '"nib" already means something')
        self.refused("There is a dragon called Nib whose hoard is 3 and whose temper is 1.", '"nib" already means something')

    def test_the_kind_needs_exactly_one_in_view(self):
        self.refused("Say the goblin.", "Which goblin?")
        self.refused("For each goblin:\n  For each goblin:\n    Say the goblin.", "would mean two things")

    def test_and_with_or_is_refused_until_brackets_say_which(self):
        self.refused("If Nib is sleeping and Pock is sleeping or Smaug is awake, say 1.", 'mixes "and" with "or"')
        self.said("If (Nib is sleeping and Pock is sleeping) or Smaug is not awake, say 1.", "1")
        self.refused("If Nib or Pock is sleeping, say 1.")
        self.refused("If Nib's loot is not at least 2 or more than 9, say 1.", "not clear whether")


class TheOuterThingInAFilter(Heist):
    OUTER = "one already in view"

    def test_the_kind_inside_where_is_refused_when_one_is_in_view(self):
        for source in ("For each goblin:\n  Say the number of goblins where the goblin's loot is more than 3.",
                       "For each goblin:\n  If there is a goblin where the goblin's loot is 7, say it.",
                       "For each goblin:\n  If no goblin where the goblin is scared is sleeping, say 1.",
                       "For each goblin:\n  Say the number of goblins where (the goblin's loot is 7 or the goblin's nap is 1).",
                       "For each goblin:\n  Say the number of goblins where Nib's loot is the goblin's loot.",
                       "For each goblin:\n  For each pal in goblins where the goblin's loot is 7, say the pal.",
                       'To greet a goblin:\n  Say the total loot of goblins where the goblin is sleeping.',
                       'The kin of a goblin is the number of goblins where the goblin\'s tribe is "moss".',
                       "Let team be a list of Nib and Pock.\nFor each goblin:\n"
                       "  Let some_left be team where the goblin's loot is 7."):
            self.refused(source, self.OUTER, "each goblin tried", "the goblin in view")

    def test_both_readings_it_shows_work(self):
        loop = "For each goblin:\n"
        self.refused(loop + "  Say the number of goblins where the goblin's loot is 7 and the goblin's nap is 1.",
                     "\"where each other's loot is 7 and the other's nap is 1\"", '"Let the chosen be the goblin."',
                     "\"where the chosen's loot is 7 and the chosen's nap is 1\"")
        self.said(loop + "  Say the number of goblins where each other's loot is 7 and the other's nap is 1.", "1", "1", "1")
        self.said(loop + "  Let the chosen be the goblin.\n"
                  "  Say the number of goblins where the chosen's loot is 7 and the chosen's nap is 1.", "0", "3", "0")

    def test_a_filter_that_names_its_own_thing_may_speak_of_the_one_in_view(self):
        self.said("For each goblin:\n  Say the number of goblins where each pal's loot is more than the goblin's nap.",
                  "2", "2", "2")
        self.said("For each goblin:\n  For each pal in goblins where the pal's nap is more than the goblin's nap, say the pal.",
                  "Nib", "Grub", "Nib")

    def test_with_none_in_view_the_kind_is_the_thing_tried(self):
        self.said("Say the number of goblins where the goblin's loot is more than 3.", "2")
        self.said("For each dragon:\n  Say the number of goblins where the goblin's loot is more than the dragon's temper.", "2")


class Collections(Heist):
    def test_choosing_and_ordering(self):
        self.said("For each goblin whose loot is more than 5, say it.", "Pock", "Grub")
        self.said("For each goblin in reverse order of loot, say it.", "Pock", "Grub", "Nib")
        self.said("For each goblin among Nib and Pock, say it.", "Nib", "Pock")
        self.said("For each goblin where it is not Nib, say it.", "Pock", "Grub")
        self.said("For each pal in items 1 to 2 of (goblins in reverse order of nap), say the pal.", "Nib", "Grub")

    def test_adding_up(self):
        self.said("Say the total loot of goblins.\nSay the total loot of sleeping goblins.\n"
                  "Say the average nap of goblins or else 0.", "14", "7", "2")

    def test_asking_about_all_some_and_none(self):
        self.said("Say whether every goblin is sleeping.\nSay whether every goblin's nap is more than 0.\n"
                  "Say whether at least one goblin is sleeping.\nSay whether no goblin is scared.", "no", "yes", "yes", "yes")

    def test_groups_distinct_values_and_pairs(self):
        self.said("For each batch of goblins grouped by tribe:\n"
                  "  Say \"{the batch's key}: {the number of items in the batch's items}\".", "moss: 2", "rock: 1")
        self.said("For each t in the unique items of (the tribe of each goblin), say the t.", "moss", "rock")
        self.said("For each one at i in goblins:\n  For each two at j in goblins:\n"
                  "    If j is more than i, say \"{the one} {the two}\".", "Nib Pock", "Nib Grub", "Pock Grub")

    def test_the_one_made_first_is_picked_when_two_tie(self):
        self.said("Say the goblin with the largest loot or else Nib.", "Pock")
        self.said("For each goblin whose loot is the largest loot of goblins, say it.", "Pock", "Grub")

    def test_when_there_are_none(self):
        self.said("Say the total loot of goblins.\nSay the number of goblins.\nSay whether every goblin is scared.\n"
                  "Say whether at least one goblin is scared.\nSay the average loot of goblins or else 0.\n"
                  "Say whether the goblin with the largest loot is nothing.\nFor each goblin, say it.",
                  "0", "0", "yes", "no", "0", "yes", world=DRAGON)
        self.said("Use the random library.\nPick from all goblins and let the winner be the result.\n"
                  "Say whether the winner is nothing.", "yes", world=DRAGON)

    def test_a_loop_is_settled_when_it_starts(self):
        self.said("For each goblin whose loot is 7:\n  Set Grub's loot to 0.\n  Say it.", "Pock", "Grub")
        self.said("For each goblin:\n  If it is Nib, remove Pock.\n  Say it.", "Nib", "Grub")
        self.said("Let sack be a list of 1, 1 and 2.\nFor each coin in sack:\n  Remove 1 from sack.\n  Say the coin.\n"
                  "Say the number of items in sack.", "1", "1", "2", "1")


if __name__ == "__main__":
    unittest.main()
