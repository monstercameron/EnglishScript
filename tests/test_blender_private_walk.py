import contextlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from englishscript import _command_line, _project_cli, _report_cli
from englishscript.__main__ import main, program_parser
from englishscript.server import Server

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
    "language-server": [["language-server"]],
    "diff": [["diff", FILE, FILE], ["--diff", FILE, FILE]],
    "challenge": [["challenge", ".", "--runs", "5"], ["challenge", ".", "--runs", "5", "--json"]],
    "targets": [["targets", FILE], ["targets", FILE, "--json"]],
    "record-run": [["record-run", FILE, "run.json"]],
    "compare-runs": [["record-run", FILE, "one.json"], ["compare-runs", "one.json", "one.json", "--json"]],
    "debug": [["debug", FILE, "--command", "Continue.", "--command", "Show the state.", "--output", "trace.json"]],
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


def editor_session(folder):
    path = Path(os.path.realpath(folder), FILE)
    document = {"uri": path.as_uri()}
    opened = {**document, "languageId": "englishscript", "version": 1, "text": path.read_text(encoding="utf-8")}
    messages = [{"id": 0, "method": "initialize", "params": {}},
                {"method": "textDocument/didOpen", "params": {"textDocument": opened}}]
    asked = [*ASKED.items(), ("textDocument/rename", {"position": {"line": 0, "character": 3}, "newName": "visitor"})]
    messages += [{"id": number, "method": method, "params": {"textDocument": document, **params}}
                 for number, (method, params) in enumerate(asked, 1)]
    messages += [{"id": len(messages), "method": "shutdown"}, {"method": "exit"}]
    bodies = (json.dumps({"jsonrpc": "2.0", **message}).encode() for message in messages)
    return b"".join(b"Content-Length: %d\r\n\r\n%s" % (len(body), body) for body in bodies)


def said(folder, argv, pin):
    typed = io.TextIOWrapper(io.BytesIO(editor_session(folder) if argv[0] == "language-server" else b""), encoding="utf-8")
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\n", write_through=True)
    with mock.patch("sys.stdin", typed), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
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


def walked(commands, pin):
    before = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, FILE).write_text(PROGRAM.format(pin=pin), encoding="utf-8")
        if any(argv[0] in _project_cli.COMMANDS for argv in commands):
            Path(folder, "project.english").write_text(PROJECT, encoding="utf-8")
        os.chdir(folder)
        try:
            answers = [said(folder, argv, pin) for argv in commands]
            assert not any("Traceback (most recent call last)" in answer for answer in answers), answers
            return answers
        finally:
            os.chdir(before)

AT = {"position": {"line": 7, "character": 8}}
ASKED = {
    "textDocument/codeAction": {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 16, "character": 0}},
                                "context": {"diagnostics": []}},
    "textDocument/hover": AT, "textDocument/definition": AT, "textDocument/completion": AT,
    "textDocument/signatureHelp": AT, "textDocument/prepareRename": AT, "textDocument/documentSymbol": {},
    "textDocument/formatting": {"options": {}}, "textDocument/semanticTokens/full": {},
    "englishscript/doctor": {}, "englishscript/targets": {}, "englishscript/groupedProblems": {},
    "englishscript/explainProof": {"line": 3}, "englishscript/suggestLoopPromises": {},
    "englishscript/readAt": AT, "englishscript/context": {"name": "check"},
    "englishscript/scopeAt": AT,
    "englishscript/tryVerb": {"verb": "check", "inputs": [{}]},
    "englishscript/draftExample": {"verb": "check", "input": {}},
}
NOT_ASKED = ("initialize", "shutdown", "textDocument/rename", "englishscript/repairName", "englishscript/extractVerb",
             "englishscript/newProject", "englishscript/help", "englishscript/continueAt")


def answered(pin):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(os.path.realpath(folder), FILE)
        path.write_text(PROGRAM.format(pin=pin), encoding="utf-8")
        server, uri = Server(), path.as_uri()
        server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        said = {"opened": server.handle({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": uri, "languageId": "englishscript", "version": 1, "text": path.read_text(encoding="utf-8")}}})}
        for number, (method, params) in enumerate(ASKED.items(), 1):
            said[method] = server.handle({"jsonrpc": "2.0", "id": number, "method": method,
                                          "params": {"textDocument": {"uri": uri}, **params}})
        return {name: re.sub(r"\b[0-9a-f]{12,64}\b", "DIGEST", json.dumps(answer).replace(folder, "DIR")
                             .replace(f"whose pin is {pin} ", "whose pin is PIN ")) for name, answer in said.items()}


class EveryCommand(unittest.TestCase):
    def test_every_command_and_option_is_walked_or_has_a_reason_not_to_be(self):
        options = {name for action in program_parser()._actions for name in action.option_strings if name.startswith("--")}
        known = {*_command_line.COMMANDS, *_project_cli.COMMANDS, *options, *_report_cli.REPORTS}
        covered = {*RUNS, *SHIPS_THE_PROGRAM, *NEEDS_WHAT_THE_USER_GIVES, *TELLS_NOTHING_OF_A_PROGRAM, *GOES_WITH_ANOTHER,
                   *(word for commands in RUNS.values() for argv in commands for word in argv if word.startswith("--"))}
        self.assertEqual(sorted(known - covered), [],
                         "Walk each new command here with a private program, or say why it can't tell anything.")

    def test_nothing_a_command_says_or_writes_tells_a_private_value(self):
        for name, commands in RUNS.items():
            with self.subTest(name):
                for argv, one, two in zip(commands, *(walked(commands, pin) for pin in PINS), strict=True):
                    self.assertEqual(one, two, " ".join(argv))
                    if argv[0] in ("record-run", "compare-runs", "debug", "language-server") or argv[:1] == ["rename"] and "--write" in argv:
                        self.assertTrue(one.startswith("0\n"), one)

    def test_nothing_the_editor_server_answers_tells_a_private_value(self):
        self.assertEqual(sorted(set(Server().requests) - set(ASKED) - set(NOT_ASKED)), [],
                         "Ask each new request here about a private program, or say why it can't tell anything.")
        one, two = (answered(pin) for pin in PINS)
        for name in one:
            with self.subTest(name):
                self.assertEqual(one[name], two[name])


if __name__ == "__main__":
    unittest.main()
