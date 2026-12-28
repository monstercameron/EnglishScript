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


COUNTED = """A box has a size (number), and a {secret}code (number).
There is a box called B whose size is 1 and whose code is 4711.
A tally has a count (number).
There is a tally called T whose count is 0.

To grow a box:
  By the end, T's count {claim}.
{steps}
Grow B.
"""
CANNOT_FAIL = """  Try:
    Set the box's size to 0.
  If that fails:
    Add 1 to T's count."""
COUNTS = """  If the box's code is more than 2:
    Set the box's code to 0.
  Add 1 to T's count."""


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

    def test_a_case_with_a_private_value_or_an_unchanged_one_is_run_too(self):
        for secret in ("", "private "):
            for claim in ("stayed the same", "is T's count as it was"):
                with self.subTest(secret=secret, claim=claim):
                    (open_,), _ = claims(COUNTED.format(secret=secret, claim=claim, steps=CANNOT_FAIL))
                    self.assertEqual(open_.status, "unknown", open_.message)
                    self.assertIn("breaks nothing when it is run", open_.message)
                    (broken,), _ = claims(COUNTED.format(secret=secret, claim=claim, steps=COUNTS))
                    self.assertEqual(broken.status, "fails", broken.message)
                    if secret:
                        self.assertIn("the box's code is (private)", broken.message)

    def test_a_case_about_an_unchanged_value_can_be_written_and_run_again(self):
        source = COUNTED.format(secret="", claim="stayed the same", steps=COUNTS)
        (result,), compiler = claims(source)
        case, = collect(source, [result], compiler)["cases"]
        self.assertEqual(case["status"], REPRODUCED, case)

    def test_a_confirming_run_that_goes_wrong_keeps_the_proved_failure(self):
        with mock.patch.object(_cases, "replay", side_effect=AttributeError("inside the run")):
            (result,), _ = claims(STOPS.format(most=4))
        self.assertEqual(result.status, "fails", result.message)


if __name__ == "__main__":
    unittest.main()
