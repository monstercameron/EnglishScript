import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from englishscript._concept_package import (
    ConceptPackageError,
    build_concept_package,
    compare_replacement,
    serialize_concept_package,
    verify_concept_package,
)


SOURCE = '''EnglishScript 1.22.
A text is urgent according to a judge:
  It means "needs a response soon".
  Examples:
    "The deadline is today.".
  Counterexamples:
    "No action is needed.".
  Borderline examples:
    "This may need attention later.".
  Test cases:
    "Please respond today." is yes.
    "No action is needed." is no.
'''


class FakeJudge:
    actual_call_cost = Fraction(1, 1000)
    worst_case_call_cost = Fraction(1, 1000)

    def __init__(self, good=True, delay=0):
        self.good = good
        self.delay = delay

    def __call__(self, question, state, choices, meanings):
        if self.delay:
            import time
            time.sleep(self.delay)
        expected_yes = "respond" in state.casefold()
        if not self.good:
            expected_yes = not expected_yes
        return 0.9 if expected_yes else 0.1


class ConceptPackageTests(unittest.TestCase):
    def test_invalid_latency_limits_are_refused_before_contacting_either_provider(self):
        for limit in (float("nan"), float("inf"), 0):
            with self.subTest(limit=limit), self.assertRaisesRegex(ConceptPackageError, "latency limit"):
                compare_replacement(SOURCE, "first", "second", public_synthetic=True,
                                    max_p95_ms=limit, connect=lambda _: self.fail("Unexpected connection"))

    def test_export_requires_attestation_and_held_out_cases(self):
        with self.assertRaisesRegex(ConceptPackageError, "explicit public-and-synthetic"):
            build_concept_package(SOURCE)
        no_cases = SOURCE.replace('  Test cases:\n    "Please respond today." is yes.\n    "No action is needed." is no.\n', '')
        with self.assertRaisesRegex(ConceptPackageError, "no held-out test cases"):
            build_concept_package(no_cases, public_synthetic=True)

    def test_package_contains_canonical_concept_and_suite_fingerprints(self):
        package = build_concept_package(SOURCE, public_synthetic=True, name="private/source/path.english")
        encoded = serialize_concept_package(package)
        loaded = verify_concept_package(encoded)
        self.assertEqual(loaded["format"], "englishscript.concept-package")
        self.assertEqual(loaded["transfer"]["model_weights"], "not included")
        self.assertEqual(len(loaded["concepts"][0]["test_cases"]), 2)
        self.assertEqual(loaded["concepts"][0]["concept_hash"], package["concepts"][0]["concept_hash"])
        self.assertNotIn("private/source/path", encoded)
        self.assertIn("not proof of anonymity", encoded)

    def test_tampered_data_and_missing_fingerprints_fail_closed(self):
        package = build_concept_package(SOURCE, public_synthetic=True)
        package["concepts"][0]["test_cases"][0]["subject"] = "changed"
        with self.assertRaisesRegex(ConceptPackageError, "fingerprints do not match"):
            verify_concept_package(package)
        package = build_concept_package(SOURCE, public_synthetic=True)
        del package["concepts"][0]["test_cases"]
        with self.assertRaisesRegex(ConceptPackageError, "needs held-out test cases"):
            verify_concept_package(package)

    def test_package_schema_rejects_unrecognized_fields(self):
        package = build_concept_package(SOURCE, public_synthetic=True)
        package["private_note"] = "must not be smuggled into a portable package"
        with self.assertRaisesRegex(ConceptPackageError, "unsupported fields"):
            verify_concept_package(package)

    def test_pii_and_credential_patterns_in_any_section_refuse_export(self):
        for text in ("reach me at sample@example.test", "call 212-555-0100",
                     "SSN 123-45-6789", "card 4111 1111 1111 1111", "token sk-" + "a" * 20):
            with self.subTest(text=text):
                source = SOURCE.replace('"The deadline is today."', json.dumps(text))
                with self.assertRaisesRegex(ConceptPackageError, "privacy screen"):
                    build_concept_package(source, public_synthetic=True)

    def test_swap_gate_uses_held_out_cases_and_configured_cost_profiles(self):
        def connect(spec):
            return (None, FakeJudge())
        report = compare_replacement(SOURCE, "old-test", "new-test", public_synthetic=True, connect=connect)
        self.assertTrue(report["passed"])
        self.assertEqual(report["old_report"].concepts[0]["total"], 2)
        self.assertLess(report["new_p95_ms"], 200)
        self.assertEqual(report["new_accuracy"], report["old_accuracy"])
        self.assertTrue(any("empirical" in item.casefold() for item in report["evidence_limits"]))

    def test_swap_refuses_quality_regression_and_unknown_cost(self):
        def connect(spec):
            return (None, FakeJudge(good=spec != "candidate"))
        report = compare_replacement(SOURCE, "old-test", "candidate", public_synthetic=True, connect=connect)
        self.assertFalse(report["passed"])
        self.assertTrue(report["regressions"])
        def unpriced_connect(spec):
            return (None, lambda *_: 0.9)
        with self.assertRaisesRegex(ConceptPackageError, "no configured per-call cost"):
            compare_replacement(SOURCE, "unpriced-one", "unpriced-two", public_synthetic=True,
                                connect=unpriced_connect)
        free_to_paid = compare_replacement(SOURCE, "person", "jev", public_synthetic=True,
                                           connect=lambda _: (None, lambda *_: 0.9))
        self.assertFalse(free_to_paid["passed"])
        self.assertTrue(any("cost" in reason for reason in free_to_paid["reasons"]))

    def test_swap_refuses_cost_regression_and_p95_at_or_above_limit(self):
        def priced(spec, delay=0):
            judge = FakeJudge(delay=delay)
            judge.actual_call_cost = Fraction(1, 1000) if spec == "old" else Fraction(2, 1000)
            judge.worst_case_call_cost = judge.actual_call_cost
            return (None, judge)
        report = compare_replacement(SOURCE, "old", "new", public_synthetic=True,
                                     connect=lambda spec: priced(spec))
        self.assertFalse(report["passed"])
        self.assertTrue(any("average cost" in reason for reason in report["reasons"]))

        def slow_connect(spec):
            return (None, FakeJudge(delay=0.205 if spec == "slow" else 0))
        report = compare_replacement(SOURCE, "old", "slow", public_synthetic=True, connect=slow_connect)
        self.assertFalse(report["passed"])
        self.assertTrue(any("p95 latency" in reason for reason in report["reasons"]))

    def test_swap_refuses_when_no_held_out_cases_exist_before_connecting(self):
        source = SOURCE.replace('  Test cases:\n    "Please respond today." is yes.\n    "No action is needed." is no.\n', '')
        connect = unittest.mock.Mock()
        with self.assertRaisesRegex(ConceptPackageError, "no held-out test cases"):
            compare_replacement(source, "old-test", "new-test", public_synthetic=True, connect=connect)
        connect.assert_not_called()

    def test_cli_exports_and_runs_replacement_gate(self):
        from englishscript.__main__ import main
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "concept.english"
            path.write_text(SOURCE, encoding="utf-8")
            output_path = Path(temporary) / "portable.json"
            with patch("sys.stdout") as stdout:
                self.assertEqual(main([str(path), "--concept-package", str(output_path), "--public-synthetic"]), 0)
            self.assertEqual(verify_concept_package(output_path.read_text(encoding="utf-8"))["format"],
                             "englishscript.concept-package")
            before = path.read_text(encoding="utf-8")
            with patch("sys.stderr") as stderr:
                self.assertEqual(main([str(path), "--concept-package", str(path), "--public-synthetic"]), 1)
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            with patch("englishscript.models.connect", side_effect=lambda _: (None, FakeJudge())), patch("sys.stdout") as stdout:
                self.assertEqual(main([str(path), "--eval", "--replace-model", "old-test", "new-test",
                                       "--public-synthetic"]), 0)
            self.assertIn("Model replacement: approved", "".join(str(call.args[0]) for call in stdout.write.call_args_list))

    def test_export_cannot_replace_the_source(self):
        from englishscript.__main__ import main
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "concept.english"
            path.write_text(SOURCE, encoding="utf-8")
            with patch("sys.stderr"):
                self.assertEqual(main([str(path), "--concept-package", str(path), "--public-synthetic"]), 1)
            self.assertEqual(path.read_text(encoding="utf-8"), SOURCE)

    def test_cli_rejects_combining_export_and_evaluation_modes(self):
        from englishscript.__main__ import main
        with self.assertRaises(SystemExit) as caught:
            main(["program.english", "--eval", "--model", "person", "--concept-package", "package.json",
                  "--public-synthetic"])
        self.assertEqual(caught.exception.code, 2)

    def test_cli_requires_public_synthetic_attestation_for_swap(self):
        from englishscript.__main__ import main
        with self.assertRaises(SystemExit) as caught:
            main(["program.english", "--eval", "--replace-model", "old", "new"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
