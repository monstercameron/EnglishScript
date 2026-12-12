import unittest

from englishscript import compile_source
from englishscript._structured import _rebase_source_map, logical, lower_with_map, refinements
from englishscript._tally_forms import lower as lower_tallies


class StructuredLiteralTests(unittest.TestCase):
    def test_quoted_terminal_punctuation_ends_consecutive_sentences(self):
        source = '''Use structured English.
Say "First."
Say "Second?"
'''
        self.assertEqual(logical(source), ['Use structured English.', 'Say "First."', 'Say "Second?"'])
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["First.", "Second?"])

    def test_multiline_text_keeps_quoted_rows_separate(self):
        source = '''Use structured English.
Let note be these lines:
  "First line."
  "Second line?"
Say note.
'''
        self.assertEqual(
            logical(source),
            ['Use structured English.', 'Let note be these lines:', '  "First line."', '  "Second line?"', 'Say note.'],
        )
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["First line.\nSecond line?"])

    def test_refinements_leave_quoted_text_unchanged(self):
        source = (
            '"A private note is a whole number from 1 through 9."\n'
            'A permitted amount is a whole number from 1 through 9.\n'
            '"An age is a whole number of at least 18."\n'
            'An eligible age is a whole number of at least 18.\n'
        )
        self.assertEqual(
            refinements(source),
            '"A private note is a whole number from 1 through 9."\n'
            'A permitted amount is a whole number between 1 and 9.\n'
            '"An age is a whole number of at least 18."\n'
            'An eligible age is a whole number that is at least 18.\n',
        )

    def test_tallies_change_only_in_interpolations(self):
        source = '''Say "the count of pens in the note; tally of supplies".
Say "{the count of pens in Office's inventory}|tally of supplies".
'''
        self.assertEqual(
            lower_tallies(source),
            '''Say "the count of pens in the note; tally of supplies".
Say "{the entry for pen in Office's inventory or else 0}|tally of supplies".
''',
        )

    def test_lowering_keeps_example_source_locations(self):
        source = '''Use structured English.
Example "A note":
  Say "{the count of pens in Office's inventory}".
'''
        mapped, cases = lower_with_map(source, "")
        case_map = mapped.case_maps["A note"]
        self.assertEqual(case_map.text, "Say \"{the entry for pen in Office's inventory or else 0}\".\n")
        self.assertEqual(cases["A note"], case_map.text.splitlines())
        origin = case_map.locate(4, 1)
        self.assertEqual((origin.line, origin.column, origin.width, origin.synthetic), (3, 6, 1, False))

    def test_generated_tally_diagnostic_maps_to_its_command(self):
        source = '''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
Subtract 1 from the count of pencils in Office's inventory.
Say "done".
'''
        mapped, _ = lower_with_map(source, source)
        mapped = _rebase_source_map(mapped, source)
        diagnostic = mapped.text.index("Tally underflow")
        origin = mapped.locate(diagnostic, len("Tally"))
        self.assertEqual((origin.line, origin.synthetic), (4, True))

    def test_model_receives_unmodified_prompt_and_context(self):
        prompt = "How many is the count of private notes in the tally of supplies?"
        source = (
            'Use structured English.\n'
            f'Ask the model "{prompt}" and let response (text) be the reply.\n'
            'Say response.\n'
        )
        calls = []
        output = []

        def model(question, context, shape, complaint):
            calls.append((question, context, shape, complaint))
            return "one"

        compile_source(source).run(output.append, model=model)
        self.assertEqual(calls[0][0], prompt)
        self.assertIsNone(calls[0][1])
        self.assertEqual(output, ["one"])


if __name__ == "__main__":
    unittest.main()
