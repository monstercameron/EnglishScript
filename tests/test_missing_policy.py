import unittest

from englishscript.describe import _compile_full_steps
from englishscript.describe import analyze_questions
from englishscript._questions import missing_find_policy_questions
from englishscript.prover import SFind


class MissingPolicyTests(unittest.TestCase):
    def compile_find(self, source):
        steps, _, _, _, _ = _compile_full_steps(source, name="policy.english")
        return [getattr(step, "sym", None) for step in steps]

    def test_compiler_find_without_none_branch_prompts_for_missing_policy(self):
        nodes = self.compile_find('''Find a quantity (whole number between 1 and 5) where:
  The quantity is 3.
''')

        self.assertIsInstance(nodes[0], SFind)
        self.assertFalse(nodes[0].has_none)
        questions = missing_find_policy_questions(nodes, "policy.english")
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["check"], "unhandled_optional_or_find")
        self.assertEqual(questions[0]["line"], 1)
        self.assertIn("no solution", questions[0]["question"])

    def test_compiler_find_with_none_branch_does_not_prompt(self):
        nodes = self.compile_find('''Find a quantity (whole number between 1 and 5) where:
  The quantity is 3.
If none exists:
  Say "no quantity".
''')

        self.assertIsInstance(nodes[0], SFind)
        self.assertTrue(nodes[0].has_none)
        self.assertEqual(missing_find_policy_questions(nodes, "policy.english"), [])

    def test_non_find_symbols_do_not_prompt(self):
        self.assertEqual(missing_find_policy_questions([None, object()], "policy.english"), [])

    def test_question_analysis_uses_compiled_fallback_state(self):
        missing = '''Find a quantity (whole number between 1 and 5) where:
  The quantity is 3.
'''
        handled = missing + '''If none exists:
  Say "no quantity".
'''

        missing_questions = [
            question for question in analyze_questions(missing, name="policy.english")
            if question["check"] == "unhandled_optional_or_find"
        ]
        handled_questions = [
            question for question in analyze_questions(handled, name="policy.english")
            if question["check"] == "unhandled_optional_or_find"
        ]
        self.assertEqual(len(missing_questions), 1)
        self.assertEqual(handled_questions, [])


if __name__ == "__main__":
    unittest.main()
