"""A failed "Try" that waits puts a verb's own variables back too, whatever other strands there are."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.c_program import build_c_program

FAILS = """To go:
  Let the copy be 0.
  Let the row be a list of 1.
  Try:
    Set the copy to 5.
    Add 2 to the row.
    Wait for 1 second.
    Add 3 to the copy.
    Fail because "x".
  If that fails:
    Say "in {the copy} {the total of the row}".
  Say "after {the copy} {the total of the row}".
"""
NESTED = """To go:
  Let the copy be 0.
  Try:
    Set the copy to 1.
    Try:
      Set the copy to 2.
      Wait for 1 second.
      Fail because "x".
    If that fails:
      Say "inner {the copy}".
    Wait for 1 second.
    Fail because "y".
  If that fails:
    Say "outer {the copy}".
"""
KEPT = """To go:
  Let the copy be 0.
  Try:
    Set the copy to 5.
    Wait for 1 second.
  If that fails:
    Say "failed".
  Say "after {the copy}".
"""
STRANDS = """To go:
  Let the copy be 0.
  Let the other be 0.
  Try:
    At the same time:
      Set the copy to 5.
      Set the other to 6.
    Wait for 1 second.
    Fail because "x".
  If that fails:
    Say "{the copy} {the other}".
"""
RULE = """A purse has a coin count (number).
A purse's coin count is never less than 0.
There is a purse called Bag whose coin count is 1.
To go:
  Let the copy be 0.
  Try:
    Set the copy to 5.
    Set Bag's coin count to 3.
    Wait for 1 second.
    Subtract 4 from Bag's coin count.
  If that fails:
    Say "{the copy} {Bag's coin count}".
"""
CASES = {
    "a value and a list": (FAILS, ["in 0 1", "after 0 1"]),
    "one Try in another": (NESTED, ["inner 1", "outer 0"]),
    "one that ends well": (KEPT, ["after 5"]),
    "strands inside it": (STRANDS, ["0 0"]),
    "a broken rule": (RULE, ["0 1"]),
}
OTHERS = {
    "alone": "",
    "beside another strand": "Meanwhile:\n  Wait for 9 seconds.\n",
    "after two at once": "At the same time:\n  Wait for 1 second.\n  Wait for 2 seconds.\n",
}


class HeldLocals(unittest.TestCase):
    def test_programs(self):
        for name, (program, expected) in CASES.items():
            for others, begun in OTHERS.items():
                with self.subTest(name, others=others):
                    said = []
                    compile_source(program + begun + "Go.\n").run(out=said.append, simulated=True)
                    self.assertEqual(said, expected)

    @unittest.skipUnless(shutil.which("cc") or shutil.which("clang") or shutil.which("gcc"), "no C compiler")
    def test_built_programs(self):
        for name, (program, expected) in CASES.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                built = Path(folder) / "program"
                build_c_program(compile_source(program + OTHERS["beside another strand"] + "Go.\n"), built)
                ran = subprocess.run([str(built)], env={**os.environ, "ES_SIMULATED_TIME": "1"},
                                     capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual((ran.stdout.splitlines(), ran.stderr), (expected, ""))


if __name__ == "__main__":
    unittest.main()
