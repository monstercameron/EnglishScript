import unittest

from englishscript import EnglishError, compile_source


def source(private=False, indirect=True):
    pin = "private pin" if private else "pin"
    invoke = """To invoke an action (verb taking nothing, giving (text)), giving (text):
  Perform the action and let outcome be the result.
  The answer is outcome.
Let action (verb taking nothing, giving (text)) be the verb peek.
Invoke action and let verdict be the result.""" if indirect else "Peek and let verdict be the result."
    return f'''EnglishScript 1.13.
A person has a {pin} (number).
There is a person called Alice whose pin is 1234.
To peek, giving (text):
  If Alice's pin is 1234:
    The answer is "done".
  The answer is "other".
{invoke}
Explain verdict.
'''


class TestPerformTrace(unittest.TestCase):
    def test_indirect_call_cannot_explain_a_private_branch(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source(private=True))
        self.assertIn("private", str(caught.exception).lower())

    def test_indirect_call_to_public_verb_remains_explainable(self):
        output = []
        compile_source(source()).run(out=output.append)
        self.assertEqual(output, ["verdict is done (Alice's pin was 1,234)."])

    def test_direct_call_to_public_verb_remains_explainable(self):
        output = []
        compile_source(source(indirect=False)).run(out=output.append)
        self.assertEqual(output, ["verdict is done (Alice's pin was 1,234)."])


if __name__ == "__main__":
    unittest.main()
