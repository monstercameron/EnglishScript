import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript._teaching import (
    TeachingConcept,
    classify_case_failure,
    summarize_failure_categories,
)
from englishscript.describe import build_certificate, describe_program, render_certificate
from englishscript.eval_challenge import evaluate_concepts
from englishscript.models import Transcript


CONCEPT_SOURCE = '''EnglishScript 1.22.
A customer has a label (text).
A message is a record with:
  a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by an unresolved problem or repeated inconvenience".
  Examples:
    "I have called three times and nothing has changed.".
  Counterexamples:
    "Thank you for the update.".
  Borderline examples:
    "I hope this gets resolved soon.".
  Test cases:
    "Still waiting for two weeks." is yes.
    "Could you send my receipt?" is no.
    "Maybe check on this soon." is borderline.
To triage a message, giving (yes or no):
  Recognize whether the message is frustrated with at least 75% confidence and let upset be the result.
  The answer is upset.
A customer may triage.
'''


class ConceptGuaranteeLinkTests(unittest.TestCase):
    def test_failure_categories_classify_all_c11_cutoff_misses(self):
        self.assertIsNone(classify_case_failure("yes", 0.75))
        self.assertEqual(classify_case_failure("yes", 0.10), "false_negative")
        self.assertEqual(classify_case_failure("yes", 0.55), "underconfident_positive")

        self.assertIsNone(classify_case_failure("no", 0.25))
        self.assertEqual(classify_case_failure("no", 0.85), "false_positive")
        self.assertEqual(classify_case_failure("no", 0.45), "overconfident_negative")

        self.assertIsNone(classify_case_failure("borderline", 0.50))
        self.assertEqual(classify_case_failure("borderline", 0.80), "borderline_scored_high")
        self.assertEqual(classify_case_failure("borderline", 0.15), "borderline_scored_low")

        summary = summarize_failure_categories([
            {"expected": "yes", "score": 0.90, "passed": True},
            {"expected": "no", "score": 0.80, "passed": False},
            {"expected": "borderline", "score": 0.95, "passed": False},
            {"expected": "yes", "score": 0.10, "passed": False},
        ])
        self.assertEqual(summary, {
            "borderline_scored_high": 1,
            "false_negative": 1,
            "false_positive": 1,
        })

    def test_passing_evaluation_links_certificate_and_description_as_empirical(self):
        def good_judge(question, state, choices, meanings):
            if "waiting" in state:
                return 0.90
            if "receipt" in state:
                return 0.10
            return 0.50

        report = evaluate_concepts(CONCEPT_SOURCE, listeners=good_judge)
        self.assertTrue(report.passed)

        cert = build_certificate(CONCEPT_SOURCE, name="support.english", eval_summary=report)
        self.assertEqual(cert.unconditional, [])
        self.assertEqual(len(cert.concepts), 1)
        linked = cert.concepts[0]
        self.assertEqual(linked["name"], "frustrated")
        self.assertEqual(linked["link_status"], "linked")
        self.assertEqual(linked["guarantee_status"], "empirical_passed")
        self.assertTrue(linked["passed"])
        self.assertEqual(linked["failure_categories"], {})
        self.assertEqual(linked["evaluation"]["passed_count"], 3)
        self.assertEqual(linked["evaluation"]["total"], 3)
        self.assertEqual(linked["evaluation"]["pass_rate_percent"], 100.0)

        cert_md = render_certificate(cert, fmt="markdown")
        self.assertIn("## Taught Concepts", cert_md)
        self.assertIn("3/3 passed (100.0%) — passed", cert_md)
        self.assertIn("Failure categories: none", cert_md)
        self.assertNotIn("Warning: Warning:", cert_md)

        cert_json = json.loads(render_certificate(cert, fmt="json"))
        self.assertEqual(cert_json["concepts"][0]["link_status"], "linked")

        desc_json = json.loads(describe_program(CONCEPT_SOURCE, fmt="json", eval_summary=report))
        self.assertEqual(desc_json["concepts"][0]["link_status"], "linked")
        self.assertEqual(desc_json["concepts"][0]["evaluation"]["pass_rate_percent"], 100.0)

        desc_md = describe_program(CONCEPT_SOURCE, fmt="markdown", eval_summary=report)
        self.assertIn("## Taught Concepts", desc_md)
        self.assertIn("3/3 passed (100.0%) — passed", desc_md)

        openapi = json.loads(describe_program(CONCEPT_SOURCE, fmt="openapi", eval_summary=report))
        self.assertEqual(openapi["x-concepts"][0]["link_status"], "linked")
        mcp = json.loads(describe_program(CONCEPT_SOURCE, fmt="mcp-tools", eval_summary=report))
        self.assertEqual(mcp["concepts"][0]["link_status"], "linked")

    def test_failing_evaluation_reports_failure_categories_in_certificate_and_description(self):
        def flawed_judge(question, state, choices, meanings):
            if "waiting" in state:
                return 0.90
            if "receipt" in state:
                return 0.82
            return 0.95

        report = evaluate_concepts(CONCEPT_SOURCE, listeners=flawed_judge)
        self.assertFalse(report.passed)

        cert = build_certificate(CONCEPT_SOURCE, name="support.english", eval_summary=report)
        linked = cert.concepts[0]
        self.assertEqual(linked["link_status"], "linked")
        self.assertEqual(linked["guarantee_status"], "empirical_failed")
        self.assertFalse(linked["passed"])
        self.assertEqual(linked["failure_categories"], {
            "borderline_scored_high": 1,
            "false_positive": 1,
        })
        self.assertEqual(len(linked["evaluation"]["failed_cases"]), 2)

        eval_entry = next(item for item in cert.empirical if item["category"] == "eval")
        eval_payload = json.loads(eval_entry["detail"])
        self.assertEqual(eval_payload["concepts"][0]["failure_categories"], {
            "borderline_scored_high": 1,
            "false_positive": 1,
        })
        self.assertEqual(eval_payload["concepts"][0]["link_status"], "linked")

        desc_md = describe_program(CONCEPT_SOURCE, fmt="markdown", eval_summary=report)
        self.assertIn("1/3 passed (33.3%) — failed", desc_md)
        self.assertIn("Failure categories: borderline_scored_high: 1, false_positive: 1", desc_md)

        actor_json = json.loads(describe_program(
            CONCEPT_SOURCE, fmt="json", actor="customer", eval_summary=report
        ))
        self.assertEqual(actor_json["concepts"][0]["failure_categories"], {
            "borderline_scored_high": 1,
            "false_positive": 1,
        })
        for failed in actor_json["concepts"][0]["evaluation"]["failed_cases"]:
            self.assertNotIn("subject", failed)

    def test_unlinked_and_missing_test_cases_fail_closed(self):
        cert = build_certificate(CONCEPT_SOURCE, name="support.english")
        self.assertEqual(cert.concepts[0]["link_status"], "unlinked")
        self.assertEqual(cert.concepts[0]["guarantee_status"], "unevaluated")
        self.assertFalse(cert.concepts[0]["passed"])
        self.assertIn("unlinked", render_certificate(cert, fmt="markdown"))
        self.assertIn("unlinked", describe_program(CONCEPT_SOURCE, fmt="markdown"))

        no_tests = '''EnglishScript 1.22.
A message is a record with:
  a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by a delay".
  Examples:
    "I called three times.".
'''
        cert_empty = build_certificate(no_tests, name="empty.english")
        self.assertEqual(cert_empty.concepts[0]["link_status"], "missing_held_out_cases")
        self.assertEqual(cert_empty.concepts[0]["failure_categories"], {"missing_held_out_cases": 1})

    def test_stale_concept_and_stale_suite_fingerprints_are_rejected(self):
        report = evaluate_concepts(CONCEPT_SOURCE, listeners=lambda q, s, *_: 0.9 if "waiting" in s else (0.1 if "receipt" in s else 0.5))

        edited_definition = CONCEPT_SOURCE.replace(
            "dissatisfaction caused by an unresolved problem or repeated inconvenience",
            "anger caused by a repeated delay",
        )
        stale_concept_cert = build_certificate(edited_definition, eval_summary=report)
        self.assertEqual(stale_concept_cert.concepts[0]["link_status"], "stale_concept")
        self.assertEqual(stale_concept_cert.concepts[0]["guarantee_status"], "stale_evaluation")
        self.assertFalse(stale_concept_cert.concepts[0]["passed"])
        self.assertEqual(stale_concept_cert.concepts[0]["failure_categories"], {"stale_concept_fingerprint": 1})

        edited_suite = CONCEPT_SOURCE.replace(
            '"Could you send my receipt?" is no.',
            '"Thanks for the quick delivery." is no.',
        )
        stale_suite_cert = build_certificate(edited_suite, eval_summary=report)
        self.assertEqual(stale_suite_cert.concepts[0]["link_status"], "stale_suite")
        self.assertEqual(stale_suite_cert.concepts[0]["guarantee_status"], "stale_evaluation")
        self.assertFalse(stale_suite_cert.concepts[0]["passed"])
        self.assertEqual(stale_suite_cert.concepts[0]["failure_categories"], {"stale_suite_fingerprint": 1})

    def test_incomplete_evaluation_is_flagged(self):
        report = evaluate_concepts(CONCEPT_SOURCE, listeners=lambda q, s, *_: 0.9 if "waiting" in s else (0.1 if "receipt" in s else 0.5))
        truncated = {
            "passed": True,
            "evaluated_at": report.evaluated_at,
            "provider": report.provider,
            "warnings": [],
            "concepts": [{
                **report.concepts[0],
                "total": 2,
                "passed_count": 2,
                "cases": report.concepts[0]["cases"][:2],
            }],
        }
        cert = build_certificate(CONCEPT_SOURCE, eval_summary=truncated)
        self.assertEqual(cert.concepts[0]["link_status"], "incomplete")
        self.assertFalse(cert.concepts[0]["passed"])
        self.assertEqual(cert.concepts[0]["failure_categories"], {"incomplete_evaluation": 1})

    def test_eval_cli_json_file_links_directly_via_path(self):
        concept = TeachingConcept(
            "frustrated",
            "message",
            "dissatisfaction caused by an unresolved problem or repeated inconvenience",
            examples=("I have called three times and nothing has changed.",),
            counterexamples=("Thank you for the update.",),
            borderline=("I hope this gets resolved soon.",),
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_path = root / "support.english"
            source_path.write_text(CONCEPT_SOURCE, encoding="utf-8")
            tape_path = root / "eval.jsonl"
            recording = Transcript(
                tape_path,
                (None, lambda q, s, *_: 0.9 if "waiting" in s else (0.8 if "receipt" in s else 0.5)),
            )
            question = concept.judge_question()
            for subject in (
                "Still waiting for two weeks.",
                "Could you send my receipt?",
                "Maybe check on this soon.",
            ):
                recording.judge(question, subject, None, None)

            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", str(source_path), "--eval",
                 "--model", f"replay:{tape_path}", "--json"],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report_path = root / "eval-report.json"
            report_path.write_text(proc.stdout, encoding="utf-8")

            cert = build_certificate(CONCEPT_SOURCE, name="support.english", eval_summary=report_path)
            self.assertEqual(cert.concepts[0]["link_status"], "linked")
            self.assertEqual(cert.concepts[0]["evaluation"]["passed_count"], 2)
            self.assertEqual(cert.concepts[0]["evaluation"]["total"], 3)
            self.assertEqual(cert.concepts[0]["failure_categories"], {"false_positive": 1})

            described = describe_program(CONCEPT_SOURCE, name="support.english", eval_summary=report_path)
            self.assertIn("2/3 passed (66.7%) — failed", described)
            self.assertIn("Failure categories: false_positive: 1", described)


if __name__ == "__main__":
    unittest.main()
