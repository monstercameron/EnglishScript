import unittest

from englishscript import EnglishError, compile_source


class TestToolPrivacyHardening(unittest.TestCase):
    def test_list_value_privacy_survives_container_first(self):
        src = (
            "A box has a label (text) and a private secret (number).\n"
            'There is a box called B1 whose label is "one" and whose secret is 42.\n'
            'There is a box called B2 whose label is "two" and whose secret is 99.\n'
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "Let g be B1.\n"
            "If Ada's pin is 42:\n"
            "  Set g to B2.\n"
            "Let xs be a list of B1 and g.\n"
            "To work out the chosen label (text):\n"
            "  The answer is (item 2 of xs or else B1)'s label.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Work out the chosen label.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        self.assertEqual(ctx.exception.key, "privacy", ctx.exception.message)

    def test_depending_on_early_exit_protects_post_loop_mutation(self):
        src = (
            "A user has a private pin (number).\n"
            "There is a user called Ada whose pin is 42.\n"
            "Let flag be 0.\n"
            "To check, giving (number):\n"
            "  Let i be 0.\n"
            "  While i is less than 1:\n"
            "    Depending on Ada's pin:\n"
            "      For 42:\n"
            "        Stop repeating.\n"
            "      Otherwise:\n"
            "        Add 1 to i.\n"
            "    Set flag to 1.\n"
            "  The answer is flag.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Ada to:\n'
            "  Check.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        self.assertEqual(ctx.exception.key, "privacy", ctx.exception.message)

    def test_spending_tool_requires_explicit_actor_changes_scope(self):
        src = (
            "A person has a title (text).\n"
            'There is a person called Alice whose title is "Lead".\n'
            "An order has a total (USD).\n"
            'There is an order called Chair whose total is $10.\n'
            "To charge an order:\n"
            "  This verb spends the order's total.\n"
            'Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:\n'
            "  Charge an order.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        self.assertEqual(ctx.exception.key, "authority", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
