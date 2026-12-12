import unittest

from englishscript import compile_source


class OpaqueTraceIsolationTests(unittest.TestCase):
    def test_worked_out_value_does_not_pass_private_facts_to_its_caller(self):
        source = '''EnglishScript 1.13.
A person has a private pin (number).
There is a person called Alice whose pin is 1234.
To work out the response (text) of a n (number):
  Let seen be "no".
  If Alice's pin is 1234:
    Set seen to "yes".
  The answer is "done".
To invoke a fn (pure verb taking (number), giving (text)) on a v (number), giving (text):
  The answer is the result of the fn with the v.
Invoke (the worked-out value response) on 4 and let verdict be the result.
Explain verdict.
'''
        private, public = [], []
        compile_source(source).run(out=private.append)
        compile_source(source.replace("private pin", "pin")).run(out=public.append)
        self.assertIn("verdict is done", private[0])
        self.assertNotIn("pin", private[0].lower())
        self.assertNotIn("1,234", private[0])
        self.assertIn("Alice's pin", public[0])

    def test_private_unused_branch_in_performed_verb_does_not_enter_outer_explanation(self):
        source = '''EnglishScript 1.13.
A person has a private pin (number).
There is a person called Alice whose pin is 1234.
To peek, giving (text):
  Let seen be "no".
  If Alice's pin is 1234:
    Set seen to "yes".
  The answer is "done".
To invoke an action (verb taking nothing, giving (text)), giving (text):
  Perform the action and let outcome be the result.
  The answer is outcome.
Let action (verb taking nothing, giving (text)) be the verb peek.
Invoke action and let verdict be the result.
Explain verdict.
'''
        control = source.replace(
            '  Let seen be "no".\n  If Alice\'s pin is 1234:\n    Set seen to "yes".\n',
            "",
        )
        outputs = []
        compile_source(source).run(out=outputs.append)
        control_outputs = []
        compile_source(control).run(out=control_outputs.append)
        self.assertEqual(outputs, control_outputs)
        self.assertIn("verdict is done", outputs[0])
        self.assertNotIn("pin", outputs[0].lower())


if __name__ == "__main__":
    unittest.main()
