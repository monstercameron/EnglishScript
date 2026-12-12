import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript._giving_forms import lower
from englishscript._expect_forms import lower as lower_expectations
from englishscript._return_checks import lower as lower_return_checks


class GivingFormsTests(unittest.TestCase):
    def test_declaration_lowers_independently_and_runs(self):
        declaration_chapter = '''
To work out a sum (number), giving a result (number):
  If the sum is less than 0:
    Set the result to 0.
    Say "zero is staged".
    Stop.
  Set the result to the sum + 1.
  Say "positive result is staged".
'''
        lowered = lower(declaration_chapter)
        self.assertIn("To work out a sum (number), giving (number):", lowered)
        self.assertIn('Let the result (number) be the sum + 1.\n  Say "positive result is staged".\n  The answer is the result.', lowered)
        self.assertIn('Let the result (number) be 0.\n    Say "zero is staged".\n    The answer is the result.', lowered)
        source = lowered + '''
Work out 3, giving the result.
Say the result.
'''
        out = []
        compile_source(lower(source)).run(out.append)
        self.assertEqual(out, ["positive result is staged", "4"])

        negative = lower(declaration_chapter + '''
Work out -1, giving the result.
Say the result.
''')
        out = []
        compile_source(negative).run(out.append)
        self.assertEqual(out, ["zero is staged", "0"])

    def test_call_lowers_independently_and_runs(self):
        call_chapter = "Work out 3, giving the result.\nSay the result.\n"
        lowered_call = lower(call_chapter)
        self.assertEqual(lowered_call, "Work out 3 and let the result be the result.\nSay the result.\n")
        declaration_chapter = '''
To work out a sum (number), giving (number):
  The answer is the sum + 1.
'''
        out = []
        compile_source(declaration_chapter + lowered_call).run(out.append)
        self.assertEqual(out, ["4"])

    def test_unrelated_lines_are_preserved_and_errors_remain_errors(self):
        source = 'Set the result to 3.\nReserve a seat, giving the result.\n'
        self.assertEqual(lower(source), 'Set the result to 3.\nReserve a seat and let the result be the result.\n')
        with self.assertRaises(EnglishError):
            compile_source(lower('''
To work out a sum (number), giving a result (number):
  Stop.
'''))

    def test_nested_branches_return_at_each_stop_and_fallthrough(self):
        declaration = '''
To work out a sum (number), giving a result (number):
  If the sum is less than 0:
    If the sum is -1:
      Set the result to 0.
      Stop.
    Set the result to 1.
    Stop.
  Set the result to the sum + 1.
'''
        source = lower(declaration + '''
Work out -1, giving the result.
Say the result.
Work out -2, giving the result.
Say the result.
Work out 3, giving the result.
Say the result.
''')
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["0", "1", "4"])

    def test_failing_return_check_runs_after_staged_statements(self):
        source = '''
To work out a sum (number), giving a result (number):
  On return:
    Expect the result to be 5.
  Set the result to the sum + 1.
  Say "before the return check".
  Stop.

Work out 3, giving the result.
'''
        lowered = lower_expectations(lower(lower_return_checks(source)))
        self.assertLess(lowered.index('Say "before the return check".'), lowered.index("The answer is the result."))
        with self.assertRaises(EnglishError):
            compile_source(lowered).run(lambda _: None)


if __name__ == "__main__":
    unittest.main()
