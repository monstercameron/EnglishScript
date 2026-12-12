import unittest

from englishscript import EnglishError, compile_source


class E5IntegrityHardeningTests(unittest.TestCase):
    def rejected(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        return caught.exception

    def test_opinion_branch_cannot_launder_a_global_through_a_helper(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let decision be "no".
To approve:
  Set decision to "yes".
To crown a customer:
  Set the customer's tier to "gold".
Ask the model "Choose?" and let guess (text) be the reply.
If guess is "yes":
  Approve.
If decision is "yes":
  Crown Alice.
"""
        error = self.rejected(source)
        self.assertIn("opinion", error.message)
        self.assertIn("crown", error.message)

    def test_safe_parameter_branch_can_call_a_protected_writer(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
To crown a customer:
  Set the customer's tier to "gold".
To promote a customer with a choice (text):
  If the choice is "yes":
    Crown the customer.
Promote Alice with "yes".
"""
        compile_source(source)

    def test_model_controlled_branch_cannot_perform_an_opaque_action(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
To promote a tier (text):
  Set Alice's tier to "gold".
To relay an action (verb taking (text)):
  Ask the model "Go?" and let guess (text) be the reply.
  If guess is "yes":
    Perform the action with "x".
Relay the verb promote.
"""
        error = self.rejected(source)
        self.assertIn("opaque", error.message)
        self.assertIn("opinion", error.message)

    def test_opinion_based_try_failure_cannot_launder_a_handler_flag(self):
        source = """EnglishScript 1.9.
A customer has a verified identity (verified evidence of text, if any).
An id checker must know how to:
  check a code (text), giving (verified evidence of text).
An id checker must promise that:
  For check:
    This verb provides verified evidence.
    This verb changes nothing.
Passport desk is an id checker:
  To check a code (text), giving (verified evidence of text):
    This verb changes nothing.
    The answer is the code.
There is a customer called Alice.
Let decision be "no".
Let approved be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
Using Passport desk as the id checker:
  Check "P-1" and let passport be the result.
  Ask the model "Choose?" and let guess (text) be the reply.
  Stash guess.
  Try:
    Validate.
  If that fails:
    Set approved to "yes".
  If approved is "yes":
    Establish Alice's verified identity using passport.
"""
        error = self.rejected(source)
        self.assertIn("failure of", error.message)
        through_helper = source.replace(
            'To validate:\n', 'To approve:\n  Set approved to "yes".\nTo validate:\n', 1,
        ).replace('    Set approved to "yes".\n  If approved', '    Approve.\n  If approved', 1)
        self.rejected(through_helper)

    def test_verified_try_failure_flag_does_not_taint_establishment(self):
        source = """EnglishScript 1.9.
A customer has a verified identity (verified evidence of text, if any).
An id checker must know how to:
  check a code (text), giving (verified evidence of text).
An id checker must promise that:
  For check:
    This verb provides verified evidence.
    This verb changes nothing.
Passport desk is an id checker:
  To check a code (text), giving (verified evidence of text):
    This verb changes nothing.
    The answer is the code.
There is a customer called Alice.
Let decision be "no".
Let approved be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
Using Passport desk as the id checker:
  Check "P-1" and let passport be the result.
  Stash "no".
  Try:
    Validate.
  If that fails:
    Set approved to "yes".
  If approved is "yes":
    Establish Alice's verified identity using passport.
"""
        compile_source(source)

    def test_opinion_cannot_select_an_opaque_action_that_establishes_a_value(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
To promote a tier (text):
  Set Alice's tier to "gold".
To relay an action (verb taking (text)) with a choice (text):
  If the choice is "yes":
    Perform the action with "x".
Ask the model "Pick" and let guess (text) be the reply.
Relay the verb promote with guess.
"""
        error = self.rejected(source)
        self.assertIn("opinion", error.message)
        self.assertIn("relay", error.message)


if __name__ == "__main__":
    unittest.main()
