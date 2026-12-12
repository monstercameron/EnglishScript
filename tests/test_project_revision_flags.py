import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript._project_cli import dispatch
from englishscript.describe import compute_ast_sha256


ROOT = Path(__file__).resolve().parents[1]


class ProjectRevisionFlagTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.write_project('Say "hello".\n')

    def write_project(self, source):
        (self.root / 'project.english').write_text(
            'Project Example.\nVersion 1.0.0.\nThe main program is main.\n'
            'The revision ledger is an optional file.\n', encoding='utf-8')
        (self.root / 'main.english').write_text(source, encoding='utf-8')

    def cli(self, *arguments):
        return subprocess.run(
            [sys.executable, '-m', 'englishscript', *arguments],
            cwd=self.root,
            text=True,
            encoding='utf-8',
            capture_output=True,
            check=False,
            env={**os.environ, 'PYTHONPATH': str(ROOT)},
        )

    def test_project_run_forwards_revision_ledger_as_host_option(self):
        source = (ROOT / 'examples' / 'revision_lab.english').read_text(encoding='utf-8')
        self.write_project(source)
        ledger = self.root / 'state' / 'revisions.json'
        result = self.cli('run', '.', '--revision-ledger', 'state/revisions.json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('summer rates are active', result.stdout)
        self.assertTrue(ledger.exists())
        self.assertEqual(json.loads(ledger.read_text(encoding='utf-8'))['epoch'], 3)

    def test_project_run_accepts_equals_spelling_and_rejects_program_collision(self):
        source = self.root / 'main.english'
        original = source.read_text(encoding='utf-8')
        result = self.cli('run', '.', f'--revision-ledger={source}')
        self.assertEqual(result.returncode, 1)
        self.assertIn('must not replace the program', result.stderr)
        self.assertEqual(source.read_text(encoding='utf-8'), original)

        self.write_project('Use the rules chapter.\nRespond.\n')
        chapter = self.root / 'rules.english'
        chapter.write_text('This chapter shares only respond.\n\n'
                           'To respond:\n  Say "safe".\n', encoding='utf-8')
        result = self.cli('run', '.', '--revision-ledger', str(chapter))
        self.assertEqual(result.returncode, 1)
        self.assertIn('must not replace the program or one of its chapters', result.stderr)
        self.assertEqual(chapter.read_text(encoding='utf-8'),
                         'This chapter shares only respond.\n\nTo respond:\n  Say "safe".\n')

    def test_revision_ledger_option_after_separator_remains_program_data(self):
        self.write_project('Say "{the revision ledger argument}".\n')
        result = self.cli('run', '.', '--', '--revision-ledger', 'history.json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'history.json')

    def test_project_diff_forwards_baseline_pin(self):
        old = ('To work out the fare (USD) of an order (USD):\n'
               '  The answer is the order.\n')
        new = ('To work out the fare (USD) of an order (USD):\n'
               '  The answer is the order + $1.\n')
        (self.root / 'old.english').write_text(old, encoding='utf-8')
        (self.root / 'new.english').write_text(new, encoding='utf-8')
        pin = 'sha256:' + compute_ast_sha256(old)
        result = self.cli('diff', 'old.english', 'new.english', '--project', '.',
                          '--baseline-pin', pin, '--json')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['baseline_verified'])
        self.assertEqual(report['status'], 'behavior_changed')

    def test_dispatch_preserves_arguments_after_end_separator(self):
        calls = []
        dispatch(['run', str(self.root), '--revision-ledger', 'ledger.json', '--',
                  '--revision-ledger', 'program-data'],
                 lambda args: calls.append(args) or 0)
        self.assertEqual(calls, [[str(self.root / 'main.english'), '--revision-ledger', 'ledger.json',
                                  '--', '--revision-ledger', 'program-data']])


if __name__ == '__main__':
    unittest.main()
