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


if __name__ == '__main__':
    unittest.main()
