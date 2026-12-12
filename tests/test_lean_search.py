from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from englishscript.compiler import Compiler, Program
from englishscript.lean_backend import LeanObligation, _run_lean_file_feedback, _search_tactic_with_model, check_with_lean
from englishscript._lean_search import failure_feedback
import time
from englishscript.lexer import read_source
from englishscript.runtime import no_digit_limit
from englishscript._lean_search import append_tactic, safe_tactic_ids, select_tactic


def _program(source: str):
    compiler = Compiler()
    with no_digit_limit():
        lines = read_source(source, unit=compiler.main)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    return Program(steps, compiler.notes, compiler)


def _fake_lean(root: Path, name: str, body: str) -> str:
    py = root / f"{name}.py"
    py.write_text(body, encoding="utf-8")
    if os.name == "nt":
        cmd = root / f"{name}.cmd"
        cmd.write_text(f'@echo off\r\n"{sys.executable}" "{py}" %*\r\n', encoding="utf-8")
        return str(cmd)
    exe = root / name
    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
    exe.chmod(0o755)
    return str(exe)


class TestLeanSearch(unittest.TestCase):
    def test_model_can_select_only_registered_identifier(self):
        seen = []

        def model(request):
            seen.append(request)
            return {"tactic": "rfl"}

        selected = select_tactic(
            model,
            goal_name="simple",
            goal_code="theorem simple : True := by\n  all_goals first\n    | decide",
            failure={"kind": "kernel_rejected", "diagnostics": ("unsolved goals",)},
        )
        self.assertEqual(selected, "rfl")
        self.assertEqual(set(seen[0]), {"kind", "goal", "failure", "allowed_tactics", "tried_tactics"})
        self.assertEqual(set(seen[0]["allowed_tactics"]), set(safe_tactic_ids()))

        for response in ({"tactic": "by sorry"}, {"tactic": "rfl", "code": "sorry"}, "rfl", None):
            self.assertIsNone(select_tactic(lambda _: response, goal_name="x", goal_code="", failure={}))

    def test_provider_errors_and_async_callbacks_fail_closed(self):
        args = {"goal_name": "x", "goal_code": "", "failure": {}}
        self.assertIsNone(select_tactic(lambda _: (_ for _ in ()).throw(RuntimeError("provider down")), **args))

        async def provider(_):
            return {"tactic": "rfl"}

        self.assertIsNone(select_tactic(provider, **args))

    def test_only_registered_tactic_is_inserted(self):
        code = "theorem x : True := by\n  all_goals first\n    | decide"
        self.assertEqual(append_tactic(code, "rfl"), code + "\n    | rfl")
        self.assertIsNone(append_tactic(code, "by sorry"))
        self.assertIsNone(append_tactic("theorem x : True := by decide", "rfl"))

    def test_public_checker_accepts_only_lean_confirmed_tactic_candidate(self):
        source = "EnglishScript 1.11.\nIn every case, 1 is 1.\n"
        program = _program(source)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lean = _fake_lean(root, "lean_accept_candidate", r'''
import pathlib, sys
if len(sys.argv) > 1 and sys.argv[1] == "--version":
    print("Lean version 4.22.0")
    sys.exit(0)
count = pathlib.Path(__file__).with_name("calls")
count.write_text(count.read_text() + "x" if count.exists() else "x")
text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
if "    | rfl" in text:
    sys.exit(0)
sys.exit(1)
''')
            calls = []

            def model(request):
                calls.append(request)
                return {"tactic": "rfl"}

            verdicts = check_with_lean(program, lean_bin=lean, model=model, timeout_seconds=10)
            lean_calls = (root / "calls").read_text()
        self.assertEqual(len(calls), 1)
        self.assertEqual(verdicts[0].status, "holds")
        self.assertEqual(calls[0]["kind"], "lean_tactic_selection")
        self.assertEqual(calls[0]["failure"]["kind"], "kernel_rejected")
        self.assertEqual(lean_calls, "xx")

    def test_invalid_model_answer_is_not_run_or_promoted(self):
        program = _program("EnglishScript 1.11.\nIn every case, 1 is 1.\n")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            calls = []
            lean = _fake_lean(root, "lean_reject", "import sys\nsys.exit(1)\n")
            verdicts = check_with_lean(
                program,
                lean_bin=lean,
                model=lambda request: calls.append(request) or {"tactic": "by exact True.intro"},
                timeout_seconds=10,
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(verdicts[0].status, "unknown")

    def test_missing_lean_does_not_call_model(self):
        program = _program("EnglishScript 1.11.\nIn every case, 1 is 1.\n")
        calls = []
        verdicts = check_with_lean(
            program,
            lean_bin="definitely-not-an-englishscript-lean-binary",
            model=lambda request: calls.append(request) or {"tactic": "rfl"},
        )
        self.assertEqual(verdicts[0].status, "unavailable")
        self.assertEqual(calls, [])

    def test_model_attempts_are_clamped_to_three(self):
        program = _program("EnglishScript 1.11.\nIn every case, 1 is 1.\n")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lean = _fake_lean(root, "lean_reject_all", "import sys\nsys.exit(1)\n")
            requests = []
            def model(request):
                requests.append(request)
                return {"tactic": request["allowed_tactics"][0]}
            check_with_lean(program, lean_bin=lean, model=model, model_attempts=99, timeout_seconds=20)
        self.assertEqual(len(requests), 3)
        self.assertEqual(len({r["tried_tactics"] for r in requests}), 3)

    def test_timeout_partial_utf8_diagnostics_are_bounded_safely(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lean = _fake_lean(root, "lean_timeout", "import sys, time\nprint('partial café', flush=True)\ntime.sleep(2)\n")
            target = root / "goal.lean"
            target.write_text("theorem x : True := by trivial\n", encoding="utf-8")
            ok, diagnostic, feedback = _run_lean_file_feedback(target, lean, 0.1)
        self.assertFalse(ok)
        self.assertIn("time limit", diagnostic)
        self.assertEqual(feedback["kind"], "timeout")
        self.assertTrue(any("partial" in line for line in feedback["diagnostics"]))

    def test_real_lean_keeps_unclosed_emitted_obligation_unknown(self):
        lean = os.environ.get("ENGLISHSCRIPT_LEAN_BIN") or shutil.which("lean")
        if not lean or not Path(lean).is_file():
            self.skipTest("Set ENGLISHSCRIPT_LEAN_BIN to a Lean 4 executable")
        source = "\n".join([
            "EnglishScript 1.11.",
            "To work out the shifted square (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 1.",
            "  The answer is (the count - 1) * (the count - 1).",
        ])
        requests = []
        verdicts = check_with_lean(
            _program(source),
            lean_bin=lean,
            model=lambda request: requests.append(request) or {"tactic": "exact_search"},
            model_attempts=1,
            timeout_seconds=15,
        )
        self.assertEqual(len(verdicts), 1)
        self.assertNotEqual(verdicts[0].status, "holds")
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["failure"]["kind"], "kernel_rejected")

    def test_real_lean_kernel_accepts_model_selected_candidate(self):
        lean = os.environ.get("ENGLISHSCRIPT_LEAN_BIN") or shutil.which("lean")
        if not lean or not Path(lean).is_file():
            self.skipTest("Set ENGLISHSCRIPT_LEAN_BIN to a Lean 4 executable")
        obligation = LeanObligation(
            name="safe_test",
            source_file=None,
            line=1,
            english_text="True",
            lean_code="theorem safe_test : True := by\n  all_goals first\n    | assumption",
        )
        calls = []
        def model(request):
            calls.append(request)
            return {"tactic": "trivial"}
        with tempfile.TemporaryDirectory() as td:
            candidate_path = Path(td) / "candidate.lean"
            ok, diagnostic = _search_tactic_with_model(
                "", obligation, candidate_path, lean,
                time.monotonic() + 15,
                model,
                1,
                "Lean could not confirm this promise.",
                failure_feedback("kernel_rejected", ("unsolved goals",), attempt=0),
            )
            accepted_module = candidate_path.read_text(encoding="utf-8")
        self.assertEqual(accepted_module, "\n" + append_tactic(obligation.lean_code, "trivial") + "\n")
        self.assertTrue(ok, diagnostic)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["failure"]["kind"], "kernel_rejected")

if __name__ == "__main__":
    unittest.main()
