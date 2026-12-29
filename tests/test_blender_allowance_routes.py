import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source


CHARGE = '''To charge one dollar:
  This verb spends $1.
  Say "charged".
'''

LAMP = '''A lamp has a level (number).
A lamp is bright when its level is more than 3.
Let desk be a new lamp whose level is 0.
'''


def run(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


class AllowanceRouteTests(unittest.TestCase):
    def refused(self, source, words="only $0.50 remains"):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertIn(words, caught.exception.message)

    def test_a_verb_performed_by_another_verb_pays(self):
        self.refused(CHARGE + '''To run an action (verb taking nothing):
  Perform the action.
Within an allowance of $0.50:
  Run the verb charge one dollar.
''')

    def test_a_verb_held_by_a_record_pays(self):
        self.refused(CHARGE + '''A button has a job (verb taking nothing).
Let start be a new button whose job is the verb charge one dollar.
Within an allowance of $0.50:
  Perform start's job.
''', "exceeds this allowance ($0.50)")

    def test_a_charge_made_by_a_reaction_pays(self):
        self.refused(LAMP + CHARGE + '''Whenever a lamp becomes bright:
  Charge one dollar.
Within an allowance of $0.50:
  Set the desk's level to 5.
''')

    def test_a_delayed_reaction_pays(self):
        output = run(LAMP + CHARGE + '''Whenever a lamp's level changes, after 1 second of stillness:
  Charge one dollar.
Within an allowance of $0.50:
  Set the desk's level to 5.
Wait for 2 seconds.
''')
        self.assertNotIn("charged", output)
        self.assertIn("only $0.50 remains", output[0])

    def test_a_charge_on_a_conditional_path_pays(self):
        self.refused(CHARGE + '''Within an allowance of $0.50:
  If 2 is more than 1:
    Charge one dollar.
''')

    def test_charges_through_perform_add_up(self):
        source = '''To charge an amount (money):
  This verb spends the amount.
  Say "charged".
Let action be the verb charge.
Within an allowance of $1:
  Perform action with $0.75.
  Perform action with $0.75.
'''
        output = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=output.append)
        self.assertEqual(output, ["charged"])
        self.assertIn("only $0.25 remains", caught.exception.message)

    def test_a_performed_charge_is_counted_before_the_run(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(CHARGE + '''Let action be the verb charge one dollar.
Within an allowance of $1.50:
  Perform action.
  Perform action.
''')
        self.assertIn("declared charges total $2.00", caught.exception.message)

    def test_charges_draw_down_a_named_allowance(self):
        output = []
        world = compile_source(CHARGE + '''An allowance called Monthly has a limit of $1.50.
Within an allowance of $1 from Monthly:
  Charge one dollar.
Try:
  Within an allowance of $1 from Monthly:
    Charge one dollar.
If that fails because of an exhausted allowance:
  Say "stopped".
''').run(out=output.append)
        self.assertEqual(output, ["charged", "stopped"])
        self.assertEqual(world.external_spend[("named-allowance", "monthly")], Fraction(1))

    def test_a_charge_in_another_currency_is_refused(self):
        self.refused('''To charge:
  This verb spends €1.
  Say "charged".
Within an allowance of $5:
  Charge.
''', "an allowance in USD cannot cover")

    def test_a_charge_outside_any_allowance_is_free_to_run(self):
        self.assertEqual(run(CHARGE + "Let action be the verb charge one dollar.\nPerform action.\n"), ["charged"])


if __name__ == "__main__":
    unittest.main()
