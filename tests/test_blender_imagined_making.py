import unittest

from englishscript import EnglishError, compile_source

GUESS = "Imagine guess (number):\n  The answer is 7.\n"
POT = "A pot has a size (number).\n"
PAGE = "Use the page library.\n"
PARTIES = ('A party has a title (text).\nThere is a party called Store whose title is "Shop".\n'
           'There is a party called Alice whose title is "Alice".\n')


class ImaginedMaking(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("because of an imagined value (guess", caught.exception.message)

    def test_no_way_of_making_a_thing_takes_an_imagined_value(self):
        programs = {
            "named": POT + GUESS + "There is a pot called P whose size is guess.\n",
            "new": POT + GUESS + "Let p be a new pot whose size is guess.\n",
            "there is a new": POT + GUESS + "There is a new pot whose size is guess.\n",
            "in a loop": POT + GUESS + "Repeat guess times:\n  There is a new pot whose size is 1.\n",
            "in an If": POT + GUESS + "If guess is 7:\n  There is a new pot whose size is 1.\n",
            "in a reaction": POT + GUESS + "There is a pot called P whose size is 1.\nWhenever a pot's size changes:\n"
                             "  There is a new pot whose size is guess.\n",
            "kept": POT + GUESS + "There is a pot called P whose size is 1.\nKeep P's size as guess.\n",
            "removed": POT + GUESS + "There is a pot called P whose size is 1.\nIf guess is 7:\n  Remove P.\n",
            "an obligation": PARTIES + GUESS + "Record that Store owes Alice a delivery within guess * 1 second "
                             "and let commitment be the obligation.\n",
            "a restored world": POT + GUESS + "There is a pot called P whose size is 1.\n"
                                "Let saved be a snapshot of the world.\nIf guess is 7:\n  Restore the world to saved.\n",
            "a web reply": "Use the web library.\n" + POT + GUESS + "If guess is 7:\n"
                           '  Ask the web for "https://a.example/" and let r (pot) be the reply.\n',
        }
        for name, source in programs.items():
            with self.subTest(name):
                self.refused(source)

    def test_through_a_provider(self):
        maker = POT + "A maker must know how to:\n  build with a width (number).\n"
        plain = "Plain is a maker:\n  To build with a width (number):\n    There is a new pot whose size is {}.\n"
        self.refused(maker + plain.format("the width") + GUESS + "In Plain, build with guess.\n")
        self.refused(GUESS + maker + plain.format("guess") + "In Plain, build with 3.\n")
        self.refused(maker + plain.format("1") + GUESS + "If guess is 7:\n  In Plain, build with 3.\n")
        compile_source(maker + plain.format("the width") + GUESS + "In Plain, build with 3.\n")

    def test_elements_of_a_page(self):
        note = 'There is a paragraph called Tip whose wording is "{guess}".\n'
        self.refused(PAGE + GUESS + note)
        self.refused(PAGE + GUESS + "A tile is a kind of panel.\nInside each tile:\n  " + note
                     + "There is a tile called Main.\n")

    def test_what_may_still_be_made(self):
        for source in (
            POT + GUESS + "There is a pot called P whose size is 7.\nSay guess.\n",
            POT + GUESS + "Adapt guess to reality and let sure be the result where:\n  Sure is at least 0.\n"
            "There is a pot called P whose size is sure.\n",
            POT + GUESS + "Suppose:\n  Let p be a new pot whose size is guess.\n",
            POT + "Imagine best (number):\n  Let p be a new pot whose size is 3.\n  The answer is p's size.\n",
            PAGE + GUESS + 'Say guess.\nThere is a paragraph called Tip whose wording is "a".\n',
        ):
            with self.subTest(source):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
