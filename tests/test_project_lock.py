import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from englishscript._project_lock import check_lock, write_lock
from englishscript.lexer import EnglishError
from englishscript.project import load_project


class ProjectLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def project(self, folder, name, version='1.0.0', extra=''):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'project.english').write_text(
            f'Project {name}.\nVersion {version}.\n{extra}', encoding='utf-8')
        return load_project(folder)

    def test_no_dependencies_and_unrelated_file(self):
        project = self.project(self.root, 'Demo')
        write_lock(project)
        (self.root / 'notes.txt').write_text('unrelated', encoding='utf-8')
        check_lock(project)
        self.assertEqual(json.loads((self.root / 'dependencies.lock').read_text())['libraries'], [])

    def test_native_source_and_stale_lock(self):
        project = self.project(self.root, 'Demo', extra='Use the random library.\n')
        write_lock(project)
        check_lock(project)
        result = json.loads((self.root / 'dependencies.lock').read_text())
        self.assertIn('random.py', result['libraries'][0]['sources'])
        result['libraries'][0]['sources']['random.py'] = 'wrong'
        (self.root / 'dependencies.lock').write_text(json.dumps(result), encoding='utf-8')
        with self.assertRaisesRegex(EnglishError, 'out of date'):
            check_lock(project)

    def test_native_sources_read_from_zip_without_importing_module(self):
        from zipfile import Path as ZipPath
        from englishscript._project_lock import _native_sources
        archive = self.root / 'libraries.zip'
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('example.py', 'from . import _helper\nraise RuntimeError("must not import")')
            output.writestr('_helper.py', 'answer = 42')
        with zipfile.ZipFile(archive) as zipped:
            with patch('englishscript._project_lock.files', return_value=ZipPath(zipped)):
                self.assertEqual(set(_native_sources('example')), {'example.py', '_helper.py'})

    def test_local_transitive_and_source_change(self):
        project = self.project(self.root, 'Demo', extra='Use the alpha library version 1.0.0 or later.\n')
        alpha = self.root / 'libraries' / 'alpha'
        self.project(alpha, 'alpha', '1.2.0', 'Use the beta library version 2.0.0 or later.\n')
        self.project(alpha / 'libraries' / 'beta', 'beta', '2.0.0')
        (alpha / 'chapter.english').write_text('Say "hello".', encoding='utf-8')
        write_lock(project)
        check_lock(project)
        entries = json.loads((self.root / 'dependencies.lock').read_text())['libraries']
        self.assertEqual([entry['name'] for entry in entries], ['alpha', 'beta'])
        (alpha / 'chapter.english').write_text('Say "changed".', encoding='utf-8')
        with self.assertRaisesRegex(EnglishError, 'out of date'):
            check_lock(project)

    def test_the_campaign_lock_is_current(self):
        check_lock(load_project(Path(__file__).resolve().parent.parent / 'apps' / 'red-syntax'))

    def test_missing_library_version_and_lock(self):
        project = self.project(self.root, 'Demo', extra='Use the alpha library version 2.0.0 or later.\n')
        with self.assertRaisesRegex(EnglishError, 'missing'):
            check_lock(project)
        with self.assertRaisesRegex(EnglishError, 'missing'):
            write_lock(project)
        self.project(self.root / 'libraries' / 'alpha', 'alpha', '1.0.0')
        with self.assertRaisesRegex(EnglishError, '2.0.0 or later'):
            write_lock(project)

    def test_exact_version(self):
        project = self.project(self.root, 'Demo', extra='Use the alpha library version 1.2.0.\n')
        self.project(self.root / 'libraries' / 'alpha', 'alpha', '1.2.1')
        with self.assertRaisesRegex(EnglishError, 'needs version 1.2.0'):
            write_lock(project)

    def test_conflicting_transitive_library(self):
        project = self.project(self.root, 'Demo', extra='Use the alpha library version 1.0.0 or later.\nUse the beta library version 1.0.0 or later.\n')
        alpha = self.root / 'libraries' / 'alpha'
        self.project(alpha, 'alpha', extra='Use the beta library version 1.0.0 or later.\n')
        self.project(alpha / 'libraries' / 'beta', 'beta', '1.0.0')
        self.project(self.root / 'libraries' / 'beta', 'beta', '2.0.0')
        with self.assertRaisesRegex(EnglishError, 'conflicting'):
            write_lock(project)


if __name__ == '__main__':
    unittest.main()
