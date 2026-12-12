import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from englishscript.__main__ import main, test_program as run_examples
from englishscript._project_cli import dispatch


def project(tmp_path):
    (tmp_path / 'project.english').write_text('Project Example.\nVersion 1.0.0.\n# keep this comment\nThe main program is main.\n', encoding='utf-8')
    (tmp_path / 'main.english').write_text('Say "Hello".\n', encoding='utf-8')
    return tmp_path


class ProjectCLITests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = project(Path(temporary.name))
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.enterContext(contextlib.redirect_stderr(self.output))

    def test_dispatch_forwards_program_arguments(self):
        root = self.root
        calls = []
        self.assertTrue(dispatch(['run', str(root), '--author', 'Alice'], lambda args: calls.append(args) or 0) == 0)
        self.assertTrue(calls == [[str(root / 'main.english'), '--', '--author', 'Alice']])

    def test_run_keeps_strict_a11y_out_of_program_arguments(self):
        root = self.root
        calls = []
        self.assertEqual(dispatch(['run', str(root), '--strict-a11y', '--', '--language', 'en'],
                                  lambda args: calls.append(args) or 0), 0)
        self.assertEqual(calls, [[str(root / 'main.english'), '--strict-a11y', '--', '--language', 'en']])


    def test_default_project_does_not_consume_argument_value(self):
        root = self.root
        self.enterContext(contextlib.chdir(root))
        calls = []
        self.assertTrue(dispatch(['run', '--author', 'Alice', '--help'], lambda args: calls.append(args) or 0) == 0)
        self.assertTrue(calls == [[str(root / 'main.english'), '--', '--author', 'Alice', '--help']])


    def test_file_manifest_and_test_program_selection(self):
        root = self.root
        with (root / 'project.english').open('a', encoding='utf-8') as stream:
            stream.write('The test program is checks.\n')
        calls = []
        self.assertTrue(dispatch(['test', str(root / 'project.english')], lambda args: calls.append(args) or 0) == 0)
        self.assertTrue(calls == [[str(root / 'checks.english'), '--test']])


    def test_structured_scenarios_affect_status(self):
        example = SimpleNamespace(file=None, line=3, held=False, sentence='false', fact=None)
        program = SimpleNamespace(test=lambda seed=None: [], test_examples=lambda seed=None: {'failure': [example]})
        self.assertTrue(run_examples(program, 'example.english') == 1)
        self.assertTrue('DOES NOT HOLD' in self.output.getvalue())


    def test_install_checks_lock_and_update_refreshes(self):
        root = self.root
        self.assertTrue(main(['install', str(root)]) == 0)
        lock = root / 'dependencies.lock'
        self.assertTrue(lock.exists())
        lock.write_text('{}', encoding='utf-8')
        self.assertTrue(main(['install', str(root)]) == 1)
        self.assertTrue(main(['update', str(root)]) == 0)
        self.assertTrue(main(['install', str(root)]) == 0)


    def test_add_rejects_missing_without_modification(self):
        root = self.root
        manifest = root / 'project.english'
        before = manifest.read_bytes()
        self.assertTrue(main(['add', 'not_a_real_library', '--project', str(root)]) == 1)
        self.assertTrue(manifest.read_bytes() == before)


    def test_add_native_preserves_comments(self):
        root = self.root
        self.assertTrue(main(['add', 'random', '--project', str(root)]) == 0)
        text = (root / 'project.english').read_text(encoding='utf-8')
        self.assertTrue('# keep this comment' in text)
        self.assertTrue('Use the random library.' in text)
