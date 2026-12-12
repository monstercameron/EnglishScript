import unittest

from englishscript import EnglishError, compile_source


PRIVATE_SOURCE = '''EnglishScript 1.13.
A person has a private pin (number).
There is a person called Alice whose pin is 1234.
To check a p (person), giving (text):
  If p's pin is 1234:
    The answer is "ok" because "PIN matched.".
  The answer is "no".
To relay an e (explanation), giving (text):
  The answer is e's summary.
Check Alice and let verdict be the result.
Explain why verdict is "ok" and let why be the explanation.
Relay why and let forwarded be the result.
Say forwarded.
'''


class ExplanationPrivacyPropagationTests(unittest.TestCase):
    def test_private_explanation_cannot_be_shown_after_helper_relay(self):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(PRIVATE_SOURCE)
        self.assertEqual(ctx.exception.key, "privacy")
        self.assertIn("private data", ctx.exception.message)
        self.assertIn("Release it as public first", ctx.exception.message)

    def test_public_explanation_can_be_shown_after_helper_relay(self):
        source = PRIVATE_SOURCE.replace("private pin", "pin")
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(len(output), 1)
        self.assertIn("PIN matched", output[0])

    def test_explicitly_released_private_explanation_can_be_shown_after_relay(self):
        source = PRIVATE_SOURCE.replace(
            "Relay why and let forwarded be the result.\nSay forwarded.",
            'Release why as public because "redacted for support".\n'
            "Relay why and let forwarded be the result.\nSay forwarded.",
        )
        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(len(output), 1)
        self.assertIn("PIN matched", output[0])


if __name__ == "__main__":
    unittest.main()
