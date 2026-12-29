"""A reaction carried out "only the first time" answers a press on a page as it does in a run."""

import unittest

from englishscript.web_targets import build_web_app
from tests.test_blender_page_rules import ENGINE, in_a_run, pressed

TOP = """Use the page library.
A dragon has a hoard (number).
A dragon's hoard is never less than 0.
A lever is a kind of button.
There is a dragon called Smaug whose hoard is 0.
There is a heading called Board whose wording is "".
There is a button called Go whose label is "Go".
There is a button called Mend whose label is "Mend".
There is a lever called Red whose label is "Red".
There is a lever called Blue whose label is "Blue".
"""
MARK = """  Set Board's wording to "{Board's wording}1".\n"""


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class OnAPage(unittest.TestCase):
    def board(self, source, *names):
        page = pressed(build_web_app(TOP + source).files["app.js"].decode(), [name.lower() for name in names])
        self.assertEqual(page, in_a_run(TOP + source, names))
        return page[1]["Board"]

    def test_once(self):
        self.assertEqual(self.board("Whenever Go is pressed, only the first time:\n" + MARK, "Go", "Mend", "Go"), "1")

    def test_beside_one_that_answers_every_press(self):
        source = ("Whenever Go is pressed, only the first time:\n" + MARK
                  + "Whenever Go is pressed:\n" + MARK.replace("1", "2"))
        self.assertEqual(self.board(source, "Go", "Go", "Go"), "1222")

    def test_once_for_each(self):
        source = "Whenever a lever is pressed, only the first time for each lever:\n" + MARK
        self.assertEqual(self.board(source, "Red", "Red", "Go", "Blue", "Blue"), "11")

    def test_a_press_that_was_undone_does_not_count(self):
        source = ("Whenever Mend is pressed:\n  Set Smaug's hoard to 8.\nWhenever Go is pressed, only the first time:\n"
                  + MARK + "  Subtract 5 from Smaug's hoard.\n")
        self.assertEqual(self.board(source, "Go", "Mend", "Go", "Go"), "1")

    def test_a_press_while_the_page_was_made_counts(self):
        source = "Whenever Go is pressed, only the first time:\n" + MARK
        self.assertEqual(self.board(source + "Now Go is pressed.\n", "Go", "Go"), "1")
        self.assertEqual(self.board(source.replace("Go", "a lever").replace("time:", "time for each lever:")
                                    + "Now Red is pressed.\n", "Red", "Blue"), "11")


if __name__ == "__main__":
    unittest.main()
