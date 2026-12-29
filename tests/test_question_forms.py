import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from tests.features._helpers import run_output


class QuestionFormTests(unittest.TestCase):
    def test_imported_question_leaves_the_local_noun_free(self):
        chapter = '''Use structured English.
This chapter shares only whoever reviews this report.
Who reviews this report?
  Answer with text, if any.
  The answer is "Ada".
'''
        source = '''Use structured English.
Use the audit chapter.
Let the reviewer be whoever reviews this report.
Require the reviewer to exist.
Say the reviewer.
'''
        output = []
        compile_source(source, read=lambda path: chapter if path.name == "audit.english" else None).run(output.append)
        self.assertEqual(output, ["Ada"])

    def test_an_imported_question_needs_no_header(self):
        chapter = ('This chapter shares only whoever reviews this report.\nWho reviews this report?\n'
                   '  Answer with text, if any.\n  The answer is "Ada".\n')
        output = []
        compile_source('Use the audit chapter.\nSay "{whoever reviews this report}".\n',
                       read=lambda path: chapter if path.name == "audit.english" else None).run(output.append)
        self.assertEqual(output, ["Ada"])

    def test_untyped_question_lowers_and_compiles(self):
        source = '''Who handles this purchase?\n  Answer with text.\n  The answer is "approved".\n\nSay "{whoever handles this purchase}".\n'''
        self.assertEqual(run_output(source), ["approved"])

    def test_typed_argument_question_lowers_and_compiles(self):
        source = '''A request is a kind of thing.\nThere is a request called Request1.\n\nWho reviews a request for an amount (number)?\n  Answer with text.\n  The answer is "approved".\n\nSay "{whoever reviews Request1 for 25}".\n'''
        self.assertEqual(run_output(source), ["approved"])

    def test_quotes_are_preserved_and_not_rewritten(self):
        source = '''Who counts this file?\n  Answer with number.\n  The answer is 1.\n\nSay "whoever counts this file".\nSay "{whoever counts this file}".\n'''
        self.assertEqual(run_output(source), ["whoever counts this file", "1"])

    def test_missing_answer_and_duplicate_declarations_are_rejected(self):
        with self.assertRaisesRegex(EnglishError, "has no questions"):
            compile_source("Who counts entries?\nLet the result be 1.\n")
        duplicate = (
            "Who counts entries?\n  Answer with number.\n  The answer is 1.\n"
            "Who counts entries?\n  Answer with number.\n  The answer is 2.\n"
        )
        with self.assertRaisesRegex(EnglishError, "Ambiguous Who declaration"):
            compile_source(duplicate)

    def test_compiler_rejects_a_wrong_answer_type_after_lowering(self):
        source = '''A file is a kind of thing.\n\nWho counts a file?\n  Answer with text.\n  The answer is 1.\n'''
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
