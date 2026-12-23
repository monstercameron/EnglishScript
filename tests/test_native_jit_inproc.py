from __future__ import annotations

import builtins
import gc
import importlib.util
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import warnings
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from englishscript import compile_source
from englishscript._revision import dispatch_revision, get_trial_stats, initialize_revisions, seal_contract
from englishscript.lexer import EnglishError
from englishscript.native.c11 import emit_c11
from englishscript.native.ir import lower_program
from englishscript.native.jit import (
    JITError,
    JITUnsupportedError,
    _CompiledNativeUnit,
    _NativeRuntimeFailure,
    _world_jit_state,
    compile_jit_callable,
    compile_jit_module,
    emit_object,
    enable_world_jit,
    jit_statuses_for_world,
    offer_jit_revision,
    reconcile_world_jit,
    restore_jit_revision,
    start_jit_trial,
    write_object,
)
from englishscript.native.llvm import emit_llvm
from englishscript.native.report import render_performance_report
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import Strands, World


HAS_LLVMLITE = importlib.util.find_spec("llvmlite") is not None
REPO_ROOT = Path(__file__).resolve().parents[1]
VENV_CLANG = REPO_ROOT / ".venv" / "llvm" / "bin" / "clang"
CLANG = str(VENV_CLANG) if VENV_CLANG.is_file() else shutil.which("clang")
RUNTIME_DIR = REPO_ROOT / "runtime"
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


def _rss_mb() -> float | None:
    statm = Path("/proc/self/statm")
    if not statm.is_file():
        return None
    pages = int(statm.read_text(encoding="ascii").split()[1])
    return pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)


def _make_world(verb_id, params, return_type, initial_body, *, pre_texts=(), post_texts=(), type_prelude=""):
    sealed = seal_contract(verb_id, params, return_type, pre_texts=pre_texts, post_texts=post_texts)
    initial, err = verify_candidate_rewrite(
        VerbSlot(sealed.verb_id, sealed, {}, 1), initial_body, type_prelude=type_prelude
    )
    if err:
        raise AssertionError(err)
    world = World(out=lambda _text: None)
    slot, err = initialize_revisions(world, sealed, initial, type_prelude=type_prelude)
    if err:
        raise AssertionError(err)
    return world, slot


class InProcessNativeJITTests(unittest.TestCase):
    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_in_process_direct_call_uses_no_subprocess_or_second_interpreter_run(self):
        world, slot = _make_world(
            "calculate share",
            (("for", "amount", "number"),),
            "number",
            "The answer is the amount divided by 10.",
            pre_texts=("the amount is at least 0",),
            post_texts=("the answer is at least 0", "the answer is at most the amount"),
        )
        enable_world_jit(world)
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        self.assertEqual(accepted.revision, 2)
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(8))
        world.settle()

        interp_called = []
        state = _world_jit_state(world)
        orig_base = state.base_invokers[(slot.verb_id, 2)]

        def sentinel(*args, **kwargs):
            interp_called.append(True)
            return orig_base(*args, **kwargs)

        state.base_invokers[(slot.verb_id, 2)] = sentinel
        with patch("multiprocessing.get_context", side_effect=AssertionError("subprocess not allowed")):
            self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(20))
            self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": Fraction(1, 3)}), Fraction(1, 12))
            self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": Fraction(7, 13)}), Fraction(7, 52))
            huge = 10 ** 40
            self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": huge}), Fraction(huge, 4))
        self.assertEqual(interp_called, [])

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_number_too_long_for_machine_code_stays_on_the_interpreter(self):
        huge = 123456789012345678901234567890
        world, slot = _make_world("calculate share", (("for", "amount", "number"),), "number",
                                  f"The answer is the amount + {huge}.")
        status, = enable_world_jit(world)
        self.assertFalse(status.native)
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 1}), huge + 1)

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_multi_function_attributes_yes_no_verb_and_worked_out_value(self):
        import llvmlite.binding as llvm

        source = (
            "A score is a whole number between 0 and 100.\n"
            "To double a x (score), giving (number):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  The answer is x * 2.\n"
            "To work out the bonus (number) for a x (score):\n"
            "  The answer is x + 5.\n"
            "To check high a x (score), giving (yes or no):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  If x is more than 50:\n"
            "    The answer is yes.\n"
            "  Otherwise:\n"
            "    The answer is no.\n"
            "Let s (score) be 60.\n"
            "Let b be the bonus for s.\n"
            "Double s and let d be the result.\n"
            "Say b.\n"
            "Say d.\n"
        )
        prog = compile_source(source, name="multi.english")
        module = lower_program(prog, source_name="multi.english", emit_functions=True)
        self.assertGreaterEqual(len(module.functions), 4)
        llvm_ir = emit_llvm(module)
        self.assertIn("define i64 @es_verb_double(i64 %es.v.0) nounwind willreturn memory(none)", llvm_ir)
        self.assertIn("define i1 @es_verb_check_high(i64 %es.v.0) nounwind willreturn memory(none)", llvm_ir)
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        parsed = llvm.parse_assembly(llvm_ir)
        parsed.verify()

        c_double = compile_jit_callable(prog, "double")
        c_bonus = compile_jit_callable(prog, "bonus")
        c_high = compile_jit_callable(prog, "check high")
        try:
            self.assertTrue(c_double.is_native and c_double.status.mode == "i64-direct")
            self.assertTrue(c_bonus.is_native and c_bonus.status.mode == "i64-direct")
            self.assertTrue(c_high.is_native and c_high.status.mode == "i64-direct")
            self.assertEqual(c_double.call(20), Fraction(40))
            self.assertEqual(c_bonus.call(20), Fraction(25))
            self.assertIs(c_high.call(60), True)
            self.assertIs(c_high.call(20), False)
        finally:
            c_double.close()
            c_bonus.close()
            c_high.close()

        if CLANG:
            expected: list[str] = []
            prog.run(out=expected.append)
            with tempfile.TemporaryDirectory() as tmp:
                c_path = Path(tmp) / "multi.c"
                c_exe = Path(tmp) / "multi_c.bin"
                c_path.write_text(emit_c11(module), encoding="utf-8")
                subprocess.run(
                    [CLANG, "-std=c11", "-O2", f"-I{RUNTIME_DIR}", str(c_path), str(RUNTIME_DIR / "es_rat.c"), "-o", str(c_exe)],
                    check=True, capture_output=True, text=True,
                )
                run_c = subprocess.run([str(c_exe)], capture_output=True, text=True, check=True)
                self.assertEqual(run_c.stdout.splitlines(), expected)

    @unittest.skipUnless(HAS_LLVMLITE and CLANG, "llvmlite and clang are required for emit_object link test")
    def test_emit_object_links_with_clang_and_runs(self):
        source = (
            "A score is a whole number between 0 and 100.\n"
            "To double a x (score), giving (number):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  The answer is x * 2.\n"
            "To work out the bonus (number) for a x (score):\n"
            "  The answer is x + 5.\n"
            "Let s (score) be 30.\n"
            "Let b be the bonus for s.\n"
            "Double s and let d be the result.\n"
            "Say b.\n"
            "Say d.\n"
        )
        prog = compile_source(source, name="aot_obj.english")
        expected: list[str] = []
        prog.run(out=expected.append)
        module = lower_program(prog, source_name="aot_obj.english", emit_functions=True)
        raw_obj = emit_object(module, optimize="O2")
        self.assertGreater(len(raw_obj), 128)
        with tempfile.TemporaryDirectory() as tmp:
            obj_path = write_object(module, Path(tmp) / "aot_obj.o", optimize="O2")
            harness = Path(tmp) / "main.c"
            harness.write_text("extern void es_main(void);\nint main(void) { es_main(); return 0; }\n", encoding="utf-8")
            exe = Path(tmp) / "aot_obj.bin"
            subprocess.run(
                [CLANG, str(obj_path), str(harness), str(RUNTIME_DIR / "es_rat.c"), "-o", str(exe)],
                check=True, capture_output=True, text=True,
            )
            run = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
            self.assertEqual(run.stdout.splitlines(), expected)

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_overflow_limits_and_divide_by_zero_never_crash_process(self):
        source = (
            "To bump a x (number), giving (number):\n"
            "  The answer is x + 1.\n"
            "To subone a x (number), giving (number):\n"
            "  The answer is x - 1.\n"
            "To flip a x (number), giving (number):\n"
            "  The answer is -x.\n"
            "To inv a x (number), giving (number):\n"
            "  The answer is 10 / x.\n"
        )
        prog = compile_source(source, name="limits.english")
        c_bump = compile_jit_callable(prog, "bump")
        c_sub = compile_jit_callable(prog, "subone")
        c_flip = compile_jit_callable(prog, "flip")
        c_inv = compile_jit_callable(prog, "inv")
        try:
            self.assertEqual(c_bump.call(I64_MAX), Fraction(I64_MAX + 1))
            self.assertEqual(c_sub.call(I64_MIN), Fraction(I64_MIN - 1))
            self.assertEqual(c_flip.call(I64_MIN), Fraction(-I64_MIN))
            self.assertEqual(c_inv.call(Fraction(2, 3)), Fraction(15))
            with self.assertRaises(JITError):
                c_inv.call(0)
            self.assertEqual(c_inv.call(5), Fraction(2))
        finally:
            c_bump.close()
            c_sub.close()
            c_flip.close()
            c_inv.close()

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_swap_during_in_flight_call_threads_strands_trial_and_restore(self):
        world, slot = _make_world(
            "scale value",
            (("for", "amount", "number"),),
            "number",
            "The answer is the amount * 2.",
            pre_texts=("the amount is at least 0",),
            post_texts=("the answer is at least 0",),
        )
        enable_world_jit(world)
        state = _world_jit_state(world)
        unit1 = state.units[("scale value", 1)]

        entered = threading.Event()
        release_flight = threading.Event()
        flight_results = []

        def in_flight_worker():
            self.assertTrue(unit1.acquire())
            try:
                entered.set()
                release_flight.wait(timeout=5.0)
                flight_results.append(unit1.call((Fraction(10),)))
            finally:
                unit1.release()

        worker = threading.Thread(target=in_flight_worker)
        worker.start()
        self.assertTrue(entered.wait(timeout=5.0))

        offered = offer_jit_revision(world, "scale value", "The answer is the amount * 3.")
        self.assertEqual(offered.revision, 2)
        self.assertEqual(dispatch_revision(world, "scale value", {"amount": 10}), Fraction(20))
        world.settle()
        reconcile_world_jit(world)
        self.assertFalse(unit1.closed)
        self.assertEqual(dispatch_revision(world, "scale value", {"amount": 10}), Fraction(30))
        release_flight.set()
        worker.join(timeout=5.0)
        self.assertEqual(flight_results, [Fraction(20)])
        self.assertTrue(unit1.closed)

        trial = start_jit_trial(world, "scale value", "The answer is the amount * 4.", 50, seed=7)
        self.assertIsNone(trial.error)
        seen = {dispatch_revision(world, "scale value", {"amount": 10}) for _ in range(30)}
        self.assertEqual(seen, {Fraction(30), Fraction(40)})
        t_calls, _t_matches, t_diffs = get_trial_stats(world, "scale value")
        self.assertGreater(t_calls, 0)
        self.assertEqual(t_diffs, t_calls)

        self.assertIsNone(restore_jit_revision(world, "scale value", 1))
        self.assertEqual(dispatch_revision(world, "scale value", {"amount": 10}), Fraction(30))
        world.settle()
        self.assertEqual(dispatch_revision(world, "scale value", {"amount": 10}), Fraction(20))

        w_strands, _ = _make_world(
            "strand rate",
            (("for", "amount", "number"),),
            "number",
            "The answer is the amount * 2.",
            pre_texts=("the amount is at least 0",),
            post_texts=("the answer is at least 0",),
        )
        enable_world_jit(w_strands)
        w_strands.strands = Strands(w_strands, simulated=True)
        observed_a, observed_b = [], []

        async def strand_a():
            observed_a.append(dispatch_revision(w_strands, "strand rate", {"amount": 10}))
            offer_jit_revision(w_strands, "strand rate", "The answer is the amount * 5.")
            w_strands.settle()
            observed_a.append(dispatch_revision(w_strands, "strand rate", {"amount": 10}))

        async def strand_b():
            observed_b.append(dispatch_revision(w_strands, "strand rate", {"amount": 10}))

        w_strands.strands.begin(strand_a(), alone=False)
        w_strands.strands.begin(strand_b(), alone=False)
        w_strands.strands.drive()
        self.assertEqual(observed_a, [Fraction(20), Fraction(20)])
        self.assertEqual(dispatch_revision(w_strands, "strand rate", {"amount": 10}), Fraction(50))

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_two_worlds_with_different_revisions_and_1000_swaps_memory_bound(self):
        w1, _ = _make_world("rate", (("for", "x", "number"),), "number", "The answer is x * 2.", pre_texts=("x is at least 0",), post_texts=("the answer is at least 0",))
        w2, _ = _make_world("rate", (("for", "x", "number"),), "number", "The answer is x * 2.", pre_texts=("x is at least 0",), post_texts=("the answer is at least 0",))
        enable_world_jit(w1)
        enable_world_jit(w2)
        offer_jit_revision(w1, "rate", "The answer is x * 10.")
        offer_jit_revision(w2, "rate", "The answer is x * 100.")
        w1.settle()
        w2.settle()
        self.assertEqual(dispatch_revision(w1, "rate", {"x": 3}), Fraction(30))
        self.assertEqual(dispatch_revision(w2, "rate", {"x": 3}), Fraction(300))

        for _ in range(10):
            restore_jit_revision(w1, "rate", 1); w1.settle(); dispatch_revision(w1, "rate", {"x": 3})
            restore_jit_revision(w1, "rate", 2); w1.settle(); dispatch_revision(w1, "rate", {"x": 3})
        gc.collect()
        before = _rss_mb()
        for _ in range(500):
            restore_jit_revision(w1, "rate", 1)
            w1.settle()
            self.assertEqual(dispatch_revision(w1, "rate", {"x": 3}), Fraction(6))
            restore_jit_revision(w1, "rate", 2)
            w1.settle()
            self.assertEqual(dispatch_revision(w1, "rate", {"x": 3}), Fraction(30))
        reconcile_world_jit(w1)
        gc.collect()
        after = _rss_mb()
        self.assertEqual(_world_jit_state(w1).live_unit_count(), 1)
        if before is not None and after is not None:
            self.assertLess(after - before, 16.0, f"RSS grew unexpectedly: {before:.2f} -> {after:.2f} MB")
        self.assertEqual(dispatch_revision(w2, "rate", {"x": 3}), Fraction(300))

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_tampered_module_and_native_fallback_and_plain_english_report(self):
        source = (
            "A score is a whole number between 0 and 100.\n"
            "To double a x (score), giving (number):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  The answer is x * 2.\n"
            "Let s (score) be 10.\n"
            "Say s.\n"
        )
        from englishscript.native.ir import lower_callable_target

        prog = compile_source(source, name="tamper.english")
        mod = lower_program(prog, source_name="tamper.english", emit_functions=True)
        pure_mod, pure_entry = lower_callable_target(prog, "double")

        with self.assertRaises(JITUnsupportedError):
            compile_jit_module("define i64 @main() { ret i64 0 }", entry_id="main")
        with self.assertRaisesRegex(JITUnsupportedError, "external or I/O"):
            compile_jit_module(mod, entry_id="verb_double")
        bad_ir = emit_llvm(pure_mod, trap_on_error=False) + "\ndeclare void @evil_external()\n"
        with patch("englishscript.native.jit.emit_llvm", return_value=bad_ir):
            with self.assertRaisesRegex(JITUnsupportedError, "disallowed external"):
                compile_jit_module(pure_mod, entry_id=pure_entry)

        world, slot = _make_world(
            "fee",
            (("for", "amount", "number"),),
            "number",
            "The answer is the amount / 10.",
            pre_texts=("the amount is at least 0",),
            post_texts=("the answer is at least 0",),
        )
        enable_world_jit(world)
        with patch.object(_CompiledNativeUnit, "call", side_effect=_NativeRuntimeFailure("simulated fault")):
            self.assertEqual(dispatch_revision(world, "fee", {"amount": 50}), Fraction(5))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            offer_jit_revision(world, "fee", "Let first (number) be 20% of the amount.\nThe answer is first.")

        orig_import = builtins.__import__

        def without_llvmlite(name, *args, **kwargs):
            if name == "llvmlite.binding" or name.startswith("llvmlite."):
                raise ImportError("llvmlite hidden")
            return orig_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=without_llvmlite):
            missing = compile_jit_callable(prog, "double")
        self.assertFalse(missing.is_native)
        self.assertIn("llvmlite", missing.status.reason)

        statuses = (*jit_statuses_for_world(world), missing.status)
        report = render_performance_report(
            mod, backend="llvm", optimize="O2", compiled=False, jit_statuses=statuses
        )
        self.assertIn("In-process native JIT", report)
        self.assertIn("Fell back to the interpreter", report)
        self.assertIn("simulated fault", report)
        self.assertIn("llvmlite", report)

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_step_budget_refuses_huge_loop_and_charges_identical_to_interpreter(self):
        huge_src = (
            "To spin a x (number), giving (number):\n"
            "  Let total be 0.\n"
            "  Repeat 1000000000000 times:\n"
            "    Set total to total + 1.\n"
            "  The answer is total.\n"
        )
        huge_prog = compile_source(huge_src, name="huge.english")
        c_huge = compile_jit_callable(huge_prog, "spin")
        self.assertFalse(c_huge.is_native)
        self.assertIn("100,000-step budget", c_huge.status.reason)

        loop_body = (
            "Let total be 0.\n"
            "Repeat 100 times:\n"
            "  Each time round, total is at least 0.\n"
            "  Set total to total + x.\n"
            "The answer is total."
        )
        w_interp, _ = _make_world(
            "sum steps", (("for", "x", "small"),), "number", loop_body,
            post_texts=("the answer is at least 0",),
            type_prelude="A small is a whole number between 0 and 100.",
        )
        w_native, _ = _make_world(
            "sum steps", (("for", "x", "small"),), "number", loop_body,
            post_texts=("the answer is at least 0",),
            type_prelude="A small is a whole number between 0 and 100.",
        )
        statuses = enable_world_jit(w_native, only_if_profitable=True)
        self.assertEqual(len(statuses), 1)
        self.assertTrue(statuses[0].native)

        def run_until_exhausted(world, budget):
            world.revision_fuel = budget
            completed = 0
            err_msg = None
            err_teach = None
            try:
                for _ in range(100):
                    val = dispatch_revision(world, "sum steps", {"x": 3})
                    self.assertEqual(val, Fraction(300))
                    completed += 1
            except EnglishError as error:
                err_msg = str(error)
                err_teach = getattr(error, "key", None)
            finally:
                remaining = world.revision_fuel
                world.revision_fuel = None
            return completed, remaining, err_msg, err_teach

        interp_res = run_until_exhausted(w_interp, 1000)
        native_res = run_until_exhausted(w_native, 1000)
        self.assertEqual(native_res, interp_res)
        self.assertEqual(native_res[0], 4)
        self.assertEqual(native_res[3], "loop_limit")
        self.assertIn("deterministic step allowance", native_res[2])
        self.assertTrue(any("step budget" in s.reason for s in jit_statuses_for_world(w_native)))

        outer_src = (
            "A small is a whole number between 0 and 100.\n"
            "To inner sum for a x (small), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb changes nothing.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is at least 0.\n"
            "  Let total be 0.\n"
            "  Repeat 100 times:\n"
            "    Each time round, total is at least 0.\n"
            "    Set total to total + x.\n"
            "  The answer is total.\n\n"
            "To outer driver for a x (small), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb changes nothing.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is at least 0.\n"
            "  Let total be 0.\n"
            "  Repeat 20 times:\n"
            "    Each time round, total is at least 0.\n"
            "    Let part be 0.\n"
            "    Inner sum for x and set part to the result.\n"
            "    Set total to total + part.\n"
            "  The answer is total.\n"
        )
        p_outer_i = compile_source(outer_src, name="outer_i.english")
        w_outer_i = p_outer_i.run(out=lambda _: None)
        p_outer_n = compile_source(outer_src, name="outer_n.english")
        w_outer_n = p_outer_n.run(out=lambda _: None)
        o_statuses = enable_world_jit(w_outer_n, only_if_profitable=True)
        by_name = {s.name: s for s in o_statuses}
        self.assertTrue(by_name["inner sum"].native)
        self.assertTrue(by_name["outer driver"].native)

        w_outer_i.revision_fuel = 10000
        w_outer_n.revision_fuel = 10000
        ans_i = dispatch_revision(w_outer_i, "outer driver", {"x": 2})
        ans_n = dispatch_revision(w_outer_n, "outer driver", {"x": 2})
        self.assertEqual(ans_n, ans_i)
        self.assertEqual(w_outer_n.revision_fuel, w_outer_i.revision_fuel)
        w_outer_i.revision_fuel = None
        w_outer_n.revision_fuel = None

        from englishscript import _revision

        old_fuel = _revision.REVISION_STEP_FUEL
        _revision.REVISION_STEP_FUEL = 1000
        try:
            with self.assertRaises(EnglishError) as err_i:
                dispatch_revision(w_outer_i, "outer driver", {"x": 2})
            with self.assertRaises(EnglishError) as err_n:
                dispatch_revision(w_outer_n, "outer driver", {"x": 2})
        finally:
            _revision.REVISION_STEP_FUEL = old_fuel
        self.assertEqual(str(err_n.exception), str(err_i.exception))
        self.assertEqual(err_n.exception.key, err_i.exception.key)
        self.assertEqual(err_n.exception.key, "loop_limit")

        branch_body = (
            "If x is more than 5:\n"
            "  Let y be x + 1.\n"
            "  The answer is y.\n"
            "Otherwise:\n"
            "  The answer is x."
        )
        w_b_interp, _ = _make_world("pick", (("for", "x", "number"),), "number", branch_body, pre_texts=("x is at least 0",), post_texts=("the answer is at least 0",))
        w_b_native, _ = _make_world("pick", (("for", "x", "number"),), "number", branch_body, pre_texts=("x is at least 0",), post_texts=("the answer is at least 0",))
        enable_world_jit(w_b_native)
        for arg in (10, 2):
            w_b_interp.revision_fuel = 100
            w_b_native.revision_fuel = 100
            r_i = dispatch_revision(w_b_interp, "pick", {"x": arg})
            r_n = dispatch_revision(w_b_native, "pick", {"x": arg})
            self.assertEqual(r_n, r_i)
            self.assertEqual(w_b_native.revision_fuel, w_b_interp.revision_fuel)
            w_b_interp.revision_fuel = None
            w_b_native.revision_fuel = None

    @unittest.skipUnless(HAS_LLVMLITE, "llvmlite is not installed")
    def test_auto_jit_skips_trivial_verbs_and_reports_reason(self):
        w_triv, _ = _make_world(
            "bump one", (("for", "x", "number"),), "number", "The answer is x + 1.",
            pre_texts=("x is at least 0",), post_texts=("the answer is at least 1",),
        )
        statuses = enable_world_jit(w_triv, only_if_profitable=True)
        self.assertEqual(len(statuses), 1)
        self.assertFalse(statuses[0].native)
        self.assertIn("too short to gain from native code", statuses[0].reason)
        self.assertEqual(_world_jit_state(w_triv).live_unit_count(), 0)
        self.assertEqual(dispatch_revision(w_triv, "bump one", {"x": 41}), Fraction(42))

        helper_prelude = (
            "To work out the loop sum (number) for a x (number):\n"
            "  This value works only when x is at least 0.\n"
            "  This value never fails.\n"
            "  By the end, the answer is at least 0.\n"
            "  Let total be 0.\n"
            "  Repeat 20 times:\n"
            "    Each time round, total is at least 0.\n"
            "    Set total to total + x.\n"
            "  The answer is total.\n"
        )
        w_helper, _ = _make_world(
            "call loop helper", (("for", "x", "number"),), "number",
            "The answer is the loop sum for x.",
            pre_texts=("x is at least 0",), post_texts=("the answer is at least 0",),
            type_prelude=helper_prelude,
        )
        h_statuses = enable_world_jit(w_helper, only_if_profitable=True)
        self.assertEqual(len(h_statuses), 1)
        self.assertTrue(h_statuses[0].native)
        self.assertEqual(dispatch_revision(w_helper, "call loop helper", {"x": 3}), Fraction(60))

    def test_startup_without_rewritable_verbs_imports_neither_jit_nor_llvmlite(self):
        import sys

        proc = subprocess.run(
            [
                sys.executable, "-X", "importtime", "-c",
                'from englishscript import compile_source; compile_source("Say 1 + 2.\\n").run(out=lambda _: None)',
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertNotIn("englishscript.native.jit", proc.stderr)
        self.assertNotIn("llvmlite", proc.stderr)

    @unittest.skipUnless(HAS_LLVMLITE and CLANG, "llvmlite and clang are required for CLI --emit-object test")
    def test_cli_emit_object_links_and_runs_and_refuses_source_alias(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from englishscript.native.cli import main as native_cli_main

        source_text = (
            "A score is a whole number between 0 and 100.\n"
            "Let x (score) be 12.\n"
            "Let y (score) be 30.\n"
            "Say x + y.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src_path = folder / "obj_cli.english"
            obj_path = folder / "obj_cli.o"
            src_path.write_text(source_text, encoding="utf-8")

            err_buf = StringIO()
            with redirect_stderr(err_buf):
                bad_rc = native_cli_main([str(src_path), "--emit-object", str(src_path)])
            self.assertEqual(bad_rc, 1)
            self.assertIn("overwrite the EnglishScript source", err_buf.getvalue())

            out_buf, err_buf = StringIO(), StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = native_cli_main([str(src_path), "--emit-object", str(obj_path), "--optimize", "O2"])
            self.assertEqual(rc, 0, err_buf.getvalue())
            self.assertIn("Wrote native object file", out_buf.getvalue())
            self.assertTrue(obj_path.is_file())

            harness = folder / "main.c"
            harness.write_text("extern void es_main(void);\nint main(void) { es_main(); return 0; }\n", encoding="utf-8")
            exe = folder / "obj_cli.bin"
            subprocess.run(
                [CLANG, str(obj_path), str(harness), str(RUNTIME_DIR / "es_rat.c"), "-o", str(exe)],
                check=True, capture_output=True, text=True,
            )
            run = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
            self.assertEqual(run.stdout.splitlines(), ["42"])


if __name__ == "__main__":
    unittest.main()
