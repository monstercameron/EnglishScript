import unittest

from englishscript import EnglishError, compile_source

START = '''A turn is a whole number from 1 through 2.
A first turn is a turn that is at most 1.
The chart gives a size (number) for a turn (turn):
  1 gives 5.
'''
FULL = START + "  2 gives 6.\n"


def run(source):
    said = []
    compile_source(source).run(said.append)
    return said


class WholeNumberTables(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(words, caught.exception.render())

    def test_a_row_for_every_number_needs_no_check(self):
        self.assertEqual(run(FULL + "To show a turn (turn):\n  Say the chart for the turn + 1.\nShow 1.\nShow 2.\n"),
                         ["6", "7"])
        self.assertEqual(run(FULL + "To show a one (first turn):\n  Say the chart for the one + 1.\nShow 1.\n"), ["6"])
        self.assertEqual(run(FULL + "Say the chart for 2 + 1.\n"), ["7"])

    def test_a_number_that_may_lie_outside_needs_the_check(self):
        self.refused(FULL + "Say the chart for 3 + 1.\n", "The chart for 3 may be nothing.")
        self.refused(FULL + "To show a turn (turn):\n  Say the chart for (the turn + 1) + 1.\nShow 2.\n", "may be nothing")
        self.assertEqual(run(FULL + 'Let the spot be 3.\nIf the chart for the spot is nothing:\n  Say "none".\n'
                                    "Say (the chart for the spot or else 9).\n"), ["none", "9"])

    def test_a_promise_counts_a_number_outside(self):
        self.refused(FULL + '''To halve a part (number):
  This verb works only when the part is at least 0.
  Say the part / 2.
To test a spot (number):
  If the chart for the spot is nothing:
    Halve -1.
Test 3.
''', "Halve works only when")

    def test_the_missing_row_is_named(self):
        self.refused(START + "To show a turn (turn):\n  Say the chart for the turn + 1.\nShow 1.\n", "no row for 2")

    def test_a_kind_is_not_offered_to_set(self):
        self.refused("A crossing has a fog (number).\nLet the crossing be a new crossing whose fog is 1.\n",
                     '"A crossing" is a kind, so choose another name, such as "the first crossing".')

    def test_the_plural_of_a_kind_is_not_called_a_kind(self):
        self.refused("A crossing has a fog (number).\nLet the crossings be an empty list of crossings.\n",
                     '"Crossings" are things of a kind, so choose another name, such as "the chosen crossings".')


if __name__ == "__main__":
    unittest.main()
