import os
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native._c_runtime import runtime_sources
from englishscript.native._parallel_loops import parallel_loop
from englishscript.native.c_program import CProgram, build_c_program, emit_c_program
from englishscript.prover import SLoop, SOpaque


def _run_interpreter(source: str, source_name: str = "program.english") -> tuple[int, str, str]:
    program = compile_source(source)
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    try:
        program.run(out=stdout_lines.append, err=stderr_lines.append)
    except EnglishError as exc:
        err_text = "\n" + exc.render(source_name)
        if not err_text.endswith("\n"):
            err_text += "\n"
        out_text = "".join(line + "\n" for line in stdout_lines)
        return (1, out_text, "".join(line + "\n" for line in stderr_lines) + err_text)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        out_text = "".join(line + "\n" for line in stdout_lines)
        err_text = "".join(line + "\n" for line in stderr_lines)
        return (code, out_text, err_text)
    out_text = "".join(line + "\n" for line in stdout_lines)
    err_text = "".join(line + "\n" for line in stderr_lines)
    return (0, out_text, err_text)


def _has_c_program_hook() -> bool:
    return hasattr(CProgram, "statement_SOpaque")


def _extract_first_each_loop(program):
    for st in program.steps:
        sym = getattr(st, "sym", None)
        if isinstance(sym, SLoop) and sym.kind == "each":
            return sym, getattr(st, "line", None)
        if isinstance(sym, SOpaque) and getattr(sym, "loop", None) is not None:
            return sym.loop, getattr(st, "line", None)
    return None, None


class ParallelLoopAnalysisTests(unittest.TestCase):
    """Direct unit tests of parallel_loop eligibility and refusal checks."""

    def _try_parallel(self, source: str) -> tuple[bool, list[str]]:
        program = compile_source(source)
        gen = CProgram(program, "program.english")
        gen.survey()
        from englishscript.native.c_program import Function
        gen.now = Function({})
        loop_sym, line = _extract_first_each_loop(program)
        self.assertIsNotNone(loop_sym)
        gen.now.line = line
        before_lines = list(gen.now.lines)
        before_decls = len(gen.declarations)
        before_funcs = len(gen.functions)
        accepted = parallel_loop(gen, loop_sym, line, "v[0]")
        if not accepted:
            self.assertEqual(gen.now.lines, before_lines)
            self.assertEqual(len(gen.declarations), before_decls)
            self.assertEqual(len(gen.functions), before_funcs)
        return accepted, gen.now.lines

    def test_accepts_independent_for_each_loop(self):
        src = '''An item has a price (number) and a tax (number).
An item can be exempt.
There is an item called Alpha whose price is 10 and whose tax is 0.
Let factor be 2.
Let total be 0.
For each item:
  If the item is exempt:
    Set the item's tax to 0.
  Otherwise:
    Set the item's tax to the item's price * factor / 10.
  Add the item's tax to total.
'''
        accepted, lines = self._try_parallel(src)
        self.assertTrue(accepted)
        joined = "\n".join(lines)
        self.assertIn("es_pool_choose_workers", joined)
        self.assertIn("es_pool_run_force", joined)

    def test_refuses_ineligible_loops_without_emitting_code(self):
        cases = {
            "output_in_body": '''An item has a price (number).
There is an item called Alpha whose price is 10.
For each item:
  Say the item's price.
''',
            "outer_read_and_write": '''An item has a price (number).
There is an item called Alpha whose price is 10.
Let running be 1.
For each item:
  Set the item's price to running.
  Add 1 to running.
''',
            "rule_reading_outer_value": '''A cap has a limit (number).
There is a cap called Top whose limit is 100.
Let ceiling always be Top's limit.
An item has a price (number).
An item's price is never more than ceiling.
There is an item called Alpha whose price is 10.
For each item:
  Set the item's price to the item's price + 1.
''',
            "verb_call_in_body": '''An item has a price (number).
There is an item called Alpha whose price is 10.
To bump an x (item):
  Set x's price to x's price + 1.
For each item:
  Bump the item.
''',
            "outer_stop_repeating": '''An item has a price (number).
There is an item called Alpha whose price is 10.
For each item:
  If the item's price is more than 5:
    Stop repeating.
  Set the item's price to 0.
''',
            "double_write_with_rule": '''An item has a price (number).
An item's price is never less than 0.
There is an item called Alpha whose price is 10.
For each item:
  Set the item's price to -5.
  Set the item's price to 10.
''',
            "recursive_workout": '''An item has a price (number).
There is an item called Alpha whose price is 5.
To work out the fact (number) of a n (number):
  If n is at most 1:
    The answer is 1.
  The answer is n * the fact of (n - 1).
For each item:
  Set the item's price to the fact of the item's price.
''',
        }
        for label, src in cases.items():
            with self.subTest(case=label):
                accepted, _ = self._try_parallel(src)
                self.assertFalse(accepted, f"Expected parallel_loop to refuse {label}")

    def test_refuses_rule_reading_another_thing_directly(self):
        src = '''A cap has a limit (number).
There is a cap called Top whose limit is 100.
An item has a price (number).
An item's price is never less than 0.
There is an item called Alpha whose price is 10.
For each item:
  Set the item's price to the item's price + 1.
'''
        from englishscript.prover import SCmp, SConst, SField, SVar
        program = compile_source(src)
        kind = program.compiler.kinds["item"]
        kind.rules[0].sym = SCmp(
            "<=",
            SField(SVar("item", "item", "item"), "price", "number"),
            SField(SConst(0, "cap"), "limit", "number"),
        )
        gen = CProgram(program, "program.english")
        gen.survey()
        from englishscript.native.c_program import Function
        gen.now = Function({})
        loop_sym, line = _extract_first_each_loop(program)
        gen.now.line = line
        self.assertFalse(parallel_loop(gen, loop_sym, line, "v[0]"))
        self.assertEqual(gen.now.lines, [])


@unittest.skipUnless(_has_c_program_hook(), "c_program.py parallel_loop hook not yet applied")
class ParallelLoopEndToEndTests(unittest.TestCase):
    """End-to-end native C tests comparing 1, 2, and 16 workers against the Python interpreter."""

    def _assert_matches_interpreter(
        self,
        source: str,
        *,
        expect_parallel: bool = True,
        workers: tuple[int, ...] = (1, 2, 16),
    ):
        py_rc, py_out, py_err = _run_interpreter(source)
        program = compile_source(source)
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "prog"
            build = build_c_program(program, exe, source_name="program.english")
            if expect_parallel:
                self.assertIn("es_pool_run_force", build.source)
            else:
                self.assertNotIn("es_pool_run_force", build.source)
            for w in workers:
                env = dict(os.environ, ES_WORKERS=str(w))
                res = subprocess.run([str(exe)], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(res.returncode, py_rc, f"rc mismatch at ES_WORKERS={w}: err={res.stderr!r} py_err={py_err!r}")
                self.assertEqual(res.stdout, py_out, f"stdout mismatch at ES_WORKERS={w}")
                self.assertEqual(res.stderr, py_err, f"stderr mismatch at ES_WORKERS={w}")

    def test_for_each_at_same_time_and_plain_with_workouts_adjectives_repeat_and_money(self):
        src = '''An order has a price (money), a qty (number), and a total (money).
An order can be rush.
To work out the tier (number) of a q (number):
  Let acc be q.
  Repeat 3 times:
    Set acc to acc + 1.
  The answer is acc.

Let k be 0.
Repeat 40 times:
  Add 1 to k.
  Let o be a new order whose price is $10 + $1 * k, whose qty is k, and whose total is $0.
  If k is divisible by 3:
    Now o is rush.

Let grand be $0.
For each order at the same time:
  Let mult be the tier of the order's qty.
  If the order is rush:
    Set the order's total to the order's price * mult + $5.
  Otherwise:
    Set the order's total to the order's price * mult.
  Add the order's total to grand.

Let check be $0.
For each order:
  Set the order's total to the order's total - $1.
  Add the order's total to check.

Say grand.
Say check.
'''
        self._assert_matches_interpreter(src, expect_parallel=True)

    def test_fallback_duplicate_in_list(self):
        src = '''An item has a value (number).
There is an item called Alpha whose value is 10.
There is an item called Beta whose value is 20.
Let xs be a list of Alpha, Beta, Alpha.
Let total be 0.
For each x in xs:
  Set x's value to x's value * 2 + 1.
  Add x's value to total.
Say Alpha's value.
Say Beta's value.
Say total.
'''
        self._assert_matches_interpreter(src, expect_parallel=True)

    def test_fallback_rule_broken_at_item_3_uncaught_and_caught(self):
        uncaught = '''An item has a price (number) and a cut (number).
An item's price is never less than 0.
There is an item called One whose price is 10 and whose cut is 2.
There is an item called Two whose price is 10 and whose cut is 5.
There is an item called Three whose price is 10 and whose cut is 10.
There is an item called Four whose price is 10 and whose cut is 15.
There is an item called Five whose price is 10 and whose cut is 1.
Let total be 0.
For each item at the same time:
  Set the item's price to the item's price - the item's cut.
  Add the item's price to total.
Say total.
'''
        self._assert_matches_interpreter(uncaught, expect_parallel=True)

        caught = '''An item has a price (number) and a cut (number).
An item's price is never less than 0.
There is an item called One whose price is 10 and whose cut is 2.
There is an item called Two whose price is 10 and whose cut is 5.
There is an item called Three whose price is 10 and whose cut is 10.
There is an item called Four whose price is 10 and whose cut is 15.
There is an item called Five whose price is 10 and whose cut is 1.
Let total be 0.
Try:
  For each item at the same time:
    Set the item's price to the item's price - the item's cut.
    Add the item's price to total.
If that fails:
  Say "caught".
Say One's price.
Say Four's price.
Say total.
'''
        self._assert_matches_interpreter(caught, expect_parallel=True)

    def test_fallback_division_by_zero_in_middle(self):
        src = '''An item has a num (number), a den (number), and a out (number).
Let k be 0.
Repeat 12 times:
  Add 1 to k.
  Let d be k - 6.
  Let cur be a new item whose num is 100, whose den is d, and whose out is 0.
For each item:
  Set the item's out to the item's num / the item's den.
Say "done".
'''
        self._assert_matches_interpreter(src, expect_parallel=True)

        caught = '''An item has a num (number), a den (number), and a out (number).
Let k be 0.
Repeat 12 times:
  Add 1 to k.
  Let d be k - 6.
  Let cur be a new item whose num is 100, whose den is d, and whose out is 0.
Try:
  For each item:
    Set the item's out to the item's num / the item's den.
If that fails:
  Say "divzero-caught".
For each item:
  Say the item's out.
'''
        self._assert_matches_interpreter(caught, expect_parallel=True)

    def test_fallback_overflow_and_huge_denominators(self):
        overflow_src = '''An item has a base (number) and a out (number).
Let k be 0.
Repeat 10 times:
  Add 1 to k.
  Let cur be a new item whose base is 100000000000 + k, and whose out is 0.
Let total be 0.
For each item at the same time:
  Let sq be the item's base * the item's base.
  Set the item's out to sq.
  Add sq to total.
Say total.
'''
        self._assert_matches_interpreter(overflow_src, expect_parallel=True)

        huge_den_src = '''An item has a x (number) and a y (number).
Let k be 0.
Repeat 10 times:
  Add 1 to k.
  Let d be (100000 + k) * (100000 + k + 1).
  Let cur be a new item whose x is 1 / d, and whose y is 0.
Let total be 0.
For each item:
  Set the item's y to the item's x + 1 / 7.
  Add the item's y to total.
Say total.
'''
        self._assert_matches_interpreter(huge_den_src, expect_parallel=True)

    def test_rule_reading_other_thing_uses_ordinary_loop(self):
        src = '''A cap has a limit (number).
There is a cap called Top whose limit is 15.
Let ceiling always be Top's limit.
An item has a price (number).
An item's price is never more than ceiling.
There is an item called One whose price is 10.
There is an item called Two whose price is 14.
Try:
  For each item:
    Set the item's price to the item's price + 2.
If that fails:
  Say "caught".
Say One's price.
'''
        self._assert_matches_interpreter(src, expect_parallel=False)

    def test_seeded_random_loop_bodies(self):
        rng = random.Random(202604124)
        for idx in range(25):
            together = " at the same time" if (idx % 2 == 0) else ""
            n_items = rng.choice([6, 12, 24, 36])
            outer_k = rng.choice([-3, 2, 5, 7])
            rep_n = rng.choice([1, 2, 3, 4])
            div_by = rng.choice([2, 3, 5, 7])
            use_workout = (idx % 3 == 0)
            use_round = (idx % 4 == 1)
            inject_div0 = (idx == 7)
            inject_rule_fail = (idx == 13)
            inject_overflow = (idx == 19)

            workout_def = (
                "To work out the tweak (number) of a u (number) with a v (number):\n"
                "  If u is more than v:\n"
                "    The answer is u - v + 1.\n"
                "  The answer is u + v.\n"
                if use_workout else ""
            )
            rule_line = "An item's out is never less than 0.\n" if inject_rule_fail else ""
            if inject_div0:
                body = (
                    "  Let d be the item's x - 3.\n"
                    "  Set the item's out to the item's y / d.\n"
                    "  Add the item's out to total.\n"
                )
            elif inject_rule_fail:
                body = (
                    "  Set the item's out to the item's x - 4.\n"
                    "  Add the item's out to total.\n"
                )
            elif inject_overflow:
                body = (
                    "  Let big be (the item's x + 10000000000) * (the item's y + 10000000000).\n"
                    "  Set the item's out to big.\n"
                    "  Add big to total.\n"
                )
            else:
                step1 = (
                    "  Let acc be the tweak of the item's x with the item's y.\n"
                    if use_workout else
                    f"  Let acc be the item's x * {outer_k} + the item's y.\n"
                )
                step2 = (
                    "  If the item is hot:\n"
                    f"    Repeat {rep_n} times:\n"
                    "      Set acc to acc + outer_v.\n"
                    "  Otherwise:\n"
                    f"    Set acc to acc / {div_by}.\n"
                )
                step3 = (
                    "  Set acc to acc rounded.\n"
                    if use_round else ""
                )
                body = (
                    step1
                    + step2
                    + step3
                    + "  Set the item's out to acc.\n"
                    + "  Add acc to total.\n"
                )

            if inject_rule_fail:
                src = (
                    f"An item has an x (number), a y (number), and an out (number).\n"
                    f"An item can be hot.\n"
                    f"{rule_line}"
                    f"Let k be 0.\n"
                    f"Repeat {n_items} times:\n"
                    f"  Add 1 to k.\n"
                    f"  Let cur be a new item whose x is k, whose y is k * 2 + 1, and whose out is 10.\n"
                    f"Let total be 0.\n"
                    f"Try:\n"
                    f"  For each item{together}:\n"
                    + "".join("  " + ln + "\n" for ln in body.splitlines())
                    + "If that fails:\n"
                    + '  Say "rule-caught".\n'
                    + "Say total.\n"
                )
            else:
                src = (
                    f"An item has an x (number), a y (number), and an out (number).\n"
                    f"An item can be hot.\n"
                    f"{workout_def}"
                    f"Let outer_v be {outer_k}.\n"
                    f"Let k be 0.\n"
                    f"Repeat {n_items} times:\n"
                    f"  Add 1 to k.\n"
                    f"  Let cur be a new item whose x is k, whose y is k * 2 + 1, and whose out is 0.\n"
                    f"  If k is divisible by 2:\n"
                    f"    Now cur is hot.\n"
                    f"Let total be 0.\n"
                    f"For each item{together}:\n"
                    f"{body}"
                    f"Say total.\n"
                    f"Let checksum be 0.\n"
                    f"For each item:\n"
                    f"  Add the item's out to checksum.\n"
                    f"Say checksum.\n"
                )
            with self.subTest(seed_case=idx):
                self._assert_matches_interpreter(src, expect_parallel=True)

    def test_tsan_and_asan_on_generated_programs(self):
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        src = '''An item has a price (number), a rate (number), and a score (number).
An item can be vip.
An item's score is never less than -1000000.
To work out the step (number) of a x (number):
  Let cur be x.
  Repeat 4 times:
    Set cur to cur * 2 + 1.
  The answer is cur.

Let k be 0.
Repeat 300 times:
  Add 1 to k.
  Let cur be a new item whose price is k * 3 + 1, whose rate is 5, and whose score is 0.
  If k is divisible by 4:
    Now cur is vip.

Let total be 0.
For each item at the same time:
  Let s be the step of the item's price.
  If the item is vip:
    Set the item's score to s + the item's rate.
  Otherwise:
    Set the item's score to s / 2.
  Add the item's score to total.

Try:
  For each item at the same time:
    Set the item's score to the item's score - 2000000.
If that fails:
  Say "unwind-ok".

Say total.
'''
        py_rc, py_out, py_err = _run_interpreter(src)
        self.assertEqual(py_rc, 0, py_err)
        program = compile_source(src)
        c_code = emit_c_program(program, "program.english")
        self.assertIn("es_pool_run_force", c_code)
        folder, files = runtime_sources()
        with tempfile.TemporaryDirectory() as tmp:
            c_file = Path(tmp) / "program.c"
            c_file.write_text(c_code, encoding="utf-8")
            for label, san_flags in (
                ("tsan", ["-fsanitize=thread"]),
                ("asan", ["-fsanitize=address,undefined"]),
            ):
                with self.subTest(sanitizer=label):
                    exe = Path(tmp) / f"prog_{label}"
                    cmd = [
                        clang, "-std=gnu11", "-O1", "-g", *san_flags, "-pthread",
                        "-I", str(folder), str(c_file), *map(str, files), "-o", str(exe),
                    ]
                    built = subprocess.run(cmd, capture_output=True, text=True, check=False)
                    self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
                    env = dict(os.environ, ES_WORKERS="16")
                    ran = subprocess.run([str(exe)], env=env, capture_output=True, text=True, check=False)
                    self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                    self.assertEqual(ran.stdout, py_out)
                    self.assertEqual(ran.stderr, "")


if __name__ == "__main__":
    unittest.main()
