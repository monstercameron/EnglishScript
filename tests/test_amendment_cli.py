import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from englishscript import compile_source
from englishscript.__main__ import main


class AmendmentCliTests(unittest.TestCase):
    def invoke(self, *args):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = main(list(args))
        return status, stdout.getvalue(), stderr.getvalue()

    def test_text_mode_reports_preservation_or_cited_rule(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder, "current.english")
            new = Path(folder, "proposed.english")
            old.write_text("To purchase:\n    Stop.\nNobody may purchase.\n", encoding="utf-8")
            new.write_text("", encoding="utf-8")

            status, stdout, stderr = self.invoke("--check-amendment", str(old), str(new))

            self.assertEqual(status, 1)
            self.assertEqual(stdout, "")
            self.assertIn("Amendment rejected", stderr)
            self.assertIn("Nobody may purchase", stderr)
            self.assertIn("Restore or strengthen", stderr)
            self.assertEqual(old.read_text(encoding="utf-8"), "To purchase:\n    Stop.\nNobody may purchase.\n")
            self.assertEqual(new.read_text(encoding="utf-8"), "")

    def test_json_has_machine_readable_actionable_reasons(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder, "current.english")
            new = Path(folder, "proposed.english")
            old.write_text("To purchase:\n    Stop.\nNobody may purchase.\n", encoding="utf-8")
            new.write_text("To purchase:\n    Stop.\nTo transfer:\n    Stop.\n"
                            "Nobody may purchase.\nNobody may transfer.\n", encoding="utf-8")

            status, stdout, stderr = self.invoke("--check-amendment", str(old), str(new), "--json")

            report = json.loads(stdout)
            self.assertEqual(status, 0)
            self.assertEqual(stderr, "")
            self.assertTrue(report["accepted"])
            self.assertEqual(report["status"], "preserved")
            self.assertEqual(report["current"], str(old.resolve()))
            self.assertEqual(report["proposed"], str(new.resolve()))
            self.assertEqual(report["reasons"], [])

    def test_checker_calls_constitution_non_weakening_with_both_files(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder, "old.english")
            new = Path(folder, "new.english")
            old.write_text("old source", encoding="utf-8")
            new.write_text("new source", encoding="utf-8")
            with patch("englishscript._constitution.check_constitution_non_weakening",
                       return_value=(False, ["The proposed amendment cannot be proved to preserve rule X."])) as checker:
                status, stdout, stderr = self.invoke("--check-amendment", str(old), str(new), "--json")

            self.assertEqual(status, 1)
            checker.assert_called_once_with("old source", "new source", (os.path.abspath(folder),) * 2)
            self.assertTrue(json.loads(stdout)["reasons"])
            self.assertEqual(stderr, "")

    def test_unreadable_or_missing_paths_fail_without_changing_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder, "current.english")
            missing = Path(folder, "missing.english")
            existing.write_text("Nobody may purchase.\n", encoding="utf-8")

            status, stdout, stderr = self.invoke("--check-amendment", str(existing), str(missing), "--json")

            report = json.loads(stdout)
            self.assertEqual(status, 1)
            self.assertEqual(stderr, "")
            self.assertEqual(report["status"], "input_error")
            self.assertFalse(report["accepted"])
            self.assertIn("Check that it exists", report["reasons"][0])
            self.assertEqual(existing.read_text(encoding="utf-8"), "Nobody may purchase.\n")

    def test_non_utf8_constitution_fails_with_recoverable_diagnostic(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder, "current.english")
            new = Path(folder, "proposed.english")
            old.write_bytes(b"\xff")
            new.write_text("Nobody may purchase.\n", encoding="utf-8")

            status, stdout, stderr = self.invoke("--check-amendment", str(old), str(new))

            self.assertEqual(status, 1)
            self.assertEqual(stdout, "")
            self.assertIn("UTF-8 text", stderr)
            self.assertTrue(old.exists())
            self.assertEqual(old.read_bytes(), b"\xff")

    def test_revision_ledger_is_passed_only_for_an_actual_run(self):
        from englishscript._revision_ledger import RevisionLedger

        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder, "program.english")
            ledger_path = Path(folder, "history.json")
            program.write_text('Use the system library.\n'
                               'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_KEY" or else "blocked").\n',
                               encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                    patch("englishscript._revision_ledger.RevisionLedger.load") as load:
                status = main([str(program), "--revision-ledger", str(ledger_path)])

            self.assertEqual(status, 0)
            self.assertEqual(stdout.getvalue().strip(), "blocked")
            self.assertEqual(stderr.getvalue(), "")
            load.assert_called_once()
            self.assertFalse(ledger_path.exists())

    def test_revision_ledger_uses_key_and_minimum_epoch_only_from_environment(self):
        from englishscript._revision_ledger import RevisionLedger

        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder, "program.english")
            ledger_path = Path(folder, "history.json")
            program.write_text('Use the system library.\n'
                               'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_KEY" or else "blocked").\n',
                               encoding="utf-8")
            key = "cli-secret-must-not-appear"
            real_init = RevisionLedger.__init__
            stdout = io.StringIO()
            stderr = io.StringIO()
            with patch.dict(os.environ, {
                "ENGLISHSCRIPT_REVISION_LEDGER_KEY": key,
                "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH": "0",
            }), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                    patch.object(RevisionLedger, "__init__", autospec=True,
                                 side_effect=lambda self, path, **kwargs: real_init(self, path, **kwargs)) as init, \
                    patch.object(RevisionLedger, "load") as load:
                status = main([str(program), "--revision-ledger", str(ledger_path)])

            self.assertEqual(status, 0)
            self.assertEqual(stdout.getvalue().strip(), "blocked")
            self.assertNotIn(key, stdout.getvalue() + stderr.getvalue())
            self.assertEqual(init.call_args.kwargs, {"secret": key, "minimum_epoch": 0})
            load.assert_called_once()

    def test_invalid_minimum_epoch_fails_without_echoing_key(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder, "program.english")
            program.write_text('Say "must not run".\n', encoding="utf-8")
            key = "secret-value"

            with patch.dict(os.environ, {
                "ENGLISHSCRIPT_REVISION_LEDGER_KEY": key,
                "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH": "-3",
            }):
                status, stdout, stderr = self.invoke(str(program), "--revision-ledger", str(Path(folder, "ledger")))

            self.assertEqual(status, 1)
            self.assertEqual(stdout, "")
            self.assertIn("must be a nonnegative whole number", stderr)
            self.assertNotIn(key, stderr)

    def test_help_warns_that_an_unkeyed_ledger_is_default(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), self.assertRaises(SystemExit) as raised:
            main(["--help"])

        self.assertEqual(raised.exception.code, 0)
        help_text = " ".join(stdout.getvalue().split())
        self.assertIn("unkeyed unless ENGLISHSCRIPT_REVISION_LEDGER_KEY is set", help_text)

    def test_separator_keeps_revision_ledger_spelling_as_program_argument(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder, "program.english")
            program.write_text('Use the system library.\n'
                               'Say ((the command line arguments) joined with ",").\n', encoding="utf-8")

            status, stdout, stderr = self.invoke(str(program), "--", "--revision-ledger", "history.json")

            self.assertEqual(status, 0)
            self.assertEqual(stdout.strip(), "--revision-ledger,history.json")
            self.assertEqual(stderr, "")

    def test_direct_program_run_cannot_read_reserved_revision_ledger_environment(self):
        source = (
            "Use the system library.\n"
            'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_KEY" or else "blocked").\n'
            'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH" or else "blocked").\n'
        )
        program = compile_source(source)
        output = []
        with patch.dict(os.environ, {
            "ENGLISHSCRIPT_REVISION_LEDGER_KEY": "fake-ledger-key",
            "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH": "fake-minimum-epoch",
        }):
            program.run(out=output.append)

        self.assertEqual(output, ["blocked", "blocked"])

    def test_reserved_revision_ledger_names_are_case_insensitive_on_windows(self):
        from englishscript.libraries import system

        key = "englishscript_revision_ledger_key"
        with patch.dict(os.environ, {key: "fake-case-variant-key"}), patch.object(system.sys, "platform", "win32"):
            self.assertIsNone(system.value_environment_value(SimpleNamespace(blocked_env=frozenset()), key))

    def test_revision_ledger_cannot_replace_program_or_follow_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder, "program.english")
            program.write_text('Say "must not run".\n', encoding="utf-8")

            status, stdout, stderr = self.invoke(str(program), "--revision-ledger", str(program))

            self.assertEqual(status, 1)
            self.assertEqual(stdout, "")
            self.assertIn("must not replace the program", stderr)
            self.assertEqual(program.read_text(encoding="utf-8"), 'Say "must not run".\n')

            target = Path(folder, "target.json")
            target.write_text("{}", encoding="utf-8")
            link = Path(folder, "ledger.json")
            try:
                os.symlink(target, link)
            except (OSError, NotImplementedError):
                self.skipTest("Symbolic links are unavailable in this environment")
            status, stdout, stderr = self.invoke(str(program), "--revision-ledger", str(link))

            self.assertEqual(status, 1)
            self.assertEqual(stdout, "")
            self.assertIn("cannot pass through a symbolic link", stderr)
            self.assertEqual(target.read_text(encoding="utf-8"), "{}")


if __name__ == "__main__":
    unittest.main()
