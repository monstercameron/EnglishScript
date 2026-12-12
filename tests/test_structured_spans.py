import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._source_map import SourceMap
from englishscript.lexer import read_source


class StructuredSourceSpans(unittest.TestCase):
    def test_identity_locations_keep_comment_and_blank_line_positions(self):
        source = "# heading\n\nSay \"hello\". # note\n"
        lines = read_source(source, source_map=SourceMap.identity(source))

        self.assertEqual(lines[0].number, 3)
        span = lines[0].original_at(0, 3)
        self.assertEqual((span.line, span.column), (3, 0))

    def test_identity_locations_include_original_column_and_text(self):
        source = "# heading\n\nSay \"hello\". # note\n"
        line = read_source(source, source_map=SourceMap.identity(source))[0]

        span = line.original_at(4, 5)
        self.assertEqual((span.line, span.column, span.width, span.synthetic), (3, 4, 5, False))
        self.assertEqual(line.source_map.line_text(span.line), 'Say "hello". # note')

    def test_multiline_condition_maps_each_clause_to_its_physical_line(self):
        source = "If 1 is 1 and\n    2 is 2:\n  Say 1.\n"
        line = read_source(source, source_map=SourceMap.identity(source))[0]

        first = line.original_at(3, 1)
        second = line.original_at(14, 1)
        self.assertEqual((first.line, first.column), (1, 3))
        self.assertEqual((second.line, second.column), (2, 4))
        self.assertIsNone(line.original_at(12, 2))

    def test_lowered_text_uses_coarse_source_sentence_anchor(self):
        source = "Finish the encounter with the first winner."
        start = SourceMap.identity(source)
        lowered = start.replace(0, len(source), "Set the outcome to winner.\nStop.",
                                origin_span=(1, 0, len(source)))
        lines = read_source(lowered.text, source_map=lowered)

        self.assertTrue(lines[0].original_at(0, 3).synthetic)
        self.assertEqual(lines[0].original_at(0, 3).width, len(source))
        self.assertEqual(lines[1].original_at(0, 4), lines[0].original_at(0, 3))

    def test_unmapped_generated_text_stays_unmapped(self):
        source = "A generated helper."
        lowered = SourceMap.identity(source).replace(0, len(source), "Let the helper be 1.")
        line = read_source(lowered.text, source_map=lowered)[0]

        self.assertIsNone(line.original_at(0, 3))

    def test_unmapped_diagnostic_does_not_claim_a_source_line(self):
        source = "A generated helper."
        lowered = SourceMap.identity(source).replace(0, len(source), "Let the helper be 1.")
        line = read_source(lowered.text, source_map=lowered)[0]
        error = EnglishError("Generated failure.", line, 0, 3)

        rendered = error.render()
        self.assertNotIn("line 1", rendered)
        self.assertNotIn("Let the helper be 1.", rendered)

    def test_structured_compile_error_renders_original_line_after_comments_and_blanks(self):
        source = '''Use structured English.

# setup notes
Let total be 0.

When the program starts:
  Frobnicate total.
'''

        with self.assertRaises(EnglishError) as caught:
            compile_source(source)

        rendered = caught.exception.render()
        self.assertIn("Vocabulary (line 7):", rendered)
        self.assertIn("    Frobnicate total.", rendered)

    def test_lowered_runtime_failure_renders_triggering_structured_sentence(self):
        source = '''Use structured English.
A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
When the program starts:
  Set the count of pencils in Office's inventory to 1.5.
'''
        program = compile_source(source)

        with self.assertRaises(EnglishError) as caught:
            program.run(lambda _: None)

        rendered = caught.exception.render()
        self.assertIn("While running (line 6):", rendered)
        self.assertIn("    Set the count of pencils in Office's inventory to 1.5.", rendered)
        self.assertNotIn("Let the pending value", rendered)

    def test_example_error_renders_original_example_body_line(self):
        source = '''Use structured English.

# example note
Example "Typo":
  Frobnicate.
'''

        with self.assertRaises(EnglishError) as caught:
            compile_source(source)

        rendered = caught.exception.render()
        self.assertIn("Vocabulary (line 5):", rendered)
        self.assertIn("    Frobnicate.", rendered)

    def test_proof_results_retain_original_promise_and_contract_lines(self):
        source = '''Use structured English.
To clamp positive a n (number), giving (number):
  This verb changes nothing.
  By the end, the answer is at least 0.
  If the n is less than 0:
    The answer is 0.
  The answer is the n.
Clamp positive -5 and let v be the result.
In every case, v is at least 0.
'''

        results, _, _ = prove_source(source)
        origins = {(result.line.original_at(result.col, result.width).line,
                    result.line.original_at(result.col, result.width).width)
                   for result in results if result.line is not None
                   and result.line.original_at(result.col, result.width) is not None}

        self.assertTrue(any(line == 4 for line, _ in origins))
        self.assertTrue(any(line == 9 for line, _ in origins))


if __name__ == "__main__":
    unittest.main()
