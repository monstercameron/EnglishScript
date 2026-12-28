import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

CHARGE = """To charge a delay (number), giving (money):
  This verb may be rewritten.
  This verb works only when the delay is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is $1 * the delay.

A revision called half for charge:
  The answer is {answer}.
"""


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error
    raise AssertionError("not refused")


class MistakesInARevision(unittest.TestCase):
    def test_the_sentence_and_its_hint_are_shown(self):
        source = CHARGE.format(answer="the smaller of $1 * the delay and $5")
        error = refusal(source)
        self.assertEqual(error.line.text.strip(), "The answer is the smaller of $1 * the delay and $5.")
        self.assertEqual(error.line.number, source.splitlines().index("  " + error.line.text.strip()) + 1)
        self.assertIn("(", error.hint or "")


if __name__ == "__main__":
    unittest.main()
