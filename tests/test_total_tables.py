import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class TotalTableTests(unittest.TestCase):
    SOURCE = '''A phase is one of draft, review or released.
The transitions give a prior phase (phase, if any) and a label (text) for each phase (phase):
  draft gives nothing and "Write a draft.".
  review gives draft and "Review the draft.".
  released gives review and "Publish the result.".
Let the row be the transitions for review.
If the row's prior phase is not nothing:
  Say the row's prior phase.
Say the row's label.
Let the first row be the transitions for draft.
If the first row's prior phase is nothing:
  Say "none".
'''

    def run_source(self, source):
        output = []
        compile_source(source).run(out=output.append)
        return output

    def test_total_enum_fact_table_runs_with_and_without_the_header(self):
        for header in ("", "Use structured English.\n"):
            with self.subTest(header=header):
                self.assertEqual(self.run_source(header + self.SOURCE), ["draft", "Review the draft.", "none"])

    def test_a_bad_row_is_named_by_its_line(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.SOURCE.replace("review gives draft and", "review gives draft or"))
        self.assertIn("review gives draft or", caught.exception.line.text)

    def test_missing_enum_key_is_rejected(self):
        source = self.SOURCE.replace('  released gives review and "Publish the result.".\n', "")
        with self.assertRaisesRegex(EnglishError, 'missing key.*released'):
            compile_source(source)

    def test_duplicate_enum_key_is_rejected(self):
        source = self.SOURCE.replace(
            '  released gives review and "Publish the result.".\n',
            '  released gives review and "Publish the result.".\n'
            '  review gives draft and "A second review.".\n',
        )
        with self.assertRaisesRegex(EnglishError, 'lists key "review" more than once'):
            compile_source(source)

    def test_unknown_enum_key_is_rejected(self):
        source = self.SOURCE.replace('  released gives review and "Publish the result.".\n',
                                     '  archived gives review and "Publish the result.".\n')
        with self.assertRaisesRegex(EnglishError, 'Unknown key "archived"'):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
