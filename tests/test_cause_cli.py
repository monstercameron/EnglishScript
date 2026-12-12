import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from englishscript._cause_cli import main


class CauseCliTests(unittest.TestCase):
    def run_cli(self, source, *arguments):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.english"
            path.write_text(source, encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main([str(path), *arguments])
            return status, stdout.getvalue(), stderr.getvalue()

    def test_json_reports_runtime_edge_lines_and_never_state_or_sentence_text(self):
        source = (
            "A lamp has a power (number).\n"
            "A lamp can be lit.\n"
            "There is a lamp called Torch whose power is 1.\n"
            "There is a lamp called Bell whose power is 0.\n"
            "Whenever Torch becomes lit:\n"
            "  Set Bell's power to 314159.\n"
            "Now Torch is lit.\n"
        )
        status, stdout, stderr = self.run_cli(source, "--event", "4", "--json")
        self.assertEqual(status, 0, stderr)
        report = json.loads(stdout)
        self.assertEqual(report["kind"], "englishscript.causal-trace")
        self.assertTrue(report["edges"])
        edge = report["edges"][0]
        self.assertEqual(edge["cause_line"], 7)
        self.assertEqual(edge["consequence_line"], 6)
        self.assertIn("runtime mark trigger", edge["basis"])
        self.assertNotIn("314159", stdout)
        self.assertNotIn("Torch", stdout)
        self.assertNotIn("Bell", stdout)
        self.assertNotIn("Set Bell", stdout)
        self.assertTrue(any("complete history" in item for item in report["limits"]))

    def test_default_reports_all_observed_edges_and_explicit_event_filters(self):
        source = (
            "A lamp has a power (number).\n"
            "A lamp can be lit.\n"
            "There is a lamp called Torch whose power is 1.\n"
            "There is a lamp called Bell whose power is 0.\n"
            "Whenever Torch becomes lit:\n"
            "  Set Bell's power to 4.\n"
            "Now Torch is lit.\n"
            "Now Bell is not lit.\n"
        )
        status, stdout, stderr = self.run_cli(source, "--json")
        self.assertEqual(status, 0, stderr)
        full = json.loads(stdout)
        self.assertIsNone(full["target"])
        self.assertEqual(len(full["edges"]), 1)
        status, stdout, stderr = self.run_cli(source, "--event", "1", "--json")
        self.assertEqual(status, 0, stderr)
        filtered = json.loads(stdout)
        self.assertEqual(filtered["target"]["event"], "trace-1")
        self.assertEqual(filtered["edges"], [])

    def test_unrelated_observed_event_is_reported_as_isolated(self):
        status, stdout, stderr = self.run_cli(
            'Let the count be 0.\nAdd 1 to the count.\nSay "done".\n', "--json")
        self.assertEqual(status, 0, stderr)
        report = json.loads(stdout)
        self.assertTrue(any(item["relation"] == "isolated" for item in report["events"]))

    def test_interactive_program_is_refused_without_running_or_exposing_source(self):
        status, stdout, stderr = self.run_cli(
            'Ask the model "private prompt" and let the n (number) be the reply.\n')
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertNotIn("private prompt", stderr)
        self.assertIn("unsupported external effects", stderr)

    def test_top_level_external_write_is_refused_before_file_is_created(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.english"
            side_effect = Path(folder) / "should-not-exist.txt"
            path.write_text(
                f'Write "private payload" to the file "{side_effect.name}".\n', encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main([str(path)])
            self.assertEqual(status, 1)
            self.assertFalse(side_effect.exists())
            self.assertEqual(stdout.getvalue(), "")
            self.assertNotIn("private payload", stderr.getvalue())
            self.assertIn("unsupported external effects", stderr.getvalue())

    def test_top_level_external_read_is_refused_without_exposing_file_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.english"
            private_file = Path(folder) / "private.txt"
            private_file.write_text("classified payload", encoding="utf-8")
            path.write_text(
                'Let payload be the text of the file "private.txt".\n'
                'Say payload.\n', encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main([str(path)])
            self.assertEqual(status, 1)
            self.assertEqual(stdout.getvalue(), "")
            self.assertNotIn("classified payload", stderr.getvalue())
            self.assertIn("unsupported external effects", stderr.getvalue())

    def test_imported_chapter_is_refused_before_any_program_sentence_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.english"
            chapter = Path(folder) / "details.english"
            side_effect = Path(folder) / "should-not-exist.txt"
            path.write_text("Use the details chapter.\nLet the count be 10.\n", encoding="utf-8")
            chapter.write_text(
                f'Write "hidden chapter data" to the file "{side_effect.name}".\n', encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main([str(path)])
            self.assertEqual(status, 1)
            self.assertFalse(side_effect.exists())
            self.assertEqual(stdout.getvalue(), "")
            self.assertNotIn("hidden chapter data", stderr.getvalue())
            self.assertIn("unsupported external effects", stderr.getvalue())

    def test_missing_target_is_refused_without_leaking_program_content(self):
        status, stdout, stderr = self.run_cli("Let the count be 0.\n", "--event", "99")
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertNotIn("count", stderr)


if __name__ == "__main__":
    unittest.main()
