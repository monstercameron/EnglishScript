"""Features that meet: each of these once crashed, or changed what it should have left alone."""
import unittest

from englishscript import EnglishError, compile_source

CACHE = 'A confirmed cache called Rates maps text to percent.\n'
SEATS = '''A seat has a size (number).
A seat can be taken.
There is a seat called Front whose size is 1.
To book a seat:
  Now the seat is taken.
To compensate for booking a seat:
  Say "Cancelled.".
Do as a step called "first":
  Book Front.
'''
AFTER = 'Say "then".\nUndo the step called "first".\nSay whether (Front is taken).\n'
FEES = '''To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is 10% of the purchase.
A revision called lower fee for compute fee:
  The answer is 5% of the purchase.
Install lower fee for 50% of calls with seed 7.
'''
TEN_CALLS = '''Repeat 10 times:
  Compute fee for $100 and let paid be the result.
'''
DIALS = '''A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let before be a snapshot of the world.
'''


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def indented(source):
    return "".join(f"  {line}\n" for line in source.splitlines())


class FeatureCombinations(unittest.TestCase):
    def refusal(self, source, run=False):
        with self.assertRaises(EnglishError) as caught:
            program = compile_source(source)
            if run:
                program.run(out=lambda _: None)
        return caught.exception.message

    def test_a_confirmed_cache_is_part_of_one_change(self):
        look = 'Look up "gold" in Rates and let rate be the result.\nSay (rate or else 0%).\n'
        self.assertEqual(said(CACHE + 'Together as one change:\n  Save confirmed 15% for "gold" in Rates.\n' + look), ["15%"])
        self.assertEqual(said(CACHE + 'Try:\n  Together as one change:\n    Save confirmed 15% for "gold" in Rates.\n'
                              '    Fail because "no".\nIf that fails:\n  Say the problem.\n' + look), ["no", "0%"])

    def test_undoing_a_step_in_an_imagined_block_leaves_the_real_step(self):
        self.assertEqual(said(SEATS + '''Look 1 steps ahead, giving the act (text, if any) and the score (number, if any):
  Option "undo":
    Undo the step called "first".
  Score by 1.
  Search at most 5 states.
''' + AFTER), ["then", "Cancelled.", "no"])
        self.assertEqual(said(SEATS + 'Suppose:\n  Undo the step called "first".\n' + AFTER),
                         ["Cancelled.", "then", "Cancelled.", "no"])

    def test_a_cancellation_that_was_sent_is_not_sent_again_after_a_failure(self):
        self.assertEqual(said(SEATS + 'Try:\n  Undo the step called "first".\n  Fail because "no".\n'
                              'If that fails:\n  Say the problem.\n' + AFTER), ["Cancelled.", "no", "then", "no"])

    def test_calls_in_an_imagined_block_are_not_part_of_a_trial(self):
        counted = TEN_CALLS + "Let tried be the trial calls of compute fee.\nSay tried.\n"
        imagined = "Imagine guess (number):\n" + indented(TEN_CALLS) + "  The answer is 1.\n"
        self.assertEqual(said(FEES + imagined + counted), said(FEES + counted))

    def test_what_is_made_after_a_snapshot_is_gone_once_it_is_restored(self):
        for made, used in (("Let level be 2.\n", "Say level.\n"),
                           ("There is a dial called Spare whose reading is 5.\n", "Say Spare's reading.\n")):
            message = self.refusal(DIALS + made + "Restore the world to before.\n" + used, run=True)
            self.assertIn("was made after the snapshot that the world was put back to", message)
        self.assertEqual(said(DIALS + "Let level be 2.\nTry:\n  Restore the world to before.\n  Say level.\n"
                              "If that fails:\n  Say level.\n"), ["2"])

    def test_undoing_a_step_does_not_leave_someone_authorized(self):
        people = '''A person has a title (text).
To purchase a total (USD):
  This verb spends the total.
  Say "Bought.".
There is a person called Alice whose title is "Lead".
There is a person called Helper whose title is "Bot".
Alice may purchase a total.
'''
        message = self.refusal(people + '''Do as a step called "grant":
  Authorize Helper on behalf of Alice to purchase up to $100 until tomorrow.
''', run=True)
        self.assertEqual(message, "This step gives or takes back an authorization, and that can't be undone.")

    def test_data_is_not_forgotten_by_trying_something_out(self):
        person = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "private".
To clean up:
  Forget Alice's note.
'''
        for block in ("Suppose:\n  Forget Alice's note.\n", "Imagine guess (number):\n  Clean up.\n  The answer is 1.\n"):
            self.assertIn("forget data", self.refusal(person + block))

    def test_a_route_stands_at_the_top_level(self):
        for heading in ("Meanwhile:", "If 1 is 1:", "Whenever everything has settled:"):
            message = self.refusal(f'Use the page library.\nThere is a panel called Home.\n{heading}\n  At "/":\n    Show Home.\n')
            self.assertEqual(message, '"At" with a path belongs at the top level, not inside a block.')


if __name__ == "__main__":
    unittest.main()
