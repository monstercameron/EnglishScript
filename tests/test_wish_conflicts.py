import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._wishes import Knob, solve
from englishscript.lexer import EnglishError
from englishscript.solver import LinearConstraint


class WishConflictTests(unittest.TestCase):
    def setUp(self):
        self.knob = Knob('amount', Fraction(0), low=Fraction(0), high=Fraction(10))

    def test_bounded_conflict_is_checked_and_redundant_rule_is_removed(self):
        result = solve([self.knob], [
            LinearConstraint({'amount': 1}, '>=', 8, 'minimum'),
            LinearConstraint({'amount': 1}, '<=', 2, 'maximum'),
            LinearConstraint({'amount': 1}, '<=', 10, 'redundant'),
        ])

        self.assertEqual(result.status, 'infeasible')
        self.assertEqual(result.conflicts, ('minimum', 'maximum'))
        self.assertTrue(result.minimal)

    def test_feasible_bounded_wish_has_no_conflict(self):
        result = solve([self.knob], [
            LinearConstraint({'amount': 1}, '>=', 3, 'minimum'),
            LinearConstraint({'amount': 1}, '<=', 7, 'maximum'),
        ])

        self.assertEqual(result.status, 'optimal')
        self.assertEqual(result.conflicts, ())
        self.assertFalse(result.minimal)

    def test_exhausted_diagnostic_budget_never_claims_minimality(self):
        result = solve([self.knob], [
            LinearConstraint({'amount': 1}, '>=', 8, 'minimum'),
            LinearConstraint({'amount': 1}, '<=', 2, 'maximum'),
            LinearConstraint({'amount': 1}, '<=', 10, 'redundant'),
        ], diagnostic_budget=1)

        self.assertEqual(result.status, 'infeasible')
        self.assertEqual(result.conflicts, ('minimum', 'maximum', 'redundant'))
        self.assertFalse(result.minimal)

    def test_larger_review_needs_an_explicit_budget(self):
        constraints = [
            LinearConstraint({'amount': 1}, '>=', 8, 'minimum'),
            LinearConstraint({'amount': 1}, '<=', 2, 'maximum'),
        ]
        constraints.extend(LinearConstraint({'amount': 1}, '<=', 10, f'redundant {i}')
                           for i in range(40))

        result = solve([self.knob], constraints)

        self.assertEqual(result.status, 'infeasible')
        self.assertFalse(result.minimal)
        self.assertGreater(len(result.conflicts), 2)
        reviewed = solve([self.knob], constraints, diagnostic_budget=len(constraints))
        self.assertTrue(reviewed.minimal)
        self.assertEqual(reviewed.conflicts, ('minimum', 'maximum'))

    def test_real_wish_reports_checked_minimal_source_conditions(self):
        source = ('A count is a whole number between 0 and 10.\n'
                  'Let amount (count) be 0.\n'
                  'Wish for changes:\n'
                  '  Propose planned amount for amount with weight 1.\n'
                  '  Require planned amount is at least 8.\n'
                  '  Require planned amount is at most 2.\n'
                  '  Require planned amount is at most 10.\n')

        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run()

        message = str(caught.exception)
        self.assertIn('planned amount is at least 8', message)
        self.assertIn('planned amount is at most 2', message)
        self.assertNotIn('planned amount is at most 10', message)

    def test_diagnostic_budget_is_a_whole_number(self):
        for budget in (1.5, True, -1):
            with self.subTest(budget=budget), self.assertRaisesRegex(ValueError, 'whole number'):
                solve([self.knob], [], diagnostic_budget=budget)


if __name__ == '__main__':
    unittest.main()
