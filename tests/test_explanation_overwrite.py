import unittest

from englishscript import compile_source


class TestExplanationOverwrite(unittest.TestCase):
    def run_source(self, source):
        output = []
        compile_source(source).run(out=output.append)
        return output

    def shared(self, middle, result_type=""):
        return f'''EnglishScript 1.13.
Use the random library.
To score a n (number), giving (number):
  If n is more than 5:
    The answer is 10 because "Large input.".
  The answer is 0 because "Small input.".
Score 1 and let points{result_type} be the result.
{middle}Explain points.
'''

    def test_draw_replaces_stale_explanation(self):
        source = self.shared(
            "Draw a whole number from 0 to 0 and set points to the result.\n"
        )
        self.assertEqual(self.run_source(source), ["No decision trace is recorded for points."])

    def test_pick_replaces_stale_explanation(self):
        source = self.shared(
            "Let deck be a list of 0.\nPick from deck and set points to the result.\n",
            " (number, if any)",
        )
        self.assertEqual(self.run_source(source), ["No decision trace is recorded for points."])

    def test_perform_replaces_stale_explanation(self):
        source = '''EnglishScript 1.13.
To score a n (number), giving (number):
  If n is more than 5:
    The answer is 10 because "Large input.".
  The answer is 0 because "Small input.".
Score 1 and let points be the result.
Let action be the verb score.
Perform action with 1 and set points to the result.
Explain points.
'''
        self.assertEqual(self.run_source(source), ["No decision trace is recorded for points."])

    def test_explanation_remains_available_until_the_binding_is_overwritten(self):
        source = '''EnglishScript 1.13.
To score a n (number), giving (number):
  If n is more than 5:
    The answer is 10 because "Large input.".
  The answer is 0 because "Small input.".
Score 1 and let points be the result.
Explain points.
'''
        self.assertEqual(self.run_source(source), ["Small input. (n was 1)"])


if __name__ == "__main__":
    unittest.main()
