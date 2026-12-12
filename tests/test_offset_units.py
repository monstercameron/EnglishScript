import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript._dimensions import Dimensions


DECLARATIONS = '''A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
A degree Fahrenheit (plural degrees Fahrenheit) is 5/9 kelvin with zero at 45967/180 kelvins.
'''


class AffineUnitTests(unittest.TestCase):
    def compile(self, source):
        return compile_source("EnglishScript 1.27.\n" + DECLARATIONS + source)

    def test_exact_affine_conversion_uses_canonical_kelvins(self):
        registry = Dimensions(DECLARATIONS)
        celsius = registry.units["degree celsius"]
        fahrenheit = registry.units["degree fahrenheit"]
        kelvin = registry.units["kelvin"]
        self.assertEqual(celsius.scale, Fraction(1))
        self.assertEqual(celsius.offset, Fraction(5463, 20))
        self.assertEqual(kelvin.offset, Fraction(0))
        self.assertEqual(fahrenheit.scale, Fraction(5, 9))
        self.assertEqual(fahrenheit.offset, Fraction(45967, 180))
        self.assertTrue(celsius.affine)
        self.assertEqual(celsius.dimensions, kelvin.dimensions)

    def test_literal_converts_to_canonical_unit_and_back(self):
        program = self.compile('''Say 20 degrees Celsius in kelvins.
Say 0 kelvins in degrees Celsius.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["293.15", "-273.15"])

    def test_negative_absolute_literal_negates_the_coordinate(self):
        program = self.compile("Say -10 degrees Celsius in kelvins.\n")
        output = []
        program.run(output.append)
        self.assertEqual(output, ["263.15"])

    def test_shown_in_applies_the_inverse_affine_conversion(self):
        program = self.compile('''Say 20 degrees Celsius shown in kelvins.
Say 293.15 kelvins shown in degrees Celsius.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["293.15 kelvins", "20 degrees Celsius"])

    def test_fractional_scale_and_offset_remain_exact(self):
        program = self.compile('''Say 32 degrees Fahrenheit in kelvins.
Say 32 degrees Fahrenheit shown in degrees Celsius.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["273.15", "0 degrees Celsius"])

    def test_exact_affine_values_keep_their_type_in_proofs(self):
        source = "EnglishScript 1.27.\n" + DECLARATIONS + (
            "In every case, 32 degrees Fahrenheit is 273.15 kelvins.\n"
        )
        results, diagnostics, _ = prove_source(source)
        self.assertEqual(diagnostics, [])
        self.assertEqual(results[0].status, "holds")
        self.assertEqual(results[0].proof_condition.left.type_, results[0].proof_condition.right.type_)

    def test_absolute_units_cannot_be_multiplied(self):
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            self.compile('''Let doubled temperature be 2 degrees Celsius * 3.
''')

    def test_absolute_units_cannot_be_raised_to_a_power(self):
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            self.compile('''Let squared temperature be 2 degrees Celsius raised to the power of 2.
''')

    def test_absolute_variable_cannot_be_multiplied_or_raised_to_a_power(self):
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            self.compile('''Let temperature be 20 degrees Celsius.
Let doubled temperature be temperature * 2.
''')
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            self.compile('''Let temperature be 20 degrees Celsius.
Let squared temperature be temperature raised to the power of 2.
''')

    def test_absolute_points_cannot_be_added_or_subtracted(self):
        for expression in (
            "20 degrees Celsius + 10 degrees Celsius",
            "20 degrees Celsius - 10 degrees Celsius",
        ):
            with self.subTest(expression=expression), self.assertRaises(EnglishError):
                self.compile(f"Let result be {expression}.\n")

    def test_set_add_and_subtract_cannot_apply_point_arithmetic(self):
        statements = (
            "Set temperature to temperature + 1 degree Celsius.",
            "Add 1 degree Celsius to temperature.",
            "Subtract 1 degree Celsius from temperature.",
        )
        for statement in statements:
            with self.subTest(statement=statement), self.assertRaises(EnglishError):
                self.compile("Let temperature be 20 degrees Celsius.\n" + statement + "\n")

    def test_named_absolute_point_cannot_be_negated(self):
        with self.assertRaises(EnglishError):
            self.compile("Let temperature be 20 degrees Celsius.\nLet negative be -temperature.\n")

    def test_absolute_point_cannot_be_divided_by_another_point(self):
        with self.assertRaises(EnglishError):
            self.compile("Let temperature be 20 degrees Celsius.\nLet ratio be temperature / temperature.\n")

    def test_percentage_cannot_scale_an_absolute_point(self):
        with self.assertRaises(EnglishError):
            self.compile("Say 50% of 20 degrees Celsius.\n")

    def test_absolute_unit_cannot_appear_in_a_compound_literal(self):
        with self.assertRaisesRegex(EnglishError, "absolute affine unit cannot be part"):
            self.compile("Say 2 degrees Celsius per second.\n")

    def test_affine_zero_requires_an_affine_base_measure(self):
        with self.assertRaisesRegex(EnglishError, "not an affine unit"):
            Dimensions('''A metre is a unit of length.
A shifted metre is 1 metre with zero at 1 metres.
''')

    def test_absolute_measure_cannot_define_a_product_or_power(self):
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            Dimensions('''A kelvin is an affine unit of temperature.
A squared temperature is square temperature.
''')
        with self.assertRaisesRegex(EnglishError, "affine measure cannot be multiplied"):
            Dimensions('''A kelvin is an affine unit of temperature.
A temperature speed is temperature per time.
''')

    def test_affine_zero_uses_the_offset_unit_coordinate(self):
        registry = Dimensions('''A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
A shifted degree is 1 degree Celsius with zero at 0 degrees Celsius.
''')
        self.assertEqual(registry.units["shifted degree"].offset, Fraction(5463, 20))

    def test_zero_denominator_is_a_language_error(self):
        with self.assertRaisesRegex(EnglishError, "exact number"):
            Dimensions('''A kelvin is an affine unit of temperature.
A broken degree is 1/0 kelvin with zero at 0 kelvins.
''')


if __name__ == "__main__":
    unittest.main()
