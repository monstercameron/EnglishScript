import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from englishscript import compile_source
from englishscript._chapter_pin import canonical_chapter_pin
from englishscript._staged_migration import StagedMigrationError, stage_reaction_upgrade
from englishscript._upgrade_cli import main


SOURCE = '''A knight is a kind of thing.
A knight has a score (number).
A knight can be sworn.
There is a knight called Gawain whose score is 0.
Whenever Gawain becomes sworn:
  Say "old:{Gawain}".
  Add 1 to Gawain's score.
'''
CANDIDATE = SOURCE.replace('Say "old:{Gawain}".', 'Say "new:{Gawain}".').replace(
    "Add 1 to Gawain's score.", "Add 10 to Gawain's score.")


class UpgradeCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.current_path = Path(self.temp.name) / "current.english"
        self.candidate_path = Path(self.temp.name) / "candidate.english"
        self.current_path.write_text(SOURCE, encoding="utf-8")
        self.candidate_path.write_text(CANDIDATE, encoding="utf-8")

    def invoke(self, *extra, reaction="1"):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main([str(self.current_path), str(self.candidate_path), "--reaction", reaction, *extra])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_preflight_reports_pins_and_reaction_change_without_replacement(self):
        code, stdout, stderr = self.invoke("--json")
        self.assertEqual((code, stderr), (0, ""))
        report = json.loads(stdout)
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["source_pin"], canonical_chapter_pin(SOURCE))
        self.assertEqual(report["candidate_pin"], canonical_chapter_pin(CANDIDATE))
        self.assertIn('Say "old:{Gawain}".', report["change"])
        self.assertIn('Say "new:{Gawain}".', report["change"])
        self.assertFalse(report["activated"])
        self.assertFalse(report["files_changed"])
        self.assertEqual(self.current_path.read_text(encoding="utf-8"), SOURCE)
        self.assertEqual(self.candidate_path.read_text(encoding="utf-8"), CANDIDATE)

    def test_changed_schema_is_refused(self):
        self.candidate_path.write_text(CANDIDATE.replace("whose score is 0", "whose score is 7"), encoding="utf-8")
        code, stdout, stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["status"], "refused")
        self.assertIn("may change only the selected reaction", json.loads(stdout)["reason"])

    def test_stale_current_pin_is_refused(self):
        stale_pin = canonical_chapter_pin(SOURCE.replace("Gawain", "Arthur"))
        code, stdout, _stderr = self.invoke("--pin", stale_pin, "--json")
        self.assertEqual(code, 2)
        report = json.loads(stdout)
        self.assertEqual(report["status"], "refused")
        self.assertIn("does not match its pinned content hash", report["reason"])

    def test_external_effect_and_top_level_execution_are_refused(self):
        external = CANDIDATE.replace(
            '  Say "new:{Gawain}".',
            '  Ask the model "Continue" and let response (text) be the reply.\n  Say response.')
        self.candidate_path.write_text(external, encoding="utf-8")
        with patch("englishscript.compiler.Program.run", side_effect=AssertionError("chapter ran")) as run:
            code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertIn("may not use libraries or ask", json.loads(stdout)["reason"])
        run.assert_not_called()

        self.candidate_path.write_text(CANDIDATE + '\nSay "ran".\n', encoding="utf-8")
        code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertIn("top-level execution", json.loads(stdout)["reason"])

    def test_current_reaction_error_output_is_refused_before_initialization(self):
        current = SOURCE.replace('Say "old:{Gawain}".', 'Say "hidden" to the error stream.')
        self.current_path.write_text(current, encoding="utf-8")
        self.candidate_path.write_text(CANDIDATE, encoding="utf-8")
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch("englishscript.compiler.Program.run", side_effect=AssertionError("chapter ran")) as run:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main([str(self.current_path), str(self.candidate_path), "--reaction", "1", "--json"])
        self.assertEqual(code, 2)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["status"], "refused")
        self.assertIn("error stream", report["reason"])
        self.assertNotIn("hidden", stderr.getvalue())
        run.assert_not_called()

    def test_import_is_refused_before_candidate_preflight(self):
        self.candidate_path.write_text("Use ../../outside.\n" + CANDIDATE, encoding="utf-8")
        code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertIn("without imports", json.loads(stdout)["reason"])

        self.candidate_path.write_text("Use\t../../outside.\n" + CANDIDATE, encoding="utf-8")
        code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertIn("without imports", json.loads(stdout)["reason"])

    def test_candidate_syntax_error_is_refused(self):
        self.candidate_path.write_text(CANDIDATE + "\nThis sentence cannot compile.\n", encoding="utf-8")
        code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["status"], "refused")
        self.assertIn("could not be compiled", json.loads(stdout)["reason"])

    def test_nonexistent_second_reaction_is_refused(self):
        code, stdout, _stderr = self.invoke("--json", reaction="2")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["status"], "refused")

    def test_second_reaction_can_be_preflighted(self):
        two_source = SOURCE.replace("A knight can be sworn.",
                                    "A knight can be sworn.\nA knight can be hungry.")
        two_source += ('Whenever Gawain becomes hungry:\n'
                       '  Say "old hungry:{Gawain}".\n'
                       "  Add 2 to Gawain's score.\n")
        two_candidate = two_source.replace('Say "old hungry:{Gawain}".',
                                           'Say "new hungry:{Gawain}".')
        self.current_path.write_text(two_source, encoding="utf-8")
        self.candidate_path.write_text(two_candidate, encoding="utf-8")
        code, stdout, stderr = self.invoke("--json", reaction="2")
        self.assertEqual((code, stderr), (0, ""))
        report = json.loads(stdout)
        self.assertEqual(report["reaction"], 2)
        self.assertIn('Say "old hungry:{Gawain}".', report["change"])
        self.assertIn('Say "new hungry:{Gawain}".', report["change"])
        self.assertNotIn('Say "old:{Gawain}".', report["change"])

    def test_link_in_candidate_path_is_refused(self):
        link = self.current_path.parent / "chapter-link"
        try:
            link.symlink_to(self.current_path.parent, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Cannot create path symlinks here: {error}")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main([str(self.current_path), str(link / self.candidate_path.name), "--reaction", "1", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("links or junctions", json.loads(stdout.getvalue())["reason"])

    def test_top_level_execution_is_refused_before_any_program_runs(self):
        self.current_path.write_text(SOURCE + '\nSay "must not run".\n', encoding="utf-8")
        with patch("englishscript.compiler.Program.run", side_effect=AssertionError("chapter ran")) as run:
            code, stdout, _stderr = self.invoke("--json")
        self.assertEqual(code, 2)
        self.assertIn("top-level execution", json.loads(stdout)["reason"])
        run.assert_not_called()

    def test_public_staging_refuses_initialization_before_candidate_run(self):
        source = SOURCE + '\nSay "initialization output".\n'
        program = compile_source(source)
        world = program.run(out=lambda _text: None, testing=True)
        candidate = source.replace('Say "old:{Gawain}".', 'Say "new:{Gawain}".')
        with patch.object(type(program), "run", side_effect=AssertionError("candidate ran")) as run:
            with self.assertRaisesRegex(StagedMigrationError, "top-level execution"):
                stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate)
        run.assert_not_called()

    def test_property_state_cycle_is_refused_but_one_way_sibling_is_allowed(self):
        source = '''A level is one of:
  low.
  high.
A knight is a kind of thing.
A knight has a level (level).
There is a knight called Gawain whose level is low.
Whenever Gawain's level becomes high:
  Say "high".
Whenever Gawain's level becomes low:
  Set Gawain's level to high.
'''
        program = compile_source(source)
        world = program.run(out=lambda _text: None, err=lambda _text: None, testing=True)
        safe_candidate = source.replace('Say "high".', 'Say "still high".')
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(source), safe_candidate)
        self.assertIsNotNone(proposal.replacement)

        cyclic_candidate = source.replace('Say "high".', "Set Gawain's level to low.")
        with self.assertRaisesRegex(StagedMigrationError, "reactive cycle"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(source), cyclic_candidate)


if __name__ == "__main__":
    unittest.main()
