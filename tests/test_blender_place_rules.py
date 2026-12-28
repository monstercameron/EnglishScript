"""What a part for one place keeps of the whole program's promises: releases, conditions and revisions."""
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript._location_build import build_places
from tests.test_blender_place_chapters import Parts, put

BIDS = """A bid has an amount (money).
A bid lives on the house.
A bid may never leave the house.
There is a bid called Low whose amount is $5.
There is a bid called High whose amount is $9.

To close a round (number) for a caller (text):
  This verb works only when the round is at least 1.
  This verb works only when the caller is not "".
  Let the price be $0.
  On the telephone:
    Try:
      On the house:
        Let the top be the largest amount of all bids or else $0.
        Release the top as public because "the hammer has fallen".
        Set the price to the top * the round.
    If that fails because of a network outage:
      Set the price to $1.
  Say "{the caller}: {the price}".

Close 2 for "Ann".
"""

FEES = """A shed has a till (money).
A shed lives on the yard.
There is a shed called Barn whose till is $0.

To charge a delay (number), giving (money):
  This verb may be rewritten.
  This verb works only when the delay is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is $1 * the delay.

A revision called half price for charge:
  The answer is $0.50 * the delay.

To collect a delay (number):
  This verb works only when the delay is at least 0.
  Let the till be $0.
  On the counter:
    Try:
      On the yard:
        Charge the delay and let the fee be the result.
        Add the fee to Barn's till.
        Set the till to Barn's till.
    If that fails because of a network outage:
      Set the till to $0.
  Say the till.

Collect 10.
"""


def files_of(source):
    return build_places(source).files


def said_in_parts(source, begins, other):
    with TemporaryDirectory() as folder:
        put(files_of(source), folder)
        said = []
        part = Path(folder, begins, "program.english").read_text(encoding="utf-8")
        compile_source(part).run(said.append, places=Parts(folder, (other,)))
        return said


def said_whole(source):
    said = []
    compile_source(source).run(said.append)
    return said


class Rules(unittest.TestCase):
    def test_a_value_worked_out_from_private_ones_can_be_released(self):
        self.assertEqual(said_whole(BIDS), ["Ann: $18"])
        self.assertEqual(said_in_parts(BIDS, "telephone", "house"), ["Ann: $18"])

    def test_a_release_outside_its_place_is_still_refused(self):
        moved = BIDS.replace("        Release the top as public because \"the hammer has fallen\".\n", "")
        with self.assertRaisesRegex(EnglishError, "bid"):
            files_of(moved)

    def test_the_other_place_checks_what_the_verb_needs_of_what_is_sent(self):
        house = files_of(BIDS)["house/program.english"].decode()
        self.assertIn("This verb works only when the round is at least 1.", house)
        self.assertNotIn("the caller", house)

    def test_a_condition_holds_at_the_other_place(self):
        self.assertEqual(said_whole(FEES), ["$10"])
        self.assertEqual(said_in_parts(FEES, "counter", "yard"), ["$10"])

    def test_a_revision_of_a_verb_used_elsewhere_is_refused(self):
        source = FEES + "Install half price.\nCollect 10.\n"
        self.assertEqual(said_whole(source), ["$10", "$15"])
        with self.assertRaises(EnglishError) as raised:
            files_of(source)
        self.assertEqual(raised.exception.message, '"charge" is used at the yard, and this sentence is carried out by the '
                                                   "counter, so the old version would stay in use there.")
        self.assertEqual(raised.exception.line.text, "Install half price.")

    def test_a_revision_of_a_verb_used_at_both_places_is_refused(self):
        with self.assertRaisesRegex(EnglishError, "used at the yard"):
            files_of(FEES + "Install half price.\nCharge 4 and let the guess be the result.\nSay the guess.\n")

    def test_a_release_is_listed_once(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "bids.english")
            path.write_text("A cup has a size (number).\nA cup's size is never less than 0.\n" + BIDS.replace("        Set the price", "        For each bid:\n          Let odd be whether (the bid's "
                                         "amount is $5).\n          Release odd as public because \"asked\".\n"
                                         "        Set the price"), encoding="utf-8")
            shown = subprocess.run([sys.executable, "-m", "englishscript", str(path), "--prove"], capture_output=True,
                                   text=True).stdout
        self.assertEqual(shown.count('released "odd"'), 1, shown)


if __name__ == "__main__":
    unittest.main()
