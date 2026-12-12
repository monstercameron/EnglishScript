import unittest

from englishscript import EnglishError, compile_source


class StructuredExamples(unittest.TestCase):
    def test_isolated_cases_exercise_the_same_procedure(self):
        program = compile_source('''Use structured English.
Let total be 0.
To increment:
  Add 1 to total.
Example "One increment":
  Increment.
  Let observed be total.
  Expect observed to be 1.
Example "Fresh state":
  Let observed be total.
  Expect observed to be 0.
Example "Counterexample":
  Increment.
  Expect total to be 2.
''')
        self.assertEqual(program.test(), [])
        outcomes = {title: [case.held for case in cases]
                    for (_, title), cases in program.test_examples().items()}
        self.assertEqual(outcomes, {"One increment": [True], "Fresh state": [True], "Counterexample": [False]})

    def test_rejects_invalid_examples_at_compile_time(self):
        for text in ('Example "Empty":', 'Example "Typo":\n  Frobnicate.', 'Example "A":\n  Say 1.\nExample "A":\n  Say 2.'):
            with self.subTest(source=text), self.assertRaises(EnglishError):
                compile_source("Use structured English.\n" + text + "\n")
