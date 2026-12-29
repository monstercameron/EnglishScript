import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from englishscript import EnglishError, compile_source, lint, names  # noqa: E402
from englishscript.lexer import RULES  # noqa: E402

STATES = """
A status is one of healthy, poisoned, burned or paralyzed.
An outcome is one of win, fainted, caught or escaped.
A result is one of caught, escaped, full or loss.
A fighter has a status (status).
A duel has an outcome (outcome, if any).
A party has a result (result).
There is a fighter called Pika whose status is healthy.
There is a duel called Combat.
There is a party called Squad whose result is caught.
"""


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class Base(unittest.TestCase):
    def refuses(self, source, fragment, stage="compile"):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        error = caught.exception
        self.assertIn(fragment, error.message + " " + (error.hint or ""))
        self.assertEqual(error.stage, stage)
        self.assertIsNotNone(error.line)
        return error


class SharedChoiceWords(Base):
    def test_a_choice_word_may_belong_to_several_sets(self):
        self.assertEqual(run(STATES + "Say Squad's result.\nSet Combat's outcome to caught.\nSay Combat's outcome."),
                         ["caught", "caught"])

    def test_the_left_of_is_says_which_set(self):
        source = STATES + ('If Squad\'s result is caught:\n  Say "taken"\n'
                           'If Squad\'s result is one of caught or escaped:\n  Say "over"\n'
                           'If Pika\'s status is healthy:\n  Say "fine"')
        self.assertEqual(run(source), ["taken", "over", "fine"])

    def test_a_choice_on_the_left_of_is_is_read_from_the_right(self):
        source = STATES + ('If caught is Squad\'s result:\n  Say "left"\n'
                           'If escaped is not Squad\'s result:\n  Say "not escaped"')
        self.assertEqual(run(source), ["left", "not escaped"])

    def test_a_property_a_variable_a_role_and_an_answer_say_which_set(self):
        source = STATES + """
There is a party called Crew whose result is escaped.
Let the last (outcome) be escaped.
Say the last.
To cheer a winner (outcome):
  Say "cheer {the winner}"
Cheer caught.
To work out the verdict (result) of a duel:
  The answer is caught.
Say the verdict of Combat.
To work out the score (number) for a mark (result):
  Choose the answer by the mark:
    For caught, use 1.
    For escaped, use 2.
    Otherwise, use 0.
Say the score for caught.
Let the maybe (outcome, if any) be nothing.
Say the maybe or else caught.
"""
        self.assertEqual(run(source), ["escaped", "cheer caught", "caught", "1", "caught"])

    def test_depending_on_and_a_group_filter_say_which_set(self):
        source = STATES + """
Depending on Squad's result:
  For caught or full:
    Say "kept"
  Otherwise:
    Say "lost"
There is a party called Crew whose result is escaped.
Say the number of parties whose result is escaped.
"""
        self.assertEqual(run(source), ["kept", "1"])

    def test_the_same_word_keeps_its_place_in_each_set(self):
        self.assertEqual(run(STATES + "Set Combat's outcome to caught.\nSay Combat's outcome as a number.\n"
                                      "Say Squad's result as a number."), ["3", "1"])

    def test_where_nothing_says_which_set_it_is_refused(self):
        self.refuses(STATES + "Say caught.", '"caught" is one of the outcomes and one of the results, and nothing '
                                             "here says which.")
        self.refuses(STATES + 'Say "{caught}"', "nothing here says which")
        self.refuses(STATES + "Say caught as a number.", "nothing here says which")
        self.refuses(STATES + "If caught is caught:\n  Say 1.", "nothing here says which")
        error = self.refuses(STATES + "Let the result be caught.", "nothing here says which")
        self.assertIn('"Let the result (outcome) be caught."', error.hint)
        self.assertEqual(error.rule, RULES["shared_choice"][1])

    def test_the_choices_after_is_one_of_say_which_set(self):
        source = STATES + ('If caught is one of fainted or win:\n  Say "won"\nOtherwise:\n  Say "lost"\n'
                           'If caught is one of full or loss:\n  Say "full"')
        self.assertEqual(run(source), ["lost"])
        self.refuses(STATES + "If caught is one of caught or escaped:\n  Say 1.", "nothing here says which")
        self.refuses(STATES + "If caught is one of healthy or full:\n  Say 1.", "nothing here says which")

    def test_a_choice_of_other_sets_is_refused_where_one_set_is_wanted(self):
        self.refuses(STATES + "Set Pika's status to caught.", '"caught" is not one of the statuses')
        self.refuses(STATES + "If Pika's status is caught:\n  Say 1.", '"caught" is not one of the statuses')

    def test_a_choice_is_still_listed_once_and_is_still_no_other_name(self):
        self.refuses("A mood is one of calm, calm or cross.", '"calm" is listed twice')
        self.refuses("A cat has an age (number).\nThere is a cat called Tom whose age is 1.\n"
                     "A mood is one of tom or cross.", '"tom" already means something')

    def test_a_choice_of_one_set_reads_as_before(self):
        self.assertEqual(run("A mood is one of calm or cross.\nLet the feeling be calm.\nSay the feeling."), ["calm"])


class NothingAsAChoice(Base):
    def test_a_choice_marked_if_any_starts_as_nothing(self):
        source = STATES + """
Say Combat's outcome.
If Combat's outcome is nothing:
  Say "not yet"
Set Combat's outcome to win.
Say Combat's outcome.
Set Combat's outcome to nothing.
Say Combat's outcome as a number.
"""
        self.assertEqual(run(source), ["nothing", "not yet", "win", "nothing"])


class ChoiceAsANumber(Base):
    def test_a_choice_is_numbered_from_one_in_its_set(self):
        source = ("A command is one of fight, bag, run or swap.\nLet the cursor be bag.\n"
                  "Say 23 + 17 * (the cursor as a number).\nSay swap as a number.")
        self.assertEqual(run(source), ["57", "4"])

    def test_it_may_be_nothing_exactly_when_the_choice_may_be(self):
        self.refuses("A command is one of fight or run.\nLet the cursor (command, if any) be nothing.\n"
                     "Say (the cursor as a number) + 1.", "may be nothing")
        self.assertEqual(run("A command is one of fight or run.\nLet the cursor (command, if any) be nothing.\n"
                             "Say the cursor as a number."), ["nothing"])

    def test_text_as_a_number_is_unchanged(self):
        self.assertEqual(run('Say ("12" as a number or else 0) + 1.'), ["13"])


class ChoicesInFactTables(Base):
    TABLE = STATES + """
An effect is one of burn, sleep or flinch.
The battle moves are power, cure (status) and effect (effect), in that order:
  "Ember" has 40, burned and burn.
  "Hypnosis" has:
    Power is 0.
    Cure is healthy.
    Effect is sleep.
"""

    def test_a_column_holds_choices_of_the_set_in_its_brackets(self):
        source = self.TABLE + """
Let the move be the battle moves for "Hypnosis".
If the move is not nothing:
  Say the move's effect.
  If the move's effect is sleep and the move's cure is healthy:
    Say "drowsy"
  Say the move's cure as a number.
"""
        self.assertEqual(run(source), ["sleep", "drowsy", "1"])

    def test_a_shared_choice_in_a_column_is_read_as_its_set(self):
        source = STATES + ('The prizes are reward (result), in that order:\n  "Net" has caught.\n'
                           'Let the prize be the prizes for "Net".\nIf the prize is not nothing:\n'
                           "  Say the prize's reward as a number.")
        self.assertEqual(run(source), ["1"])

    def test_text_is_never_taken_for_a_choice(self):
        self.refuses(STATES + 'The cures are cure (status), in that order:\n  "Antidote" has "healthy".',
                     "a choice is written without quotes")
        error = self.refuses(STATES + 'The cures are cure, in that order:\n  "Antidote" has healthy.',
                             "literal number, money, percent or quoted text")
        self.assertIn('"status (status)"', error.hint)

    def test_the_brackets_name_a_set_of_choices(self):
        self.refuses('The cures are cost (money), in that order:\n  "Antidote" has $5.',
                     'brackets name the set of choices or the pattern')
        self.refuses(STATES + 'The cures are cure (status), in that order:\n  "Antidote" has caught.',
                     '"caught" is not one of the statuses')


class StartingValues(Base):
    PACK = """
A mood is one of calm, wary or fierce.
A pack has a potions (number), a balls (number), a label (text), a cost (money), a mood (mood) and a holder (pack, if any).
A pack starts with some potions of 3, a balls of -1, a label of "bag", a cost of $5, a mood of calm and a holder of nothing.
"""

    def test_a_thing_starts_with_the_kinds_values(self):
        source = self.PACK + ('There is a pack called Bag.\n'
                              'Say "{Bag\'s potions} {Bag\'s balls} {Bag\'s label} {Bag\'s cost} {Bag\'s mood} '
                              '{Bag\'s holder}"')
        self.assertEqual(run(source), ["3 -1 bag $5 calm nothing"])

    def test_a_whose_part_overrides_a_starting_value_for_one_thing(self):
        source = self.PACK + ("There is a pack called Bag whose potions is 9 and whose mood is wary.\n"
                              "There is a pack called Sack.\n"
                              'Say "{Bag\'s potions} {Bag\'s mood} {Sack\'s potions} {Sack\'s mood}"')
        self.assertEqual(run(source), ["9 wary 3 calm"])

    def test_things_made_while_running_start_with_them(self):
        source = self.PACK + ("To fill:\n  Let the spare be a new pack whose label is \"spare\".\n"
                              "  Say \"{the spare's label} {the spare's potions}\"\nFill.")
        self.assertEqual(run(source), ["spare 3"])

    def test_a_shared_choice_is_read_as_the_propertys_set(self):
        source = STATES.replace("There is a duel called Combat.\n", "") + (
            "A duel starts with an outcome of caught.\nThere is a duel called Combat.\nSay Combat's outcome as a number.")
        self.assertEqual(run(source), ["3"])

    def test_the_kinds_rules_are_checked_on_the_values_it_ends_up_with(self):
        rule = ("A pack has a potions (number).\nA pack's potions is never less than 0.\n"
                "A pack starts with a potions of -1.\n")
        self.refuses(rule + "There is a pack called Bag.", "would break a rule", stage="run")
        self.assertEqual(run(rule + "There is a pack called Bag whose potions is 2.\nSay Bag's potions."), ["2"])

    def test_it_comes_before_the_first_thing_of_the_kind_is_made(self):
        self.refuses("A pack has a potions (number).\nThere is a pack called Bag whose potions is 1.\n"
                     "A pack starts with a potions of 0.", "A pack is already made on line 2")
        error = self.refuses("A pack has a potions (number).\nTo fill:\n  There is a new pack whose potions is 1.\n"
                             "A pack starts with a potions of 0.",
                             'A pack is made by the verb "fill" above, in "There is a new pack whose potions is 1." '
                             "(line 3)")
        self.assertEqual(error.hint, "Move this sentence above line 2.")

    def test_a_property_is_given_a_starting_value_once(self):
        self.refuses("A pack has a potions (number).\nA pack starts with a potions of 0.\n"
                     "A pack starts with a potions of 1.", "given a starting value twice")
        self.refuses("A pack has a potions (number).\nA pack starts with a potions of 0 and a potions of 1.",
                     "given a starting value twice")

    def test_each_value_is_written_out_and_fits_the_property(self):
        self.refuses("A pack has a potions (number).\nA pack starts with a potions of \"x\".",
                     'A pack\'s potions is a plain number, but "x" is text.')
        self.refuses("A pack has a label (text).\nLet the word be \"x\".\nA pack starts with a label of the word.",
                     "A starting value is written out")
        self.refuses("A pack has a label (text).\nLet the word be \"x\".\nA pack starts with a label of \"{the word}\".",
                     "without fill-ins")
        self.refuses("A pack has a potions (number).\nA pack starts with a potions of nothing.",
                     "but nothing is nothing")
        self.refuses("A box starts with a potions of 0.", "I don't know what a box is")

    def test_lists_and_worked_out_properties_have_no_starting_value(self):
        self.refuses("A pack has some goods (list of text).\nA pack starts with some goods of 0.",
                     "a list already starts empty")
        self.refuses("A pack has a potions (number).\nThe double of a pack is its potions * 2.\n"
                     "A pack starts with a double of 0.", "is worked out, so it has no starting value")
        self.refuses("A pack has a potions (number).\nA pack starts with a potion of 0.", 'Did you mean "potions"?')

    def test_without_a_starting_value_a_property_is_still_needed(self):
        self.refuses("A pack has a potions (number) and a label (text).\nA pack starts with a potions of 0.\n"
                     "There is a pack called Bag.", "A pack also needs a label.")


class DescribingAKindAtLength(Base):
    FIGHTER = """
A fighter has a species (text), a level (number) and an experience (number).
A fighter also has a health (number), a maximum health (number), an attack (number) and a defense (number).
A fighter also has some moves (list of text) and some pp (list of numbers).
"""

    def test_also_has_adds_properties(self):
        source = self.FIGHTER + (
            'There is a fighter called Pidgey whose species is "bird", whose level is 3, whose experience is 0, '
            "whose health is 15, whose maximum health is 15, whose attack is 9 and whose defense is 8.\n"
            'Add "Gust" to Pidgey\'s moves.\nAdd 35 to Pidgey\'s pp.\n'
            'Say "{Pidgey\'s defense} {the number of items in Pidgey\'s moves} {item 1 of Pidgey\'s pp}"')
        self.assertEqual(run(source), ["8 1 35"])

    def test_the_properties_are_in_the_order_written_across_the_sentences(self):
        table = names(self.FIGHTER)["names"]
        written = [entry["name"] for entry in table if entry["what"] == "property" and entry["of"] == "fighter"]
        self.assertEqual(written, ["species", "level", "experience", "health", "maximum health", "attack", "defense",
                                   "moves", "pp"])

    def test_also_has_comes_before_any_thing_of_the_kind_is_made(self):
        self.refuses("A fighter has a level (number).\nThere is a fighter called P whose level is 1.\n"
                     "A fighter also has a health (number).", "A fighter is already made on line 2")
        self.refuses("A fighter has a level (number).\nTo spawn:\n  Let the pup be a new fighter whose level is 1.\n"
                     "A fighter also has a health (number).", 'A fighter is made by the verb "spawn" above')

    def test_also_has_comes_before_starts_with(self):
        self.refuses("A fighter has a level (number).\nA fighter starts with a level of 1.\n"
                     "A fighter also has a health (number).", "is given starting values on line 2")

    def test_a_property_is_still_described_once(self):
        self.refuses("A fighter has a level (number).\nA fighter also has a level (number).",
                     'A fighter already has "level".')
        self.refuses("A fighter has a level (number).\nThe double of a fighter is its level * 2.\n"
                     "A fighter also has a double (number).", 'A fighter already has "double".')
        self.refuses("A fighter has a level (number).\nA fighter also has a health (number).\n"
                     "There is a fighter called P whose level is 1.", "A fighter also needs a health.")

    def test_a_kind_is_described_with_has_only_once(self):
        error = self.refuses("A fighter has a level (number).\nA fighter has a health (number).", "already described")
        self.assertIn("A fighter also has a health (number).", error.hint)

    def test_also_has_needs_a_kind_described_before(self):
        self.refuses("A fighter also has a level (number).", "I don't know what a fighter is.")

    def test_only_the_file_that_describes_a_kind_adds_to_it(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "arena.english").write_text("A fighter has a level (number).\n", encoding="utf-8")
            for sentence in ("A fighter also has a health (number).", "A fighter starts with a level of 1."):
                with self.subTest(sentence), self.assertRaises(EnglishError) as caught:
                    compile_source(f"Use the arena chapter.\n{sentence}\n", folder)
                self.assertIn("is described in the arena chapter, line 1", caught.exception.message)

    def test_some_is_the_article_of_a_plural_property(self):
        source = "A pack has some potions (number) and some balls (number).\nThere is a pack called Bag whose " \
                 "potions is 2 and whose balls is 5.\nSay Bag's potions + Bag's balls."
        self.assertEqual(run(source), ["7"])

    def test_a_property_called_some_is_still_written_a_some(self):
        self.assertEqual(run("A pack has a some (number).\nThere is a pack called Bag whose some is 3.\n"
                             "Say Bag's some."), ["3"])
        self.refuses("A pack has some (number).", 'A property called "some" is written with "a": "a some".')
        self.refuses("A pack has some some (number).", 'A property whose name starts with "some" is written with "a"')
        self.refuses("A pack has potions (number).", 'A property takes an article: "some potions".')

    def test_some_goes_only_with_a_plural_name_a_list_or_an_amount(self):
        error = self.refuses("A fighter has some title (text).", '"title" is one value, so it takes "a", not "some".')
        self.assertEqual(error.fix["text"], "A fighter has a title (text).")
        self.assertEqual(run('A fighter has some level (number).\nThere is a fighter called P whose level is 2.\n'
                             "Say P's level."), ["2"])
        self.assertEqual(run("A fighter has some pp (list of numbers) and some status (list of text).\n"
                             "There is a fighter called P.\nSay the number of items in P's pp."), ["0"])


class Linter(unittest.TestCase):
    def test_a_plural_list_property_is_suggested_some(self):
        found = [p for p in lint("A fighter has a moves (list of text) and some pp (list of numbers).\n")
                 if p.rule == RULES["some_plural"][1]]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].kind, "warning")
        self.assertEqual(found[0].fix["text"], "A fighter has some moves (list of text) and some pp (list of numbers).")

    def test_every_list_is_suggested_some(self):
        found = [p.fix["text"] for p in lint("A fighter has a pp (list of numbers) and a potions (number).\n")
                 if p.rule == RULES["some_plural"][1]]
        self.assertEqual(found, ["A fighter has some pp (list of numbers) and a potions (number)."])

    def test_a_singular_name_ending_in_s_is_left_alone(self):
        self.assertFalse([p for p in lint("A fighter has a status (number) and a focus (text).\n")
                          if p.rule == RULES["some_plural"][1]])


if __name__ == "__main__":
    unittest.main()
