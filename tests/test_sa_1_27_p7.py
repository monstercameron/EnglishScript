import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source


DECLARATIONS = '''A gram is a unit of drug mass.
A milligram is 0.001 grams.
A body kilogram is a unit of body mass.
A metre is a unit of length.
A kilometre is 1,000 metres.
A second is a unit of time.
An hour is 3,600 seconds.
A speed is length per time.
An area is square length.
A drug rate is drug mass per body mass per time.
'''


class CompoundDimensionsTests(unittest.TestCase):
    def compile(self, source):
        return compile_source("EnglishScript 1.27.\n" + DECLARATIONS + source)

    def test_compound_speed_uses_exact_base_unit_scaling(self):
        program = self.compile('''Let pace (speed) be 5 kilometres per hour.
Say pace.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["25/18"])

    def test_shown_in_formats_a_compound_unit(self):
        program = self.compile('''Let pace (speed) be 5 kilometres per hour.
Say pace shown in kilometres per hour.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["5 kilometres per hour"])

    def test_in_converts_a_compound_measure_to_a_number(self):
        program = self.compile('''Let pace (speed) be 5 kilometres per hour.
Say pace in kilometres per hour.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["5"])

    def test_mixed_units_add_and_compare_by_dimension(self):
        program = self.compile('''If 1 kilometre is more than 500 metres:
  Say "yes".
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["yes"])

    def test_assignment_rejects_a_different_measure(self):
        with self.assertRaisesRegex(EnglishError, "make it a length"):
            self.compile('''Let pace (speed) be 5 kilometres per hour.
Set pace to 2 metres.
''')

    def test_comparison_rejects_different_measures(self):
        with self.assertRaisesRegex(EnglishError, "compare a length with a length of time"):
            self.compile('''If 1 metre is more than 1 second:
  Say "no".
''')

    def test_bare_zero_does_not_take_on_a_unit(self):
        with self.assertRaisesRegex(EnglishError, "compare a length with a plain number"):
            self.compile('''If 0 metres is more than 0:
  Say "no".
''')

    def test_unit_scale_must_be_positive(self):
        with self.assertRaisesRegex(EnglishError, "greater than 0"):
            compile_source(
                "EnglishScript 1.27.\nA metre is a unit of length.\nA broken metre is 0 metres.\n"
            )

    def test_product_reduces_into_the_declared_area(self):
        program = self.compile('''Let floor area (area) be 3 metres * 2 metres.
Say floor area.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["6"])

    def test_fixed_whole_power_preserves_compound_measure(self):
        program = self.compile('''Let floor area (area) be 3 metres raised to the power of 2.
Say floor area.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["9"])

    def test_measured_power_rejects_variable_exponent(self):
        with self.assertRaisesRegex(EnglishError, "fixed whole-number exponent"):
            self.compile('''Let exponent be 2.
Let floor area be 3 metres raised to the power of exponent.
''')

    def test_measured_power_rejects_fractional_exponent(self):
        with self.assertRaisesRegex(EnglishError, "fixed whole-number exponent"):
            self.compile('''Let root length be 9 metres raised to the power of 0.5.
''')

    def test_derived_unit_requires_a_declared_base_unit(self):
        with self.assertRaisesRegex(EnglishError, "has not been declared"):
            compile_source("EnglishScript 1.27.\nA furlong is 201.168 rods.\n")

    def test_quotient_reduces_into_the_declared_speed(self):
        program = self.compile('''Let distance be 150 metres.
Let duration be 3 seconds.
Let pace (speed) be distance / duration.
Say pace.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["50"])

    def test_nominal_dimensions_do_not_cancel_in_a_dose_rate(self):
        program = self.compile('''Let dose rate (drug rate) be 5 milligrams per body kilogram per hour.
Say dose rate.
''')
        output = []
        program.run(output.append)
        self.assertEqual(output, ["1/720000"])

    def test_reassignment_after_bare_zero_keeps_the_plain_number_type(self):
        with self.assertRaisesRegex(EnglishError, "make it a length"):
            self.compile('''Let distance be 0.
Set distance to 1 metre.
''')

    def test_adjacent_unit_and_variable_names_are_refused_as_ambiguous(self):
        source = '''EnglishScript 1.27.
A m is a unit of length.
Let m be 2.
Say 10m.
'''
        with self.assertRaisesRegex(EnglishError, "can mean a measure or multiplication"):
            compile_source(source)

    def test_shared_unit_is_visible_to_importing_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "units.english").write_text(
                "This chapter shares only furlong.\nA furlong is a unit of distance.\n",
                encoding="utf-8",
            )
            program = compile_source(
                'EnglishScript 1.27.\nUse the units chapter.\nSay 2 furlongs.\n', folder=folder
            )
            output = []
            program.run(output.append)
            self.assertEqual(output, ["2"])

    def test_private_unit_does_not_leak_from_an_imported_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "units.english").write_text(
                "This chapter shares nothing.\nA furlong is a unit of distance.\n", encoding="utf-8"
            )
            with self.assertRaises(EnglishError):
                compile_source(
                    'EnglishScript 1.27.\nUse the units chapter.\nSay 2 furlongs.\n', folder=folder
                )

    def test_unit_does_not_leak_through_an_intermediate_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "units.english").write_text(
                "A furlong is a unit of distance.\n", encoding="utf-8"
            )
            Path(folder, "middle.english").write_text(
                "Use the units chapter.\n", encoding="utf-8"
            )
            with self.assertRaises(EnglishError):
                compile_source(
                    'EnglishScript 1.27.\nUse the middle chapter.\nSay 2 furlongs.\n', folder=folder
                )


if __name__ == "__main__":
    unittest.main()
