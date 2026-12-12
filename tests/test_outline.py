import json
import unittest
from pathlib import Path

from englishscript._outline import read_outline
from englishscript.lexer import EnglishError


class OutlineTests(unittest.TestCase):
    def test_headings_and_navigation_preserve_source_lines(self):
        source = ('Chapter Purchasing.\r\nUse structured English.\r\n'
                  'Section Buying.\r\nA price is a number.\r\n'
                  'To buy an item:\r\n  Let cost be 1.\r\n'
                  'Example "A purchase":\r\n  Expect cost is 1.\r\n'
                  'Section Returns.\r\nA return is a record.\r\n')
        result = read_outline(source, Path('purchasing.english'))
        self.assertEqual(result.chapter, 'Purchasing')
        self.assertEqual(result.source, source.replace('Chapter Purchasing.', '').replace('Section Buying.', '').replace('Section Returns.', ''))
        self.assertEqual([(s.name, s.start_line, s.end_line) for s in result.sections], [('Buying', 3, 8), ('Returns', 9, 10)])
        self.assertEqual([(p.role, p.name, p.start_line, p.end_line, p.section) for p in result.paragraphs], [
            ('definition', 'A price is a number', 4, 4, 'Buying'),
            ('action', 'buy an item', 5, 6, 'Buying'),
            ('example', 'A purchase', 7, 8, 'Buying'),
            ('definition', 'A return is a record', 10, 10, 'Returns')])
        json.dumps(result.as_dict())

    def test_fallback_and_comments_or_quoted_headings(self):
        source = ('Use structured English.\n# Section Fake.\n'
                  'To print a message:\n  Say "Section Fake.".\n'
                  '  Say "first\nSection Hidden.\nlast".\n')
        result = read_outline(source, Path('purchase_orders.english'))
        self.assertEqual(result.chapter, 'Purchase Orders')
        self.assertEqual(result.source, source)
        self.assertEqual(result.sections, [])
        self.assertEqual(result.paragraphs[0].end_line, 7)

    def test_invalid_headings(self):
        for source, path in [
            ('Section Buying.\nSection buying.\n', None),
            ('Chapter Selling.\n', Path('purchasing.english')),
            ('A price is a number.\nChapter Purchasing.\n', None),
            ('To buy:\n  Section Buying.\n', None),
        ]:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                read_outline(source, path)

    def test_heading_after_directive_and_empty_file(self):
        result = read_outline('Use structured English.\nChapter Buying.\n', Path('buying.english'))
        self.assertEqual(result.chapter, 'Buying')
        self.assertEqual(read_outline('').chapter, 'Untitled')


if __name__ == '__main__':
    unittest.main()
