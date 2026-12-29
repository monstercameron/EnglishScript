"""The prover follows waits, "At the same time:" and "Every" when nothing else changes the world meanwhile."""
import unittest

from englishscript import EnglishError, compile_source

POTS = '''A pot has a level (number).
There is a pot called Blue whose level is 5.
There is a pot called Red whose level is 9.
To pour an amount (number) from a pot:
  This verb works only when the amount is at least 0 and the pot's level is at least the amount.
  This verb changes only the pot's level.
  By the end, the pot's level is the pot's level as it was - the amount.
  Wait for 1 second.
  Subtract the amount from the pot's level.
Let ticks be 0.
'''
PROMPT = POTS.replace("  Wait for 1 second.\n", "")
TOGETHER = '''At the same time:
  Pour 2 from Blue.
  Pour 9 from Red.
  Add 1 to ticks.
In every case, Red's level is 0 and Blue's level is 3 and ticks is 1.
Say "{Blue's level} {Red's level}".
'''
EVERY = '''Every 1 second until ticks is at least 3:
  Each time round, ticks is at most 3 and ticks is a whole number.
  Add 1 to ticks.
In every case, ticks is 3.
Say ticks.
'''


class StrandProofs(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(source).run(out.append, simulated=True)
        return out

    def refusal(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        return caught.exception.message

    def test_strands_that_cannot_clash(self):
        self.assertEqual(self.said(POTS + TOGETHER), ["3 0"])

    def test_a_strand_that_breaks_a_condition(self):
        self.assertIn("Pour works only when", self.refusal(POTS + TOGETHER.replace("Pour 9", "Pour 10")))

    def test_every(self):
        self.assertEqual(self.said(POTS + EVERY), ["3"])
        self.assertIn("doesn't hold at the end of a round", self.refusal(POTS + EVERY.replace(" and ticks is a whole number", "")))

    def test_waiting_until_something_holds(self):
        source = POTS + "To drain a pot:\n  Wait until the pot's level is more than 3.\n  Pour 3 from the pot.\nDrain Blue.\nSay Blue's level.\n"
        self.assertEqual(self.said(source), ["2"])
        self.assertIn("Pour works only when", self.refusal(source.replace("Pour 3 from the pot", "Pour 4 from the pot")))

    def test_other_work_may_change_anything_during_a_wait(self):
        for other in ("Meanwhile:\n  Set Red's level to 1.\n",
                      "A bell has a tone (number).\nThere is a bell called Ding whose tone is 1.\n"
                      "Whenever a bell's tone changes, after 1 second of stillness:\n  Set Red's level to 1.\n"):
            self.assertIn("Pour works only when", self.refusal(PROMPT + other + "Wait for 1 second.\nPour 9 from Red.\n"))
            self.assertEqual(self.said(PROMPT + other + "Wait for 1 second.\nIf Red's level is at least 1:\n"
                                       "  Pour 1 from Red.\nSay Red's level.\n"), ["0"] if "Mean" in other else ["8"])

    def test_the_work_that_goes_on_alongside_is_checked_too(self):
        for block in ("Meanwhile:", "Whichever succeeds first:"):
            source = PROMPT + f"To spill:\n  {block}\n    Pour 1 from Red.\nSpill.\n"
            self.assertIn("Pour works only when", self.refusal(source))
            self.assertEqual(self.said(source.replace("Pour 1 from Red.", "If Red's level is more than 5:\n      Pour 1 from Red.")), [])

    def test_the_first_to_finish(self):
        source = POTS + '''Whichever succeeds first:
  Set Blue's level to 3.
  Set Blue's level to 1.
In every case, Blue's level is at least 1 and Blue's level is at most 3.
Say Blue's level.
'''
        self.assertEqual(self.said(source), ["3"])
        self.assertIn("doesn't hold", self.refusal(source.replace("at most 3", "at most 2")))

    def test_a_wait_can_fail(self):
        source = "To rest for a pause (time):\n  This verb never fails.\n  Wait for the pause.\nRest for 1 second.\n"
        self.assertIn("may be negative", self.refusal(source))

    def test_what_the_others_did_is_unknown_after_a_strand_fails(self):
        source = POTS + '''To spill:
  On failure, ticks is 0.
  At the same time:
    Add 1 to ticks.
    Fail because "spilt".
Try:
  Spill.
If that fails:
  Say "failed".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
