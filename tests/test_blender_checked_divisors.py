"""A division that was checked first can't fail, so it decides nothing; and a variable stays imagined until it surely isn't."""

import unittest

from englishscript import EnglishError, compile_source

HEAD = """A dock has a load (number) and a mark (number).
There is a dock called East whose load is 4 and whose mark is 0.
Imagine guess (number):
  The answer is 2.
"""
CHANGE = "Set East's mark to 5.\n"
UNDER = "  If guess is 2:\n    Say 8 / East's load.\n"
CHECK = "If East's load is more than 0:\n"
ANN = """A patient has a private stay (number) and a private note (number).
There is a patient called Ann whose stay is 5 and whose note is 1.
"""
ASK = 'Ask the model "hi" and let y (text) be the reply.\n'


class CheckedDivisors(unittest.TestCase):
    def accepted(self, source, head=HEAD):
        compile_source(head + source)

    def refused(self, source, word="imagined", head=HEAD):
        with self.assertRaises(EnglishError) as caught:
            compile_source(head + source)
        self.assertIn(word, caught.exception.message)

    def test_a_checked_division_decides_nothing(self):
        for source in (
            "If guess is more than 0:\n  Let m be 1 / guess.\n  Say m.\n",
            "If guess is not 0:\n  Say 1 / guess + 2.\n",
            "If guess is 0:\n  Say 1.\nOtherwise:\n  Say 1 / guess.\n",
            "Say 1 / (guess * guess + 1).\n",
            "To share a dock:\n  If guess is more than 0:\n    Say 8 / guess.\nShare East.\n",
            "To fill a dock with an amount (number):\n  This verb works only when the amount is more than 0.\n"
            "  Say guess / the amount.\nFill East with 1.\n",
            CHECK + UNDER,
        ):
            with self.subTest(source):
                self.accepted(source + CHANGE)
        self.accepted("Try:\n  If guess is more than 0:\n    Say 8 / guess.\nIf that fails:\n  Set East's load to 5.\n")

    def test_a_range_is_a_check(self):
        self.accepted("Say 1 / guess.\n" + CHANGE,
                      "A size is a number between 1 and 5.\n" + HEAD.replace("guess (number)", "guess (size)"))

    def test_a_check_that_does_not_rule_zero_out(self):
        for source in (
            "If guess is more than -1:\n  Say 1 / guess.\n",
            "If guess is more than 0:\n  Say 1 / (guess - 1).\n",
            "If guess is more than 0:\n  Say 1 / guess + 1 / (guess - 2).\n",
            "If guess is more than 0:\n  Say 1.\nOtherwise:\n  Say 1 / guess.\n",
            "If guess is more than 0:\n  Say 1.\nSay 1 / guess.\n",
            "Let k be guess.\nIf k is more than 0:\n  Set k to 0.\n  Say 1 / k.\n",
            "Let k be guess.\nIf k is more than 0:\n  Repeat 3 times:\n    Say 1 / k.\n    Set k to k - 1.\n",
            "If guess is more than 0 or East's load is 4:\n  Say 1 / guess.\n",
        ):
            with self.subTest(source):
                self.refused(source + CHANGE)

    def test_a_check_does_not_outlast_a_wait(self):
        lower = "Meanwhile:\n  Wait for 1 second.\n  Set East's load to 0.\n"
        self.accepted(lower + "Wait for 2 seconds.\n" + CHECK + UNDER + CHANGE)
        for wait in ("Wait for 2 seconds.", 'Ask the model "hi" and let y (text) be the reply.', 'Ask "n?" and let y (number) be the reply.'):
            with self.subTest(wait):
                self.refused(lower + CHECK + f"  {wait}\n" + UNDER + CHANGE)
        go = ("To go with an amount (number):\n  This verb works only when the amount is more than 0.\n  Wait for 2 seconds.\n"
              "  If guess is 2:\n    Say 8 / the amount.\nGo with 1.\n")
        self.accepted(go + CHANGE)

    def test_a_check_does_not_outlast_a_change_that_sets_off_a_reaction(self):
        reaction = "Whenever a dock's mark changes:\n  Set East's load to 0.\n"
        change = "  Set East's mark to 2.\n"
        self.accepted(CHECK + change + UNDER + CHANGE)
        self.refused(reaction + CHECK + change + UNDER + CHANGE)
        private = "If Ann's note is more than 0:\n  Set Ann's stay to 2.\n  Let q be 1 / Ann's note.\n"
        self.accepted(private + ASK, ANN)
        for source in ("Whenever a patient's stay changes:\n  Set Ann's note to 0.\n" + private + ASK,
                       private + ASK + "Whenever a patient's stay changes:\n  Set Ann's note to 0.\n"):
            with self.subTest(source):
                self.refused(source, "it can fail because of patient's private note", ANN)


class StillImagined(unittest.TestCase):
    def outcome(self, source):
        try:
            compile_source(HEAD + source)
        except EnglishError as error:
            self.assertIn("imagined", error.message)
            return "refused"
        return "accepted"

    def test_a_set_that_may_not_have_run_leaves_a_variable_imagined(self):
        real = "Set k to 0.\n"
        for before in ("To drop:\n  ", "Whenever a dock's load changes:\n  ", "If East's load is 4:\n  ",
                       "For each dock:\n  ", "Every 1 second until East's load is 9:\n  "):
            with self.subTest(before):
                self.assertEqual(self.outcome(f"Let k be guess.\n{before}{real}If k is more than 0:\n  {CHANGE}"), "refused")
        attempt = f"Let k be guess.\nTry:\n  {real}If that fails:\n  Say 1.\nIf k is more than 0:\n  {CHANGE}"
        self.assertEqual(self.outcome(attempt), "refused")

    def test_a_set_that_may_not_have_run_leaves_what_a_variable_rests_on(self):
        head = ("A firm has a size (number), a tag (number) and a rank (number).\n"
                "A firm's rank may never depend on a firm's size.\n"
                "There is a firm called Acme whose size is 1 and whose tag is 2 and whose rank is 0.\n")
        reset = "Set k to 0.\n"
        steps = ["Let k be Acme's size.\n", f"If Acme's tag is 1:\n  {reset}", "Set Acme's rank to k.\n"]
        body = "To go:\n" + "".join(f"  {line}\n" for line in "".join(steps).splitlines()) + "Go.\n"
        for source in ("".join(steps), body):
            with self.subTest(source), self.assertRaisesRegex(EnglishError, "may never depend on"):
                compile_source(head + source)
        compile_source(head + body.replace(f"  If Acme's tag is 1:\n    {reset}", f"  {reset}"))

    def test_a_set_that_surely_ran_makes_it_real(self):
        self.assertEqual(self.outcome(f"Let k be guess.\nSet k to 0.\nIf k is more than 0:\n  {CHANGE}"), "accepted")
        self.assertEqual(self.outcome("Let k be guess.\nIf East's load is 4:\n  Set k to 0.\n  If k is more than 0:\n"
                                      f"    {CHANGE}"), "accepted")
        self.assertEqual(self.outcome("For each dock:\n  Let k be guess.\n  Set k to 0.\n  If k is more than 0:\n"
                                      f"    {CHANGE}"), "accepted")


if __name__ == "__main__":
    unittest.main()
