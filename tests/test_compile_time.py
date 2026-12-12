import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._compile_time import EvaluationError, evaluate
from englishscript.lexer import EnglishError
from englishscript.prover import SBin, SConst


class CompileTimeTests(unittest.TestCase):
    def test_arithmetic_and_limits(self):
        expression = SBin('/', SConst(Fraction(5), 'number'), SConst(Fraction(2), 'number'), 'number')
        self.assertEqual(evaluate(expression), Fraction(5, 2))
        with self.assertRaises(EvaluationError):
            evaluate(expression, limit=1)

    def test_public_constant_is_evaluated_at_compile_time(self):
        program = compile_source('Before running, let the tax always be 20 / 4.\nSay the tax.\n')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ['5'])

    def test_errors_are_compile_time(self):
        for source in ('Before running, let x always be 1 / 0.',
                       'Before running, let x be 1.',
                       'Let x be 1.\nBefore running, let y always be x.'):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_earlier_constant(self):
        program = compile_source('Before running, let x always be 3.\nBefore running, let y always be x * 4.\nSay y.')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ['12'])

    def test_pure_worked_out_call(self):
        source = ('To work out the double (number) of a n (number):\n'
                  '  The answer is n * 2.\n'
                  'Before running, let x always be the double of 2.\n')
        program = compile_source(source + 'Say x.')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ['4'])

    def test_worked_out_branches(self):
        source = ('To work out the maximum (number) of a n (number):\n'
                  '  If the n is more than 3:\n'
                  '    The answer is the n.\n'
                  '  Otherwise:\n'
                  '    The answer is 3.\n'
                  'Before running, let x always be the maximum of 2.\nSay x.')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['3'])

    def test_external_value_is_not_executed(self):
        source = 'Use the page library.\nBefore running, let x always be the current route.'
        with self.assertRaisesRegex(EnglishError, 'cannot be evaluated before running'):
            compile_source(source)

    def test_contracts_are_not_bypassed(self):
        source = ('To work out the double (number) of a n (number):\n'
                  '  This value works only when the n is more than 0.\n'
                  '  The answer is the n * 2.\n'
                  'Before running, let x always be the double of 1.')
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_before_running_requires_top_level_always(self):
        for source in ('Before running, let x be 2.',
                       'To shine:\n  Before running, let x always be 2.\n'):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_refinement_is_checked_during_compilation(self):
        source = ('A rating is a whole number between 1 and 5.\n'
                  'Before running, let x (rating) always be 4 + 4.\n')
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == '__main__':
    unittest.main()
