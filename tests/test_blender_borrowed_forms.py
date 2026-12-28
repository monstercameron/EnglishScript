import unittest

from englishscript import EnglishError, compile_source


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.render()
    raise AssertionError('it compiled')


class FormsThatLookRight(unittest.TestCase):
    def test_the_minus_of_money_comes_before_the_sign(self):
        shown = refusal('Let spent be $-1,200.50.\n')
        self.assertIn('Write "-$1,200.50".', shown)
        self.assertNotIn('doesn\'t use "$"', shown)

    def test_a_total_over_each_thing_is_shown_how_to_be_written(self):
        start = 'A crate has a weight (number).\nThere is a crate called One whose weight is 12.\n'
        self.assertIn('the total of <value> for each <item> in <list>',
                      refusal(start + 'Say the total of each crate\'s weight in all crates.\n'))
        out = []
        compile_source(start + 'Say the total of crate\'s weight for each crate in all crates.\n').run(out=out.append)
        self.assertEqual(out, ['12'])

    def test_rounding_money_to_places_is_refused_before_it_runs(self):
        shown = refusal('Let spent be $5.\nSay spent rounded to 2 decimal places.\n')
        self.assertIn('rounded to the nearest $0.01', shown)
        self.assertNotIn('While running', shown)


if __name__ == '__main__':
    unittest.main()
