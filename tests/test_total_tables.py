import unittest

from englishscript._total_tables import lower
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

    def test_total_enum_fact_table_lowers_and_runs(self):
        lowered = lower(self.SOURCE)
        self.assertIn("A transition row is a record with", lowered)
        self.assertIn("Choose the answer by the phase:", lowered)
        self.assertEqual(self.run_source(lowered), ["draft", "Review the draft.", "none"])

    def test_missing_enum_key_is_rejected(self):
        source = self.SOURCE.replace('  released gives review and "Publish the result.".\n', "")
        with self.assertRaisesRegex(EnglishError, 'missing key.*released'):
            compile_source(lower(source))

    def test_duplicate_enum_key_is_rejected(self):
        source = self.SOURCE.replace(
            '  released gives review and "Publish the result.".\n',
            '  released gives review and "Publish the result.".\n'
            '  review gives draft and "A second review.".\n',
        )
        with self.assertRaisesRegex(EnglishError, 'lists key "review" more than once'):
            compile_source(lower(source))

    def test_unknown_enum_key_is_rejected(self):
        source = self.SOURCE.replace('  released gives review and "Publish the result.".\n',
                                     '  archived gives review and "Publish the result.".\n')
        with self.assertRaisesRegex(EnglishError, 'Unknown key "archived"'):
            compile_source(lower(source))


if __name__ == "__main__":
    unittest.main()
