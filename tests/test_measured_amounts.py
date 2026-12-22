import unittest

from englishscript import EnglishError, compile_source, prove_source


UNITS = '''A metre is a unit of length.
A kilometre is 1,000 metres.
A gram is a unit of mass.
A kilogram is 1,000 grams.
An area is a square length.
A wage is money per time.
A trip has a distance (length).
There is a trip called Out whose distance is 3 kilometres.
There is a trip called Back whose distance is 2 kilometres.
A worker has a pay rate (wage).
There is a worker called Bo whose pay rate is $20 per hour.
'''


class MeasuredAmountTests(unittest.TestCase):
    def said(self, *values):
        output = []
        compile_source(UNITS + "".join(f"Say {value}.\n" for value in values)).run(output.append)
        return output

    def refused(self, sentence, message):
        with self.assertRaisesRegex(EnglishError, message):
            compile_source(UNITS + sentence + "\n")

    def test_measures_are_compared_clamped_and_made_positive(self):
        self.assertEqual(self.said(
            "(the larger of 2 metres and 3 kilometres) in metres",
            "(the smaller of 2 metres and 3 kilometres) in metres",
            "(2 metres clamped between 3 metres and 4 metres) in metres",
            "(the absolute value of (2 metres - 5 metres)) in metres"), ["3,000", "2", "3", "3"])

    def test_lists_of_measures_are_added_up_and_averaged(self):
        output = []
        compile_source(UNITS + '''Let legs be a list of 2 metres, 6 metres and 1 kilometre.
Say (the total of legs) in metres.
Say (the average of legs) in metres.
Say (the median of legs) in metres.
Say (the largest of legs) in metres.
Let waits be an empty list of times.
Add 2 minutes to waits.
Add 4 minutes to waits.
If the average of waits is 3 minutes:
  Say 3.
''').run(output.append)
        self.assertEqual(output, ["1,008", "336", "6", "1,000", "3"])

    def test_a_property_is_added_up_over_a_group(self):
        self.assertEqual(self.said("(the total distance of all trips) in kilometres"), ["5"])

    def test_square_units(self):
        self.assertEqual(self.said(
            "(1 square kilometre) in square metres",
            "(3 metres * 4 metres) shown in square metres",
            "(the square root of (4 metres * 9 metres)) in metres",
            "(6 square metres / 2 metres) in metres"), ["1,000,000", "12 square metres", "6", "3"])
        self.refused("Say the square root of 3 metres.", "not the square of a measure")

    def test_money_rates(self):
        self.assertEqual(self.said(
            "Bo's pay rate * 3 hours", "($100 / 5 hours) * 1 hour", "($90 / Bo's pay rate) in hours",
            "$3 per kilogram * 500 grams", "Bo's pay rate shown per hour",
            "(Bo's pay rate + $5 per hour) shown per hour"),
            ["$60", "$20", "4.5", "$1.50", "$20 per hour", "$25 per hour"])
        self.refused("Say $5 + Bo's pay rate.", "can't add a wage to money")
        self.refused("Say $5 * 2 hours.", "can't multiply money")
        self.refused("Say (2 metres) shown per hour.", "not an amount of money per hour")

    def test_a_rate_keeps_its_currency(self):
        source = "A wage is EUR per time.\nLet pay (wage) be 20 EUR per hour.\n"
        output = []
        compile_source(source + "Let fee (EUR) be 5 EUR.\nIf pay * 2 hours + fee is 45 EUR:\n  Say 1.\n").run(output.append)
        self.assertEqual(output, ["1"])
        with self.assertRaises(EnglishError):
            compile_source(source + "Say $5 + pay * 2 hours.\n")

    def test_absolute_readings_are_not_scaled(self):
        source = ("A kelvin is an affine unit of temperature.\nLet reading be 300 kelvins.\n")
        for value in ("the absolute value of reading", "the total of (a list of reading and reading)"):
            with self.subTest(value=value), self.assertRaises(EnglishError):
                compile_source(source + f"Say ({value}) in kelvins.\n")

    def test_proofs_follow_measures_and_rates(self):
        results, _, _ = prove_source(UNITS + '''In every case, Bo's pay rate * 3 hours is $60.
Let further be the larger of 2 metres and 3 kilometres.
In every case, further is 3 kilometres.
''')
        self.assertEqual([result.status for result in results], ["holds", "holds"])


if __name__ == "__main__":
    unittest.main()
