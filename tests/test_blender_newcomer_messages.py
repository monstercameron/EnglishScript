import unittest

from englishscript import EnglishError, compile_source


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return f'{error.message} {error.hint}'
    raise AssertionError('it compiled')


MOUSE = 'A mouse has a price (money).\nThere is a mouse called Ann whose price is $1.\n'


def loop_over(word):
    return MOUSE + f'For each batch of all {word} grouped by price:\n  Say the number of items in batch\'s items.\n'


class TheNumberOfDays(unittest.TestCase):
    def test_it_points_to_the_days_form(self):
        message = refusal('Say the number of days from the date "2026-01-01" to the date "2026-01-03".\n')
        self.assertIn('"the days from ... to ..."', message)

    def test_a_kind_called_day_is_still_counted(self):
        out = []
        compile_source('A day has a price (money).\nThere is a day called Mon whose price is $1.\n'
                       'Say the number of days.\n').run(out=out.append)
        self.assertEqual(out, ['1'])


class AnUnknownPluralInAGroupLoop(unittest.TestCase):
    def test_the_plural_is_named(self):
        message = refusal(loop_over('mice'))
        self.assertIn('I don\'t know the kind "mice".', message)
        self.assertIn('A mouse (plural mice) has', message)
        self.assertEqual(message, refusal(MOUSE + 'Say the number of mice.\n'))

    def test_another_word_lists_the_plurals(self):
        self.assertIn('written in the plural: mouses', refusal(loop_over('cats')))


PRICED = ('It is undecided how to work out the bulk price (number) for a count (number):\n'
          '  By halves, use the count * 2.\n  By thirds, use the count * 3.\nUntil decided, if they disagree:\n')


class AnUndecidedWayOfWorkingOut(unittest.TestCase):
    def test_a_name_that_could_be_put_back_says_what_to_do(self):
        source = PRICED + '  Say "They differ.".\nLet price be the bulk price for 1.\nSay price.\n'
        message = refusal(source)
        self.assertIn('without "Let", or do this inside a verb', message)

    def test_the_verb_it_suggests_runs(self):
        out = []
        compile_source(PRICED + '  Say "They differ.".\nTo show the price:\n  Let price be the bulk price for 1.\n'
                       '  Say price.\nShow the price.\nSay the bulk price for 0.\n').run(out=out.append)
        self.assertEqual(out, ['They differ.', '0'])

    def test_an_answer_among_the_waiting_steps(self):
        message = refusal(PRICED + '  The answer is 0.\nSay the bulk price for 0.\n')
        self.assertIn('give no answer', message)
        self.assertNotIn('belongs inside', message)


if __name__ == '__main__':
    unittest.main()
