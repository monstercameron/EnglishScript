import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._compile_time import EvaluationError, evaluate
from englishscript.lexer import EnglishError
from englishscript.prover import SBin, SConst


class CompileTimeRealTests(unittest.TestCase):
    def test_exact_before_running_arithmetic_still_folds(self):
        program = compile_source('Before running, let total always be 1 / 4.\nSay total.\n')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ['0.25'])

    def test_unfolded_real_arithmetic_still_uses_binary64(self):
        source = '''EnglishScript 1.24.
Let left value (real) be 0.1.
Let right value (real) be 0.2.
Let total (real) be left value plus right value.
Say total.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['0.30000000000000004'])

    def test_real_literal_cannot_fold_before_running(self):
        source = 'EnglishScript 1.24.\nBefore running, let total (real) always be 0.1.\n'
        with self.assertRaisesRegex(EnglishError, 'approximate real value cannot be worked out'):
            compile_source(source)

    def test_real_arithmetic_cannot_fold_before_running(self):
        source = '''EnglishScript 1.24.
Let left value (real) always be 0.1.
Let right value (real) always be 0.2.
Let limit (real) always be 0.3.
Before running, let total (real) always be left value plus right value.
In every case, total is at most limit.
'''
        with self.assertRaisesRegex(EnglishError, 'approximate real value cannot be worked out'):
            compile_source(source)

    def test_real_fixed_alias_cannot_fold_before_running(self):
        source = '''EnglishScript 1.24.
Let first value (real) always be 0.1.
Let second value (real) always be first value.
Before running, let total (real) always be second value.
'''
        with self.assertRaisesRegex(EnglishError, 'approximate real value cannot be worked out'):
            compile_source(source)

    def test_real_workout_cannot_fold_with_exact_argument(self):
        source = '''EnglishScript 1.24.
To work out the real identity (real) of a value (real):
  The answer is value.
Before running, let total (real) always be the real identity of 0.1.
'''
        with self.assertRaisesRegex(EnglishError, 'approximate real value cannot be worked out'):
            compile_source(source)

    def test_evaluator_rejects_real_typed_constant_and_arithmetic_nodes(self):
        with self.assertRaisesRegex(EvaluationError, 'approximate real value'):
            evaluate(SConst(Fraction(1, 10), 'real'))
        expression = SBin('+', SConst(Fraction(1, 10), 'real'),
                           SConst(Fraction(1, 5), 'real'), 'real')
        with self.assertRaisesRegex(EvaluationError, 'approximate real value'):
            evaluate(expression)


if __name__ == '__main__':
    unittest.main()
