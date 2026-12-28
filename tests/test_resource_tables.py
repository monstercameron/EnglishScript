import json
from pathlib import Path
import tempfile
import unittest

from englishscript import compile_file, run_source
from englishscript.lexer import EnglishError
from englishscript._resource_tables import expand_tables


DECLARATIONS = '''A supply is one of paper, pen or ink.
A catalogue row is a whole number from 0 through 2.
A coin amount is a whole number of coins.
A rating is one of good or bad.
'''


def expand(source, data):
    return expand_tables(source, lambda name: data[name], DECLARATIONS)


class ResourceTablesTests(unittest.TestCase):
    def test_a_plain_program_reads_and_indexes_a_resource_table(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "project.english").write_text(
                'Project Shop.\nVersion 1.0.0.\nThe main program is Main.\nThe offers come from "offers.json".\n',
                encoding="utf-8")
            (root / "offers.json").write_text(json.dumps([
                {"row": 0, "item": "paper", "label": "one, two and three", "price": 300},
                {"row": 1, "item": "pen", "label": "PEN", "price": 2}]), encoding="utf-8")
            entry = root / "main.english"
            entry.write_text(
                "A supply is one of paper or pen.\nA catalogue row is a whole number from 0 through 1.\n"
                "A coin amount is a whole number of coins.\n"
                "The offers give an item (supply), a label (text) and a price (coin amount) "
                "for each row (catalogue row):\n  Read from offers.\n"
                "The catalogue indexes the offers by item.\nLet wanted be paper.\n"
                'Let offer be the catalogue for the wanted or else fail because "None.".\n'
                "Say the offer's label.\nSay the offer's price.\n", encoding="utf-8")
            output = []
            compile_file(entry).run(out=output.append)
            self.assertEqual(output, ["one, two and three", "300"])

    def test_keyed_table_compiles_and_preserves_literal_text(self):
        source = 'The profiles are voice (text), age (number) and grade (rating), in that order:\n  Read from profiles.\nLet the profile be the profiles for "a".\nSay the profile\'s voice or else "none".\n'
        data = {'profiles': {'a': {'voice': 'Say "hello"\\world and stop.', 'age': 12, 'grade': 'good'}}}
        result = expand(source, data)
        output = []
        run_source("A rating is one of good or bad.\n" + result, out=output.append)
        self.assertEqual(output, ['Say "hello"\\world and stop.'])

    def test_threshold_and_single_key_object_compile(self):
        source = 'The revisions are edition (text) for a form (text) from a level (number), in that order:\n  Read from revisions.\nLet the result be the revisions for "a" at 5.\nSay the result\'s edition or else "none".\n'
        output = []
        run_source(expand(source, {'revisions': [{'form': 'a', 'level': 2, 'edition': 'b'}]}), out=output.append)
        self.assertEqual(output, ['b'])
        source = 'The finds give a message (text) for a source (text):\n  Read from finds.\nLet the result be the finds for "a".\nSay the result\'s message or else "none".\n'
        output = []
        run_source(expand(source, {'finds': {'a': {'message': 'yes'}}}), out=output.append)
        self.assertEqual(output, ['yes'])

    def test_composite_keys_and_units(self):
        source = 'The people give an occupant (text) for a place (text) at a column (number) by a row (number):\n  Read from people.\n'
        row = {'place': 'Office', 'column': 5, 'row': 4, 'occupant': 'Sam'}
        self.assertIn('  "Office" at 5 by 4 gives "Sam".', expand(source, {'people': [row]}))
        source = 'The offers give an item (supply), a label (text) and a price (coin amount) for each row (catalogue row):\n  Read from offers.\n'
        row = {'row': 0, 'item': 'paper', 'label': 'PAPER', 'price': 300}
        self.assertIn('  0 gives paper, "PAPER", 300 coins.', expand(source, {'offers': [row]}))

    def test_invalid_rows_rejected(self):
        source = 'The offers give an item (supply) for each row (catalogue row):\n  Read from offers.\n'
        for rows in ([{'row': 0}], [{'row': 3, 'item': 'pen'}], [{'row': True, 'item': 'pen'}], [{'row': 0, 'item': 'wrong'}], [{'row': 0, 'item': 'pen', 'extra': 1}], [{'row': 0, 'item': 'pen'}, {'row': 0, 'item': 'paper'}]):
            with self.subTest(rows=rows), self.assertRaises(EnglishError):
                expand(source, {'offers': rows})

    def test_rejects_unsafe_newlines_and_mixed_rows(self):
        source = 'The finds give a message (text) for a source (text):\n  Read from finds.\n'
        for message in ['x\ny', '{stop}', '\u2028', '\u2029', '\u0085']:
            with self.subTest(message=message), self.assertRaises(EnglishError):
                expand(source, {'finds': [{'source': 'a', 'message': message}]})
        with self.assertRaises(EnglishError):
            expand(source + '  "x" gives "y".\n', {'finds': []})


if __name__ == '__main__':
    unittest.main()
