import unittest

from englishscript import EnglishError, compile_source


class LibraryEffectTests(unittest.TestCase):
    def test_library_write_cannot_be_hidden_behind_an_authored_verb(self):
        source = '''A person has a title (text).
There is a person called Alice whose title is "Lead".
Use the decisions library.
To create review:
  Request approval for "Laptop purchase" from "manager" with "Approve?" within 3 days as "request-1".
Ask the model "Should this be approved?" and let proposal (text) be the reply, allowing up to 1 call, allowing changes under Alice, to:
  Create review.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "capability")
        self.assertIn("files", str(caught.exception).lower())

    def test_library_value_with_external_read_cannot_be_a_model_tool(self):
        source = '''Use the decisions library.
Ask the model "What decision was recorded?" and let proposal (text) be the reply, allowing up to 1 call to:
  Work out the recorded decision for a request id.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "capability")
        self.assertIn("outside state", str(caught.exception).lower())

    def test_pure_workout_remains_available_as_a_model_tool(self):
        source = (
            "To work out the fee (USD) for a weight (number):\n"
            "  The answer is $5 + $2 * the weight.\n"
            'Ask the model "Quote" and let quote (USD) be the reply, allowing up to 1 call to:\n'
            "  Work out the fee for a weight.\n"
        )
        program = compile_source(source)
        self.assertIsNotNone(program)


if __name__ == "__main__":
    unittest.main()
