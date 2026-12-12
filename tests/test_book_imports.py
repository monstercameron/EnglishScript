import unittest

from englishscript._book_imports import import_groups, lower_import


class BookImportsTests(unittest.TestCase):
    def test_shorthand(self):
        examples = {
            'Use Billing.': 'Use the Billing chapter.',
            'From Sales, use Billing and Taxes.': 'Use the Billing and Taxes chapters of the Sales book.',
            'Use Billing from Sales as Bills.': 'Use the Billing chapter of the Sales book as Bills.',
            'Use Billing and Taxes.': 'Use the Billing and Taxes chapters.',
            'From Sales, use Billing as Bills.': 'Use the Billing chapter of the Sales book as Bills.',
            'From the Sales book of the Commerce library, use Billing and Taxes.':
                'Use the Billing and Taxes chapters of the Sales book of the Commerce library.',
        }
        for source, expected in examples.items():
            with self.subTest(source=source):
                self.assertEqual(lower_import(source), expected)

    def test_other_lines_are_unchanged(self):
        for line in ('Use the helpers chapter.', 'Use the paint library.', 'Use structured English.',
                     'Use the paint and the brush.', 'Use paint.', '  Use Billing and Taxes.',
                     'From Sales, use Billing and Taxes as Bills.'):
            with self.subTest(line=line):
                self.assertEqual(lower_import(line), line)

    def test_groups_in_source_order(self):
        self.assertEqual(import_groups('Use the Billing chapter of the Sales book as Bills.'),
                         [('', 'Sales', 'Billing')])
        self.assertEqual(import_groups('Use the Billing, Tax Rates, and Receipts chapters of the Sales book of the Commerce library.'),
                         [('Commerce', 'Sales', 'Billing'), ('Commerce', 'Sales', 'Tax Rates'),
                          ('Commerce', 'Sales', 'Receipts')])
        self.assertEqual(import_groups('Use the paint library.'), [])
        self.assertEqual(import_groups('Use the Billing and Taxes chapter.'), [])


if __name__ == '__main__':
    unittest.main()
