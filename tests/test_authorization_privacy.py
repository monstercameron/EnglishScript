import unittest
from englishscript import EnglishError, compile_source


class AuthorityPrivacyTests(unittest.TestCase):
    def base(self, authorization, extra=""):
        return (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            'There is a person called Helper whose title is "Assistant".\n'
            "A user has a private purse (USD) and a private renewal date (date).\n"
            'There is a user called Ada whose purse is $5 and whose renewal date is the date "2030-01-01".\n'
            "To charge a sum (USD):\n"
            "  This verb spends the sum.\n"
            "Alice may charge a sum.\n"
            + extra + authorization
        )

    def assert_private_policy_rejected(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")
        self.assertIn("delegated denial could reveal", str(caught.exception))

    def test_private_limit_cannot_be_delegated_to_a_model(self):
        source = self.base(
            "Authorize Helper on behalf of Alice to charge up to Ada's purse until tomorrow.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Helper to:\n'
            "  Charge a sum.\n"
        )
        self.assert_private_policy_rejected(source)

    def test_derived_private_limit_cannot_be_used_by_delegated_authority(self):
        source = self.base(
            "Let ceiling be Ada's purse plus $1.\n"
            "Authorize Helper on behalf of Alice to charge up to ceiling until tomorrow.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Helper to:\n'
            "  Charge a sum.\n"
        )
        self.assert_private_policy_rejected(source)

    def test_private_expiry_cannot_be_delegated_to_a_model(self):
        source = self.base(
            "Authorize Helper on behalf of Alice to charge up to $10 until Ada's renewal date.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Helper to:\n'
            "  Charge a sum.\n"
        )
        self.assert_private_policy_rejected(source)

    def test_public_limit_and_expiry_remain_allowed(self):
        source = self.base(
            "Authorize Helper on behalf of Alice to charge up to $10 until tomorrow.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Helper to:\n'
            "  Charge a sum.\n"
            "Say r.\n"
        )
        turns = iter([
            {"tool_call": {"name": "charge", "args": {"sum": "$7"}}},
            "done",
        ])
        history = []

        def model(question, state, shape, complaint):
            if shape["tool_history"]:
                history.extend(shape["tool_history"])
            return next(turns)

        output = []
        compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["done"])
        self.assertIsNone(history[0]["error"])


if __name__ == "__main__":
    unittest.main()
