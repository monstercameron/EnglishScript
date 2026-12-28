import unittest
from fractions import Fraction

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError
from englishscript._intervals import Interval, IntervalError, always_compare, could_compare


class IntervalArithmeticTests(unittest.TestCase):
    def test_exact_affine_arithmetic_preserves_shared_sources(self):
        estimate = Interval(8, 12)

        self.assertEqual(estimate - estimate, Interval(0, 0))
        self.assertEqual(estimate - Interval(8, 12), Interval(-4, 4))
        self.assertEqual(estimate - estimate * Fraction(1, 10), Interval(Fraction(36, 5), Fraction(54, 5)))
        self.assertEqual(estimate / estimate, Interval(1, 1))

    def test_money_scale_and_mixed_ranges_remain_exact(self):
        renovation = Interval(Fraction(800001, 100), Fraction(1200003, 100))
        furniture = Interval(2000, 3000)
        remaining = Interval(16000, 16000) - renovation - furniture

        self.assertEqual(remaining.lo, Fraction(99997, 100))
        self.assertEqual(remaining.hi, Fraction(599999, 100))
        self.assertTrue(always_compare(remaining, ">", 0))
        self.assertTrue(could_compare(remaining, "<", 2000))

    def test_nonlinear_combinations_keep_a_conservative_enclosure_without_affine_claim(self):
        estimate = Interval(-2, 3)
        square = estimate * estimate

        self.assertEqual((square.lo, square.hi), (Fraction(0), Fraction(9)))
        self.assertFalse(square.is_affine)
        self.assertTrue(square.is_exact)

        curved = estimate * (1 - estimate)
        self.assertEqual((curved.lo, curved.hi), (Fraction(-6), Fraction(9)))
        self.assertFalse(curved.is_exact)
        with self.assertRaises(IntervalError):
            could_compare(curved, ">", 1)
        for shifted in (curved + 0, curved + 1):
            self.assertFalse(shifted.is_exact)
            with self.assertRaises(IntervalError):
                could_compare(shifted, ">", 2)

        gap = square - square
        self.assertEqual((gap.lo, gap.hi), (Fraction(0), Fraction(0)))
        self.assertFalse(could_compare(gap, ">", 1))

    def test_division_refuses_zero_and_reversed_endpoints_are_invalid(self):
        with self.assertRaises(IntervalError):
            Interval(12, 8)
        with self.assertRaises(IntervalError):
            Interval(1, 2) / Interval(-1, 1)

    def test_public_source_proves_correlated_and_money_bounds(self):
        source = '''
Let renovation be from $8,000.01 to $12,000.03.
Let duplicate be renovation - renovation.
Let available be $16,000.00.
Let remaining be available - renovation - (from $2,000 to $3,000).
Let after rebate be renovation - 10% of renovation.
In every case, duplicate is always at least $0.
In every case, duplicate is always at most $0.
In every case, remaining is always more than $0.
In every case, remaining could be less than $2,000.
In every case, after rebate is always more than $7,200.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"] * 5)

    def test_public_source_retains_exact_money_and_range_at_runtime(self):
        program = compile_source('''
Let budget be from $8,000.01 to $12,000.03.
Let after rebate be budget - 10% of budget.
''')
        world = program.run(lambda _text: None)
        value = world.globals.get("budget")
        after_rebate = world.globals.get("after rebate")

        self.assertIsInstance(value, Interval)
        self.assertEqual(value.lo, Fraction(800001, 100))
        self.assertEqual(value.hi, Fraction(1200003, 100))
        self.assertEqual(after_rebate.lo, Fraction(7200009, 1000))
        self.assertEqual(after_rebate.hi, Fraction(10800027, 1000))

    def test_interval_identity_is_shared_by_aliases_but_not_fresh_ranges(self):
        source = '''
Let estimate be from 8 to 12.
Let copied be estimate.
Let independent be from 8 to 12.
Let same instance difference be estimate - copied.
Let separate instance difference be estimate - independent.
'''
        program = compile_source(source)
        world = program.run(lambda _text: None)
        same = world.globals.get("same instance difference")
        separate = world.globals.get("separate instance difference")
        self.assertEqual((same.lo, same.hi), (Fraction(0), Fraction(0)))
        self.assertEqual((separate.lo, separate.hi), (Fraction(-4), Fraction(4)))

        proof, _, _ = prove_source(source + '''
In every case, same instance difference is always at least 0.
In every case, separate instance difference is always at least 0.
In every case, separate instance difference could be less than 0.
''')
        self.assertEqual([result.status for result in proof], ["holds", "fails", "holds"])

    def test_public_source_rejects_a_false_universal_interval_claim(self):
        results, _, _ = prove_source('''
Let estimate be from $8,000 to $12,000.
In every case, estimate is always more than $10,000.
''')
        self.assertEqual(results[0].status, "fails")

    def test_public_source_refuses_an_unqualified_interval_comparison(self):
        with self.assertRaises(EnglishError) as raised:
            compile_source('''
Let balance be from $1,000 to $6,000.
If balance is less than $2,000:
  Say "Ask for a firmer quote".
''')
        self.assertRegex(str(raised.exception).lower(), "always|could|interval")

    def test_public_source_keeps_existing_to_and_from_forms_unambiguous(self):
        arithmetic = compile_source('''
Let total be 10.
Add 5 to total.
Subtract 1 from total.
Say total.
''')
        output = []
        arithmetic.run(out=output.append)
        self.assertEqual(output, ["14"])

        transfer = compile_source('''
A knight has a purse (money).
To move an amount (money) from a giver (knight) to a taker (knight):
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
There is a knight called Robin whose purse is $0.
There is a knight called Gawain whose purse is $0.
Move $5 from Robin to Gawain.
Say Gawain's purse.
''')
        output = []
        transfer.run(out=output.append)
        self.assertEqual(output, ["$5"])

        ordinary_from = compile_source('''
Let day be the date "2026-04-01".
Let restored day be (the json of day) from json as (date) or else the date "2000-01-01".
If restored day is between the date "2026-03-01" and the date "2026-05-01":
  Say "date range".
''')
        output = []
        ordinary_from.run(out=output.append)
        self.assertEqual(output, ["date range"])

    def test_percent_of_an_interval_keeps_measure_units(self):
        source = '''
A metre is a unit of length.
Let distance be from 1 metre to 2 metres.
Let after discount be distance - 10% of distance.
In every case, after discount is always more than 0 metres.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])

    def test_public_source_refuses_reversed_interval_literal(self):
        with self.assertRaises(EnglishError):
            compile_source('Let impossible be from 12 to 8.\n')

    def test_public_source_rejects_intervals_as_map_keys(self):
        with self.assertRaises(EnglishError):
            compile_source('Let values be an empty map from interval of number to text.\n')

    def test_public_source_retains_non_linear_instance_identity(self):
        program = compile_source('''
Let estimate be from -2 to 3.
Let square be estimate * estimate.
Let gap be square - square.
If gap could be more than 1:
  Say "impossible".
''')
        output = []
        world = program.run(out=output.append)
        self.assertEqual(output, [])
        gap = world.globals.get("gap")
        self.assertEqual((gap.lo, gap.hi), (Fraction(0), Fraction(0)))

    def test_public_source_fails_recoverably_when_could_needs_an_unattainable_bound(self):
        program = compile_source('''
Let estimate be from -2 to 3.
Let amount be estimate * (1 - estimate) + 0.
If amount could be more than 2:
  Say "wrong".
''')
        with self.assertRaises(EnglishError) as caught:
            program.run(out=lambda _text: None)
        self.assertTrue(caught.exception.recoverable)
        self.assertEqual(caught.exception.stage, "run")

    def test_public_source_does_not_prove_nonlinear_relationships(self):
        results, _, _ = prove_source('''
Let estimate be from -2 to 3.
Let square be estimate * estimate.
In every case, square is always more than 0.
''')
        self.assertEqual(results[0].status, "unknown")

        for claim, status in (("could be more than 9", "fails"), ("is always more than 9", "fails"),
                              ("is always at most 9", "holds"), ("could be more than 8", "unknown")):
            with self.subTest(claim=claim):
                results, _, _ = prove_source(f'''
Let estimate be from -2 to 3.
Let square be estimate * estimate.
In every case, square {claim}.
''')
                self.assertEqual([result.status for result in results], [status])

    def test_public_source_keeps_non_interval_inputs_fixed_in_interval_proofs(self):
        results, _, _ = prove_source('''
To test an extra (number):
  In every case, (from 1 to 2) + the extra could be more than 5.
''')
        self.assertTrue(any(result.status == "unknown" for result in results))

        results, _, _ = prove_source('''
Let estimate be from -2 to 3.
In every case, estimate * (1 - estimate) could be more than 1.
In every case, estimate * (1 - estimate) is always more than 1.
''')
        self.assertEqual([result.status for result in results], ["unknown", "unknown"])

        for claim, status in (("more than 2", "fails"), ("more than 0", "unknown")):
            results, _, _ = prove_source(f'''
Let estimate be from -2 to 3.
Let amount be estimate * (1 - estimate) + 0.
In every case, amount could be {claim}.
''')
            self.assertEqual([result.status for result in results], [status])

    def test_names_starting_with_from_remain_names(self):
        program = compile_source('''
Let fromage be 3.
Say fromage.
''')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["3"])


if __name__ == "__main__":
    unittest.main()
