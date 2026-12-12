import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.project import ProjectError, load_project


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def load(self, body):
        (self.root / "project.english").write_text(body, encoding="utf-8")
        return load_project(self.root)

    def test_full_manifest_and_arguments(self):
        project = self.load('''Project Reports.
Version 1.0.0.
Requires EnglishScript 1.13.0 or later.
Section Programs.
The main program is Main.
The browser program is Browser.
Use the Page library.
Use the Commerce library version 1.4.0 or later.
Use the Trade library version 2.0.0.
Use the Glossary glossary.
The report layouts come from "data/layouts.json".
The icons are in "assets/icons".
The column width is 160.
The author is text, initially "Ada".
The volume is a percentage, initially 80%.
The speed is a number from 1 through 10, initially 1.
The replay is an optional file.
The fullscreen option is initially off.
Allow reading the data folder.
Allow writing the saves folder.
Deny network access.
''')
        self.assertEqual(project.root, self.root.resolve())
        self.assertEqual(project.programs['main'], self.root / 'main.english')
        self.assertEqual(project.glossary, self.root / 'glossary.english')
        self.assertEqual(project.resources['report layouts'], self.root / 'data/layouts.json')
        self.assertEqual(project.libraries['commerce'].minimum_version, '1.4.0')
        self.assertEqual(project.libraries['trade'].exact_version, '2.0.0')
        self.assertEqual(project.libraries['commerce'].path, self.root / 'libraries/commerce')
        self.assertEqual(project.settings['column width'], 160)
        self.assertEqual(project.permissions, {'reading:data': True, 'writing:saves': True, 'network': False})
        self.assertEqual(project.parse_arguments(['--author', 'Sam', '--volume', '50%', '--speed', '3.5', '--replay', 'x', '--fullscreen']),
                         {'author': 'Sam', 'volume': 50, 'speed': 3.5, 'replay': 'x', 'fullscreen': True})
        self.assertEqual(project.parse_arguments([])['author'], 'Ada')
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            project.parse_arguments(['--speed', '11'])

    def test_rejects_unsafe_and_unknown_declarations(self):
        prefix = 'Project Test.\nVersion 1.0.0.\n'
        for sentence in ['The data comes from "../secret".', 'The data comes from "C:/secret".',
                         'Run an arbitrary command.', 'Requires EnglishScript 999.0.0 or later.',
                         'The volume is a percentage, initially 101%.',
                         'The speed is a number from 1 through 10, initially 11.',
                         'The main program is Main.\nThe main program is Other.',
                         'Deny network access.\nDeny network access.']:
            with self.subTest(sentence=sentence), self.assertRaises(ProjectError):
                self.load(prefix + sentence)

    def test_portable_names_settings_and_on_option(self):
        project = self.load('''Project Test.
Version 1.0.0.
The main program is Main Chapter.
Use the Report Terms glossary.
The title is "Hello".
The music is on.
The sound is off.
The fullscreen option is initially on.
The replay is an optional file.
''')
        self.assertEqual(project.programs['main'], self.root / 'main_chapter.english')
        self.assertEqual(project.glossary, self.root / 'report_terms.english')
        self.assertEqual(project.settings, {'title': 'Hello', 'music': True, 'sound': False})
        self.assertEqual(project.parse_arguments([]), {'fullscreen': True, 'replay': None})
        self.assertFalse(project.parse_arguments(['--no-fullscreen'])['fullscreen'])

    def test_rejects_bad_versions_and_nonfinite_numbers(self):
        for version in ['1.0', '1.0.nan', 'inf', '1.2.3.4']:
            with self.subTest(version=version), self.assertRaises(ProjectError):
                self.load(f'Project Test.\nVersion {version}.\n')
        with self.assertRaises(ProjectError):
            self.load('Project Test.\nVersion 1.0.0.\nThe size is ' + '9' * 400 + '.\n')

    def test_missing_required_metadata_and_help(self):
        with self.assertRaises(ProjectError):
            self.load('Project Test.\n')
        project = self.load('Project Test.\nVersion 1.0.0.\nUse the glossary.\n')
        self.assertEqual(project.glossary, self.root / 'glossary.english')
        with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as error:
            project.parse_arguments(['--help'])
        self.assertEqual(error.exception.code, 0)
        self.assertIn('usage:', output.getvalue())


if __name__ == '__main__':
    unittest.main()
