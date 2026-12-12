import json
import unittest

from englishscript.describe import describe_program


class InterfaceAllowanceTests(unittest.TestCase):
    def test_descriptions_include_named_caps_and_verb_spend(self):
        source = '''An allowance called Monthly AI has a limit of $5.00.
To greet:
  This verb spends $0.01.
  Say "hello".
'''
        data = json.loads(describe_program(source, fmt="json"))
        self.assertEqual(data["allowances"], [{"name": "monthly ai", "limit_usd": "5", "line": 1}])
        spend = data["verbs"][0]["allowance"]
        self.assertTrue(spend["declared"])
        self.assertEqual(spend["fixed_amount_usd"], "0.01")
        self.assertEqual(spend["expression"], "$0.01")

        markdown = describe_program(source)
        self.assertIn("Each call spends $0.01 USD.", markdown)
        self.assertIn("`monthly ai`: $5 USD", markdown)

        openapi = json.loads(describe_program(source, fmt="openapi"))
        self.assertEqual(openapi["x-allowances"][0]["limit_usd"], "5")
        self.assertTrue(openapi["paths"]["/verbs/greet"]["post"]["x-allowance"]["declared"])
        mcp = json.loads(describe_program(source, fmt="mcp-tools"))
        self.assertEqual(mcp["allowances"][0]["name"], "monthly ai")
        self.assertEqual(mcp["tools"][0]["annotations"]["allowance"]["fixed_amount_usd"], "0.01")

    def test_role_projection_withholds_dynamic_spend_even_when_field_is_public(self):
        source = '''An actor has a title (text).
A customer is a kind of actor.
An order has a buyer (customer), a total (USD) and a status (text).
A customer view of an order shows:
  Its buyer.
  Its status.
To purchase an order:
  This verb spends the order's total.
  Say "paid".
A customer may purchase an order.
'''
        data = json.loads(describe_program(source, fmt="json", actor="customer"))
        allowance = data["verbs"][0]["allowance"]
        self.assertTrue(allowance["declared"])
        self.assertFalse(allowance["disclosed"])
        self.assertIsNone(allowance["expression"])
        self.assertIsNone(allowance["fixed_amount_usd"])
        encoded = json.dumps(data)
        self.assertNotIn("total", encoded)
        self.assertNotIn("order's", encoded)

    def test_verb_without_spend_does_not_claim_an_allowance(self):
        data = json.loads(describe_program('''To greet:
  Say "hello".
''', fmt="json"))
        allowance = data["verbs"][0]["allowance"]
        self.assertEqual(allowance, {
            "declared": False,
            "disclosed": True,
            "expression": None,
            "fixed_amount_usd": None,
            "basis": None,
        })


if __name__ == "__main__":
    unittest.main()
