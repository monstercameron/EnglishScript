import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError
from englishscript.__main__ import main
from englishscript.describe import describe_program, describe_role_question


POLICY_SOURCE = '''An allowance called Monthly AI has a limit of $5.00.
A customer has a label (text) and a private pin (number).
A customer starts with a pin of 271828.
A manager is a kind of customer.
A guest has a label (text).
An order has a code (text), a total (USD) and a private cost (USD).
The profit of an order is its total - its cost.
A customer view of an order shows:
  Its code.
  Its total.
A customer view of an order may never reveal its cost.
An accountant view of an order shows:
  Its total.
  Its cost.
  Its profit.
To place an order for a chosen customer (customer):
  This verb works only when the order's total is at least $1.
  This verb changes only the order's code.
  This verb spends $0.05.
  Within an allowance of $0.50 from Monthly AI:
    Within an allowance of $0.20:
      Say the order's code.
A customer may place when the order's total is at most $100.
Nobody may place when the chosen customer's pin is 314159.
To inspect an order:
  Within an allowance of $0.10:
    Say the order's code.
Only a manager may inspect.
There is a manager called Boss whose label is "Boss".
There is an order called First whose code is "ORD-1", whose total is $10 and whose cost is $4.
Within an allowance of $1.00 from Monthly AI:
  Acting as Boss:
    Inspect First.
'''


class DescribeRolesAndScopesTests(unittest.TestCase):
    def test_author_description_reports_roles_and_lexical_spending_scopes(self):
        data = json.loads(describe_program(POLICY_SOURCE, fmt="json"))
        roles = {entry["role"]: entry for entry in data["roles"]}
        self.assertIn("customer", roles)
        self.assertIn("manager", roles)
        self.assertIn("accountant", roles)

        customer = roles["customer"]
        self.assertEqual([item["verb"] for item in customer["may_do"]], ["place"])
        self.assertEqual(customer["may_see"][0]["kind"], "order")
        self.assertEqual(customer["may_see"][0]["shows"], ["code", "total"])
        self.assertEqual(customer["may_see"][0]["confidential_shown"], [])
        self.assertEqual([item["verb"] for item in customer["refused"]["verbs"]], ["inspect"])
        self.assertIn("Only a manager may inspect.", customer["refused"]["verbs"][0]["reasons"])
        self.assertEqual(len(customer["refused"]["conditional_refusals"]), 2)
        self.assertTrue(any(item["private_condition"] for item in customer["refused"]["conditional_refusals"]))
        self.assertEqual(customer["refused"]["non_disclosure"], [
            {"kind": "order", "view_role": "customer", "properties": ["cost"]},
        ])

        manager = roles["manager"]
        self.assertEqual(manager["parent"], "customer")
        self.assertEqual({item["verb"] for item in manager["may_do"]}, {"place", "inspect"})
        self.assertEqual(manager["may_see"][0]["inherited_from"], "customer")
        self.assertEqual(manager["refused"]["verbs"], [])

        accountant = roles["accountant"]
        self.assertEqual(accountant["may_see"][0]["confidential_shown"], ["cost", "profit"])

        scopes = data["spending_scopes"]
        self.assertEqual(len(scopes), 4)
        place_scopes = [s for s in scopes if s["owner_kind"] == "verb" and s["owner"] == "place"]
        self.assertEqual(len(place_scopes), 2)
        outer, inner = place_scopes
        self.assertEqual(outer["depth"], 1)
        self.assertIsNone(outer["parent_line"])
        self.assertEqual(outer["limit_usd"], "0.5")
        self.assertEqual(outer["from_allowance"], "monthly ai")
        self.assertEqual(outer["from_allowance_limit_usd"], "5")
        self.assertEqual(outer["effective_limit_usd"], "0.5")
        self.assertEqual(inner["depth"], 2)
        self.assertEqual(inner["parent_line"], outer["line"])
        self.assertEqual(inner["limit_usd"], "0.2")
        self.assertEqual(inner["enclosing_limit_usd"], "0.5")
        self.assertEqual(inner["effective_limit_usd"], "0.2")
        self.assertEqual(inner["active_named_allowances"], ["monthly ai"])

        prog_scopes = [s for s in scopes if s["owner_kind"] == "program"]
        self.assertEqual(len(prog_scopes), 1)
        self.assertEqual(prog_scopes[0]["limit_usd"], "1")
        self.assertEqual(prog_scopes[0]["called_verbs"], ["inspect"])

        encoded = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("314159", encoded)
        self.assertNotIn("271828", encoded)

        markdown = describe_program(POLICY_SOURCE, fmt="markdown")
        self.assertIn("## Roles", markdown)
        self.assertIn("## Spending Scopes", markdown)
        self.assertIn("View of `order` may never reveal: cost", markdown)
        self.assertIn("stays confidential: cost, profit", markdown)
        self.assertIn("effective cap $0.2 USD", markdown)
        self.assertNotIn("314159", markdown)
        self.assertNotIn("271828", markdown)

        openapi = json.loads(describe_program(POLICY_SOURCE, fmt="openapi"))
        self.assertEqual(len(openapi["x-spending-scopes"]), 4)
        self.assertEqual(len(openapi["paths"]["/verbs/place"]["post"]["x-spending-scopes"]), 2)
        mcp = json.loads(describe_program(POLICY_SOURCE, fmt="mcp-tools"))
        self.assertEqual(len(mcp["spendingScopes"]), 4)
        place_tool = next(t for t in mcp["tools"] if t["name"] == "place")
        self.assertEqual(len(place_tool["annotations"]["spendingScopes"]), 2)

    def test_author_role_questions_cover_do_see_refuse_and_all_roles(self):
        all_customer = json.loads(describe_program(
            POLICY_SOURCE, fmt="json", question="Describe everything a customer may do."
        ))
        self.assertEqual(all_customer["topics"], ["do", "see", "refuse"])
        self.assertEqual([r["role"] for r in all_customer["roles"]], ["customer"])
        self.assertEqual([v["verb"] for v in all_customer["roles"][0]["may_do"]], ["place"])
        self.assertEqual(all_customer["roles"][0]["may_see"][0]["shows"], ["code", "total"])

        see_only = json.loads(describe_role_question(
            POLICY_SOURCE, "What may a customer see?", fmt="json"
        ))
        self.assertEqual(see_only["topics"], ["see"])
        self.assertNotIn("may_do", see_only["roles"][0])
        self.assertNotIn("refused", see_only["roles"][0])

        refused_only = json.loads(describe_role_question(
            POLICY_SOURCE, "What may a customer not do?", fmt="json"
        ))
        self.assertEqual(refused_only["topics"], ["refuse"])
        self.assertEqual([v["verb"] for v in refused_only["roles"][0]["refused"]["verbs"]], ["inspect"])

        not_see = json.loads(describe_role_question(
            POLICY_SOURCE, "What may a customer not see?", fmt="json"
        ))
        self.assertEqual(not_see["topics"], ["refuse"])

        each_role = json.loads(describe_role_question(
            POLICY_SOURCE, "What may each role do, see and refuse?", fmt="json"
        ))
        self.assertEqual(each_role["topics"], ["do", "see", "refuse"])
        self.assertGreaterEqual(len(each_role["roles"]), 3)

        guest_answer = json.loads(describe_role_question(
            POLICY_SOURCE, "What is a guest refused?", fmt="json"
        ))
        self.assertEqual([r["role"] for r in guest_answer["roles"]], ["guest"])
        self.assertEqual({v["verb"] for v in guest_answer["roles"][0]["refused"]["verbs"]}, {"place", "inspect"})

        md = describe_role_question(POLICY_SOURCE, "Describe everything a customer may do.")
        self.assertIn("# Role Question: Describe everything a customer may do.", md)
        self.assertIn("**May do:**", md)
        self.assertIn("**May see:**", md)
        self.assertIn("**Refused:**", md)
        self.assertNotIn("314159", md)

        with self.assertRaisesRegex(EnglishError, 'no role called "visitor"'):
            describe_role_question(POLICY_SOURCE, "What may a visitor do?")

    def test_dynamic_and_private_spending_scopes_are_withheld_safely(self):
        source = '''An allowance called Monthly AI has a limit of $5.00.
A customer has a label (text).
An order has a code (text), a total (USD) and a private cap (USD).
A customer view of an order shows:
  Its code.
To run public cap for an order:
  Within an allowance of the order's total from Monthly AI:
    Say the order's code.
A customer may run public cap.
To run private cap for an order:
  Within an allowance of the order's cap:
    Say the order's code.
A customer may run private cap.
'''
        author_data = json.loads(describe_program(source, fmt="json"))
        by_verb = {v["verb"]: v["spending_scopes"][0] for v in author_data["verbs"]}
        self.assertTrue(by_verb["run public cap"]["disclosed"])
        self.assertEqual(by_verb["run public cap"]["expression"], "the order's total")
        self.assertTrue(by_verb["run public cap"]["has_dynamic_limit"])
        self.assertEqual(by_verb["run public cap"]["effective_limit_usd"], "5")
        self.assertFalse(by_verb["run private cap"]["disclosed"])
        self.assertIsNone(by_verb["run private cap"]["expression"])

        actor_data = json.loads(describe_program(source, fmt="json", actor="customer"))
        actor_by_verb = {v["verb"]: v["spending_scopes"][0] for v in actor_data["verbs"]}
        self.assertFalse(actor_by_verb["run public cap"]["disclosed"])
        self.assertIsNone(actor_by_verb["run public cap"]["expression"])
        self.assertFalse(actor_by_verb["run private cap"]["disclosed"])
        encoded = json.dumps(actor_data, ensure_ascii=False)
        self.assertNotIn("total", encoded)
        self.assertNotIn("order's", encoded)

    def test_actor_projection_hides_disallowed_verbs_and_private_fields_in_roles_and_scopes(self):
        data = json.loads(describe_program(POLICY_SOURCE, fmt="json", actor="customer"))
        self.assertEqual([r["role"] for r in data["roles"]], ["customer"])
        non_disc = data["roles"][0]["refused"]["non_disclosure"]
        self.assertEqual(non_disc, [{"kind": "order", "view_role": "customer", "count": 1, "details": "withheld"}])
        prog_scopes = [s for s in data["spending_scopes"] if s["owner_kind"] == "program"]
        self.assertEqual(prog_scopes[0]["called_verbs"], [])
        self.assertFalse(any(s["owner"] == "inspect" for s in data["spending_scopes"]))
        encoded = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("cost", encoded)
        self.assertNotIn("pin", encoded)
        self.assertNotIn("314159", encoded)
        self.assertNotIn("271828", encoded)
        self.assertNotIn("inspect", encoded.lower())
        self.assertEqual(data["roles"][0]["refused"]["withheld_verb_count"], 1)

    def test_a_question_goes_to_the_author_on_the_command_line(self):
        def run(*options):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = main([str(path), *options])
                except SystemExit as stopped:
                    code = stopped.code
            return code, out.getvalue(), err.getvalue()

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.english"
            path.write_text(POLICY_SOURCE, encoding="utf-8")
            code, told, _ = run("--describe", "--ask", "What may a customer see?")
            self.assertEqual(code, 0)
            self.assertIn("order", told)
            for options, message in (
                    (("--describe", "--ask", "What may a customer do?", "--actor", "customer"), "does not go with --actor"),
                    (("--check", "--ask", "What may a customer do?"), "--ask doesn't go with --check"),
                    (("--certificate", "--eval-results", str(path) + ".json"), "can't be read"),
                    (("--certificate", "--eval-results", str(path)), "can't be read")):
                with self.subTest(options=options):
                    code, _, problem = run(*options)
                    self.assertEqual(code, 2)
                    self.assertIn(message, problem)

    def test_cli_describe_renders_roles_and_spending_scopes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.english"
            path.write_text(POLICY_SOURCE, encoding="utf-8")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([str(path), "--describe"])
            self.assertEqual(code, 0, err.getvalue())
            rendered = out.getvalue()
            self.assertIn("## Roles", rendered)
            self.assertIn("## Spending Scopes", rendered)
            self.assertNotIn("314159", rendered)


if __name__ == "__main__":
    unittest.main()
