from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import importlib.util
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.build import build_native
from englishscript.native.ir import lower_program
from englishscript.native.llvm import emit_llvm


CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


class NativeRangeMetadataTests(unittest.TestCase):
    def test_comparison_ordering_range_is_emitted_and_arithmetic_stays_checked(self):
        source = (
            "Let count be 9223372036854775807.\n"
            "If count is more than 0:\n"
            "  Say count + count.\n"
            "Otherwise:\n"
            "  Say 0."
        )
        module = lower_program(compile_source(source, name="range-metadata.english"))
        llvm_ir = emit_llvm(module)

        self.assertRegex(llvm_ir, r"load i64, ptr %es\.gen\.ordering\.slot\.\d+, !range !\d+")
        self.assertRegex(llvm_ir, r"!\d+ = !\{i64 -1, i64 2\}")
        self.assertIn("call i1 @es_rat_add(ptr", llvm_ir)
        self.assertNotRegex(llvm_ir, r"\b(?:nsw|nuw)\b")
        self.assertNotRegex(llvm_ir, r"load ptr, ptr %es\.gen\.rat\.slot\.\d+, !range")

        if shutil.which("clang") or CLANG.is_file():
            compiler = CLANG if CLANG.is_file() else "clang"
            expected: list[str] = []
            compile_source(source, name="range-metadata.english").run(out=expected.append, testing=True)
            with tempfile.TemporaryDirectory(prefix="englishscript-native-range-") as temporary:
                executable = Path(temporary) / "range-metadata.exe"
                build_native(module, executable, backend="llvm", compiler=compiler, optimize="O0")
                result = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(), expected)

    def test_llvmlite_accepts_range_metadata_and_preserves_exact_result(self):
        if importlib.util.find_spec("llvmlite") is None:
            self.skipTest("llvmlite is not installed")
        source = "Let count be 7.\nIf count is more than 0:\n  Say count + count.\nOtherwise:\n  Say 0."
        module = lower_program(compile_source(source, name="range-metadata-jit.english"))
        expected: list[str] = []
        compile_source(source, name="range-metadata-jit.english").run(out=expected.append, testing=True)
        from englishscript.native.jit import run_jit
        self.assertEqual(run_jit(module), tuple(expected))
        from llvmlite import binding as llvm

        parsed = llvm.parse_assembly(emit_llvm(module))
        parsed.verify()


if __name__ == "__main__":
    unittest.main()
