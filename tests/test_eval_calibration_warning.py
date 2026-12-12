import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from englishscript.__main__ import _print_eval_report
from englishscript.describe import build_certificate, render_certificate
from englishscript.eval_challenge import evaluate_concepts, _judge_calibration_warning
from englishscript import models


CONCEPT = '''A message has a body (text).
A text is urgent according to a judge:
  It means "needs attention soon".
  Examples:
    "The deadline is today.".
  Test cases:
    "Please respond today." is yes.
'''

RECOGNITION = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
Say "{mood}".
'''


class CalibrationWarningTests(unittest.TestCase):
    def evaluate(self, spec):
        real_connect = models.connect
        with patch.object(models.Claude, "judge", lambda self, *_: 0.9), \
             patch.object(models.Claude, "judges", lambda self, requests: [0.9] * len(requests)), \
             patch.object(models.Jev, "judge", lambda self, *_: 0.9), \
             patch.object(models.Jev, "judges", lambda self, requests: [0.9] * len(requests)), \
             patch("englishscript.models.connect", side_effect=real_connect):
            return evaluate_concepts(CONCEPT, listeners=spec)

    def test_anthropic_evaluation_warns_and_existing_cli_renderer_shows_warning(self):
        report = self.evaluate("anthropic")
        warning = next(item for item in report.warnings if "not calibrated" in item)
        self.assertIn("not calibrated", warning)
        output = io.StringIO()
        with redirect_stdout(output):
            _print_eval_report(report)
        self.assertIn(warning, output.getvalue())

    def test_warning_tracks_the_first_judge_in_a_composite(self):
        self.assertFalse(self.evaluate("jev+anthropic").warnings)
        report = self.evaluate("anthropic+jev")
        self.assertTrue(any("not calibrated" in item for item in report.warnings))

    def test_unverified_listeners_warn_and_jev_is_explicitly_recognized(self):
        transcript = models.Transcript("unused.jsonl", inner=(None, lambda *_: 0.9))
        self.assertIn("unverified", _judge_calibration_warning(transcript.judge))
        self.assertIsNone(_judge_calibration_warning(models.Jev().judge))
        self.assertIn("unverified", _judge_calibration_warning(lambda *_: 0.9))
        report = evaluate_concepts(CONCEPT, listeners=lambda *_: 0.9)
        self.assertTrue(any("unverified" in item for item in report.warnings))

    def test_thresholded_recognition_certificate_states_provider_limit(self):
        certificate = build_certificate(RECOGNITION)
        entry = next(item for item in certificate.empirical if item["category"] == "recognition")
        self.assertIn("deterministic", entry["detail"])
        self.assertIn("cannot establish", entry["detail"])
        self.assertNotIn("Anthropic", entry["detail"])
        self.assertIn("cannot establish", render_certificate(certificate))

    def test_certificate_carries_evaluation_warning_and_provider_metadata(self):
        report = self.evaluate("anthropic")
        certificate = build_certificate(RECOGNITION, eval_summary=report)
        entry = next(item for item in certificate.empirical if item["category"] == "eval")
        payload = json.loads(entry["detail"])
        self.assertEqual(payload["provider"], "anthropic")
        self.assertEqual(payload["evaluated_at"], report.evaluated_at)
        self.assertTrue(any("not calibrated" in item for item in payload["warnings"]))
        self.assertIn("not calibrated", render_certificate(certificate))


if __name__ == "__main__":
    unittest.main()
