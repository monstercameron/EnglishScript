import unittest

from englishscript import EnglishError, compile_source


class CapturedSemanticInvariantTests(unittest.TestCase):
    prefix = '''EnglishScript 1.13.
Before running, let required code always be "PRIVATE-ORD-42".
A customer response is text where:
  it must contain the value of required code.
  it should be respectful (at least 85%).
'''

    def test_captured_text_hard_rule_checks_construction_and_writes(self):
        output = []
        source = self.prefix + '''Let response (customer response) be "We received PRIVATE-ORD-42.".
Say response.
'''
        compile_source(source).run(output.append)
        self.assertEqual(output, ["We received PRIVATE-ORD-42."])

        with self.assertRaises(EnglishError) as caught:
            compile_source(self.prefix + '''Let response (customer response) be "We got your order.".
''')
        self.assertIn("does not fit", caught.exception.message)
        self.assertNotIn("PRIVATE-ORD-42", str(caught.exception))

        source = self.prefix + '''Let response (customer response) be "We received PRIVATE-ORD-42.".
Let replacement be "We got your order.".
Set response to replacement.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda _: None)
        self.assertIn("does not fit", caught.exception.message)
        self.assertNotIn("PRIVATE-ORD-42", str(caught.exception))

    def test_missing_or_mutable_context_is_rejected_at_type_declaration(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('''EnglishScript 1.13.
A customer response is text where:
  it must contain the value of missing code.
''')
        self.assertNotIn("PRIVATE-ORD-42", str(caught.exception))

        with self.assertRaises(EnglishError) as caught:
            compile_source('''EnglishScript 1.13.
Let required code be "ORD-42".
A customer response is text where:
  it must contain the value of required code.
''')
        self.assertIn("must be fixed text", caught.exception.message)

    def test_context_must_be_text(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('''EnglishScript 1.13.
Before running, let required code always be 42.
A customer response is text where:
  it must contain the value of required code.
''')
        self.assertIn("must be fixed text", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
