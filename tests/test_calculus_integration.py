import math
import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import calculus


class SymbolicIntegrationTests(unittest.TestCase):
    def test_polynomial_and_trigonometric_antiderivatives(self):
        self.assertEqual(calculus.integrate("x^2 + 3*x + 4", "x").text,
                         "x ^ 3 / 3 + 3 * x ^ 2 / 2 + 4 * x")
        self.assertEqual(calculus.integrate("x*x", "x").text, "x ^ 3 / 3")
        self.assertEqual(calculus.integrate("sin(x) + cos(x) + exp(x)", "x").text,
                         "-cos(x) + sin(x) + exp(x)")

    def test_integral_dimension_multiplies_by_variable_dimension(self):
        length = calculus.QuantityType((("length", 1),))
        result = calculus.integrate("x^2", "x", {"x": length})
        self.assertEqual(result.quantity_type, calculus.QuantityType((("length", 3),)))

    def test_unsupported_closed_form_is_explicitly_absent(self):
        result = calculus.integrate("log(x + 1)", "x")
        self.assertIsNone(result.text)
        self.assertIsNone(result.quantity_type)

    def test_english_surface_returns_nothing_for_unsupported_integral(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let primitive (text, if any) be the symbolic antiderivative of "log(x + 1)" for "x".
For example, primitive is nothing.
'''
        world = compile_source(source).run(lambda _: None)
        self.assertIsNone(world.globals.vars["primitive"])

    def test_english_surface_returns_exact_polynomial_primitive(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let primitive (text, if any) be the symbolic antiderivative of "x^2 + 3*x" for "x".
For example, primitive is "x ^ 3 / 3 + 3 * x ^ 2 / 2".
'''
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["primitive"], "x ^ 3 / 3 + 3 * x ^ 2 / 2")

    def test_english_surface_exposes_reverse_mode_partial_derivative(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let slope be the approximate partial derivative of "x*y + x^2" for "x" at "x = 2, y = 3".
Let usable (real) be slope + 1.
'''
        world = compile_source(source).run(lambda _: None)
        self.assertAlmostEqual(world.globals.vars["slope"].value, 7)
        self.assertAlmostEqual(world.globals.vars["usable"].value, 8)

    def test_reverse_gradient_reuses_one_reverse_pass_and_preserves_forward_contract(self):
        result = calculus.gradient("x*y + x^2", {"x": 2, "y": 3})
        self.assertEqual(result["x"].value.value, 10)
        self.assertEqual(result["y"].value.value, 10)
        self.assertEqual(result["x"].derivative.value, 7)
        self.assertEqual(result["y"].derivative.value, 2)
        self.assertAlmostEqual(calculus.value_and_derivative("sin(x^2)", "x", 0.5).derivative.value,
                               math.cos(0.25))

    def test_reverse_gradient_has_dimensioned_partials(self):
        length = calculus.QuantityType((("length", 1),))
        time = calculus.QuantityType((("time", 1),))
        result = calculus.gradient("x*t", {"x": 2, "t": 3}, {"x": length, "t": time})
        self.assertEqual(result["x"].derivative_type, time)
        self.assertEqual(result["t"].derivative_type, length)

    def test_invalid_domain_and_incomplete_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "divide by zero"):
            calculus.gradient("1 / (x - 1)", {"x": 1})
        with self.assertRaisesRegex(ValueError, "No value was supplied"):
            calculus.gradient("x + y", {"x": 1})
        with self.assertRaisesRegex(ValueError, "comma-separated"):
            calculus._parse_values("x: 2")

    def test_symbolic_partial_keeps_established_domain_errors(self):
        with self.assertRaisesRegex(EnglishError, "positive value"):
            source = '''EnglishScript 1.24.
Use the calculus library.
Let slope be the approximate partial derivative of "log(x)" for "x" at "x = -1".
'''
            compile_source(source).run(lambda _: None)


if __name__ == "__main__":
    unittest.main()
