import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TestAdjectivesWorkedOutPropsAndRules(unittest.TestCase):
    def test_worked_out_when_adjectives_and_same_word_on_two_kinds(self):
        src = (
            "A dragon has an age (number).\n"
            "A tree has a rings (number).\n"
            "A dragon is ancient when its age is at least 500.\n"
            "A tree is ancient when its rings is at least 200.\n"
            "A dragon is young when the dragon is not ancient.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a dragon called Norbert whose age is 5.\n"
            "There is a tree called Oak whose rings is 250.\n"
            "There is a tree called Sapling whose rings is 4.\n"
            'Say "{the number of ancient dragons}|{the number of young dragons}|{the number of ancient trees}".\n'
            "If Smaug is ancient and Norbert is young and Oak is ancient and Sapling is not ancient:\n"
            '  Say "all match".\n'
        )
        self.assertEqual(run_output(src), ["1|1|1", "all match"])
        assert_clean_lint(self, src)

    def test_stored_can_be_adjectives_and_now_mutations(self):
        src = (
            "A knight has a courage (number).\n"
            "A knight can be sworn.\n"
            "There is a knight called Robin whose courage is 3.\n"
            "There is a sworn knight called Gawain whose courage is 9.\n"
            'Say "{the number of sworn knights}".\n'
            "Now Robin is sworn.\n"
            "Now Gawain is not sworn.\n"
            "For each sworn knight:\n"
            "  Say it.\n"
        )
        self.assertEqual(run_output(src), ["1", "Robin"])
        assert_clean_lint(self, src)

    def test_now_refusals_on_when_adj_workout_and_optional_thing(self):
        for label, src in [
            (
                "now_on_when_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "There is a dragon called Smaug whose age is 10.\n"
                "Now Smaug is ancient.\n",
            ),
            (
                "now_inside_workout",
                "A knight has a courage (number).\n"
                "A knight can be sworn.\n"
                "There is a knight called Robin whose courage is 3.\n"
                "To work out the flag (number) for a knight:\n"
                "  Now the knight is sworn.\n"
                "  The answer is 1.\n",
            ),
            (
                "now_on_optional_thing",
                "A knight has a courage (number).\n"
                "A knight can be sworn.\n"
                "Let maybe (knight, if any) be nothing.\n"
                "Now maybe is sworn.\n",
            ),
            (
                "now_on_unknown_adj",
                "A knight has a courage (number).\n"
                "There is a knight called Robin whose courage is 3.\n"
                "Now Robin is invisible.\n",
            ),
            (
                "duplicate_adj_on_same_kind",
                "A knight has a courage (number).\n"
                "A knight can be sworn.\n"
                "A knight is sworn when its courage is more than 5.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_multi_role_adjectives_positive_and_negated(self):
        src = (
            "A dragon has an age (number).\n"
            "A treasure has a worth (money).\n"
            "A knight has a purse (money).\n"
            "A dragon is senior to a rival (dragon) by a margin (number) when its age is more than the rival's age + the margin.\n"
            "A knight is ready for a treasure when its purse is at least the treasure's worth.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a dragon called Norbert whose age is 10.\n"
            "There is a treasure called Goblet whose worth is $300.\n"
            "There is a knight called Gawain whose purse is $250.\n"
            "If Smaug is senior to Norbert by (700 + 50):\n"
            '  Say "senior".\n'
            "If Smaug is not senior to Norbert by 800:\n"
            '  Say "not by 800".\n'
            "If Gawain is not ready for Goblet:\n"
            '  Say "not ready".\n'
            "Add $50 to Gawain's purse.\n"
            "If Gawain is ready for Goblet:\n"
            '  Say "now ready".\n'
        )
        self.assertEqual(
            run_output(src),
            ["senior", "not by 800", "not ready", "now ready"],
        )
        assert_clean_lint(self, src)

    def test_multi_role_adjective_refusals(self):
        for label, src in [
            (
                "in_front_of_kind_in_for_each",
                "A dragon has an age (number).\n"
                "A dragon is senior to a rival (dragon) when its age is more than the rival's age.\n"
                "For each senior dragon:\n"
                "  Say it.\n",
            ),
            (
                "in_front_of_kind_in_count",
                "A dragon has an age (number).\n"
                "A dragon is senior to a rival (dragon) when its age is more than the rival's age.\n"
                "Say the number of senior dragons.\n",
            ),
            (
                "stored_multi_role",
                "A dragon has an age (number).\n"
                "A dragon can be senior to a rival (dragon).\n",
            ),
            (
                "whenever_multi_role",
                "A dragon has an age (number).\n"
                "A dragon is senior to a rival (dragon) when its age is more than the rival's age.\n"
                "Whenever a dragon becomes senior:\n"
                '  Say "x".\n',
            ),
            (
                "wrong_role_type",
                "A dragon has an age (number).\n"
                "A dragon is senior to a rival (dragon) when its age is more than the rival's age.\n"
                "There is a dragon called Smaug whose age is 10.\n"
                "If Smaug is senior to 5:\n"
                '  Say "bad".\n',
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_multi_role_adjective_verb_preposition_ambiguity_refused(self):
        src = (
            "A dragon has an age (number).\n"
            "A dragon is senior to a rival (dragon) by a margin (number) when its age is more than the rival's age + the margin.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a dragon called Norbert whose age is 10.\n"
            "To inspect a group (list of dragons) by a label (number):\n"
            "  Say the label.\n"
            "Inspect all dragons that are senior to Norbert by 5.\n"
        )
        assert_refused(self, src)

    def test_worked_out_properties_chained_and_read_only(self):
        src = (
            "A dragon has an age (number).\n"
            "A treasure has a worth (money) and an owner (dragon).\n"
            "The hoard of a dragon is the total worth of its treasures.\n"
            "The tax of a dragon is 10% of its hoard.\n"
            "The net hoard of a dragon is the dragon's hoard - the dragon's tax.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a treasure called Goblet whose worth is $1,000 and whose owner is Smaug.\n"
            "There is a treasure called Cup whose worth is $500 and whose owner is Smaug.\n"
            'Say "{Smaug\'s hoard}|{the tax of Smaug}|{Smaug\'s net hoard}".\n'
            'Say "{Goblet\'s owner\'s net hoard}".\n'
        )
        self.assertEqual(run_output(src), ["$1,500|$150|$1,350", "$1,350"])
        assert_clean_lint(self, src)

        for label, bad in [
            (
                "set_worked_out",
                "A dragon has an age (number).\n"
                "The doubled of a dragon is its age * 2.\n"
                "There is a dragon called Smaug whose age is 10.\n"
                "Set Smaug's doubled to 50.\n",
            ),
            (
                "add_to_worked_out",
                "A dragon has an age (number).\n"
                "The doubled of a dragon is its age * 2.\n"
                "There is a dragon called Smaug whose age is 10.\n"
                "Add 5 to Smaug's doubled.\n",
            ),
            (
                "duplicate_with_stored_prop",
                "A dragon has an age (number).\n"
                "The age of a dragon is 10.\n",
            ),
            (
                "rule_on_worked_out_prop",
                "A dragon has an age (number).\n"
                "The doubled of a dragon is its age * 2.\n"
                "A dragon's doubled is always at least 0.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, bad)

    def test_rules_apply_from_sentence_onward_and_check_existing_things(self):
        err, out = assert_runtime_error(
            self,
            "A dragon has an age (number).\n"
            "There is a dragon called Norbert whose age is 1.\n"
            'Say "before rule".\n'
            "A dragon's age is always at least 100.\n"
            'Say "after rule".\n',
            "rule",
        )
        self.assertEqual(out, ["before rule"])

        ok_before = (
            "A dragon has an age (number).\n"
            "There is a dragon called Norbert whose age is 1.\n"
            "Set Norbert's age to 150.\n"
            "A dragon's age is always at least 100.\n"
            "Say Norbert's age.\n"
        )
        self.assertEqual(run_output(ok_before), ["150"])

    def test_rule_violation_rolls_back_and_raises_broken_rule(self):
        src = (
            "A knight has a purse (money).\n"
            "A knight's purse is never less than $0.\n"
            "There is a knight called Robin whose purse is $20.\n"
            "Try:\n"
            "  Subtract $50 from Robin's purse.\n"
            "If that fails because of a broken rule:\n"
            '  Say "rolled_back:{Robin\'s purse}".\n'
            "Try:\n"
            "  There is a new knight whose purse is -$1.\n"
            "If that fails because of a broken rule:\n"
            '  Say "bad_create_blocked:{the number of knights}".\n'
        )
        self.assertEqual(
            run_output(src),
            ["rolled_back:$20", "bad_create_blocked:1"],
        )

    def test_rules_with_always_variable_allowed_and_mutable_or_external_refused(self):
        good = (
            "Let the ceiling always be $1,000.\n"
            "A knight has a purse (money).\n"
            "A knight's purse is never more than the ceiling.\n"
            "There is a knight called Gawain whose purse is $500.\n"
            "Try:\n"
            "  Add $600 to Gawain's purse.\n"
            "If that fails because of a broken rule:\n"
            '  Say "capped:{Gawain\'s purse}".\n'
        )
        self.assertEqual(run_output(good), ["capped:$500"])

        for label, bad in [
            (
                "mutable_var_in_rule",
                "Let the cap be $100.\n"
                "A knight has a purse (money).\n"
                "A knight's purse is never more than the cap.\n",
            ),
            (
                "other_thing_prop_in_rule",
                "A dragon has an age (number).\n"
                "There is a dragon called Smaug whose age is 771.\n"
                "A dragon's age is never more than Smaug's age.\n",
            ),
            (
                "worked_out_prop_in_rule_rhs",
                "A dragon has an age (number).\n"
                "The limit of a dragon is 100.\n"
                "A dragon's age is never more than its limit.\n",
            ),
            (
                "adjective_in_rule",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "A treasure has an owner (dragon).\n"
                "A treasure's owner is always ancient.\n",
            ),
            (
                "workout_call_in_rule",
                "To work out the max age (number):\n"
                "  The answer is 100.\n"
                "A dragon has an age (number).\n"
                "A dragon's age is never more than the max age.\n",
            ),
            (
                "count_in_rule",
                "A dragon has an age (number).\n"
                "A dragon's age is never more than the number of dragons.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, bad)

    def test_cross_property_rule_checked_when_either_property_changes(self):
        src = (
            "A knight has a purse (money) and a debt (money).\n"
            "A knight's debt is never more than its purse.\n"
            "There is a knight called Gawain whose purse is $100 and whose debt is $40.\n"
            "Try:\n"
            "  Set Gawain's debt to $120.\n"
            "If that fails because of a broken rule:\n"
            '  Say "debt_blocked:{Gawain\'s debt}".\n'
            "Try:\n"
            "  Set Gawain's purse to $30.\n"
            "If that fails because of a broken rule:\n"
            '  Say "purse_blocked:{Gawain\'s purse}".\n'
            "Set Gawain's purse to $50.\n"
            'Say "ok:{Gawain\'s purse}/{Gawain\'s debt}".\n'
        )
        self.assertEqual(
            run_output(src),
            ["debt_blocked:$40", "purse_blocked:$100", "ok:$50/$40"],
        )

    def test_if_any_property_rule_semantics_and_remove_triggering_rule(self):
        src = (
            "A horse has a speed (number).\n"
            "A squire has a wage (money, if any) and a mount (horse, if any).\n"
            "A squire's wage is never more than $9.\n"
            "There is a squire called Tom.\n"
            "There is a squire called Wat whose wage is $5.\n"
            "Try:\n"
            "  Set Tom's wage to $12.\n"
            "If that fails because of a broken rule:\n"
            '  Say "wage_blocked:{Tom\'s wage}".\n'
            "Set Wat's wage to nothing.\n"
            'Say "cleared:{Wat\'s wage}".\n'
        )
        self.assertEqual(run_output(src), ["wage_blocked:nothing", "cleared:nothing"])

        never_nothing_src = (
            "A horse has a speed (number).\n"
            "A squire has a mount (horse, if any).\n"
            "There is a horse called Bolt whose speed is 40.\n"
            "There is a squire called Wat whose mount is Bolt.\n"
            "A squire's mount is never nothing.\n"
            "Try:\n"
            "  Set Wat's mount to nothing.\n"
            "If that fails because of a broken rule:\n"
            '  Say "set_nothing_blocked:{Wat\'s mount}".\n'
            "Try:\n"
            "  Remove Bolt.\n"
            "If that fails:\n"
            '  Say "remove_blocked:{Wat\'s mount}".\n'
        )
        self.assertEqual(
            run_output(never_nothing_src),
            ["set_nothing_blocked:Bolt", "remove_blocked:Bolt"],
        )

    def test_name_vs_adjective_collision_refusals(self):
        for label, src in [
            (
                "adj_matches_existing_kind",
                "A dragon has an age (number).\n"
                "A knight has a courage (number).\n"
                "A knight is dragon when its courage is more than 1.\n",
            ),
            (
                "kind_starts_with_existing_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "An ancient relic has a worth (money).\n",
            ),
            (
                "adj_matches_existing_thing",
                "A dragon has an age (number).\n"
                "There is a dragon called Fierce whose age is 10.\n"
                "A dragon is fierce when its age is more than 5.\n",
            ),
            (
                "thing_starts_with_existing_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "There is a dragon called Ancient One whose age is 600.\n",
            ),
            (
                "var_matches_existing_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "Let ancient be 1.\n",
            ),
            (
                "adj_matches_existing_var",
                "Let ancient be 1.\n"
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n",
            ),
            (
                "role_starts_with_existing_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "To greet an ancient guest (dragon):\n"
                "  Say the ancient guest.\n",
            ),
            (
                "loop_name_starts_with_existing_adj",
                "A dragon has an age (number).\n"
                "A dragon is ancient when its age is at least 500.\n"
                "For each ancient rival in dragons:\n"
                "  Say the ancient rival.\n",
            ),
            (
                "multi_word_adj_refused",
                "A dragon has an age (number).\n"
                "A dragon is very old when its age is at least 500.\n",
            ),
            (
                "adj_matches_first_word_of_multiword_kind",
                "A bank account has a balance (money).\n"
                "A person has an age (number).\n"
                "A person is bank when its age is more than 10.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_property_and_choice_may_share_word_with_adjective(self):
        src = (
            "A status is one of calm or fierce.\n"
            "A dragon has a fierce (number) and a mood (status).\n"
            "A dragon is fierce when its fierce is more than 5.\n"
            "There is a dragon called Smaug whose fierce is 9 and whose mood is fierce.\n"
            "If Smaug is fierce and Smaug's mood is fierce and Smaug's fierce is 9:\n"
            '  Say "all three coexist".\n'
        )
        self.assertEqual(run_output(src), ["all three coexist"])

    def test_rule_in_block_and_definition_in_block_refused(self):
        for label, src in [
            (
                "kind_in_if",
                "If 1 is 1:\n"
                "  A dragon has an age (number).\n",
            ),
            (
                "adj_in_if",
                "A dragon has an age (number).\n"
                "If 1 is 1:\n"
                "  A dragon is old when its age is at least 10.\n",
            ),
            (
                "worked_out_prop_in_if",
                "A dragon has an age (number).\n"
                "If 1 is 1:\n"
                "  The doubled of a dragon is its age * 2.\n",
            ),
            (
                "rule_in_if",
                "A dragon has an age (number).\n"
                "If 1 is 1:\n"
                "  A dragon's age is never less than 0.\n",
            ),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_inherited_stored_adjective_and_subkind_specific_rule(self):
        src = (
            "A creature has an age (number).\n"
            "A creature can be awake.\n"
            "A dragon is a kind of creature.\n"
            "A dragon's age is never more than 100.\n"
            "There is an awake creature called Giant whose age is 500.\n"
            "There is an awake dragon called Ember whose age is 40.\n"
            "Try:\n"
            "  Set Ember's age to 200.\n"
            "If that fails because of a broken rule:\n"
            '  Say "dragon_capped:{Ember\'s age}".\n'
            "Set Giant's age to 600.\n"
            'Say "{the number of awake creatures}|{Giant\'s age}".\n'
        )
        self.assertEqual(run_output(src), ["dragon_capped:40", "2|600"])

    def test_cyclic_worked_out_property_and_cyclic_adjective_handled(self):
        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "The loop of a dragon is its loop + 1.\n",
        )
        assert_refused(
            self,
            "A dragon has an age (number).\n"
            "A dragon is quirky when it is not quirky.\n",
        )

    def test_multi_role_adjective_with_optional_role_and_whether(self):
        src = (
            "A dragon has an age (number).\n"
            "A dragon is senior to a rival (dragon, if any) when the rival is nothing or its age is more than the rival's age.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "There is a dragon called Norbert whose age is 5.\n"
            "Let check_none be whether Smaug is senior to nothing.\n"
            "Let check_rival be whether Norbert is senior to Smaug.\n"
            'Say "{check_none}|{check_rival}".\n'
        )
        self.assertEqual(run_output(src), ["yes|no"])

    def test_multiple_rules_on_same_property_both_enforced(self):
        src = (
            "A knight has a courage (number).\n"
            "A knight's courage is always at least 1.\n"
            "A knight's courage is never more than 10.\n"
            "There is a knight called Gawain whose courage is 5.\n"
            "Try:\n"
            "  Set Gawain's courage to 0.\n"
            "If that fails because of a broken rule:\n"
            '  Say "low:{Gawain\'s courage}".\n'
            "Try:\n"
            "  Set Gawain's courage to 11.\n"
            "If that fails because of a broken rule:\n"
            '  Say "high:{Gawain\'s courage}".\n'
        )
        self.assertEqual(run_output(src), ["low:5", "high:5"])


if __name__ == "__main__":
    unittest.main()
