import unittest

from englishscript.compiler import compile_source

COUNTER = """Use the page library.
A drink is one of tea or coffee.
The prices give a cost (money) for a drink (drink):
  tea gives $2.
  coffee gives $3.
Let the till be $0.
Let the orders be an empty list of drinks.
There is a button called Buy whose label is "Buy".
Whenever Buy becomes pressed:
  Add the cost of the prices for tea to the till.
  Add tea to the orders.
"""


class PressingTwice(unittest.TestCase):
    def holds(self, body):
        report = compile_source(COUNTER + 'Example "x":\n' + body).test_report()
        self.assertEqual(report.refused, [])
        outcomes = [outcome for run in report.runs for outcome in run.outcomes]
        self.assertEqual([outcome.fact for outcome in outcomes if not outcome.held], [])
        self.assertTrue(outcomes)

    def test_two_presses_are_two_presses(self):
        self.holds("  Now Buy is pressed.\n  Now Buy is pressed.\n  Expect the till to be $4.\n"
                   "  Expect the number of items in the orders to be 2.\n")

    def test_presses_in_a_loop(self):
        self.holds("  Repeat 3 times:\n    Now Buy is pressed.\n  Expect the till to be $6.\n")

    def test_taking_the_press_away_in_between_still_works(self):
        self.holds("  Now Buy is pressed.\n  Now Buy is not pressed.\n  Now Buy is pressed.\n"
                   "  Expect the till to be $4.\n")


if __name__ == "__main__":
    unittest.main()
