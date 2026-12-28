import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from englishscript import EnglishError, _change_compare, _question_cases, _review, compile_source, extract
from englishscript._merge_check import Tree, check_merge
from englishscript.compiler import prove_source
from englishscript.describe import compute_ast_sha256
from englishscript.server import Server

ROOT = Path(__file__).resolve().parent.parent
HEADER = 'EnglishScript 1.41.\n'
SLOW = HEADER + '''To work out the slow (number) of a place (number):
  If the place is less than 2:
    The answer is 1.
  The answer is the slow of (the place - 1) + the slow of (the place - 2).

'''
ENDLESS = SLOW + 'Say the slow of 80.\n'
EXAMPLED = SLOW + 'For example, the slow of 80 is 5.\n'
CONSTANT = SLOW + 'Let the big (number) always be worked out before running:\n  The answer is the slow of 80.\nSay the big.\n'
PROMISED = SLOW + '''To work out the doubled (number) of a place (number):
  By the end, the answer is at least 1.
  The answer is 2 * the slow of the place.

Say the doubled of 80.
'''
SELECTED = SLOW + '''Let the price be 10.
Let the tax be the price / 5.
Let the owed be the price + the tax.
Say the owed.
Say the slow of 80.
'''
LONG = HEADER + '''To work out the count (number) of a size (number):
  Let the total be 0.
  Repeat the size times:
    Add 1 to the total.
  The answer is the total.

For example, the count of 300000 is 300000.
'''
GAVE_UP = 'I stopped running this after 2,000 sentences, while carrying out "{}" on line {}. It may never finish.'


def ended(*args, timeout=120):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=timeout, cwd=ROOT)


class Checking(unittest.TestCase):
    """Nothing here may run on: a run that does fails the test by its timeout."""

    def test_a_value_that_calls_itself_in_fibonacci_is_still_checked(self):
        lines = (ROOT / 'examples' / 'fibonacci.english').read_text(encoding='utf-8').split('\n')
        self.assertTrue(lines[9].strip().startswith('Set the earlier to '), lines[9])
        lines[9] = '    Set the earlier to the fibonacci at 7.'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fibonacci.english'
            path.write_text('\n'.join(lines), encoding='utf-8')
            for flag in ('--lint', '--check'):
                with self.subTest(flag):
                    done = ended('-m', 'englishscript', str(path), flag)
                    self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            done = ended('-m', 'englishscript', str(path))
            self.assertIn('keeps using itself', done.stdout + done.stderr)

    def test_compiling_linting_and_proving_never_run_the_program(self):
        code = ('import sys, englishscript\nfrom englishscript.compiler import prove_source\nsource = sys.argv[1]\n'
                'try:\n    englishscript.compile_source(source)\nexcept englishscript.EnglishError as error:\n'
                '    print(error.message)\nenglishscript.lint(source)\n'
                'print([result.status for result in prove_source(source)[0]])')
        for name, source in (('endless', ENDLESS), ('exampled', EXAMPLED), ('promised', PROMISED)):
            with self.subTest(name):
                done = ended('-c', code, source)
                self.assertEqual(done.returncode, 0, done.stderr)
                if name == 'promised':
                    self.assertIn('in the cases I ran', done.stdout)

    def test_a_value_worked_out_before_running_gives_up_and_names_its_sentence(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(CONSTANT)
        self.assertIn('exceeded the step limit', caught.exception.message)
        self.assertEqual(caught.exception.line.text.strip(),
                         'Let the big (number) always be worked out before running:')


class RunsNobodyAskedFor(unittest.TestCase):
    def test_a_comparison_gives_up_at_the_same_sentence_each_time(self):
        with mock.patch.object(_change_compare, 'MOST_SENTENCES', 2_000):
            for source, sentence in ((ENDLESS, 'Say the slow of 80.'), (EXAMPLED, 'For example, the slow of 80 is 5.')):
                with self.subTest(sentence):
                    versions = [_change_compare.read_version(source, '.') for _ in range(2)]
                    for version in versions:
                        self.assertEqual(version.run_problem, GAVE_UP.format(sentence, 7))
                        self.assertEqual((version.unfinished, version.examples), (True, []))

    def test_a_long_example_is_compared_as_before(self):
        version = _change_compare.read_version(LONG, '.')
        self.assertEqual((version.run_problem, version.unfinished, [one.held for one in version.examples]), (None, False, [True]))

    def test_a_merge_that_could_not_be_run_is_undecided(self):
        sides = [ENDLESS, SLOW + 'Say 1.\nSay the slow of 80.\n', ENDLESS + 'Say 2.\n']
        pin = 'sha256:' + compute_ast_sha256(sides[0], folder='.', program=prove_source(sides[0], folder='.', name='a.english')[2])
        with mock.patch.object(_change_compare, 'MOST_SENTENCES', 2_000):
            report = check_merge(*(Tree(side, '.', 'a.english') for side in sides), None, pin, samples=5)
        ran = [row for row in report['findings'] if row['requirement'] == 'The combined program runs to its end.']
        self.assertEqual([row['status'] for row in ran], ['undecided'], report['findings'])
        self.assertIn('I stopped running this after 2,000 sentences', ran[0]['detail'])

    def test_the_editor_offers_a_verb_without_running_for_ever(self):
        server = Server(lambda message: None)
        uri = (ROOT / 'selected.english').as_uri()
        server.did_open({'textDocument': {'uri': uri, 'version': 1, 'text': SELECTED}})
        first = SELECTED.split('\n').index('Let the tax be the price / 5.')
        chosen = {'start': {'line': first, 'character': 0}, 'end': {'line': first + 2, 'character': 0}}
        asked = {'textDocument': {'uri': uri, 'version': 1}, 'range': chosen, 'context': {'diagnostics': []}}
        with mock.patch.object(extract, 'MOST_SENTENCES', 2_000):
            actions = server.code_action(asked)
            report = server.extract_verb(asked)
        self.assertIn('refactor.extract', [action['kind'] for action in actions])
        self.assertEqual(report['evidence']['run_stopped'], GAVE_UP.format('Say the slow of 80.', 11))
        self.assertFalse(report['evidence']['ran_alike'])
        self.assertIn('Not run    I stopped running this', extract.render(report))

    def test_the_sample_run_for_an_open_question_gives_up(self):
        program = compile_source(ENDLESS, prove=False)
        with mock.patch.object(_question_cases, 'MOST_SENTENCES', 2_000):
            _, said, ran = _question_cases.prepared(program.compiler, program)
        self.assertEqual((said, ran), ([GAVE_UP.format('Say the slow of 80.', 7)], False))

    def test_the_run_of_a_reviewed_case_gives_up(self):
        program = compile_source(ENDLESS, prove=False)
        with mock.patch.object(_review, 'MOST_SENTENCES', 2_000), \
                mock.patch.object(_review, 'compiled', return_value=program), \
                mock.patch.object(_review, 'probe_text', return_value=''):
            found = _review.outcome(None, None, [], SimpleNamespace(watched=[]))
        self.assertEqual(found, {'result': 'stopped', 'says': GAVE_UP.format('Say the slow of 80.', 7)})


if __name__ == '__main__':
    unittest.main()
