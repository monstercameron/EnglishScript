import unittest

from englishscript import EnglishError, compile_source


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class WholeNumberTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            said(source)
        self.assertIn(words, caught.exception.message)

    def test_whole_number_stands_where_number_does(self):
        self.assertEqual(said(
            "A goblin has some loot (whole number) and a share (list of whole numbers).\n"
            "To pinch a count (whole number):\n"
            "  Say the count.\n"
            "There is a goblin called Nib whose loot is 2.\n"
            "Add 3 to Nib's share.\n"
            "Pinch Nib's loot.\n"
            "Say the total of Nib's share.\n"), ["2", "3"])

    def test_a_fraction_is_refused(self):
        kind = "A goblin has a loot (whole number).\n"
        self.refused(kind + "There is a goblin called Nib whose loot is 2.5.\n", "2.5 does not fit a whole number")
        self.assertEqual(said(kind + "There is a goblin called Nib whose loot is 2.\n"
                              "Try:\n  Set Nib's loot to 5 / 2.\nIf that fails:\n  Say \"no\".\n"), ["no"])

    def test_some_goes_before_an_amount(self):
        self.assertEqual(said(
            "A goblin has some purse (money), some rest (time) and some odds (percent).\nSay 1.\n"), ["1"])
        self.refused("A goblin has some title (text).\n", '"title" is one value')


if __name__ == "__main__":
    unittest.main()
