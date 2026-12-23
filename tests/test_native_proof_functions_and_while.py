from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native.build import build_native
from englishscript.native.c11 import emit_c11
from englishscript.native.ir import analyze_i64_values, lower_callable_target, lower_program
from englishscript.native.llvm import emit_llvm
from englishscript.native.report import render_performance_report


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_cli_interpreter(source: str, name: str) -> tuple[int, str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.write_text(source, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", str(path)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )
        return proc.returncode, proc.stdout, proc.stderr


def _build_and_run_native(source: str, name: str, *, backend: str, use_proof_facts: bool, optimize: str = "O2", emit_functions: bool = True, prove: bool = True) -> tuple[int, str, str, str]:
    program = compile_source(source, name=name, prove=prove)
    module = lower_program(
        program,
        source_name=name,
        fold_constants=(optimize != "O0"),
        emit_functions=emit_functions,
        use_proof_facts=use_proof_facts,
    )
    code = emit_c11(module) if backend == "c11" else emit_llvm(module)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / f"{Path(name).stem}.{backend}.bin"
        build_native(module, exe, backend=backend, optimize=optimize)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
        return run.returncode, run.stdout, run.stderr, code


class NativeProofFunctionsAndWhileTests(unittest.TestCase):
    def test_works_only_when_facts_only_when_every_entry_is_guaranteed(self):
        proved_src = (
            "An integer is a whole number that is at least -1000000.\n"
            "To combine a top (integer) with a bottom (integer), giving (number):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  This verb works only when top is at least 0 and top is at most 1000 "
            "and bottom is at least 1 and bottom is at most 100.\n"
            "  Let s be top + bottom.\n"
            "  The answer is s / bottom.\n"
            "Let out1 be 0.\n"
            "Combine 20 with 4 and set out1 to the result.\n"
            "Let out2 be 0.\n"
            "Let d (integer) be 5.\n"
            "If d is at least 1 and d is at most 100:\n"
            "  Combine 30 with d and set out2 to the result.\n"
            "Say out1.\n"
            "Say out2.\n"
        )
        prog = compile_source(proved_src, name="proved_fn.english")
        mod_on = lower_program(prog, source_name="proved_fn.english", emit_functions=True, use_proof_facts=True)
        mod_off = lower_program(prog, source_name="proved_fn.english", emit_functions=True, use_proof_facts=False)
        fn_on = next(fn for fn in mod_on.functions if fn.name == "combine")
        fn_off = next(fn for fn in mod_off.functions if fn.name == "combine")
        self.assertTrue(fn_on.param_intervals)
        self.assertEqual(fn_off.param_intervals, ())
        ll_on = emit_llvm(mod_on)
        ll_off = emit_llvm(mod_off)
        fn_ll_on = ll_on.split("define ptr @es_verb_combine(", 1)[1].split("\n}\n", 1)[0]
        fn_ll_off = ll_off.split("define ptr @es_verb_combine(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("add nsw nuw i64", fn_ll_on)
        self.assertNotIn("@es_rat_add(", fn_ll_on)
        self.assertNotIn("@es_rat_divide(", fn_ll_on)
        self.assertIn("@es_rat_add(", fn_ll_off)
        self.assertIn("@es_rat_divide(", fn_ll_off)
        c_on = emit_c11(mod_on)
        fn_c_on = c_on.split("static bool es_fn_verb_combine(", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("es_rat_add(", fn_c_on)
        self.assertNotIn("es_rat_divide(", fn_c_on)

        report = render_performance_report(mod_on, backend="llvm", optimize="O2", compiled=False, program=prog)
        self.assertIn('In "combine"', report)
        self.assertIn("works only when", report)

        rc_i, out_i, _ = _run_cli_interpreter(proved_src, "proved_fn.english")
        self.assertEqual(rc_i, 0)
        for backend in ("c11", "llvm"):
            for facts_on in (True, False):
                rc, out, err, _ = _build_and_run_native(
                    proved_src, "proved_fn.english", backend=backend, use_proof_facts=facts_on
                )
                self.assertEqual(rc, 0, f"{backend} facts={facts_on}: {err}")
                self.assertEqual(out, out_i)

        partial_src = (
            "An integer is a whole number that is at least -1000000.\n"
            "To combine a top (integer) with a bottom (integer), giving (number):\n"
            "  This verb works only when top is at least 0 and top is at most 1000 "
            "and bottom is at least 1 and bottom is at most 100.\n"
            "  Let s be top + bottom.\n"
            "  The answer is s / bottom.\n"
            "Let out1 be 0.\n"
            "Combine 20 with 4 and set out1 to the result.\n"
            "Let bad (integer) be 0.\n"
            "Let out2 be 0.\n"
            "Combine 20 with bad and set out2 to the result.\n"
            "Say out2.\n"
        )
        partial_prog = compile_source(partial_src, name="partial_fn.english", prove=False)
        mod_partial = lower_program(partial_prog, source_name="partial_fn.english", emit_functions=True, use_proof_facts=True)
        fn_partial = next(fn for fn in mod_partial.functions if fn.name == "combine")
        self.assertEqual(fn_partial.param_intervals, ())
        ll_partial = emit_llvm(mod_partial)
        fn_ll_partial = ll_partial.split("define ptr @es_verb_combine(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("@es_rat_add(", fn_ll_partial)
        self.assertIn("@es_rat_divide(", fn_ll_partial)
        self.assertNotIn("add nsw nuw i64", fn_ll_partial)
        for backend in ("c11", "llvm"):
            for facts_on in (True, False):
                rc, _out, err, _ = _build_and_run_native(
                    partial_src, "partial_fn.english", backend=backend, use_proof_facts=facts_on, prove=False
                )
                self.assertEqual(rc, 1)
                self.assertIn("I can't divide by zero.", err)

        standalone_src = (
            "To split a top (number) by a bottom (number), giving (number):\n"
            "  This verb works only when bottom is at least 1 and bottom is at most 100.\n"
            "  The answer is top / bottom.\n"
        )
        st_prog = compile_source(standalone_src, name="standalone.english")
        mod_unchecked, entry_u = lower_callable_target(st_prog, "split", caller_checked_preconditions=False)
        fn_u = next(fn for fn in mod_unchecked.functions if fn.id == entry_u)
        self.assertEqual(fn_u.param_intervals, ())
        self.assertTrue(any(ins.opcode == "fail" for blk in fn_u.blocks for ins in blk.instructions))
        mod_checked, entry_c = lower_callable_target(st_prog, "split", caller_checked_preconditions=True)
        fn_c = next(fn for fn in mod_checked.functions if fn.id == entry_c)
        self.assertTrue(fn_c.param_intervals)
        self.assertFalse(any(ins.opcode == "fail" for blk in fn_c.blocks for ins in blk.instructions))

    def test_permanent_property_rules_emit_invariant_load_readonly_and_range_facts(self):
        source = (
            "A divisor is a whole number between 1 and 100.\n"
            "A score is a whole number between 0 and 1000.\n"
            "An item has a permanent factor (divisor) and a value (score).\n"
            "An item's factor is always at least 1.\n"
            "An item's value is never less than 0.\n"
            "To inspect an item with a bonus (divisor), giving (number):\n"
            "  This verb changes nothing.\n"
            "  Let total be 0.\n"
            "  Repeat 10 times:\n"
            "    Each time round, total is at least 0.\n"
            "    Set total to total + the item's factor + bonus.\n"
            "  The answer is total / the item's factor.\n"
            "To raise an item by a step (divisor):\n"
            "  Set the item's value to step.\n"
            "There is an item called Box whose factor is 4 and whose value is 12.\n"
            "Let out be 0.\n"
            "Inspect Box with 2 and set out to the result.\n"
            "Raise Box by 25.\n"
            "Say out.\n"
            "Say Box's value.\n"
        )
        prog = compile_source(source, name="perm_prop.english")
        mod_on = lower_program(prog, source_name="perm_prop.english", emit_functions=True, use_proof_facts=True)
        mod_off = lower_program(prog, source_name="perm_prop.english", emit_functions=True, use_proof_facts=False)
        ll_on = emit_llvm(mod_on)
        ll_off = emit_llvm(mod_off)
        c_on = emit_c11(mod_on)

        inspect_on = next(fn for fn in mod_on.functions if fn.name == "inspect")
        raise_on = next(fn for fn in mod_on.functions if fn.name == "raise")
        self.assertIn(("p0", ("readonly", "nonnull")), inspect_on.param_attrs)
        self.assertIn(("p0", ("nonnull",)), raise_on.param_attrs)
        self.assertNotIn(("p0", ("readonly", "nonnull")), raise_on.param_attrs)

        inspect_ll_on = ll_on.split("define ptr @es_verb_inspect(", 1)[1].split("\n}\n", 1)[0]
        inspect_ll_off = ll_off.split("define ptr @es_verb_inspect(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("ptr readonly nonnull %es.v.0", ll_on)
        self.assertIn("!invariant.load", inspect_ll_on)
        self.assertIn("!range !", inspect_ll_on)
        self.assertIn("add nsw nuw i64", inspect_ll_on)
        self.assertNotIn("@es_rat_add(", inspect_ll_on)
        self.assertNotIn("@es_rat_divide(", inspect_ll_on)
        self.assertNotIn("!invariant.load", inspect_ll_off)
        self.assertIn("@es_rat_add(", inspect_ll_off)
        self.assertIn("@es_rat_divide(", inspect_ll_off)
        self.assertIn("const es_kind_item_t * es_arg_0", c_on)

        report = render_performance_report(mod_on, backend="llvm", optimize="O2", compiled=False, program=prog)
        self.assertIn("read-only", report)
        self.assertIn("!invariant.load", report)

        rc_i, out_i, _ = _run_cli_interpreter(source, "perm_prop.english")
        self.assertEqual(rc_i, 0)
        for backend in ("c11", "llvm"):
            for facts_on in (True, False):
                rc, out, err, _ = _build_and_run_native(
                    source, "perm_prop.english", backend=backend, use_proof_facts=facts_on
                )
                self.assertEqual(rc, 0, f"{backend} facts={facts_on}: {err}")
                self.assertEqual(out, out_i)

    def test_late_property_rule_does_not_leak_backward_into_earlier_function(self):
        source = (
            "An item has a permanent factor (number) and a value (number).\n"
            "To read an item, giving (number):\n"
            "  The answer is the item's value / the item's factor.\n"
            "There is an item called Box whose factor is 2 and whose value is 10.\n"
            "Let out be 0.\n"
            "Read Box and set out to the result.\n"
            "An item's factor is never 0.\n"
            "Say out.\n"
        )
        prog = compile_source(source, name="late_rule.english")
        mod = lower_program(prog, source_name="late_rule.english", emit_functions=True, use_proof_facts=True)
        fn_read = next(fn for fn in mod.functions if fn.name == "read")
        _, _, nz = analyze_i64_values(fn_read, kind_layouts={k.name: k for k in mod.kinds})
        self.assertEqual(nz, {})
        ll = emit_llvm(mod)
        fn_ll = ll.split("define ptr @es_verb_read(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("@es_rat_divide(", fn_ll)

    def test_while_loop_with_and_without_proved_measure(self):
        proved_while = (
            "A count is a whole number between 0 and 100.\n"
            "To sum down from a start (count), giving (number):\n"
            "  This verb changes nothing.\n"
            "  This verb never fails.\n"
            "  Let n be start.\n"
            "  Let total be 0.\n"
            "  While n is more than 0:\n"
            "    Each time round, n is at least 0.\n"
            "    Each time round, total is at least 0.\n"
            "    Each time round, n gets smaller.\n"
            "    Set total to total + n.\n"
            "    Set n to n - 1.\n"
            "  The answer is total.\n"
            "Let ans be 0.\n"
            "Sum down from 20 and set ans to the result.\n"
            "Say ans.\n"
        )
        prog = compile_source(proved_while, name="while_proved.english")
        mod_on = lower_program(prog, source_name="while_proved.english", emit_functions=True, use_proof_facts=True)
        mod_off = lower_program(prog, source_name="while_proved.english", emit_functions=True, use_proof_facts=False)
        fn_on = next(fn for fn in mod_on.functions if fn.name == "sum down")
        fn_off = next(fn for fn in mod_off.functions if fn.name == "sum down")
        self.assertIn("willreturn", fn_on.attributes)
        self.assertNotIn("willreturn", fn_off.attributes)
        ll_on = emit_llvm(mod_on)
        ll_off = emit_llvm(mod_off)
        fn_ll_on = ll_on.split("define i64 @es_verb_sum_down(", 1)[1].split("\n}\n", 1)[0]
        fn_ll_off = ll_off.split("define ptr @es_verb_sum_down(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("add nsw nuw i64", fn_ll_on)
        self.assertIn("sub nsw i64", fn_ll_on)
        self.assertNotIn("@es_rat_add(", fn_ll_on)
        self.assertNotIn("@es_rat_subtract(", fn_ll_on)
        self.assertIn("@es_rat_add(", fn_ll_off)
        self.assertIn("@es_rat_subtract(", fn_ll_off)

        rc_i, out_i, _ = _run_cli_interpreter(proved_while, "while_proved.english")
        self.assertEqual(rc_i, 0)
        self.assertEqual(out_i.strip(), "210")
        for backend in ("c11", "llvm"):
            for facts_on in (True, False):
                rc, out, err, _ = _build_and_run_native(
                    proved_while, "while_proved.english", backend=backend, use_proof_facts=facts_on
                )
                self.assertEqual(rc, 0, f"{backend} facts={facts_on}: {err}")
                self.assertEqual(out, out_i)

        unproved_while = (
            "To unproved sum from a start (number), giving (number):\n"
            "  This verb changes nothing.\n"
            "  Let n be start.\n"
            "  Let total be 0.\n"
            "  While n is more than 0:\n"
            "    Set total to total + n.\n"
            "    Set n to n - 1.\n"
            "  The answer is total.\n"
            "Let ans be 0.\n"
            "Unproved sum from 10 and set ans to the result.\n"
            "Say ans.\n"
        )
        uprog = compile_source(unproved_while, name="while_unproved.english")
        umod = lower_program(uprog, source_name="while_unproved.english", emit_functions=True, use_proof_facts=True)
        ufn = next(fn for fn in umod.functions if fn.name == "unproved sum")
        self.assertNotIn("willreturn", ufn.attributes)
        ull = emit_llvm(umod)
        self.assertIn("@es_rat_add(", ull)
        for backend in ("c11", "llvm"):
            rc, out, err, _ = _build_and_run_native(
                unproved_while, "while_unproved.english", backend=backend, use_proof_facts=True
            )
            self.assertEqual(rc, 0, f"{backend}: {err}")
            self.assertEqual(out.strip(), "55")

    def test_broken_conditions_stop_with_same_message_and_exit_code_facts_on_and_off(self):
        cases = [
            (
                "broken_refinement.english",
                "A score is a whole number between 0 and 100.\n"
                "Let x be 50.\n"
                "Set x to x + 100.\n"
                "Let y (score) be x.\n"
                "Say y.\n",
                "150 does not fit a score: must be a whole number between 0 and 100.",
            ),
            (
                "broken_div_zero.english",
                "Let x be 10.\n"
                "Let y be 0.\n"
                "Say x / y.\n",
                "I can't divide by zero.",
            ),
            (
                "broken_perm_rule_create.english",
                "An item has a permanent factor (number) and a value (number).\n"
                "An item's factor is never 0.\n"
                "There is an item called Box whose factor is 0 and whose value is 10.\n"
                "Say Box's value / Box's factor.\n",
                'Box would break a rule: "An item\'s factor is never 0."',
            ),
            (
                "broken_mutable_rule_set.english",
                "An item has a permanent factor (number) and a value (number).\n"
                "An item's factor is never 0.\n"
                "An item's value is never less than 0.\n"
                "There is an item called Box whose factor is 2 and whose value is 10.\n"
                "Say Box's value.\n"
                "Set Box's value to -5.\n"
                "Say Box's value.\n",
                'That would break a rule: "An item\'s value is never less than 0."',
            ),
            (
                "broken_while_div_zero.english",
                "Let n be 3.\n"
                "While n is at least 0:\n"
                "  Say 12 / n.\n"
                "  Set n to n - 1.\n",
                "I can't divide by zero.",
            ),
        ]
        for fname, source, expected_msg in cases:
            rc_i, out_i, err_i = _run_cli_interpreter(source, fname)
            self.assertEqual(rc_i, 1, f"interpreter unexpectedly succeeded on {fname}")
            self.assertIn(expected_msg, err_i)
            for backend in ("c11", "llvm"):
                for facts_on in (True, False):
                    rc, out, err, _ = _build_and_run_native(
                        source, fname, backend=backend, use_proof_facts=facts_on
                    )
                    self.assertEqual(rc, rc_i, f"{fname} {backend} facts={facts_on} exit mismatch")
                    self.assertEqual(out, out_i, f"{fname} {backend} facts={facts_on} stdout mismatch")
                    self.assertIn(expected_msg, err, f"{fname} {backend} facts={facts_on} stderr={err!r}")

    def test_uncalled_or_partially_checked_caller_does_not_leak_works_only_when_facts(self):
        source = (
            "An integer is a whole number that is at least -1000000.\n"
            "To combine a top (integer) with a bottom (integer), giving (number):\n"
            "  This verb works only when top is at least 0 and top is at most 1000 "
            "and bottom is at least 1 and bottom is at most 100.\n"
            "  Let s be top + bottom.\n"
            "  The answer is s / bottom.\n"
            "To relay a value (integer), giving (number):\n"
            "  Let r be 0.\n"
            "  Combine 20 with value and set r to the result.\n"
            "  The answer is r.\n"
            "Let out1 be 0.\n"
            "Combine 20 with 4 and set out1 to the result.\n"
            "Say out1.\n"
        )
        prog = compile_source(source, name="partial_caller.english", prove=False)
        mod = lower_program(prog, source_name="partial_caller.english", emit_functions=True, use_proof_facts=True)
        fn = next(f for f in mod.functions if f.name == "combine")
        self.assertEqual(fn.param_intervals, ())
        ll = emit_llvm(mod)
        fn_ll = ll.split("define ptr @es_verb_combine(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("@es_rat_add(", fn_ll)
        self.assertIn("@es_rat_divide(", fn_ll)

    def test_broken_works_only_when_on_revision_matches_interpreter(self):
        from englishscript._revision import dispatch_revision, initialize_revisions, seal_contract
        from englishscript.native.jit import enable_world_jit, jit_statuses_for_world
        from englishscript.pgre import VerbSlot, verify_candidate_rewrite
        from englishscript.runtime import World

        params = (("for", "top", "number"), ("by", "bottom", "number"))
        contract = seal_contract(
            "split",
            params,
            "number",
            pre_texts=("bottom is at least 1 and bottom is at most 100",),
            post_texts=(),
        )
        body = "The answer is top / bottom."
        impl, err = verify_candidate_rewrite(VerbSlot("split", contract, {}, 1), body)
        self.assertIsNone(err)
        w_interp = World(out=lambda _t: None)
        _, err = initialize_revisions(w_interp, contract, impl)
        self.assertIsNone(err)
        w_jit = World(out=lambda _t: None)
        _, err = initialize_revisions(w_jit, contract, impl)
        self.assertIsNone(err)
        enable_world_jit(w_jit)
        statuses = jit_statuses_for_world(w_jit)
        self.assertTrue(statuses)

        for top, bottom in ((Fraction(20), Fraction(4)), (Fraction(20), Fraction(0)), (Fraction(20), Fraction(150))):
            w_interp.revision_fuel = 100000
            w_jit.revision_fuel = 100000
            try:
                r_i = ("ok", dispatch_revision(w_interp, "split", {"top": top, "bottom": bottom}))
            except EnglishError as exc:
                r_i = ("err", exc.key, str(exc))
            try:
                r_j = ("ok", dispatch_revision(w_jit, "split", {"top": top, "bottom": bottom}))
            except EnglishError as exc:
                r_j = ("err", exc.key, str(exc))
            self.assertEqual(r_j, r_i, f"mismatch for top={top} bottom={bottom}")
            self.assertEqual(w_jit.revision_fuel, w_interp.revision_fuel)


if __name__ == "__main__":
    unittest.main()
