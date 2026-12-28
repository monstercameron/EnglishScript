import unittest

from englishscript import EnglishError, compile_source


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class GivingFormsTests(unittest.TestCase):
    def both(self, source, expected):
        for head in ("", "Use structured English.\n"):
            self.assertEqual(run(head + source), expected)

    def test_a_giving_verb_stages_its_result(self):
        self.both('''To work out a sum (number), giving a result (number):
  If the sum is less than 0:
    Set the result to 0.
    Say "zero is staged".
    Stop.
  Set the result to the sum + 1.
  Say "positive result is staged".

Work out 3, giving the total.
Say the total.
Work out -1, giving the rest.
Say the rest.
''', ["positive result is staged", "4", "zero is staged", "0"])

    def test_a_call_may_name_the_result_of_any_returning_verb(self):
        self.both('''To work out a sum (number), giving (number):
  The answer is the sum + 1.
Work out 3, giving the result.
Say "{the result}, giving the lot.".
''', ["4, giving the lot."])

    def test_nested_branches_return_at_each_stop_and_fallthrough(self):
        self.both('''To work out a sum (number), giving a result (number):
  If the sum is less than 0:
    If the sum is -1:
      Set the result to 0.
      Stop.
    Set the result to 1.
    Stop.
  Set the result to the sum + 1.

Work out -1, giving the first.
Say the first.
Work out -2, giving the second.
Say the second.
Work out 3, giving the third.
Say the third.
''', ["0", "1", "4"])

    def test_a_one_sentence_exit_gives_the_staged_result(self):
        self.both('''To work out a sum (number), giving a result (number):
  Set the result to 7.
  If the sum is 0, stop.
  Say "went on".

Work out 0, giving the total.
Say the total.
''', ["7"])

    def test_a_verb_that_never_sets_its_result_is_refused(self):
        with self.assertRaisesRegex(EnglishError, "result"):
            compile_source("To work out a sum (number), giving a result (number):\n  Stop.\n")

    def test_failing_return_check_runs_after_staged_statements(self):
        source = '''To work out a sum (number), giving a result (number):
  On return:
    Expect the result to be 5.
  Set the result to the sum + 1.
  Say "before the return check".
  Stop.

Work out 3, giving the result.
'''
        out = []
        with self.assertRaises(EnglishError):
            compile_source(source).run(out.append)
        self.assertEqual(out, ["before the return check"])


if __name__ == "__main__":
    unittest.main()
