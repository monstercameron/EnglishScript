import unittest

from englishscript.compiler import prove_source

WARMED = '''A room has a heat (number).
A room's heat is never more than 30.
There is a room called Hall whose heat is 18.
To warm a room by an amount (number):
  This verb works only when the amount is at least 0.
{promise}  If the room's heat + the amount is at most 30:
    Add the amount to the room's heat.
  Otherwise:
    Set the room's heat to 30.
Let steps be a list of 4 and 9.
For each step in steps:
  Each time round, Hall's heat is at most 30.
  Warm Hall by the larger of step and 0.
Say Hall's heat.
'''


def proved(promise):
    results, _, _ = prove_source(WARMED.format(promise=promise))
    return [(result.status, result.message) for result in results]


class ARoundThatCallsAVerb(unittest.TestCase):
    def test_no_made_up_case_is_shown_for_what_the_verb_leaves(self):
        unknown = [message for status, message in proved('') if status == 'unknown']
        self.assertEqual(len(unknown), 1)
        self.assertIn('What "warm" leaves behind is known here only from', unknown[0])
        self.assertNotIn('becomes 100', unknown[0])

    def test_the_promise_it_asks_for_settles_it(self):
        self.assertEqual({status for status, _ in proved('  By the end, the room\'s heat is at most 30.\n')}, {'holds'})


if __name__ == '__main__':
    unittest.main()
