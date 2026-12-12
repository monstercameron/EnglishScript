from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from englishscript.native.cli import main


DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)


class PerformanceCoachingTests(unittest.TestCase):
    def test_cli_reports_counted_loop_and_limits_row_level_advice(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "counted-loop.english"
            emitted = folder / "counted-loop.c"
            source.write_text(
                "Let score be 1.\n"
                "Repeat 100 times:\n"
                "  Set score to score * score + 1.\n"
                "Say score.\n",
                encoding="utf-8",
            )
            output = StringIO()
            errors = StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                result = main([str(source), "--emit-source", str(emitted), "--report-perf"])
            self.assertEqual(result, 0, errors.getvalue())
            report = output.getvalue()
            self.assertIn("1 loop(s) are represented in native IR", report)
            self.assertIn(f"{source}:2", report)
            self.assertIn("scalar control-flow loops", report)
            self.assertIn("cannot assess array-of-structures versus structure-of-arrays layout", report)
            self.assertIn("cannot assess array-of-structures versus structure-of-arrays layout, aliasing between list items, or reaction-driven serialization", report)
            self.assertNotIn("Use a structure-of-arrays", report)
            self.assertNotIn("the list items are distinct", report)
            self.assertIn("No native build was run", report)
            self.assertIn("No speedup or cost estimate is inferred", report)

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for compiler-feedback coaching")
    def test_cli_preserves_compiler_feedback_without_inventing_collection_facts(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "recurrent-loop.english"
            executable = folder / "recurrent-loop.exe"
            source.write_text(
                "Let score be 1.\n"
                "Repeat 100 times:\n"
                "  Set score to score * score + 1.\n"
                "Say score.\n",
                encoding="utf-8",
            )
            output = StringIO()
            errors = StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                result = main([
                    str(source), "-o", str(executable), "--compiler", str(CLANG),
                    "--optimize", "O2", "--report-perf",
                ])
            self.assertEqual(result, 0, errors.getvalue())
            report = output.getvalue()
            self.assertIn("Built with C11 at optimization level O2", report)
            self.assertIn("Compiler feedback", report)
            self.assertIn("Compiler detail at", report)
            self.assertIn("not vectorized", report)
            self.assertIn("This native IR has no collection, row-layout, or reaction model", report)
            self.assertNotIn("Use a structure-of-arrays", report)
            self.assertNotIn("list items are distinct", report)
            self.assertIn("No speedup or cost estimate is inferred", report)


if __name__ == "__main__":
    unittest.main()
