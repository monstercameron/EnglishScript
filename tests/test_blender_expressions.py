import json
import unittest

from englishscript import EnglishError, compile_source


def run_output(source):
    output = []
    compile_source(source).run(output.append)
    return output


class Bug11BitemporalQueryFormTests(unittest.TestCase):
    BASE = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
'''

    def test_answer_as_of_inside_imagine_reports_optionality_without_mangling(self):
        source = self.BASE + '''Imagine hyp (money):
  The answer is Alice's salary as of the date "2025-01-05".
Say hyp.
'''
        with self.assertRaisesRegex(EnglishError, "may be nothing"):
            compile_source(source)

    def test_answer_as_of_inside_imagine_with_optional_type(self):
        source = self.BASE + '''Imagine hyp (money, if any):
  The answer is Alice's salary as of the date "2025-01-05".
Say hyp or else $0.
Imagine early (money, if any):
  The answer is Alice's salary as of the date "2024-12-31".
Say whether early is nothing.
'''
        self.assertEqual(run_output(source), ["$80,000", "yes"])

    def test_answer_let_set_say_with_fallback_and_as_recorded_on(self):
        source = self.BASE + '''Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15".
Imagine answered (money):
  The answer is Alice's salary as of the date "2025-01-05" or else $0.
Imagine known_early (money):
  The answer is Alice's salary as of the date "2025-01-05", as known on the date "2025-01-10" or else $0.
Imagine recorded_early (money):
  The answer is Alice's salary as recorded on the date "2025-01-10" or else $0.
Imagine fallback_current (money):
  The answer is Alice's salary as of the date "2024-12-31" or else Alice's salary.
Let bound be Alice's salary as of the date "2025-01-05" or else $0.
Let saved be $0.
Set saved to Alice's salary as of the date "2025-01-05", as recorded on the date "2025-01-10" or else $0.
Say answered.
Say known_early.
Say recorded_early.
Say fallback_current.
Say bound.
Say saved.
Say Alice's salary as of the date "2025-01-05".
Say Alice's salary as of the date "2024-12-31" or else $0.
'''
        self.assertEqual(
            run_output(source),
            ["$90,000", "$80,000", "$80,000", "$90,000", "$90,000", "$80,000", "$90,000", "$0"],
        )

    def test_answer_as_of_inside_worked_out_value(self):
        source = self.BASE + '''To work out the past pay (money, if any) for a worker (worker):
  The answer is the worker's salary as of the date "2025-01-05".
Say the past pay for Alice or else $0.
'''
        self.assertEqual(run_output(source), ["$80,000"])

    def test_set_ordinary_property_from_historical_query_works_and_historical_target_refused(self):
        ordinary = '''Use structured English.
A worker has a historical salary (money) and a snapshot (money).
There is a worker called Alice whose salary is $0 and whose snapshot is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Set Alice's snapshot to Alice's salary as of the date "2025-01-05" or else $0.
Say Alice's snapshot.
'''
        self.assertEqual(run_output(ordinary), ["$80,000"])

        historical = self.BASE + '''There is a worker called Bob whose salary is $0.
Set Bob's salary to Alice's salary as of the date "2025-01-05".
'''
        with self.assertRaisesRegex(EnglishError, "needs an effective date"):
            compile_source(historical)

    def test_unrelated_verb_prefix_not_mangled_into_say(self):
        source = self.BASE + '''Let total be $0.
Add Alice's salary as of the date "2025-01-05" to total.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)


class Bug12PiecewiseCurrencyAndUnitTests(unittest.TestCase):
    def test_eur_gbp_jpy_cad_and_custom_currency_piecewise(self):
        source = '''EnglishScript 1.41.
BRL (written "R$") is a currency.
An invoice has an amount (EUR), a pound amount (GBP), a yen amount (JPY), a cad amount (CAD), and a real amount (BRL).
The euro fee of an invoice is:
  €0 when its amount < €50.
  €5 when its amount ≥ €50.
The pound fee of an invoice is:
  £0 when its pound amount < £50.
  £4 when its pound amount ≥ £50.
The yen fee of an invoice is:
  ¥0 when its yen amount < ¥500.
  ¥100 when its yen amount ≥ ¥500.
The cad fee of an invoice is:
  0 CAD when its cad amount < 50 CAD.
  5 CAD when its cad amount ≥ 50 CAD.
The real fee of an invoice is:
  R$0 when its real amount < R$50.
  R$5 when its real amount ≥ R$50.
Let inv be a new invoice whose amount is €50, whose pound amount is £20, whose yen amount is ¥1,000, whose cad amount is 60 CAD, and whose real amount is R$10.
Say the euro fee of inv.
Say the pound fee of inv.
Say the yen fee of inv.
Say the cad fee of inv.
Say the real fee of inv.
'''
        self.assertEqual(run_output(source), ["€5", "£0", "¥100", "5 CAD", "R$0"])

    def test_currency_symbol_and_code_partition_and_gaps(self):
        exhaustive = '''EnglishScript 1.41.
An invoice has an amount (EUR).
The fee of an invoice is:
  €0 when its amount < €50.
  €5 when its amount ≥ 50 EUR.
Let inv be a new invoice whose amount is €49.99.
Say the fee of inv.
'''
        self.assertEqual(run_output(exhaustive), ["€0"])

        gap = '''EnglishScript 1.41.
An invoice has an amount (EUR).
The fee of an invoice is:
  €0 when its amount < €50.
  €5 when its amount ≥ €60.
'''
        with self.assertRaisesRegex(EnglishError, "Not every path"):
            compile_source(gap)

        shadowed = '''EnglishScript 1.41.
An invoice has an amount (EUR).
The fee of an invoice is:
  €0 when its amount ≥ €20.
  €5 when its amount ≥ €50.
  €8 otherwise.
'''
        with self.assertRaisesRegex(EnglishError, "never reached"):
            compile_source(shadowed)

    def test_measured_unit_guards_convert_to_base_units(self):
        source = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
A trip has a distance (length).
The toll of a trip is:
  $0 when its distance < 1 kilometre.
  $5 when its distance ≥ 1,000 metres.
The bonus of a trip is:
  500 metres when its distance < 1 kilometre.
  1 kilometre when its distance ≥ 1 kilometre.
Let short trip be a new trip whose distance is 500 metres.
Let boundary trip be a new trip whose distance is 1 kilometre.
Say the toll of short trip.
Say the toll of boundary trip.
Say (the bonus of short trip) shown in metres.
Say (the bonus of boundary trip) shown in kilometres.
'''
        self.assertEqual(run_output(source), ["$0", "$5", "500 metres", "1 kilometres"])

    def test_measured_unit_gap_shadow_and_optional_field_rejected(self):
        gap = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
A trip has a distance (length).
The toll of a trip is:
  $0 when its distance < 500 metres.
  $5 when its distance ≥ 1 kilometre.
'''
        with self.assertRaisesRegex(EnglishError, "Not every path"):
            compile_source(gap)

        shadowed = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
A trip has a distance (length).
The toll of a trip is:
  $0 when its distance ≥ 1 kilometre.
  $5 when its distance ≥ 1,500 metres.
  $8 otherwise.
'''
        with self.assertRaisesRegex(EnglishError, "never reached"):
            compile_source(shadowed)

        optional = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
A trip has a distance (length, if any).
The toll of a trip is:
  $0 when its distance < 1 kilometre.
  $5 when its distance ≥ 1 kilometre.
'''
        with self.assertRaisesRegex(EnglishError, "may be nothing"):
            compile_source(optional)


class Bug13MeasuredEachTotalTests(unittest.TestCase):
    def test_total_and_sigma_over_measured_units_and_empty_list(self):
        source = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
Let legs be a list of 500 metres and 2 kilometres.
Let total dist be the total of leg for each leg in legs.
Let long dist be the total of leg for each leg in legs where leg is at least 1 kilometre.
Let empty legs be an empty list of lengths.
Let empty dist be the total of leg for each leg in empty legs.
Let durations be a list of 30 seconds and 2 minutes.
Let total time be the total of d for each d in durations.
Say total dist shown in kilometres.
Say (Σ (x for x ∈ legs)) shown in metres.
Say long dist shown in kilometres.
Say empty dist shown in metres.
Say total time shown in seconds.
'''
        self.assertEqual(
            run_output(source),
            ["2.5 kilometres", "2,500 metres", "2 kilometres", "0 metres", "150 seconds"],
        )

    def test_product_and_affine_total_over_measured_units_rejected(self):
        product = '''EnglishScript 1.41.
A metre is a unit of length.
Let legs be a list of 2 metres and 3 metres.
Let area be the product of leg for each leg in legs.
'''
        with self.assertRaisesRegex(EnglishError, "Only numbers can be multiplied"):
            compile_source(product)

        affine = '''EnglishScript 1.41.
A kelvin is an affine unit of temperature.
A celsius is 1 kelvin with zero at 273.15 kelvins.
Let readings be a list of 20 celsius and 25 celsius.
Let summed be the total of r for each r in readings.
'''
        with self.assertRaisesRegex(EnglishError, "can't be added up"):
            compile_source(affine)


class Bug14IntervalJsonTests(unittest.TestCase):
    def test_interval_serializes_as_structured_json(self):
        source = '''EnglishScript 1.41.
A metre is a unit of length.
A kilometre is 1,000 metres.
Let usd range be $10 to $20.
Let eur range be €10.50 to €20.75.
Let jpy range be ¥100 to ¥200.
Let num range be 1 to 5.
Let frac range be 1/2 to 3/2.
Let len range be 10 metres to 2 kilometres.
Let time range be 10 seconds to 2 minutes.
Let extra range be $5 to $10.
Let sum range be usd range + extra range.
Say the json of usd range.
Say the json of eur range.
Say the json of jpy range.
Say the json of num range.
Say the json of frac range.
Say the json of len range.
Say the json of time range.
Say the json of sum range.
'''
        parsed = [json.loads(line) for line in run_output(source)]
        self.assertEqual(
            parsed,
            [
                {"low": 10.0, "high": 20.0},
                {"low": 10.5, "high": 20.75},
                {"low": 100, "high": 200},
                {"low": 1, "high": 5},
                {"low": 0.5, "high": 1.5},
                {"low": 10, "high": 2000},
                {"low": 10, "high": 120},
                {"low": 15.0, "high": 30.0},
            ],
        )


if __name__ == "__main__":
    unittest.main()
