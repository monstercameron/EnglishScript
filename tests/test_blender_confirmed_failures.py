import unittest
from unittest import mock

from englishscript import _confirm, compile_source
from englishscript.compiler import prove_source
from englishscript.lexer import EnglishError

HEADER = 'EnglishScript 1.41.\n'
LOOP = HEADER + '''Let the total be 0.
Repeat 5 times:
  Each time round, the total is at least 0.
  Add 1 to the total.
In every case, the total is at most {}.
'''
COUNT = HEADER + '''To count, giving (number):
  By the end, the answer is at most {}.
  Let the total be 0.
  Repeat 5 times:
    Each time round, the total is at least 0.
    Add 1 to the total.
  The answer is the total.
'''
ACCOUNT = HEADER + '''An account has a balance (USD).
To top up an account:
  Add $5 to the account's balance.

To settle an account:
  This verb works only when the account's balance is at most $10.
  Top up the account.
  In every case, the account's balance is at most ${}.
'''
RING = HEADER + '''To ring a count (number), giving (number):
  The answer is the count.
Ring 3 and let n be the result.
In every case, n is {}.
'''


TANK = HEADER + 'A tank has a level (number).\nA tank\'s level is {}never more than {}.\n'
COUNTED = '''  Let n be 0.
  Repeat 5 times:
    Each time round, n is at least 0.
    Add 1 to n.
'''
FILL = 'To fill a tank:\n' + COUNTED + '  Set the tank\'s level to n.\n'
POT = HEADER + '''A pot has a size (number).
A pot's size is never more than 5.
There is a pot called P whose size is 3.
There is a pot called Q whose size is 1.
'''


def told(source):
    return [(one.status, one.message) for one in prove_source(source)[0] if one.status != 'holds']


def only(source):
    return next(one for one in prove_source(source)[0] if one.status != 'holds')


class ConfirmedFailures(unittest.TestCase):
    def test_a_promise_that_is_true_when_run_is_never_said_to_fail(self):
        for source in (LOOP.format(5), COUNT.format(5), ACCOUNT.format(15), RING.format(3)):
            found = only(source)
            self.assertEqual((found.status, found.counterexample), ('unknown', None), source)
            self.assertIn("can't tell", found.message)
            with self.assertRaises(EnglishError):
                compile_source(source)

    def test_a_promise_that_fails_when_run_still_fails_with_what_really_happened(self):
        for source, said in ((LOOP.format(4), 'the total is 5'), (COUNT.format(4), 'is 5'),
                             (ACCOUNT.format(0), "the account's balance $"), (RING.format(4), 'n is 3')):
            found = only(source)
            self.assertEqual(found.status, 'fails', source)
            self.assertIn(said, found.message)

    def test_a_round_that_does_not_keep_its_promise_is_told_as_that(self):
        found = only(HEADER + 'Let ticks be 0.\nRepeat 5 times:\n  Each time round, ticks is at most 5.\n  Add 1 to ticks.\n')
        self.assertEqual(found.status, 'unknown')
        self.assertIn('from a round that starts as promised', found.message)

    def test_an_answer_that_really_breaks_the_promise_is_still_a_failure(self):
        found = only(HEADER + 'Ask the model "Debt?" and let response (yes or no) be the reply.\n'
                     'Let debt be known response from "model".\nIn every case, debt is known yes.\n')
        self.assertEqual(found.status, 'fails')

    def test_a_case_with_nothing_forgotten_is_not_run_again(self):
        source = HEADER + 'Ask "N?" and let n (number) be the reply.\nIn every case, n is at most 4.\n'
        with mock.patch.object(_confirm, 'breaks', side_effect=AssertionError):
            self.assertEqual(only(source).status, 'fails')

    def test_a_program_that_reaches_outside_is_not_run_to_find_out(self):
        source = LOOP.format(4) + 'Write "x" to the file "out.txt".\n'
        with mock.patch.object(_confirm, '_run_whole', side_effect=AssertionError):
            self.assertEqual(only(source).status, 'unknown')

    def test_cases_are_only_spoken_of_when_some_were_run(self):
        nudge = HEADER + ('Let seen be 0.\nTo nudge:\n  Add 1 to seen.\nTo go with a thing it needs ({}):\n  Nudge.\n'
                          '  Set seen to 5.\n  In every case, seen is 6.\n').replace('thing it needs', 'reading')
        self.assertEqual(only(nudge.format('number')).status, 'fails')
        unrun = [nudge.format(one) for one in ('date', 'time', 'list of numbers', 'set of numbers', 'number, if any')]
        for source in (*unrun, LOOP.format(4) + 'Write "x" to the file "out.txt".\n'):
            found = only(source)
            self.assertEqual(found.status, 'unknown', source)
            self.assertIn("I couldn't run a case to find out.", found.message)
            self.assertNotIn('the cases I ran', found.message)
        for source in (LOOP.format(5), COUNT.format(5), ACCOUNT.format(15)):
            self.assertIn("I didn't see a case break it in the cases I ran.", only(source).message)

    def test_a_rule_is_said_to_break_only_after_a_run_broke_it(self):
        for provably in ('', 'provably '):
            [(status, said)] = told(TANK.format(provably, 5) + FILL)
            self.assertEqual(status, 'unknown')
            self.assertIn("can't tell whether this keeps", said)
            [(status, said)] = told(TANK.format(provably, 4) + FILL)
            self.assertEqual(status, 'fails')
            self.assertIn('This can break "A tank\'s level is', said)

    def test_a_rule_with_no_known_break_is_not_counted_as_proved(self):
        _, proved, compiler = prove_source(TANK.format('', 5) + FILL)
        self.assertFalse(proved)
        with self.assertRaises(EnglishError):
            compile_source(TANK.format('provably ', 5) + FILL)

    def test_more_cases_are_tried_before_settling_for_not_knowing(self):
        found = only(HEADER + 'Ask "N?" and let n (number) be the reply.\nLet the total be n.\nRepeat 2 times:\n'
                     '  Each time round, the total is at least n.\n  Add 1 to the total.\nIn every case, the total is at most 9.\n')
        self.assertEqual(found.status, 'fails')
        [(status, said)] = told(TANK.format('', 70) + 'To fill a tank by an amount (number):\n  Let n be the amount.\n  Repeat 2 times:\n'
                                '    Each time round, n is at least the amount.\n    Add 1 to n.\n  Set the tank\'s level to n.\n')
        self.assertEqual(status, 'fails')
        self.assertIn('the amount 70', said)

    def test_a_case_the_verb_does_not_allow_breaks_nothing(self):
        [(status, _)] = told(TANK.format('', 70) + 'To fill a tank by an amount (number):\n'
                             '  This verb works only when the amount times the amount is at most 9.\n  Let n be the amount.\n'
                             '  Repeat 2 times:\n    Each time round, n is at least the amount.\n    Add 1 to n.\n  Set the tank\'s level to n.\n')
        self.assertEqual(status, 'unknown')

    def test_the_same_cases_are_tried_every_time(self):
        source = TANK.format('', 4) + FILL + '\n' + COUNT.format(5).removeprefix(HEADER)
        self.assertEqual(told(source), told(source))

    def test_a_verb_is_said_to_fail_only_after_a_run_failed(self):
        promise = 'To fill a tank:\n  This verb never fails.\n' + COUNTED
        for ending, status in (("Set the tank's level to n.", 'unknown'), ("Set the tank's level to n plus 1.", 'fails'),
                               ("Set the tank's level to 1 divided by (n minus 4).", 'unknown'),
                               ("Set the tank's level to 1 divided by (n minus 5).", 'fails')):
            said = [one for one in told(TANK.format('', 5) + promise + f'  {ending}\n') if 'never fails' in one[1] or 'can fail' in one[1]]
            self.assertEqual([one for one, _ in said], [status], ending)

    def test_a_refused_change_is_put_back(self):
        for body, claim, holds in (
                ("Set P's size to 9.", "P's size is at most 5", True),
                ("Set P's size to 9.", "P's size is 3", True),
                ("Set P's size to 9.", "P's size is at most 2", False),
                ("Set Q's size to 4.\n  Set P's size to 9.", "Q's size is 1", True),
                ("Set Q's size to 4.\n  Set P's size to 5.", "Q's size is 1", False),
                ("Together as one change:\n    Set P's size to 9.", "P's size is 3", True)):
            source = POT + f'Try:\n  {body}\nIf that fails:\n  Say "no".\nIn every case, {claim}.\n'
            found = [one for one in prove_source(source)[0] if one.line.text.startswith('In every case')]
            self.assertEqual([one.status == 'holds' for one in found], [holds], source)

    def test_what_follows_a_change_runs_only_where_the_rule_was_kept(self):
        asked = POT + 'Ask "N?" and let n (number) be the reply.\nSet P\'s size to n.\nIn every case, P\'s size is at most {}.\n'
        for limit, holds in ((5, True), (4, False)):
            found = [one for one in prove_source(asked.format(limit))[0] if one.line.text.startswith('In every case')]
            self.assertEqual([one.status == 'holds' for one in found], [holds])

    def test_a_refused_twin_and_a_refused_decrease_are_put_back(self):
        twins = HEADER + '''A jar has a code (number).
No two jars may have the same code.
There is a jar called R whose code is 1.
There is a jar called Q whose code is 7.
Try:
  Set R's code to 7.
If that fails:
  Say "no".
In every case, R's code is 1.
'''
        lower = POT + '''A pot's size may never decrease.
Try:
  Set P's size to 1.
If that fails:
  Say "no".
In every case, P's size is 3.
'''
        for source in (twins, lower):
            self.assertEqual([one.status for one in prove_source(source)[0] if one.line.text.startswith('In every case')], ['holds'])


if __name__ == '__main__':
    unittest.main()
