import unittest

from englishscript.describe import analyze_questions


class CompiledOptionalLookupQuestionTests(unittest.TestCase):
    def questions(self, source):
        return analyze_questions(source, name="lookup.english")

    def test_missing_map_entry_without_a_fallback_is_questioned(self):
        source = (
            "Let prices be an empty map from text to number.\n"
            'Let price be the entry for "missing" in prices.\n'
        )

        questions = self.questions(source)

        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["check"], "unhandled_optional_lookup")
        self.assertEqual(questions[0]["line"], 2)
        self.assertEqual(questions[0]["evidence"], source.splitlines()[1])
        self.assertIn("no entry", questions[0]["question"])

    def test_map_lookup_with_an_or_else_value_is_handled(self):
        source = (
            "Let prices be an empty map from text to number.\n"
            'Let price be the entry for "missing" in prices or else 0.\n'
        )

        self.assertEqual(self.questions(source), [])

    def test_words_that_look_like_a_lookup_in_text_are_not_questioned(self):
        source = (
            "Let prices be an empty map from text to number.\n"
            'Say "the entry for missing in prices".\n'
        )

        self.assertEqual(self.questions(source), [])


if __name__ == "__main__":
    unittest.main()
