import unittest

from englishscript import EnglishError, compile_source


class JointNegotiationsTests(unittest.TestCase):
    def test_two_bounded_decisions_share_hard_constraints_and_preference_search(self):
        source = '''Find agreement for price from 1 through 8 and day from 1 through 6:
  Alice wants the price to be at least 3.
  Bob wants the day to be at least 2.
  Alice wants the price plus the day to be at most 7.
  Bob wants the price plus the day to be at least 6.
  Alice prefers the smallest price.
  Bob prefers the largest day.
  Call the result chosen price for price.
  Call the result chosen day for day.
  Call the conflicts objections.
Say chosen price.
Say chosen day.
Say the number of items in objections.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["3", "4", "0"])

    def test_equal_scores_break_ties_by_decision_declaration_order(self):
        source = """Find agreement for price from 1 through 4 and day from 1 through 4:
  Alice wants the price plus the day to be exactly 5.
  Call the result chosen price for price.
  Call the result chosen day for day.
Say chosen price.
Say chosen day.
"""
        for _ in range(2):
            output = []
            compile_source(source).run(output.append)
            self.assertEqual(output, ["1", "4"])

    def test_two_variable_infeasibility_returns_deterministic_minimal_core(self):
        source = '''Find agreement for price from 1 through 5 and day from 1 through 5:
  Alice wants the price to be at least 4.
  Bob wants the day to be at least 4.
  Alice wants the price plus the day to be at most 6.
  Bob prefers the largest day.
  Call the result chosen price for price.
  Call the result chosen day for day.
  Call the conflicts objections.
Say chosen price.
Say chosen day.
For each objection in objections:
  Say objection.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["nothing", "nothing",
                                  "Line 2 — Alice wants the price to be at least 4.",
                                  "Line 3 — Bob wants the day to be at least 4.",
                                  "Line 4 — Alice wants the price plus the day to be at most 6."])

    def test_coupled_domain_and_result_calls_fail_closed(self):
        too_large = '''Find agreement for price from 1 through 257 and day from 1 through 2:
  Alice wants the price to be at least 1.
  Call the conflicts objections.
'''
        with self.assertRaisesRegex(EnglishError, "1 to 256"):
            compile_source(too_large)
        missing_result = '''Find agreement for price from 1 through 2 and day from 1 through 2:
  Alice wants the price plus the day to be at most 3.
  Call the result chosen price for price.
'''
        with self.assertRaisesRegex(EnglishError, "each decision"):
            compile_source(missing_result)
        unknown = missing_result.replace("for price.", "for quantity.")
        with self.assertRaisesRegex(EnglishError, "must name one of the decisions"):
            compile_source(unknown)


if __name__ == "__main__":
    unittest.main()
