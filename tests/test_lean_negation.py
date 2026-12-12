import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.lean import build_native_lean, emit_lean
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.prover import SNeg


LEAN_BIN = os.environ.get("ENGLISH_SCRIPT_LEAN_BIN", "lake")
HAS_LAKE = bool(shutil.which(LEAN_BIN) or Path(LEAN_BIN).is_file())
SOURCE = "Let x be 3.\nLet y be -x.\nIn every case, y is -3.\n"


class LeanIntegerNegationTests(unittest.TestCase):
    def test_integer_negation_lowers_to_checked_subtraction(self):
        program = compile_source(SOURCE)
        self.assertIsInstance(program.steps[1].sym.expr, SNeg)
        self.assertEqual(program.run(testing=True).globals.vars["y"], -3)
        emitted = emit_lean(program)
        self.assertIn('.assign ("y") (.subtract (.integer (0)) (.variable ("x")))', emitted)
        self.assertIn("sourceObligationsHold", emitted)

    def test_non_integer_arithmetic_is_still_rejected(self):
        program = compile_source(
            "Let ratio be 1 divided by 2.\nIn every case, ratio is 1 divided by 2.\n"
        )
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(program)

    @unittest.skipUnless(HAS_LAKE, "Lean 4 Lake is required for runtime agreement")
    def test_native_result_agrees_with_interpreter(self):
        program = compile_source(SOURCE)
        interpreted = program.run(testing=True).globals.vars["y"]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / ("program.exe" if os.name == "nt" else "program")
            build_native_lean(program, output, lean_bin=LEAN_BIN)
            result = subprocess.run([str(output)], capture_output=True, text=True, check=False)
            deadline = time.monotonic() + 15
            while True:
                try:
                    output.unlink()
                    break
                except PermissionError:
                    if os.name != "nt" or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["verified", "3", "-3"])
        self.assertEqual(interpreted, -3)


if __name__ == "__main__":
    unittest.main()
