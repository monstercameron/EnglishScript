import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.build import build_native
from englishscript.native.c11 import emit_c11
from englishscript.native.ir import lower_program


CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


def has_parallel_sum(module):
    return any(instruction.opcode == "parallel_sum"
               for function in module.functions for block in function.blocks for instruction in block.instructions)


class NativeParallelReductionTests(unittest.TestCase):
    def test_opted_in_counted_integer_reduction_dispatches_and_matches_interpreter(self):
        if not CLANG.is_file() and not shutil.which("clang"):
            self.skipTest("Clang is unavailable")
        source = "Let total be -3.\nRepeat 10000 times:\n  Add 2 to total.\nSay total."
        program = compile_source(source, name="parallel-reduction.english")
        expected = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program, parallel_workers=4)
        self.assertTrue(has_parallel_sum(module))
        self.assertIn("es_parallel_for(INT64_C(0), INT64_C(10000)", emit_c11(module))
        with tempfile.TemporaryDirectory(prefix="englishscript-parallel-sum-") as folder:
            executable = Path(folder) / "parallel-sum.exe"
            build_native(module, executable, backend="c11", compiler=CLANG if CLANG.is_file() else "clang")
            actual = subprocess.run([str(executable)], check=True, capture_output=True, text=True, timeout=30)
        self.assertEqual(actual.stdout.splitlines(), expected)

    def test_parallel_dispatch_is_opt_in(self):
        program = compile_source("Let total be 0.\nRepeat 20 times:\n  Add 1 to total.\nSay total.")
        self.assertFalse(has_parallel_sum(lower_program(program)))

    def test_dependent_or_non_additive_mutations_fall_back(self):
        sources = (
            "Let total be 1.\nRepeat 20 times:\n  Add total to total.",
            "Let total be 1.\nRepeat 20 times:\n  Set total to total * 2.",
            "Let total be 0.\nRepeat 20 times:\n  Add 1 to total.\n  Add 1 to total.",
        )
        for source in sources:
            with self.subTest(source=source):
                program = compile_source(source)
                self.assertFalse(has_parallel_sum(lower_program(program, parallel_workers=4)))

    def test_signed_64_bit_overflow_bound_falls_back(self):
        source = "Let total be 9223372036854775807.\nRepeat 1 times:\n  Add 1 to total.\nSay total."
        program = compile_source(source)
        self.assertFalse(has_parallel_sum(lower_program(program, parallel_workers=4)))
        expected = []
        program.run(out=expected.append, testing=True)
        self.assertEqual(expected, ["9,223,372,036,854,775,808"])

    def test_invalid_worker_opt_in_is_rejected(self):
        program = compile_source("Say 1.")
        for value in (True, -1, 65, 1.5):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "parallel_workers"):
                lower_program(program, parallel_workers=value)


if __name__ == "__main__":
    unittest.main()
