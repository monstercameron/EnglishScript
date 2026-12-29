"""A rule about what something may never depend on, in a program with strands."""

import unittest

from englishscript import EnglishError, compile_source

HEAD = """EnglishScript 1.41.
A tray has an amount (number).
There is a tray called Oak whose amount is 0.
A cup has a level (number).
There is a cup called Tin whose level is 0.
A box has a size (number) and a weight (number).
There is a box called Crate whose size is 3 and whose weight is 1.
A tray's amount may never depend on a box's size.
"""
QUICK = "To quick:\n  Wait for 2 seconds.\n  Set Oak's amount to 5.\n"
SLOW = {
    "waits for it": "  Wait for Crate's size * 1 second.\n",
    "waits because of it": "  If Crate's size is 3:\n    Wait for 5 seconds.\n",
    "waits for it in a Try": "  Try:\n    Wait for Crate's size * 1 second.\n  If that fails:\n    Say 1.\n",
    "fails because of it": "  If Crate's size is 3:\n    Fail because \"no\".\n",
    "does what waits for it": "  Slower.\n",
    "comes round until it": "  Every 1 second until Crate's size is 4:\n    Set Crate's weight to 2.\n",
}
SLOWER = "To slower:\n  Wait for Crate's size * 1 second.\n"
RACE = "Whichever succeeds first:\n  Quick.\n  Slow.\n"
TOGETHER = "Try:\n  At the same time:\n    Quick.\n    Slow.\nIf that fails:\n  Say 1.\n"


class StrandRuleTests(unittest.TestCase):
    def said(self, body):
        out = []
        compile_source(HEAD + body + "Say Oak's amount.\n").run(out=out.append, testing=True)
        return out[-1]

    def refused(self, body):
        with self.assertRaises(EnglishError) as caught:
            compile_source(HEAD + body)
        self.assertIn('depends on the box\'s size, which it "may never depend on"', caught.exception.message)

    def test_blocks_that_have_nothing_to_do_with_it(self):
        for body in (
            "At the same time:\n  Set Tin's level to 1.\n  Say 1.\nSet Oak's amount to 5.\n",
            "At the same time:\n  Set Oak's amount to 5.\n  Set Crate's weight to Crate's size.\n",
            "At the same time:\n  Set Oak's amount to 5.\n  Say Crate's size.\n",
            "Whichever succeeds first:\n  Set Oak's amount to 5.\n  Set Oak's amount to 6.\nSay Crate's size.\n",
            "Set Oak's amount to 5.\nWhichever succeeds first:\n  Wait for Crate's size * 1 second.\n  Say 1.\n",
            QUICK + "To slow:\n  Wait for 3 seconds.\n" + RACE,
            "For each cup at the same time:\n  Set the cup's level to Crate's size.\nSet Oak's amount to 5.\n",
            "For each cup at the same time:\n  If the cup's level is 1:\n    Skip this cup.\n  Set the cup's level to 3.\n"
            "Set Oak's amount to 5.\n",
            "To go:\n  At the same time:\n    Set Crate's weight to 5.\n    Say 1.\n  Set Oak's amount to 5.\nGo.\n",
            "Every 1 second until Tin's level is 2:\n  Add 1 to Tin's level.\nSet Oak's amount to 5.\n",
        ):
            with self.subTest(body):
                self.assertEqual(self.said(body), "5")

    def test_a_strand_that_uses_it(self):
        for body in (
            "At the same time:\n  Set Oak's amount to Crate's size.\n  Say 1.\n",
            "Whichever succeeds first:\n  Set Oak's amount to Crate's size.\n  Wait for 9 seconds.\n",
            "For each tray at the same time:\n  Set the tray's amount to Crate's size.\n",
            "For each tray at the same time:\n  Wait for Crate's size * 1 second.\n  Set the tray's amount to 2.\n",
            "Every 1 second until Oak's amount is more than 0:\n  Set Oak's amount to Crate's size.\n",
            "Every 1 second until Crate's size is 3:\n  Set Oak's amount to 2.\n",
        ):
            with self.subTest(body):
                self.refused(body)

    def test_who_wins_rests_on_every_strand(self):
        for how, slow in SLOW.items():
            with self.subTest(how):
                self.refused(SLOWER + QUICK + "To slow:\n" + slow + RACE)

    def test_a_strand_that_fails_stops_the_others(self):
        self.refused(QUICK + "To slow:\n" + SLOW["fails because of it"] + TOGETHER)
        self.refused("Try:\n  For each tray at the same time:\n    Set the tray's amount to 2.\n    If Crate's size is 3:\n"
                     '      Fail because "no".\nIf that fails:\n  Say 1.\n')

    def test_a_reaction_that_a_strand_sets_off_can_fail(self):
        reaction = 'Whenever a cup\'s level changes:\n  If Crate\'s size is 3:\n    Fail because "no".\n'
        for slow in ("Slow.", "Set Tin's level to 4."):
            with self.subTest(slow):
                self.refused(reaction + "To slow:\n  Set Tin's level to 4.\n" + QUICK
                             + RACE.replace("Slow.", slow))

    def test_a_block_inside_a_strand(self):
        self.refused("Whichever succeeds first:\n  Set Oak's amount to 4.\n  At the same time:\n"
                     "    Wait for Crate's size * 1 second.\n    Say 1.\n")

    def test_what_comes_after_a_wait_for_it(self):
        self.refused("At the same time:\n  Wait for Crate's size * 1 second.\n  Say 1.\nSet Oak's amount to 2.\n")

    def test_a_try_undoes_what_a_verb_did_in_it(self):
        fill = "To fill:\n  Set Oak's amount to 5.\n"
        after = "If that fails:\n  Say 1.\n"
        for last in ("If Crate's size is 3:\n    Fail because \"no\".", "Say 1 / (Crate's size - 3)."):
            with self.subTest(last):
                self.refused(fill + "Try:\n  Fill.\n  " + last + "\n" + after)
        slow = "To slow:\n  Wait for {} * 1 second.\n" + fill + "Try within 2 seconds:\n  Fill.\n  Slow.\n" + after
        self.refused(slow.format("Crate's size"))
        self.assertEqual(self.said(slow.format("Tin's level")), "5")
        self.assertEqual(self.said(fill + "Try:\n  Fill.\n  Say Crate's size.\n" + after), "5")

    def test_what_comes_after_a_try_that_catches_everything(self):
        body = "Try:\n  Say 1 / (Crate's size - 3).\nIf that fails{}:\n  {}\nSet Oak's amount to 5.\n"
        self.assertEqual(self.said(body.format("", "Say 1.")), "5")
        self.refused(body.format("", "Set Crate's weight to 1 / (Crate's size - 2)."))
        self.refused(body.format(" because of a missing entry", "Say 1."))
        self.refused(body.replace("Say 1 / (Crate's size - 3)", "Wait for Crate's size * 1 second").format("", "Say 1."))

    def test_an_answer_that_depends_only_on_what_is_listed(self):
        body = ("To fill a tray by a sum (number):\n  The tray's amount depends only on the sum.\n"
                "  At the same time:\n    {}\n    Say 1.\n  Set the tray's amount to the sum.\nFill Oak by 5.\n")
        rule = HEAD.splitlines(keepends=True)[-1]
        head = HEAD.replace(rule, "")
        compile_source(head + body.format("Set Tin's level to 2."))
        with self.assertRaises(EnglishError) as caught:
            compile_source(head + body.format("Wait for Crate's size * 1 second."))
        self.assertIn("also depends on the box's size", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
