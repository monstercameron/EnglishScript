import unittest

from englishscript.describe import analyze_questions

LOAN = '''A decision is one of pending, approved or declined.
An application has a story (text), a wage (USD), a debt (USD), a confidential tax code (text) and an outcome (decision).
There is an application called First whose story is "New roof" and whose wage is $900 and whose debt is $400 and whose tax code is "A1" and whose outcome is pending.
A worker has a badge (text).
A manager is a kind of worker.

To approve an application:
  Judge "Is this appropriate?" about the application's story and let appropriateness (percent) be the chance.
  If appropriateness is more than 50%:
    Set the application's outcome to approved.

To decline an application:
  Set the application's outcome to declined.
Only a manager may decline.

To work out the spare cash (USD) of an application:
  The answer is the application's wage - the application's debt.

To work out the share (number) of an application:
  The answer is the application's debt / the application's wage.

Let the limits be an empty map from text to number.
Let the ceiling be the entry for "roof" in the limits.
Approve First.
'''


def asked(source, check=None):
    return [(item["line"], item["check"]) for item in analyze_questions(source) if check in (None, item["check"])]


class SevenGapTests(unittest.TestCase):
    def test_a_loan_program_is_asked_about_every_gap(self):
        self.assertEqual(sorted(asked(LOAN)), [
            (7, "confidential_near_ai_without_depends"),
            (7, "unguarded_mutating_verb"),
            (8, "unprotected_external_call"),
            (9, "judge_binary_threshold"),
            (10, "unmanaged_status_lifecycle"),
            (17, "unguarded_money_or_division"),
            (20, "unguarded_money_or_division"),
            (23, "unhandled_optional_lookup"),
        ])

    def test_a_small_program_is_asked_nothing(self):
        self.assertEqual(asked('Let age be 3.\nSay "You are {age}.".\n'), [])

    def test_a_program_that_answers_the_questions_is_not_asked_again(self):
        answered = LOAN.replace('''  Judge "Is this appropriate?" about the application's story and let appropriateness (percent) be the chance.
  If appropriateness is more than 50%:
    Set the application's outcome to approved.
''', '''  Try:
    Judge "Is this appropriate?" about the application's story and let appropriateness (percent) be the chance.
    If appropriateness is more than 80%:
      Set the application's outcome to approved.
    Otherwise if appropriateness is less than 20%:
      Set the application's outcome to declined.
  If that fails:
    Say "Ask a person.".
''').replace("Only a manager may decline.", "Only a manager may decline.\nOnly a manager may approve.").replace("Approve First.\n", "")
        self.assertEqual({check for _, check in asked(answered)}
                         & {"unprotected_external_call", "judge_binary_threshold", "unguarded_mutating_verb"}, set())


class GuardTests(unittest.TestCase):
    head = "A bill has a total (USD), a paid part (USD) and a share count (number).\n"
    checks = "unguarded_money_or_division"

    def test_a_check_around_or_before_the_sum_answers_the_question(self):
        for body in (
            "  If the bill's total is at least the bill's paid part:\n    The answer is the bill's total - the bill's paid part.\n  The answer is $0.\n",
            "  If the bill's total is less than the bill's paid part:\n    The answer is $0.\n  The answer is the bill's total - the bill's paid part.\n",
            "  This value works only when the bill's total is at least the bill's paid part.\n  The answer is the bill's total - the bill's paid part.\n",
            "  If the bill's share count is 0:\n    The answer is $0.\n  The answer is the bill's total / the bill's share count.\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(asked(self.head + "To work out the rest (USD) of a bill:\n" + body, self.checks), [])

    def test_a_check_of_something_else_does_not(self):
        for body in (
            "  If the bill's paid part is at least the bill's total:\n    The answer is the bill's total - the bill's paid part.\n  The answer is $0.\n",
            "  If the bill's share count is at least 0:\n    The answer is the bill's total / the bill's share count.\n  The answer is $0.\n",
            "  If the bill's share count is 0:\n    Let spare be 1.\n  The answer is the bill's total / the bill's share count.\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(len(asked(self.head + "To work out the rest (USD) of a bill:\n" + body, self.checks)), 1)

    def test_a_check_is_forgotten_once_the_values_may_have_changed(self):
        source = self.head + '''To settle a bill:
  If the bill's total is at least the bill's paid part:
    Set the bill's total to $0.
    Let rest be the bill's total - the bill's paid part.
    Say rest.
'''
        self.assertEqual(asked(source, self.checks), [(5, self.checks)])


if __name__ == "__main__":
    unittest.main()
