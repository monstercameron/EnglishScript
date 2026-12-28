import unittest

from englishscript import run_source
from englishscript.rename import RenameRefused, rename


PROGRAM = """A paper (plural sheets) is a record with a title (text).
A sales figure is a whole number between 0 and 100.
A stock code looks like "SKU-" and 4 digits.
A shelf of any item type is a record with:
  a count (number).
A fee engine must know how to:
  work out the charge (money) for an amount (money).
Flat is a fee engine:
  To work out the charge (money) for an amount (money):
    The answer is $1.
The prices are cost and weight, in that order:
  "a" has 1 and 2.
Let page be a paper whose title is "x".
Let share (sales figure) be 5.
Say page's title.
Let top be a shelf of number whose count is 2.
Say share.
Say top's count.
Say (the prices for "a")'s cost or else 0.
"""


def said(source):
    output = []
    run_source(source, out=output.append)
    return output


class RenamingKindsOfValueTests(unittest.TestCase):
    def test_record_restricted_and_other_types_can_be_renamed(self):
        source = PROGRAM
        before = said(source)
        for old, new in (("paper", "note"), ("sheets", "leaves"), ("sales figure", "portion"),
                         ("stock code", "part code"), ("shelf", "rack"), ("fee engine", "toll engine"),
                         ("flat", "level"), ("prices", "rates")):
            with self.subTest(old=old):
                renamed = rename(source, old, new)
                self.assertNotEqual(renamed, source)
                self.assertEqual(said(renamed), before)

    def test_units_and_measures_can_be_renamed(self):
        source = ('A metre is a unit of length.\nA furlong is 201 metres.\nLet distance be 3 furlongs.\n'
                  'Let other be 1 furlong.\nSay (distance + other) in metres.\n')
        renamed = rename(source, "furlong", "chain")
        self.assertIn("A chain is 201 metres.\nLet distance be 3 chains.\nLet other be 1 chain.", renamed)
        self.assertIn("A pace is a unit of length.\nA furlong is 201 paces.", rename(source, "metre", "pace"))
        self.assertIn("A metre is a unit of extent.", rename(source, "length", "extent"))
        stated = ('A foot (plural feet) is a unit of length.\nA yard is 3 feet.\nLet height be 6 feet.\n'
                  'Say height in yards.\n')
        self.assertIn("A yard is 3 paws.\nLet height be 6 paws.", rename(stated, "feet", "paws"))
        self.assertIn("A paw (plural feet) is a unit of length.\nA yard is 3 feet.", rename(stated, "foot", "paw"))

    def test_taught_concepts_and_verified_calculations_can_be_renamed(self):
        concept = ('A text is frustrated according to a judge:\n  It means "annoyed about a problem".\n'
                   'Let message be "Still broken!".\nIf the message is frustrated:\n  Say "sorry".\n')
        renamed = rename(concept, "frustrated", "cross")
        self.assertIn("A text is cross according to a judge:", renamed)
        self.assertIn("If the message is cross:", renamed)
        calculation = ('Ask the model for a verified calculation (number) called double value for "double a number":\n'
                       '  Inputs:\n    The amount (number).\n  In every case, the answer is the amount * 2.\n'
                       'Say the double value of 4.\n')
        renamed = rename(calculation, "double value", "twice")
        self.assertIn('called twice for "double a number":', renamed)
        self.assertIn("Say the twice of 4.", renamed)

    def test_a_name_of_several_words_stays_a_name_of_several_words(self):
        source = 'A sales figure is a whole number between 0 and 100.\nLet share (sales figure) be 5.\nSay share.\n'
        renamed = rename(source, "sales figure", "market share")
        self.assertIn("Let share (market share) be 5.", renamed)
        with self.assertRaises(RenameRefused):
            rename('A paper is a record with a title (text).\n', "paper", "lined paper")


if __name__ == "__main__":
    unittest.main()
