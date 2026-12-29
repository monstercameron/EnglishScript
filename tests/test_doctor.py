import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import SYNTAX_MINOR, _doctor
from englishscript.__main__ import main
from englishscript.server import Server

REPO = Path(__file__).resolve().parents[1]
MANIFEST = '''Project Shop.
Version 1.0.0.
Requires EnglishScript 1.13.0 or later.
The main program is Main.
The test program is Tests.
The prices come from "data/prices.json".
Allow reading the data folder.
Deny network access.
'''


class DoctorCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / 'shop'
        self.write('project.english', MANIFEST)
        self.write('main.english', 'EnglishScript 1.41.\nUse the rates chapter.\nSay the fee.\n')
        self.write('rates.english', 'EnglishScript 1.41.\nLet the fee always be $3.\n')
        self.write('tests.english', 'EnglishScript 1.41.\nUse the rates chapter.\nFor example, the fee is $3.\n')
        self.write('data/prices.json', '{}')

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def library(self):
        self.write('libraries/rates/project.english', 'Project Rates.\nVersion 1.0.0.\nThe main program is rates.\n')
        source = self.write('libraries/rates/rates.english', 'Let the fee always be $3.\n')
        self.write('project.english', MANIFEST + 'Use the rates library version 1.0.0.\n')
        return source

    def codes(self, target=None):
        return _doctor.diagnose(target or self.root)['blockers']

    def cli(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main(['doctor', *map(str, arguments)])
        return status, output.getvalue()


class Findings(DoctorCase):
    def test_a_sound_project_has_no_blocker(self):
        status, text = self.cli(self.root)
        self.assertEqual(status, 0, text)
        self.assertIn('none found', text)

    def test_header_minimum_and_lock_entry_have_their_own_codes(self):
        self.write('main.english', f'EnglishScript 1.{SYNTAX_MINOR + 1}.\nSay 1.\n')
        self.assertEqual(self.codes(), ['header-newer-than-compiler'])
        self.write('main.english', 'Say 1.\n')
        self.write('project.english', MANIFEST.replace('1.13.0', f'1.{SYNTAX_MINOR + 1}.0'))
        self.assertEqual(self.codes(), ['project-minimum-unmet'])
        self.library()
        self.assertEqual(self.codes(), ['lock-missing'])
        self.write('dependencies.lock', '{"format": 1, "libraries": []}')
        self.assertEqual(self.codes(), ['lock-entry-missing'])

    def test_a_changed_library_names_the_lock_and_the_file(self):
        source = self.library()
        self.assertEqual(self.cli(self.root)[0], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['install', str(self.root)]), 0)
        self.assertEqual(self.codes(), [])
        source.write_text('Let the fee always be $4.\n', encoding='utf-8')
        report = _doctor.Diagnosis(self.root).report()
        self.assertEqual(report['blockers'], ['lock-differs'])
        self.assertEqual(report['findings'][0]['locations'], [str(self.root / 'dependencies.lock'), str(source)])

    def test_a_header_in_an_imported_chapter_is_seen(self):
        self.write('rates.english', f'EnglishScript 1.{SYNTAX_MINOR + 1}.\nLet the fee always be $3.\n')
        report = _doctor.Diagnosis(self.root).report()
        self.assertEqual(report['blockers'], ['header-newer-than-compiler'])
        self.assertEqual(report['findings'][0]['locations'], [f'{self.root / "rates.english"}:1'])

    def test_missing_and_repinned_chapters_differ(self):
        pin = 'sha256:' + '0' * 64
        self.write('main.english', f'Use the rates chapter (pinned "{pin}").\nSay the fee.\n')
        self.assertEqual(self.codes(), ['chapter-pin-differs'])
        self.write('main.english', 'Use the tariffs chapter.\nSay the fee.\n')
        self.assertEqual(self.codes(), ['chapter-missing'])

    def test_a_missing_path_and_a_folder_without_a_project(self):
        self.assertEqual(self.codes(self.root / 'absent'), ['path-missing'])
        self.assertEqual(self.codes(self.root / 'data'), ['manifest-missing'])

    def test_missing_optional_tools_do_not_block(self):
        with mock.patch.object(_doctor.shutil, 'which', return_value=None), \
                mock.patch.object(_doctor.importlib.util, 'find_spec', return_value=None):
            report = _doctor.diagnose(self.root)
        self.assertFalse(any(tool['available'] for tool in report['optional_tools']))
        self.assertEqual((report['blockers'], report['findings']), ([], []))

    def test_text_and_json_agree_on_blockers(self):
        self.write('main.english', f'EnglishScript 1.{SYNTAX_MINOR + 1}.\nUse the tariffs chapter.\n')
        self.library()
        status, encoded = self.cli(self.root, '--json')
        blockers = json.loads(encoded)['blockers']
        text_status, text = self.cli(self.root)
        shown = [line.rsplit('[', 1)[1].rstrip(']') for line in text.splitlines() if line.startswith('Blocker ')]
        self.assertEqual((status, text_status), (1, 1))
        self.assertEqual(shown, blockers)
        self.assertEqual(len(blockers), 3)


class Modes(DoctorCase):
    def modes(self, target):
        return {mode['mode']: mode for mode in _doctor.Diagnosis(target).report()['modes']}

    def test_folder_and_manifest_use_the_project(self):
        for target in (self.root, self.root / 'project.english'):
            report = _doctor.Diagnosis(target).report()
            chosen = report['modes'][0]
            self.assertEqual(report['requested']['mode'], 'project')
            self.assertEqual(chosen['entry'], str(self.root / 'main.english'))
            self.assertEqual(chosen['tests'], str(self.root / 'tests.english'))
            self.assertEqual(chosen['resources'], {'prices': str(self.root / 'data' / 'prices.json')})
            self.assertEqual(chosen['restrictions'], {'source': str(self.root / 'project.english'), 'read_folders': ['data'],
                                                      'write_folders': [], 'network': 'denied'})

    def test_a_declared_program_keeps_its_restrictions_alone(self):
        self.assertTrue(self.modes(self.root / 'main.english')['standalone']['uses_manifest'])

    def test_another_file_bypasses_the_manifest(self):
        for name in ('rates.english', 'tools/count.english'):
            self.write(name, 'Say 1.\n')
            report = _doctor.Diagnosis(self.root / name).report()
            standalone = report['modes'][1]
            self.assertEqual(report['requested']['mode'], 'standalone')
            self.assertEqual(standalone['entry'], str(self.root / name))
            self.assertFalse(standalone['uses_manifest'])
            self.assertEqual(standalone['resources'], {})
            self.assertIsNone(standalone['restrictions']['source'])
            self.assertIn('manifest-bypassed', [finding['code'] for finding in report['findings']])

    def test_the_modes_match_what_the_compiler_does(self):
        from englishscript import compile_file
        for name, applies in (('main.english', True), ('rates.english', False)):
            self.assertEqual(compile_file(self.root / name).compiler.project is not None, applies)
            self.assertEqual(self.modes(self.root / name)['standalone']['uses_manifest'], applies)

    def test_a_project_fault_does_not_block_an_unrelated_file(self):
        self.write('main.english', f'EnglishScript 1.{SYNTAX_MINOR + 1}.\n')
        report = _doctor.Diagnosis(self.root / 'rates.english').report()
        self.assertEqual(report['blockers'], [])
        self.assertIn('header-newer-than-compiler', [finding['code'] for finding in report['findings']])


class Safety(DoctorCase):
    def test_nothing_runs_connects_or_changes_and_secrets_stay_out(self):
        marker = self.root / 'data' / 'ran.txt'
        self.write('main.english', 'Write "ran" to the file "data/ran.txt".\nSay "started".\n')
        self.write('project.english', MANIFEST + 'The token is "manifest-secret-value".\n')
        before = {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        for path in (self.root, self.root / 'data'):
            path.chmod(0o555)
            self.addCleanup(path.chmod, 0o755)
        secret = 'sk-fake-0123456789'
        with mock.patch.dict(os.environ, {'FAKE_API_KEY': secret, 'ENGLISHSCRIPT_REVISION_LEDGER_KEY': secret}), \
                mock.patch('socket.socket', side_effect=AssertionError('the network was used')):
            status, text = self.cli(self.root)
            _, encoded = self.cli(self.root, '--json')
        self.assertEqual(status, 0, text)
        for output in (text, encoded):
            self.assertNotIn(secret, output)
            self.assertNotIn('manifest-secret-value', output)
            self.assertNotIn('started', output)
        self.assertFalse(marker.exists())
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()})

    def test_an_unreadable_sentence_is_not_quoted(self):
        self.write('project.english', MANIFEST + 'My password is hunter22.\n')
        status, text = self.cli(self.root)
        self.assertEqual(status, 1)
        self.assertIn('project.english:9', text)
        self.assertNotIn('hunter22', text)

    def test_home_and_secret_values_are_hidden(self):
        with mock.patch.dict(os.environ, {'MY_TOKEN': 'abcdef123'}):
            shown = _doctor.shareable({'a': ['/home/ann/shop', '/home/anna/shop', 'x abcdef123']}, '/home/ann')
        self.assertEqual(shown, {'a': ['~/shop', '/home/anna/shop', 'x [hidden]']})


class Compilers(DoctorCase):
    def test_a_loaded_package_that_is_not_the_checkout_is_shown(self):
        checkout = self.root.parent / 'checkout'
        package = checkout / 'englishscript'
        package.mkdir(parents=True)
        (checkout / 'pyproject.toml').write_text('[project]\nname = "englishscript"\n', encoding='utf-8')
        (package / 'compiler.py').write_text('SYNTAX_MAJOR = 1\nSYNTAX_MINOR = 99\n', encoding='utf-8')
        program = checkout / 'hello.english'
        program.write_text('Say "Hello".\n', encoding='utf-8')
        code = f'import sys; sys.path.insert(0, {str(REPO)!r}); from englishscript.__main__ import main; ' \
               f'sys.exit(main(["doctor", {str(program)!r}, "--json"]))'
        done = subprocess.run([sys.executable, '-I', '-c', code], cwd=checkout, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        found = next(item for item in report['findings'] if item['code'] == 'other-compiler-found')
        self.assertEqual(report['compiler']['package'], _doctor.shareable(str(REPO / 'englishscript')))
        self.assertEqual(found['locations'], [report['compiler']['package'], _doctor.shareable(str(package))])
        self.assertIn('1.99', found['message'])

    def test_an_installed_package_is_named_as_one(self):
        site = self.root / 'site-packages'
        (site / 'englishscript').mkdir(parents=True)
        (site / 'englishscript-1.40.0.dist-info').mkdir()
        self.assertEqual(_doctor._package_kind(site / 'englishscript'), 'installed package')
        self.assertEqual(_doctor._package_kind(REPO / 'englishscript'), 'workspace checkout')


class Editor(DoctorCase):
    def ask(self, params, workspace=None):
        server = Server(log=lambda text: None)
        server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                       'params': {'rootUri': (workspace or self.root).as_uri(), 'capabilities': {}}})
        for uri, text in params.pop('open', {}).items():
            server.handle({'jsonrpc': '2.0', 'method': 'textDocument/didOpen',
                           'params': {'textDocument': {'uri': uri, 'text': text, 'version': 1}}})
        return server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'englishscript/doctor', 'params': params})[-1]

    def imported(self, target=None):
        return json.loads(self.cli(target or self.root, '--json')[1])

    def test_matching_reports_give_no_mismatch(self):
        for workspace in (self.root, self.root.parent):
            answer = self.ask({'report': self.imported()}, workspace)['result']
            self.assertEqual(answer['mismatches'], [])
            self.assertEqual(answer['blockers'], [])

    def test_a_different_compiler_and_root_are_named(self):
        other = self.imported()
        other['compiler']['package'] = '/opt/other/englishscript'
        self.assertEqual([item['field'] for item in self.ask({'report': other})['result']['mismatches']], ['compiler location'])
        elsewhere = self.root.parent / 'copy'
        elsewhere.mkdir()
        (elsewhere / 'project.english').write_text(MANIFEST, encoding='utf-8')
        found = self.ask({'report': self.imported(elsewhere)})['result']['mismatches']
        self.assertEqual([item['field'] for item in found], ['root'])
        self.assertIn('copy', found[0]['other'])

    def test_the_unsaved_buffer_is_inspected_and_said_so(self):
        path = self.root / 'main.english'
        newer = f'EnglishScript 1.{SYNTAX_MINOR + 1}.\nSay 1.\n'
        result = self.ask({'open': {path.as_uri(): newer}})['result']
        self.assertEqual(result['blockers'], ['header-newer-than-compiler'])
        self.assertEqual({source['inspected'] for source in result['sources']}, {'editor buffer', 'saved file'})

    def test_a_foreign_report_is_refused(self):
        self.assertIn('not a report', self.ask({'report': {'format': 'x'}})['error']['message'])

    def test_the_command_line_compares_too(self):
        saved = self.write('data/report.json', json.dumps(self.imported()))
        self.assertNotIn('Mismatch', self.cli(self.root, '--compare', saved)[1])
        self.assertIn('root', self.cli(self.root / 'data', '--compare', saved)[1].split('Mismatch')[1])


if __name__ == '__main__':
    unittest.main()
