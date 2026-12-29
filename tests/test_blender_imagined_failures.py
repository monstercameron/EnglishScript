"""Whatever can fail on an imagined value decides whether everything after it in the same run happens."""

import unittest

from englishscript import EnglishError, compile_source

DOCK = """A dock has a load (number).
There is a dock called East whose load is 4.
Imagine guess (number):
  The answer is 2.
"""
FAIL = 'Fail because "no".'
PROBE = f"To probe a dock:\n  If guess is 2:\n    {FAIL}\n"
SHARE = "To work out the share (number) of a dock:\n  The answer is 8 / guess.\n"
CHANGE = "Set East's load to 5.\n"


class ImaginedFailures(unittest.TestCase):
    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(DOCK + source)
        for word in ("imagined value", "guess" if not words else words[0], *words[1:]):
            self.assertIn(word, caught.exception.message)

    def accepted(self, source):
        compile_source(DOCK + source)

    def test_a_failure_outside_any_try(self):
        self.refused(PROBE + "Probe East.\n" + CHANGE, "guess", 'whether "probe" fails')
        self.refused(PROBE + "To test a dock:\n  Probe the dock.\nTest East.\n" + CHANGE, "guess", 'whether "probe" fails')
        self.refused("Let m be 1 / guess.\n" + CHANGE, "1 / guess", "Let m be 1 / guess.")
        self.refused(SHARE + "Let m be East's share.\n" + CHANGE, "East's share")
        self.refused(SHARE + "Say East's share.\n" + CHANGE, "East's share")

    def test_in_a_block_or_body(self):
        self.refused(PROBE + "To work a dock:\n  Probe the dock.\n  Set the dock's load to 5.\nWork East.\n")
        self.refused(PROBE + "If East's load is 4:\n  Probe East.\n" + CHANGE)
        self.refused(PROBE + "Repeat 2 times:\n  Set East's load to 5.\n  Probe East.\n")
        self.refused(PROBE + "Suppose:\n  Probe East.\n" + CHANGE)
        self.refused("Imagine best (number):\n  The answer is 1 / guess.\n" + CHANGE)

    def test_a_try_that_lets_the_failure_out(self):
        self.refused(PROBE + 'Try:\n  Probe East.\nIf that fails:\n  Fail because "x".\n' + CHANGE)
        self.refused(PROBE + 'Try:\n  Probe East.\nEither way:\n  Say "x".\n' + CHANGE)
        self.refused(PROBE + "Try:\n  Say East's load.\nIf that fails:\n  Probe East.\n" + CHANGE)

    def test_a_failed_strand_stops_the_others(self):
        fill = "To fill a dock:\n  Wait for 1 second.\n  Set the dock's load to 5.\n"
        for strands in ("  Probe East.\n  Fill East.\n", "  Fill East.\n  Probe East.\n"):
            self.refused(PROBE + fill + "At the same time:\n" + strands)
        self.refused(PROBE + fill + "For each dock at the same time:\n  Fill the dock.\n  Probe the dock.\n")

    def test_a_loop_comes_round_to_the_calls_written_first(self):
        fill = "To fill a dock:\n  Set the dock's load to 5.\n"
        for loop in ("Repeat 2 times", "For each dock", "While East's load is 4", "Every 1 second until East's load is 5"):
            with self.subTest(loop=loop):
                self.refused(PROBE + fill + f"{loop}:\n  Fill East.\n  Probe East.\n")
        with self.assertRaises(EnglishError):
            compile_source(DOCK + fill + "Repeat 2 times:\n  Fill East.\n  If guess is 2:\n    Stop repeating.\n")
        greet = 'To greet a dock:\n  Say "hi".\n'
        self.accepted(PROBE + greet + "Repeat 2 times:\n  Greet East.\n  Probe East.\nGreet East.\n")

    def test_a_promise_read_before_the_body(self):
        with self.assertRaisesRegex(EnglishError, "imagined"):
            compile_source(DOCK + "To fill a dock with an amount (number):\n"
                           "  This verb works only when the amount is less than 8 / guess.\n"
                           "  Set the dock's load to 5.\nFill East with 1.\n")

    def test_what_cannot_leave_changes_nothing(self):
        for source in (
            PROBE + CHANGE + "Probe East.\n",
            PROBE + 'Try:\n  Probe East.\nIf that fails:\n  Say "a".\n' + CHANGE,
            'To probe a dock:\n  If guess is 2:\n    Say "b".\nProbe East.\n' + CHANGE,
            "Let m be 1 + guess.\nSay m.\n" + CHANGE,
            "Imagine best (number):\n  Let m be East's load.\n  The answer is 1 / m.\n" + CHANGE,
            f"To check a dock:\n  If the dock's load is 9:\n    {FAIL}\nCheck East.\n" + CHANGE,
            "Adapt guess to reality and let calm be the result where:\n  Calm is at least 0.\n"
            f"If calm is 9:\n  {FAIL}\n" + CHANGE,
        ):
            with self.subTest(source=source):
                self.accepted(source)

    def test_only_what_can_fail_counts(self):
        greet = 'To greet a dock:\n  Say "hi".\nTo salute a dock:\n  Greet the dock.\n'
        check = f"To check a dock:\n  If the dock's load is 9:\n    {FAIL}\n"
        give = "To give a dock with a mark (number), giving (number):\n"
        find = ("Imagine other (number):\n  Find a total (whole number between 0 and 100) where:\n    total is {}.\n"
                f"  Maximize total.\n  If none exists:\n    {FAIL}\n  The answer is total.\n")
        under = "If guess is 2:\n  "
        for source in (
            greet + under + "Salute East.\n",
            give + "  The answer is the mark + guess.\nGive East with 1 and let m be the result.\n",
            "Imagine other (number):\n  Repeat 3 times:\n    If guess is more than 5:\n      Stop repeating.\n"
            "  The answer is 1.\n",
            check + "To test a dock:\n  Try:\n    Check the dock.\n  If that fails:\n    Say 1.\n" + under + "Test East.\n",
            find.format(42),
        ):
            with self.subTest(source=source):
                self.accepted(source + CHANGE)
        for source in (
            check + "To test a dock:\n  Check the dock.\n" + under + "Test East.\n",
            give + "  By the end, the answer is at least 3.\n  The answer is the mark.\n"
            "Give East with guess and let m be the result.\n",
            "A size is a number between 1 and 5.\nTo weigh a mark (size):\n  Say 1.\nWeigh guess.\n",
            "Repeat guess times:\n  Say 1.\n",
            find.format("guess"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, "imagined value"):
                compile_source(DOCK + source + CHANGE)

    def test_through_a_provider(self):
        clerk = "A clerk must know how to:\n  check an amount (number).\n"
        ink = f"Ink is a clerk:\n  To check an amount (number):\n    If guess is 2:\n      {FAIL}\n"
        helper = "To apply a helper (clerk):\n  In the helper, check 1.\n"
        for use in (ink + "In Ink, check 1.\n", ink + "Using Ink as the clerk:\n  Check 1.\n",
                    ink + helper + "Apply Ink.\n", helper + ink + "Apply Ink.\n"):
            with self.subTest(use=use):
                self.refused(clerk + use + CHANGE, "guess", 'whether "check" fails')
        self.accepted(clerk + ink.replace("guess", "the amount") + "In Ink, check 1.\n" + CHANGE)


if __name__ == "__main__":
    unittest.main()
