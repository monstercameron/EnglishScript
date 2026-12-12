import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from englishscript import compile_source, prove_source
from englishscript._panels import Panel, Perspective
from englishscript.describe import _panel_audit_records, build_certificate, render_certificate


PANEL = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
'''

class PanelCertificateTests(unittest.TestCase):
    def test_cli_certificate_reports_declared_personas_as_empirical_not_independent(self):
        with tempfile.TemporaryDirectory() as temp:
            source_path = Path(temp) / "panel.english"
            source_path.write_text(PANEL, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "englishscript", str(source_path), "--certificate", "--format", "json"],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        certificate = json.loads(result.stdout)
        self.assertEqual(len(certificate["panels"]), 1)
        panel = certificate["panels"][0]
        self.assertEqual(panel["name"], "review panel")
        self.assertEqual(panel["same_provider_personas"], [
            "financial advisor", "customer advocate", "operations manager",
        ])
        self.assertEqual(panel["accuracy"], "empirical")
        self.assertIn("independence", panel["independence"])
        self.assertNotIn("panel_voting_proofs", certificate)
        self.assertEqual(
            [item["category"] for item in certificate["empirical"] if item["category"] == "panel_accuracy"],
            ["panel_accuracy"],
        )

    def test_provider_aliases_are_requests_and_never_static_bindings(self):
        panel = Panel("mixed review", (
            Perspective("finance", "provider-a", "family-a"),
            Perspective("customer", "provider-b", "family-b"),
            Perspective("operations", "provider-a", "family-a"),
        ))
        compiler = SimpleNamespace(
            panel_definitions=[("mixed review", panel, object())],
            can_see=lambda _unit, _key: True,
        )

        record = _panel_audit_records(compiler)[0]
        encoded = json.dumps(record, sort_keys=True)

        self.assertEqual(record["requested_provider_aliases"], ["provider-a", "provider-b"])
        self.assertIn("unverified", record["independence"])
        self.assertEqual(record["provider_bindings"], "unverified from static source")
        self.assertTrue(all(item["runtime_binding"] == "not established by static source"
                            for item in record["perspectives"]))
        self.assertEqual(record["perspectives"][0]["declared_provider_family"], "family-a")
        self.assertNotIn("judge", encoded)
        self.assertNotIn("handler", encoded)

    def test_unrelated_approval_proof_is_not_attributed_to_the_panel(self):
        source = PANEL + '''To work out the approval label (text):
  By the end, the answer is "approval".
  The answer is "approval".
'''
        results, rules, _compiler = prove_source(source)
        cert = build_certificate(source, proved=(results, rules, _compiler))
        payload = json.loads(render_certificate(cert, fmt="json"))
        markdown = render_certificate(cert)

        self.assertTrue(any(result.status == "holds" for result in results))
        self.assertTrue(any("approval" in item["claim"].lower() for item in payload["unconditional"]))
        self.assertNotIn("panel_voting_proofs", payload)
        self.assertNotIn("Proved Vote-Related Claims", markdown)
        self.assertIn("Empirical Properties", markdown)
        self.assertTrue(any(item["category"] == "panel_accuracy" for item in payload["empirical"]))

    def test_failed_vote_claim_is_never_listed_as_a_proved_guarantee(self):
        source = PANEL + '''To work out the false vote (approval) for a vote (approval):
  By the end, the answer is the vote.
  The answer is approve.
'''
        results, rules, compiler = prove_source(source)
        cert = build_certificate(source, proved=(results, rules, compiler))

        self.assertTrue(any(result.status == "fails" for result in results))
        self.assertFalse(any("false vote" in item["claim"].lower()
                             for item in cert.unconditional + cert.conditional))


if __name__ == "__main__":
    unittest.main()
