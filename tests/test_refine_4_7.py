import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from englishscript import EnglishError, compile_source, lint, names  # noqa: E402
from englishscript.lexer import RULES  # noqa: E402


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


MATCHUPS = """
A type is one of fire, water or grass.
The type matchups give a multiplier (number) for an attacking type (type) against a defending type (type):
  fire against water gives 0.5.
  water against fire gives 2.
"""

PEOPLE = """
The people give an occupant (text) and a cost (money) for a place (text) at a column (number) by a row (number):
  "Oak's Lab" at 5 by 2 gives "Oak" and $0.
  "Pallet Town" at 3 by 8 gives:
    Cost is $2.
    Occupant is "Girl".
"""


class KeysOfMoreThanOnePart(Base):
    def test_a_lookup_writes_its_keys_with_the_headings_linking_words(self):
        source = MATCHUPS + ("Let the matchup be the type matchups for fire against water.\n"
                             "Say the matchup's multiplier or else 1.\n"
                             "Let the other be the type matchups for grass against water.\n"
                             "Say the other's multiplier or else 1.")
        self.assertEqual(run(source), ["0.5", "1"])

    def test_keys_may_be_values_and_bracketed_expressions(self):
        source = PEOPLE + ("Let the column be 2.\nLet the place be \"Pallet Town\".\n"
                           "Let the spot be the people for the place at (the column + 1) by 8.\n"
                           "If the spot is not nothing:\n  Say \"{the spot's occupant} {the spot's cost}\"\n"
                           "Let the lab be the people for \"Oak's Lab\" at 5 by 2.\n"
                           "Say the lab's occupant or else \"nobody\".\n"
                           "Let the swapped be the people for \"Oak's Lab\" at 2 by 5.\n"
                           "Say the swapped's occupant or else \"nobody\".")
        self.assertEqual(run(source), ["Girl $2", "Oak", "nobody"])

    def test_gives_follows_a_singular_name_as_give_a_plural_one(self):
        source = ("The weather gives a sky (text) for a day (number):\n  1 gives \"grey\".\n"
                  "Let the day be the weather for 1.\nSay the day's sky or else \"clear\".")
        self.assertEqual(run(source), ["grey"])

    def test_a_shared_choice_key_is_read_as_its_column(self):
        source = ("A result is one of fire or loss.\n" + MATCHUPS +
                  "Let the matchup be the type matchups for water against fire.\n"
                  "Say the matchup's multiplier or else 1.")
        self.assertEqual(run(source), ["2"])

    def test_the_columns_are_named_for_tools(self):
        table = names(MATCHUPS)["names"]
        self.assertIn(("type matchups", "fact table"), [(e["name"], e["what"]) for e in table])
        self.assertIn(("multiplier", "property", "type matchups"),
                      [(e["name"], e["what"], e["of"]) for e in table])

    def test_rows_keep_the_order_and_linking_words_of_the_heading(self):
        error = self.refuses(PEOPLE.replace('"Oak\'s Lab" at 5 by 2', '"Oak\'s Lab" by 2 at 5'), 'This needs "at" here.')
        self.assertEqual(error.hint, "Its rows go: <place> at <column> by <row> gives ...")
        self.refuses(MATCHUPS.replace("fire gives 2", "fire has 2"), 'ends its keys with "gives"')

    def test_each_key_and_value_fits_its_type(self):
        self.refuses(MATCHUPS.replace("fire against water gives 0.5", '"fire" against water gives 0.5'),
                     "a choice is written without quotes")
        self.refuses(PEOPLE.replace("at 5 by 2", 'at "5" by 2'), "The column is a plain number, but \"5\" is text.")
        self.refuses(PEOPLE.replace('"Oak" and $0', '"Oak" and 0'),
                     'The "cost" column holds money, but this row has a plain number.')
        self.refuses(PEOPLE.replace('"Oak" and $0', '"Oak"'), "This row has 1 value, but the table has 2 columns.")

    def test_the_same_keys_are_given_once(self):
        self.refuses(MATCHUPS + "  fire against water gives 1.",
                     "These keys are listed twice: fire against water, first on line 4.")

    def test_a_heading_types_its_columns_and_keys(self):
        self.refuses("The t give a total (number) for a key:\n  1 gives 2.", 'The key "key" needs its type in brackets')
        self.refuses("A dragon has an age (number).\nThe t give a total (dragon) for a key (number):\n  1 gives 2.",
                     'A fact table holds numbers, money, percentages, text and choices, but "total" is a dragon.')
        self.refuses("The t give a total (number) for a key (number) of a slot (number):\n  1 of 2 gives 3.",
                     'Each key after the first starts with a linking word')

    def test_a_lookup_checks_its_keys(self):
        self.refuses(MATCHUPS + "Let the matchup be the type matchups for fire.", 'After "fire" comes "against" here.')
        self.refuses(MATCHUPS + "Let the matchup be the type matchups for 3 against fire.",
                     'Here "the type matchups" needs an attacking type, which is a type, but 3 is a plain number.')
        self.refuses(MATCHUPS + "Let the matchup be the type matchups for fire against water.\n"
                                "Say the matchup's multiplier + 1.", "may be nothing")

    def test_a_table_of_todays_form_is_unchanged(self):
        self.refuses('The base stats are health, in that order:\n  "Mew" gives 100.', 'This needs "has" here.')
        self.assertEqual(run('The base stats are health, in that order:\n  "Mew" has 100.\n'
                             'Let the stats be the base stats for "Mew".\nSay the stats\'s health or else 0.'),
                         ["100"])


class ALookupThatMustSucceed(Base):
    MOVES = 'The battle moves are power, in that order:\n  "Ember" has 40.\n'

    def test_the_value_is_then_certain_to_be_there(self):
        source = self.MOVES + ('Let the move be "Ember".\n'
                               'Let the entry be the battle moves for the move or else fail because '
                               '"No battle data for {the move}.".\nSay the entry\'s power + 1.')
        self.assertEqual(run(source), ["41"])

    def test_set_may_end_with_it(self):
        source = self.MOVES + ('Let the entry be the battle moves for "Tackle".\n'
                               'Set the entry to the battle moves for "Ember" or else fail because "Gone.".\n'
                               "Say the entry's power.")
        self.assertEqual(run(source), ["40"])

    def test_a_missing_value_is_a_failure_a_try_recovers_from(self):
        source = self.MOVES + ('Try:\n  Let the entry be the battle moves for "Tackle" or else fail because '
                               '"No battle data for Tackle.".\nIf that fails:\n  If the problem is a failure:\n'
                               "    Say the problem.")
        self.assertEqual(run(source), ["No battle data for Tackle."])
        self.refuses(self.MOVES + 'Let the entry be the battle moves for "Tackle" or else fail because "Gone.".',
                     "Gone.", stage="run")

    def test_it_ends_only_the_whole_value_of_let_or_set(self):
        for sentence in ('Say the battle moves for "Ember" or else fail because "x".',
                         'Let the power be (the battle moves for "Ember" or else fail because "x")\'s power.',
                         'Let the total be 1 + (the battle moves for "Ember" or else fail because "x").'):
            with self.subTest(sentence):
                self.refuses(self.MOVES + sentence, '"or else fail because" ends the whole value of "Let" or "Set"')

    def test_it_follows_a_value_that_may_be_nothing_and_gives_text(self):
        self.refuses('Let the x be 3 or else fail because "x".', '3 is never nothing here, so "or else fail" isn\'t '
                                                                  "needed.")
        self.refuses(self.MOVES + 'Let the entry be the battle moves for "Ember" or else fail because 3.',
                     "The reason is text, but 3 is a plain number.")
        self.refuses(self.MOVES + 'Let the entry be the battle moves for "Ember" or else fail "x".',
                     'After "fail" comes "because" here.')

    def test_or_else_reads_as_before(self):
        self.assertEqual(run(self.MOVES + 'Let the entry be the battle moves for "Tackle".\n'
                                          "Say the entry's power or else 0."), ["0"])


ROLES = """
An effect is one of burn, sleep or flinch.
A fighter has an immunity (effect, if any) and a speed (number).
A team has a leader (fighter).
A fighter is protected from an effect (effect) when its immunity is not nothing and its immunity is the effect.
A fighter is quicker with a bonus (number) against a rival (fighter) when its speed + the bonus is more than the rival's speed.
There is a fighter called Ann whose immunity is burn and whose speed is 5.
There is a fighter called Bob whose speed is 7.
There is a team called Red whose leader is Ann.
"""


class AdjectivesThatTakeARole(Base):
    def test_the_roles_follow_the_adjective(self):
        source = ROLES + ('If Ann is protected from burn:\n  Say "safe"\n'
                          'If Ann is not protected from sleep:\n  Say "sleepy"\n'
                          'If Ann is quicker with 3 against Bob and Bob is not quicker with (1 - 3) against Ann:\n'
                          '  Say "Ann first"')
        self.assertEqual(run(source), ["safe", "sleepy", "Ann first"])

    def test_in_a_filter_and_a_loop(self):
        source = ROLES + ('Say the number of teams whose leader is protected from burn.\n'
                          'For each fighter:\n  If the fighter is protected from burn:\n    Say it.')
        self.assertEqual(run(source), ["1", "Ann"])

    def test_it_means_the_thing_described(self):
        source = ("A fighter has a speed (number).\nA fighter is faster against a rival (fighter) when its speed is "
                  "more than the rival's speed.\nThere is a fighter called Ann whose speed is 5.\n"
                  "There is a fighter called Bob whose speed is 3.\nIf Ann is faster against Bob:\n  Say 1.")
        self.assertEqual(run(source), ["1"])

    def test_the_roles_are_needed_in_order_and_fit_their_types(self):
        self.refuses(ROLES + "If Ann is protected:\n  Say 1.", 'After "protected" comes "from" and an effect.')
        self.refuses(ROLES + "If Ann is quicker against Bob with 3:\n  Say 1.", 'After "quicker" comes "with"')
        self.refuses(ROLES + "If Ann is protected from 3:\n  Say 1.",
                     '"Protected" wants an effect here, but 3 is a plain number.')

    def test_it_cant_be_stored_watched_or_put_in_front_of_a_kind(self):
        self.refuses(ROLES + "For each protected fighter:\n  Say it.", '"protected" takes an effect, so it can\'t '
                                                                       "stand in front of a kind")
        self.refuses(ROLES + "Whenever a fighter becomes protected:\n  Say it.",
                     "so nothing can watch for a fighter becoming protected")
        self.refuses(ROLES + "Now Ann is protected.", '"Now" can\'t change it')
        self.refuses("A fighter has a speed (number).\nA fighter can be ready for a turn.",
                     "takes a role, so it is worked out each time and can't be stored")

    def test_a_role_has_its_own_name(self):
        self.refuses("A fighter has a speed (number).\nA fighter is faster against a fighter when its speed is 1.",
                     'There are two things called "fighter" here')

    def test_a_filter_in_a_verbs_role_is_refused_with_both_readings(self):
        verb = "To salute a crowd (list of teams) against a foe (fighter):\n  Say 1.\n"
        error = self.refuses(ROLES + verb.replace("against a foe (fighter)", "from a foe (fighter)") +
                             "Salute all teams whose leader is protected from burn from Ann.",
                             '"protected from" at the end of a "whose" can be read two ways:')
        self.assertIn('Name the group first: "Let the chosen be all teams whose leader is protected from burn."',
                      error.hint)
        source = ROLES + "To salute a crowd (list of teams) with a cheer (text):\n  Say the cheer.\n" \
                         'Salute all teams whose leader is protected from burn with "hail".'
        self.assertEqual(run(source), ["hail"])

    def test_a_rule_cant_read_it(self):
        self.refuses(ROLES + "A fighter's speed is never more than 9 when it is protected from burn.", "")


class SmallWords(Base):
    def test_rounded_alone_goes_to_a_whole_number(self):
        self.assertEqual(run("Say (7 / 2) rounded down.\nSay (7 / 2) rounded up.\nSay (7 / 2) rounded.\n"
                             "Say (-7 / 2) rounded down.\nSay 17 rounded down to the nearest 5."),
                         ["3", "4", "4", "-4", "15"])

    def test_money_and_percentages_say_their_step(self):
        error = self.refuses("Say $3.50 rounded.", "$3.50 is money, so it is rounded to a step that has to be said.")
        self.assertIn('"$3.50 rounded to the nearest $1"', error.hint)
        self.refuses("Say 12.5% rounded down.", "12.5% is a percentage")
        self.refuses('Say "x" rounded.', 'Rounding needs a number, but "x" is text.')

    def test_the_letters_of_a_text(self):
        self.assertEqual(run('For each letter in the letters of "Ice":\n  Say letter.\n'
                             'Say the number of items in the letters of "".'), ["I", "c", "e", "0"])

    def test_the_letters_beside_a_property_called_letters_reads_two_ways(self):
        self.refuses('A box has some letters (list of text).\nLet the word be "ab".\n'
                     "Say the number of items in the letters of the word.", "can be read two ways")
        self.assertEqual(run('A box has some letters (list of text).\nThere is a box called B.\n'
                             "Say the number of items in the letters of B."), ["0"])

    def test_the_next_choice_and_the_choice_before(self):
        source = ("A command is one of fight, bag, run or swap.\nLet the cursor be run.\n"
                  "Set the cursor to the next choice after the cursor or else fight.\nSay the cursor.\n"
                  "Set the cursor to the next choice after the cursor or else fight.\nSay the cursor.\n"
                  "Say the choice before the cursor or else swap.\nSay the choice before bag or else swap.")
        self.assertEqual(run(source), ["swap", "fight", "swap", "fight"])

    def test_the_next_choice_needs_a_choice_that_is_there(self):
        self.refuses("Say the next choice after 3.", '"The next choice after" steps through a set of choices')
        self.assertEqual(run("A command is one of fight or run.\nLet the cursor (command, if any) be nothing.\n"
                             "Say the next choice after the cursor or else fight."), ["fight"])
        self.refuses("A command is one of fight or run.\nLet the cursor be the next choice after fight.\n"
                     "Say the cursor as a number + 1.", "")

    def test_a_name_next_choice_keeps_its_meaning(self):
        self.assertEqual(run("A command is one of fight or run.\nLet the next choice be run.\n"
                             "Say the next choice."), ["run"])
        self.assertEqual(run("A command is one of fight or run.\nLet the choice be run.\n"
                             "Say the choice before the choice or else run."), ["fight"])

    def test_between_counts_both_ends(self):
        source = ("Let the row be 26.\nIf the row is between 26 and 29 and the row is 26:\n  Say 1.\n"
                  "If the row is not between 27 and 29:\n  Say 2.\nIf $5 is between $1 and $5:\n  Say 3.")
        self.assertEqual(run(source), ["1", "2", "3"])

    def test_between_is_still_a_name(self):
        self.assertEqual(run("Let the between be 3.\nLet the row be 3.\nIf the row is between:\n  Say 1."), ["1"])

    def test_between_compares_values_of_one_type(self):
        self.refuses("If 3 is between $1 and 5:\n  Say 1.", "")
        self.refuses("If 3 is between 1:\n  Say 1.", 'This needs "and" here.')

    def test_say_a_blank_line(self):
        self.assertEqual(run('Say "a".\nSay a blank line.\nSay "".\nSay "b".'), ["a", "", "", "b"])

    def test_a_name_blank_line_makes_it_read_two_ways(self):
        self.refuses("A thing has a size (number).\nThere is a thing called Blank Line whose size is 1.\n"
                     "Say a blank line.", '"Say a blank line." can be read two ways')
        self.refuses("Say a blank line now.", "")


class Linter(unittest.TestCase):
    def found(self, source, rule):
        return [p for p in lint(source) if p.rule == RULES[rule][1]]

    def test_to_the_nearest_1_is_suggested_away(self):
        found = self.found("Let the hit be 7.\nSay (the hit / 2) rounded down to the nearest 1.\n", "rounded_whole")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].fix["text"], "Say (the hit / 2) rounded down.")

    def test_other_steps_and_money_are_left_alone(self):
        self.assertFalse(self.found("Say 7 rounded to the nearest 5.\nSay $7 rounded to the nearest $1.\n",
                                    "rounded_whole"))


if __name__ == "__main__":
    unittest.main()
