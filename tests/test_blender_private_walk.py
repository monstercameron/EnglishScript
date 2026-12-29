import contextlib
import io
import json
import os
from pathlib import Path
import re
import signal
import tempfile
import unittest
from unittest import mock

from englishscript import _command_line, _project_cli, _report_cli
from englishscript.__main__ import main, program_parser

LIMIT = 120
PINS = (4821, 7345)
PROGRAM = '''A guest has a label (text) and a private pin (number) and a private visits (number).
There is a guest called Ada whose label is "front" and whose pin is {pin} and whose visits is 0.
A guest's visits is never more than 3.
Let the count be 0.

To check a guest:
  If the guest's pin is more than 5000:
    Add 1 to the guest's visits.
  Add 1 to the count.

Check Ada.
Set Ada's label to "back".
Say "Welcome.".

Example "labels":
  Check Ada.
  Expect the count to be 2.
'''
PROJECT = '''Project Walk.
Version 1.0.0.
Requires EnglishScript 1.13.0 or later.

Section Programs.

The main program is Main.
The test program is Main.
'''
FILE = "main.english"
RUNS = {
    "run": [["run", "."], [FILE]],
    "check": [["check", "."], ["--check", FILE]],
    "test": [["test", "."], ["--test", FILE], ["--test", "--json", FILE], ["--test", "--trace", FILE]],
    "prove": [["prove", "."], ["--prove", FILE]],
    "lint": [["lint", "."], ["--lint", FILE]],
    "questions": [["questions", "."], ["--questions", FILE]],
    "why": [["why", "8"], ["--why", "8", FILE]],
    "what-if-removed": [["what-if-removed", "7"], ["--what-if-removed", "7", FILE]],
    "decision": [["decision", "check"], ["--decision", "check", FILE]],
    "describe": [["describe", "."], ["--describe", FILE], ["--describe", "--json", FILE], ["--certificate", FILE]],
    "outline": [["outline", "."], ["--outline", FILE]],
    "rename": [["rename", FILE, "guest", "visitor"], ["rename", FILE, "count", "guest"],
               ["rename", FILE, "pin", "label", "--json"], ["rename", FILE, "check", "admit", "--write"],
               ["rename", FILE, "pin", "code", "--write"]],
    "diff": [["diff", FILE, FILE], ["--diff", FILE, FILE]],
    "challenge": [["challenge", ".", "--runs", "5"], ["challenge", ".", "--runs", "5", "--json"]],
    "targets": [["targets", FILE], ["targets", FILE, "--json"]],
    "record-run": [["record-run", FILE, "run.json"]],
    "compare-runs": [["record-run", FILE, "one.json"], ["compare-runs", "one.json", "one.json", "--json"]],
    "debug": [["debug", FILE, "--command", "Continue.", "--command", "Show the state.", "--output", "trace.json"]],
    "ask": [["--ask", "Why is Ada's pin 4821?", FILE], ["--ask", "Why is Ada's visits 1?", "--json", FILE],
            ["--ask", 'Why is Ada\'s label "front"?', FILE], ["--ask", "Why is the count 2?", FILE],
            ["--ask", "Why did Ada wake up?", "--json", FILE], ["--ask", "Why doesn't Ada have 4821 coins?", FILE]],
    "reduce": [["reduce", FILE, "--list"], ["reduce", FILE, "--phase", "run", "--list"]],
    "causes": [["causes", FILE], ["causes", FILE, "--json"]],
    "check-merge": [["check-merge", FILE, FILE, FILE, "--samples", "5", "--json"]],
    "check-tests": [["check-tests", FILE, "--limit", "3", "--json"]],
    "review": [["review", FILE, "--json"]],
    "doctor": [["doctor", FILE, "--json"]],
    "--explain": [["--explain", FILE]],
    "--context": [["--context", "check", FILE]],
    "--explain-proof": [["--prove", "--explain-proof", "3", FILE]],
    "--group-causes": [["--lint", "--group-causes", FILE]],
    "--partial": [["--check", "--partial", FILE]],
    "--report-perf": [["--prove", "--report-perf", FILE]],
    "--write-cases": [["--prove", "--write-cases", "cases.json", FILE]],
    "--recheck-cases": [["--prove", "--write-cases", "kept.json", FILE], ["--recheck-cases", "kept.json", FILE],
                        ["--recheck-cases", "kept.json", "--as-examples", FILE]],
    "--proof-cache": [["--prove", "--proof-cache", "proofs", FILE], ["--prove", "--explain-cache", "--proof-cache", "proofs", FILE]],
    "--compare-revisions": [["--compare-revisions", FILE], ["--check-revisions", FILE]],
    **{name: [[name, FILE]] for name in _report_cli.REPORTS},
}
IN_THE_SERVER_MODULE = ("language-server",)
SHIPS_THE_PROGRAM = ("build", "build-hybrid", "native", "--build-app", "--build-static", "--build-web", "--build-hybrid",
                     "--build-places", "--interactive-routes", "--web", "--web-key", "--pyodide", "--ai-proxy",
                     "--style", "--strict-a11y", "--serve")
NEEDS_WHAT_THE_USER_GIVES = (
    "eval", "--eval", "--replace-model", "--eval-results", "--public-synthetic", "--ask", "--model", "--critic",
    "discover", "migrate", "extract", "improve", "try-verb", "check-upgrade", "--synthesize", "--candidate",
    "--target", "--write", "--connect", "--adapter", "--choice", "--choices", "--simplify", "--concept-package",
    "--challenge", "--red-team", "--replay-case", "--write-case", "--write-referrals", "--language", "--translate-to",
    "--glossary", "--apply-plan", "--repair-name", "--new-name", "--continue-at", "--read-at", "--scope-at",
    "--revision-ledger", "--since", "--emit-lean", "--prover", "--change",
    "--maintaining", "--accept", "--baseline-pin", "--watch")
TELLS_NOTHING_OF_A_PROGRAM = ("add", "install", "update", "new", "help", "--help", "--version", "--pin")
GOES_WITH_ANOTHER = ("--json", "--format", "--seed", "--samples", "--runs", "--max-depth", "--depth", "--direction",
                     "--actor", "--role", "--case", "--trace", "--show-private", "--as-examples", "--no-proof-cache",
                     "--explain-cache", "--proof-profile", "--proof-work-limit", "--allow-assumptions",
                     "--strict-guarantees")


class TooSlow(BaseException):
    pass


@contextlib.contextmanager
def within(asked):
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def late(*_):
        raise TooSlow(f"{asked} had not ended after {LIMIT} seconds")

    before = signal.signal(signal.SIGALRM, late)
    signal.alarm(LIMIT)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)


def said(folder, argv, pin, sent=b""):
    typed = io.TextIOWrapper(io.BytesIO(sent), encoding="utf-8")
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\n", write_through=True)
    with within(" ".join(argv)), mock.patch("sys.stdin", typed), contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(out):
        try:
            status = main(list(argv))
        except SystemExit as stopped:
            status = stopped.code
    written = "".join(f"--- {path.name}\n{path.read_text(encoding='utf-8', errors='replace')}"
                      for path in sorted([*Path(folder).rglob("*.json"), *Path(folder).rglob("*.english")]))
    printed = out.buffer.getvalue().decode("utf-8", "replace")
    text = f"{status}\n{printed}{written}".replace(os.path.realpath(folder), "DIR").replace(folder, "DIR")
    text = re.sub(r"Content-Length: \d+", "Content-Length: N", text)
    text = re.sub(r"\b[0-9a-f]{12,64}\b", "DIGEST", re.sub(rf"whose (pin|code) is {pin} ", r"whose \1 is PIN ", text))
    return re.sub(r"\d+(\.\d+)? ?(ms|seconds?|s)\b", "TIME", text)


def walked(commands, pin, sent=lambda folder: b""):
    before = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, FILE).write_text(PROGRAM.format(pin=pin), encoding="utf-8")
        if any(argv[0] in _project_cli.COMMANDS for argv in commands):
            Path(folder, "project.english").write_text(PROJECT, encoding="utf-8")
        os.chdir(folder)
        try:
            answers = [said(folder, argv, pin, sent(folder)) for argv in commands]
            assert not any("Traceback (most recent call last)" in answer for answer in answers), answers
            return answers
        finally:
            os.chdir(before)


class EveryCommand(unittest.TestCase):
    def test_every_command_and_option_is_walked_or_has_a_reason_not_to_be(self):
        options = {name for action in program_parser()._actions for name in action.option_strings if name.startswith("--")}
        known = {*_command_line.COMMANDS, *_project_cli.COMMANDS, *options, *_report_cli.REPORTS}
        covered = {*RUNS, *IN_THE_SERVER_MODULE, *SHIPS_THE_PROGRAM, *NEEDS_WHAT_THE_USER_GIVES,
                   *TELLS_NOTHING_OF_A_PROGRAM, *GOES_WITH_ANOTHER,
                   *(word for commands in RUNS.values() for argv in commands for word in argv if word.startswith("--"))}
        self.assertEqual(sorted(known - covered), [],
                         "Walk each new command here with a private program, or say why it can't tell anything.")

    def test_nothing_a_command_says_or_writes_tells_a_private_value(self):
        for name, commands in RUNS.items():
            with self.subTest(name):
                for argv, one, two in zip(commands, *(walked(commands, pin) for pin in PINS), strict=True):
                    self.assertEqual(one, two, " ".join(argv))
                    if argv[0] in ("record-run", "compare-runs", "debug") or argv[:1] == ["rename"] and "--write" in argv:
                        self.assertTrue(one.startswith("0\n"), one)


if __name__ == "__main__":
    unittest.main()
