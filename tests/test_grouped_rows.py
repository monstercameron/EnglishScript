import unittest

from englishscript import EnglishError, compile_source
from englishscript._grouped_rows import lower


SOURCE = '''
A session is a record with a course (text) and a level (number).

The sessions give 1 to 3 sessions in order for a program (text):
  Each entry reads "{course} at level {level}".

  For "Design":
    "Sketching" at level 1.
    "Color Theory" at level 2.
    "Typography" at level 4.

  For "History":
    "Sources" at level 1.
    "Archives" at level 3.

To work out the courses offered (list of text) by a program (text) at a level (number):
  Let the schedule be the sessions for the program or else fail because "No schedule for {the program}.".
  Let the available sessions be the schedule where its level is at most the level.
  The answer is the course of each session in the available sessions.
'''


class GroupedRowsTests(unittest.TestCase):
    def test_compiles_and_preserves_order_through_filter_and_projection(self):
        source = SOURCE + '\nLet offered be the courses offered by "Design" at 2.\nSay offered joined with ",".'
        program = compile_source(lower(source))
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["Sketching,Color Theory"])

    def test_lookup_of_missing_group_fails_with_declared_reason(self):
        source = SOURCE + '\nLet offered be the courses offered by "Music" at 2.\nSay offered joined with ",".'
        program = compile_source(lower(source))
        with self.assertRaisesRegex(EnglishError, "No schedule for Music"):
            program.run(out=lambda _: None)

    def test_group_size_below_lower_bound_is_rejected(self):
        source = '''
The records give 2 to 3 records in order for a key (text):
  Each entry reads "{name}".
  For "only":
    "One".
'''
        with self.assertRaisesRegex(ValueError, "has 1 rows; expected 2 to 3"):
            lower(source)

    def test_duplicate_group_key_is_rejected(self):
        source = '''
The records give 1 to 2 records in order for a key (text):
  Each entry reads "{name}".
  For "same":
    "One".
  For "same":
    "Two".
'''
        with self.assertRaisesRegex(ValueError, "lists key .* more than once"):
            lower(source)

    def test_group_size_above_upper_bound_is_rejected(self):
        source = '''
The records give 1 to 2 records in order for a key (text):
  Each entry reads "{name}".
  For "only":
    "One".
    "Two".
    "Three".
'''
        with self.assertRaisesRegex(ValueError, "has 3 rows; expected 1 to 2"):
            lower(source)


if __name__ == "__main__":
    unittest.main()
