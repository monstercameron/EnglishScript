from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from englishscript.compiler import Compiler, Program
from englishscript.lean_backend import LeanObligation, _run_lean_file_feedback, _search_tactic_with_model, check_with_lean
from englishscript._lean_search import failure_feedback
from englishscript.lexer import read_source
from englishscript.runtime import no_digit_limit
from englishscript._lean_search import Deadline, append_tactic, axioms_accepted, replace_proof, safe_tactic_ids, script_problem, select_tactic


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
        self.assertEqual(set(seen[0]), {"kind", "goal", "failure", "allowed_tactics", "tried_tactics", "tried_scripts"})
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
            ok, diagnostic, feedback = _run_lean_file_feedback(target, lean, 1)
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
                Deadline(15),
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


SQUARE = """EnglishScript 1.11.
To work out the shifted square (number) for a count (number):
  This value works only when the count is a whole number.
  By the end, the answer is at least 0.
  The answer is (the count - 1) * (the count - 1).
"""
SQUARE_PROOF = """unfold es_shifted_square
by_cases h1 : es_count ≥ 1
· exact Int.mul_nonneg (by omega) (by omega)
· exact Int.mul_nonneg_of_nonpos_of_nonpos (by omega) (by omega)"""


class TestProofScripts(unittest.TestCase):
    goal = "theorem gap (es_count : Int) :\n    es_count = es_count := by\n  all_goals first\n    | decide"

    def test_only_listed_words_reach_lean(self):
        for script in (SQUARE_PROOF, "omega", "intro h1\nsimpa [Int.mul_comm] using h1", "exact Eq.refl _"):
            self.assertIsNone(script_problem(script, self.goal, "def es_shifted_square (n : Int) : Int := n"), script)
        self.assertIsNotNone(script_problem(SQUARE_PROOF, self.goal))
        for script in ("", "sorry", "native_decide", "trivial\nend", "run_tac pure ()", "trivial\n#eval 1",
                       "trivial\naxiom h1 : False", 'exact include_str "/etc/passwd"', "omega -- done",
                       "omega /- open", "exact Lean.ofReduceBool _ _ rfl", "set_option maxHeartbeats 0 in omega",
                       "simp!", "exact h1.elim; theorem h2 : True := trivial", "omega\n\tomega", "omega\n" * 900):
            self.assertIsNotNone(script_problem(script, self.goal), script)

    def test_a_proof_replaces_only_the_steps(self):
        self.assertEqual(replace_proof(self.goal, "  intro h1\n  rfl\n"),
                         "theorem gap (es_count : Int) :\n    es_count = es_count := by\n  intro h1\n  rfl")
        self.assertIsNone(replace_proof("theorem gap : True := trivial", "rfl"))

    def test_only_stated_assumptions_are_accepted(self):
        header = "axiom rain : Prop\n"
        self.assertTrue(axioms_accepted("'gap' does not depend on any axioms", "gap", header))
        self.assertTrue(axioms_accepted("'gap' depends on axioms: [propext,\n rain]", "gap", header))
        self.assertFalse(axioms_accepted("'gap' depends on axioms: [propext, sorryAx]", "gap", header))
        self.assertFalse(axioms_accepted("'other' does not depend on any axioms", "gap", header))
        self.assertFalse(axioms_accepted("", "gap", header))

    def _lean(self):
        lean = os.environ.get("ENGLISHSCRIPT_LEAN_BIN") or shutil.which("lean")
        if not lean or not Path(lean).is_file():
            self.skipTest("Set ENGLISHSCRIPT_LEAN_BIN to a Lean 4 executable")
        return lean

    def test_failed_steps_come_back_until_lean_accepts_a_proof(self):
        replies = iter(["sorry", "unfold es_shifted_square\nomega", SQUARE_PROOF])
        requests = []

        def model(request):
            requests.append(request)
            return {"script": next(replies)}

        verdict, = check_with_lean(_program(SQUARE), lean_bin=self._lean(), model=model, timeout_seconds=60)
        self.assertEqual(verdict.status, "holds", verdict.diagnostic)
        self.assertEqual([request["failure"]["kind"] for request in requests],
                         ["kernel_rejected", "refused_steps", "kernel_rejected"])
        self.assertIn("'sorry'", requests[1]["failure"]["diagnostics"][0])
        self.assertTrue(any("omega could not prove" in line for line in requests[2]["failure"]["diagnostics"]))
        self.assertEqual(len(requests[2]["tried_scripts"]), 2)
        self.assertIn("def es_shifted_square", requests[0]["goal"]["definitions"])

    def test_a_false_promise_cannot_be_argued_into_holding(self):
        source = SQUARE.replace("at least 0", "at least 1")
        verdict, = check_with_lean(_program(source), lean_bin=self._lean(), timeout_seconds=60,
                                   model=lambda request: {"script": SQUARE_PROOF})
        self.assertEqual(verdict.status, "unknown")

    def test_prove_command_takes_steps_from_the_named_model(self):
        self._lean()
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "square.english"
            path.write_text(SQUARE, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", str(path), "--prove", "--prover", "lean"]
            alone = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
            helped = subprocess.run([*command, "--model", "person"], capture_output=True, text=True, encoding="utf-8",
                                    input="; ".join(SQUARE_PROOF.replace("· ", "").splitlines()) + "\n")
            wrong = subprocess.run([*command, "--model", "jev"], capture_output=True, text=True, encoding="utf-8")
        self.assertIn("line 4: CAN'T TELL", alone.stdout)
        self.assertIn("line 4: holds", helped.stdout)
        self.assertEqual(helped.returncode, 0, helped.stderr)
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("can't write proof steps", wrong.stderr)


if __name__ == "__main__":
    unittest.main()
