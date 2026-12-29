import unittest

from englishscript import EnglishError, compile_source


def said(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True, seed=1)
    return out


class SomeBeforeAListGivenToAVerb(unittest.TestCase):
    def test_it_is_the_article_of_a_plural_name(self):
        self.assertEqual(said('''To tally some scores (list of numbers):
  Say the total of the scores.
Let marks be a list of 2 and 3.
Tally marks.
'''), ['5'])
        self.assertEqual(said('''To pool some scores (list of numbers) with some bonuses (list of numbers):
  Say the total of the scores plus the total of the bonuses.
Pool (a list of 1 and 2) with (a list of 3).
'''), ['6'])
        self.assertEqual(said('''To work out the sum (number) of some scores (list of numbers):
  The answer is the total of the scores.
Say the sum of (a list of 4 and 5).
'''), ['9'])

    def test_a_list_of_a_kind_takes_a_name_that_is_not_all_of_them(self):
        kind = 'A locker has a size (number).\n'
        for heading, offered in (('To count the lockers (list of lockers):', 'some chosen lockers (list of lockers)'),
                                 ('To count some lockers (list of lockers):', 'chosen lockers')):
            with self.assertRaises(EnglishError) as refused:
                compile_source(kind + heading + '\n  Say "x".\n')
            self.assertIn(offered, f'{refused.exception.message} {refused.exception.hint}')
        self.assertEqual(said(kind + '''To count some chosen lockers (list of lockers):
  Say "{the number of items in the chosen lockers}".
Let spare be an empty list of lockers.
Count spare.
'''), ['0'])


if __name__ == '__main__':
    unittest.main()
