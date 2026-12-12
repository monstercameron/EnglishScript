import unittest

from englishscript import EnglishError, compile_source, prove_source


class NonemptyAnswerTests(unittest.TestCase):
    def test_explicit_nonempty_answer_contract_is_proved(self):
        source = '''To find values, giving (list of numbers):
  This verb gives at least one answer.
  The answer is a list of 1 and 2.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds"])

    def test_empty_answer_fails_the_nonempty_contract(self):
        source = '''To find values, giving (list of numbers):
  This verb gives at least one answer.
  The answer is an empty list of numbers.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "fails"])

    def test_empty_workout_cannot_justify_narrowed_selection(self):
        source = '''To work out the scores (list of numbers):
  This value gives at least one answer.
  The answer is an empty list of numbers.
Let smallest score (number) be the smallest of the scores.
'''
        results, _, _ = prove_source(source)
        promise_results = [result for result in results if result.line is not None
                           and result.line.text.strip() == "This value gives at least one answer."]

        self.assertIn("fails", [result.status for result in promise_results])

    def test_nonempty_workout_narrows_all_selection_results(self):
        source = '''To work out the scores (list of numbers):
  This value gives at least one answer.
  The answer is a list of 3 and 8 and 5.
Let first score (number) be the first of the scores.
Let last score (number) be the last of the scores.
Let smallest score (number) be the smallest of the scores.
Let largest score (number) be the largest of the scores.
Let average score (number) be the average of the scores.
Say "{first score}, {last score}, {smallest score}, {largest score}, {average score}".
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds"])
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["3, 5, 3, 8, 5.3333"])

    def test_mutated_or_empty_lists_remain_optional(self):
        for source in (
            'Let scores be an empty list of numbers.\n'
            'Let selected (number) be the first of scores.\n',
            'Let scores be a list of 3 and 8.\n'
            'Remove 3 from scores.\n'
            'Remove 8 from scores.\n'
            'Let selected (number) be the first of scores.\n',
            'To work out the offered scores (list of numbers):\n'
            '  This value gives at least one answer.\n'
            '  The answer is a list of 3 and 8.\n'
            'Let mutable scores be the offered scores.\n'
            'Remove 3 from mutable scores.\n'
            'Remove 8 from mutable scores.\n'
            'Let selected (number) be the first of mutable scores.\n',
        ):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
