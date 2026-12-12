import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source


DECLARATIONS = """EnglishScript 1.35.
A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
A degree Fahrenheit (plural degrees Fahrenheit) is 5/9 kelvin with zero at 45967/180 kelvins.
"""


class AffineIntervalTests(unittest.TestCase):
    def test_interval_bounds_convert_exactly_between_affine_scales(self):
        program = compile_source(DECLARATIONS + """Let temperature ((32 degrees Fahrenheit, 212 degrees Fahrenheit]) be 100 degrees Celsius.
""")
        world = program.run(lambda _: None)
        self.assertEqual(world.globals.vars["temperature"], Fraction(7463, 20))

    def test_affine_interval_checks_converted_open_endpoint_on_assignment(self):
        source = DECLARATIONS + """Let temperature ((32 degrees Fahrenheit, 212 degrees Fahrenheit]) be 50 degrees Celsius.
Set temperature to 0 degrees Celsius.
"""
        with self.assertRaises(EnglishError):
            compile_source(source).run(lambda _: None)

    def test_equal_affine_endpoints_use_canonical_values_for_emptiness(self):
        source = DECLARATIONS + """Let temperature ((32 degrees Fahrenheit, 0 degrees Celsius]) be 0 degrees Celsius.
"""
        with self.assertRaisesRegex(EnglishError, "contains no values"):
            compile_source(source)

    def test_affine_interval_rejects_a_different_dimension(self):
        source = DECLARATIONS + """A metre is a unit of length.
Let temperature ([0 metres, 100 degrees Celsius]) be 50 degrees Celsius.
"""
        with self.assertRaisesRegex(EnglishError, "same exact type"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
