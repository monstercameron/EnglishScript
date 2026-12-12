import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript.native.lean import LeanNativeError, build_native_lean, emit_lean
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.prover import SConst, SCmp


LEAN_BIN = os.environ.get("ENGLISH_SCRIPT_LEAN_BIN", "lake")
HAS_LAKE = bool(shutil.which(LEAN_BIN) or Path(LEAN_BIN).is_file())


class NativeLean(unittest.TestCase):
    @unittest.skipUnless(HAS_LAKE, "Lean 4 Lake is required for native verification")
    def test_closed_integer_program_builds_kernel_proof_and_native_binary(self):
        source = "Let total be 3.\nSet total to total + 2.\nIn every case, total is 5.\n"
        program = compile_source(source)
        interpreted = program.run(testing=True)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            build = build_native_lean(program, output, lean_bin=LEAN_BIN)
            self.assertTrue(output.is_file())
            result = subprocess.run([str(output)], capture_output=True, text=True, check=False)
            deadline = time.monotonic() + 8
            while True:
                try:
                    output.unlink()
                    break
                except PermissionError:
                    if os.name != "nt" or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "verified\n5\n")
            self.assertEqual(interpreted.globals.vars["total"], 5)
            self.assertIn("by decide", build.source)
            self.assertIn("verifier_sound", build.source)
            self.assertNotIn("if verify", build.source)

    def test_emitter_refuses_non_integer_and_effectful_programs(self):
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(compile_source("Say 2 + 3."))
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(compile_source("Let ratio be 1 divided by 2.\n"))
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(compile_source('Ask the model "wait" and let status (text) be the reply.\n'))
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(compile_source("Use the Web library.\n"))
        with self.assertRaises(EnglishError):
            compile_source("Say.\n")
        with self.assertRaises(EnglishError):
            compile_source("Set total to total + 1.\n")
        with self.assertRaises(EnglishError):
            compile_source("Let total be 3.\nIn every case, total is 4.\n")
        program = compile_source("Let total be 3.\n")
        program.compiler.rule_metadata["unhandled rule"] = object()
        with self.assertRaises(UnsupportedSemanticsError):
            emit_lean(program)

    @unittest.skipUnless(HAS_LAKE, "Lean 4 Lake is required for native verification")
    def test_false_promise_cannot_produce_a_native_binary(self):
        program = compile_source("Let total be 3.\nIn every case, total is 3.\n")
        program.steps[-1].sym = replace(
            program.steps[-1].sym,
            cond=SCmp("==", SConst(3, "number"), SConst(4, "number")),
        )
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            with self.assertRaises(UnsupportedSemanticsError):
                build_native_lean(program, output, lean_bin=LEAN_BIN)
            self.assertFalse(output.exists())

    def test_failed_build_removes_the_project_and_preserves_the_destination(self):
        program = compile_source("Let total be 3.\n")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            failed = subprocess.CompletedProcess(("lake", "build"), 1, "failed", "")
            with patch("englishscript.native.lean.subprocess.run", return_value=failed) as run:
                with self.assertRaisesRegex(LeanNativeError, "failed"):
                    build_native_lean(program, output, lean_bin=sys.executable)
            self.assertFalse(run.call_args.kwargs["cwd"].exists())
            self.assertFalse(output.exists())

    def test_dangling_link_is_also_an_existing_destination(self):
        program = compile_source("Let total be 3.\n")
        with patch("englishscript.native.lean.os.path.lexists", return_value=True):
            with self.assertRaisesRegex(LeanNativeError, "already exists"):
                build_native_lean(program, "unavailable.exe")

    def test_existing_output_is_refused_without_overwrite(self):
        program = compile_source("Let total be 3.\n")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            output.write_text("keep", encoding="utf-8")
            with self.assertRaisesRegex(LeanNativeError, "already exists"):
                build_native_lean(program, output, lean_bin=LEAN_BIN)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
