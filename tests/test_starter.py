import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _starter
from englishscript.__main__ import main
from englishscript.server import Server

REPO = Path(__file__).resolve().parents[1]


def guide_commands(text):
    blocks = re.findall(r'```console\n(.*?)```', text, re.S)
    inline = re.findall(r'`(python -m englishscript [^`]+)`', text)
    return [line for block in blocks for line in block.splitlines()] + inline


class StarterCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.enterContext(contextlib.chdir(self.folder))

    def call(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main([str(item) for item in arguments])
        return status, output.getvalue()

    def made(self, example, name='my-desk'):
        status, output = self.call('new', name, '--example', example)
        self.assertEqual(status, 0, output)
        return self.folder / name

    def everything(self):
        return {str(path.relative_to(self.folder)): path.read_bytes() if path.is_file() else None
                for path in self.folder.rglob('*')}


class Templates(StarterCase):
    def test_every_guide_command_passes_offline(self):
        for example in _starter.TEMPLATES:
            project = self.made(example, example)
            commands = guide_commands((project / 'GUIDE.md').read_text(encoding='utf-8'))
            self.assertGreaterEqual(len(commands), 5)
            with contextlib.chdir(project), mock.patch('socket.socket', side_effect=AssertionError('the network was used')):
                for command in commands:
                    with self.subTest(example=example, command=command):
                        arguments = shlex.split(command)
                        self.assertEqual(arguments[:3], ['python', '-m', 'englishscript'])
                        status, output = self.call(*arguments[3:])
                        self.assertEqual(status, 0, output)

    def test_the_guided_edit_fails_as_described_and_can_be_restored(self):
        for example, template in _starter.TEMPLATES.items():
            with self.subTest(example):
                project = self.made(example, example)
                name, before, after = template['first_edit']
                source = project / name
                text = source.read_text(encoding='utf-8')
                guide = (project / 'GUIDE.md').read_text(encoding='utf-8')
                self.assertEqual(text.count(before + '\n'), 1)
                self.assertIn(f'`{before.strip()}`', guide)
                self.assertIn(f'`{after.strip()}`', guide)
                source.write_text(text.replace(before + '\n', after + '\n'), encoding='utf-8')
                status, output = self.call('prove', project)
                self.assertEqual(status, 1)
                self.assertIn('DOES NOT HOLD', output)
                for shown in re.findall(r'```text\n(.*?)```', guide, re.S):
                    self.assertIn(shown.strip(), output)
                for command in ('run', 'check', 'test'):
                    status, output = self.call(command, project)
                    self.assertEqual(status, 1, command)
                    self.assertIn(name, output)
                source.write_text(text, encoding='utf-8')
                for command in ('run', 'check', 'test', 'prove'):
                    self.assertEqual(self.call(command, project)[0], 0, command)

    def test_the_rule_is_written_in_one_place(self):
        texts = _starter.TEMPLATES['service']['files']
        self.assertEqual([name for name, text in texts.items() if 'To budget' in text], ['budgets.english'])

    def test_a_moved_project_works_in_a_path_with_spaces(self):
        project = self.made('service')
        self.assertFalse(any(str(self.folder).encode() in data for data in self.everything().values() if data))
        moved = self.folder / 'other place' / 'the desk'
        moved.parent.mkdir()
        shutil.move(project, moved)
        for command in ('run', 'check', 'test', 'prove'):
            self.assertEqual(self.call(command, moved)[0], 0, command)

    def test_a_fresh_process_accepts_it(self):
        project = self.made('service')
        done = subprocess.run([sys.executable, '-m', 'englishscript', 'test', '.'], cwd=project, capture_output=True,
                              text=True, env={**os.environ, 'PYTHONPATH': str(REPO)})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('2 held', done.stdout)


class Safety(StarterCase):
    def refused(self, *arguments):
        before = self.everything()
        status, output = self.call('new', *arguments)
        self.assertEqual(status, 1, output)
        self.assertEqual(self.everything(), before)
        return output

    def test_preview_lists_every_file_and_writes_none(self):
        status, output = self.call('new', 'my-desk', '--example', 'service', '--preview')
        self.assertEqual((status, self.everything()), (0, {}))
        project = self.made('service')
        for path in project.rglob('*'):
            self.assertIn(path.name, output)

    def test_an_existing_destination_is_left_alone(self):
        (self.folder / 'empty').mkdir()
        (self.folder / 'full').mkdir()
        (self.folder / 'full' / 'desk.english').write_text('Say 1.\n', encoding='utf-8')
        (self.folder / 'file').write_text('kept', encoding='utf-8')
        (self.folder / 'link').symlink_to(self.folder / 'nowhere')
        for name in ('empty', 'full', 'file', 'link'):
            for extra in ((), ('--preview',)):
                self.assertIn('already exists', self.refused(name, '--example', 'service', *extra))

    def test_an_escaping_path_is_refused(self):
        inside = self.folder / 'inside'
        inside.mkdir()
        with contextlib.chdir(inside):
            self.assertIn('leaves the folder', self.refused('../outside'))
        self.assertIn('There is no folder', self.refused('absent/my-desk'))

    def test_a_template_cannot_leave_or_repeat_a_file(self):
        for files in ({'../x.english': ''}, {'/x.english': ''}, {'a.english': '', 'A.english': ''}):
            with mock.patch.dict(_starter.TEMPLATES['minimal'], {'files': files}):
                self.refused('my-desk')

    def test_any_failure_leaves_nothing(self):
        broken = {**_starter.MINIMAL, 'main.english': 'Sya 1.\n'}
        with mock.patch.dict(_starter.TEMPLATES['minimal'], {'files': broken, 'first_edit': ('main.english', 'Sya 1.'),
                                                             'test': ('main.english', 'Sya 1.')}):
            self.assertIn('does not pass check', self.refused('my-desk'))
        for name in ('_check', '_place'):
            with mock.patch.object(_starter, name, side_effect=OSError('the disk is full')):
                self.refused('my-desk')
        with mock.patch.object(_starter.os, 'rename', side_effect=OSError('the disk is full')):
            self.refused('my-desk')

    def test_a_destination_made_meanwhile_is_not_replaced(self):
        def appear(folder):
            (self.folder / 'my-desk').mkdir()
            (self.folder / 'my-desk' / 'mine.txt').write_text('mine', encoding='utf-8')
        with mock.patch.object(_starter, '_check', side_effect=appear):
            self.assertEqual(self.call('new', 'my-desk')[0], 1)
        self.assertEqual(self.everything(), {'my-desk': None, 'my-desk/mine.txt': b'mine'})


class Editor(StarterCase):
    def ask(self, **params):
        server = Server(log=lambda text: None)
        server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'rootUri': self.folder.as_uri()}})
        return server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'englishscript/newProject', 'params': params})[-1]

    def test_the_editor_previews_unless_told_to_write(self):
        self.assertEqual(len(self.ask(folder='my-desk', example='service')['result']['files']), 5)
        self.assertEqual(self.everything(), {})

    def test_the_editor_makes_the_same_project_and_links_the_rule_and_test(self):
        result = self.ask(folder='my-desk', example='service', preview=False)['result']
        shown = json.loads(self.call('new', 'second', '--example', 'service', '--json')[1])
        self.assertEqual([item['path'] for item in result['files']], [item['path'] for item in shown['files']])
        edit = result['first_edit']
        self.assertEqual(edit['location']['uri'], (self.folder / 'my-desk' / 'budgets.english').as_uri())
        line = (self.folder / 'my-desk' / 'budgets.english').read_text(encoding='utf-8').splitlines()[
            edit['location']['range']['start']['line']]
        self.assertEqual(line.strip(), 'The answer is $13.')
        self.assertTrue(result['test']['location']['uri'].endswith('/checks.english'))

    def test_the_editor_stays_inside_its_folder(self):
        for folder in ('../x', str(self.folder.parent / 'x'), ''):
            self.assertIn('error', self.ask(folder=folder, preview=False), folder)
        self.assertEqual(self.everything(), {})


if __name__ == '__main__':
    unittest.main()
