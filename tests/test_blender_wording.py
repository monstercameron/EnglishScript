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


class RefusalsSayWhatToDo(unittest.TestCase):
    def test_a_limit_on_a_list_that_is_no_property(self):
        self.assertIn('A limit belongs to a list that is a property',
                      refusal('Let seen be an empty list of at most 3 distinct text.\n'))

    def test_a_plural_name_for_a_list_given_to_a_verb(self):
        heading = 'A locker has a size (number).\nTo count some lockers (list of lockers):\n  Say "x".\n'
        self.assertIn('"a batch (list of lockers)"', refusal(heading))
        self.assertEqual(said('''A locker has a size (number).
To count a batch (list of lockers):
  Say "{the number of items in the batch}".
Let spare be an empty list of lockers.
Count spare.
'''), ['0'])

    def test_a_new_thing_written_in_the_middle_of_a_sentence(self):
        program = '''A parcel has a destination (text).
Let manifest be an empty list of parcels.
Add a parcel whose destination is "Leeds" to manifest.
'''
        self.assertIn('A new thing can only be made', refusal(program))

    def test_a_relation_worded_with_is(self):
        kind = 'A customer has a nickname (text).\n'
        body = '  c\'s nickname is d\'s nickname.\n'
        self.assertIn("can't include", refusal(kind + 'A customer (c) is twinned with a customer (d) when:\n' + body))
        self.assertEqual(said(kind + '''There is a customer called Ann whose nickname is "Al".
There is a customer called Bo whose nickname is "Al".
A customer (c) mirrors a customer (d) when:
''' + body + 'If Ann mirrors Bo:\n  Say "yes".\n'), ['yes'])

    def test_which_cases_count_as_every_path(self):
        self.assertEqual(said('''A mood is one of glad or grumpy.
To work out the word (text) for a mood (mood):
  Depending on the mood:
    For glad:
      The answer is "y".
    For grumpy:
      The answer is "n".
Say the word for glad.
'''), ['y'])
        self.assertIn('Not every path', refusal('''To work out the size (text) for a count (number):
  Depending on the count:
    For less than 3:
      The answer is "small".
    For at least 3:
      The answer is "big".
Say the size for 4.
'''))

    def test_a_history_read_as_of_a_name_or_today(self):
        for when in ('d', 'today'):
            message = refusal(LEDGER + f'Let d be the date "2025-01-01".\nSay Ann\'s credit as of {when}.\n')
            self.assertIn('as of a written date', message)
        self.assertEqual(said(LEDGER + 'Say (Ann\'s credit as of the date "2026-01-01" or else $0).\n'), ['$20'])

    def test_a_history_read_in_the_middle_of_a_sentence(self):
        message = refusal(LEDGER + 'If Ann\'s credit as of the date "2025-01-01" is more than $1:\n  Say "y".\n')
        self.assertIn('goes in brackets', message)
        self.assertEqual(said(LEDGER + '''If (Ann's credit as of the date "2026-01-01" or else $0) is more than $1:
  Say "y".
'''), ['y'])


if __name__ == '__main__':
    unittest.main()
