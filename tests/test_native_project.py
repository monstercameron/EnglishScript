from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

from englishscript import compile_file
from englishscript.native.cli import main


DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)


class NativeProjectBuildTests(unittest.TestCase):
    def make_project(self, root: Path) -> Path:
        project = root / "project"
        project.mkdir(parents=True)
        (project / "project.english").write_text(
            "Project Relocated Calculation.\n"
            "Version 1.0.0.\n"
            "The main program is Main.\n",
            encoding="utf-8",
        )
        (project / "main.english").write_text(
            "Use structured English.\n"
            "Use the values chapter.\n"
            "Say total.\n",
            encoding="utf-8",
        )
        (project / "values.english").write_text(
            "Use structured English.\n"
            "Let total be 2 + 3.\n",
            encoding="utf-8",
        )
        relocated = root / "relocated project"
        shutil.move(str(project), relocated)
        return relocated

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native CLI integration checks")
    def test_relocated_imported_project_matches_interpreter(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = self.make_project(Path(temporary))
            expected: list[str] = []
            compile_file(folder / "main.english").run(out=expected.append, testing=True)
            executable = Path(temporary) / "result.exe"

            result = main([
                str(folder), "-o", str(executable), "--compiler", str(CLANG),
            ])

            self.assertEqual(result, 0)
            actual = subprocess.run([str(executable)], capture_output=True, text=True, check=False)
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(actual.stdout.splitlines(), expected)

    def test_project_build_refuses_to_overwrite_an_imported_chapter(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = self.make_project(Path(temporary))
            chapter = folder / "values.english"
            original = chapter.read_bytes()
            errors = StringIO()
            with redirect_stderr(errors):
                result = main([str(folder), "--emit-source", str(chapter)])

            self.assertEqual(result, 1)
            self.assertIn("overwrite the EnglishScript source", errors.getvalue())
            self.assertEqual(chapter.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
