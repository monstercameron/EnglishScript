import unittest

from englishscript import EnglishError, compile_source


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return f'{error.message} {error.hint}'
    raise AssertionError('it compiled')


def size(*bands, subject='a count (number)', name='count', ask=()):
    rows = ''.join(f'    For {band}:\n      The answer is "{k}".\n' for k, band in enumerate(bands))
    asked = ''.join(f'Say the size for {value}.\n' for value in ask)
    return (f'To work out the size (text) for {subject}:\n'
            f'  Depending on the {name}, covering every case:\n{rows}{asked}')


class BandsThatCoverEveryNumber(unittest.TestCase):
    def test_bands_that_leave_nothing_out(self):
        source = size('less than 5', '5 to 10', 'more than 10', ask=(-3, 5, 10, 11))
        self.assertEqual(said(source), ['0', '1', '1', '2'])

    def test_money_and_a_promise_about_the_answer(self):
        source = size('less than $5', 'at least $5', subject='a sum (money)', name='sum', ask=('$5',))
        source = source.replace('(money):\n', '(money):\n  By the end, the answer is "0" or the answer is "1".\n')
        self.assertEqual(said(source), ['1'])

    def test_a_single_number_left_between_two_open_bands(self):
        self.assertEqual(said(size('less than 0 or more than 0', '0', ask=(0,))), ['1'])

    def test_the_bands_left_out_are_named(self):
        message = refusal(size('0 to 4', '5 to 10'))
        self.assertIn('These choices are missing: less than 0; more than 4 and less than 5; more than 10.', message)
        self.assertIn('Change a case beside the gap', message)

    def test_one_number_left_out_is_offered_as_a_case(self):
        message = refusal(size('less than 5', 'more than 5'))
        self.assertIn('These choices are missing: 5.', message)
        self.assertIn('For 5:', message)

    def test_a_band_beside_a_set_of_choices(self):
        source = ('A tier is one of gold or silver.\n'
                  'To work out the size (text) for a count (number) against a rank (tier):\n'
                  '  Depending on the count and the rank, covering every case:\n'
                  '    For less than 5 and anything:\n      The answer is "small".\n'
                  '    For at least 5 and gold:\n      The answer is "large".\n')
        self.assertIn('These choices are missing: at least 5 and silver.', refusal(source))
        whole = source + '    For at least 5 and silver:\n      The answer is "middle".\n'
        self.assertEqual(said(whole + 'Say the size for 7 against silver.\n'), ['middle'])

    def test_two_cases_may_not_take_one_number(self):
        for bands in (('less than 5', 'at least 4'), ('0 to 5', '5 to 9'), ('anything', '3')):
            self.assertIn('an earlier case already takes part of this one', refusal(size(*bands)), bands)

    def test_values_with_no_bands_are_still_refused(self):
        for subject, name, bands in (('a label (text)', 'label', ('"a"',)),
                                     ('a day (date)', 'day', ('before the date "2026-01-01"',
                                                             'at least the date "2026-01-01"'))):
            self.assertIn('needs values that can all be listed', refusal(size(*bands, subject=subject, name=name)))


if __name__ == '__main__':
    unittest.main()
