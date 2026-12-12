import math
import unittest

from englishscript import EnglishError, compile_source
from englishscript._real import RealValue
from englishscript.compiler import _MISMATCH, from_library
from englishscript.libraries import calculus


class SymbolicCalculusTests(unittest.TestCase):
    def test_polynomial_derivative_uses_product_and_power_rules(self):
        derivative = calculus.differentiate("x^2 + 3*x", "x")
        self.assertEqual(derivative.text, "2 * x + 3")
        self.assertEqual(derivative.quantity_type, calculus.DIMENSIONLESS)

    def test_chain_rule_composes_nested_functions(self):
        derivative = calculus.differentiate("sin(x^2)", "x")
        result = calculus.value_and_derivative("sin(x^2)", "x", 0.5)
        self.assertEqual(derivative.quantity_type, calculus.DIMENSIONLESS)
        self.assertAlmostEqual(result.derivative.value, math.cos(0.25))

    def test_quotient_rule_and_forward_ad_agree(self):
        result = calculus.value_and_derivative("(x^2 + 1) / x", "x", 2)
        self.assertAlmostEqual(result.value.value, 2.5)
        self.assertAlmostEqual(result.derivative.value, 0.75)

    def test_gradient_handles_multiple_variables(self):
        result = calculus.gradient("x*y + x^2", {"x": 2, "y": 3})
        self.assertAlmostEqual(result["x"].value.value, 10)
        self.assertAlmostEqual(result["x"].derivative.value, 7)
        self.assertAlmostEqual(result["y"].derivative.value, 2)

    def test_variable_exponent_has_chain_rule(self):
        result = calculus.gradient("x^y", {"x": 2, "y": 3})
        self.assertAlmostEqual(result["x"].derivative.value, 12)
        self.assertAlmostEqual(result["y"].derivative.value, 8 * math.log(2))

    def test_fractional_power_derivative_round_trips_unambiguously(self):
        derivative = calculus.differentiate("x^0.5", "x")
        self.assertEqual(derivative.text, "0.5 * x ^ (-0.5)")
        reparsed = calculus.parse_expression(derivative.text)
        self.assertEqual(reparsed.quantity_type, calculus.DIMENSIONLESS)
        result = calculus.value_and_derivative("x^0.5", "x", 4)
        self.assertAlmostEqual(result.derivative.value, 0.25)

    def test_power_rules_handle_zero_exponent_value_and_negative_base(self):
        exponential = calculus.value_and_derivative("2^x", "x", 0)
        self.assertAlmostEqual(exponential.value.value, 1)
        self.assertAlmostEqual(exponential.derivative.value, math.log(2))
        negative_base = calculus.value_and_derivative("(-x)^3", "x", 2)
        self.assertAlmostEqual(negative_base.value.value, -8)
        self.assertAlmostEqual(negative_base.derivative.value, -12)
        derivative_text = calculus.differentiate("(-x)^3", "x").text
        self.assertEqual(calculus.format_expression(calculus.parse_expression(derivative_text).expression), derivative_text)

    def test_variable_dependent_exponent_on_negative_base_is_rejected_even_at_zero_tangent(self):
        with self.assertRaisesRegex(ValueError, "varying or non-whole power"):
            calculus.value_and_derivative("(-2)^(x*x)", "x", 0)

    def test_derivative_printer_round_trips_a_matrix_of_rules(self):
        examples = (
            ("x^2 + 3*x", 2, 7),
            ("sin(x^2)", 0.5, math.cos(0.25)),
            ("(x^2 + 1) / x", 2, 0.75),
            ("x^0.5", 4, 0.25),
            ("(-x)^3", 2, -12),
            ("2^x", 0, math.log(2)),
        )
        for expression, point, expected in examples:
            with self.subTest(expression=expression):
                derivative = calculus.differentiate(expression, "x")
                parsed = calculus.parse_expression(derivative.text)
                self.assertEqual(calculus.format_expression(parsed.expression), derivative.text)
                result = calculus.value_and_derivative(expression, "x", point)
                self.assertAlmostEqual(result.derivative.value, expected)


class DimensionChecks(unittest.TestCase):
    def setUp(self):
        self.length = calculus.QuantityType((("length", 1),))
        self.time = calculus.QuantityType((("time", 1),))

    def test_derivative_has_output_dimension_divided_by_input_dimension(self):
        result = calculus.differentiate("x^2", "x", {"x": self.length})
        self.assertEqual(result.source_type.dimensions, (("length", 2),))
        self.assertEqual(result.quantity_type, self.length)

    def test_addition_of_different_dimensions_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Cannot add quantities"):
            calculus.parse_expression("x + t", {"x": self.length, "t": self.time})

    def test_trigonometry_requires_dimensionless_input(self):
        with self.assertRaisesRegex(ValueError, "dimensionless argument"):
            calculus.parse_expression("sin(x)", {"x": self.length})

    def test_square_root_halves_even_dimension_powers(self):
        result = calculus.parse_expression("sqrt(x^2)", {"x": self.length})
        self.assertEqual(result.quantity_type, self.length)

    def test_slope_dimensions_are_derived_not_guessed(self):
        result = calculus.value_and_derivative("x^2", "x", 2, {"x": self.length})
        self.assertEqual(result.derivative_type, self.length)


class ParserAndDomainChecks(unittest.TestCase):
    def test_parser_does_not_evaluate_python(self):
        with self.assertRaisesRegex(ValueError, "Unsupported expression syntax"):
            calculus.parse_expression("__import__('os')")

    def test_unknown_function_is_not_silently_treated_as_variable_call(self):
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            calculus.parse_expression("system(1)")

    def test_division_by_zero_is_rejected_in_ad(self):
        with self.assertRaisesRegex(ValueError, "divide by zero"):
            calculus.value_and_derivative("1 / (x - 1)", "x", 1)

    def test_square_root_composition_at_zero_is_rejected_conservatively(self):
        with self.assertRaisesRegex(ValueError, "singular at zero"):
            calculus.value_and_derivative("sqrt(x*x)", "x", 0)

    def test_zero_exponent_has_zero_derivative_without_division(self):
        result = calculus.value_and_derivative("x^0", "x", 0)
        self.assertEqual(result.value.value, 1)
        self.assertEqual(result.derivative.value, 0)

    def test_negative_base_fractional_power_is_rejected_as_nonreal(self):
        with self.assertRaisesRegex(ValueError, "not real-valued"):
            calculus.value_and_derivative("x^0.5", "x", -4)

    def test_expression_limits_bound_tokens_nesting_literals_and_exponents(self):
        with self.assertRaisesRegex(ValueError, "numeric literal"):
            calculus.parse_expression("9" * 65)
        with self.assertRaisesRegex(ValueError, "tokens"):
            calculus.parse_expression("x + " * 65 + "x")
        with self.assertRaisesRegex(ValueError, "nesting"):
            calculus.parse_expression("(" * 49 + "x" + ")" * 49)
        with self.assertRaisesRegex(ValueError, "exponent"):
            calculus.parse_expression("x^257")

    def test_nested_constant_powers_are_rejected_before_large_integer_growth(self):
        with self.assertRaisesRegex(ValueError, "exponent"):
            calculus.parse_expression("256^(256^(256^256))")
        with self.assertRaisesRegex(ValueError, "bits"):
            calculus.parse_expression("9" * 64 + "^256")

    def test_overflow_does_not_escape_as_a_host_exception(self):
        with self.assertRaisesRegex(ValueError, "finite real values"):
            calculus.value_and_derivative("exp(x)", "x", 1000)


class EnglishScriptLibraryTests(unittest.TestCase):
    def test_public_symbolic_derivative_value(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let derivative be the symbolic derivative of "x^2 + 3*x" for "x".
For example, derivative is "2 * x + 3".
'''
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["derivative"], "2 * x + 3")

    def test_public_approximate_slope_is_a_real_and_can_be_used_approximately(self):
        source = '''EnglishScript 1.24.
Use the calculus library.
Let slope be the approximate slope of "x^2 + 3*x" for "x" at 4.
Let adjusted (real) be slope + 1.
If adjusted is at least 12:
  Say "slope is usable".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsInstance(world.globals.vars["slope"], RealValue)
        self.assertAlmostEqual(world.globals.vars["slope"].value, 11)
        self.assertIsInstance(world.globals.vars["adjusted"], RealValue)
        self.assertAlmostEqual(world.globals.vars["adjusted"].value, 12)
        self.assertEqual(output, ["slope is usable"])
        with self.assertRaisesRegex(EnglishError, "Approximate real numbers.*compare"):
            compile_source('''EnglishScript 1.24.
Use the calculus library.
Let slope be the approximate slope of "x^2 + 3*x" for "x" at 4.
If slope is 11:
  Say "exact equality is forbidden".
''')

    def test_calculus_requires_the_version_that_introduced_real(self):
        with self.assertRaisesRegex(EnglishError, "requires EnglishScript 1.24"):
            compile_source('''EnglishScript 1.23.
Use the calculus library.
''')

    def test_real_library_abi_accepts_only_the_real_wrapper(self):
        real = RealValue(1.25)
        self.assertIs(from_library(real, "real"), real)
        for exact_or_unwrapped in (1, 1.25, 0.1, float("nan")):
            with self.subTest(value=exact_or_unwrapped):
                self.assertIs(from_library(exact_or_unwrapped, "real"), _MISMATCH)


if __name__ == "__main__":
    unittest.main()
