import unittest

from englishscript import EnglishError, compile_source


class GuaranteedMedianTests(unittest.TestCase):
    def test_nonempty_answer_contract_makes_median_required(self):
        source = '''To work out the scores (list of numbers):
  This value gives at least one answer.
  The answer is a list of 3 and 8 and 5 and 9.
Let middle score (number) be the median of the scores.
Say middle score.
'''
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["6.5"])

    def test_empty_and_mutated_lists_keep_median_optional(self):
        for source in (
            'Let scores be an empty list of numbers.\n'
            'Let middle score (number) be the median of scores.\n',
            'Let scores be a list of 3 and 8.\n'
            'Remove 3 from scores.\n'
            'Remove 8 from scores.\n'
            'Let middle score (number) be the median of scores.\n',
            'To work out the offered scores (list of numbers):\n'
            '  This value gives at least one answer.\n'
            '  The answer is a list of 3 and 8.\n'
            'Let mutable scores be the offered scores.\n'
            'Remove 3 from mutable scores.\n'
            'Remove 8 from mutable scores.\n'
            'Let middle score (number) be the median of mutable scores.\n',
        ):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_empty_median_is_nothing_when_left_optional(self):
        source = '''Let scores be an empty list of numbers.
Let middle score be the median of scores.
Say whether middle score is nothing.
'''
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["yes"])


if __name__ == "__main__":
    unittest.main()
