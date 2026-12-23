import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, run_source
from englishscript._real import (
    RealValue,
    as_real,
    real_cos,
    real_exp,
    real_log,
    real_power,
    real_sigmoid,
    real_sin,
    real_sqrt,
    real_tan,
    real_to_exact,
)


class ExactnessFirewallTests(unittest.TestCase):
    def test_mixed_ordering_keeps_an_exact_neighbour_distinct(self):
        out = []
        run_source('''EnglishScript 1.24.
Let estimate (real) be 100000000000000000.
If estimate is less than 100000000000000001:
  Say "lower".
If 100000000000000001 is more than estimate:
  Say "higher".
''', out=out.append)
        self.assertEqual(out, ["lower", "higher"])

    def test_directed_rounding_bounds_the_actual_binary_value(self):
        for raw in (0.3, -0.3, 0.1, -0.1):
            amount = RealValue(raw)
            step = Fraction(1, 10)
            lower = real_to_exact(amount, step=step, how="down")
            upper = real_to_exact(amount, step=step, how="up")
            self.assertLessEqual(lower, Fraction(raw))
            self.assertGreaterEqual(upper, Fraction(raw))
            self.assertLessEqual(upper - lower, step)

    def test_public_program_keeps_exact_arithmetic_and_makes_sqrt_real(self):
        source = '''EnglishScript 1.24.
Let exact be 0.1 + 0.2.
Let approximate be the square root of 2.
Let rounded result (number) be approximate rounded to 4 decimal places.
Say "{exact}; {approximate}; {rounded result}".
'''
        outputs = []
        world = run_source(source, out=outputs.append)
        self.assertEqual(outputs, ["0.3; 1.4142135623730951; 1.4142"])
        self.assertEqual(world.globals.vars["exact"], Fraction(3, 10))
        self.assertIsInstance(world.globals.vars["approximate"], RealValue)
        self.assertEqual(world.globals.vars["rounded result"], Fraction(7071, 5000))

    def test_public_program_rejects_real_narrowing_without_rounding(self):
        source = '''EnglishScript 1.24.
Let approximate be the square root of 2.
Let exact (number) be approximate.
'''
        with self.assertRaisesRegex(EnglishError, "cannot become an exact number without rounding"):
            compile_source(source)

    def test_public_real_functions_and_fractional_power_are_checked(self):
        source = '''EnglishScript 1.24.
Let x (real) be 0.
Let e be the exponential of x.
Let l be the natural logarithm of 1.
Let g be the sigmoid of x.
Let root be the square root of 2.
Let fractional power be 2 raised to the power of 0.5.
If g is at least 0.5:
  Say "{e}; {l}; {g}; {fractional power}".
'''
        outputs = []
        world = run_source(source, out=outputs.append)
        self.assertEqual(outputs, ["1.0; 0.0; 0.5; 1.4142135623730951"])
        self.assertIsInstance(world.globals.vars["fractional power"], RealValue)

        trapped = []
        run_source('''EnglishScript 1.24.
Try:
  Say (-2) raised to the power of 0.5.
If that fails because of a bad number:
  Say "trapped".
''', out=trapped.append)
        self.assertEqual(trapped, ["trapped"])

        for expression in ("the square root of -1", "the natural logarithm of 0", "the exponential of 1000"):
            with self.subTest(expression=expression):
                recovered = []
                run_source(f'''EnglishScript 1.24.
Try:
  Say {expression}.
If that fails because of a bad number:
  Say "recovered".
''', out=recovered.append)
                self.assertEqual(recovered, ["recovered"])

    def test_public_legacy_math_keeps_its_exact_twelve_place_results(self):
        world = compile_source(
            "Let root be the square root of 2.\nLet power be 2 raised to the power of 0.5.\n"
        ).run(lambda _: None)
        self.assertEqual(world.globals.vars["root"], Fraction(1414213562373, 10 ** 12))
        self.assertEqual(world.globals.vars["power"], Fraction(1414213562373, 10 ** 12))

    def test_public_program_refuses_real_equality_and_exact_money_narrowing(self):
        with self.assertRaisesRegex(EnglishError, "Approximate real numbers.*compare"):
            compile_source('''EnglishScript 1.24.
Let x (real) be 1.
If x is x:
  Say "equal".
''')
        with self.assertRaises(EnglishError):
            compile_source('''EnglishScript 1.24.
Let x (real) be 0.5.
Let fee (USD) be $10 * x.
''')

    def test_public_real_assignment_and_explicit_widening_stay_finite(self):
        source = '''EnglishScript 1.24.
Let x (real) be 0.5.
Set x to x + 0.25.
Let rounded (number) be (x + 0.486) rounded to 2 decimal places.
Let step rounded (number) be x rounded to the nearest 0.1.
'''
        world = compile_source(source).run(lambda _: None)
        self.assertIsInstance(world.globals.vars["x"], RealValue)
        self.assertEqual(float(world.globals.vars["x"]), 0.75)
        self.assertEqual(world.globals.vars["rounded"], Fraction(31, 25))
        self.assertEqual(world.globals.vars["step rounded"], Fraction(4, 5))

    def test_public_number_to_real_cast(self):
        world = compile_source('''EnglishScript 1.24.
Let promoted be 0.1 as a real.
Set promoted to promoted * 10.
''').run(lambda _: None)
        self.assertIsInstance(world.globals.vars["promoted"], RealValue)
        self.assertEqual(float(world.globals.vars["promoted"]), 1.0)

    def test_compile_time_whole_exponent_expression_stays_exact(self):
        source = '''EnglishScript 1.24.
Let p be 3 raised to the power of (2 + 1).
'''
        world = compile_source(source).run(lambda _: None)
        self.assertIsInstance(world.globals.vars["p"], Fraction)
        self.assertEqual(float(world.globals.vars["p"]), 27.0)

    def test_real_values_cannot_be_exact_match_keys(self):
        with self.assertRaisesRegex(EnglishError, "Approximate real numbers cannot be keys"):
            compile_source('''EnglishScript 1.24.
Let values (set of reals) be a set of 1.
''')
        with self.assertRaisesRegex(EnglishError, "Approximate real numbers cannot be keys"):
            compile_source('''EnglishScript 1.24.
Let index (map from real to text) be an empty map from real to text.
''')

    def test_real_is_finite_and_exact_values_remain_exact_until_promoted(self):
        self.assertEqual(Fraction(1, 10) + Fraction(2, 10), Fraction(3, 10))
        with self.assertRaises(EnglishError):
            RealValue(float("nan"))
        with self.assertRaises(EnglishError):
            RealValue(float("inf"))
        with self.assertRaises(EnglishError):
            as_real(10 ** 1000)
        self.assertEqual(float(as_real(Fraction(1, 2))), 0.5)

    def test_checked_real_math_and_domain_traps(self):
        self.assertEqual(float(real_sqrt(Fraction(9))), 3.0)
        self.assertAlmostEqual(float(real_exp(0)), 1.0)
        self.assertAlmostEqual(float(real_log(1)), 0.0)
        self.assertAlmostEqual(float(real_sigmoid(0)), 0.5)
        self.assertAlmostEqual(float(real_sin(0)), 0.0)
        self.assertAlmostEqual(float(real_cos(0)), 1.0)
        self.assertAlmostEqual(float(real_tan(0)), 0.0)
        self.assertGreater(float(real_exp(-1000)), 0.0)
        self.assertGreater(float(real_sigmoid(-1000)), 0.0)
        self.assertLess(float(real_sigmoid(1000)), 1.0)
        for operation, value in ((real_sqrt, -1), (real_log, 0), (real_exp, 1000)):
            with self.subTest(operation=operation.__name__):
                with self.assertRaises(EnglishError):
                    operation(value)
        with self.assertRaises(EnglishError):
            real_power(-2, 0.5)
        with self.assertRaises(EnglishError):
            real_power(0, -1)

    def test_mixed_operations_stay_real_and_division_by_zero_traps(self):
        value = Fraction(1, 2) + RealValue(0.25)
        self.assertIsInstance(value, RealValue)
        self.assertEqual(float(value), 0.75)
        with self.assertRaises(EnglishError):
            RealValue(1.0) / 0
        with self.assertRaises(EnglishError):
            RealValue(0.1) == RealValue(0.1)

    def test_explicit_rounding_gate_returns_exact_fraction(self):
        self.assertEqual(real_to_exact(RealValue(1.4142), places=4), Fraction(7071, 5000))
        self.assertEqual(real_to_exact(RealValue(5.005), step=Fraction(1, 100)), Fraction(501, 100))
        self.assertEqual(real_to_exact(RealValue(-5.005), step=Fraction(1, 100)), Fraction(-501, 100))
        self.assertEqual(real_to_exact(RealValue(1.234), places=2, how="down"), Fraction(123, 100))
        self.assertEqual(real_to_exact(RealValue(-1.234), places=2, how="up"), Fraction(-123, 100))
        with self.assertRaises(ValueError):
            real_to_exact(RealValue(1.0))
        with self.assertRaises(EnglishError):
            real_to_exact(RealValue(1.0), places=-1)


if __name__ == "__main__":
    unittest.main()
