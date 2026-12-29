import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


TALLY = """Use structured English.
Let total be 0.

To count up, giving (number):
  On return:
    Expect total to have increased by 1.
"""

CATCH = """Use structured English.
Let total be 0.

A catch is one of caught or missed.

To attempt the catch, giving (catch):
  On return:
    If the result is caught:
      Expect total to have increased by 1.
    Otherwise:
      Expect total to be unchanged.
"""

CALL = """
Count up and let got be the result.
Say got.
"""


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class TestOnReturn(unittest.TestCase):
    def assert_checked(self, body):
        self.assertEqual(said(TALLY + body + CALL), ["1"])
        unchanged = body.replace("Add 1 to total.", "Add 2 to total.")
        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            said(TALLY + unchanged + CALL)

    def test_an_answer_is_checked(self):
        self.assert_checked("  Add 1 to total.\n  The answer is total.\n")

    def test_an_answer_after_a_comma_is_checked(self):
        for exit_ in ("  If total is more than 0, answer total.\n  The answer is 0.\n",
                      "  If total is more than 0, the answer is total.\n  Otherwise, the answer is 0.\n",
                      "  If total is more than 9, answer 0.\n  Otherwise, answer total.\n"):
            with self.subTest(exit_=exit_):
                self.assert_checked("  Add 1 to total.\n" + exit_)

    def test_a_stop_after_a_comma_is_checked(self):
        source = """Use structured English.
Let total be 0.

To bump the count:
  On return:
    Expect total to have increased by 1.
  Add 2 to total.
  If total is more than 100:
    Say "large".
  Otherwise, stop.

Bump the count.
"""
        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            said(source)
        self.assertEqual(said(source.replace("Add 2", "Add 1") + "Say total.\n"), ["1"])

    def test_the_result_is_what_the_verb_answers(self):
        call = "\nAttempt the catch and let first be the result.\nSay first.\n"
        self.assertEqual(said(CATCH + "  Add 1 to total.\n  The answer is caught.\n" + call), ["caught"])
        self.assertEqual(said(CATCH + "  The answer is missed.\n" + call), ["missed"])
        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            said(CATCH + "  The answer is caught.\n" + call)
        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            said(CATCH + "  Add 1 to total.\n  The answer is missed.\n" + call)

    def test_a_second_result_is_refused(self):
        with self.assertRaisesRegex(EnglishError, 'also has its own "result"'):
            compile_source(CATCH + "  Let the result (catch) be caught.\n  The answer is missed.\n")

    def test_on_return_stands_above_every_way_out(self):
        source = """Use structured English.
Let total be 0.

To count up, giving (number):
  If total is more than 0:
    The answer is 0.
  On return:
    Expect total to have increased by 1.
  Add 1 to total.
  The answer is total.
"""
        with self.assertRaisesRegex(EnglishError, 'Write "On return:" above'):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
