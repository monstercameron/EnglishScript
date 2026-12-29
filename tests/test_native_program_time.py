import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native._c_runtime import PROGRAM_RUNTIME, runtime_sources
from englishscript.native.c_program import CProgram, build_c_program, emit_c_program


def _has_time_hook() -> bool:
    return any("timed" in getattr(part, "supports", ()) for part in CProgram.__bases__)


def _run_py(source: str, *, simulated: bool = True, source_name: str = "program.english") -> tuple[int, str, str]:
    program = compile_source(source, name=source_name)
    out_lines: list[str] = []
    err_lines: list[str] = []
    try:
        world = program.run(out=out_lines.append, err=err_lines.append, simulated=simulated)
        rc = getattr(world, "exit_status", 0) or 0
    except EnglishError as exc:
        err_text = "\n" + exc.render(source_name)
        if not err_text.endswith("\n"):
            err_text += "\n"
        out_text = "".join(line + "\n" for line in out_lines)
        return (1, out_text, "".join(line + "\n" for line in err_lines) + err_text)
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    out_text = "".join(line + "\n" for line in out_lines)
    err_text = "".join(line + "\n" for line in err_lines)
    return (rc, out_text, err_text)


@unittest.skipUnless(_has_time_hook(), "c_program.py Time mixin not yet applied")
class TimeProgramTests(unittest.TestCase):
    """End-to-end equivalence, sanitizer, and cross-compile tests for time and strands in C."""

    def _assert_same(self, source: str, *, simulated: bool = True):
        py_rc, py_out, py_err = _run_py(source, simulated=simulated, source_name="program.english")
        program = compile_source(source, name="program.english")
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "prog"
            build_c_program(program, exe, source_name="program.english", optimize="O1")
            env = dict(os.environ)
            if simulated:
                env["ES_SIMULATED_TIME"] = "1"
            else:
                env.pop("ES_SIMULATED_TIME", None)
            ran = subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(ran.returncode, py_rc, f"rc mismatch: c_err={ran.stderr!r} py_err={py_err!r}")
            self.assertEqual(ran.stdout, py_out)
            self.assertEqual(ran.stderr, py_err)

    def test_wait_real_clock_and_negative_wait(self):
        real_src = '''To first:
  Say "A1".
  Wait for 80 milliseconds.
  Say "A2".
To second:
  Say "B1".
  Wait for 20 milliseconds.
  Say "B2".
At the same time:
  First.
  Second.
Say "done".
'''
        self._assert_same(real_src, simulated=False)
        self._assert_same("Wait for -1 seconds.\n", simulated=True)
        self._assert_same("Let span be 1 second - 3 seconds.\nWait for span.\n", simulated=True)

    def test_meanwhile_end_program_and_wait_until(self):
        self._assert_same('''Let gate be 0.
Meanwhile:
  Wait for 2 seconds.
  Set gate to 1.
  Wait for 2 seconds.
  Set gate to 2.
Wait until gate is 2.
Say "reached:{gate}".
''')
        self._assert_same('''Meanwhile:
  Stop.
  Say "never".
Say "main".
''')
        self._assert_same('''Meanwhile:
  Wait for 2 seconds.
  Say "should-not-print".
Say "stopping".
End the program.
''')
        self._assert_same('''Let alpha ready be no.
Let beta ready be no.
Meanwhile:
  Wait until alpha ready is yes.
  Set beta ready to yes.
Wait until beta ready is yes.
Set alpha ready to yes.
''')

    def test_every_and_start_of_tick(self):
        self._assert_same('''Let alpha be 0.
Let beta be 0.
Let total be 0.
Meanwhile:
  Every 1 second until alpha is 1:
    Add 1 to alpha.
    Add 1 to total.
    Wait for 2 seconds.
    Say total.
    Say the value of total at the start of this tick.
Every 2 seconds until beta is 1:
  Add 1 to beta.
  Add 1 to total.
  Say total.
  Say the value of total at the start of this tick.
''')
        self._assert_same('''A tank has a level (number).
There is a tank called Vessel whose level is 10.
Let count be 0.
Every 1 second until count is 1:
  Set Vessel's level to 20.
  Add 1 to count.
  Say the value of Vessel's level at the start of this tick.
  Say the value of count at the start of this tick.
''')

    def test_whichever_finishes_first_variants(self):
        self._assert_same('''Let winner be 0.
To slow path:
  Set winner to 1.
  Say "slow-start".
  Wait for 4 seconds.
  Say "slow-end".
To fast path:
  Set winner to 2.
  Say "fast-start".
  Wait for 1 second.
  Say "fast-end".
Whichever succeeds first:
  Slow path.
  Fast path.
Say "winner:{winner}".
''')
        self._assert_same('''Let chosen be 0.
To instant win:
  Set chosen to 1.
  Say "instant".
To second branch:
  Say "second-should-not-start".
  Set chosen to 2.
Whichever succeeds first:
  Instant win.
  Second branch.
Say chosen.
''')
        self._assert_same('''Let outcome be 0.
To crash early:
  Wait for 1 second.
  Set outcome to 99.
  Fail because "first failed".
To succeed later:
  Wait for 2 seconds.
  Set outcome to 7.
Whichever succeeds first:
  Crash early.
  Succeed later.
Say outcome.
''')
        self._assert_same('''To break first:
  Wait for 1 second.
  Fail because "first problem".
To break second:
  Wait for 3 seconds.
  Fail because "second problem".
Try:
  Whichever succeeds first:
    Break first.
    Break second.
If that fails:
  Say the problem.
''')

    def test_try_within_try_while_and_held_changes(self):
        self._assert_same('''Let shared value be 10.
Meanwhile:
  Wait for 1 second.
  Say "observer:{shared value}".
Try within 2 seconds:
  Set shared value to 999.
  Wait for 5 seconds.
If that fails because of a timeout:
  Say "after-timeout:{shared value}".
''')
        self._assert_same('''A jar has a coins (number).
There is a jar called Big whose coins is 0.
To save slowly:
  Try:
    Add 1 to Big's coins.
    Wait for 2 seconds.
  If that fails:
    Say "failed".
To save fast:
  Wait for 1 second.
  Add 5 to Big's coins.
At the same time:
  Save slowly.
  Save fast.
Say Big's coins.
''')
        self._assert_same('''Let the ready be yes.
Meanwhile:
  Wait for 1 second.
  Set the ready to no.
Try within 3 seconds while the ready is yes:
  Wait for 2 seconds.
  Say "late".
If that fails because of an interruption:
  Say "interrupted".
''')
        self._assert_same('''Let active be no.
Try while active is yes:
  Wait for 1 second.
  Say "late".
If that fails because of an interruption:
  Say "stopped-at-once".
''')

    def test_for_each_at_same_time_and_bounded(self):
        self._assert_same('''A box has a count (number).
There is a box called B whose count is 0.
Let selection be a list of B and B.
For each box in selection at the same time:
  Add 1 to the box's count.
  Let planned be the box's count + 10.
  Wait for 1 millisecond.
  Set the box's count to planned.
Say "{B's count}".
''')
        self._assert_same('''Let documents be a list of "A", "B", "C", and "D".
For each document in documents, at most 2 at a time:
  Wait for 3 seconds.
  Say document.
''')
        self._assert_same('''A runner has a delay (number) and a medal (text).
There is a runner called Tortoise whose delay is 3 and whose medal is "".
There is a runner called Hare whose delay is 1 and whose medal is "".
There is a runner called Fox whose delay is 2 and whose medal is "".
For each runner at the same time:
  Wait for the runner's delay * 1 second.
  Say "finished:{the runner}".
  Set the runner's medal to "done-{the runner}".
Say "{Tortoise's medal}|{Hare's medal}|{Fox's medal}".
''')

    def test_tsan_and_asan_on_strands(self):
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        src = '''Let shared be 10.
Meanwhile:
  Wait for 1 second.
  Say "obs:{shared}".
Try within 2 seconds:
  Set shared to 77.
  Wait for 4 seconds.
If that fails because of a timeout:
  Say "to:{shared}".
Let docs be a list of "A", "B", "C", and "D".
For each d in docs, at most 2 at a time:
  Wait for 1 second.
  Say d.
To slow:
  Wait for 5 seconds.
  Say "slow".
To fast:
  Wait for 1 second.
  Say "fast".
Whichever succeeds first:
  Slow.
  Fast.
Say "end:{shared}".
'''
        py_rc, py_out, py_err = _run_py(src, simulated=True)
        self.assertEqual(py_rc, 0, py_err)
        c_code = emit_c_program(compile_source(src, name="program.english"), "program.english")
        folder, files = runtime_sources(PROGRAM_RUNTIME)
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
                    env = dict(os.environ, ES_SIMULATED_TIME="1")
                    ran = subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=30, check=False)
                    self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                    self.assertEqual(ran.stdout, py_out)
                    self.assertEqual(ran.stderr, "")

    @unittest.skipUnless(importlib.util.find_spec("ziglang") is not None, "ziglang is not installed")
    def test_cross_compiles_for_linux_and_windows(self):
        src = '''To work:
  Wait for 1 second.
  Say "ok".
At the same time:
  Work.
  Work.
'''
        program = compile_source(src, name="program.english")
        compiler = "python -m ziglang cc"
        with tempfile.TemporaryDirectory() as tmp:
            for target in ("x86_64-linux-gnu", "aarch64-linux-gnu", "x86_64-windows-gnu", "aarch64-windows-gnu"):
                with self.subTest(target=target):
                    out = Path(tmp) / f"prog_{target}"
                    build_c_program(program, out, source_name="program.english", compiler=compiler, target=target, optimize="O1")
                    self.assertTrue(out.is_file() and out.stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
