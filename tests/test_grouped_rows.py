import unittest

from englishscript import EnglishError, compile_source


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
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["Sketching,Color Theory"])

    def test_lookup_of_missing_group_fails_with_declared_reason(self):
        source = SOURCE + '\nLet offered be the courses offered by "Music" at 2.\nSay offered joined with ",".'
        program = compile_source(source)
        with self.assertRaisesRegex(EnglishError, "No schedule for Music"):
            program.run(out=lambda _: None)

    def test_each_row_and_a_bad_row_name_their_lines(self):
        looped = SOURCE + ('\nTo show a program (text):\n'
                           '  Let the schedule be the sessions for the program or else fail because "none.".\n'
                           '  For each session row in the schedule:\n    Say its course.\nShow "History".\n')
        output = []
        compile_source(looped).run(out=output.append)
        self.assertEqual(output, ["Sources", "Archives"])
        with self.assertRaisesRegex(EnglishError, "This row isn't written as") as caught:
            compile_source(SOURCE.replace('"Archives" at level 3.', '"Archives" on level 3.'))
        self.assertIn('"Archives" on level 3.', caught.exception.line.text)

    def test_group_size_below_lower_bound_is_rejected(self):
        source = '''
The records give 2 to 3 records in order for a key (text):
  Each entry reads "{name}".
  For "only":
    "One".
'''
        with self.assertRaisesRegex(EnglishError, "has 1 row, and the heading says 2 to 3"):
            compile_source(source)

    def test_duplicate_group_key_is_rejected(self):
        source = '''
The records give 1 to 2 records in order for a key (text):
  Each entry reads "{name}".
  For "same":
    "One".
  For "same":
    "Two".
'''
        with self.assertRaisesRegex(EnglishError, '"same" is listed twice'):
            compile_source(source)

    def test_group_size_above_upper_bound_is_rejected(self):
        source = '''
The records give 1 to 2 records in order for a key (text):
  Each entry reads "{name}".
  For "only":
    "One".
    "Two".
    "Three".
'''
        with self.assertRaisesRegex(EnglishError, "has 3 rows, and the heading says 1 to 2"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
