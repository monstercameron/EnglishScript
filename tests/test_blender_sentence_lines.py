"""A sentence that is carried out as others keeps its own line in every message."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

START = ('EnglishScript 1.34.\nLet raw be "next Tuesday".\nLet chosen (date, if any) be nothing.\n'
         'Suppose:\n  Try:\n    {}\n  If that fails:\n    Say "f".\n')


class SentenceLines(unittest.TestCase):
    def test_the_line_is_the_one_written(self):
        for sentence in ("Interpret raw as a date using a model and set chosen to the result.",
                         "Interpret raw as a date using a model and let found be the result.",
                         "Confirm raw with the user."):
            with self.subTest(sentence), self.assertRaises(EnglishError) as caught:
                compile_source(START.format(sentence))
            self.assertIn("found on line 6", caught.exception.message)
            self.assertEqual(caught.exception.line.number, 6)
            self.assertEqual(caught.exception.line.text.strip(), sentence)


if __name__ == "__main__":
    unittest.main()
