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

    def test_a_name_of_several_words_stays_a_name_of_several_words(self):
        source = 'A sales figure is a whole number between 0 and 100.\nLet share (sales figure) be 5.\nSay share.\n'
        renamed = rename(source, "sales figure", "market share")
        self.assertIn("Let share (market share) be 5.", renamed)
        with self.assertRaises(RenameRefused):
            rename('A paper is a record with a title (text).\n', "paper", "lined paper")


if __name__ == "__main__":
    unittest.main()
