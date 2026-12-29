"""Answers to the owner's questions about reactions (63-76), Suppose (77-90) and verbs (38-50), each shown by a run."""
import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

CAVE = """EnglishScript 1.41.
A dragon has a hoard (number) and a temper (number).
A dragon is awake when its temper is at least 3.
A dragon's hoard is never less than 0.
A goblin has a loot (number).
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
There is a goblin called Nib whose loot is 0.
There is a goblin called Pock whose loot is 0.
Let the scares be 0.
"""
COUNT = "Whenever Smaug becomes awake, add 1 to the scares.\n"
WAKE, LULL = "Set Smaug's temper to 4.\n", "Set Smaug's temper to 0.\n"
STEAL = """To steal some coins (number) from a dragon for a goblin:
{}  Subtract the coins from the dragon's hoard.
  Add the coins to the goblin's loot.
"""


class Heist(unittest.TestCase):
    def says(self, source, *lines):
        out = []
        compile_source(CAVE + source).run(out=out.append, testing=True)
        self.assertEqual([str(line).rstrip("\n") for line in out], list(lines))

    def refuses(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(CAVE + source).run(out=lambda line: None, testing=True)
        for word in words:
            self.assertIn(word, caught.exception.message)


class Reactions(Heist):
    def test_63_when_is_always_up_to_date(self):
        ask = "Say whether (Smaug is awake).\n"
        self.says(ask + WAKE + ask + LULL + ask, "no", "yes", "no")

    def test_64_what_is_worked_out_is_not_set_by_hand(self):
        self.refuses("Now Smaug is awake.\n", '"awake" is worked out from')

    def test_65_becomes_is_only_the_step_from_no_to_yes(self):
        self.says(COUNT + WAKE + "Set Smaug's temper to 5.\nSay the scares.\n" + LULL + WAKE + "Say the scares.\n", "1", "2")

    def test_66_being_awake_from_the_start_is_not_becoming_awake(self):
        self.says(WAKE + COUNT + "Add 1 to Smaug's temper.\n"
                  'Whenever a dragon becomes awake, say "{the dragon}".\n'
                  "There is a dragon called Fafnir whose hoard is 1 and whose temper is 5.\nSay the scares.\n", "0")

    def test_67_and_76_each_sentence_counts_inside_one_change_too(self):
        self.says(COUNT + "Together as one change:\n  Set Smaug's temper to 4.\n  Set Smaug's temper to 0.\nSay the scares.\n", "1")

    def test_76_a_kept_adjective_sees_only_where_the_change_ends(self):
        self.says("A dragon can be roused.\nKeep each dragon roused when its temper is at least 3.\n"
                  "Whenever a dragon becomes roused, add 1 to the scares.\n"
                  "Together as one change:\n  Set Smaug's temper to 4.\n  Set Smaug's temper to 0.\n"
                  "Say the scares.\n" + WAKE + "Say the scares.\n", "0", "1")

    def test_68_things_by_age_then_reactions_as_written(self):
        self.says("Let the line be 3.\nA dragon is cross when its temper is at least the line.\n"
                  "There is a dragon called Fafnir whose hoard is 1 and whose temper is 0.\n"
                  'Whenever a dragon becomes cross, say "1 {the dragon}".\n'
                  'Whenever a dragon becomes cross, say "2 {the dragon}".\nSet the line to 0.\n',
                  "1 Smaug", "2 Smaug", "1 Fafnir", "2 Fafnir")

    def test_69_70_73_a_reaction_may_set_itself_off_but_not_for_ever(self):
        again = "Whenever Smaug's temper changes:\n  If Smaug's temper is less than {}, add 1 to Smaug's temper.\n"
        self.says(again.format(3) + "Add 1 to Smaug's temper.\nSay Smaug's temper.\n", "3")
        self.refuses(again.format(999) + "Try, add 1 to Smaug's temper.\nIf that fails, say 1.\n",
                     "stopped after 200 levels", "Whenever Smaug's temper changes")

    def test_71_a_reaction_sees_what_is_undone_later_but_another_strand_does_not(self):
        self.says(COUNT + 'Whenever Smaug becomes awake, say "horn".\n'
                  "Meanwhile:\n  Wait for 1 second.\n  Say \"seen {Smaug's temper}\".\n"
                  "Try:\n  Set Smaug's temper to 4.\n  Wait for 2 seconds.\n  Fail because \"x\".\n"
                  "If that fails, say \"{Smaug's temper} {the scares}\".\n", "horn", "seen 0", "0 0")

    def test_72_a_failing_reaction_undoes_the_sentence_that_set_it_off(self):
        self.says('Whenever Smaug becomes awake:\n  Add 1 to the scares.\n  Fail because "no horn".\n'
                  "Try, set Smaug's temper to 4.\nIf that fails, say \"{the problem} {Smaug's temper} {the scares}\".\n", "no horn 0 0")

    def test_75_one_dragon_or_every_dragon(self):
        self.says("There is a dragon called Fafnir whose hoard is 1 and whose temper is 0.\n" + COUNT
                  + "Set Fafnir's temper to 4.\nSay the scares.\n" + WAKE + "Say the scares.\n", "0", "1")


class Supposing(Heist):
    def test_77_78_every_change_and_reaction_is_put_back(self):
        self.says(COUNT + "A goblin can be sly.\nLet the names be a list of \"a\".\nSuppose:\n  Set Smaug's temper to 4.\n"
                  "  Now Nib is sly.\n  Add \"b\" to the names.\n  Say the scares.\n"
                  "Say \"{Smaug's temper} {whether (Nib is sly)} {the number of names} {the scares}\".\n", "1", "0 no 1 0")

    def test_78_nothing_settles_in_a_supposed_world(self):
        self.says('Whenever everything has settled, say "settled".\nSuppose:\n  Set Smaug\'s temper to 4.\nSay "out".\n' + WAKE,
                  "out", "settled")

    def test_79_80_things_may_be_made_and_removed(self):
        self.says("Suppose:\n  Let the thief be a new goblin called \"Zog\" whose loot is 1.\n  Say the number of goblins.\n"
                  "  Remove Nib.\n  Remove Pock.\n  Say the number of goblins.\nSay the number of goblins.\n", "3", "1", "2")

    def test_81_82_86_no_waiting_no_strands_and_no_writing(self):
        for body in ("Wait for 5 seconds.\n", "Meanwhile:\n    Add 1 to Nib's loot.\n", 'Write "x" to the file "x.txt".\n'):
            with self.subTest(body):
                self.refuses("Suppose:\n  " + body, 'Inside "Suppose:"')

    def test_83_a_world_inside_a_world(self):
        self.says("Suppose:\n  Add 1 to Nib's loot.\n  Suppose:\n    Add 10 to Nib's loot.\n    Say Nib's loot.\n"
                  "  Say Nib's loot.\nSay Nib's loot.\n", "11", "1", "0")

    def test_84_what_was_drawn_is_put_back_too(self):
        draw = "Draw a whole number from 1 to 1000000 and let {} be the result.\n"
        self.says("Use the random library.\nSuppose, giving (number) and let the first be the result:\n  " + draw.format("the pick")
                  + "  The answer is the pick.\n" + draw.format("the second") + "Say whether (the first is the second).\n", "yes")

    def test_87_only_a_plain_value_leaves_and_it_stays_imagined(self):
        risk = "Suppose, giving (number) and let the danger be the result:\n  Add 1 to Smaug's temper.\n  The answer is Smaug's temper.\n"
        self.says(risk + "Say \"{the danger} {Smaug's temper}\".\n", "1 0")
        self.refuses(risk + "Set Nib's loot to the danger.\n", "imagined")
        self.says(risk + "Adapt the danger to reality and let the risk be the result where:\n  the risk is at least 0.\n"
                  "Set Nib's loot to the risk.\nSay Nib's loot.\n", "1")
        self.refuses("Suppose, giving (goblin) and let the thief be the result:\n  The answer is Nib.\n", "inert values")

    def test_78_88_89_the_best_possibility_really_happens(self):
        self.says(COUNT + "Consider these possibilities:\n  Possibility \"Nib\":\n    Add 5 to Nib's loot.\n"
                  "  Possibility \"Pock\":\n    Add 10 to Pock's loot.\n    Add 3 to Smaug's temper.\n"
                  "Carry out the possibility with the largest (the total loot of goblins), provided Smaug is not awake.\n"
                  "Say \"{Nib's loot} {Pock's loot} {the scares}\".\n", "5 0 0")

    def test_90_a_broken_rule_is_a_real_problem_and_drops_a_possibility(self):
        self.says("Try:\n  Suppose:\n    Subtract 21 from Smaug's hoard.\nIf that fails, say Smaug's hoard.\n"
                  "Consider these possibilities:\n  Possibility \"all\":\n    Add 21 to Nib's loot.\n    Subtract 21 from Smaug's hoard.\n"
                  "  Possibility \"some\":\n    Add 2 to Nib's loot.\nCarry out the possibility with the largest Nib's loot.\nSay Nib's loot.\n",
                  "20", "2")


class Verbs(Heist):
    def test_38_40_every_part_is_named_by_its_preposition(self):
        verb = STEAL.format("  This verb changes only the dragon's hoard and the goblin's loot.\n")
        self.says(verb + "Steal 5 from Smaug for Nib.\nSteal 5 for Nib from Smaug.\nSay Nib's loot.\n", "10")
        self.refuses(verb + "Steal 5 from Nib for Smaug.\n", "wants a dragon here, but Nib is a goblin")
        self.refuses(verb + "Steal 5 from Smaug.\n", "missing something: for a goblin")

    def test_38_45_a_change_a_verb_does_not_own_up_to_is_refused(self):
        self.refuses(STEAL.format("  This verb changes only the goblin's loot.\n"), "the dragon's hoard")
        self.refuses(COUNT + "To poke a dragon:\n  This verb changes only the dragon's temper.\n  Add 3 to the dragon's temper.\n", "the scares")

    def test_42_working_out_changes_nothing(self):
        self.refuses("To work out the danger (number) of a dragon:\n  Add 1 to the dragon's temper.\n  The answer is 1.\n", "can't change anything")

    def test_43_44_what_must_hold_before_and_after(self):
        asleep = STEAL.format("  This verb works only when the dragon is not awake.\n")
        self.says(asleep + "Steal 5 from Smaug for Nib.\nSay Nib's loot.\n", "5")
        self.refuses(asleep + WAKE + "Steal 5 from Smaug for Nib.\n", "works only when the dragon is not awake")
        self.refuses("To steal some coins (number) for a goblin:\n"
                     "  By the end, the goblin's loot is the goblin's loot as it was + the coins.\n  Add 1 to the goblin's loot.\n", "doesn't hold")

    def test_47_no_coin_is_made_or_lost_between_the_two(self):
        kept = STEAL.format("  By the end, the dragon's hoard + the goblin's loot is the dragon's hoard as it was + the goblin's loot as it was.\n")
        self.says(kept + "Steal 5 from Smaug for Nib.\nSay Smaug's hoard.\n", "15")
        self.refuses(kept.replace("Add the coins to", "Add the coins - 1 to"), "doesn't hold")

    def test_48_the_same_verb_needs_other_linking_words(self):
        self.refuses('To wake a dragon:\n  Say "d".\nTo wake a goblin:\n  Say "g".\n', "already taught with the same linking words")

    def test_49_a_pronoun_never_reaches_into_or_out_of_another_verb(self):
        praise = 'To praise a goblin:\n  Say "{it}".\n'
        self.says(praise + "To visit a dragon:\n  Praise Nib.\n  Add 1 to its temper.\nVisit Smaug.\nSay Smaug's temper.\n", "Nib", "1")
        self.refuses(praise + "To rob a dragon for a goblin:\n  Praise the goblin.\n  Add 1 to its loot.\n", "needs one thing in view")
        self.refuses(praise + "To rob a dragon for a goblin:\n  Praise the goblin.\n  Say its name.\n", "can be read two ways")
        self.refuses(praise + "Praise Nib.\nAdd 1 to its loot.\n", "doesn't refer to anything")


if __name__ == "__main__":
    unittest.main()
