import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class NumbersMoneyCurrenciesPercentsAndMathTests(unittest.TestCase):
    def test_exact_fraction_arithmetic_and_huge_precision(self):
        src = """
Say 0.1 + 0.2.
If 0.1 + 0.2 is 0.3:
  Say "exact-decimal".
Say (1 / 3) * 3.
If (1 / 3) * 3 is 1:
  Say "exact-third".
If (1 / 7) * 7 is 1:
  Say "exact-seventh".
Say 123,456,789,012,345,678,901 + 0.5.
Say (123,456,789,012,345,678,901 + 0.5) - 0.5.
Say 1,000,000,000,000,000,000,000 * 3 + 1.
"""
        self.assertEqual(
            run_output(src),
            [
                "0.3",
                "exact-decimal",
                "1",
                "exact-third",
                "exact-seventh",
                "123,456,789,012,345,678,901.5",
                "123,456,789,012,345,678,901",
                "3,000,000,000,000,000,000,001",
            ],
        )

    def test_comma_grouping_valid_and_refused(self):
        src = """
Say 1,000.
Say 1,000,000.25.
Say $1,234.56.
"""
        self.assertEqual(run_output(src), ["1,000", "1,000,000.25", "$1,234.56"])

        for bad in (
            "Say 1,00.\n",
            "Say 0,123.\n",
            "Say 1,2345.\n",
            "Say 12,34.\n",
            "Say $1,00.\n",
            "Say $0,123.\n",
            "Say 1,00%.\n",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_comma_grouped_percent_literal(self):
        self.assertEqual(run_output("Say 1,000%.\n"), ["1,000%"])

    def test_half_away_from_zero_formatting_and_no_negative_zero(self):
        src = """
Say $0.125.
Say -$0.125.
Say 0.00005.
Say -0.00005.
Say -0.00001.
Say -$0.004.
Say -0.00001%.
Say 0.00005%.
Say 1 / 3.
Say 2 / 3.
Say $10 / 3.
Say $20 / 3.
Say -$10 / 3.
Say -0.
Say -$0.
"""
        self.assertEqual(
            run_output(src),
            [
                "$0.13",
                "-$0.13",
                "0.0001",
                "-0.0001",
                "0",
                "$0",
                "0%",
                "0.0001%",
                "0.3333",
                "0.6667",
                "$3.33",
                "$6.67",
                "-$3.33",
                "0",
                "$0",
            ],
        )

    def test_word_operators_and_precedence(self):
        src = """
Say 2 + 3 * 4.
Say 2 plus 3 times 4.
Say (2 plus 3) times 4.
Say 10 minus 4 minus 3.
Say 24 divided by 6 divided by 2.
Say 10 / 4.
Say 10 divided by 4.
Say -(2 + 3).
Say -(-5).
"""
        self.assertEqual(
            run_output(src),
            ["14", "14", "20", "3", "2", "2.5", "2.5", "-5", "5"],
        )

    def test_unary_minus_precedence_with_rounding_and_powers(self):
        src = """
Say -17 rounded up to the nearest 5.
Say (-17) rounded up to the nearest 5.
Say -17 rounded down to the nearest 5.
Say (-17) rounded down to the nearest 5.
Say -2 raised to the power of 2.
Say (-2) raised to the power of 2.
Say 2 + 17 rounded to the nearest 5.
Say (2 + 17) rounded to the nearest 5.
"""
        self.assertEqual(
            run_output(src),
            ["-20", "-15", "-15", "-20", "-4", "4", "17", "20"],
        )

    def test_percentages_arithmetic_and_of(self):
        src = """
Say 10%.
Say 2.5%.
Say 10% of $250.
Say 10% of 200.
Say 10% of $250 + $5.
Let the discount be 20%.
Say the discount of $50.
Say the discount of 80.
Say 10% + 5%.
Say 10% - 25%.
Say 10% * 3.
Say 3 * 10%.
Say 10% / 2.
Say 10% / 2%.
Say -10%.
Let the rate be 5%.
Add 1% to the rate.
Subtract 2% from the rate.
Multiply the rate by 3.
Divide the rate by 4.
Say the rate.
"""
        self.assertEqual(
            run_output(src),
            [
                "10%",
                "2.5%",
                "$25",
                "20",
                "$30",
                "$10",
                "16",
                "15%",
                "-15%",
                "30%",
                "30%",
                "5%",
                "5",
                "-10%",
                "3%",
            ],
        )

    def test_percentage_and_money_type_mismatches_refused(self):
        for bad in (
            "Say $5 + 5.\n",
            "Say 5 + $5.\n",
            "Say 10% + 1.\n",
            "Say 10% * 10%.\n",
            "Say $5 * $5.\n",
            "Say 5 / $5.\n",
            "Say 5 / 10%.\n",
            'Say 10% of "hi".\n',
            "Say 5 as a percent.\n",
            "Say 10% as a number.\n",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_builtin_currencies_and_formatting(self):
        src = """
Let u (USD) be $5 + 10 USD.
Let e (EUR) be €12.50 + 7.50 EUR.
Let g (GBP) be £8 + 2 GBP.
Let j (JPY) be ¥1,000 + 500 JPY.
Let j round be ¥10 / 3.
Let j half be ¥3 / 2.
Let c (CAD) be 10 CAD + 5.50 CAD.
Let au (AUD) be 20 AUD * 2.
Let f (CHF) be 30 CHF / 4.
Let share be 10% of €200.
Let ratio be €20 / €4.
Say "{u}|{e}|{g}|{j}|{j round}|{j half}|{c}|{au}|{f}|{share}|{ratio}".
"""
        self.assertEqual(
            run_output(src),
            ["$15|€20|£10|¥1,500|¥3|¥2|15.50 CAD|40 AUD|7.50 CHF|€20|5"],
        )

    def test_custom_currencies_and_decimal_places(self):
        src = """
BRL (written "R$") is a currency.
KRW with 0 decimal places is a currency.
BHD (written "BD") with 3 decimal places is a currency.

Let b be R$20 + 5.50 BRL.
Let k be 500 KRW + 250 KRW.
Let k round be 10 KRW / 3.
Let d be 1.2345 BHD.
Let d exact be 1 BHD + 0.005 BHD.
Say "{b}|{k}|{k round}|{d}|{d exact}".
"""
        self.assertEqual(
            run_output(src),
            ["R$25.50|750 KRW|3 KRW|BD1.235|BD1.005"],
        )

        for bad in (
            'A is a currency.\n',
            'TOOLONG is a currency.\n',
            'BRL (written "$") is a currency.\n',
            'BRL with 7 decimal places is a currency.\n',
            'BRL with -1 decimal places is a currency.\n',
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_currency_explicit_conversion_and_rate_checks(self):
        src = """
BRL (written "R$") is a currency.
Let eur price be €50.
Let usd price be eur price converted to USD at 1.1.
Let jpy price be usd price converted to JPY at 150.
Let rate be 5.
Let brl price be usd price converted to BRL at rate.
Say "{usd price}|{jpy price}|{brl price}".
"""
        self.assertEqual(run_output(src), ["$55|¥8,250|R$275"])

        assert_refused(self, "Let x be 10 USD converted to USD at 1.\n", "already in usd")
        assert_refused(self, "Let x be 10 EUR converted to USD at 0.\n", "more than 0")
        assert_refused(self, "Let x be 10 EUR converted to USD at -1.5.\n", "more than 0")

        dyn_zero = """
Let r be 0.
Try:
  Let x be 10 EUR converted to USD at r.
  Say x.
If that fails because of a bad number:
  Say "zero-rate".
"""
        self.assertEqual(run_output(dyn_zero), ["zero-rate"])

        dyn_neg = """
Let r be -2.
Let x be 10 EUR converted to USD at r.
Say x.
"""
        assert_runtime_error(self, dyn_neg)

    def test_cross_currency_mixing_refused(self):
        for bad in (
            "Say $10 + €10.\n",
            "Say $10 - £5.\n",
            "Say $10 / €5.\n",
            'If €5 is more than £5:\n  Say "no".\n',
            "Say the larger of $10 and €10.\n",
            "Say the smaller of £5 and ¥500.\n",
            "Say 10 EUR as USD.\n",
            "Say 10 EUR rounded to the nearest $1.\n",
            "Say 10 EUR clamped between $0 and $20.\n",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_remainder_sign_of_divisor_and_div_by_zero(self):
        src = """
Say the remainder of 17 divided by 5.
Say the remainder of -7 divided by 2.
Say the remainder of 7 divided by -2.
Say the remainder of -7 divided by -2.
Say the remainder of 6 divided by 3.
Say the remainder of 5.5 divided by 2.
Try:
  Say the remainder of 5 divided by 0.
If that fails because of a division by zero:
  Say "rem-div0".
"""
        self.assertEqual(run_output(src), ["2", "1", "-1", "-1", "0", "1.5", "rem-div0"])

        assert_refused(self, "Say the remainder of $10 divided by $3.\n")

    def test_rounding_modes_steps_and_errors(self):
        src = """
Say (7 / 2) rounded.
Say (-7 / 2) rounded.
Say (7 / 2) rounded up.
Say (-7 / 2) rounded up.
Say (7 / 2) rounded down.
Say (-7 / 2) rounded down.
Say $3.14159 rounded to the nearest $0.01.
Say $3.145 rounded to the nearest $0.01.
Say 17 rounded up to the nearest 5.
Say 17 rounded down to the nearest 5.
Say 12.5% rounded to the nearest 5%.
Say €12.34 rounded up to the nearest €0.50.
Try:
  Say 10 rounded to the nearest 0.
If that fails because of a bad number:
  Say "zero-step".
Try:
  Say 10 rounded to the nearest -5.
If that fails because of a bad number:
  Say "neg-step".
"""
        self.assertEqual(
            run_output(src),
            [
                "4",
                "-4",
                "4",
                "-3",
                "3",
                "-4",
                "$3.14",
                "$3.15",
                "20",
                "15",
                "15%",
                "€12.50",
                "zero-step",
                "neg-step",
            ],
        )

        assert_refused(self, "Say $3.14 rounded.\n")
        assert_refused(self, "Say 12.5% rounded.\n")
        assert_refused(self, "Say 10 rounded to the nearest $1.\n")

    def test_powers_exact_fractional_and_errors(self):
        src = """
Say 2 raised to the power of 10.
Say 2 raised to the power of 0.
Say 0 raised to the power of 0.
Say 2 raised to the power of -2.
Say (-2) raised to the power of 3.
Say (-2) raised to the power of 4.
Say 9 raised to the power of (1 / 2).
Let p be 2 raised to the power of (1 / 2).
Say p.
If (p * 1,000,000,000,000) is a whole number:
  Say "12-places".
Try:
  Say 0 raised to the power of -1.
If that fails because of a division by zero:
  Say "zero-neg-pow".
Try:
  Say (-4) raised to the power of (1 / 2).
If that fails because of a bad number:
  Say "neg-frac-pow".
"""
        self.assertEqual(
            run_output(src),
            [
                "1,024",
                "1",
                "1",
                "0.25",
                "-8",
                "16",
                "3",
                "1.4142",
                "12-places",
                "zero-neg-pow",
                "neg-frac-pow",
            ],
        )

        assert_refused(self, "Say $2 raised to the power of 3.\n")

    def test_square_root_exact_irrational_and_negative(self):
        src = """
Say the square root of 81.
Say the square root of 0.
Say the square root of (9 / 4).
Let r be the square root of 2.
Say r.
If (r * 1,000,000,000,000) is a whole number:
  Say "12-places".
Try:
  Say the square root of -1.
If that fails because of a bad number:
  Say "neg-sqrt".
"""
        self.assertEqual(
            run_output(src),
            ["9", "0", "1.5", "1.4142", "12-places", "neg-sqrt"],
        )

        assert_refused(self, "Say the square root of $9.\n")

    def test_larger_smaller_absolute_value_and_clamped(self):
        src = """
Say the larger of 3 and 7.
Say the smaller of 3 and 7.
Say the larger of $5 and $8.
Say the smaller of €9 and €4.
Say the larger of 12% and 8%.
Say the absolute value of -4.
Say the absolute value of 4.
Say the absolute value of -$12.50.
Say the absolute value of -€3.
Say the absolute value of -15%.
Say 15 clamped between 0 and 10.
Say -3 clamped between 0 and 10.
Say 4 clamped between 0 and 10.
Say $150 clamped between $0 and $100.
Say -€5 clamped between €0 and €10.
Say 120% clamped between 0% and 100%.
"""
        self.assertEqual(
            run_output(src),
            [
                "7",
                "3",
                "$8",
                "€4",
                "12%",
                "4",
                "4",
                "$12.50",
                "€3",
                "15%",
                "10",
                "0",
                "4",
                "$100",
                "€0",
                "100%",
            ],
        )

        assert_refused(self, "Say the larger of 3 and $3.\n")
        assert_refused(self, "Say 5 clamped between $0 and $10.\n")
        assert_refused(self, 'Say the absolute value of "hi".\n')

        reversed_clamp = """
Try:
  Say 5 clamped between 10 and 0.
If that fails because of a bad number:
  Say "reversed-clamp".
"""
        self.assertEqual(run_output(reversed_clamp), ["reversed-clamp"])

    def test_rational_math_numerator_denominator_and_gcd(self):
        src = """
Let f be 10 / 15.
Say "{the numerator of f}/{the denominator of f}".
Let nf be -10 / 15.
Say "{the numerator of nf}/{the denominator of nf}".
Say "{the numerator of 5}/{the denominator of 5}".
Say "{the numerator of 0}/{the denominator of 0}".
Say the greatest common divisor of 24 and 36.
Say the greatest common divisor of -24 and 36.
Say the greatest common divisor of 0 and 15.
Say the greatest common divisor of 0 and 0.
Say the greatest common divisor of 7 and 13.
"""
        self.assertEqual(
            run_output(src),
            ["2/3", "-2/3", "5/1", "0/1", "12", "12", "15", "0", "1"],
        )

        assert_refused(self, "Say the numerator of $5.\n")
        assert_refused(self, "Say the denominator of 10%.\n")
        assert_refused(self, "Say the greatest common divisor of $4 and $6.\n")

        frac_gcd = """
Try:
  Say the greatest common divisor of 1.5 and 3.
If that fails because of a bad number:
  Say "non-whole-gcd".
"""
        self.assertEqual(run_output(frac_gcd), ["non-whole-gcd"])

    def test_is_whole_number_and_negation(self):
        src = """
If 5 is a whole number and 0 is a whole number and -4 is a whole number:
  Say "ints-yes".
If (6 / 3) is a whole number and (1 / 3 + 2 / 3) is a whole number:
  Say "reduced-yes".
If 2.5 is not a whole number and (1 / 3) is not a whole number:
  Say "fracs-no".
Say whether 4.0 is a whole number.
Say whether -0.5 is a whole number.
"""
        self.assertEqual(run_output(src), ["ints-yes", "reduced-yes", "fracs-no", "yes", "no"])

        assert_refused(self, 'If "5" is a whole number:\n  Say "no".\n')
        assert_refused(self, 'If $5 is a whole number:\n  Say "no".\n')

    def test_division_by_zero_variants(self):
        src = """
Try:
  Say 1 / 0.
If that fails because of a division by zero:
  Say "num-div0".
Try:
  Say $10 / 0.
If that fails because of a division by zero:
  Say "money-num-div0".
Try:
  Say $10 / $0.
If that fails because of a division by zero:
  Say "money-money-div0".
Try:
  Say 10% / 0.
If that fails because of a division by zero:
  Say "pct-num-div0".
Try:
  Say 10% / 0%.
If that fails because of a division by zero:
  Say "pct-pct-div0".
Let x be 10.
Try:
  Divide x by 0.
If that fails because of a division by zero:
  Say "mut-div0".
Try:
  If 10 is divisible by 0:
    Say "never".
If that fails because of a division by zero:
  Say "divisible-zero".
"""
        self.assertEqual(
            run_output(src),
            [
                "num-div0",
                "money-num-div0",
                "money-money-div0",
                "pct-num-div0",
                "pct-pct-div0",
                "mut-div0",
                "divisible-zero",
            ],
        )

    def test_or_else_beside_arithmetic_refused(self):
        for bad in (
            'Say "12" as a number or else 0 + 1.\n',
            'Say 1 + "12" as a number or else 0.\n',
            'Say "12" as a number or else 2 * 3.\n',
            'Say "12" as a number or else 10 / 2.\n',
            'Say "12" as a number or else 5 - 1.\n',
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

        good = """
Say ("12" as a number or else 0) + 1.
Say "bad" as a number or else (2 * 3).
"""
        self.assertEqual(run_output(good), ["13", "6"])

    def test_arithmetic_mutations_and_refusals(self):
        src = """
Let n be 10.
Add 5 to n.
Subtract 3 from n.
Multiply n by 2.
Divide n by 6.
Let m be $20.
Add $5 to m.
Subtract $10 from m.
Multiply m by 3.
Divide m by 5.
Let e be €40.
Add €10 to e.
Divide e by 2.
Say "{n}|{m}|{e}".
"""
        self.assertEqual(run_output(src), ["4|$9|€25"])

        assert_refused(self, "Let m be $10.\nAdd 5 to m.\n")
        assert_refused(self, "Let m be $10.\nMultiply m by $2.\n")
        assert_refused(self, "Let m be $10.\nAdd €5 to m.\n")
        assert_refused(self, "Let p be 10%.\nAdd 5 to p.\n")

    def test_clean_lint_on_math_and_currencies(self):
        src = """
BRL (written "R$") is a currency.
Let total be (0.1 + 0.2) * 10.
Let tax be 15% of €200.
Let usd tax be tax converted to USD at 1.1.
Let brl tax be usd tax converted to BRL at 5.
Let rem be the remainder of -7 divided by 2.
Let step be (7 / 2) rounded down.
Let clamped be step clamped between 0 and 10.
Say "{total}|{tax}|{usd tax}|{brl tax}|{rem}|{clamped}".
"""
        assert_clean_lint(self, src)
        self.assertEqual(run_output(src), ["3|€30|$33|R$165|1|3"])


if __name__ == "__main__":
    unittest.main()
