import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source


class UnitDomainTests(unittest.TestCase):
    def test_interval_endpoints_accept_measured_values(self):
        world = compile_source("""EnglishScript 1.35.
A degree is a unit of angle.
Let heading ([0 degrees, 360 degrees)) be 45 degrees.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["heading"], Fraction(45))

    def test_interval_endpoints_convert_units_to_their_shared_base(self):
        world = compile_source("""EnglishScript 1.35.
A degree is a unit of angle.
A turn is 360 degrees.
Let heading ([0 degrees, 360 degrees)) be 0.5 turn.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["heading"], Fraction(180))

    def test_measured_interval_checks_initial_value_type_and_bounds(self):
        header = """EnglishScript 1.35.
A degree is a unit of angle.
A meter is a unit of length.
"""
        for value in ("45", "45 meters", "360 degrees"):
            with self.subTest(value=value), self.assertRaises(EnglishError):
                compile_source(header + f"Let heading ([0 degrees, 360 degrees)) be {value}.\n")

    def test_negative_endpoint_and_shifted_units_share_a_coordinate_system(self):
        header = """EnglishScript 1.35.
A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
"""
        bounds = "Let reading ([-10 degrees Celsius, 0 degrees Celsius)) be "
        program = compile_source(header + bounds + "263.15 kelvins.\n")
        self.assertEqual(program.run().globals.vars["reading"], Fraction("263.15"))
        for outside in ("263 kelvins", "273.15 kelvins", "-11 degrees Celsius"):
            with self.subTest(outside=outside), self.assertRaises(EnglishError):
                compile_source(header + bounds + outside + ".\n")

    def test_interval_endpoints_refuse_mixed_dimensions(self):
        with self.assertRaisesRegex(EnglishError, "same exact type"):
            compile_source("""EnglishScript 1.35.
A degree is a unit of angle.
A meter is a unit of length.
Let heading ([0 degrees, 10 meters]) be 5 degrees.
""")


if __name__ == "__main__":
    unittest.main()
