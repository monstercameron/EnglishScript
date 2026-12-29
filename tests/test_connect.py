import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


PROVIDER = '''To dispatch a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 30.
  By the end, the weight is at most 30.
'''

RECEIVER = '''To receive a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 50.
  By the end, the weight is at most 100.
'''

TOO_NARROW = RECEIVER.replace("at most 50", "at most 20")


class ConnectCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.source = self.folder / "source.english"
        self.target = self.folder / "target.english"

    def cli(self, source, target):
        self.source.write_text(source, encoding="utf-8")
        self.target.write_text(target, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-m", "englishscript", "--connect", str(self.source), str(self.target), "--json"],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )

    def test_directional_contract_entailment_and_source_pins(self):
        result = self.cli(PROVIDER, RECEIVER)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "compatible")
        self.assertTrue(report["read_only"])
        self.assertFalse(report["authority_transfer"])
        self.assertFalse(report["code_generated"])
        self.assertEqual(len(report["sources"][0]["sha256"]), 64)
        candidate = report["candidates"][0]
        self.assertEqual(candidate["status"], "compatible")
        self.assertEqual(candidate["method"], "symbolic implication")
        self.assertIn("at most 30", candidate["guarantees"][0])
        self.assertIn("at most 50", candidate["assumptions"][0])

    def test_directional_counterexample_refuses_narrower_receiver(self):
        result = self.cli(PROVIDER, TOO_NARROW)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        candidate = report["candidates"][0]
        self.assertEqual(report["status"], "refused")
        self.assertEqual(candidate["status"], "incompatible")
        self.assertEqual(candidate["method"], "symbolic counterexample")
        self.assertTrue(candidate["counterexample"])
        witness = Fraction(candidate["counterexample"]["weight"])
        self.assertGreater(witness, 20)
        self.assertLessEqual(witness, 30)

    def test_signature_unit_mismatch_is_refused(self):
        source = "A metre is a unit of length.\n" + PROVIDER.replace(
            "weight (number)", "weight (length)"
        ).replace("at most 30.", "at most 30 metres.")
        receiver = "A second is a unit of time.\n" + RECEIVER.replace(
            "weight (number)", "weight (time)"
        ).replace("at most 50.", "at most 50 seconds.").replace("at most 100.", "at most 100 seconds.")
        result = self.cli(source, receiver)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["candidates"][0]["status"], "refused")
        self.assertEqual(report["candidates"][0]["reason"], "Typed signatures do not match exactly.")

    def test_missing_contract_obligation_is_refused(self):
        source = """To dispatch a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 30.
"""
        result = self.cli(source, RECEIVER)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["candidates"][0]["status"], "refused")
        self.assertIn("no explicit postcondition", report["candidates"][0]["reason"])

    def test_swapped_parameter_names_use_original_source_roles(self):
        source = '''To send a weight (number) with a cost (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20.
  By the end, the weight is at most 20.
'''
        target = '''To receive a cost (number) with a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20.
  By the end, the weight is at most 20.
'''
        result = self.cli(source, target)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        candidate = report["candidates"][0]
        self.assertEqual(candidate["status"], "incompatible")
        self.assertEqual(candidate["method"], "symbolic counterexample")
        self.assertGreater(Fraction(candidate["counterexample"]["cost"]), 20)
        self.assertLessEqual(Fraction(candidate["counterexample"]["weight"]), 20)

    def test_behavior_diff_and_connect_agree_on_swapped_roles(self):
        from englishscript.describe import semantic_diff
        old = '''To transfer a weight (number) with a cost (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20.
  By the end, the weight is at most 20.
'''
        new = '''To transfer a cost (number) with a weight (number):
  This verb changes nothing.
  This verb works only when the weight is at most 20.
  By the end, the weight is at most 20.
'''
        diff = semantic_diff(old, new)
        self.assertFalse(diff["identical_ast"])
        self.assertEqual(diff["compared"][0]["status"], "skipped")
        self.assertEqual(diff["compared"][0]["method"], "not_compared")
        result = self.cli(old, new)
        report = json.loads(result.stdout)
        self.assertEqual(report["candidates"][0]["status"], "incompatible")
        witness = report["candidates"][0]["counterexample"]
        self.assertGreater(Fraction(witness["cost"]), 20)
        self.assertLessEqual(Fraction(witness["weight"]), 20)

    def test_source_guarantee_must_be_proved_from_source_preconditions(self):
        source = PROVIDER.replace("at most 30", "at most 40", 1).replace(
            "at most 30", "at most 20", 1
        )
        result = self.cli(source, RECEIVER)
        self.assertEqual(result.returncode, 1)
        self.assertEqual([problem["kind"] for problem in json.loads(result.stdout)], ["error"])

    def test_opaque_external_operation_is_refused(self):
        source = PROVIDER.replace("This verb changes nothing.", "This verb may ask a model.")
        result = self.cli(source, RECEIVER)
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["candidates"][0]["status"], "refused")
        self.assertIn("runtime effects", report["candidates"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
