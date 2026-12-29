import unittest

from englishscript import EnglishError, compile_source


SHARES = '''This chapter shares only yardstick.
'''
YARDSTICK = '''Let yardstick be 1.
'''
PRICE = '''Imagine ideal (USD):
  The answer is $42.
'''


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class PrivateVariables(unittest.TestCase):
    """A "shares" line keeps the other variables of its file private, which changes where they are kept."""

    def both(self, body, head=''):
        return [head + YARDSTICK + body, SHARES + head + YARDSTICK + body]

    def assert_says(self, body, expected, head=''):
        for source in self.both(body, head):
            self.assertEqual(run(source), expected, source)

    def assert_refused(self, body, word, head=''):
        for source in self.both(body, head):
            with self.assertRaises(EnglishError, msg=source) as caught:
                compile_source(source)
            self.assertIn(word, caught.exception.message.lower(), source)

    def test_an_imagined_value_stays_out_of_real_state(self):
        self.assert_refused('Let total be $0.\n' + PRICE + 'Set total to ideal.\n', 'imagined')
        self.assert_refused('There is an account called Alice whose balance is $100.\n' + PRICE
                            + "Set Alice's balance to ideal.\n", 'imagined',
                            head='An account has a balance (USD).\n')
        self.assert_refused('Let total be $0.\nTo stash an amount (money):\n  Set total to the amount.\n'
                            + PRICE + 'Stash ideal.\n', 'imagined')

    def test_an_imagined_value_stays_out_of_a_history(self):
        source = ('Use structured English.\nA worker has a historical pay (money).\n'
                  "There is a worker called Bob whose pay is $0.\n" + PRICE
                  + 'Set Bob\'s pay to ideal, effective on the date "2025-01-01", recorded on the date "2025-01-01".\n')
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('imagined', caught.exception.message.lower())

    def test_an_adapted_value_can_be_stored(self):
        self.assert_says('Let total be 0.\nImagine ideal (number):\n  The answer is 7.\n'
                         'Adapt ideal to reality and let safe be the result where:\n  Safe is at most 5.\n'
                         'Set total to safe.\nSay total.\n', ['5'])

    def test_a_verb_result_can_be_named(self):
        self.assert_says('To double a n (number), giving (number):\n  The answer is n * 2.\n'
                         'Double 4 and let doubled be the result.\nSay doubled.\n', ['8'])

    def test_the_table_of_names_answers_to_the_name_as_well_as_the_slot(self):
        table = compile_source(SHARES + YARDSTICK + 'Let total be 4.\nSay total.\n').compiler.globals.names
        slot = next(slot for slot, binding in table.items() if binding.name == 'total')
        self.assertNotEqual(slot, 'total')
        self.assertIn('total', table)
        self.assertIs(table.get('total'), table[slot])
        self.assertIs(table['total'], table[slot])
        self.assertNotIn('sum', table)

    def test_a_private_variable_can_be_kept(self):
        start = 'Let celsius be 10.\nLet fahrenheit be 50.\n'
        self.assert_says(start + 'Keep fahrenheit as celsius times 9 / 5 plus 32.\n'
                         'Set celsius to 20.\nSay fahrenheit.\n', ['68'])
        self.assert_says(start + 'Keep fahrenheit as celsius times 9 / 5 plus 32, flowing in both directions.\n'
                         'Set fahrenheit to 212.\nSay celsius.\n', ['100'])
        self.assert_says('Let price be 10.\nLet tax be 1.\nLet total be 11.\n'
                         'Keep total as price plus tax, flowing in both directions, adjusting price and preserving tax.\n'
                         'Set total to 20.\nSay price.\nSay tax.\n', ['19', '1'])
        self.assert_refused(start + 'Keep fahrenheit as celsius plus 32.\nKeep fahrenheit as celsius plus 3.\n',
                            '"fahrenheit" is already kept')


if __name__ == "__main__":
    unittest.main()
