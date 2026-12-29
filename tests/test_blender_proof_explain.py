import contextlib
import io
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from englishscript import compile_source
from englishscript._proof_explain import WITHHELD, explain_proof, render
from englishscript import _proof_explain
from englishscript.__main__ import main
from englishscript.compiler import prove_source
from englishscript.lexer import EnglishError
from englishscript.server import Server

HEADER = 'EnglishScript 1.41.\n'
BUDGET = HEADER + '''To work out the allowance (USD) of a surplus (USD):
  By the end, the answer is at most $13.
  If the surplus is less than $0:
    The answer is $0.
  If the surplus is more than $13:
    The answer is $13.
  The answer is the surplus.
'''
NO_CAP = BUDGET.replace('  If the surplus is more than $13:\n    The answer is $13.\n', '')
LOOP = HEADER + '''Let the total be 0.
Repeat 5 times:
  Each time round, the total is at least 0.
  Add 1 to the total.
In every case, the total is at most 5.
'''
CALL = HEADER + '''An account has a balance (USD).
To top up an account:
  Add $5 to the account's balance.

To settle an account, giving (USD):
  This verb works only when the account's balance is at most $10.
  Top up the account.
  In every case, the account's balance is at most $10.
  The answer is the account's balance.
'''
DEAD = HEADER + '''Let the count be 5.
If the count is less than 3:
  In every case, the count is 0.
'''
ASSUMED = HEADER + '''Ask "Rate?" and let the live rate (number) be the reply.
An assumption called rate floor is that the live rate is at least 1.
Provided rate floor:
  In every case, the live rate is at least 1.
'''
PRODUCT = HEADER + '''To scale a size (number) by a rate (number), giving (number):
  This verb works only when the size is at least 0 and the rate is at least 0.
  By the end, the answer is at least 2 * the size * the rate.
  Let the area be the size * the size + the rate * the rate.
  The answer is the area.
'''
UNFOLLOWED = HEADER + '''Ask "Note?" and let the note (text) be the reply.
Let the count be 2.
Set the count to the note as a number or else 0.
In every case, the count is at most 5.
'''
PRIVATE = HEADER + '''An account has a private balance (USD).
To check an account:
  This verb works only when the account's balance is at least $4321.
  In every case, the account's balance is at most $5000.
'''


def branches(report):
    return [branch for check in report['checks'] for branch in check['branches']]


def needed(branch):
    return [step['line'] for step in branch['path'] if step.get('needed')]


class Explained(unittest.TestCase):
    def explain(self, source, line, **options):
        report = explain_proof(source, line, None, 'desk.english', **options)
        lines = source.splitlines()
        for branch in branches(report):
            for step in branch['path']:
                if step['kind'] != 'left out':
                    self.assertEqual(step['sentence'], lines[step['line'] - 1].strip())
                    self.assertEqual(step['file'], 'desk.english')
            self.assertTrue(branch.get('because') or 'counterexample' in branch or 'unresolved' in branch)
        verdict = {'holds': 'holds', 'fails': 'does not hold', 'unknown': 'cannot tell'}
        statuses = [verdict[one.status] for one in prove_source(source)[0] if one.line is not None and int(one.line.number) == line]
        self.assertIn(report['verdict'], statuses)
        return report

    def test_the_budget_traces_three_returns_and_what_establishes_the_last(self):
        report = self.explain(BUDGET, 3)
        self.assertEqual((report['verdict'], report['truncated'], report['case']), ('holds', False, None))
        self.assertEqual([branch['result'] for branch in branches(report)], ['holds'] * 3)
        self.assertEqual([branch['path'][-1]['line'] for branch in branches(report)], [5, 7, 8])
        self.assertEqual([needed(branch) for branch in branches(report)], [[], [], [6]])
        self.assertEqual(branches(report)[2]['known'], [{'value': 'the answer', 'known': 'at least $0 and at most $13'}])
        self.assertIn('line 6: If the surplus is more than $13: no  [needed]', render(report))

    def test_without_the_bound_there_is_a_real_case_and_no_success(self):
        report = self.explain(NO_CAP, 3)
        self.assertEqual(report['verdict'], 'does not hold')
        last = branches(report)[-1]
        self.assertEqual((last['result'], last['counterexample']), ('does not hold', report['counterexample']))
        self.assertEqual(report['case']['status'], 'reproduced')
        self.assertTrue(report['stopped_early'])
        self.assertNotEqual(report['source_sha256'], self.explain(BUDGET, 3)['source_sha256'])

    def test_facts_that_are_each_spare_are_not_called_needed(self):
        source = HEADER + '''To trim a size (number), giving (number):
  This verb works only when the size is at most 5.
  By the end, the answer is at most 9.
  If the size is less than 7:
    The answer is the size.
  The answer is 1.
'''
        first = branches(self.explain(source, 4))[0]
        self.assertEqual(needed(first), [])
        self.assertIn('no single one', first['because'])

    def test_a_loop_shows_its_start_and_a_round(self):
        report = self.explain(LOOP, 4)
        self.assertEqual([check['stage'] for check in report['checks']], ['when the loop starts', 'at the end of a round'])
        self.assertEqual(needed(report['checks'][1]['branches'][0]), [4])

    def test_a_loop_that_forgets_a_bound_is_where_it_was_lost(self):
        report = self.explain(LOOP, 6)
        self.assertEqual(report['verdict'], 'cannot tell')
        lost = branches(report)[0]['unresolved']['lost_fact']
        self.assertEqual(lost['stopped_by']['line'], 3)
        self.assertEqual(lost['still_known'], [{'value': 'the total', 'known': 'at least 0'}])
        self.assertIsNone(report['case'])

    def test_a_fact_lost_across_a_call(self):
        report = self.explain(CALL, 9)
        self.assertNotEqual(report['verdict'], 'holds')
        branch = branches(report)[0]
        lost = branch.get('lost_fact') or branch['unresolved']['lost_fact']
        self.assertEqual(lost['stopped_by']['sentence'], 'Top up the account.')

    def test_an_unreachable_promise_is_labelled(self):
        report = self.explain(DEAD, 4)
        self.assertEqual((report['verdict'], report['reachable'], report['checks']), ('holds', False, []))
        self.assertEqual([(way['line'], way['outcome']) for way in report['ruled_out']], [(3, 'yes')])
        self.assertIn('no path reaches it', render(report))

    def test_an_assumption_comes_with_its_source(self):
        report = self.explain(ASSUMED, 5)
        self.assertEqual([(one['name'], one['source']['line']) for one in report['assumptions']], [('rate floor', 3)])
        self.assertEqual(needed(branches(report)[0]), [3])

    def test_a_product_the_prover_cannot_bound_says_what_limits_it(self):
        report = self.explain(PRODUCT, 4)
        found = branches(report)[0]['unresolved']
        self.assertEqual(report['verdict'], 'cannot tell')
        self.assertIn('product', found['reason'])
        self.assertIn('arithmetic', found['cause'])
        self.assertEqual(found['limited_by']['sentence'], 'Let the area be the size * the size + the rate * the rate.')
        self.assertIn('It stops at line 5', render(report))

    def test_a_value_the_prover_cannot_follow_names_its_sentence(self):
        report = self.explain(UNFOLLOWED, 5)
        found = branches(report)[0]['unresolved'] if report['checks'] else report['why_no_branches']
        self.assertEqual(report['verdict'], 'cannot tell')
        self.assertEqual(found['limited_by']['line'], 4)

    def test_private_values_are_never_shown(self):
        report = self.explain(PRIVATE, 5)
        text = json.dumps({**report, 'claim': None, 'checks': [
            {**check, 'branches': [{**branch, 'path': None} for branch in check['branches']]} for check in report['checks']]})
        self.assertNotIn('4321', text)
        self.assertNotIn('$', text)
        self.assertEqual((report['message'], report['counterexample'], report['case']), (WITHHELD, WITHHELD, None))

    def test_cutting_an_explanation_short_keeps_the_verdict(self):
        steps = ''.join(f'  Let part {word} be the surplus + ${at}.\n' for at, word in enumerate(
            ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')))
        source = BUDGET.replace('  The answer is the surplus.\n', steps + '  The answer is the surplus.\n')
        for name, limit in (('MAX_STEPS', 4), ('MAX_BRANCHES', 1), ('MAX_PROBES', 1), ('MAX_RECORDED', 2)):
            with self.subTest(name), unittest.mock.patch.object(_proof_explain, name, limit):
                report = self.explain(source, 3)
                self.assertEqual((report['verdict'], report['truncated']), ('holds', True))
                self.assertIn('The verdict was not', render(report))

    def test_tracing_changes_no_result(self):
        for source in (BUDGET, NO_CAP, LOOP, CALL, DEAD, ASSUMED, PRODUCT, PRIVATE):
            before = [(one.status, one.message) for one in prove_source(source)[0]]
            for line in {int(one.line.number) for one in prove_source(source)[0] if one.line is not None}:
                explain_proof(source, line)
            self.assertEqual([(one.status, one.message) for one in prove_source(source)[0]], before)

    def test_a_backend_with_only_a_verdict_says_so(self):
        def only_verdict(source, *rest, **options):
            results, rules, compiler = prove_source(source)
            for one in results:
                one.status, one.message = 'unknown', 'Lean did not finish.'
            return results, rules, compiler
        with unittest.mock.patch('englishscript.compiler.prove_source', only_verdict):
            report = explain_proof(BUDGET, 3, prover='lean')
        self.assertEqual((report['verdict'], report['evidence'], report['checks']), ('cannot tell', 'verdict only', []))
        self.assertIn('no branches', render(report))

    def test_other_lines_and_bad_lines(self):
        report = explain_proof(BUDGET, 6)
        self.assertEqual((report['found'], [one['line'] for one in report['promises']]), (False, [3]))
        with self.assertRaises(EnglishError):
            explain_proof(BUDGET, 'six')


class Places(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / 'rules.english').write_text(BUDGET, encoding='utf-8')
        self.main = self.root / 'main.english'
        self.main.write_text(HEADER + 'Use the rules chapter.\nSay the allowance of $20.\n', encoding='utf-8')
        (self.root / 'project.english').write_text(
            'Project Desk.\nVersion 1.0.0.\nThe main program is main.\n', encoding='utf-8')

    def cli(self, *arguments):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                status = main([str(one) for one in arguments])
            except SystemExit as stop:
                status = stop.code
        return status, output.getvalue(), errors.getvalue()

    def test_a_line_of_a_chapter_from_the_file_and_the_project(self):
        status, output, _ = self.cli(self.main, '--prove', '--explain-proof', 'rules.english:3', '--json')
        report = json.loads(output)
        self.assertEqual((status, report['claim']['file'], needed(branches(report)[2])), (0, 'rules.english', [6]))
        status, output, _ = self.cli('prove', self.root, '--explain-proof', 'rules.english:3', '--json')
        self.assertEqual((status, json.loads(output)['checks']), (0, report['checks']))

    def test_the_ledger_names_the_chapter(self):
        status, output, _ = self.cli(self.main, '--prove')
        self.assertEqual(status, 0)
        self.assertIn('rules.english, line 3', output)

    def test_options_that_do_not_go_together(self):
        for extra, said in ((['--explain-proof', '3'], '--explain-proof goes with --prove'),
                            (['--prove', '--explain-proof', '3', '--write-case', 'x.txt'],
                             "--explain-proof doesn't go with --write-case")):
            status, _, errors = self.cli(self.main, *extra)
            self.assertEqual(status, 2)
            self.assertIn(said, errors)

    def test_the_editor_gets_the_same_report_for_unsaved_text(self):
        server = Server(lambda message: None)
        uri = self.main.as_uri()
        server.did_open({'textDocument': {'uri': uri, 'version': 4, 'text': NO_CAP}})
        report = server.explain_proof({'textDocument': {'uri': uri}, 'line': 3})
        self.assertEqual((report['verdict'], report['documentVersion']), ('does not hold', 4))


class Small(unittest.TestCase):
    def test_imagine_takes_the(self):
        said = []
        compile_source(HEADER + 'Imagine the preview (USD):\n  The answer is $4.\nSay "{preview}".\n').run(said.append)
        self.assertEqual(said, ['$4'])

    def test_a_newer_header_suggests_a_newer_compiler(self):
        for version, newer in (('1.99', True), ('0.5', False)):
            with self.assertRaises(EnglishError) as caught:
                compile_source(f'EnglishScript {version}.\nSay 1.\n')
            self.assertEqual('newer compiler' in str(caught.exception.hint), newer)


if __name__ == '__main__':
    unittest.main()
