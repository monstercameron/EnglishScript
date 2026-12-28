import unittest
from unittest import mock

from englishscript import _cases
from englishscript._cases import REPRODUCED, collect
from englishscript.compiler import prove_source

CONSIDER = """Let score be 1.

Consider these possibilities:
  Possibility "low":
    Set score to 1.
  Possibility "high":
    Set score to 9.
Carry out the possibility with the {way} score.

In every case, score is at most 1.
Say score.
"""

STOPS = """A box has a size (number).
There is a box called B whose size is 1.

Whenever a box's size changes:
  If the box's size is more than 4:
    Fail because "big".

To grow a box by an amount (number):
  This verb works only when the amount is at least 1 and the amount is at most 6.
  By the end, the box's size is at most {most}.
  Add the amount to the box's size.

Grow B by 1.
"""

STALE = """A box has a size (number) and a level (number).
Keep each box's level as its size * 2.
There is a box called B whose size is 1 and whose level is 2.

To grow a box to an amount (number):
  By the end, the box's level is the amount * 2.
  Set the box's size to the amount.

Grow B to 2.
"""


def claims(source):
    results, _, compiler = prove_source(source)
    return [one for one in results if one.line is not None and one.rule_text is None], compiler


class CounterexamplesHappen(unittest.TestCase):
    def test_a_case_the_run_never_reaches_is_left_open(self):
        (result,), _ = claims(CONSIDER.format(way="smallest"))
        self.assertEqual(result.status, "unknown", result.message)
        self.assertIn("breaks nothing when it is run", result.message)
        self.assertIsNone(result.counterexample)

    def test_a_case_the_run_does_reach_stays(self):
        (result,), _ = claims(CONSIDER.format(way="largest"))
        self.assertEqual(result.status, "fails", result.message)

    def test_a_verb_that_stops_before_its_end_does_not_break_the_promise_about_the_end(self):
        (result,), _ = claims(STOPS.format(most=4))
        self.assertEqual(result.status, "unknown", result.message)

    def test_another_case_that_breaks_it_takes_the_place_of_one_that_does_not(self):
        source = STOPS.format(most=3)
        (result,), compiler = claims(source)
        self.assertEqual(result.status, "fails", result.message)
        self.assertIn("4", result.message)
        case, = collect(source, [result], compiler)["cases"]
        size = case["inputs"]["box"]["fields"]["size"]["value"]
        self.assertEqual((case["status"], int(size) + int(case["inputs"]["amount"]["value"])), (REPRODUCED, 4), case)

    def test_the_end_of_a_verb_comes_before_what_is_kept_is_worked_out_again(self):
        (result,), _ = claims(STALE)
        self.assertEqual(result.status, "fails", result.message)

    def test_a_confirming_run_that_goes_wrong_keeps_the_proved_failure(self):
        with mock.patch.object(_cases, "replay", side_effect=AttributeError("inside the run")):
            (result,), _ = claims(STOPS.format(most=4))
        self.assertEqual(result.status, "fails", result.message)


if __name__ == "__main__":
    unittest.main()
