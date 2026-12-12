import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._intervals import Interval, IntervalError


class IntervalAbsoluteValueTests(unittest.TestCase):
    def test_absolute_value_is_tight_for_positive_negative_and_zero_crossing_ranges(self):
        cases = (
            (Interval(2, 5), Interval(2, 5)),
            (Interval(-5, -2), Interval(2, 5)),
            (Interval(-3, 2), Interval(0, 3)),
            (Interval(0, 0), Interval(0, 0)),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                result = abs(source)
                self.assertEqual(result, expected)
                self.assertTrue(result.is_exact)
                self.assertFalse(result.is_affine)

    def test_absolute_value_does_not_upgrade_an_enclosure_to_exact(self):
        enclosure = Interval._from_bounds(-2, 3, exact=False)

        result = abs(enclosure)

        self.assertEqual((result.lo, result.hi), (Fraction(0), Fraction(3)))
        self.assertFalse(result.is_exact)

    def test_absolute_value_works_through_public_interval_syntax(self):
        program = compile_source('''
Let change be from -3 to 2.
Let magnitude be the absolute value of change.
''')
        world = program.run(lambda _text: None)

        self.assertEqual(world.globals.get("magnitude"), Interval(0, 3))

    def test_interval_construction_refuses_invalid_endpoints(self):
        invalid = (
            (12, 8, IntervalError),
            (True, 2, TypeError),
            (float("nan"), 2, TypeError),
            (1, float("inf"), TypeError),
            (float("-inf"), 1, TypeError),
        )
        for low, high, error in invalid:
            with self.subTest(low=low, high=high):
                with self.assertRaises(error):
                    Interval(low, high)

    def test_internal_bounds_factory_also_refuses_invalid_endpoints(self):
        with self.assertRaises(IntervalError):
            Interval._from_bounds(12, 8)
        with self.assertRaises(TypeError):
            Interval._from_bounds(True, 2)


if __name__ == "__main__":
    unittest.main()
