import unittest

from englishscript import EnglishError, compile_source

PRICES = ('A size is one of small or large.\n'
          'The prices give a cost (money) for a size (size):\n'
          '  small gives $2.\n'
          '  large gives $3.\n')


def said(text):
    lines = []
    compile_source(text).run(out=lines.append)
    return lines


class OneColumnTables(unittest.TestCase):
    def test_the_answer_stands_where_a_value_is_wanted(self):
        program = PRICES + ('A cup has a size (size) and a price (money).\n'
                            'There is a cup called mug whose size is large and whose price is $0.\n'
                            'To work out the charge (money) of a cup (cup):\n'
                            '  The answer is the prices for the cup\'s size.\n'
                            'Let the total be $1.\n'
                            'Add the prices for small to the total.\n'
                            'Set mug\'s price to the prices for mug\'s size.\n'
                            'Say the total.\n'
                            'Say mug\'s price.\n'
                            'Say the charge of mug.\n'
                            'Say the prices for large + the prices for small.\n'
                            'If the prices for large is more than $2:\n'
                            '  Say "dear: {the prices for large}".\n')
        self.assertEqual(said(program), ["$3", "$3", "$3", "$5", "dear: $3"])

    def test_the_column_may_still_be_named(self):
        program = PRICES + ('Say the cost of the prices for large.\n'
                            'Say the prices for large\'s cost.\n'
                            'Let the row be the prices for small.\n'
                            'Say the row\'s cost.\n'
                            'Say the row.\n')
        self.assertEqual(said(program), ["$3", "$3", "$2", "$2"])

    def test_a_missing_key_is_still_nothing(self):
        program = ('The prices are cost, in that order:\n'
                   '  "small" has $2.\n'
                   'Say the prices for "huge" or else $9.\n')
        self.assertEqual(said(program), ["$9"])
        with self.assertRaises(EnglishError) as caught:
            compile_source('The prices are cost, in that order:\n'
                           '  "small" has $2.\n'
                           'Let the total be $0.\n'
                           'Add the prices for "huge" to the total.\n')
        self.assertIn("nothing", caught.exception.render())


if __name__ == "__main__":
    unittest.main()
