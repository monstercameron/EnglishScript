import unittest

from englishscript import EnglishError, compile_source
from englishscript._amount_forms import codes, lower
from englishscript._structured import unfold


class AmountFormsTests(unittest.TestCase):
    def test_errors_use_the_declared_types(self):
        declarations = '''Use structured English.
A mass amount is a whole number of grams.
A distance amount is a whole number of metres.
Let total be 1 grams.
'''
        for statement in ["Set total to 3 metres.", "Say total + 3 metres.", "If total is 3 metres:\n  Say total."]:
            with self.subTest(statement=statement), self.assertRaises(EnglishError) as caught:
                compile_source(declarations + statement + "\n")
            self.assertIn("mass amount", caught.exception.message)
            self.assertIn("distance amount", caught.exception.message)
            self.assertNotIn("converted to", caught.exception.message)

    def compile_structured(self, source):
        expanded = unfold(source)
        return compile_source(lower(expanded, expanded))

    def test_generic_amount_literals_arithmetic_and_numeric_bridges(self):
        source = '''Use structured English.
A distance amount is a whole number of metres.
A mass amount is a whole number of grams.
A sample has:
  A distance (distance amount).
  A mass (mass amount).
There is a sample called Ada whose distance is 3,000 metres and whose mass is 20 grams.
Let the increased mass be Ada's mass + 5 grams.
Say "{Ada's distance / 1 metres}|{the increased mass / 1 grams}".
'''
        program = self.compile_structured(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["3,000|25"])

    def test_cross_unit_arithmetic_is_refused(self):
        source = '''Use structured English.
A distance amount is a whole number of metres.
A mass amount is a whole number of grams.
Say 3 metres + 1 grams.
'''
        with self.assertRaises(EnglishError):
            self.compile_structured(source)

    def test_codes_are_generic_and_avoid_declared_currency_codes(self):
        declarations = unfold('''Use structured English.
A distance amount is a whole number of metres.
XQYZA with 0 decimal places is a currency.
''')
        generated = codes(declarations)
        self.assertEqual(set(generated), {"distance amount"})
        self.assertNotEqual(generated["distance amount"], "XQYZA")
        self.assertEqual(len(generated["distance amount"]), 5)

    def test_unfolded_project_declaration_can_come_from_another_chapter(self):
        declarations = unfold('''Use structured English.
A distance amount is a whole number of metres.
''')
        chapter = unfold('''Use structured English.
To work out zero distance (distance amount):
  The answer is 0 metres.
''')
        lowered = lower(chapter, declarations)
        self.assertIn(f"0 {codes(declarations)['distance amount']}", lowered)
        self.assertNotIn("0 metres.", lowered)


if __name__ == "__main__":
    unittest.main()
