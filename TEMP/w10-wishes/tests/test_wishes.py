import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import compile_source, prove_source
from englishscript._wishes import Knob, solve
from englishscript.lexer import EnglishError
from englishscript.solver import LinearConstraint, SolveResult


class WishSolverTests(unittest.TestCase):
    def test_weighted_minimum_without_mutation(self):
        knobs = [Knob('north', Fraction(2), weight=Fraction(3)), Knob('south', Fraction(2), weight=Fraction(1))]
        repair = solve(knobs, [LinearConstraint({'north': 1, 'south': 1}, '>=', 10)])
        self.assertEqual(repair.status, 'optimal')
        self.assertEqual(dict(repair.values), {'north': 2, 'south': 8})
        self.assertEqual(repair.cost, 6)
        self.assertEqual(knobs[1].original, 2)

    def test_exact_integer_and_fractional_repairs(self):
        repair = solve([Knob('units', Fraction(1), whole=True)],
                       [LinearConstraint({'units': 1}, '>=', Fraction(5, 2))])
        self.assertEqual(dict(repair.values)['units'], 3)
        self.assertEqual(repair.cost, 2)
        repair = solve([Knob('amount', Fraction(1, 3))],
                       [LinearConstraint({'amount': 1}, '>=', Fraction(1, 2))])
        self.assertEqual(repair.cost, Fraction(1, 6))

    def test_impossible_constraints_and_units(self):
        repair = solve([Knob('x', Fraction(0), low=Fraction(0), high=Fraction(2))],
                       [LinearConstraint({'x': 1}, '>=', 3)])
        self.assertEqual(repair.status, 'infeasible')
        with self.assertRaises(ValueError):
            solve([Knob('a', 0, unit='USD'), Knob('b', 0, unit='time')], [])
        with self.assertRaises(ValueError):
            solve([Knob('a', 0, weight=0)], [])

    def test_unknown_deletion_check_is_not_treated_as_infeasible(self):
        constraints = [LinearConstraint({'x': 1}, '>=', 2, 'lower'),
                       LinearConstraint({'x': 1}, '<=', 1, 'upper')]
        replies = [SolveResult('infeasible', {}, (), 0), SolveResult('limit', {}, (), 0),
                   SolveResult('feasible', {'x': 2}, (), 0)]
        with patch('englishscript._wishes.solve_lp_mip', side_effect=replies):
            result = solve([Knob('x', Fraction(0))], constraints)
        self.assertEqual(result.conflicts, ('lower', 'upper'))
        self.assertFalse(result.minimal)


class WishSourceTests(unittest.TestCase):
    def output(self, source):
        output = []
        compile_source(source).run(out=output.append)
        return output

    def test_weighted_proposals_leave_original_values_unchanged(self):
        source = ('Let north be 2.\nLet south be 2.\nWish for changes:\n'
                  '  Propose planned north for north with weight 3.\n'
                  '  Propose planned south for south with weight 1.\n'
                  '  Require planned north + planned south is at least 10.\n'
                  '  Require planned north is at most 3.\n'
                  'Say planned north.\nSay planned south.\nSay north.\nSay south.\n')
        self.assertEqual(self.output(source), ['2', '8', '2', '2'])

    def test_negative_and_percent_values(self):
        source = ('Let temperature be -10.\nWish for changes:\n'
                  '  Propose forecast for temperature with weight 1.\n'
                  '  Require forecast is at least -4.\n'
                  'Say forecast.\nSay temperature.\n'
                  'Let ratio be 10%.\nWish for changes:\n'
                  '  Propose target ratio for ratio with weight 1.\n'
                  '  Require target ratio is at least 50%.\n'
                  'Say target ratio.\nSay ratio.\n')
        self.assertEqual(self.output(source), ['-4', '-10', '50%', '10%'])

    def test_nonlinear_and_open_conditions_are_refused(self):
        base = ('Let x be 2.\nLet y be 2.\nWish for changes:\n'
                '  Propose proposed x for x with weight 1.\n'
                '  Propose proposed y for y with weight 1.\n')
        for condition in ('proposed x * proposed y is at least 5',
                          'proposed x / proposed y is at least 5',
                          'proposed x is more than 5'):
            with self.subTest(condition=condition), self.assertRaises(EnglishError):
                compile_source(base + '  Require ' + condition + '.\n')

    def test_impossible_wish_is_recoverable(self):
        source = ('Let x be 2.\nTry:\n  Wish for changes:\n'
                  '    Propose proposal for x with weight 1.\n'
                  '    Require proposal is at least 5.\n'
                  '    Require proposal is at most 1.\n'
                  'If that fails:\n  Say "impossible".\nSay x.\n')
        self.assertEqual(self.output(source), ['impossible', '2'])

    def test_duplicate_labels_and_refinements_are_refused(self):
        duplicate = ('Let x be 1.\nLet y be 2.\nWish for changes:\n'
                     '  Propose proposal for x with weight 1.\n'
                     '  Propose proposal for y with weight 1.\n'
                     '  Require proposal is at least 2.\n')
        refined = ('A count is a number between 0 and 10.\nLet x (count) be 2.\n'
                   'Wish for changes:\n  Propose proposal for x with weight 1.\n'
                   '  Require proposal is at least 3.\n')
        optional = ('Let x (number, if any) be nothing.\nWish for changes:\n'
                    '  Propose proposal for x with weight 1.\n  Require proposal is at least 3.\n')
        for source in (duplicate, refined, optional):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_whole_number_refinement_honors_integral_bounds(self):
        source = ('A count is a whole number between -5 and 10.\nLet x (count) be -2.\n'
                  'Wish for changes:\n  Propose proposal for x with weight 1.\n'
                  '  Require proposal is at least 2.5.\nSay proposal.\nSay x.\n')
        self.assertEqual(self.output(source), ['3', '-2'])

    def test_whole_number_refinement_cannot_exceed_bounds(self):
        source = ('A count is a whole number between 0 and 3.\nLet x (count) be 2.\n'
                  'Try:\n  Wish for changes:\n'
                  '    Propose proposal for x with weight 1.\n'
                  '    Require proposal is at least 4.\n'
                  'If that fails:\n  Say "impossible".\n')
        self.assertEqual(self.output(source), ['impossible'])

    def test_infeasible_diagnostic_names_minimal_source_conditions(self):
        source = ('Let x be 0.\nWish for changes:\n'
                  '  Propose proposal for x with weight 1.\n'
                  '  Require proposal is at least 5.\n'
                  '  Require proposal is at most 1.\n'
                  '  Require proposal is at most 100.\n')
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run()
        self.assertIn('proposal is at least 5', str(caught.exception))
        self.assertIn('proposal is at most 1', str(caught.exception))
        self.assertNotIn('proposal is at most 100', str(caught.exception))

    def test_same_variable_cannot_be_proposed_twice(self):
        source = ('Let x be 1.\nWish for changes:\n'
                  '  Propose first for x with weight 1.\n'
                  '  Propose second for x with weight 1.\n'
                  '  Require first is at least 2.\n')
        with self.assertRaisesRegex(EnglishError, 'only once'):
            compile_source(source)

    def test_aliased_property_cannot_be_proposed_twice(self):
        source = ('A tank has a level (number).\n'
                  'There is a tank called Vessel whose level is 2.\n'
                  'Let alias be Vessel.\nWish for changes:\n'
                  '  Propose first for Vessel\'s level with weight 1.\n'
                  '  Propose second for alias\'s level with weight 1.\n'
                  '  Require first is at least 3.\n')
        with self.assertRaisesRegex(EnglishError, 'only once'):
            compile_source(source).run()

    def test_proposal_does_not_change_property(self):
        source = ('A tank has a level (number).\n'
                  'There is a tank called Vessel whose level is 2.\nWish for changes:\n'
                  '  Propose proposed level for Vessel\'s level with weight 1.\n'
                  '  Require proposed level is at least 3.\n'
                  'Say proposed level.\nSay Vessel\'s level.\n')
        self.assertEqual(self.output(source), ['3', '2'])

    def test_private_inputs_taint_the_proposal(self):
        source = ('A patient has a confidential score (number).\n'
                  'There is a patient called Pat whose score is 1.\nWish for changes:\n'
                  '  Propose proposal for Pat\'s score with weight 1.\n'
                  '  Require proposal is at least 3.\n'
                  'Judge "Q" about proposal and let chance (percent) be the chance.\n')
        with self.assertRaisesRegex(EnglishError, 'private'):
            compile_source(source)

    def test_constraints_read_current_world_values(self):
        source = ('Let x be 1.\nLet limit be 3.\nSet limit to 7.\nWish for changes:\n'
                  '  Propose proposal for x with weight 1.\n'
                  '  Require proposal is at least limit.\n'
                  'Say proposal.\nSay x.\n')
        self.assertEqual(self.output(source), ['7', '1'])

    def test_money_keeps_its_unit(self):
        source = ('Let budget be $4.\nWish for changes:\n'
                  '  Propose proposal for budget with weight 1.\n'
                  '  Require proposal is at least $7.\n'
                  'Say proposal.\nSay budget.\n')
        self.assertEqual(self.output(source), ['$7', '$4'])

    def test_unrestricted_percent_values_are_not_clamped(self):
        source = ('Let markup be 150%.\nWish for changes:\n'
                  '  Propose planned markup for markup with weight 1.\n'
                  '  Require planned markup is at least 120%.\n'
                  'Say planned markup.\n'
                  'Let adjustment be -50%.\nWish for changes:\n'
                  '  Propose planned adjustment for adjustment with weight 1.\n'
                  '  Require planned adjustment is at most -80%.\n'
                  'Say planned adjustment.\nSay adjustment.\n')
        self.assertEqual(self.output(source), ['150%', '-80%', '-50%'])

    def test_proof_does_not_assume_proposal_value(self):
        source = ('Let x be 2.\nWish for changes:\n'
                  '  Propose proposal for x with weight 1.\n'
                  '  Require proposal is at least 5.\n'
                  'In every case, proposal is 100.\n')
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertNotEqual(results[-1].status, 'holds')


if __name__ == '__main__':
    unittest.main()
