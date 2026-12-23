import math
import unittest

from englishscript import EnglishError, compile_source
from englishscript._real import RealValue
from englishscript.libraries import calculus


class SymbolicIntegrationAndQuadratureTests(unittest.TestCase):
    def test_expanded_elementary_integrals_match_derivative_and_numerical_area(self):
        cases = (
            "x / 2",
            "1 / x^2",
            "sqrt(x)",
            "1 / sqrt(x)",
            "sin(2*x)",
            "cos(3*x + 1)",
            "exp(-x)",
            "(x + 1)^2",
            "(2*x + 1)^3",
            "(x + 1) * (x + 2)",
            "(x^2 + 1) / x^2",
            "2*x * exp(x^2)",
            "x * cos(x^2)",
            "sin(x) * cos(x)",
            "x / (x^2 + 1)",
            "exp(x) / (exp(x) + 1)",
            "2*x * (x^2 + 1)^3",
            "x * exp(x)",
            "x^2 * exp(x)",
            "x * exp(2*x)",
            "x * sin(x)",
            "x^2 * sin(x)",
            "x * cos(x)",
            "x^2 * cos(3*x + 1)",
            "x * log(x)",
            "x^2 * log(x)",
            "1 / x",
        )
        for expression in cases:
            with self.subTest(expression=expression):
                primitive = calculus.integrate(expression, "x")
                self.assertIsNotNone(primitive.text)
                calculus.parse_expression(primitive.text)
                derivative = calculus.differentiate(primitive.text, "x")
                for point in (0.4, 1.1, 2.3):
                    lhs = calculus.evaluate_expression(derivative.text, {"x": point}).value
                    rhs = calculus.evaluate_expression(expression, {"x": point}).value
                    self.assertAlmostEqual(lhs, rhs, delta=1e-8 * max(1.0, abs(rhs)))
                f_b = calculus.evaluate_expression(primitive.text, {"x": 1.5}).value
                f_a = calculus.evaluate_expression(primitive.text, {"x": 0.5}).value
                numeric = calculus.approximate_integral(expression, "x", 0.5, 1.5, 100).value.value
                self.assertAlmostEqual(f_b - f_a, numeric, delta=1e-5 * max(1.0, abs(numeric)))

    def test_nonelementary_and_unsafe_domain_integrals_return_none(self):
        for expression in ("exp(-x^2)", "sin(x) / x", "exp(x) / x", "sqrt(1 + x^3)",
                           "1 / (x - 1)", "x / (x^2 - 1)", "log(x + 1)", "log(2*x)", "log(-x)"):
            with self.subTest(expression=expression):
                result = calculus.integrate(expression, "x")
                self.assertIsNone(result.text)
                self.assertIsNone(result.quantity_type)

        length = calculus.QuantityType((("length", 1),))
        self.assertIsNone(calculus.integrate("1 / x", "x", {"x": length}).text)

    def test_explicit_numerical_quadrature_is_typed_real_and_checks_domain(self):
        gaussian = calculus.approximate_integral("exp(-(x^2))", "x", 0, 1, 100)
        self.assertIsInstance(gaussian.value, RealValue)
        self.assertEqual(gaussian.method, "Simpson")
        self.assertAlmostEqual(gaussian.value.value, math.erf(1) * math.sqrt(math.pi) / 2, places=8)

        reversed_bounds = calculus.approximate_integral("x^3", "x", 2, 0, 10)
        self.assertAlmostEqual(reversed_bounds.value.value, -4.0, places=10)

        length = calculus.QuantityType((("length", 1),))
        dimensioned = calculus.approximate_integral("x^2", "x", 0, 3, 10, variables={"x": length})
        self.assertEqual(dimensioned.quantity_type, calculus.QuantityType((("length", 3),)))
        self.assertAlmostEqual(dimensioned.value.value, 9.0, places=10)

        with self.assertRaisesRegex(ValueError, "positive whole number"):
            calculus.approximate_integral("x", "x", 0, 1, 0)
        with self.assertRaisesRegex(ValueError, "divide by zero"):
            calculus.approximate_integral("1 / (x - 0.5)", "x", 0, 1, 2)

    def test_englishscript_symbolic_and_explicit_approximate_integral_firewall(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let trig primitive (text, if any) be the symbolic antiderivative of "sin(2*x)" for "x".
Let parts primitive (text, if any) be the symbolic antiderivative of "x * exp(x)" for "x".
Let gaussian primitive (text, if any) be the symbolic antiderivative of "exp(-(x^2))" for "x".
Let area be the approximate definite integral of "exp(-(x^2))" for "x" from 0 to 1 with 100.
If gaussian primitive is nothing:
  Say "{trig primitive} | {parts primitive} | {area}".
'''
        output = []
        world = compile_source(source).run(out=output.append)
        self.assertIsNone(world.globals.vars["gaussian primitive"])
        self.assertIsInstance(world.globals.vars["area"], RealValue)
        self.assertEqual(len(output), 1)
        self.assertTrue(output[0].startswith("-cos(2 * x) / 2 | x * exp(x) - exp(x) | 0.74682413"))

        with self.assertRaisesRegex(EnglishError, "Approximate real numbers.*compare"):
            compile_source('''EnglishScript 1.24.
Use the calculus library.
Let area be the approximate definite integral of "x^2" for "x" from 0 to 1 with 10.
If area is 0.3333333333:
  Say "forbidden exact compare".
''')


if __name__ == "__main__":
    unittest.main()
