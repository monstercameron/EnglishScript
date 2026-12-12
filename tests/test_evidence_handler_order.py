import unittest

from englishscript import EnglishError, compile_source


class E5HandlerOrderingTests(unittest.TestCase):
    def rejected(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        return caught.exception

    def test_failure_flag_guarding_protected_writer_is_refused(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let decision be "no".
Let approved be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
To crown a customer:
  Set the customer's tier to "gold".
Ask the model "Choose?" and let guess (text) be the reply.
Stash guess.
Try:
  Validate.
If that fails:
  Set approved to "yes".
If approved is "yes":
  Crown Alice.
"""
        error = self.rejected(source)
        self.assertIn("failure of", error.message)

    def test_failure_flag_guarding_opaque_perform_is_refused(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let decision be "no".
Let approved be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
To promote a tier (text):
  Set Alice's tier to "gold".
To relay an action (verb taking (text)):
  If approved is "yes":
    Perform the action with "x".
Ask the model "Choose?" and let guess (text) be the reply.
Stash guess.
Try:
  Validate.
If that fails:
  Set approved to "yes".
Relay the verb promote.
"""
        error = self.rejected(source)
        self.assertIn("opinion", error.message)

    def test_two_failure_flags_propagate_before_guard_checks(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let decision be "no".
Let approved be "no".
Let confirmed be "no".
Let settled be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
To validate again:
  If approved is "yes":
    Fail because "still flagged".
To validate twice:
  If confirmed is "yes":
    Fail because "still flagged again".
To crown a customer:
  Set the customer's tier to "gold".
Ask the model "Choose?" and let guess (text) be the reply.
Stash guess.
Try:
  Validate.
If that fails:
  Set approved to "yes".
Try:
  Validate again.
If that fails:
  Set confirmed to "yes".
Try:
  Validate twice.
If that fails:
  Set settled to "yes".
If settled is "yes":
  Crown Alice.
"""
        error = self.rejected(source)
        self.assertIn("failure of", error.message)

    def test_verified_try_failure_does_not_taint_a_flag(self):
        source = """EnglishScript 1.9.
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let decision be "no".
Let approved be "no".
To stash a choice (text):
  Set decision to the choice.
To validate:
  If decision is "yes":
    Fail because "flagged".
To crown a customer:
  Set the customer's tier to "gold".
Stash "no".
Try:
  Validate.
If that fails:
  Set approved to "yes".
If approved is "yes":
  Crown Alice.
"""
        compile_source(source)


if __name__ == "__main__":
    unittest.main()
