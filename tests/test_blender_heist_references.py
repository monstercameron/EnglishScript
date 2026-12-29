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
        self.refused("For each goblin:\n  For each dragon:\n    Say its name.", *both)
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
                     "Nib is already a goblin")
        self.refused("There is a dragon called Nib whose hoard is 3 and whose temper is 1.", "Nib is already a goblin")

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


class AListNamedLikeAKind(Heist):
    WORLD = '''A dragon has a hoard (number) and some treasures (list of treasures).
A treasure has an owner (dragon) and a worth (number).
There is a dragon called Smaug whose hoard is 20.
There is a treasure called Cup whose worth is 3 and whose owner is Smaug.
There is a treasure called Ring whose worth is 5 and whose owner is Smaug.
Add Cup to Smaug's treasures.
'''

    def test_the_phrase_with_two_readings_is_refused(self):
        for phrase in ("Say the number of treasures of Smaug.", "Say the number of items in the treasures of Smaug.",
                       "Say the total worth of the treasures of Smaug."):
            self.refused(phrase, "treasures of Smaug\" can be read two ways", "(1) treasures whose owner is Smaug",
                         "(2) Smaug's treasures", world=self.WORLD)
        self.refused("For each treasure of Smaug:\n  Say it.", "(1) treasure whose owner is Smaug",
                     "(2) treasure in Smaug's treasures", world=self.WORLD)
        self.refused("For each dragon:\n  Say the number of its treasures.", "(1) treasures whose owner is the dragon",
                     "(2) the dragon's treasures", world=self.WORLD)

    def test_both_sentences_offered_work(self):
        for sentence, answer in (("Say the number of treasures whose owner is Smaug.", ["2"]),
                                 ("Say the number of Smaug's treasures.", ["1"]),
                                 ("For each treasure whose owner is Smaug, say it.", ["Cup", "Ring"]),
                                 ("For each treasure in Smaug's treasures, say it.", ["Cup"]),
                                 ("For each dragon:\n  Say the number of the dragon's treasures.", ["1"])):
            self.said(sentence, *answer, world=self.WORLD)

    def test_a_worked_out_list_counts_too(self):
        world = self.WORLD.replace(" and some treasures (list of treasures)", "").replace("Add Cup to Smaug's treasures.\n", "")
        self.said("Say the number of treasures of Smaug.", "2", world=world)
        world += "To work out the treasures (list of treasures) of a dragon:\n  The answer is an empty list of treasures.\n"
        self.refused("Say the number of treasures of Smaug.", "can be read two ways", world=world)
        self.refused("Say the number of items in the treasures of Smaug.", '"treasures of Smaug" can be read two ways', world=world)
        self.said("Say the number of items in Smaug's treasures.", "0", world=world)

    def test_a_list_of_things_that_do_not_refer_back_keeps_its_name(self):
        world = self.WORLD.replace("an owner (dragon) and ", "").replace(" and whose owner is Smaug", "")
        self.said("Say the number of items in the treasures of Smaug.", "1", world=world)
        self.said("Say the number of Smaug's treasures.", "1", world=world)
        self.refused("Say the number of treasures of Smaug.", '"treasures" is a list that a dragon has',
                     "\"Smaug's treasures\"", world=world)


class OneReadingOfACondition(Heist):
    def test_every_is_not(self):
        for said, none, some in (
                ("every goblin is not scared", "no goblin is scared", "not every goblin is scared"),
                ("every sleeping goblin is not scared", "no sleeping goblin is scared", "not every sleeping goblin is scared"),
                ("every goblin's loot is not 7", "no goblin's loot is 7", "not every goblin's loot is 7"),
                ("the loot of every goblin is not 7", "the loot of no goblin is 7", "not the loot of every goblin is 7")):
            self.refused(f"Say whether {said}.", "none: " + none, "not all: " + some)
            for offered in (none, some):
                compile_source(HEIST + f"Say whether {offered}.\n")
        self.said("Say whether no goblin's loot is 7.", "no")
        self.said("Say whether not every goblin's loot is 7.", "yes")

    def test_or_after_whose(self):
        for start in ("there is no goblin", "there is a goblin"):
            self.refused(f"If {start} whose loot is 9 or Nib is sleeping, say 1.", 'This "or" can be read two ways',
                         f"{start} where (its loot is 9 or Nib is sleeping)", f"({start} whose loot is 9) or Nib is sleeping")
        self.said("If (there is no goblin whose loot is 7) or Nib is sleeping, say 1.", "1")
        self.said("If there is no goblin where (its loot is 7 or Nib is sleeping), say 1.\nOtherwise, say 0.", "0")
        self.said("If there is no goblin whose loot is 9 or there is no dragon, say 1.", "1")

    def test_a_joined_condition_about_something_else_in_where(self):
        self.refused("If there is no goblin where its loot is 9 and Nib is sleeping, say 1.", 'This "and" can be read two ways')
        self.said("If there is no goblin where its loot is 9 or its nap is 7, say 1.", "1")
        self.said("If there is no goblin where its loot is between 8 and 9 and its nap is 3, say 1.", "1")
        self.said("If there is a goblin where its loot is 7 and Nib is sleeping, say 1.", "1")

    def test_its_in_whose(self):
        self.refused("For each goblin:\n  Say the number of goblins whose loot is more than its nap.",
                     '"its" can be read two ways', "where each other's loot is more than the other's nap",
                     "whose loot is more than the goblin's nap")
        self.refused("For each goblin:\n  For each goblin whose loot is more than its nap, say 1.", '"its" can be read two ways')
        self.said("For each goblin:\n  Say the number of goblins where each other's loot is more than the other's nap.", "2", "2", "2")
        self.said("For each goblin:\n  Say the number of goblins whose loot is more than the goblin's nap.", "2", "2", "2")
        self.said("For each goblin:\n  Say the number of goblins whose tribe is its tribe.", "2", "1", "2")
        self.said("For each goblin:\n  Say the number of dragons whose hoard is more than its loot.", "1", "1", "1")


class OneThingMeant(Heist):
    def test_it_beside_a_text_or_a_number(self):
        for role in ("deed (text)", "count (number)"):
            self.refused(f"To praise a goblin for a {role}:\n  Say it.", '"it" can be read two ways', "(1) the goblin",
                         f"(2) the {role.split()[0]}")
        self.refused('For each goblin:\n  For each word among "a" and "b":\n    Say it.', "(1) the goblin", "(2) the word")
        self.refused('For each word among "a" and "b":\n  For each goblin, say it.', "(1) the goblin", "(2) the word")

    def test_it_where_only_the_thing_can_be_meant(self):
        self.said('To praise a goblin for a deed (text):\n  Say its loot.\n  If it is not scared, say 1.\nPraise Pock for "x".',
                  "7", "1")
        self.said("To praise a goblin:\n  Let the count be 3.\n  Say it.\nPraise Nib.", "Nib")

    def test_it_in_a_role_that_only_the_thing_fits(self):
        verbs = ("To frighten a goblin:\n  Now the goblin is scared.\nTo note a word (text):\n  Say the word.\n"
                 "To greet a goblin with a word (text):\n  Say the word.\n")
        self.said(verbs + 'To praise a goblin for a deed (text):\n  Frighten it.\n  Greet it with "x".\nPraise Nib for "y".', "x")
        for sentence in ("Note it.", "Greet the goblin with it.", 'Note "{it}".'):
            self.refused(verbs + f"To praise a goblin for a deed (text):\n  {sentence}", "(1) the goblin", "(2) the deed")

    def test_a_name_that_two_have(self):
        two = 'Let the second be a new goblin called "nib" whose loot is 2 and whose nap is 1 and whose tribe is "x".\n'
        self.said(two + 'Try:\n  Say the goblin called "Nib".\nIf that fails:\n  Say the problem.',
                  'More than one goblin is called "Nib".')
        self.said(two + 'Say the goblin called "Pock".\nRemove the second.\nSay the goblin called "Nib".', "Pock", "Nib")


class PartsOfAGroup(Heist):
    TEAM = "Let team be a list of Nib, Pock and Grub.\n"

    def test_the_first_and_the_last_ones(self):
        self.said("For each goblin in the first 2 of all goblins, say it.", "Nib", "Pock")
        self.said("For each goblin in the last 2 of all goblins, say it.", "Pock", "Grub")
        self.said("For each goblin in the first 2 of all goblins whose loot is 7, say it.", "Pock", "Grub")
        self.said(self.TEAM + "Let n be 1.\nSay the number of items in (the first n of team).\n"
                  "Say the number of items in (the first 9 of team).\nSay the number of items in (the last 0 of team).", "1", "3", "0")
        self.said(self.TEAM + "Try:\n  Let pair be the last -1 of team.\nIf that fails:\n  Say the problem.",
                  "I can't take the last -1 of a list.")
        self.said('Say the first 2 letters of "abc".', "ab")

    def test_an_order_needs_brackets(self):
        self.refused("For each pal in the first 2 of all goblins in reverse order of nap, say the pal.", "can be read two ways",
                     "the first 2 of (all goblins in reverse order of nap)", "(the first 2 of all goblins) in reverse order of nap")
        self.said("For each pal in the first 2 of (all goblins in reverse order of nap), say the pal.", "Nib", "Grub")
        self.said("For each pal in (the first 2 of all goblins) in reverse order of nap, say the pal.", "Nib", "Pock")

    def test_the_old_form_shows_the_new_one(self):
        self.refused(self.TEAM + "Let pair be items 1 to 2 of team.", "Write: the first 2 of team")
        self.refused(self.TEAM + "Let n be 2.\nLet pair be items 1 to n + 1 of team.", "Write: the first (n + 1) of team")
        self.said(self.TEAM + "Say the number of items in (items 2 to 3 of team).", "2")

    def test_letters_from_the_first(self):
        self.refused('Say letters 1 to 3 of "abcd".', 'Write: the first 3 letters of "abcd"')
        self.refused('Let w be "abc".\nSay letters 1 to 1 of w.', 'Write: (letter 1 of w or else "")')
        self.said('Say letters 2 to 3 of "abcd".\nSay (letter 1 of "abcd" or else "").', "bc", "a")

    def test_except(self):
        for sentence, answers in (
                ("Say the number of goblins except Nib.", ["2"]),
                ("For each goblin:\n  Say the number of goblins except the goblin.", ["2", "2", "2"]),
                ("For each goblin except Pock whose loot is 7, say it.", ["Grub"]),
                ("For each goblin except Nib that is sleeping, say it.", ["Grub"]),
                ("Say the total loot of goblins except Pock.", ["7"]),
                ("Say the goblin except Nib with the largest nap.", ["Grub"]),
                ("Say whether every goblin except Pock is sleeping.", ["yes"]),
                ("Say whether no goblin except Pock is sleeping.", ["no"]),
                ("Say whether there is a goblin except Nib whose loot is 0.", ["no"])):
            self.said(sentence, *answers)

    def test_except_leaves_out_one_thing_of_the_kind(self):
        self.refused("Say the number of goblins except Nib and Pock.", '"Except" leaves out one goblin',
                     "goblins where each other is not Nib and the other is not Pock")
        self.said("Say the number of goblins where each other is not Nib and the other is not Pock.", "1")
        self.refused("Say the number of goblins except Smaug.", "Smaug is a dragon")
        self.refused("Say the number of goblins whose loot is 7 except Pock.", "comes straight after the kind")

    def test_except_after_a_list_or_a_set(self):
        scores = "Let scores be a list of 0, 3, 0, 5 and 3.\n"
        for sentence, answers in (
                ("For each pal in team except Nib, say the pal.", ["Pock", "Grub"]),
                ("For each goblin in the team except Nib that are sleeping, say it.", ["Grub"]),
                ("Say the total loot of team except Pock.", ["7"]),
                ("For each goblin:\n  Say the number of items in (team except the goblin).", ["2", "2", "2"]),
                ("Say the total of the loot of each goblin in (team except Pock).", ["7"])):
            self.said(self.TEAM + sentence, *answers)
        for sentence, answer in (('Say ((scores except 0) joined with "-").', "3-5-3"), ("Say the first of scores except 0.", "3"),
                                 ('Say ((the first 2 of scores except 0) joined with "-").', "3-5"),
                                 ("Say the total of (scores except 3) + 1.", "6")):
            self.said(scores + sentence, answer)
        self.said("Let bag be a set of 1, 2 and 3.\nLet rest be bag except 2.\nSay the number of items in rest.", "2")

    def test_except_after_a_list_is_refused_where_it_is_unclear(self):
        scores = "Let scores be a list of 0, 3, 0, 5 and 3.\n"
        self.refused(scores + "Say the total of scores except 3 + 1.", 'where "except" ends')
        self.refused(self.TEAM + "Say the total of the loot of each goblin in team except Pock.", 'what "except" goes with')
        self.refused(scores + "Let rest be scores except 0 and 3.", "leaves out one value")
        self.refused(scores + 'Let rest be scores except "a".', '"a" is text')
        self.refused("Say the number of goblins except 2.", "2 is a plain number")
        self.refused(self.TEAM + "Let rest be team whose loot is 7 except Pock.", "before any filter")
        self.refused(scores + "Let rest be scores where each score is not 0.", "scores except 0")
        self.said(scores + "Let rest be scores where each score is not 0 and the score is not 3.\nSay the number of items in rest.", "1")

    def test_where_it_is_not_shows_except(self):
        for old in ("goblins where it is not Nib", "goblins where each pal is not Nib", "goblins where the goblin is not Nib"):
            self.refused(f"Say the number of {old}.", "goblins except Nib")
        self.said("Say the number of goblins where it is not scared.", "3")
        self.said("Say the number of goblins where it is not Nib and its loot is 7.", "2")


class WordsThatAreNotHere(Heist):
    def test_words_that_refer_back(self):
        for word in ("that", "this"):
            self.refused(f"Add 1 to {word}.", f'"{word}" doesn\'t refer back to anything', "Let the share be")
        self.refused("For each goblin, say him.", '"the goblin"')
        self.refused("For each goblin, say her loot.", '"the goblin\'s loot"', '"its loot"')

    def test_another_plural(self):
        for one, many in (("wolf", "wolves"), ("hero", "heroes")):
            self.refused(f"A {one} has a loot (number).\nSay the number of {many}.", f"A {one} (plural {many}) has")
        self.refused("Say the number of goblims.", 'Did you mean "goblins"?')

    def test_a_condition_cut_short(self):
        self.refused("If Nib's loot is not 1 or 2, say 1.", "Nib's loot is not 1 and Nib's loot is not 2",
                     "Nib's loot is not 1 or Nib's loot is 2")
        self.refused("If Nib is sleeping or scared, say 1.", "Write: Nib is sleeping or Nib is scared")
        self.refused("For each goblin:\n  If it is sleeping or scared, say 1.", "Write: it is sleeping or it is scared")
        self.refused("If Nib is not sleeping or scared, say 1.", "Nib is not sleeping and Nib is not scared",
                     "Nib is not sleeping or Nib is scared")

    def test_two_in_view_and_only_one_has_it(self):
        for name, owner in (("hoard", "dragon"), ("loot", "goblin")):
            self.refused(f"For each goblin:\n  For each dragon:\n    Say its {name}.", f"Write \"the {owner}'s {name}\"")
        self.refused("For each goblin:\n  For each dragon:\n    Say its name.", "(1) the dragon's name", "(2) the goblin's name")

    def test_the_words_for_the_largest(self):
        for word, right in (("most", "largest"), ("highest", "largest"), ("least", "smallest"), ("lowest", "smallest")):
            self.refused(f"Say the goblin with the {word} loot.", f"the goblin with the {right} loot")
        self.refused("Say the combined loot of all goblins.", "the total loot of all goblins")
        self.refused("Say the first 2 goblins.", "the first 2 of all goblins")
        self.refused("For each of the first 2 goblins, say 1.", "For each <word> in")


class Collections(Heist):
    def test_choosing_and_ordering(self):
        self.said("For each goblin whose loot is more than 5, say it.", "Pock", "Grub")
        self.said("For each goblin in reverse order of loot, say it.", "Pock", "Grub", "Nib")
        self.said("For each goblin among Nib and Pock, say it.", "Nib", "Pock")
        self.said("For each goblin except Nib, say it.", "Pock", "Grub")
        self.said("For each pal in the first 2 of (goblins in reverse order of nap), say the pal.", "Nib", "Grub")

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
