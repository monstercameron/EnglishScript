import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TestThingsCreationPossessivesAndIdentity(unittest.TestCase):
    def test_static_and_runtime_creation_defaults_whose_and_stored_adjectives(self):
        src = (
            "A knight has a purse (money) and a courage (number).\n"
            "A knight starts with a purse of $10 and a courage of 5.\n"
            "A knight can be sworn.\n"
            "A knight can be mounted.\n"
            "There is a sworn knight called Gawain whose purse is $300.\n"
            "There is a sworn mounted knight called Lancelot.\n"
            "There is a new knight whose courage is 9.\n"
            "To enlist a label (text):\n"
            '  Let the recruit be a new sworn knight called "Sir {the label}" whose purse is $50.\n'
            '  Say "{the recruit}|{the recruit\'s purse}|{the recruit\'s courage}".\n'
            'Enlist "Bors".\n'
            'Say "{Gawain\'s name}|{Gawain\'s purse}|{Gawain\'s courage}|{the number of sworn knights}|{the number of knights}".\n'
            "If Lancelot is sworn and Lancelot is mounted:\n"
            '  Say "both adjectives".\n'
        )
        self.assertEqual(
            run_output(src),
            ["Sir Bors|$50|5", "Gawain|$300|5|3|4", "both adjectives"],
        )
        assert_clean_lint(self, src)

    def test_creation_error_cases_missing_duplicate_and_non_stored_adj(self):
        for label, src in [
            (
                "missing_required_prop",
                "A dragon has an age (number) and a color (text).\n"
                "There is a dragon called Smaug whose age is 771.\n",
            ),
            (
                "duplicate_whose_prop",
                "A dragon has an age (number).\n"
                "There is a dragon called Smaug whose age is 1 and whose age is 2.\n",
            ),
            (
                "wrong_prop_type",
                "A dragon has an age (number).\n"
                'There is a dragon called Smaug whose age is "old".\n',
            ),
            (
                "duplicate_thing_name",
                "A dragon has an age (number).\n"
                "There is a dragon called Smaug whose age is 1.\n"
                "There is a dragon called Smaug whose age is 2.\n",
            ),
            (
                "worked_out_adj_at_creation",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "There is an ancient dragon called Smaug whose age is 700.\n",
            ),
            (
                "new_thing_inside_expression",
                "A dragon has an age (number).\n"
                "Say (a new dragon whose age is 1).\n",
            ),
            (
                "there_is_new_inside_workout",
                "A dragon has an age (number).\n"
                "To work out the spawn (number):\n"
                "  There is a new dragon whose age is 1.\n"
                "  The answer is 1.\n",
            ),
            (
                "whose_are_on_singular_prop",
                "A dragon has an age (number).\n"
                "There is a dragon called Smaug whose age are 5.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_whose_are_on_plural_property_and_inside_block(self):
        src = (
            "A room has a title (text).\n"
            "A crate has a room (room) and some items_list (list of text).\n"
            'There is a room called Vault whose title is "Vault".\n'
            "Inside Vault:\n"
            '  There is a new crate called "Alpha" whose items_list are a list of "gem" and "coin".\n'
            '  Let box be a new crate called "Beta" whose items_list are a list of "map".\n'
            '  Let joined be box\'s items_list joined with ",".\n'
            '  Say "{box\'s room}|{joined}".\n'
            "Say the number of crates.\n"
        )
        self.assertEqual(run_output(src), ["Vault|map", "2"])

    def test_pronouns_single_in_view_and_refusals(self):
        good = (
            "A dragon has an age (number).\n"
            "A dragon is old when its age is at least 100 and their age is less than 1000.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "If Smaug is old:\n"
            "  For each dragon:\n"
            '    Say "{it}|{they}|{its age}|{their age}".\n'
            "To inspect a dragon:\n"
            '  Say "{it}->{its age}".\n'
            "Inspect Smaug.\n"
        )
        self.assertEqual(run_output(good), ["Smaug|Smaug|771|771", "Smaug->771"])
        assert_clean_lint(self, good)

        none_in_view = (
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "Say it.\n"
        )
        assert_refused(self, none_in_view)

        none_its = (
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "Say its age.\n"
        )
        assert_refused(self, none_its)

        two_in_view_loops = (
            "A dragon has an age (number).\n"
            "A treasure has a worth (money) and an owner (dragon).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a treasure called Cup whose worth is $5 and whose owner is Smaug.\n"
            "For each dragon:\n"
            "  For each treasure of the dragon:\n"
            "    Say its worth.\n"
        )
        assert_refused(self, two_in_view_loops)

        two_in_view_verb = (
            "A dragon has an age (number).\n"
            "To compare a first (dragon) with a second (dragon):\n"
            "  Say its age.\n"
        )
        assert_refused(self, two_in_view_verb)

        two_in_view_they = (
            "A dragon has an age (number).\n"
            "To compare a first (dragon) with a second (dragon):\n"
            "  Say their age.\n"
        )
        assert_refused(self, two_in_view_they)

    def test_trailing_apostrophe_possessives_chained_props_and_readonly_name(self):
        src = (
            "A dragon has an age (number).\n"
            "A treasure has a worth (money) and an owner (dragon).\n"
            "There is a dragon called James whose age is 400.\n"
            "There is a treasure called Orders whose worth is $90 and whose owner is James.\n"
            'Say "{James\' age}|{James\'s age}|{Orders\' worth}|{Orders\'s worth}".\n'
            'Say "{Orders\' owner\'s age}|{the age of the owner of Orders}".\n'
            'Say "{Orders\' name}|{the name of James}".\n'
            "Set Orders' worth to $120.\n"
            "Add 1 to James' age.\n"
            'Say "{Orders\' worth}|{James\' age}".\n'
        )
        self.assertEqual(
            run_output(src),
            ["400|400|$90|$90", "400|400", "Orders|James", "$120|401"],
        )
        assert_clean_lint(self, src)

        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            'Set Smaug\'s name to "Puff".\n',
        )
        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "Say Smaug' age.\n",
        )

    def test_find_thing_by_name_case_insensitive_absent_and_removed(self):
        src = (
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            'There is a new dragon called "Norbert" whose age is 2.\n'
            'Let first_found be the dragon called "SMAUG".\n'
            'Let second_found be the dragon called "norbert".\n'
            'Let missing_found be the dragon called "Puff".\n'
            'Say "{first_found}|{second_found}|{missing_found}".\n'
            "If second_found is not nothing:\n"
            "  Remove second_found.\n"
            'Say the dragon called "Norbert".\n'
        )
        self.assertEqual(run_output(src), ["Smaug|Norbert|nothing", "nothing"])
        assert_clean_lint(self, src)

    def test_remove_thing_refused_when_required_prop_points_to_it(self):
        src = (
            "A dragon has an age (number).\n"
            "A treasure has an owner (dragon).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a treasure called Goblet whose owner is Smaug.\n"
            "Try:\n"
            "  Remove Smaug.\n"
            "If that fails because of a refused removal:\n"
            '  Say "refused:{the number of dragons}".\n'
            "Remove Goblet.\n"
            "Remove Smaug.\n"
            'Say "after:{the number of dragons}".\n'
        )
        self.assertEqual(run_output(src), ["refused:1", "after:0"])

    def test_remove_clears_if_any_and_prunes_list_map_and_set_properties(self):
        src = (
            "A gem has a worth (money).\n"
            "A chest has a featured (gem, if any), some tray (list of gems), some pile (set of gems) and a slots (map from text to gem).\n"
            "There is a gem called Ruby whose worth is $50.\n"
            "There is a gem called Jade whose worth is $30.\n"
            "There is a chest called Box whose featured is Ruby.\n"
            "Add Ruby to Box's tray.\n"
            "Add Jade to Box's tray.\n"
            "Add Ruby to Box's pile.\n"
            "Add Jade to Box's pile.\n"
            'Set the entry for "top" in Box\'s slots to Ruby.\n'
            'Set the entry for "side" in Box\'s slots to Jade.\n'
            "Remove Ruby.\n"
            'Say "{Box\'s featured}|{the number of items in Box\'s tray}|{the number of items in Box\'s pile}|{the number of entries in Box\'s slots}".\n'
        )
        self.assertEqual(run_output(src), ["nothing|1|1|1"])

    def test_using_removed_thing_raises_removed_thing_problem(self):
        src = (
            "A dragon has an age (number).\n"
            "A dragon can be asleep.\n"
            "There is a dragon called Norbert whose age is 2.\n"
            "Let ghost be Norbert.\n"
            "Remove Norbert.\n"
            'Say "{ghost}".\n'
            "If ghost is Norbert:\n"
            '  Say "still comparable".\n'
            "Try:\n"
            "  Say ghost's age.\n"
            "If that fails because of a removed thing:\n"
            '  Say "read failed".\n'
            "Try:\n"
            "  Set ghost's age to 3.\n"
            "If that fails because of a removed thing:\n"
            '  Say "write failed".\n'
            "Try:\n"
            "  Now ghost is asleep.\n"
            "If that fails because of a removed thing:\n"
            '  Say "adj failed".\n'
        )
        self.assertEqual(
            run_output(src),
            ["Norbert", "still comparable", "read failed", "write failed", "adj failed"],
        )

        assert_runtime_error(
            self,
            "A dragon has an age (number).\n"
            "A treasure has an owner (dragon).\n"
            "There is a dragon called Norbert whose age is 2.\n"
            "Remove Norbert.\n"
            "There is a new treasure whose owner is Norbert.\n",
            "removed",
        )

    def test_removed_thing_compared_with_is_the_same_kind_as(self):
        src = (
            "A dragon has an age (number).\n"
            "There is a dragon called Norbert whose age is 2.\n"
            "Let ghost be Norbert.\n"
            "Remove Norbert.\n"
            "If ghost is the same dragon as Norbert:\n"
            '  Say "same removed dragon".\n'
        )
        self.assertEqual(run_output(src), ["same removed dragon"])

    def test_remove_and_everything_inside_it_recursive_and_atomic(self):
        src = (
            "A house has a label (text).\n"
            "A room has a house (house).\n"
            "A lamp has a room (room).\n"
            "A guard has a main_lamp (lamp) and a spare_lamp (lamp).\n"
            'There is a house called Manor whose label is "Manor".\n'
            "There is a room called Hall whose house is Manor.\n"
            "There is a lamp called Torch whose room is Hall.\n"
            "There is a guard called Watchman whose main_lamp is Torch and whose spare_lamp is Torch.\n"
            "Try:\n"
            "  Remove Manor and everything inside it.\n"
            "If that fails because of a refused removal:\n"
            '  Say "rolled_back:{the number of houses},{the number of rooms},{the number of lamps}".\n'
            "Remove Watchman.\n"
            "Remove Manor and everything inside it.\n"
            'Say "after:{the number of houses},{the number of rooms},{the number of lamps}".\n'
        )
        self.assertEqual(run_output(src), ["rolled_back:1,1,1", "after:0,0,0"])

    def test_remove_during_for_each_skips_removed_thing(self):
        src = (
            "A dragon has an age (number).\n"
            "There is a dragon called First whose age is 1.\n"
            "There is a dragon called Second whose age is 2.\n"
            "There is a dragon called Third whose age is 3.\n"
            "For each dragon:\n"
            "  Say it.\n"
            "  If it is First:\n"
            "    Remove Second.\n"
        )
        self.assertEqual(run_output(src), ["First", "Third"])

    def test_identity_equality_same_kind_and_same_thing(self):
        src = (
            "A creature has a power (number).\n"
            "A dragon is a kind of creature.\n"
            "A phoenix is a kind of creature.\n"
            "There is a dragon called Smaug whose power is 10.\n"
            "There is a dragon called Norbert whose power is 10.\n"
            "There is a phoenix called Fawkes whose power is 10.\n"
            "Let alias be Smaug.\n"
            "Let any_creature (creature) be Fawkes.\n"
            "If Smaug is the same dragon as alias and Smaug is the same creature as alias and Smaug is the same thing as alias:\n"
            '  Say "same".\n'
            "If Smaug is not the same dragon as Norbert and Smaug is not the same creature as any_creature and Smaug is not the same thing as any_creature:\n"
            '  Say "different".\n'
        )
        self.assertEqual(run_output(src), ["same", "different"])
        assert_clean_lint(self, src)

        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "A knight has an age (number).\n"
            "There is a dragon called Smaug whose age is 10.\n"
            "There is a knight called Gawain whose age is 10.\n"
            "If Smaug is the same dragon as Gawain:\n"
            '  Say "bad".\n',
        )
        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "A knight has an age (number).\n"
            "There is a dragon called Smaug whose age is 10.\n"
            "There is a knight called Gawain whose age is 10.\n"
            "If Smaug is the same thing as Gawain:\n"
            '  Say "bad".\n',
        )

    def test_structural_value_equality_ignores_name_compares_props_and_adjectives(self):
        src = (
            "A badge has a code (text) and a level (number).\n"
            "A badge can be active.\n"
            'There is an active badge called Badge One whose code is "A" and whose level is 3.\n'
            'There is an active badge called Badge Two whose code is "A" and whose level is 3.\n'
            "If Badge One is not the same badge as Badge Two and Badge One has the same values as Badge Two:\n"
            '  Say "equal initially".\n'
            "Now Badge Two is not active.\n"
            "If Badge One does not have the same values as Badge Two:\n"
            '  Say "adj differs".\n'
            "Now Badge Two is active.\n"
            "Set Badge Two's level to 4.\n"
            "If Badge One does not have the same values as Badge Two:\n"
            '  Say "prop differs".\n'
        )
        self.assertEqual(
            run_output(src),
            ["equal initially", "adj differs", "prop differs"],
        )

    def test_structural_value_equality_has_not_the_same_values_as_form(self):
        src = (
            "A badge has a code (text).\n"
            'There is a badge called Badge One whose code is "A".\n'
            'There is a badge called Badge Two whose code is "B".\n'
            "If Badge One has not the same values as Badge Two:\n"
            '  Say "has not differs".\n'
        )
        self.assertEqual(run_output(src), ["has not differs"])

    def test_structural_value_equality_on_runtime_created_things_ignores_serial(self):
        src = (
            "A widget has a label (text) and a count (number).\n"
            'Let first_w be a new widget whose label is "x" and whose count is 1.\n'
            'Let second_w be a new widget whose label is "x" and whose count is 1.\n'
            "If first_w is not the same widget as second_w and first_w has the same values as second_w:\n"
            '  Say "same values different serial".\n'
        )
        self.assertEqual(run_output(src), ["same values different serial"])

    def test_uniqueness_runtime_enforcement_on_create_and_set(self):
        src = (
            "A ticket has a code (text).\n"
            "No two tickets may have the same code.\n"
            'There is a ticket called T1 whose code is "A1".\n'
            'There is a ticket called T2 whose code is "A2".\n'
            "Try:\n"
            '  There is a new ticket whose code is "A1".\n'
            "If that fails because of a broken rule:\n"
            '  Say "dup create blocked:{the number of tickets}".\n'
            "Try:\n"
            '  Set T2\'s code to "A1".\n'
            "If that fails because of a broken rule:\n"
            '  Say "dup set blocked:{T2\'s code}".\n'
            "Remove T1.\n"
            'Set T2\'s code to "A1".\n'
            'Say "reused:{T2\'s code}".\n'
        )
        self.assertEqual(
            run_output(src),
            ["dup create blocked:2", "dup set blocked:A2", "reused:A1"],
        )

    def test_uniqueness_across_subkinds_and_ignoring_nothing(self):
        src = (
            "A badge has a code (text, if any).\n"
            "No two badges may have the same code.\n"
            "A vip badge is a kind of badge.\n"
            "There is a badge called B1.\n"
            "There is a vip badge called V1.\n"
            'There is a badge called B2 whose code is "X".\n'
            "Try:\n"
            '  There is a new vip badge whose code is "X".\n'
            "If that fails because of a broken rule:\n"
            '  Say "subkind dup blocked".\n'
            'Say "total:{the number of badges}".\n'
        )
        self.assertEqual(run_output(src), ["subkind dup blocked", "total:3"])

    def test_uniqueness_checks_existing_things_at_rule_sentence(self):
        assert_runtime_error(
            self,
            "A ticket has a code (text).\n"
            'There is a ticket called T1 whose code is "A1".\n'
            'There is a ticket called T2 whose code is "A1".\n'
            "No two tickets may have the same code.\n",
            "same",
        )

    def test_uniqueness_refused_on_unhashable_or_unknown_property(self):
        assert_refused(
            self,
            "A user has some tags (list of text).\n"
            "No two users may have the same tags.\n",
        )
        assert_refused(
            self,
            "A user has a code (text).\n"
            "No two users may have the same missing_prop.\n",
        )

    def test_default_unnamed_thing_counter_and_duplicate_runtime_names(self):
        src = (
            "A goblin has a hp (number).\n"
            "There is a new goblin whose hp is 5.\n"
            "There is a new goblin whose hp is 7.\n"
            'Let g1 be the goblin called "goblin 1".\n'
            'Let g2 be the goblin called "goblin 2".\n'
            "If g1 is not nothing and g2 is not nothing:\n"
            '  Say "{g1}:{g1\'s hp},{g2}:{g2\'s hp}".\n'
            'There is a new goblin called "Twin" whose hp is 10.\n'
            'There is a new goblin called "Twin" whose hp is 20.\n'
            "Try:\n"
            '  Let first_twin be the goblin called "Twin".\n'
            '  Say "found one".\n'
            "If that fails:\n"
            "  Say the problem.\n"
        )
        self.assertEqual(run_output(src), ["goblin 1:5,goblin 2:7", 'More than one goblin is called "Twin".'])


if __name__ == "__main__":
    unittest.main()
