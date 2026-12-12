from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from englishscript import compile_source
from englishscript.native.cli import main
from englishscript.native.ir import lower_program
from englishscript.native.report import render_performance_report


DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)


class NativePerformanceReportTests(unittest.TestCase):
    def test_reports_only_verified_ir_facts_and_explains_limits(self):
        program = compile_source(
            "Let score be 1.\n"
            "If score is more than 0:\n"
            "  Set score to score + 4.\n"
            "Otherwise:\n"
            "  Set score to 0.\n"
            "Say score.\n",
            name="report.english",
        )
        report = render_performance_report(
            lower_program(program), backend="c11", optimize="O2", compiled=True,
            compiler="clang", diagnostics="",
        )
        self.assertIn("1 conditional branch(es)", report)
        self.assertIn("1 merged value(s)", report)
        self.assertIn("No loop operation is represented", report)
        self.assertIn("emitted no vectorization or parallelization remarks", report)
        self.assertIn("does not prove that no optimization occurred", report)
        self.assertIn("No speedup or cost estimate is inferred", report)

    def test_translates_and_preserves_actual_compiler_remark(self):
        program = compile_source("Say 1 + 2.\n", name="remark.english")
        report = render_performance_report(
            lower_program(program), backend="c11", optimize="O2", compiled=True,
            compiler="clang",
            diagnostics=(
                "module.c:17:5: remark: loop not vectorized: cannot identify array bounds [-Rpass-missed=loop-vectorize]\n"
                "module.c:20:5: remark: load eliminated [-Rpass=gvn]\n"
                "runtime.c:8:5: remark: loop not vectorized: cannot identify array bounds [-Rpass-missed=loop-vectorize]\n"
            ),
            generated_source="module.c",
        )
        self.assertIn("could not establish safe array bounds", report)
        self.assertIn("Compiler detail at module.c:17:5", report)
        self.assertIn("cannot identify array bounds", report)
        self.assertNotIn("load eliminated", report)
        self.assertNotIn("runtime.c", report)
        self.assertIn("not mapped to EnglishScript lines", report)

    def test_source_only_report_says_compiler_did_not_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "simple.english"
            emitted = folder / "simple.c"
            source.write_text("Say 3.\n", encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                result = main([str(source), "--emit-source", str(emitted), "--report-perf"])
            self.assertEqual(result, 0)
            self.assertIn("No native build was run", output.getvalue())
            self.assertIn("No compiler ran, so optimization remarks are unavailable", output.getvalue())

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for performance report integration")
    def test_cli_builds_with_real_compiler_and_reports_its_remark_channel(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "branch.english"
            executable = folder / "branch.exe"
            source.write_text(
                "Let score be 1.\n"
                "If score is more than 0:\n"
                "  Set score to score + 4.\n"
                "Otherwise:\n"
                "  Set score to 0.\n"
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
            self.assertTrue(executable.is_file())
            rendered = output.getvalue()
            self.assertIn("Performance report", rendered)
            self.assertIn("What the program contains", rendered)
            self.assertIn("Compiler feedback", rendered)
            self.assertIn("No loop operation is represented", rendered)
            self.assertIn("not mapped to EnglishScript lines", rendered)


if __name__ == "__main__":
    unittest.main()
