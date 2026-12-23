import unittest

from englishscript import EnglishError, compile_source, prove_source

TWELVE_TABLE = (
    "A key is one of k1, k2, k3, k4, k5, k6, k7, k8, k9, k10, k11 or k12.\n"
    "The tbl gives a v (number) for a key (key):\n"
    "  k1 gives 1.\n  k2 gives 2.\n  k3 gives 3.\n  k4 gives 4.\n"
    "  k5 gives 5.\n  k6 gives 6.\n  k7 gives 7.\n  k8 gives 8.\n"
    "  k9 gives 9.\n  k10 gives 10.\n  k11 gives 11.\n  k12 gives 12.\n"
)


def statuses(results):
    return [result.status for result in results]


class SoundProofTests(unittest.TestCase):
    def test_look_ahead_option_runs_before_each_step(self):
        broken = (
            "A tank has a fuel (number).\n"
            "There is a tank called Main whose fuel is 0.\n"
            "Look 1 steps ahead, giving the first move (text, if any) and the outcome (number, if any):\n"
            "  Each step:\n"
            "    Set Main's fuel to 10.\n"
            '  Option "check":\n'
            "    In every case, Main's fuel is 10.\n"
            "  Score by Main's fuel.\n"
            "  Search at most 20 states.\n"
        )
        honest = (
            "A tank has a fuel (number) and a turns (number).\n"
            "There is a tank called Main whose fuel is 10 and whose turns is 0.\n"
            "Look 1 steps ahead, giving the first move (text, if any) and the outcome (number, if any):\n"
            "  Each step:\n"
            "    Add 1 to Main's turns.\n"
            '  Option "check":\n'
            "    In every case, Main's fuel is 10.\n"
            "  Score by Main's fuel.\n"
            "  Search at most 20 states.\n"
        )
        bad_results, _, _ = prove_source(broken)
        self.assertIn("fails", statuses(bad_results))
        with self.assertRaises(EnglishError):
            compile_source(broken)

        good_results, _, _ = prove_source(honest)
        self.assertEqual(statuses(good_results), ["holds"])

    def test_look_ahead_checks_score_reward_safe_and_stop_clauses(self):
        header = (
            "A tank has a fuel (number).\n"
            "There is a tank called Main whose fuel is 0.\n"
            "To work out the ratio (number) of a tank:\n"
            "  This value works only when the tank's fuel is more than 0.\n"
            "  This value never fails.\n"
            "  The answer is 10 / the tank's fuel.\n"
            "Look 1 steps ahead, giving the first move (text, if any) and the outcome (number, if any):\n"
            '  Option "wait" does nothing.\n'
        )
        clauses = (
            "  Score by the ratio of Main.\n",
            "  Reward by the ratio of Main.\n  Score by Main's fuel.\n",
            "  Stay safe when the ratio of Main is more than 0.\n  Score by Main's fuel.\n",
            "  Stop when the ratio of Main is more than 0.\n  Score by Main's fuel.\n",
        )
        for clause in clauses:
            with self.subTest(clause=clause.strip()):
                src = header + clause + "  Search at most 20 states.\n"
                bad_results, _, _ = prove_source(src)
                self.assertIn("fails", statuses(bad_results))
                with self.assertRaises(EnglishError):
                    compile_source(src)

        honest = (
            "A tank has a fuel (number).\n"
            "A tank's fuel is never less than 1.\n"
            "There is a tank called Main whose fuel is 5.\n"
            "To work out the ratio (number) of a tank:\n"
            "  This value works only when the tank's fuel is more than 0.\n"
            "  This value never fails.\n"
            "  The answer is 10 / the tank's fuel.\n"
            "Look 1 steps ahead, giving the first move (text, if any) and the outcome (number, if any):\n"
            '  Option "wait" does nothing.\n'
            "  Stay safe when the ratio of Main is more than 0.\n"
            "  Score by the ratio of Main.\n"
            "  Search at most 20 states.\n"
        )
        good_results, good_rules, _ = prove_source(honest)
        self.assertEqual(statuses(good_results), ["holds"])
        self.assertIn("A tank's fuel is never less than 1.", good_rules)

    def test_imagine_cant_tell_inside_marks_mutated_rules_unknown(self):
        broken = (
            "A box has a count (number).\n"
            "A box's count is never less than 0.\n"
            "There is a box called Crate whose count is 5.\n"
            "A jar has a stock (number).\n"
            "A jar's stock is never less than 0.\n"
            "There is a jar called Tin whose stock is 2.\n"
            + TWELVE_TABLE
            + "To run a first (key) against a second (key) by a third (key):\n"
            "  Imagine preview (number):\n"
            "    Let r1 be the tbl for the first.\n"
            "    Let r2 be the tbl for the second.\n"
            "    Let r3 be the tbl for the third.\n"
            "    Subtract 10 from Crate's count.\n"
            "    The answer is 1.\n"
            "Run k1 against k1 by k1.\n"
        )
        _, rules, _ = prove_source(broken)
        self.assertNotIn("A box's count is never less than 0.", rules)
        self.assertIn("A jar's stock is never less than 0.", rules)

    def test_cant_tell_before_imagine_marks_imagine_rules_unknown(self):
        broken = (
            "A box has a count (number).\n"
            "A box's count is never less than 0.\n"
            "There is a box called Crate whose count is 5.\n"
            "A jar has a stock (number).\n"
            "A jar's stock is never less than 0.\n"
            "There is a jar called Tin whose stock is 2.\n"
            + TWELVE_TABLE
            + "To run a first (key) against a second (key) by a third (key):\n"
            "  Let r1 be the tbl for the first.\n"
            "  Let r2 be the tbl for the second.\n"
            "  Let r3 be the tbl for the third.\n"
            "  Imagine preview (number):\n"
            "    Subtract 10 from Crate's count.\n"
            "    The answer is 1.\n"
            "Run k1 against k1 by k1.\n"
        )
        _, rules, _ = prove_source(broken)
        self.assertNotIn("A box's count is never less than 0.", rules)
        self.assertIn("A jar's stock is never less than 0.", rules)

    def test_remove_invalidates_collection_fields_holding_removed_kind(self):
        broken = (
            "A ship has a title (text).\n"
            "A fleet has a roster (list of ships).\n"
            'There is a ship called Gull whose title is "Gull".\n'
            "There is a fleet called Armada whose roster is a list of Gull.\n"
            "For each ship:\n"
            "  Remove the ship.\n"
            "In every case, the number of items in Armada's roster is 1.\n"
        )
        honest = (
            "A ship has a title (text).\n"
            "A log has a notes (list of text).\n"
            'There is a ship called Gull whose title is "Gull".\n'
            'There is a log called Book whose notes is a list of "ok".\n'
            "Remove Gull.\n"
            "In every case, the number of items in Book's notes is 1.\n"
        )
        bad_results, _, _ = prove_source(broken)
        self.assertNotIn("holds", statuses(bad_results))

        good_results, _, _ = prove_source(honest)
        self.assertEqual(statuses(good_results), ["holds"])

    def test_remove_parent_invalidates_fields_holding_owned_children(self):
        broken = (
            "Use the page library.\n"
            "A widget is a kind of panel.\n"
            "A holder has a target (button, if any).\n"
            "Inside each widget:\n"
            '  There is a button called Go whose label is "Go".\n'
            "There is a widget called Box.\n"
            "There is a holder called Ref.\n"
            "For each button:\n"
            "  Set Ref's target to the button.\n"
            "If Ref's target is not nothing:\n"
            "  Remove Box.\n"
            "  In every case, Ref's target is not nothing.\n"
        )
        honest = (
            "A ship has a title (text).\n"
            "A badge has a code (text).\n"
            "A holder has a target (badge, if any).\n"
            'There is a ship called Gull whose title is "Gull".\n'
            'There is a badge called Seal whose code is "s".\n'
            "There is a holder called Ref whose target is Seal.\n"
            "Remove Gull.\n"
            "In every case, Ref's target is not nothing.\n"
        )
        bad_results, _, _ = prove_source(broken)
        self.assertNotIn("holds", statuses(bad_results))

        good_results, _, _ = prove_source(honest)
        self.assertEqual(statuses(good_results), ["holds"])

    def test_remove_invalidates_variables_holding_removed_thing(self):
        broken = (
            "A ship has a title (text).\n"
            'There is a ship called Gull whose title is "Gull".\n'
            "Let pick be Gull.\n"
            "For each ship:\n"
            "  Remove the ship.\n"
            'In every case, pick\'s title is "Gull".\n'
        )
        honest = (
            "A ship has a title (text).\n"
            'There is a ship called Gull whose title is "Gull".\n'
            'There is a ship called Tern whose title is "Tern".\n'
            "Let other be Tern.\n"
            "Let limit be 4.\n"
            "Remove Gull.\n"
            'In every case, other\'s title is "Tern" and limit is 4.\n'
        )
        bad_results, _, _ = prove_source(broken)
        self.assertNotIn("holds", statuses(bad_results))

        good_results, _, _ = prove_source(honest)
        self.assertEqual(statuses(good_results), ["holds"])

    def test_component_whenever_reactions_are_verified(self):
        template = (
            "Use the page library.\n"
            "A crate has a count (number).\n"
            "A crate's count is never less than 0.\n"
            "There is a crate called Chest whose count is 5.\n"
            "A widget is a kind of panel.\n"
            "Inside each widget:\n"
            '  There is a button called Fire whose label is "Fire".\n'
            "  Whenever Fire is pressed:\n"
            "    {action}\n"
            "There is a widget called Panel1.\n"
        )
        bad_results, bad_rules, _ = prove_source(template.format(action="Subtract 10 from Chest's count."))
        self.assertNotIn("A crate's count is never less than 0.", bad_rules)
        self.assertIn("fails", statuses(bad_results))

        good_results, good_rules, _ = prove_source(template.format(action="Add 1 to Chest's count."))
        self.assertIn("A crate's count is never less than 0.", good_rules)
        self.assertNotIn("fails", statuses(good_results))
        self.assertNotIn("unknown", statuses(good_results))

    def test_refusing_policy_inside_row_lookup_or_read_as_stays_cant_tell(self):
        row_template = (
            "A cargo is one of fish or coal.\n"
            "A crate has a count (number).\n"
            "There is a crate called Chest whose count is {start}.\n"
            "Policy for the pick (cargo) of a crate:\n"
            '  Refuse when the crate\'s count is less than 10 because "Too low.".\n'
            "  Normally, the answer is fish.\n"
            "The fees give a pay (money) for a cargo (cargo):\n"
            "  fish gives $80.\n"
            "  coal gives $20.\n"
            "In every case, ((the fees for (the pick of Chest))'s pay or else $0) is at least $0.\n"
        )
        read_template = (
            "A count is a whole number that is never less than 0.\n"
            "A crate has a total (number).\n"
            "There is a crate called Chest whose total is {start}.\n"
            "Policy for the allowance (number) of a crate:\n"
            '  Refuse when the crate\'s total is less than 10 because "Too low.".\n'
            "  Normally, the answer is 5.\n"
            "In every case, ((the allowance of Chest) as a count or else 1) is at least 0.\n"
        )
        for template in (row_template, read_template):
            bad_results, _, _ = prove_source(template.format(start=5))
            self.assertEqual(statuses(bad_results), ["unknown"])

            good_results, _, _ = prove_source(template.format(start=15))
            self.assertEqual(statuses(good_results), ["holds"])

    def test_a_guarded_case_checks_its_moves_with_its_whole_condition(self):
        program = (
            "A stage is one of closed, composing or waiting.\n"
            "A stage begins as closed.\n"
            "A stage may move from closed to composing.\n"
            "A stage may move from composing to waiting.\n"
            "A discussion has a phase (stage), a ratio (number), a share (number) and a size (number).\n"
            "A discussion starts with a phase of closed, a ratio of 0, a share of 0 and a size of 0.\n"
            "There is a discussion called Talk.\n"
            "To heed a discussion:\n"
            "  Depending on the discussion's phase:\n"
            "    For {phase}, when {guard}:\n"
            "      Set the discussion's phase to composing.\n"
            "    Otherwise:\n"
            "      Set the discussion's ratio to 1.\n"
        )
        plain = "the discussion's ratio is more than 0"
        unclear = "the discussion's ratio * the discussion's share is more than the discussion's size * the discussion's ratio"
        for guard in (plain, unclear):
            with self.subTest(guard=guard):
                compile_source(program.format(phase="closed", guard=guard))
                with self.assertRaises(EnglishError):
                    compile_source(program.format(phase="waiting", guard=guard))


if __name__ == "__main__":
    unittest.main()
