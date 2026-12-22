from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.ir import Block, Function, Instruction, Literal, Module, Span, Value, lower_program
from englishscript.native.llvm import LLVMEmissionError, emit_llvm
from englishscript.native.build import build_native


CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


class NativeLLVMTests(unittest.TestCase):
    def test_emits_deterministic_opaque_pointer_ir(self):
        program = compile_source("Say 2 plus 3 times 4.", name="calculation.english")
        module = lower_program(program)

        first = emit_llvm(module)
        second = emit_llvm(module)

        self.assertEqual(first, second)
        self.assertIn("ptr", first)
        self.assertNotIn("i8*", first)
        self.assertIn("@es_rat_add", first)
        self.assertIn("@puts", first)
        self.assertIn("@fflush(ptr null)", first)
        self.assertIn("call void @exit(i32 1)", first)
        self.assertIn("icmp slt i32", first)

    def test_compiles_and_matches_reference_output_with_clang(self):
        if not CLANG.is_file():
            self.skipTest(f"Clang is unavailable at {CLANG}")
        sources = (
            "Say 2 plus 3 times 4.\nSay 10 divided by 4.",
            "Say -(2 plus 3).\nSay -(-5).",
            'Say "hello, native world."\nSay 1.25 plus 2.5.\nSay 1 divided by 3.',
            "Let score be 1.\nIf 1 is more than 0:\n  Set score to 2.\nOtherwise:\n  Set score to 3.\nSay score.",
            "Let count be 2.\nIf count is more than 1:\n  If count is more than 3:\n    Set count to 4.\n  Otherwise:\n    Set count to count + 5.\nOtherwise:\n  Set count to 0.\nSay count.",
            "Let total be 0.\nRepeat 5 times:\n  Add 2 to total.\nSay total.",
        )
        with tempfile.TemporaryDirectory(prefix="englishscript-llvm-test-") as temporary:
            folder = Path(temporary)
            for index, source in enumerate(sources):
                with self.subTest(source=source):
                    program = compile_source(source, name=f"example-{index}.english")
                    expected: list[str] = []
                    program.run(out=expected.append, testing=True)
                    module = lower_program(program)
                    executable = folder / f"example-{index}.exe"
                    build_native(module, executable, backend="llvm", compiler=CLANG, optimize="O0")
                    actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
                    self.assertEqual(actual.stdout.splitlines(), expected)

    def test_long_loop_keeps_stack_and_rational_ownership_bounded(self):
        if not CLANG.is_file():
            self.skipTest(f"Clang is unavailable at {CLANG}")
        source = "Let total be 0.\nRepeat 100000 times:\n  Add 1 to total.\nSay total."
        program = compile_source(source, name="long-loop.english")
        expected: list[str] = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program)
        with tempfile.TemporaryDirectory(prefix="englishscript-llvm-long-loop-") as temporary:
            executable = Path(temporary) / "long-loop.exe"
            build_native(module, executable, backend="llvm", compiler=CLANG, optimize="O0")
            actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True, timeout=45)
        self.assertEqual(actual.stdout.splitlines(), expected)

    def test_rejects_remainder_until_exact_runtime_operation_exists(self):
        span = Span("remainder.english", 1, 0, 1)
        left = Value("left", "number")
        right = Value("right", "number")
        result = Value("remainder", "number")
        instructions = (
            Instruction("const", left, (Literal("number", 5),), span),
            Instruction("const", right, (Literal("number", 2),), span),
            Instruction("mod", result, (left, right), span, ("may_fail",)),
        )
        block = Block("entry", instructions, Instruction("return", None, (), span))
        module = Module("remainder", (Function("main", "main", (), "nothing", (block,), ("may_fail",), span),))

        with self.assertRaisesRegex(LLVMEmissionError, "opcode 'mod'"):
            emit_llvm(module)


if __name__ == "__main__":
    unittest.main()
