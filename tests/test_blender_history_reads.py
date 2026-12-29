import unittest

from englishscript import EnglishError, compile_source

LEDGER = '''Use structured English.
A customer has a historical credit (money).
There is a customer called Ann whose credit is $5.
Set Ann's credit to $20, effective on the date "2024-01-02".
'''


def said(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True, seed=1)
    return out


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return f'{error.message} {error.hint}'
    raise AssertionError('it compiled')


class ReadingAHistoricalValue(unittest.TestCase):
    def test_a_value_that_is_only_read_can_be_added_elsewhere(self):
        self.assertEqual(said(LEDGER + '''Let pay be $1.
Add Ann's credit to pay.
Let pays be an empty list of money.
Add Ann's credit to pays.
Say "{pay}".
Say the total of pays.
'''), ['$21', '$20'])

    def test_it_can_be_taken_from_something_else(self):
        self.assertEqual(said(LEDGER + '''Let pay be $30.
Subtract Ann's credit from pay.
Say "{pay}".
'''), ['$10'])

    def test_changing_it_without_a_date_is_still_refused(self):
        for sentence in ("Add $1 to Ann's credit.", "Subtract $1 from Ann's credit.", "Increase Ann's credit by $1."):
            self.assertIn('unsupported', refusal(LEDGER + sentence + '\n'), sentence)

    def test_the_form_offered_for_a_missing_comma_compiles(self):
        message = refusal(LEDGER + '''Set Ann's credit to $30 effective on the date "2024-02-02".
''')
        offered = 'Set Ann\'s credit to $30, effective on the date "2024-02-02".'
        self.assertIn(offered, message)
        self.assertEqual(said(LEDGER + offered + '\nSay Ann\'s credit as of the date "2024-03-01".\n'), ['$30'])

    def test_a_refusal_about_a_private_one_names_the_property_and_no_generated_record(self):
        message = refusal('''Use structured English.
A customer has a private historical code (number).
A board has a mark (number).
There is a board called Wall whose mark is 0.
There is a customer called Ann whose code is 1.
Set Ann's code to 4321, effective on the date "2025-01-01".
Let s be Ann's code as of the date "2025-01-02" or else 0.
Set Wall's mark to s.
''')
        self.assertIn("customer's private code", message)
        self.assertNotIn('history entry', message)


class ADateHeldOrWorkedOut(unittest.TestCase):
    start = '''Use structured English.
A customer has a historical credit (money).
There is a customer called Ann whose credit is $5.
Let the evening be the date "2024-01-02".
'''

    def test_a_change_and_a_reading_take_a_name_or_today(self):
        for day in ('the evening', 'today'):
            self.assertEqual(said(self.start + f'''Set Ann's credit to $20, effective on {day}.
Say Ann's credit as of {day}.
Let x be Ann's credit as of {day} or else $0.
Say x.
Say (Ann's credit as of {day} or else $0).
'''), ['$20', '$20', '$20'], day)

    def test_a_verb_can_be_given_the_date(self):
        self.assertEqual(said(self.start + '''To book a sum (money) on a day (date):
  Set Ann's credit to the sum, effective on the day, by "till".
Book $7 on the evening.
Say Ann's credit as of the evening.
'''), ['$7'])

    def test_a_date_can_be_worked_out(self):
        self.assertEqual(said(self.start + '''Set Ann's credit to $20, effective on 2 days after the evening.
Say (Ann's credit as of 1 day after the evening or else $0).
Say (Ann's credit as of 3 days after the evening or else $0).
'''), ['$0', '$20'])

    def test_a_reading_filled_into_said_text(self):
        self.assertEqual(said(self.start + '''Set Ann's credit to $20, effective on the evening.
Say "Then: {(Ann's credit as of the evening or else $0)}, now {(Ann's credit as of today or else $0)}".
'''), ['Then: $20, now $20'])

    def test_said_words_about_a_date_stay_words(self):
        self.assertEqual(said(self.start + 'Say "Ask for Ann\'s credit as of the evening.".\n'),
                         ["Ask for Ann's credit as of the evening."])

    def test_a_date_nobody_named_is_pointed_at_where_it_is_written(self):
        with self.assertRaises(EnglishError) as refused:
            compile_source(self.start + 'Set Ann\'s credit to $20, effective on the nonsense.\n')
        shown = refused.exception.render()
        self.assertIn('line 5', shown)
        self.assertIn('Set Ann\'s credit to $20, effective on the nonsense.', shown)


if __name__ == '__main__':
    unittest.main()
