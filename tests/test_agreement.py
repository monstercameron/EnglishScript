from fractions import Fraction
import unittest

from englishscript import EnglishError, compile_source, lint


BALANCED = '''Find agreement for delivery day from 1 through 14:
  Alice wants the delivery day to be at least 3.
  Bob wants the delivery day to be at most 12.
  Alice prefers the smallest delivery day.
  Bob prefers the largest delivery day.
  Call the result chosen day.
  Call the conflicts objections.
Say chosen day.
If the chosen day is at least 1:
  Say chosen day.
Say the number of items in objections.
'''


class AgreementTests(unittest.TestCase):
    def test_public_entry_balances_normalized_preferences_exactly(self):
        program = compile_source(BALANCED)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["7", "7", "0"])

    def test_fairness_modes_are_explicit_exact_and_deterministic(self):
        balanced_tie = '''Find agreement for score from 1 through 3:
  Ann wants the score to be at least 1.
  Bob wants the score to be at least 1.
  Ann prefers the smallest score.
  Ann prefers the largest score.
  Bob prefers the largest score.
  Balance everyone’s preferences.
  Call the result chosen.
Say chosen.
'''
        most = balanced_tie.replace("Balance everyone’s preferences.", "Satisfy the most preferences.")
        priority = balanced_tie.replace(
            "Balance everyone’s preferences.", "Give priority to Ann, then Bob.")
        for source in (balanced_tie, most, priority):
            output = []
            compile_source(source).run(output.append)
            self.assertEqual(output, ["3"])
        priority_over_balance = '''Find agreement for day from 1 through 3:
  Alice wants the day to be at least 1.
  Bob wants the day to be at most 3.
  Alice prefers the smallest day.
  Bob prefers the largest day.
  Give priority to Alice, then Bob.
  Call the result chosen.
Say chosen.
'''
        output = []
        compile_source(priority_over_balance).run(output.append)
        self.assertEqual(output, ["1"])
        priority_case = priority_over_balance.replace("then Bob", "THEN Bob")
        output = []
        compile_source(priority_case).run(output.append)
        self.assertEqual(output, ["1"])

    def test_unreachable_soft_bounds_are_not_counted_as_satisfied(self):
        source = '''Find agreement for day from 1 through 3:
  Ann wants the day to be at most 3.
  Ann prefers the day to be at least 9.
  Ann prefers the day to be at least 8.
  Bob prefers the day to be exactly 2.
  Satisfy the most preferences.
  Call the result chosen.
Say chosen.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["2"])
        balanced = source.replace("Satisfy the most preferences.", "Balance everyone’s preferences.")
        output = []
        compile_source(balanced).run(output.append)
        self.assertEqual(output, ["2"])

    def test_hard_only_participants_do_not_enter_soft_fairness_scores(self):
        source = '''Find agreement for seats from 1 through 5:
  Alice wants the seats to be at least 2.
  Bob wants the seats to be at least 4.
  Alice prefers the smallest seats.
  Call the result chosen.
Say chosen.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["4"])

    def test_single_feasible_value_with_unreachable_soft_bound_is_exact(self):
        source = '''Find agreement for day from 1 through 1:
  Alice wants the day to be exactly 1.
  Alice prefers the day to be at least 2.
  Call the result chosen.
Say chosen.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["1"])

    def test_lexer_handles_case_comments_and_flexible_block_indentation(self):
        source = '''fInD agreement for delivery day from 1 through 14: # query
    Alice wants the delivery day to be at least 3. # hard
    Bob wants the delivery day to be at most 12.
    Alice prefers the smallest delivery day.
    Bob prefers the largest delivery day.
    Call the result chosen.
Say chosen.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["7"])

    def test_ordinary_let_and_workout_names_are_not_overridden(self):
        source = '''Let existing be 19.
Find agreement for day from 1 through 2:
  Alice wants the day to be at least 1.
  Alice prefers the smallest day.
  Call the result selected.
Say existing.
Say selected.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["19", "1"])

    def test_hard_conflict_returns_inclusion_minimal_attributed_core(self):
        source = '''Find agreement for price from 1 through 100:
  Alice wants the price to be at least 80.
  Alice wants the price to be at most 90.
  Bob wants the price to be at most 30.
  Alice prefers the smallest price.
  Bob prefers the largest price.
  Call the result chosen price.
  Call the conflicts objections.
If chosen price is nothing:
  Say "No agreement".
Say the number of items in objections.
For each objection in objections:
  Say objection.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, [
            "No agreement", "2",
            "Line 2 — Alice wants the price to be at least 80.",
            "Line 4 — Bob wants the price to be at most 30.",
        ])

    def test_no_soft_preferences_and_out_of_range_specs_fail_closed(self):
        without_preferences = BALANCED.replace("  Alice prefers the smallest delivery day.\n", "")
        without_preferences = without_preferences.replace("  Bob prefers the largest delivery day.\n", "")
        output = []
        compile_source(without_preferences).run(output.append)
        self.assertEqual(output, ["3", "3", "0"])
        out_of_range = BALANCED.replace("from 1 through 14", "from 1 through 257")
        with self.assertRaisesRegex(EnglishError, "1 to 256"):
            compile_source(out_of_range)
        too_many_participants = "Find agreement for day from 1 through 7:\n" + "".join(
            f"  Participant{index} wants the day to be at least 1.\n"
            f"  Participant{index} prefers the smallest day.\n"
            for index in range(9))
        with self.assertRaisesRegex(EnglishError, "at most 8 participants"):
            compile_source(too_many_participants)

    def test_empty_mismatched_and_ambiguous_agreements_refuse(self):
        no_wants = BALANCED.replace("  Alice wants the delivery day to be at least 3.\n", "")
        no_wants = no_wants.replace("  Bob wants the delivery day to be at most 12.\n", "")
        with self.assertRaisesRegex(EnglishError, "needs at least one hard want"):
            compile_source(no_wants)
        mismatch = BALANCED.replace("the delivery day to be at least 3", "the price to be at least 3")
        with self.assertRaisesRegex(EnglishError, "must name the decision") as caught:
            compile_source(mismatch)
        self.assertEqual(caught.exception.line.number, 2)
        self.assertIn("line 2", caught.exception.render("agreement.english"))
        with self.assertRaisesRegex(EnglishError, "More than one agreement"):
            compile_source(BALANCED + BALANCED)

    def test_one_call_is_enough_but_duplicate_calls_and_missing_calls_refuse(self):
        value_only = BALANCED.replace("  Call the conflicts objections.\n", "")
        value_only = value_only.replace("Say the number of items in objections.\n", "")
        output = []
        compile_source(value_only).run(output.append)
        self.assertEqual(output, ["7", "7"])
        conflict_only = BALANCED.replace("  Call the result chosen day.\n", "")
        conflict_only = conflict_only.replace("If the chosen day is at least 1:\n  Say chosen day.\n", "")
        conflict_only = conflict_only.replace("Say chosen day.\n", "")
        conflict_output = []
        compile_source(conflict_only).run(conflict_output.append)
        self.assertEqual(conflict_output, ["0"])
        duplicate = BALANCED.replace("  Call the conflicts objections.\n",
                                     "  Call the conflicts objections.\n  Call the conflicts more objections.\n")
        with self.assertRaisesRegex(EnglishError, "only once"):
            compile_source(duplicate)
        missing = BALANCED.replace("  Call the conflicts objections.\n", "")
        missing = missing.replace("  Call the result chosen day.\n", "")
        with self.assertRaisesRegex(EnglishError, "needs at least one Call"):
            compile_source(missing)

    def test_no_agreement_declaration_leaves_binding_text_for_the_normal_compiler(self):
        source = "Let chosen be 7.\n"
        from englishscript._agreement import extract_agreements
        self.assertEqual(extract_agreements(source), (source, ()))

    def test_linter_reports_the_exact_bad_clause_line(self):
        source = BALANCED.replace("the delivery day to be at least 3", "the price to be at least 3")
        problems = lint(source)
        self.assertTrue(problems)
        self.assertEqual(problems[0].line, 2)
        self.assertIn("must name the decision", problems[0].message)

    def test_quoted_source_is_refused_before_it_can_become_a_text_literal(self):
        source = BALANCED.replace(
            "Alice wants the delivery day to be at least 3.",
            'Alice wants the delivery day to be at least 3. " and Say "injected".',
        )
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_non_agreement_source_is_left_untouched(self):
        source = 'Say "Find agreement for plans from 1 through 5:".\n'
        program = compile_source(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["Find agreement for plans from 1 through 5:"])

    def test_existing_find_search_still_executes(self):
        source = '''Find a quantity (whole number between 1 and 5) where:
  The quantity is 3.
Say the quantity.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["3"])


class RunTimeAgreementTests(unittest.TestCase):
    WORLD = """EnglishScript 1.41.
A buyer has a budget (money).
There is a buyer called Alice whose budget is $1,000.
Let the floor be $800.
"""
    DEAL = """Find agreement for price from $700 through $1,200 in steps of $10 and delivery day from 1 through 14:
  Alice wants the price to be at most Alice's budget.
  Bob wants the price to be at least the floor.
  Alice prefers the smallest delivery day.
  Bob prefers the largest delivery day.
  Give priority to Alice, then Bob.
  Call the result agreed price for price.
  Call the result agreed day for delivery day.
  Call the conflicts objections.
"""
    REPORT = """If the agreed price is nothing:
  For each objection in the objections:
    Say the objection.
Otherwise:
  Say the agreed price.
If the agreed day is not nothing:
  Say the agreed day.
"""

    def said(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message):
            self.said(source)

    def test_amounts_come_from_the_world_and_can_be_money(self):
        self.assertEqual(self.said(self.WORLD + self.DEAL + self.REPORT), ["$800", "1"])

    def test_a_conflict_names_each_requirement(self):
        source = self.WORLD + "Set Alice's budget to $700.\n" + self.DEAL + self.REPORT
        self.assertEqual(self.said(source), [
            "Line 7 — Alice wants the price to be at most Alice's budget.",
            "Line 8 — Bob wants the price to be at least the floor.",
        ])

    def test_an_agreement_inside_a_verb_is_worked_out_each_time(self):
        body = "".join(f"  {line}\n" for line in (self.DEAL + self.REPORT).splitlines())
        source = self.WORLD + "To settle:\n" + body + "Settle.\nSet the floor to $900.\nSettle.\n"
        self.assertEqual(self.said(source), ["$800", "1", "$900", "1"])

    def test_mistakes_are_explained(self):
        for old, new, message in (
            ("at most Alice's budget", "at most 5", "needs money"),
            ("Bob wants the price", "Bob wants the prize", "must name one of the decisions"),
            ("in steps of $10", "in steps of $1", "1 to 256 values"),
            ("wants the price to be at least", "wants the price plus the delivery day to be at least", "different sorts"),
        ):
            with self.subTest(new=new):
                self.refused(self.WORLD + self.DEAL.replace(old, new) + self.REPORT, message)

    def test_a_private_amount_keeps_the_result_private(self):
        source = self.WORLD.replace("a budget (money)", "a private budget (money)") + self.DEAL
        self.refused(source + 'Fail because "{agreed price}".\n', "private")


if __name__ == "__main__":
    unittest.main()
