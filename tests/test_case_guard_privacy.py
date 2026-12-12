import unittest

from englishscript import EnglishError, compile_source


PRIVATE_GUARD = '''A user has a {privacy} pin (number).
There is a user called Ada whose pin is 42.
To probe with a g (number):
  Depending on the g:
    For anything, when Ada's pin is the g:
      {matched}
    Otherwise:
      {unmatched}
  {after}
'''


def tool_call(body):
    return body + (
        'Ask the model "Q" and let r (text) be the reply, allowing up to 32 calls to:\n'
        '  {verb}.\n'
    )


class CaseGuardPrivacyTests(unittest.TestCase):
    def test_choice_table_cannot_report_private_matches_to_a_model(self):
        source = """A user has a private pin (number).
There is a user called Ada whose pin is 42.
To probe with a guess (number), giving (text):
  Choose the answer by the guess:
    For anything, when Ada's pin is the guess, use "hit".
    Otherwise, use "miss".
"""
        request = tool_call(source).replace("{verb}", "Probe with a guess")
        self.assert_private_rejection(request)
        compile_source(request.replace("private pin", "pin"))

    def test_explanation_cannot_identify_the_case_chosen_by_a_private_guard(self):
        source = """A user has a private pin (number).
There is a user called Ada whose pin is 42.
To probe with a g (number), giving (text):
  Let seen be "no".
  Depending on the g:
    For anything, when Ada's pin is the g:
      Set seen to "yes".
    Otherwise:
      Set seen to "no".
  The answer is "done".
Probe with 42 and let outcome be the result.
Explain outcome.
"""
        self.assert_private_rejection(source)
        output = []
        compile_source(source.replace("private pin", "pin")).run(output.append)
        self.assertIn("Ada's pin", output[0])

    def assert_private_rejection(self, src):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        self.assertEqual(ctx.exception.key, "privacy", ctx.exception.message)

    def test_private_case_guard_stop_and_later_failure_are_not_tool_observable(self):
        src = PRIVATE_GUARD.format(
            privacy="private", matched="Stop.", unmatched="Let z be 0.", after='Fail because "no".'
        )
        self.assert_private_rejection(tool_call(src).replace("{verb}", "Probe with a g"))

    def test_private_guarded_case_failure_is_rejected(self):
        src = PRIVATE_GUARD.format(
            privacy="private", matched='Fail because "hit".', unmatched="Let z be 0.", after="Let z be 1."
        )
        self.assert_private_rejection(tool_call(src).replace("{verb}", "Probe with a g"))

    def test_private_guard_fallthrough_into_otherwise_failure_is_rejected(self):
        src = PRIVATE_GUARD.format(
            privacy="private", matched="Let z be 0.", unmatched='Fail because "miss".', after="Let z be 1."
        )
        self.assert_private_rejection(tool_call(src).replace("{verb}", "Probe with a g"))

    def test_private_case_guard_propagates_through_allowed_caller_tool(self):
        src = PRIVATE_GUARD.format(
            privacy="private", matched="Stop.", unmatched="Let z be 0.", after='Fail because "no".'
        )
        src += "To relay with a g (number):\n  Probe with a g.\n"
        self.assert_private_rejection(tool_call(src).replace("{verb}", "Relay with a g"))

    def test_public_case_guard_does_not_create_privacy_rejection(self):
        src = PRIVATE_GUARD.format(
            privacy="", matched="Stop.", unmatched="Let z be 0.", after='Fail because "no".'
        )
        compile_source(tool_call(src).replace("{verb}", "Probe with a g"))


if __name__ == "__main__":
    unittest.main()
