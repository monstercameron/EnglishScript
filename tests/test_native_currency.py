import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.build import build_native
from englishscript.native.c11 import emit_c11
from englishscript.native.ir import lower_program


DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)


@unittest.skipUnless(CLANG, "A local C11 compiler is required for native currency parity")
class NativeCurrencyTests(unittest.TestCase):
    sources = (
        "Say $1.25.",
        "Say $1.25 + $2.30.",
        "Say $5 - $3.20.",
        "Say $1.25 * 3.",
        "Say 3 * $1.25.",
        "Say $1.25 / 2.",
        "Say $1.005.",
        "Say $1.005 + $0.005.",
        "Say $92,233,720,368,547,758.08.",
        "Say $92,233,720,368,547,758.07 + $0.01.",
        "Say $1 / 3.",
        "Say 10% of $5.",
        "Say $0.01 * 1 / 3.",
        "Let rate be 0.5.\nIf rate is less than 1:\n  Set rate to 1 / 3.\nOtherwise:\n  Set rate to 2.\nSay $0.01 * rate.",
    )

    def assert_native_parity(self, source, backend):
        with tempfile.TemporaryDirectory() as folder:
            program = compile_source(source, name="currency-parity.english")
            expected = []
            program.run(expected.append)
            module = lower_program(program, source_name="currency-parity.english")
            output = Path(folder) / f"currency-{backend}.exe"
            build_native(module, output, backend=backend, compiler=CLANG)
            result = subprocess.run([str(output)], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), expected)

    def test_cent_literals_and_constant_scaling_select_the_fixed_path(self):
        cents = emit_c11(lower_program(compile_source("Say $1.25.")))
        subcent = emit_c11(lower_program(compile_source("Say $1.005.")))
        scaled = emit_c11(lower_program(compile_source("Say $1.25 * 3.")))
        dynamic_source = "Let rate be 0.5.\nIf rate is less than 1:\n  Set rate to 1 / 3.\nOtherwise:\n  Set rate to 2.\nSay $0.01 * rate."
        dynamic = emit_c11(lower_program(compile_source(dynamic_source)))
        self.assertIn("es_money_create_cents(INT64_C(125)", cents)
        self.assertIn("es_money_create_ratio(INT64_C(201), INT64_C(200)", subcent)
        self.assertIn("es_money_scale(", scaled)
        self.assertIn("INT64_C(3), INT64_C(1)", scaled)
        self.assertIn("es_money_scale_rational(", dynamic)

    def test_c11_currency_output_matches_public_interpreter(self):
        for source in self.sources:
            with self.subTest(source=source):
                self.assert_native_parity(source, "c11")

    def test_llvm_currency_output_matches_public_interpreter(self):
        for source in self.sources:
            with self.subTest(source=source):
                self.assert_native_parity(source, "llvm")


if __name__ == "__main__":
    unittest.main()
