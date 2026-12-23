import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AppsStillRun(unittest.TestCase):
    def run_tests(self, folder, *names):
        app = ROOT / 'apps' / folder
        environment = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(app), str(ROOT)]), 'PYTHONUTF8': '1'}
        done = subprocess.run([sys.executable, '-m', 'unittest', *names], cwd=app, env=environment,
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr[-4000:])

    def test_the_hotel(self):
        self.run_tests('grand-english', 'discover', '-s', 'tests')

    def test_the_campaign_examples(self):
        self.run_tests('red-syntax', 'test_campaign.AuthoredExamples')
