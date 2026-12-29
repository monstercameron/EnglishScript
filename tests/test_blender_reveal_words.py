"""A refusal about what a crossing would reveal reads as a sentence and names the file of each line it speaks of."""

import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_file, compile_source
from englishscript.lexer import EnglishError

KINDS = """A bid has an amount (money).
A bid lives on the house.
A bid may never leave the house.
A bid's amount is always more than $0.
"""
OFFER = """To offer an amount (money):
  On the phone:
    Try:
      On the house:
        There is a new bid whose amount is the amount.
    If that fails because of a network outage:
      Say "lost".
"""
TELLS = "Crossing to the house here would reveal private data: whether the Try on line {} fails depends on the private rule on line 4{}."


class RevealWords(unittest.TestCase):
    def refusal(self, compiled, *arguments):
        with self.assertRaises(EnglishError) as refused:
            compiled(*arguments)
        return refused.exception.message

    def in_two_files(self, chapter, program):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "bids.english").write_text(chapter)
            main = Path(folder, "main.english")
            main.write_text("Use the bids chapter.\n" + program)
            return self.refusal(compile_file, main)

    def test_in_one_file(self):
        self.assertEqual(self.refusal(compile_source, KINDS + OFFER + "Offer $2.\n"), TELLS.format(7, ""))

    def test_a_rule_in_a_chapter(self):
        self.assertEqual(self.in_two_files(KINDS, OFFER + "Offer $2.\n"), TELLS.format(4, " of the bids chapter"))

    def test_all_in_a_chapter(self):
        self.assertEqual(self.in_two_files(KINDS + OFFER, "Offer $2.\n"),
                         TELLS.format("7 of the bids chapter", " of the bids chapter"))

    def test_a_role_that_decides_a_crossing(self):
        source = """A member has a private debt (money).
There is a member called Olu whose debt is $5.
To go with a sum (money):
  On the phone:
    Try:
      If the sum is more than $1:
        On the house:
          Say "x".
    If that fails because of a network outage:
      Say "lost".
Go with Olu's debt.
"""
        self.assertIn('because it depends on "sum" when crossing to the house.', self.refusal(compile_source, source))


if __name__ == "__main__":
    unittest.main()
