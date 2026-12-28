import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.compiler import prove_source
from englishscript.extract import ExtractRefused, extract, main, render
from englishscript.server import Refused, Server

HEADER = 'EnglishScript 1.41.\n'
ORDER = HEADER + '''Let units be 3.
Let unit cost be $4.
Let postage be $2.
Let charge be units * unit cost. # before postage
Let total be charge + postage.
Say "{total}".
For example, total is $14.
'''
ROLES = {'units': 'a quantity', 'unit cost': 'at a rate', 'postage': 'with a fee'}
ACCOUNT = HEADER + '''An account has a balance (USD) and a fee (USD).
# What is owed.
To settle an account by a rate (number), giving (USD):
  If the rate is more than 2:
    Let base be the account's balance * the rate.
    Let owed be base + the account's fee.
    The answer is owed.
  Set the account's balance to $0.
  The answer is $1.
'''
BOX = HEADER + '''A parcel has a weight (number).
There is a parcel called Box whose weight is 3.
Let load be Box's weight * 2.
'''


def said(source):
    lines = []
    compile_source(source).run(lines.append)
    return lines


CAPPED = HEADER + '''An account has a balance (USD) and a fee (USD).
To settle an account, giving (USD):
  This verb works only when the account's fee is at most $5 and the account's balance is at most $10.
  By the end, the answer is at most {}.
  Let base be the account's balance * 2.
  Let owed be base + the account's fee.
  The answer is owed.
'''


class Extracted(unittest.TestCase):
    def refused(self, source, first, last, **options):
        with self.assertRaises(ExtractRefused) as caught:
            extract(source, first, last, **options)
        return caught.exception

    def test_the_example_becomes_a_typed_verb_that_gives_14_dollars(self):
        report = extract(ORDER, 5, 6, 'price', ROLES)
        self.assertEqual(report['heading'], 'To price a quantity (number) at a rate (USD) with a fee (USD), giving (USD):')
        self.assertEqual(report['call'], 'Price units at unit cost with postage and let total be the result.')
        self.assertIn('  Let charge be the quantity * the rate. # before postage\n  The answer is charge + the fee.\n', report['text'])
        self.assertEqual((said(ORDER), said(report['text'])), (['$14'], ['$14']))
        self.assertEqual((report['evidence']['ran_alike'], report['evidence']['sampled']), (True, 200))
        self.assertEqual(report['kept_inside'], ['charge'])

    def test_without_names_it_still_gives_a_program_that_works(self):
        report = extract(ORDER, 5, 6)
        self.assertEqual([one['role'] for one in report['inputs']], ['given units', 'given unit cost', 'given postage'])
        self.assertEqual(said(report['text']), ['$14'])

    def test_two_values_used_later_are_both_named(self):
        error = self.refused(ORDER.replace('Say "{total}"', 'Say "{total} {charge}"'), 5, 6)
        self.assertIn('"charge" (line 7)', str(error))
        self.assertIn('"total" (line 7)', str(error))

    def test_a_value_changed_inside_is_what_the_verb_gives(self):
        source = HEADER + 'Let n be 2.\nLet m be n * 3.\nSet m to m + 1.\nSay "{m}".\n'
        self.assertEqual(said(extract(source, 3, 4)['text']), ['7'])

    def test_names_that_are_taken_come_with_one_that_works(self):
        for roles in ({'units': 'a total'}, {'units': 'a charge'}, {'units': 'a let'}):
            error = self.refused(ORDER, 5, 6, roles=roles)
            self.assertEqual(said(extract(ORDER, 5, 6, roles={'units': error.suggestion})['text']), ['$14'])
        error = self.refused(ORDER, 5, 6, verb='let')
        self.assertEqual(said(extract(ORDER, 5, 6, error.suggestion)['text']), ['$14'])
        error = self.refused(ORDER, 5, 6, roles={'unit cost': 'at a rate', 'postage': 'at a fee'})
        extract(ORDER, 5, 6, roles={'unit cost': 'at a rate', 'postage': error.suggestion})
        self.assertIn('need', str(self.refused(ORDER, 5, 6, roles={'weight': 'a load'})))

    def test_a_name_of_the_same_words_elsewhere_is_left_alone(self):
        source = ORDER.replace(HEADER, HEADER + 'To ring a total (number):\n  Say "{the total}".\n')
        report = extract(source, 7, 8)
        self.assertIn('To ring a total (number):\n  Say "{the total}".\n', report['text'])
        self.assertEqual(said(report['text']), ['$14'])

    def test_what_does_more_than_calculate_is_refused_with_its_sentence(self):
        reaction = BOX + "Set Box's weight to load.\nWhenever a parcel's weight changes:\n  Say \"moved\".\n"
        for source, lines, sentence in (
                (ACCOUNT, (6, 8), 'The answer is owed.'),
                (ACCOUNT, (9, 9), "Set the account's balance to $0."),
                (reaction, (4, 5), "Set Box's weight to load."),
                (ORDER, (6, 7), 'Say "{total}".'),
                (HEADER + 'Let n be 5.\nLet m be 10 / n.\n', (3, 3), 'Let m be 10 / n.'),
                (HEADER + 'Let n be 5.\nLet m be 1.\nSet n to 2.\n', (3, 4), 'Set n to 2.'),
                (HEADER + 'Imagine the preview (number):\n  Let m be 2.\n  The answer is m.\nSay "{preview}".\n', (3, 3),
                 'Imagine the preview (number):'),
                (BOX.replace('has a weight', 'has a private weight'), (4, 4), "Let load be Box's weight * 2."),
                (BOX + 'Set its weight to 4.\n', (4, 4), 'Set its weight to 4.')):
            with self.subTest(sentence):
                self.assertEqual(self.refused(source, *lines).sentence, sentence)

    def test_a_block_inside_a_verb(self):
        report = extract(ACCOUNT, 6, 7, 'charge', {'account': 'a holder', 'rate': 'at a level'})
        self.assertEqual(report['evidence']['sampled'], 200)
        self.assertIn('    Charge account at rate and let owed be the result.\n    The answer is owed.\n', report['text'])
        self.assertLess(report['text'].index('To charge a holder (account)'), report['text'].index('# What is owed.'))

    def test_a_promise_that_would_be_lost_is_refused(self):
        source = HEADER + 'Let n be 5.\nLet k be the larger of n and 3.\nIn every case, k is 5.\n'
        self.assertEqual([one.status for one in prove_source(source)[0]], ['holds'])
        error = self.refused(source, 3, 3)
        self.assertEqual(error.sentence, 'In every case, k is 5.')

    def test_a_promise_about_a_product_stays_proved(self):
        report = extract(ORDER + 'In every case, total is $14.\n', 5, 6, 'price', ROLES)
        self.assertEqual(report['promise'], 'By the end, the answer is the quantity * the rate + the fee.')
        self.assertEqual([one.status for one in prove_source(report['text'])[0]], ['holds', 'holds'])
        self.assertEqual(said(report['text']), ['$14'])

    def test_a_promise_that_needs_one_from_the_new_verb_gets_it_in_the_preview(self):
        report = extract(CAPPED.format('$25'), 6, 7, 'charge', {'account': 'a holder'})
        self.assertEqual(report['promise'], "By the end, the answer is the holder's balance * 2 + the holder's fee.")
        self.assertIn(f"  {report['promise']}\n  Let base be the holder's balance * 2.\n", report['text'])
        self.assertIn(report['promise'], render(report))
        self.assertEqual(prove_source(CAPPED.format('$25'))[0][0].status, 'holds')
        self.assertTrue(all(one.status == 'holds' for one in prove_source(report['text'])[0]))

    def test_a_promise_is_offered_only_where_it_is_needed(self):
        self.assertIsNone(extract(ORDER, 5, 6)['promise'])

    def test_the_offered_promise_keeps_its_brackets(self):
        source = HEADER + ('Let n be 4.\nLet m be n + 1.\nLet k be 9 - (m - 2) * 2.\nLet j be (k - (n - 1)) / 2.\n'
                           'In every case, j is 0.\n')
        report = extract(source, 3, 5, 'work', {'n': 'a start'})
        self.assertEqual(report['promise'], 'By the end, the answer is (9 - (the start + 1 - 2) * 2 - (the start - 1)) / 2.')

    def test_a_rule_that_depends_on_the_sentences_stays_proved(self):
        source = HEADER + ("A tank has a level (number).\nA tank's level is provably never more than 9.\n"
                           "There is a tank called Red whose level is 0.\nLet n be 4.\nLet m be n * 2.\nLet k be m - 1.\n"
                           "Set Red's level to k.\n")
        report = extract(source, 6, 7, 'work')
        self.assertIsNotNone(report['promise'])
        self.assertTrue(prove_source(report['text'])[1])

    def test_line_endings_stay(self):
        text = extract(ORDER.replace('\n', '\r\n'), 5, 6)['text']
        self.assertEqual(text.count('\n'), text.count('\r\n'))

    def test_a_type_from_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'goods.english').write_text(HEADER + 'A crate has a weight (number).\n', encoding='utf-8')
            source = HEADER + ('Use the goods chapter.\nThere is a crate called Box whose weight is 3.\nLet spare be Box.\n'
                               "Let load be spare's weight * 2.\nSay \"{load}\".\n")
            report = extract(source, 5, 5, 'weigh', {'spare': 'a load bearer'}, folder)
            self.assertEqual(report['heading'], 'To weigh a load bearer (crate), giving (number):')
            lines = []
            compile_source(report['text'], folder).run(lines.append)
            self.assertEqual(lines, ['6'])


class Places(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name).resolve() / 'order.english'
        self.path.write_text(ORDER, encoding='utf-8')

    def cli(self, *arguments):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = main([str(self.path), *arguments])
        return status, output.getvalue(), errors.getvalue()

    def test_a_preview_changes_nothing_and_a_stale_one_is_not_written(self):
        status, output, _ = self.cli('5-6', 'price', '--json')
        report = json.loads(output)
        self.assertEqual((status, report['written'], self.path.read_text(encoding='utf-8')), (0, False, ORDER))
        changed = ORDER.replace('be 3', 'be 5').replace('is $14', 'is $22')
        self.path.write_text(changed, encoding='utf-8')
        status, _, errors = self.cli('5-6', 'price', '--write', '--expect', report['source_sha256'])
        self.assertEqual((status, self.path.read_text(encoding='utf-8')), (1, changed))
        self.assertIn('has changed', errors)
        self.path.write_text(ORDER, encoding='utf-8')
        self.assertEqual(self.cli('5-6', 'price', '--write', '--expect', report['source_sha256'])[0], 0)
        self.assertEqual(self.path.read_text(encoding='utf-8'), report['text'])

    def test_a_refusal_leaves_the_file(self):
        status, output, _ = self.cli('6-7', '--write', '--json')
        self.assertEqual((status, json.loads(output)['status'], self.path.read_text(encoding='utf-8')), (1, 'refused', ORDER))

    def test_the_editor_gets_one_edit_for_this_version(self):
        server = Server(lambda message: None)
        server.client = {'workspace': {'workspaceEdit': {'documentChanges': True}}}
        uri = self.path.as_uri()
        server.did_open({'textDocument': {'uri': uri, 'version': 7, 'text': ORDER}})
        chosen = {'start': {'line': 4, 'character': 0}, 'end': {'line': 6, 'character': 0}}
        report = server.extract_verb({'textDocument': {'uri': uri, 'version': 7}, 'range': chosen, 'verb': 'price', 'roles': ROLES})
        change = report['edit']['documentChanges'][0]
        self.assertEqual((change['textDocument']['version'], len(change['edits'])), (7, 1))
        lines, edit = ORDER.split('\n'), change['edits'][0]
        start, end = edit['range']['start'], edit['range']['end']
        applied = '\n'.join([*lines[:start['line']], edit['newText'] + lines[end['line']][end['character']:], *lines[end['line'] + 1:]])
        self.assertEqual(applied, report['text'])
        with self.assertRaises(Refused):
            server.extract_verb({'textDocument': {'uri': uri, 'version': 6}, 'range': chosen})
        actions = server.code_action({'textDocument': {'uri': uri}, 'range': chosen, 'context': {'only': ['refactor']}})
        self.assertEqual([one['kind'] for one in actions], ['refactor.extract'])


if __name__ == '__main__':
    unittest.main()
