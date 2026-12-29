import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

BEST = """A clock has a ticks (number).
There is a clock called C whose ticks is 0.
Imagine best (number):
  The answer is 2.
"""


def run(source):
    said = []
    compile_source(source).run(out=said.append, simulated=True)
    return said


class ARealWaitIsNotDecidedByWhatWasImagined(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            run(BEST + source)
        self.assertIn("decides a real wait", caught.exception.message)

    def test_wait_for_an_imagined_time(self):
        self.refused('Wait for best * 1 millisecond.\nSay "x".\n')

    def test_wait_until_an_imagined_condition(self):
        self.refused('Wait until C\'s ticks is less than best.\nSay "x".\n')

    def test_wait_inside_an_imagined_condition(self):
        self.refused('If best is more than 1:\n  Wait for 1 millisecond.\nSay "x".\n')

    def test_every_until_an_imagined_condition(self):
        self.refused('Every 1 millisecond until C\'s ticks is at least best:\n  Say "t".\n')

    def test_a_time_limit(self):
        self.refused('Try within best * 1 second:\n  Say "x".\nIf that fails:\n  Say "y".\n')

    def test_handed_to_a_verb_that_waits_for_it(self):
        self.refused('To pause for a count (number):\n  Wait for count * 1 millisecond.\nPause for best.\n')

    def test_handed_on_to_a_verb_that_waits_for_it(self):
        self.refused('To pause for a count (number):\n  Wait for count * 1 millisecond.\n'
                     'To rest for a count (number):\n  Pause for count.\nRest for best.\n')

    def test_a_wait_inside_suppose_stays_refused_as_a_wait(self):
        with self.assertRaises(EnglishError) as caught:
            run(BEST + 'Suppose:\n  Wait for best * 1 millisecond.\nSay "x".\n')
        self.assertIn("cannot", caught.exception.message.replace("may not", "cannot"))

    def test_a_real_wait_beside_an_imagined_value_is_allowed(self):
        self.assertEqual(run(BEST + 'Wait for 1 millisecond.\nSay "x".\n'), ["x"])


if __name__ == "__main__":
    unittest.main()
