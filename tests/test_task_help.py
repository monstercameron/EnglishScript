import contextlib
import io
import json
import re
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import EnglishError, SYNTAX_MINOR, compile_source, _starter, _task_help
from englishscript.__main__ import main
from englishscript._help_entries import COMMANDS, EXAMPLES, HEADER, PROPOSALS
from englishscript.lexer import RULES
from englishscript.server import Server

INTENTS = {
    'private simulation of a payment': 'imagine',
    'see what would happen on a private copy': 'imagine',
    'make sure the answer never goes above 13': 'promise',
    'guarantee a maximum': 'promise',
    'keep going after a timeout and ask once more': 'retry',
    'do it again if it breaks': 'retry',
    'pay the customer back only if the parcel was late': 'conditional-refund',
    'conditional refund': 'conditional-refund',
}


class HelpCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.enterContext(contextlib.chdir(self.folder))

    def call(self, *arguments):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                status = main([str(item) for item in arguments])
            except SystemExit as stopped:
                status = stopped.code
        return status, output.getvalue(), errors.getvalue()

    def desk(self):
        for path, text in _starter.template_files('service', 'Service Desk').items():
            target = self.folder / 'desk' / path
            target.parent.mkdir(exist_ok=True)
            target.write_text(text, encoding='utf-8')
        return self.folder / 'desk'

    def ids(self, *arguments):
        return [item['id'] for item in json.loads(self.call('help', *arguments, '--json')[1])['results']]


class Entries(HelpCase):
    def test_every_example_runs_and_prints_what_is_published(self):
        option = {'run': (), 'test': ('--test',), 'prove': ('--prove',)}
        for entry in EXAMPLES:
            with self.subTest(entry['id']):
                path = self.folder / 'trial.english'
                path.write_text(self.call('help', entry['id'], '--source')[1], encoding='utf-8')
                if entry['kind'] == 'fragment':
                    self.assertIsNone(entry['output'])
                    self.assertEqual(self.call(path, '--check')[0], 0)
                    continue
                self.assertEqual(self.call(path, *option[entry['run']])[:2], (0, entry['output']))

    def test_since_is_the_first_header_that_accepts_the_example(self):
        for entry in EXAMPLES:
            with self.subTest(entry['id']):
                def accepts(minor):
                    try:
                        compile_source(entry['source'].replace(HEADER, f'EnglishScript 1.{minor}.'))
                        return True
                    except EnglishError:
                        return False
                first = int(entry['since'].split('.')[1]) if entry['since'] else 0
                self.assertTrue(accepts(first))
                self.assertFalse(first and accepts(first - 1))
                self.assertLessEqual(first, SYNTAX_MINOR)

    def test_every_command_is_taken_by_the_real_command_line(self):
        desk = self.desk()
        for entry in COMMANDS:
            for target in (desk, desk / 'desk.english'):
                found = _task_help.search(entry['id'], target)['results'][0]
                self.assertTrue(found['commands'])
                for item in found['commands']:
                    with self.subTest(item['command']):
                        arguments = shlex.split(item['command'])
                        self.assertEqual(arguments[:3], ['python', '-m', 'englishscript'])
                        if arguments[-1] == 'FIRST-LAST':
                            Path('sums.english').write_text(f'{HEADER}\nLet n be 2.\nLet m be n * 3.\nSay "{{m}}".\n', encoding='utf-8')
                            arguments[-2:] = ['sums.english', '3-3']
                        status, output, errors = self.call(*arguments[3:])
                        self.assertEqual(status, 0, output + errors)

    def test_every_command_an_example_offers_works(self):
        desk = self.desk()
        for target in (desk, desk / 'desk.english'):
            for entry in EXAMPLES:
                for item in _task_help.search(entry['id'], target)['results'][0]['commands'][1:]:
                    with self.subTest(item['command']):
                        arguments = shlex.split(item['command'])[3:]
                        if arguments[0].endswith('_example.english'):
                            Path(arguments[0]).write_text(entry['source'], encoding='utf-8')
                        status, output, errors = self.call(*arguments)
                        self.assertEqual(status, 0, output + errors)

    def test_references_point_at_known_rules_and_entries(self):
        for entry in EXAMPLES:
            self.assertLessEqual(set(entry['rules']), set(RULES), entry['id'])
        for entry in (*EXAMPLES, *PROPOSALS):
            self.assertLessEqual(set(entry['alternatives']), set(_task_help.BY_ID), entry['id'])
        self.assertEqual(len(_task_help.BY_ID), len(_task_help.ENTRIES))

    def test_every_section_exists_in_the_reference(self):
        text = (Path(__file__).resolve().parents[1] / 'docs' / 'SYNTAX.md').read_text(encoding='utf-8')
        for entry in EXAMPLES:
            self.assertTrue(re.search(rf'(?m)^#+ {re.escape(entry["section"])}[. ]', text), entry['id'])


class Searching(HelpCase):
    def test_intent_finds_a_reviewed_example(self):
        for query, wanted in INTENTS.items():
            self.assertEqual(_task_help.search(query)['results'][0]['id'], wanted, query)

    def test_the_three_ways_to_try_a_change_are_told_apart(self):
        report = _task_help.search('try a change without saving it')
        self.assertEqual([item['id'] for item in report['results']], ['imagine', 'undo', 'example'])
        self.assertEqual(len({item['summary'] for item in report['results']}), 3)

    def test_run_tests_fits_the_project_or_the_file(self):
        desk = self.desk()
        project = _task_help.search('run tests', desk)['results'][0]
        self.assertEqual([item['command'] for item in project['commands']], ['python -m englishscript test desk'])
        file = _task_help.search('run tests', desk / 'checks.english')['results'][0]
        self.assertEqual(file['commands'][0]['command'], 'python -m englishscript desk/checks.english --test')
        self.assertIn('this one file', file['commands'][0]['note'])

    def test_a_diagnostic_rule_finds_its_example(self):
        self.assertEqual(self.ids('undo_step'), ['rule:undo_step', 'undo'])

    def test_unknown_and_distant_searches_are_honest(self):
        status, output, _ = self.call('help', 'bake a chocolate cake')
        self.assertEqual(status, 1)
        self.assertIn('No task matches', output)
        self.assertEqual(_task_help.search('bake a chocolate cake')['status'], 'nothing')
        near = _task_help.search('write a purple sonnet about a letter')
        self.assertEqual(near['status'], 'alternatives')
        self.assertIn('Nothing matches closely', near['message'])

    def test_no_words_lists_every_task(self):
        self.assertEqual(self.ids(), [entry['id'] for entry in (*EXAMPLES, *COMMANDS)])

    def test_an_older_header_gets_a_reason_and_an_alternative(self):
        path = self.folder / 'old.english'
        path.write_text('EnglishScript 1.0.\nSay 1.\n', encoding='utf-8')
        report = _task_help.search('less than or equal sign', path)
        first = next(item for item in report['results'] if item['id'] == 'math-symbols')
        self.assertEqual(first['availability']['state'], 'unavailable')
        self.assertIn('1.25', first['availability']['message'])
        self.assertEqual(first['availability']['alternatives'], ['compare'])
        compare = _task_help.search('compare', path)['results'][0]
        self.assertEqual(compare['availability']['state'], 'available')

    def test_a_controlled_language_file_is_told_the_limit(self):
        path = self.folder / 'tienda.english'
        path.write_text('Este programa está escrito en español.\n', encoding='utf-8')
        self.assertEqual(_task_help.search('imagine', path)['results'][0]['availability']['state'], 'unavailable')

    def test_a_proposal_is_never_shown_as_syntax(self):
        proposed = {'id': 'proposal:tides', 'kind': 'proposal', 'title': 'Predict tides', 'issue': 1,
                    'summary': 'A proposal, not part of the language.', 'phrases': ('predict tides',),
                    'alternatives': ()}
        with mock.patch.object(_task_help, 'ENTRIES', (*_task_help.ENTRIES, proposed)), \
                mock.patch.dict(_task_help.BY_ID, {proposed['id']: proposed}), \
                mock.patch.dict(_task_help.PHRASES, {proposed['id']: [_task_help.words('predict tides')]}):
            found = _task_help.search('predict tides')['results'][0]
            self.assertEqual((found['kind'], found['availability']['state']), ('proposal', 'proposal'))
            self.assertNotIn('source', found)
            self.assertEqual(found['commands'], [])
            self.assertIn('not supported', self.call('help', found['id'])[1])

    def test_nothing_runs_connects_or_changes(self):
        desk = self.desk()
        before = {path: path.read_bytes() for path in self.folder.rglob('*') if path.is_file()}
        with mock.patch('socket.socket', side_effect=AssertionError('the network was used')), \
                mock.patch('englishscript.compiler.Program.run', side_effect=AssertionError('a program ran')):
            for query in ('run tests', 'imagine', 'web-page'):
                self.assertEqual(self.call('help', query, '--in', desk)[0], 0)
                self.assertEqual(self.call('help', query, '--in', desk, '--json')[0], 0)
        self.assertEqual(before, {path: path.read_bytes() for path in self.folder.rglob('*') if path.is_file()})

    def test_the_editor_and_the_command_line_agree(self):
        desk = self.desk() / 'desk.english'
        server = Server(log=lambda text: None)
        server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'rootUri': self.folder.as_uri()}})
        server.handle({'jsonrpc': '2.0', 'method': 'textDocument/didOpen',
                       'params': {'textDocument': {'uri': desk.as_uri(), 'text': desk.read_text(encoding='utf-8')}}})
        for query in ('try a change without saving it', 'run tests', 'undo_step', 'no such thing at all', *INTENTS):
            answer = server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'englishscript/help',
                                    'params': {'query': query, 'textDocument': {'uri': desk.as_uri()}}})[-1]['result']
            self.assertEqual(answer, json.loads(self.call('help', query, '--in', desk, '--json')[1]))


if __name__ == '__main__':
    unittest.main()
