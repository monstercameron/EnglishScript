from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.build import build_native
from englishscript.native.ir import (
    Block,
    Function,
    IRValidationError,
    Instruction,
    Literal,
    Module,
    Span,
    Value,
    lower_program,
    verify_module,
)

import shutil
import subprocess
import tempfile
import unittest


CLANG = shutil.which("clang") or str(Path(r"C:\Program Files\LLVM\bin\clang.exe"))


class BooleanComparisonNativeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("clang") or Path(CLANG).is_file(), "A local Clang compiler is required")
    def test_boolean_equality_and_inequality_match_interpreter(self):
        source = (
            "Let ready be yes.\n"
            "If ready is yes:\n"
            "  Say \"equal\".\n"
            "Otherwise:\n"
            "  Say \"not equal\".\n"
            "If ready is no:\n"
            "  Say \"unexpected equal\".\n"
            "Otherwise:\n"
            "  Say \"unequal\".\n"
        )
        program = compile_source(source, name="boolean-comparison.english")
        expected = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program)
        self.assertEqual(expected, ["equal", "unequal"])

        with tempfile.TemporaryDirectory(prefix="englishscript-boolean-output-") as temporary:
            for backend in ("c11", "llvm"):
                with self.subTest(backend=backend):
                    executable = Path(temporary) / f"boolean-{backend}.exe"
                    build_native(module, executable, backend=backend, compiler=CLANG, optimize="O0")
                    actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
                    self.assertEqual(actual.stdout.splitlines(), expected)

    def test_verifier_rejects_boolean_ordering(self):
        span = Span("boolean-order.english", 1, 0, 1)
        left = Value("v0", "yes or no")
        right = Value("v1", "yes or no")
        ordered = Value("v2", "yes or no")
        block = Block(
            "entry",
            (
                Instruction("const", left, (Literal("yes or no", True),), span),
                Instruction("const", right, (Literal("yes or no", False),), span),
                Instruction("lt", ordered, (left, right), span),
            ),
            Instruction("return", None, (), span),
        )
        with self.assertRaisesRegex(IRValidationError, "cannot order yes-or-no"):
            verify_module(Module("boolean_order", (Function("main", "main", (), "nothing", (block,)),)))


if __name__ == "__main__":
    unittest.main()
