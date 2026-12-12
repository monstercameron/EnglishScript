import json
import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._grounded import _ground_field, _numeric_value_matches
from englishscript.runtime import RecordValue, using_currencies


class GroundedAmountTests(unittest.TestCase):
    currencies = {"USD": (chr(36), 2), "EUR": ("€", 2)}

    def matches(self, value, passage, type_="USD"):
        with using_currencies(self.currencies):
            return _numeric_value_matches(value, passage, type_, self.currencies)

    def test_sign_and_currency_are_part_of_the_grounded_amount(self):
        self.assertFalse(self.matches(Fraction(250), "-$250"))
        self.assertFalse(self.matches(Fraction(250), "EUR 250"))
        self.assertTrue(self.matches(Fraction(-250), "-$250"))
        self.assertTrue(self.matches(Fraction(250), "USD $250"))
        self.assertTrue(self.matches(Fraction(250), "+USD 250"))
        self.assertTrue(self.matches(Fraction(-250), "-USD 250"))
        self.assertTrue(self.matches(Fraction(1250), "$1,250.00"))

    def test_partial_malformed_and_conflicting_amounts_do_not_ground(self):
        for value, passage in (
            (Fraction(12), "$12,50"),
            (Fraction(50), "$12,50"),
            (Fraction(250), "EUR $250"),
            (Fraction(250), "$250 EUR"),
            (Fraction(250), "USD -250"),
            (Fraction(250), "EUR USD 250"),
            (Fraction(250), "250 USD EUR"),
            (Fraction(-250), "$+250"),
            (Fraction(250), "$-250"),
        ):
            with self.subTest(value=value, passage=passage):
                self.assertFalse(self.matches(value, passage))

    def test_exact_quote_boundaries_preserve_punctuation_and_reject_clipped_amounts(self):
        def candidate(value, passage, start):
            return RecordValue("extraction request", (("value", value), ("passage", passage), ("start", start)))

        valid, complaint = _ground_field(
            candidate(Fraction(250), "$250", 15), "Item 2 amount $250.", "amount", "USD", self.currencies,
        )
        self.assertIsNone(complaint)
        self.assertEqual(valid.field("start"), 15)
        self.assertEqual(valid.field("end"), 18)
        for source, passage, start in (
            ("Total was -$250.", "$250", 12),
            ("Total was EUR 250.", "250", 15),
            ("Total was $250.00.", "$250", 11),
        ):
            with self.subTest(source=source, passage=passage):
                grounded, complaint = _ground_field(
                    candidate(Fraction(250), passage, start), source, "amount", "USD", self.currencies,
                )
                self.assertIsNone(grounded)
                self.assertIn("cuts through", complaint)

    def test_oversized_numeric_text_is_rejected_without_parsing_failure(self):
        self.assertFalse(self.matches(Fraction(1), "9" * 5000))
        self.assertFalse(self.matches(Fraction(1), "1" * 5000))
    def test_extract_grounds_amount_and_normalizes_written_date_through_language(self):
        source = '''EnglishScript 1.15.
An invoice info is a record with:
  an amount (USD).
  a due date (date).
Let raw be "Invoice for $1,250.00, due May 3rd, 2026.".
Extract an invoice info from raw and let found be the result.
Say "{found's amount's value}|{found's amount's passage}|{found's due date's value}".
'''

        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps({
                    "amount": {"value": "1250", "passage": "$1,250.00", "start": 13},
                    "due date": {"value": "2026-05-03", "passage": "May 3rd, 2026", "start": 35},
                })

        output = []
        compile_source(source).run(out=output.append, model=Model())
        self.assertEqual(output, ["$1,250|$1,250.00|2026-05-03"])


if __name__ == "__main__":
    unittest.main()
