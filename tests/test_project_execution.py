import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from englishscript import EnglishError, compile_file
from englishscript.__main__ import main
from englishscript._project_bundle import build_project
from englishscript.project import load_project


class ProjectExecutionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = self.root / "project.english"
        self.entry = self.root / "main.english"
        self.manifest.write_text('''Project Reports.
Version 1.0.0.
The main program is Main.
The author is text, initially "Ada".
The maximum is 5.
Use the glossary.
The samples come from "samples.json".
Deny network access.
''', encoding="utf-8")
        (self.root / "glossary.english").write_text('''Use structured English.
Glossary.
A rating is one of low or high.
''', encoding="utf-8")
        self.samples = self.root / "samples.json"
        self.samples.write_text('{"sample":[1,2,3]}', encoding="utf-8")
        self.entry.write_text('''Use structured English.
Chapter Main.
Let the rank be high.
Let the points be the list of numbers at "sample" in samples.
Set the points to the list of numbers at "sample" in samples.
Say the author argument.
Say the maximum setting.
Say the rank.
Say the number of items in the points.
''', encoding="utf-8")

    def test_cli_and_relocated_archive(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["run", str(self.root), "--author", "Sam"]), 0)
        self.assertEqual(output.getvalue().splitlines(), ["Sam", "5", "high", "3"])
        (self.root / "unrelated.english").write_text('Say "private".', encoding="utf-8")
        project = load_project(self.root)
        first = build_project(project, self.root / "first.zip")
        second = build_project(project, self.root / "second.zip")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        destination = self.root / "other place"
        with ZipFile(first) as archive:
            self.assertEqual(set(archive.namelist()), {"main.english", "project.english", "glossary.english", "samples.json"})
            archive.extractall(destination)
        lines = []
        compile_file(destination / "main.english").run(out=lines.append)
        self.assertEqual(lines, ["Ada", "5", "high", "3"])

    def test_invalid_resource_fails_before_execution(self):
        for data in ('{"sample":[true]}', '{"sample":[NaN]}', '{"sample":[1],"sample":[2]}', '{}'):
            with self.subTest(data=data), self.assertRaises(EnglishError):
                self.samples.write_text(data, encoding="utf-8")
                compile_file(self.entry)

    def test_library_requires_declaration(self):
        self.entry.write_text("Use structured English.\nUse the random library.\n", encoding="utf-8")
        with self.assertRaisesRegex(EnglishError, "Declare the random library"):
            compile_file(self.entry)

    def test_file_access_must_be_granted(self):
        for heading in ("", "Use structured English.\n"):
            with self.subTest(heading=heading):
                self.entry.write_text(heading + 'Say the text of the file "samples.json".\n', encoding="utf-8")
                program = compile_file(self.entry)
                with self.assertRaisesRegex(EnglishError, "does not allow reading"):
                    program.run()
