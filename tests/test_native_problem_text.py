from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.build import build_native
from englishscript.native.c11 import emit_c11
from englishscript.native.ir import lower_program
from englishscript.native.llvm import emit_llvm


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_interpreter(path: Path) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "-m", "englishscript", str(path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _build_and_run_path(
    path: Path,
    source: str,
    *,
    backend: str,
    use_proof_facts: bool,
    optimize: str = "O2",
    emit_functions: bool = True,
    prove: bool = True,
) -> tuple[int, str, str, str]:
    program = compile_source(source, name=str(path), prove=prove)
    module = lower_program(
        program,
        source_name=str(path),
        fold_constants=(optimize != "O0"),
        emit_functions=emit_functions,
        use_proof_facts=use_proof_facts,
    )
    code = emit_c11(module) if backend == "c11" else emit_llvm(module)
    exe = path.parent / f"{path.stem}.{backend}.{int(use_proof_facts)}.bin"
    build_native(module, exe, backend=backend, optimize=optimize)
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    return run.returncode, run.stdout, run.stderr, code


class NativeProblemTextTests(unittest.TestCase):
    def _assert_exact_parity(
        self,
        fname: str,
        source: str,
        *,
        expected_rc: int = 1,
        emit_functions: bool = True,
        prove: bool = True,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / fname
            path.write_text(source, encoding="utf-8")
            rc_i, out_i, err_i = _run_interpreter(path)
            self.assertEqual(rc_i, expected_rc, f"{fname}: interpreter rc={rc_i}, err={err_i!r}")
            for backend in ("c11", "llvm"):
                for facts_on in (True, False):
                    rc, out, err, _ = _build_and_run_path(
                        path,
                        source,
                        backend=backend,
                        use_proof_facts=facts_on,
                        emit_functions=emit_functions,
                        prove=prove,
                    )
                    self.assertEqual(rc, rc_i, f"{fname} {backend} facts={facts_on} rc mismatch")
                    self.assertEqual(out, out_i, f"{fname} {backend} facts={facts_on} stdout mismatch")
                    self.assertEqual(err, err_i, f"{fname} {backend} facts={facts_on} stderr mismatch")

    def test_exact_problem_text_across_all_scalar_failure_modes(self):
        cases = [
            (
                "div_zero_top.english",
                "Let x be 10.\n"
                "Let y be 0.\n"
                "Say x / y.\n",
            ),
            (
                "div_zero_nested_verbs.english",
                "To inner a top (number) by a bottom (number), giving (number):\n"
                "  The answer is top / bottom.\n"
                "To outer a n (number), giving (number):\n"
                "  Inner n by 0 and let r be the result.\n"
                "  The answer is r.\n"
                "Outer 12 and let ans be the result.\n"
                "Say ans.\n",
            ),
            (
                "div_zero_inlined_verb.english",
                "To show ratio for a x (number) over a y (number):\n"
                "  Say x / y.\n"
                "Show ratio for 10 over 0.\n",
            ),
            (
                "refinement_out_of_range_commas.english",
                "A score is a whole number between 0 and 100.\n"
                "Let x be 500.\n"
                "Set x to x + 1000.\n"
                "Let y (score) be x.\n"
                "Say y.\n",
            ),
            (
                "refinement_non_whole.english",
                "A score is a whole number between 0 and 100.\n"
                "Let x be 7 / 2.\n"
                "Let y (score) be x.\n"
                "Say y.\n",
            ),
            (
                "create_breaks_rule.english",
                "An item has a permanent factor (number) and a value (number).\n"
                "An item's factor is never 0.\n"
                "There is an item called Box whose factor is 0 and whose value is 10.\n"
                "Say Box's value.\n",
            ),
            (
                "set_field_breaks_rule_public_in_verb.english",
                "An item has a permanent factor (number) and a value (number).\n"
                "An item's factor is never 0.\n"
                "An item's value is never less than 0.\n"
                "To lower an item by a delta (number):\n"
                "  Set the item's value to the item's value - delta.\n"
                "There is an item called Box whose factor is 2 and whose value is 10.\n"
                "Say Box's value.\n"
                "Lower Box by 15.\n"
                "Say Box's value.\n",
            ),
            (
                "set_field_breaks_rule_private.english",
                "An item has a permanent factor (number) and a private value (number).\n"
                "An item's factor is never 0.\n"
                "An item's value is never less than 0.\n"
                "There is an item called Box whose factor is 2 and whose value is 10.\n"
                "Set Box's value to -5.\n"
                "Say Box's factor.\n",
            ),
            (
                "repeat_negative.english",
                "To loop a n (number), giving (number):\n"
                "  Let total be 0.\n"
                "  Repeat n times:\n"
                "    Set total to total + 1.\n"
                "  The answer is total.\n"
                "Loop -3 and let out be the result.\n"
                "Say out.\n",
            ),
            (
                "repeat_fractional.english",
                "To loop a n (number), giving (number):\n"
                "  Let total be 0.\n"
                "  Repeat n times:\n"
                "    Set total to total + 1.\n"
                "  The answer is total.\n"
                "Loop 5 / 2 and let out be the result.\n"
                "Say out.\n",
            ),
            (
                "while_loop_limit.english",
                "Let n be 1.\n"
                "While n is more than 0:\n"
                "  Set n to n + 1.\n"
                "Say n.\n",
            ),
            (
                "money_div_zero.english",
                "Let budget be $10.00.\n"
                "Let people be 0.\n"
                "Say budget / people.\n",
            ),
        ]
        for fname, source in cases:
            with self.subTest(case=fname):
                self._assert_exact_parity(
                    fname,
                    source,
                    expected_rc=1,
                    emit_functions=(fname != "div_zero_inlined_verb.english"),
                )

    def test_value_returning_verb_with_dynamic_repeat_and_permanent_property(self):
        source = (
            "A rate has a permanent step (number).\n"
            "There is a rate called Slow whose step is 3.\n"
            "To count a limit (number) with a pace (rate), giving (number):\n"
            "  This verb works only when the limit is at least 1.\n"
            "  Let the total be 0.\n"
            "  Repeat the limit times:\n"
            "    Add the pace's step to the total.\n"
            "  The answer is the total.\n"
            "Count 1000 with Slow and let x be the result.\n"
            "Say x.\n"
        )
        self._assert_exact_parity("p125_count.english", source, expected_rc=0, emit_functions=False)

        bad_source = (
            "A rate has a permanent step (number).\n"
            "There is a rate called Slow whose step is 3.\n"
            "To count a limit (number) with a pace (rate), giving (number):\n"
            "  This verb works only when the limit is at least 1.\n"
            "  Let the total be 0.\n"
            "  Repeat the limit times:\n"
            "    Add the pace's step to the total.\n"
            "  The answer is the total.\n"
            "Count 2.5 with Slow and let x be the result.\n"
            "Say x.\n"
        )
        self._assert_exact_parity("p125_bad_fraction.english", bad_source, expected_rc=1, emit_functions=False)

    def test_void_verb_with_stop_returns_to_caller_not_exiting_main(self):
        source = (
            "To count:\n"
            "  Say 1.\n"
            "  Stop.\n"
            "  Say 2.\n"
            "Count.\n"
            "Say 3.\n"
        )
        self._assert_exact_parity("void_stop.english", source, expected_rc=0, emit_functions=False)

    def test_text_returning_verb_does_not_destroy_string_result_in_llvm(self):
        source = (
            "Use structured English.\n"
            "To choose label for a value (number), giving (text):\n"
            '  If the value is at least 2, answer "first".\n'
            '  If the value is at least 1, answer "second".\n'
            '  The answer is "fallback".\n'
            "Choose label for 3 and let one be the result.\n"
            "Choose label for 1 and let two be the result.\n"
            "Choose label for 0 and let three be the result.\n"
            "Say one.\n"
            "Say two.\n"
            "Say three.\n"
        )
        self._assert_exact_parity("text_return_verb.english", source, expected_rc=0, emit_functions=False)

    def test_proved_fast_path_emits_no_trace_or_problem_calls(self):
        source = (
            "A count is a whole number between 0 and 1000.\n"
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
            "Sum down from 100 and set ans to the result.\n"
            "Say ans.\n"
        )
        prog = compile_source(source, name="fast_path.english")
        mod = lower_program(prog, source_name="fast_path.english", emit_functions=True, use_proof_facts=True)
        ll = emit_llvm(mod)
        c = emit_c11(mod)
        self.assertNotIn("@es_trace_push", ll)
        self.assertNotIn("@es_problem_fail", ll)
        self.assertNotIn("es_trace_push", c)
        self.assertNotIn("es_report_problem", c)
        fn = next(f for f in mod.functions if f.name == "sum down")
        self.assertIn("willreturn", fn.attributes)


if __name__ == "__main__":
    unittest.main()
