import json
import unittest

from englishscript import EnglishError
from englishscript.describe import build_certificate, describe_program, render_certificate


class DescribeProgramTests(unittest.TestCase):
    def setUp(self):
        self.source = '''A customer has a label (text) and a private pin (number).
A customer starts with a pin of 271828.
A customer view of a customer shows:
  Its label.
A customer view of a customer may never reveal its pin.
There is a customer called Ada whose label is "Ada" and whose pin is 314159.
A manager is a kind of customer.
To greet a chosen customer (customer):
  Say the chosen customer's label.
A customer may greet when the chosen customer's pin is 314159.
To inspect a customer:
  Say the customer's label.
Only a manager may inspect.
'''

    def test_every_format_is_valid_and_redacts_private_values(self):
        markdown = describe_program(self.source, fmt="markdown", actor="customer")
        self.assertIn("customer view of customer shows: label", markdown)
        self.assertNotIn("314159", markdown)
        self.assertNotIn("271828", markdown)

        payloads = {
            fmt: json.loads(describe_program(self.source, fmt=fmt, actor="customer"))
            for fmt in ("json", "openapi", "mcp-tools")
        }
        encoded = json.dumps(payloads, ensure_ascii=False)
        self.assertNotIn("314159", encoded)
        self.assertNotIn("271828", encoded)
        self.assertNotIn("pin", json.dumps(payloads["mcp-tools"], ensure_ascii=False))

        desc = payloads["json"]
        self.assertEqual(desc["role_views"][0]["shows"], ["label"])
        tool = payloads["mcp-tools"]["tools"][0]
        self.assertEqual([entry["name"] for entry in payloads["mcp-tools"]["tools"]], ["greet"])
        self.assertEqual(tool["inputSchema"]["properties"]["chosen customer"]["properties"].keys(), {"label"})
        self.assertTrue(tool["annotations"]["authority"])
        self.assertTrue(tool["annotations"]["authority"][0]["private_condition"])
        self.assertEqual(tool["annotations"]["authority"][0]["condition"], "withheld")
        self.assertNotIn("pin", json.dumps(payloads["openapi"], ensure_ascii=False))

    def test_unknown_actor_and_format_are_refused(self):
        with self.assertRaisesRegex(EnglishError, 'This program has no actor kind called "visitor"'):
            describe_program(self.source, actor="visitor")
        with self.assertRaisesRegex(EnglishError, "Choose one of: markdown, json, openapi, mcp-tools"):
            describe_program(self.source, fmt="yaml")

    def test_description_does_not_publish_the_source_machine_path(self):
        payload = json.loads(describe_program(self.source, fmt="json", name=r"C:\private\deploy\service.english"))
        self.assertEqual(payload["file"], "service.english")
        self.assertNotIn("C:\\private\\deploy", json.dumps(payload, ensure_ascii=False))

    def test_constrained_types_include_bounds_lengths_and_patterns(self):
        source = '''A quantity is a whole number between 2 and 8.
A short code is text whose length is between 3 and 6.
A code pattern looks like "#" and 3 digits.
A tagged code is text matching a code pattern.
A parcel has a quantity (quantity), a label (short code) and a code (tagged code).
'''
        payload = json.loads(describe_program(source, fmt="json"))
        schemas = {entry["name"]: entry["schema"] for entry in payload["refinements"]}
        self.assertEqual(schemas["quantity"]["minimum"], 2)
        self.assertEqual(schemas["quantity"]["maximum"], 8)
        self.assertEqual(schemas["short code"]["minLength"], 3)
        self.assertEqual(schemas["short code"]["maxLength"], 6)
        self.assertIn("patternDescription", schemas["tagged code"])

    def test_guarantee_tier_never_promotes_unchecked_declaration(self):
        source = "To archive:\n  Say \"done\".\n"
        payload = json.loads(describe_program(source, fmt="json"))
        self.assertEqual(payload["verbs"][0]["guarantee_tier"], "unchecked")

    def test_adaptations_are_reported_without_claiming_they_are_proved(self):
        source = '''Imagine sketch (text):
  The answer is "IMAGINARY_SECRET_93".
Adapt sketch to reality using "PROJECTED_SECRET_72" and let actual be the result.
Say actual.
'''
        certificate = build_certificate(source, name="adaptation.english")
        self.assertEqual(len(certificate.conditional), 1)
        disclosure = certificate.conditional[0]
        self.assertEqual(disclosure["kind"], "adaptation")
        self.assertEqual(disclosure["status"], "recorded")
        self.assertNotIn("IMAGINARY_SECRET_93", json.dumps(disclosure))
        self.assertNotIn("PROJECTED_SECRET_72", json.dumps(disclosure))
        self.assertNotIn("actual", json.dumps(disclosure))

        as_json = render_certificate(certificate, fmt="json")
        self.assertEqual(json.loads(as_json)["conditional"][0]["status"], "recorded")
        self.assertNotIn("IMAGINARY_SECRET_93", as_json)
        markdown = render_certificate(certificate)
        self.assertIn("## Recorded Adaptation Disclosures", markdown)
        self.assertIn("does not claim that the projection is sound or proved", markdown)
        self.assertNotIn("IMAGINARY_SECRET_93", markdown)
        self.assertNotIn("PROJECTED_SECRET_72", markdown)


if __name__ == "__main__":
    unittest.main()
