from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from englishscript import compile_file
from englishscript.native.cli import main


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)


class NativeCLITests(unittest.TestCase):
    def test_refuses_destinations_that_alias_source_or_hardlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "program.english"
            source.write_text('Say "safe".\n', encoding="utf-8")
            hardlink = folder / "source-hardlink.english"
            try:
                os.link(source, hardlink)
            except OSError as error:
                self.skipTest(f"Hard links are unavailable: {error}")
            original = source.read_bytes()
            for destination in (source, hardlink):
                with self.subTest(destination=destination.name):
                    errors = StringIO()
                    with redirect_stderr(errors):
                        result = main([str(source), "-o", str(destination)])
                    self.assertEqual(result, 1)
                    self.assertIn("overwrite the EnglishScript source", errors.getvalue())
                    self.assertEqual(source.read_bytes(), original)
            errors = StringIO()
            with redirect_stderr(errors):
                result = main([str(source), "--emit-source", str(hardlink)])
            self.assertEqual(result, 1)
            self.assertIn("overwrite the EnglishScript source", errors.getvalue())

    def test_refuses_destinations_that_alias_source_through_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "program.english"
            source.write_text('Say "safe".\n', encoding="utf-8")
            symlink = folder / "source-symlink.english"
            try:
                symlink.symlink_to(source)
            except OSError as error:
                self.skipTest(f"Symbolic links are unavailable: {error}")
            original = source.read_bytes()
            errors = StringIO()
            with redirect_stderr(errors):
                result = main([str(source), "--emit-source", str(symlink)])
            self.assertEqual(result, 1)
            self.assertIn("overwrite the EnglishScript source", errors.getvalue())
            self.assertEqual(source.read_bytes(), original)

    def test_refuses_project_manifest_and_output_aliases(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            manifest = folder / "project.english"
            manifest.write_text(
                "Project Native Example.\nVersion 1.0.0.\nThe main program is app.\n",
                encoding="utf-8",
            )
            (folder / "app.english").write_text('Say "from project".\n', encoding="utf-8")
            original = manifest.read_bytes()
            errors = StringIO()
            with redirect_stderr(errors):
                result = main([str(folder), "--emit-source", str(manifest)])
            self.assertEqual(result, 1)
            self.assertIn("overwrite the EnglishScript source", errors.getvalue())
            self.assertEqual(manifest.read_bytes(), original)
            destination = folder / "same.c"
            errors = StringIO()
            with redirect_stderr(errors):
                result = main([
                    str(folder / "app.english"), "-o", str(destination),
                    "--emit-source", str(destination),
                ])
            self.assertEqual(result, 1)
            self.assertIn("aliases the executable path", errors.getvalue())
            self.assertFalse(destination.exists())

    def test_emit_source_without_compiler(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "branch.english"
            emitted = folder / "branch.c"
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
            with redirect_stdout(output):
                result = main([str(source), "--emit-source", str(emitted)])
            self.assertEqual(result, 0)
            self.assertTrue(emitted.is_file())
            self.assertIn("int main(void)", emitted.read_text(encoding="utf-8"))
            self.assertIn("Wrote C11 source", output.getvalue())

    def test_resolves_main_program_in_project(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "project.english").write_text(
                "Project Native Example.\nVersion 1.0.0.\nThe main program is app.\n",
                encoding="utf-8",
            )
            (folder / "app.english").write_text('Say "from project".\n', encoding="utf-8")
            emitted = folder / "app.ll"
            result = main([str(folder), "--backend", "llvm", "--emit-source", str(emitted)])
            self.assertEqual(result, 0)
            self.assertIn("from project", emitted.read_text(encoding="utf-8"))

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native CLI integration checks")
    def test_compiled_branch_matches_interpreter_output(self):
        source_text = (
            "Let score be 1.\n"
            "If score is more than 0:\n"
            "  Set score to score + 4.\n"
            "Otherwise:\n"
            "  Set score to 0.\n"
            "Say score.\n"
        )
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "branch.english"
            executable = folder / "branch.exe"
            source.write_text(source_text, encoding="utf-8")
            expected: list[str] = []
            compile_file(source).run(out=expected.append, testing=True)
            built = subprocess.run(
                [sys.executable, "-m", "englishscript", "native", str(source), "-o", str(executable), "--compiler", str(CLANG)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            actual = subprocess.run([str(executable)], capture_output=True, text=True, check=False)
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(actual.stdout.splitlines(), expected)


if __name__ == "__main__":
    unittest.main()
