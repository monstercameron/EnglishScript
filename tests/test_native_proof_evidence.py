from __future__ import annotations

import os
import random
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from fractions import Fraction
from io import StringIO
from pathlib import Path

from englishscript import compile_source
from englishscript.native.build import build_native
from englishscript.native.c11 import emit_c11
from englishscript.native.cli import main as native_cli_main
from englishscript.native.ir import Literal, analyze_i64_values, lower_program
from englishscript.native.llvm import emit_llvm
from englishscript.native.report import render_performance_report


REPO_ROOT = Path(__file__).resolve().parents[1]
VENV_CLANG = REPO_ROOT / ".venv" / "llvm" / "bin" / "clang"
DEFAULT_WIN_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = (
    str(VENV_CLANG)
    if VENV_CLANG.is_file()
    else shutil.which("clang") or (str(DEFAULT_WIN_CLANG) if DEFAULT_WIN_CLANG.is_file() else None)
)
RUNTIME_DIR = REPO_ROOT / "runtime"
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


def _run_interpreter(source: str, name: str = "prog.english") -> str:
    program = compile_source(source, name=name)
    lines: list[str] = []
    program.run(out=lines.append)
    return "\n".join(lines) + ("\n" if lines else "")


def _c11_body(code: str) -> str:
    return code.split("static int es_main(void)", 1)[1]


def _llvm_body(code: str) -> str:
    return code.split("define void @es_main()", 1)[1]


class NativeProofEvidenceTests(unittest.TestCase):
    def _build_and_run_both(self, source: str, name: str, optimize_levels=("O0", "O2")):
        expected = _run_interpreter(source, name=name)
        program = compile_source(source, name=name)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for backend in ("c11", "llvm"):
                for opt in optimize_levels:
                    module = lower_program(program, source_name=name, fold_constants=(opt != "O0"))
                    exe = folder / f"{Path(name).stem}.{backend}.{opt}.bin"
                    build_native(module, exe, backend=backend, optimize=opt, compiler=CLANG)
                    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
                    self.assertEqual(run.returncode, 0, f"{name} {backend} {opt} failed: {run.stderr}")
                    self.assertEqual(run.stdout, expected, f"{name} {backend} {opt} output mismatch")
        return expected

    def test_bounded_type_and_branch_remove_overflow_and_zero_checks(self):
        source = (
            "A score is a whole number between 0 and 100.\n"
            "Let x (score) be 40.\n"
            "Let y (score) be 25.\n"
            "Let total be x + y.\n"
            "Let product be x * y.\n"
            "Let square be y * y.\n"
            "If y is more than 0:\n"
            "  Let ratio be total / y.\n"
            "  Say ratio.\n"
            "Say product.\n"
            "Say square.\n"
        )
        program = compile_source(source, name="bounded.english")
        module = lower_program(program, source_name="bounded.english")
        c_body = _c11_body(emit_c11(module))
        ll_body = _llvm_body(emit_llvm(module))
        self.assertNotIn("es_rat_add(", c_body)
        self.assertNotIn("es_rat_multiply(", c_body)
        self.assertNotIn("es_rat_divide(", c_body)
        self.assertIn(" + ", c_body)
        self.assertIn(" * ", c_body)
        self.assertIn("add nsw nuw i64", ll_body)
        self.assertIn("mul nsw nuw i64", ll_body)
        self.assertIn("call void @llvm.assume(", ll_body)
        self.assertIn("!es.proof", ll_body)
        self.assertNotIn("@es_rat_add(", ll_body)
        self.assertNotIn("@es_rat_multiply(", ll_body)
        self.assertNotIn("@es_rat_divide(", ll_body)
        if CLANG:
            self._build_and_run_both(source, "bounded.english")

    def test_verb_precondition_removes_overflow_and_zero_checks(self):
        source = (
            "To split a top (number) by a bottom (number):\n"
            "  This verb works only when top is at least 0 and top is at most 1000 "
            "and bottom is at least 1 and bottom is at most 100.\n"
            "  Let combined be top + bottom.\n"
            "  Let result be combined / bottom.\n"
            "  Say result.\n"
            "Split 10 by 2.\n"
        )
        program = compile_source(source, name="verb_req.english")
        module = lower_program(program, source_name="verb_req.english")
        c_body = _c11_body(emit_c11(module))
        ll_body = _llvm_body(emit_llvm(module))
        self.assertNotIn("es_rat_add(", c_body)
        self.assertNotIn("es_rat_divide(", c_body)
        self.assertIn("add nsw nuw i64", ll_body)
        self.assertIn("call void @llvm.assume(", ll_body)
        self.assertNotIn("@es_rat_add(", ll_body)
        self.assertNotIn("@es_rat_divide(", ll_body)
        if CLANG:
            self._build_and_run_both(source, "verb_req.english")

    def test_loop_invariant_and_repeat_count_remove_checks(self):
        source = (
            "Let total be 0.\n"
            "Let d be 2.\n"
            "Repeat 10 times:\n"
            "  Each time round, total is at least 0 and d is at least 1.\n"
            "  Set total to total + d.\n"
            "  Let ratio be total / d.\n"
            "Say total.\n"
        )
        program = compile_source(source, name="loop_inv.english")
        module = lower_program(program, source_name="loop_inv.english")
        c_body = _c11_body(emit_c11(module))
        ll_body = _llvm_body(emit_llvm(module))
        self.assertNotIn("es_rat_add(", c_body)
        self.assertNotIn("es_rat_divide(", c_body)
        self.assertNotIn("@es_rat_add(", ll_body)
        self.assertNotIn("@es_rat_divide(", ll_body)
        self.assertIn("add nsw nuw i64", ll_body)
        self.assertIn("call void @llvm.assume(", ll_body)
        if CLANG:
            self._build_and_run_both(source, "loop_inv.english")

    def test_promise_removes_overflow_and_zero_checks(self):
        source = (
            "Let x be 12.\n"
            "Let y be 4.\n"
            "In every case, x is at least 1 and y is at least 1.\n"
            "Let s be x + y.\n"
            "Let q be s / y.\n"
            "Say s.\n"
            "Say q.\n"
        )
        program = compile_source(source, name="promise.english")
        module = lower_program(program, source_name="promise.english")
        c_body = _c11_body(emit_c11(module))
        ll_body = _llvm_body(emit_llvm(module))
        self.assertNotIn("es_rat_add(", c_body)
        self.assertNotIn("es_rat_divide(", c_body)
        self.assertNotIn("@es_rat_add(", ll_body)
        self.assertNotIn("@es_rat_divide(", ll_body)
        if CLANG:
            self._build_and_run_both(source, "promise.english")

    def test_without_evidence_code_stays_exact_boxed(self):
        source = "Let a1 be 2 + 3.\nLet ratio be 1 / 3.\nSay a1.\nSay ratio.\n"
        program = compile_source(source, name="plain.english")
        module = lower_program(program, source_name="plain.english")
        c_body = _c11_body(emit_c11(module))
        ll_body = _llvm_body(emit_llvm(module))
        self.assertIn("es_rat_add(", c_body)
        self.assertIn("es_rat_divide(", c_body)
        self.assertIn("@es_rat_add(", ll_body)
        self.assertIn("@es_rat_divide(", ll_body)
        self.assertNotIn("add nsw", ll_body)

    def test_signed_boundaries_never_emit_nuw_or_overflow_ub(self):
        signed_src = (
            "A signed is a whole number between -10 and 10.\n"
            "Let x (signed) be -1.\n"
            "Let y (signed) be 1.\n"
            "Let s be x + y.\n"
            "Let d be y - x.\n"
            "Let p be x * y.\n"
            "Say s.\n"
            "Say d.\n"
            "Say p.\n"
        )
        mod = lower_program(compile_source(signed_src, name="signed.english"))
        ll_body = _llvm_body(emit_llvm(mod))
        self.assertIn("add nsw i64", ll_body)
        self.assertIn("sub nsw i64", ll_body)
        self.assertIn("mul nsw i64", ll_body)
        self.assertNotIn("nsw nuw", ll_body)

        overflow_cases = [
            (
                "max_add.english",
                f"A big is a whole number between 0 and {I64_MAX}.\n"
                f"Let x (big) be {I64_MAX}.\nLet y (big) be 1.\nLet z be x + y.\nSay z.\n",
                "es_rat_add(",
                "@es_rat_add(",
            ),
            (
                "min_sub.english",
                f"A low is a whole number between {I64_MIN} and 0.\n"
                f"Let x (low) be {I64_MIN}.\nLet y (low) be -1.\nLet z be x + y.\nSay z.\n",
                "es_rat_add(",
                "@es_rat_add(",
            ),
            (
                "min_neg_abs.english",
                f"A full is a whole number between {I64_MIN} and {I64_MAX}.\n"
                f"Let x (full) be {I64_MIN}.\nLet y be -x.\nLet z be the absolute value of x.\nSay y.\nSay z.\n",
                "es_rat_subtract(",
                "@es_rat_subtract(",
            ),
            (
                "min_mul_neg1.english",
                f"A full is a whole number between {I64_MIN} and {I64_MAX}.\n"
                f"Let x (full) be {I64_MIN}.\nLet y (full) be -1.\nLet z be x * y.\nSay z.\n",
                "es_rat_multiply(",
                "@es_rat_multiply(",
            ),
        ]
        for fname, src, c_tok, ll_tok in overflow_cases:
            m = lower_program(compile_source(src, name=fname))
            self.assertIn(c_tok, _c11_body(emit_c11(m)), fname)
            self.assertIn(ll_tok, _llvm_body(emit_llvm(m)), fname)
            if CLANG:
                self._build_and_run_both(src, fname)

        div_min = (
            f"A full is a whole number between {I64_MIN} and {I64_MAX}.\n"
            "A neg_nz is a whole number between -5 and -1.\n"
            f"Let x (full) be {I64_MIN}.\nLet y (neg_nz) be -1.\nLet q be x / y.\nSay q.\n"
        )
        m_div = lower_program(compile_source(div_min, name="min_div_neg1.english"))
        self.assertNotIn("es_rat_divide(", _c11_body(emit_c11(m_div)))
        self.assertNotIn("@es_rat_divide(", _llvm_body(emit_llvm(m_div)))
        if CLANG:
            self._build_and_run_both(div_min, "min_div_neg1.english")

    def test_negative_divisor_range_including_zero_keeps_check(self):
        spanning_cases = [
            (
                "span_loop.english",
                "A span is a whole number between -5 and 5.\n"
                "Let x (span) be 4.\nLet y (span) be -2.\n"
                "Repeat 3 times:\n  Set y to y + 1.\n"
                "Let q be x / y.\nSay q.\n",
            ),
            (
                "neg_zero.english",
                "A nonpos is a whole number between -5 and 0.\n"
                "Let flag be 1.\nLet x (nonpos) be -4.\nLet y (nonpos) be -2.\n"
                "If flag is 0:\n  Set y to 0.\n"
                "Let q be x / y.\nSay q.\n",
            ),
            (
                "zero_pos.english",
                "A nonneg is a whole number between 0 and 5.\n"
                "Let flag be 1.\nLet x (nonneg) be 4.\nLet y (nonneg) be 2.\n"
                "If flag is 0:\n  Set y to 0.\n"
                "Let q be x / y.\nSay q.\n",
            ),
        ]
        for fname, src in spanning_cases:
            m = lower_program(compile_source(src, name=fname))
            self.assertIn("es_rat_divide(", _c11_body(emit_c11(m)), fname)
            self.assertIn("@es_rat_divide(", _llvm_body(emit_llvm(m)), fname)
            if CLANG:
                self._build_and_run_both(src, fname)

        strict_neg = (
            "A neg_nz is a whole number between -5 and -1.\n"
            "Let x (neg_nz) be -4.\nLet y (neg_nz) be -2.\nLet q be x / y.\nSay q.\n"
        )
        m_neg = lower_program(compile_source(strict_neg, name="strict_neg.english"))
        self.assertNotIn("es_rat_divide(", _c11_body(emit_c11(m_neg)))
        self.assertNotIn("@es_rat_divide(", _llvm_body(emit_llvm(m_neg)))
        if CLANG:
            self._build_and_run_both(strict_neg, "strict_neg.english")

    def test_loop_mutation_invalidates_stale_nonzero_fact(self):
        stale_zero = (
            "Let d be 2.\n"
            "If d is more than 0:\n"
            "  Repeat 2 times:\n"
            "    Set d to d - 1.\n"
            "  Say 10 / d.\n"
        )
        program = compile_source(stale_zero, name="stale_zero.english")
        module = lower_program(program, source_name="stale_zero.english")
        _, _, nz_divs = analyze_i64_values(module.functions[0])
        self.assertEqual(nz_divs, {})
        self.assertIn("es_rat_divide(", _c11_body(emit_c11(module)))
        self.assertIn("@es_rat_divide(", _llvm_body(emit_llvm(module)))
        if CLANG:
            with tempfile.TemporaryDirectory() as tmp:
                for backend in ("c11", "llvm"):
                    exe = Path(tmp) / f"stale.{backend}.bin"
                    build_native(module, exe, backend=backend, optimize="O2", compiler=CLANG)
                    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, f"{backend} should trap on division by zero")

    def test_fractions_stay_exact_rational(self):
        frac_src = (
            "A score is a number between 0 and 100.\n"
            "Let x (score) be 0.5.\n"
            "Let y (score) be 1 / 3.\n"
            "Let s be x + y.\n"
            "Let p be x * y.\n"
            "Say s.\n"
            "Say p.\n"
        )
        m_frac = lower_program(compile_source(frac_src, name="frac.english"))
        self.assertIn("es_rat_add(", _c11_body(emit_c11(m_frac)))
        self.assertIn("es_rat_multiply(", _c11_body(emit_c11(m_frac)))
        self.assertNotIn("add nsw", _llvm_body(emit_llvm(m_frac)))
        self.assertNotIn("mul nsw", _llvm_body(emit_llvm(m_frac)))

        loop_frac = (
            "Let total be 0.\n"
            "Repeat 4 times:\n"
            "  Each time round, total is at least 0.\n"
            "  Set total to total + 0.5.\n"
            "Say total.\n"
        )
        m_loop = lower_program(compile_source(loop_frac, name="loop_frac.english"))
        self.assertIn("es_rat_add(", _c11_body(emit_c11(m_loop)))
        self.assertIn("@es_rat_add(", _llvm_body(emit_llvm(m_loop)))
        if CLANG:
            self._build_and_run_both(frac_src, "frac.english")
            self._build_and_run_both(loop_frac, "loop_frac.english")

    def test_runtime_refinement_check_traps_on_out_of_bounds_loop(self):
        source = (
            "A small is a whole number between 0 and 10.\n"
            "Let acc (small) be 8.\n"
            "Repeat 2 times:\n"
            "  If acc is at least 0:\n"
            "    Set acc to acc + 5.\n"
            "Say acc.\n"
        )
        program = compile_source(source, name="oob.english")
        module = lower_program(program, source_name="oob.english")
        if CLANG:
            with tempfile.TemporaryDirectory() as tmp:
                for backend in ("c11", "llvm"):
                    exe = Path(tmp) / f"oob.{backend}.bin"
                    build_native(module, exe, backend=backend, optimize="O2", compiler=CLANG)
                    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, f"{backend} should trap on out-of-bounds assignment")

    def test_tampered_unproved_and_assumed_evidence_is_rejected(self):
        source = (
            "A score is a whole number between 0 and 100.\n"
            "Let x (score) be 40.\n"
            "Let y (score) be 25.\n"
            "Let s be x + y.\n"
            "Say s.\n"
        )
        module = lower_program(compile_source(source, name="tamper.english"))
        fn = module.functions[0]
        blk = fn.blocks[0]

        tampered = list(blk.instructions)
        tampered[0] = replace(tampered[0], operands=(Literal("number", Fraction(I64_MAX)),))
        mod_fp = replace(module, functions=(replace(fn, blocks=(replace(blk, instructions=tuple(tampered)),)),))
        self.assertIn("es_rat_add(", _c11_body(emit_c11(mod_fp)))
        self.assertIn("@es_rat_add(", _llvm_body(emit_llvm(mod_fp)))
        self.assertNotIn("add nsw", _llvm_body(emit_llvm(mod_fp)))

        for bad_patch in (
            {"status": "unknown"},
            {"status": "timeout"},
            {"status": "fails"},
            {"assumptions": ("assumed",)},
        ):
            patched = []
            for ins in blk.instructions:
                if ins.opcode == "add" and ins.proof_facts:
                    pf = dict(ins.proof_facts[0])
                    pf.update(bad_patch)
                    patched.append(replace(ins, proof_facts=(pf,)))
                else:
                    patched.append(ins)
            m_bad = replace(module, functions=(replace(fn, blocks=(replace(blk, instructions=tuple(patched)),)),))
            self.assertIn("es_rat_add(", _c11_body(emit_c11(m_bad)), str(bad_patch))
            self.assertIn("@es_rat_add(", _llvm_body(emit_llvm(m_bad)), str(bad_patch))

        unproved_loop = (
            "Let total be 0.\n"
            "Let d be 2.\n"
            "Repeat 5 times:\n"
            "  Each time round, total is at least 0 and d is at least 1.\n"
            "  Set total to total + d.\n"
            "  Let q be total / d.\n"
            "Say total.\n"
        )
        unproved_prog = compile_source(unproved_loop, name="unproved.english", prove=False)
        m_unproved = lower_program(unproved_prog, source_name="unproved.english")
        _, _, nz_unproved = analyze_i64_values(m_unproved.functions[0])
        self.assertEqual(nz_unproved, {})
        self.assertIn("es_rat_divide(", _c11_body(emit_c11(m_unproved)))

        violated_verb = (
            "To split a top (number) by a bottom (number):\n"
            "  This verb works only when top is at least 0 and top is at most 1000 "
            "and bottom is at least 1 and bottom is at most 100.\n"
            "  Let combined be top + bottom.\n"
            "  Let result be combined / bottom.\n"
            "  Say result.\n"
            "Split 10 by 0.\n"
        )
        violated_prog = compile_source(violated_verb, name="violated.english", prove=False)
        m_violated = lower_program(violated_prog, source_name="violated.english")
        _, _, nz_violated = analyze_i64_values(m_violated.functions[0])
        self.assertEqual(nz_violated, {})
        self.assertIn("es_rat_divide(", _c11_body(emit_c11(m_violated)))
        self.assertIn("@es_rat_divide(", _llvm_body(emit_llvm(m_violated)))
        if CLANG:
            with tempfile.TemporaryDirectory() as tmp:
                for backend in ("c11", "llvm"):
                    exe = Path(tmp) / f"violated.{backend}.bin"
                    build_native(m_violated, exe, backend=backend, optimize="O2", compiler=CLANG)
                    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(run.returncode, 0, f"{backend} must trap on violated precondition div-by-0")

        assumed_prog = compile_source(unproved_loop, name="assumed.english", prove=True)
        assumed_prog.compiler.assumptions["d"] = True
        m_assumed = lower_program(assumed_prog, source_name="assumed.english")
        _, _, nz_assumed = analyze_i64_values(m_assumed.functions[0])
        self.assertEqual(nz_assumed, {})
        self.assertIn("es_rat_divide(", _c11_body(emit_c11(m_assumed)))

    def test_report_perf_lists_removed_checks_and_allowing_sentences(self):
        source = (
            "A score is a whole number between 0 and 100.\n"
            "Let x (score) be 40.\n"
            "Let y (score) be 25.\n"
            "Let total be x + y.\n"
            "If y is more than 0:\n"
            "  Let ratio be total / y.\n"
            "  Say ratio.\n"
        )
        program = compile_source(source, name="report_proof.english")
        module = lower_program(program, source_name="report_proof.english")
        report = render_performance_report(
            module, backend="c11", optimize="O0", compiled=False, program=program,
        )
        self.assertIn("Checks removed using proofs", report)
        self.assertIn("Removed the 64-bit overflow fallback", report)
        self.assertIn("Removed the zero-divisor check", report)
        self.assertIn('line 1 ("A score is a whole number between 0 and 100.")', report)
        self.assertIn('line 5 ("If y is more than 0:")', report)

        frac_div = (
            "A rate is a number between 0.25 and 10.\n"
            "Let x (rate) be 1.5.\n"
            "Let y (rate) be 0.5.\n"
            "Let q be x / y.\n"
            "Say q.\n"
        )
        f_prog = compile_source(frac_div, name="frac_div.english")
        f_report = render_performance_report(
            lower_program(f_prog, source_name="frac_div.english"),
            backend="c11", optimize="O0", compiled=False, program=f_prog,
        )
        self.assertIn("Proved the divisor non-zero (keeps exact rational division for fractional values)", f_report)

        with tempfile.TemporaryDirectory() as tmp:
            src_path = Path(tmp) / "cli_proof.english"
            out_ll = Path(tmp) / "cli_proof.ll"
            src_path.write_text(source, encoding="utf-8")
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = native_cli_main([
                    str(src_path), "--backend", "llvm", "--emit-source", str(out_ll), "--report-perf",
                ])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("Checks removed using proofs", stdout.getvalue())
            self.assertIn("add nsw nuw i64", out_ll.read_text(encoding="utf-8"))

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for differential and UBSan checks")
    def test_differential_generated_programs_and_ubsan(self):
        rng = random.Random(125001)
        programs = []
        for idx in range(24):
            kind = idx % 6
            if kind == 0:
                lo, hi = rng.choice([(-200, 200), (0, 100), (-50, -1), (1, 50)])
                x, y = rng.randint(lo, hi), rng.randint(lo, hi)
                op = rng.choice(["+", "-", "*"])
                src = (
                    f"A val is a whole number between {lo} and {hi}.\n"
                    f"Let x (val) be {x}.\nLet y (val) be {y}.\nLet r be x {op} y.\nSay r.\n"
                )
                if y != 0:
                    src += "If y is not 0:\n  Say r / y.\n"
            elif kind == 1:
                iters, step, div_v = rng.randint(0, 8), rng.randint(1, 10), rng.randint(1, 9)
                src = (
                    f"Let total be {rng.randint(0, 20)}.\nLet d be {div_v}.\n"
                    f"Repeat {iters} times:\n"
                    "  Each time round, total is at least 0 and d is at least 1.\n"
                    f"  Set total to total + {step}.\n"
                    "  Let q be total / d.\n"
                    "Say total.\n"
                )
            elif kind == 2:
                src = (
                    "To compute a top (number) by a bottom (number):\n"
                    "  This verb works only when top is at least 0 and top is at most 500 "
                    "and bottom is at least 1 and bottom is at most 100.\n"
                    f"  Let r be top {rng.choice(['+', '-', '*'])} bottom.\n"
                    "  Say r / bottom.\n"
                    f"Compute {rng.randint(0, 200)} by {rng.randint(1, 40)}.\n"
                )
            elif kind == 3:
                src = (
                    "A frac is a number between -100 and 100.\n"
                    "A pos_frac is a number between 0.1 and 100.\n"
                    f"Let x (frac) be {rng.randint(-15, 15)} / {rng.choice([2, 4, 5])}.\n"
                    f"Let y (pos_frac) be {rng.randint(1, 15)} / {rng.choice([2, 4, 5])}.\n"
                    "Say x + y.\nSay x * y.\nSay x / y.\n"
                )
            elif kind == 4:
                base = rng.choice([(1 << 62), -(1 << 62), I64_MAX - 5, I64_MIN + 5])
                delta = rng.randint(-10, 10)
                src = (
                    f"A wide is a whole number between {I64_MIN} and {I64_MAX}.\n"
                    f"Let x (wide) be {base}.\nLet y (wide) be {delta}.\n"
                    "Say x + y.\nSay x - y.\n"
                )
            else:
                src = (
                    "A bounded is a whole number between -500 and 500.\n"
                    f"Let acc (bounded) be {rng.randint(-10, 10)}.\n"
                    f"Repeat {rng.randint(1, 6)} times:\n"
                    "  If acc is at least 0:\n"
                    "    Set acc to acc + 3.\n"
                    "  Otherwise:\n"
                    "    Set acc to acc - 3.\n"
                    "Say acc.\n"
                )
            programs.append((f"gen_{idx}.english", src))

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for fname, src in programs:
                expected = _run_interpreter(src, name=fname)
                prog = compile_source(src, name=fname)
                for backend in ("c11", "llvm"):
                    for opt in ("O0", "O2"):
                        mod = lower_program(prog, source_name=fname, fold_constants=(opt != "O0"))
                        exe = folder / f"{fname}.{backend}.{opt}.bin"
                        build_native(mod, exe, backend=backend, optimize=opt, compiler=CLANG)
                        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
                        self.assertEqual(run.returncode, 0, f"{fname} {backend} {opt}: {run.stderr}")
                        self.assertEqual(run.stdout, expected, f"{fname} {backend} {opt} mismatch")

            ubsan_src = (
                f"A full is a whole number between {I64_MIN} and {I64_MAX}.\n"
                "A small is a whole number between -10 and 10.\n"
                "A neg_nz is a whole number between -5 and -1.\n"
                f"Let big (full) be {I64_MIN}.\n"
                "Let x (small) be -1.\n"
                "Let y (small) be 1.\n"
                "Let d (neg_nz) be -1.\n"
                "Say x + y.\n"
                "Say x - y.\n"
                "Say big / d.\n"
                "Say -big.\n"
            )
            ubsan_expected = _run_interpreter(ubsan_src, name="ubsan.english")
            ubsan_mod = lower_program(compile_source(ubsan_src, name="ubsan.english"), source_name="ubsan.english")
            c_path = folder / "ubsan.c"
            ubsan_exe = folder / "ubsan.bin"
            c_path.write_text(emit_c11(ubsan_mod), encoding="utf-8")
            comp = subprocess.run(
                [
                    CLANG, "-std=c11", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=undefined",
                    f"-I{RUNTIME_DIR}", str(c_path), str(RUNTIME_DIR / "es_rat.c"),
                    "-o", str(ubsan_exe),
                ],
                capture_output=True, text=True,
            )
            if comp.returncode == 0:
                run = subprocess.run([str(ubsan_exe)], capture_output=True, text=True, timeout=15)
                self.assertEqual(run.returncode, 0, f"UBSan triggered: {run.stderr}")
                self.assertEqual(run.stdout, ubsan_expected)


if __name__ == "__main__":
    unittest.main()
