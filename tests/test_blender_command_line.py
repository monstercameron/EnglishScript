import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from englishscript import _command_line, _project_cli, _report_cli
from englishscript.__main__ import main, program_parser

EARLIER = """--actor --adapter --ai-proxy --allow-assumptions --ask --baseline-pin --build-app --build-hybrid --build-places
--build-static --build-web --candidate --certificate --challenge --check --choice --choices --concept-package --connect
--critic --decision --describe --diff --emit-lean --eval --eval-results --explain --format --glossary --interactive-routes
--json --language --lint --max-depth --model --outline --pin --prove --prover --public-synthetic --pyodide --questions
--red-team --replace-model --replay-case --report-perf --revision-ledger --role --runs --samples --seed --serve --simplify
--strict-a11y --strict-guarantees --style --synthesize --target --test --trace --translate-to --version --web --web-key
--what-if-removed --why --write --write-case --help""".split()
EARLIER_COMMANDS = """causes check-upgrade migrate native improve run check test prove outline install update add build build-hybrid
decision describe diff questions why what-if-removed eval challenge lint""".split()
PROMISE = ("To work out the total (number) of a count (number):\n"
           "  By the end, the answer is at least the count.\n"
           "  The answer is the count + 1.\n"
           "Say the total of 2.\n")


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = main([str(arg) for arg in args])
        except SystemExit as stop:
            status = stop.code
    return status, out.getvalue(), err.getvalue()


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name, "main.english")
        self.path.write_text(PROMISE, encoding="utf-8")

    def flags(self):
        return {option for action in program_parser()._actions for option in action.option_strings}

    def test_every_earlier_spelling_still_works(self):
        self.assertEqual(set(EARLIER) - self.flags(), set())
        self.assertEqual(set(EARLIER_COMMANDS) - set(_command_line.COMMANDS) - _project_cli.COMMANDS, set())

    def test_a_flag_has_one_name(self):
        twice = [action.option_strings for action in program_parser()._actions if len(action.option_strings) > 1]
        self.assertEqual(twice, [["-h", "--help"], ["--actor", "--role"]])

    def test_the_rules_name_real_flags(self):
        flags = self.flags()
        named = {*_command_line.WITH_JSON, *_command_line.GOES_WITH, *_command_line.ALONE}
        named |= {one for group in (*_command_line.GOES_WITH.values(), *_command_line.ALONE.values(),
                                    *_command_line.IN_PROJECTS.values()) for one in group}
        self.assertEqual(named - flags, set())

    def test_the_full_help_lists_every_flag_under_a_task(self):
        listed = [flag for _, group in _command_line.IN_FULL for flag in group.split()]
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(self.flags() - set(listed), {"-h", "--role"})
        self.assertEqual(set(listed) - self.flags(), set())
        apart = {row[0].split()[0] for row in _command_line.APART}
        self.assertEqual(apart, {*_report_cli.REPORTS, "--check-amendment", "--mine-specs"})
        status, text, _ = call("help", "--all")
        self.assertEqual(status, 0)
        for name in (*listed, *apart, *_command_line.COMMANDS):
            self.assertIn(name, text)

    def test_the_short_help_is_short_and_true(self):
        status, text, _ = call("--help")
        self.assertEqual(status, 0)
        self.assertLess(len(text.splitlines()), 70)
        self.assertLessEqual(max(map(len, text.splitlines())), 102)
        commands = {*_command_line.COMMANDS, *_project_cli.COMMANDS}
        for _, rows in _command_line.HELP:
            for usage, _ in rows:
                word = usage.split()[0]
                self.assertTrue(word in commands or word in ("FILE", "--diff"), usage)
                self.assertEqual(set(re.findall(r"--[a-z-]+", usage)) - self.flags(), set())

    def test_every_command_has_its_own_help(self):
        for name in _command_line.COMMANDS:
            with self.subTest(name):
                status, text, _ = call(name, "--help")
                self.assertEqual(status, 0)
                self.assertIn(f"python -m englishscript {name}", " ".join(text.split()))

    def test_a_flag_without_its_question_is_refused_in_one_wording(self):
        for option, hosts in _command_line.GOES_WITH.items():
            action = next(one for one in program_parser()._actions if option in one.option_strings)
            with self.subTest(option):
                status, _, said = call(self.path, option, *([] if action.nargs == 0 else ["3"]))
                self.assertEqual(status, 2)
                self.assertIn(f"{option} goes with {hosts[0]}", said)

    def test_one_question_at_a_time(self):
        status, _, said = call(self.path, "--read-at", "1", "--prove")
        self.assertEqual(status, 2)
        self.assertIn("--read-at doesn't go with --prove", said)
        status, _, said = call("--scope-at", "1")
        self.assertEqual((status, "--scope-at needs a program file" in said), (2, True))

    def test_a_check_is_never_left_out_by_another_mode(self):
        for flags, said_of in ((("--test", "--prove"), "--test doesn't go with --prove"),
                               (("--test", "--check"), "--test doesn't go with --check"),
                               (("--test", "--certificate"), "--test doesn't go with --certificate"),
                               (("--test", "--explain"), "--test doesn't go with --explain"),
                               (("--lint", "--prove", "--strict-guarantees"), "--prove doesn't go with --lint"),
                               (("--questions", "--prove"), "--prove doesn't go with --questions"),
                               (("--questions", "--certificate"), "--certificate doesn't go with --questions"),
                               (("--check", "--strict-guarantees"), "--strict-guarantees goes with --prove")):
            with self.subTest(flags):
                status, _, said = call(self.path, *flags)
                self.assertEqual(status, 2)
                self.assertIn(said_of, said)

    def test_a_place_is_a_line_with_or_without_a_column(self):
        for option in ("--read-at", "--scope-at", "--continue-at", "--repair-name"):
            for wrong in ("0", "2:0", "x", "2-3"):
                with self.subTest(option, wrong=wrong):
                    status, _, said = call(self.path, option, wrong)
                    self.assertEqual((status, _command_line.A_PLACE in said), (2, True))
            missing = Path(self.folder.name, "none.english")
            self.assertEqual(call(missing, option, "1")[::2], (1, f"I couldn't open {missing}: No such file or directory.\n"))
        for options in (("--why",), ("--what-if-removed",), ("--prove", "--explain-proof")):
            with self.subTest(options):
                self.assertEqual(call(self.path, *options, "2:3", "--json"), call(self.path, *options, "2", "--json"))

    def test_json_is_asked_for_in_one_way(self):
        for option in (("--outline",), ("--describe",), ("--certificate",), ("--test",), ("--lint",), ("--read-at", "2")):
            with self.subTest(option):
                status, out, said = call(self.path, *option, "--json")
                self.assertNotEqual(status, 2, said)
                json.loads(out)
        self.assertEqual(call(self.path, "--describe", "--json")[1], call(self.path, "--describe", "--format", "json")[1])
        status, out, _ = call(self.path, "--explain", "--json")
        refused = json.loads(out)[0]
        self.assertEqual((status, refused["category"], "--json goes with" in refused["message"]), (2, "usage", True))

    def test_recorded_answers_are_named_as_for_a_run(self):
        for command, rest in (("reduce", ("--list",)), ("debug", ()), ("record-run", (Path(self.folder.name, "run.json"),))):
            status, _, said = call(command, self.path, *rest, "--model", "anthropic")
            self.assertEqual((status, "write replay:FILE" in said), (2, True), command)

    def test_a_program_that_is_refused_is_a_no_and_not_a_misuse(self):
        self.path.write_text("Say the nothing at all.\n", encoding="utf-8")
        inputs = Path(self.folder.name, "in.json")
        inputs.write_text("[{}]", encoding="utf-8")
        for args in ((self.path, "--check"), ("check-tests", self.path), (self.path, "--recheck-cases", inputs),
                     ("try-verb", self.path, "--verb", "total", "--inputs", inputs)):
            with self.subTest(args):
                self.assertEqual(call(*args)[0], 1)

    def test_a_project_takes_the_flags_of_the_same_question(self):
        Path(self.folder.name, "project.english").write_text(
            "Project Desk.\nVersion 1.0.0.\nRequires EnglishScript 1.13.0 or later.\n\nSection Programs.\n\n"
            "The main program is Main.\n", encoding="utf-8")
        kept = Path(self.folder.name, "cases.json")
        status, _, said = call("prove", self.folder.name, "--write-cases", kept)
        self.assertEqual((status, kept.exists()), (0, True), said)
        self.assertEqual(call("prove", self.folder.name, "--explain-proof", "2", "--json")[1],
                         call(self.path.resolve(), "--prove", "--explain-proof", "2", "--json")[1])
        json.loads(call("test", self.folder.name, "--json")[1])
        json.loads(call("outline", self.folder.name, "--json")[1])
        self.assertEqual(json.loads(call("check", self.folder.name, "--json")[1]), [])


if __name__ == "__main__":
    unittest.main()
