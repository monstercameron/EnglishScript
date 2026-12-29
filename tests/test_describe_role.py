import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main


class DescribeRoleCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "service.english"
        self.source.write_text("""A customer has a label (text) and a private pin (number).
A customer view of a customer shows:
  Its label.
To greet a chosen customer (customer):
  Say the chosen customer's label.
A customer may greet when the chosen customer's label is "Ada".
Nobody may greet when the chosen customer's pin is 314159.
To export:
  Say "exported".
Only a manager may export.
A manager is a kind of customer.
""", encoding="utf-8")
        self.out = io.StringIO()
        self.err = io.StringIO()

    def run_cli(self, *args):
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return main([str(self.source), *args])

    def test_role_query_lists_public_operations_and_redacts_private_policy(self):
        code = self.run_cli("--describe", "--role", "customer", "--format", "json")
        self.assertEqual(code, 0, self.err.getvalue())
        payload = json.loads(self.out.getvalue())
        self.assertEqual(payload["actor"], "customer")
        verbs = {entry["verb"]: entry for entry in payload["verbs"]}
        self.assertEqual(set(verbs), {"greet"})
        self.assertEqual(verbs["greet"]["authority"][0]["condition"], "the chosen customer\'s label is \"Ada\"")
        private_rules = [r for r in verbs["greet"]["authority"] if r["private_condition"]]
        self.assertEqual(len(private_rules), 1)
        self.assertEqual(private_rules[0]["condition"], "withheld")
        self.assertNotIn("pin", self.out.getvalue())
        self.assertNotIn("314159", self.out.getvalue())

    def test_role_markdown_shows_public_authority_and_withholds_private_rule(self):
        code = self.run_cli("--describe", "--role", "customer")
        self.assertEqual(code, 0, self.err.getvalue())
        output = self.out.getvalue()
        self.assertIn('A customer may greet when the chosen customer\'s label is "Ada".', output)
        self.assertIn("a conditional rule depends on private information; its details are withheld", output)
        self.assertNotIn("pin", output)
        self.assertNotIn("314159", output)

    def test_project_describe_forwards_role_alias(self):
        project = self.source.parent / "project.english"
        project.write_text("Project Service.\nVersion 1.0.0.\nThe main program is service.\n", encoding="utf-8")
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            code = main(["describe", str(project.parent), "--role", "manager", "--format", "json"])
        self.assertEqual(code, 0, self.err.getvalue())
        payload = json.loads(self.out.getvalue())
        self.assertEqual(payload["actor"], "manager")
        self.assertEqual({entry["verb"] for entry in payload["verbs"]}, {"greet", "export"})


if __name__ == "__main__":
    unittest.main()
