import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript._decision_view import render_decision
from englishscript.compiler import compile_file


class DecisionScenarioTests(unittest.TestCase):
    def run_decision(self, source, verb):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "decision.english"
            path.write_text(source, encoding="utf-8")
            output = io.StringIO()
            errors = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                status = main([str(path), "--decision", verb])
            return status, output.getvalue(), errors.getvalue()

    def test_cli_attaches_observed_named_scenario_with_source_link(self):
        source = '''Use structured English.
To approve a price (number):
  If the price is more than 200:
    Stop.
  Say "ok".
Example "under threshold":
  Approve 150.
  For example, 1 is 1.
'''
        status, page, errors = self.run_decision(source, "approve")
        self.assertEqual(status, 0, errors)
        self.assertIn("Named scenario evidence", page)
        self.assertIn("under threshold", page)
        self.assertIn("Observed: 1 declared assertion held", page)
        self.assertIn('href="#source-decision.english:7"', page)
        self.assertIn("not a guarantee for other inputs or runs", page)
        self.assertIn("Scenario source is omitted from this view", page)

    def test_scenario_observation_is_withheld_after_source_changes(self):
        source = '''Use structured English.
To approve a price (number):
  Say "ok".
Example "under threshold":
  Approve 150.
  For example, 1 is 1.
'''
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "decision.english"
            path.write_text(source, encoding="utf-8")
            program = compile_file(path)
            current = render_decision(program, "approve")
            self.assertIn("Observed: 1 declared assertion held", current)
            path.write_text(source.replace("Approve 150", "Approve 151"), encoding="utf-8")
            stale = render_decision(program, "approve")
            self.assertIn("Stale source detected", stale)
            self.assertIn("Named scenario evidence is withheld", stale)
            self.assertNotIn("Observed: 1 declared assertion held", stale)

    def test_cli_withholds_scenario_that_passes_confidential_input(self):
        source = '''Use structured English.
A person has a confidential note (text).
There is a person called Alice whose note is "private-marker".
To inspect a value (text):
  Say the value.
Example "private scenario name":
  Inspect Alice's note.
  For example, 1 is 1.
'''
        status, page, errors = self.run_decision(source, "inspect")
        self.assertEqual(status, 0, errors)
        self.assertIn("Named scenario evidence", page)
        self.assertIn("No visible named scenario", page)
        self.assertNotIn("private scenario name", page)
        self.assertNotIn("private-marker", page)

    def test_cli_withholds_scenario_when_effects_are_opaque(self):
        source = '''Use structured English.
Use the web library.
To fetch:
  Send "request marker" to "https://example.com".
To decide:
  Fetch.
Example "remote scenario":
  Decide.
  For example, 1 is 1.
'''
        status, page, errors = self.run_decision(source, "decide")
        self.assertEqual(status, 0, errors)
        self.assertIn("Named scenario evidence", page)
        self.assertIn("No visible named scenario", page)
        self.assertNotIn("remote scenario", page)
        self.assertIn("request marker", page)
        self.assertIn("Compiler effect categories: web", page)


if __name__ == "__main__":
    unittest.main()
