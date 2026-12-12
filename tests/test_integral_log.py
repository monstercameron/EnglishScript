import unittest

from englishscript import compile_source
from englishscript.libraries import calculus


class LogarithmIntegralTests(unittest.TestCase):
    def test_logarithm_antiderivative_is_validated_by_symbolic_derivative(self):
        primitive = calculus.integrate("log(x)", "x")
        self.assertEqual(primitive.text, "x * log(x) - x")
        derivative = calculus.differentiate(primitive.text, "x")
        expected = calculus.parse_expression("log(x)")
        self.assertTrue(calculus._integral_derivative_matches(
            derivative.expression, expected.expression, "x"))

    def test_logarithm_primitive_is_available_through_englishscript(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let primitive (text, if any) be the symbolic antiderivative of "log(x)" for "x".
For example, primitive is "x * log(x) - x".
'''
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["primitive"], "x * log(x) - x")

    def test_transformed_logarithms_are_conservatively_unsupported(self):
        for expression in ("log(2*x)", "log(-x)", "log(x + 1)"):
            with self.subTest(expression=expression):
                self.assertIsNone(calculus.integrate(expression, "x").text)

    def test_derivative_mismatch_fails_validation(self):
        derivative = calculus.parse_expression("log(x) + 1")
        integrand = calculus.parse_expression("log(x)")
        self.assertFalse(calculus._integral_derivative_matches(
            derivative.expression, integrand.expression, "x"))


if __name__ == "__main__":
    unittest.main()
