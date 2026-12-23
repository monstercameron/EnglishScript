from pathlib import Path
import unittest

from englishscript import EnglishError, compile_source, prove_source

REPO = Path(__file__).resolve().parents[1]


def statuses(results):
    return [result.status for result in results]


def run_output(source):
    lines = []
    compile_source(source).run(out=lines.append)
    return lines


class ProofsInBigAppsTests(unittest.TestCase):
    def test_web_harbour_proves_its_rules_with_no_cant_tell(self):
        source = (REPO / "examples" / "web_harbour.english").read_text(encoding="utf-8")
        results, rules, _ = prove_source(source)
        self.assertNotIn("unknown", statuses(results))
        self.assertNotIn("fails", statuses(results))
        self.assertTrue(all(result.status == "holds" for result in results))
        self.assertIn("A port's purse may never decrease.", rules)
        self.assertIn("A port's hour may never decrease.", rules)

    def test_look_ahead_option_checks_verb_precondition(self):
        setup = (
            "A tank has a fuel (number).\n"
            "There is a tank called Main whose fuel is 0.\n"
            "To burn:\n"
            "  This verb works only when Main's fuel is at least 10.\n"
            "  Subtract 10 from Main's fuel.\n"
            "Look 2 steps ahead, giving the first move (text, if any) and the outcome (number, if any):\n"
        )
        tail = "  Score by Main's fuel.\n  Search at most 20 states.\n"
        broken = setup + '  Option "burn":\n    Burn.\n' + tail
        guarded = setup + '  Option "burn":\n    If Main\'s fuel is at least 10:\n      Burn.\n' + tail

        bad_results, _, _ = prove_source(broken)
        bad_fails = [result for result in bad_results if result.status == "fails"]
        self.assertTrue(bad_fails)
        self.assertTrue(any(result.counterexample for result in bad_fails))
        with self.assertRaises(EnglishError):
            compile_source(broken)

        good_results, _, _ = prove_source(guarded)
        self.assertNotIn("fails", statuses(good_results))
        self.assertNotIn("unknown", statuses(good_results))
        compile_source(guarded)

    def test_imagine_calling_a_verb_leaves_other_rules_proved(self):
        source = (
            "A port has a purse (money).\n"
            "A port's purse may never decrease.\n"
            "There is a port called Haven whose purse is $10.\n"
            "To earn:\n"
            "  Add $5 to Haven's purse.\n"
            "Imagine preview (money):\n"
            "  Earn.\n"
            "  The answer is Haven's purse.\n"
            "Say preview.\n"
        )
        results, rules, _ = prove_source(source)
        self.assertNotIn("fails", statuses(results))
        self.assertNotIn("unknown", statuses(results))
        self.assertIn("A port's purse may never decrease.", rules)

    def test_loops_that_wait_or_make_things_keep_local_variables(self):
        waiting = (
            "A crate has a count (number).\n"
            "There is a crate called Chest whose count is 0.\n"
            "To watch:\n"
            "  Let limit be 4.\n"
            "  Every 0.01 seconds until Chest's count is 1:\n"
            "    Add 0 to Chest's count.\n"
            "  In every case, limit is 4.\n"
            "Meanwhile:\n"
            "  Set Chest's count to 1.\n"
            "Watch.\n"
        )
        making = (
            "A ship has a weight (number).\n"
            "To spawn:\n"
            "  Let limit be 4.\n"
            "  Repeat 2 times:\n"
            "    There is a new ship whose weight is 5.\n"
            "  In every case, limit is 4.\n"
            "Spawn.\n"
        )
        for label, source in (("waiting", waiting), ("making", making)):
            with self.subTest(label):
                results, _, _ = prove_source(source)
                self.assertEqual(statuses(results), ["holds"])

    def test_program_pressing_button_invalidates_rule_broken_by_reaction(self):
        source = (
            "Use the page library.\n"
            "A crate has a count (number).\n"
            "A crate's count is never less than 0.\n"
            "There is a crate called Chest whose count is 5.\n"
            'There is a button called Fire whose label is "Fire".\n'
            "Whenever Fire is pressed:\n"
            "  Subtract 10 from Chest's count.\n"
            "Now Fire is pressed.\n"
            "In every case, Chest's count is 5.\n"
        )
        results, rules, _ = prove_source(source)
        self.assertNotIn("A crate's count is never less than 0.", rules)
        self.assertIn("fails", statuses(results))
        self.assertIn("unknown", statuses(results))

    def test_policy_with_refuse_when_proves_safe_verb_and_finds_break(self):
        header = (
            "A crate has a count (number).\n"
            "A crate's count is never less than 0.\n"
            "There is a crate called Chest whose count is 5.\n"
            "Policy for the withdrawal (number) of an amount (number) from a crate:\n"
        )
        footer = (
            "  Normally, the answer is the amount.\n"
            "To take an amount (number) from a crate:\n"
            "  Let ok be the withdrawal of the amount from the crate.\n"
            "  Subtract ok from the crate's count.\n"
            "Take 3 from Chest.\n"
        )
        safe = header + '  Refuse when the amount is more than the crate\'s count because "Too much.".\n' + footer
        broken = header + '  Refuse when the amount is more than 100 because "Too much.".\n' + footer

        safe_results, safe_rules, _ = prove_source(safe)
        self.assertNotIn("fails", statuses(safe_results))
        self.assertNotIn("unknown", statuses(safe_results))
        self.assertIn("A crate's count is never less than 0.", safe_rules)

        bad_results, bad_rules, _ = prove_source(broken)
        self.assertNotIn("A crate's count is never less than 0.", bad_rules)
        self.assertIn("fails", statuses(bad_results))

    def test_small_fact_table_proves_purse_or_names_negative_row_key(self):
        template = (
            "A cargo is one of fish or coal.\n"
            "A port has a purse (money).\n"
            "A port's purse may never decrease.\n"
            "The fees give a pay (money) for a cargo (cargo):\n"
            "  fish gives $80.\n"
            "  coal gives {coal_pay}.\n"
            "There is a port called Haven whose purse is $0.\n"
            "To clear a cargo (cargo):\n"
            "  Let the tariff be the fees for the cargo.\n"
            "  Add (the tariff's pay or else $0) to Haven's purse.\n"
            "Clear fish.\n"
        )
        safe_results, safe_rules, _ = prove_source(template.format(coal_pay="$20"))
        self.assertNotIn("fails", statuses(safe_results))
        self.assertNotIn("unknown", statuses(safe_results))
        self.assertIn("A port's purse may never decrease.", safe_rules)

        bad_results, bad_rules, _ = prove_source(template.format(coal_pay="-$20"))
        self.assertNotIn("A port's purse may never decrease.", bad_rules)
        bad_fails = [result for result in bad_results if result.status == "fails"]
        self.assertTrue(bad_fails)
        self.assertTrue(
            any("coal" in result.message or "coal" in str(result.counterexample) for result in bad_fails)
        )

    def test_read_as_count_or_else(self):
        source = (
            "A count is a whole number that is never less than 0.\n"
            "Let frac be 3.5 as a count or else 1.\n"
            "Let whole be 4 as a count or else 1.\n"
            "Let neg be (-2) as a count or else 1.\n"
            "In every case, frac is 1 and whole is 4 and neg is 1.\n"
            'Say "{frac} {whole} {neg}".\n'
        )
        results, _, _ = prove_source(source)
        self.assertEqual(statuses(results), ["holds"])
        self.assertEqual(run_output(source), ["1 4 1"])

    def test_text_length_value_type(self):
        header = "A tag is a text whose length is between 1 and 24.\n"
        self.assertEqual(run_output(header + 'Let label (tag) be "harbour".\nSay label.\n'), ["harbour"])
        with self.assertRaises(EnglishError):
            compile_source(header + 'Let blank (tag) be "".\n')
        with self.assertRaises(EnglishError):
            compile_source(header + 'Let long (tag) be "abcdefghijklmnopqrstuvwxyz".\n')

    def test_list_mixing_value_type_and_base_type_compiles(self):
        source = (
            "A tag is a text whose length is between 1 and 24.\n"
            "A count is a whole number that is never less than 0.\n"
            'Let label (tag) be "harbour".\n'
            'Let plain (text) be "dock".\n'
            "Let labels be a list of label and plain.\n"
            "Let qty (count) be 3.\n"
            "Let raw (number) be -1.\n"
            "Let nums be a list of qty and raw.\n"
            'Say "{the number of items in labels} {the number of items in nums}".\n'
        )
        self.assertEqual(run_output(source), ["2 2"])

    def test_remove_all_puffs_refused_with_for_each_hint(self):
        source = (
            "A puff has a size (number).\n"
            "There is a puff called Cloud whose size is 1.\n"
            "Remove all puffs.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("For each", caught.exception.hint or "")


if __name__ == "__main__":
    unittest.main()
