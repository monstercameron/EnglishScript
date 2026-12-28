import unittest

from englishscript import EnglishError, compile_source

HEAD = """A member has a private code (number) and a wins (number).
There is a member called Ann whose code is 40 and whose wins is 0.
To buy a cost (money):
  This verb spends the cost.
Let score be 0.
"""


class WhatRemainsOfAnAllowanceTellsNothingPrivate(unittest.TestCase):
    def refused(self, source, message):
        for code in ("40", "0"):
            with self.subTest(code=code), self.assertRaisesRegex(EnglishError, message):
                compile_source((HEAD + source).replace("code is 40", f"code is {code}"))

    def test_an_amount_from_private_data_is_not_charged(self):
        self.refused('Within an allowance of $50:\n  Buy $1 * Ann\'s code.\nSay score.\n',
                     "what remains of an allowance")

    def test_a_verb_cannot_charge_a_private_amount_it_reads(self):
        self.refused('To treat a member:\n  Buy $1 * the member\'s code.\nWithin an allowance of $50:\n  Treat Ann.\n',
                     "what remains of an allowance")

    def test_a_limit_from_private_data_is_refused(self):
        self.refused('Within an allowance of $1 * Ann\'s code:\n  Try:\n    Buy $30.\n  If that fails:\n'
                     '    Set score to 1.\n', "A charge or a limit can't come from private data")

    def test_a_charge_after_a_private_failure_in_the_same_try_is_refused(self):
        self.refused('Within an allowance of $50:\n  Try:\n    Let q be 1 / Ann\'s code.\n    Buy $30.\n'
                     '  If that fails:\n    Say "no".\n  Try:\n    Buy $30.\n  If that fails:\n    Set score to 1.\n',
                     "changes public state or sends outside")

    def test_a_charge_reached_through_another_verb_after_a_private_failure_is_refused(self):
        self.refused('To attempt buying for a member:\n  Let q be 1 / the member\'s code.\n  Buy $30.\n'
                     'Within an allowance of $50:\n  Try:\n    Attempt buying for Ann.\n  If that fails:\n'
                     '    Say "no".\n', "changes public state or sends outside")

    def test_a_private_limit_on_a_block_that_cannot_spend_is_allowed(self):
        said = []
        compile_source(HEAD + 'Within an allowance of $1 * Ann\'s code:\n  Say "x".\n').run(out=said.append)
        self.assertEqual(said, ["x"])

    def test_whether_a_private_limit_fails_stays_private(self):
        self.refused('Try:\n  Within an allowance of $1 * Ann\'s code:\n    Say "x".\nIf that fails:\n'
                     '  Set score to 1.\n', "private")

    def test_a_private_limit_on_a_block_that_asks_a_model_is_refused(self):
        self.refused('Within an allowance of $1 * Ann\'s code:\n  Ask the model "hi" and let r (text) be the reply.\n',
                     "A charge or a limit can't come from private data")

    def test_public_charges_in_a_try_still_work(self):
        said = []
        compile_source(HEAD + 'Within an allowance of $50:\n  Try:\n    Buy $30.\n    Fail because "no".\n'
                       '  If that fails:\n    Say "no".\n  Buy $30.\nSay "ok".\n').run(out=said.append)
        self.assertEqual(said, ["no", "ok"])


if __name__ == "__main__":
    unittest.main()
