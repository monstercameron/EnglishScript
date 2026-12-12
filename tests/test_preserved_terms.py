import unittest

from englishscript import EnglishError, compile_source


class DynamicPreservedTextTests(unittest.TestCase):
    def test_authored_text_value_and_literal_are_captured_and_revisions_stay_valid(self):
        source = '''EnglishScript 1.36.
Let order code be "SO-42".
Let draft be "ACME order SO-42 ships tomorrow".
Revise draft using "accuracy and clarity" up to 2 rounds preserving the order code and "ACME" and let polished (text) be the result.
Say polished.
'''
        replies = iter((
            "Use a specific date.",
            "ACME order SO-42 ships Friday.",
            "Shorten it further.",
            "The order ships Friday.",
        ))
        output = []
        compile_source(source).run(output.append, model=lambda *_: next(replies), testing=True)
        self.assertEqual(output, ["ACME order SO-42 ships Friday."])

    def test_private_text_value_cannot_be_sent_as_a_preservation_term(self):
        source = '''EnglishScript 1.36.
A ticket has a private reference (text).
There is a ticket called Request whose reference is "SO-42".
Let draft be "Ticket SO-42 is ready".
Revise draft using "clarity" up to 1 rounds preserving Request's reference and let polished (text) be the result.
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_revision_remains_opinion_and_cannot_be_established_as_verified_evidence(self):
        source = '''EnglishScript 1.36.
An order has a note (verified evidence of text, if any).
There is an order called Purchase.
Let order code be "SO-42".
Let draft be "ACME order SO-42 is ready".
Revise draft using "clarity" up to 1 rounds preserving the order code and let polished (text) be the result.
Establish Purchase's note using polished.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")

    def test_empty_dynamic_term_fails_before_calling_model(self):
        source = '''EnglishScript 1.36.
Let order code be "".
Let draft be "Draft".
Revise draft using "clarity" up to 1 rounds preserving the order code and let polished (text) be the result.
'''
        calls = []
        with self.assertRaisesRegex(EnglishError, "non-empty text"):
            compile_source(source).run(lambda _: None, model=lambda *args: calls.append(args), testing=True)
        self.assertEqual(calls, [])

    def test_non_text_value_is_rejected(self):
        source = '''EnglishScript 1.36.
Let quantity be 42.
Let draft be "There are 42 items".
Revise draft using "clarity" up to 1 rounds preserving the quantity and let polished (text) be the result.
'''
        with self.assertRaisesRegex(EnglishError, "required text"):
            compile_source(source)

    def test_preservation_parser_cannot_run_a_mutating_statement(self):
        source = '''EnglishScript 1.36.
Let draft be "Draft".
Let changes be 0.
To change the note:
  Add 1 to changes.
Revise draft using "clarity" up to 1 rounds preserving Change the note and let polished (text) be the result.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
