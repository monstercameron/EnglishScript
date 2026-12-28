import os
import tempfile
import unittest

from englishscript import EnglishError, compile_source, lint


def said(source, **options):
    out = []
    compile_source(source, **options).run(out=out.append)
    return out


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return f'{error.message} {error.hint}'
    raise AssertionError('it compiled')


STALLS = ('A stall has a price (money).\nA stall can be lit.\n'
          'There is a lit stall called One whose price is $3.\nThere is a stall called Two whose price is $5.\n')


class ThatIsReadsAsWhereItIs(unittest.TestCase):
    def test_wherever_a_group_takes_a_filter(self):
        source = STALLS + (
            'Say the number of stalls that are lit.\n'
            'Say the number of items in all stalls that are not lit.\n'
            'Say the total price of all stalls that are lit.\n'
            'Let dark be all stalls that are not lit.\n'
            'Say the number of items in dark.\n'
            'For each stall that is not lit:\n  Say the stall\'s price.\n'
            'For each stall in all stalls that are lit:\n  Say the stall\'s price.\n'
            'Say the total of stall\'s price for each stall in all stalls that are lit.\n'
            'For each batch of all stalls that are lit grouped by price:\n  Say the number of items in batch\'s items.\n')
        self.assertEqual(said(source), ['1', '1', '$3', '1', '$5', '$3', '$3', '1'])
        self.assertEqual(list(lint(source)), [])

    def test_on_a_list_already_made(self):
        source = STALLS + ('Let both be all stalls.\nLet dark be both that are not lit.\n'
                           'For each stall in dark:\n  Say the stall\'s price.\n'
                           'Say the number of items in (both that are lit).\n')
        self.assertEqual(said(source), ['$5', '1'])

    def test_followed_by_whose(self):
        source = STALLS + ('Say the number of stalls that are lit and whose price is $3.\n'
                           'Say the number of stalls that are lit and whose price is $5.\n')
        self.assertEqual(said(source), ['1', '0'])

    def test_in_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'market.english'), 'w') as file:
                file.write('A stall has a price (money).\nA stall can be lit.\n'
                           'To work out the dark count (number):\n  The answer is the number of stalls that are not lit.\n')
            source = ('Use the market chapter.\nThere is a stall called One whose price is $3.\n'
                      'Say the dark count.\n')
            self.assertEqual(said(source, folder=folder, name=os.path.join(folder, 'main.english')), ['1'])

    def test_a_word_that_is_no_adjective_is_still_refused(self):
        self.assertIn('where', refusal(STALLS + 'Say the number of stalls that are red.\n'))


class QuantifiersTakeTheSameFilters(unittest.TestCase):
    def answer(self, condition):
        return said(STALLS + 'A stall can be tall.\nNow One is tall.\n'
                    f'If {condition}:\n  Say "yes".\nOtherwise:\n  Say "no".\n')[0]

    def test_every_spelling_of_a_filter(self):
        for condition, expected in (
            ('every stall that is lit is tall', 'yes'),
            ('every stall where it is lit is tall', 'yes'),
            ('every stall whose price is $3 is tall', 'yes'),
            ('every stall that is not lit is tall', 'no'),
            ('no stall that is not lit is tall', 'yes'),
            ('at least one stall whose price is $5 is lit', 'no'),
            ("every stall that is lit's price is $3", 'yes'),
            ('the price of every stall where its price is more than $4 is $5', 'yes'),
            ('there is a stall that is not lit', 'yes'),
            ('there is no stall where it is not lit', 'no'),
        ):
            with self.subTest(condition):
                self.assertEqual(self.answer(condition), expected)

    def test_a_named_item_over_a_filtered_group_takes_an_adjective(self):
        for condition, expected in (
            ('every s in all stalls that are lit is tall', 'yes'),
            ('every s in all stalls is tall', 'no'),
            ('every s in all stalls where each t is lit is tall', 'yes'),
            ('for every s in all stalls that are lit, s is tall', 'yes'),
        ):
            with self.subTest(condition):
                self.assertEqual(self.answer(condition), expected)

    def test_any_says_what_to_write(self):
        self.assertIn('at least one', refusal(STALLS + 'If any stall is lit:\n  Say "x".\n'))


if __name__ == '__main__':
    unittest.main()
