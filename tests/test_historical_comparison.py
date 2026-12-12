import hashlib
import tempfile
import unittest
from pathlib import Path

from englishscript._memory import compare_pinned_examples, separate_rule_metadata
from englishscript.describe import explain_why


class HistoricalProgramComparisonTests(unittest.TestCase):
    def test_pinned_prior_examples_report_a_deterministic_regression(self):
        historical = 'EnglishScript 1.19.\nLet amount be 10.\nFor example, amount is 10.\n'
        candidate = 'EnglishScript 1.19.\nLet amount be 12.\nFor example, amount is 10.\n'
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.english'
            path.write_text(historical, encoding='utf-8')
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            report = compare_pinned_examples(temp, 'history.english', digest, candidate)
        self.assertEqual(report['status'], 'compared')
        self.assertEqual(report['examples']['regressions'], [{
            'example': 'For example, amount is 10.',
            'historical_held': True,
            'candidate_held': False,
            'candidate_fact': 'In fact, amount is 12.',
        }])

    def test_wrong_pin_and_project_escape_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.english'
            path.write_text('EnglishScript 1.19.\nFor example, 1 is 1.\n', encoding='utf-8')
            mismatch = compare_pinned_examples(temp, 'history.english', '0' * 64,
                                               'EnglishScript 1.19.\nFor example, 1 is 1.\n')
            escape = compare_pinned_examples(temp, '../history.english', '0' * 64,
                                             'EnglishScript 1.19.\nFor example, 1 is 1.\n')
        self.assertEqual(mismatch['status'], 'mismatch')
        self.assertEqual(escape['status'], 'refused')

    def test_reason_metadata_can_pin_a_program_and_why_compares_it(self):
        historical = (
            'EnglishScript 1.19.\n'
            'Let amount be 10.\n'
            'A wallet has a balance (number).\n'
            "A wallet's balance is provably never less than 0 because \"Prevent negatives.\".\n"
            'For example, amount is 10.\n'
        )
        candidate_prefix = (
            'EnglishScript 1.19.\n'
            'Let amount be 12.\n'
            'A wallet has a balance (number).\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.english'
            path.write_text(historical, encoding='utf-8')
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            source = candidate_prefix + (
                "A wallet's balance is provably never less than 0 because \"Prevent negatives.\" "
                f'[pinned program "history.english" with SHA-256 "{digest}"].\n'
                'For example, amount is 10.\n'
            )
            _, metadata = separate_rule_metadata(source)
            self.assertEqual(metadata[4]['historical_program'], 'history.english')
            self.assertEqual(metadata[4]['historical_sha256'], digest)
            report = explain_why(source, 4, folder=temp, name='candidate.english')
        self.assertEqual(report['historical_comparison']['status'], 'compared')
        self.assertEqual(len(report['historical_comparison']['examples']['regressions']), 1)


if __name__ == '__main__':
    unittest.main()
