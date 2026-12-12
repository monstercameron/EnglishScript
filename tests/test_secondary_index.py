import unittest

from englishscript._secondary_index import lower
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class SecondaryIndexTests(unittest.TestCase):
    def test_named_index_lookup_and_literal_text(self):
        source = '''Use structured English.
A slot index is a whole number from 0 through 2.
A department is one of North, South or West.
The regions give a department (department), a label (text) and an amount (number) for each row (slot index):
  0 gives North, "NORTH" and 3.
  1 gives South, "SOUTH" and 2.
  2 gives West, "WEST" and 1.
The directory indexes the regions by department.
Let selected department be South.
Let the entry be the directory for the selected department.
Say the entry's label or else "missing".
Say "the directory for the selected department".
Say "the regions for the selected department".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['SOUTH', 'the directory for the selected department',
                                  'the regions for the selected department'])

    def test_named_index_rejects_duplicate_keys(self):
        source = '''A slot index is a whole number from 0 through 1.
A department is one of North or South.
The regions give a department (department) and an amount (number) for each row (slot index):
  0 gives North and 3.
  1 gives North and 4.
The directory indexes the regions by department.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_named_index_rejects_unknown_column(self):
        source = '''A slot index is a whole number from 0 through 0.
The regions give a label (text) for each row (slot index):
  0 gives "NORTH".
The directory indexes the regions by department.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_named_index_rejects_primary_name_collision(self):
        source = '''A slot index is a whole number from 0 through 0.
The regions give a label (text) for each row (slot index):
  0 gives "NORTH".
The regions indexes the regions by label.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_declared_measure_in_a_finite_table(self):
        source = '''Use structured English.
A mass amount is a whole number of grams.
A slot index is a whole number from 0 through 1.
The readings give a mass (mass amount) for each row (slot index):
  0 gives 5 grams.
  1 gives 6 grams.
Let first reading be the readings for 0 or else fail because "Missing.".
Say the first reading's mass.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['5'])

    def test_finite_rows_and_secondary_fact_table_index(self):
        source = '''A slot index is a whole number from 0 through 2.
A department is one of North, South or West.
The regions give a department (department), a label (text) and an amount (number) for each row (slot index):
  0 gives North, "NORTH" and 3.
  1 gives South, "SOUTH" and 2.
  2 gives West, "WEST" and 1.
The regions are also indexed by department.
Let total be 0.
For every region in the regions:
  Add the region's amount to total.
Say total.
Let selected department be North.
Let chosen region be the regions by department for the selected department.
Say the chosen region's label or else "missing".
'''
        lowered = lower(source)
        self.assertIn('The regions department index are department (department), label and amount, in that order:', lowered)
        self.assertRegex(lowered, r'For each finite_row_key_\d+ in finite_rows_\d+:')
        self.assertRegex(lowered, r'Let region be the regions for "\{finite_row_key_\d+\}" or else fail because "Missing row in regions."\.')
        self.assertIn('the regions department index for "{the selected department}"', lowered)
        output = []
        compile_source(lowered).run(out=output.append)
        self.assertEqual(output, ['6', 'NORTH'])

    def test_secondary_key_duplicates_are_rejected_by_fact_table(self):
        source = '''A slot index is a whole number from 0 through 1.
A department is one of North or South.
The regions give a department (department) and an amount (number) for each row (slot index):
  0 gives North and 3.
  1 gives North and 4.
The regions are also indexed by department.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(lower(source))
        self.assertIn('listed twice', str(caught.exception))

    def test_invalid_or_unbounded_row_range_is_rejected(self):
        prefix = 'A slot index is a whole number from {bounds}.\nThe records give a value (number) for each row (slot index):\n  0 gives 1.\n'
        for bounds in ('2 through 1', '-1 through 2'):
            with self.subTest(bounds=bounds), self.assertRaises(EnglishError):
                lower(prefix.format(bounds=bounds))

    def test_missing_finite_row_is_rejected(self):
        source = '''A slot index is a whole number from 0 through 2.
The records give a value (number) for each row (slot index):
  0 gives 1.
  2 gives 3.
'''
        with self.assertRaisesRegex(EnglishError, 'missing row 1'):
            lower(source)

    def test_upper_bound_and_numeric_primary_lookup_are_resolved_generically(self):
        source = '''Use structured English.
A slot index is a whole number from 0 through 2.
Let last slot always be the upper bound of slot index.
The regions give a label (text) for each row (slot index):
  0 gives "ZERO".
  1 gives "ONE".
  2 gives "TWO".
Let position be 1.
Let selected be the regions for position + 1 or else fail because "Missing row.".
Say last slot.
Say selected's label.
'''
        lowered = lower(source)
        self.assertIn('Let last slot always be 2.', lowered)
        self.assertIn('the regions for "{position + 1}"', lowered)
        output = []
        compile_source(lowered).run(out=output.append)
        self.assertEqual(output, ['2', 'TWO'])

    def test_generated_iteration_binder_does_not_collide_with_row_type(self):
        source = '''A slot index is a whole number from 0 through 0.
The regions give a label (text) for each row (slot index):
  0 gives "ITEM".
For every slot index in the regions:
  Say the slot index's label.
'''
        lowered = lower(source)
        self.assertRegex(lowered, r'For each finite_row_key_\d+ in finite_rows_\d+:')
        self.assertRegex(lowered, r'Let slot index be the regions for "\{finite_row_key_\d+\}"')
        output = []
        compile_source(lowered).run(out=output.append)
        self.assertEqual(output, ['ITEM'])


if __name__ == '__main__':
    unittest.main()
