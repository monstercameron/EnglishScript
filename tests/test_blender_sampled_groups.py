import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main

LISTED = """A shelf has some books (list of text) and a room (number).
There is a shelf called Low whose room is 3.
It is undecided how to work out the pull (number) of a shelf:
  By room, use the shelf's room.
  By count, use the number of items in the shelf's books.
Until decided, if they disagree:
  Say "No idea.".
To fill a shelf with a title (text):
  If the pull of the shelf is at least 2:
    Add the title to the shelf's books.
Fill Low with "Ada".
"""

MAPPED = """A shelf has some counts (map from text to number) and a room (number).
There is a shelf called Low whose room is 3 and whose counts is an empty map from text to number.
It is undecided how to work out the pull (number) of a shelf:
  By room, use the shelf's room.
  By count, use the entry for "guest" in (the shelf's counts) or else 0.
Until decided, if they disagree:
  Say "No idea.".
To fill a shelf with a title (text):
  If the pull of the shelf is at least 2:
    Set the entry for the title in the shelf's counts to 1.
Fill Low with "Ada".
"""

WEIGHTS = """This chapter shares only {names}.
A gram is a unit of mass.
A kilogram is 1,000 grams.
"""

WEIGHED = """Use the weights chapter.
Let the handful (mass) be 3 grams.
Say the handful shown in grams.
"""


class QuestionsAboutGroups(unittest.TestCase):
    def test_a_verb_that_changes_a_list_or_a_map(self):
        for source, change in ((LISTED, "books becomes (guest)"), (MAPPED, "counts becomes (guest: 1)")):
            with self.subTest(change), TemporaryDirectory() as folder:
                path = Path(folder, "shelf.english")
                path.write_text(source, encoding="utf-8")
                out, problems = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(problems):
                    main(["--questions", str(path)])
                self.assertEqual(problems.getvalue(), "")
                self.assertIn(change, out.getvalue())


class SharedMeasures(unittest.TestCase):
    def said(self, names):
        with TemporaryDirectory() as folder:
            Path(folder, "weights.english").write_text(WEIGHTS.format(names=names), encoding="utf-8")
            out = []
            compile_source(WEIGHED, folder=Path(folder)).run(out.append)
            return out

    def test_a_chapter_shares_a_measure_with_its_units(self):
        self.assertEqual(self.said("gram and mass"), ["3 grams"])

    def test_a_measure_that_is_not_shared_is_not_a_type_elsewhere(self):
        with self.assertRaisesRegex(EnglishError, '"mass" is not a type'):
            self.said("gram")


class WordedArithmetic(unittest.TestCase):
    def test_a_part_that_needs_brackets_is_named(self):
        for value in ("the larger of 10 - 2 and 3", "the remainder of 10 - 2 divided by 3", "the smaller of 5 and"):
            with self.subTest(value), self.assertRaises(EnglishError) as caught:
                compile_source(f"Say {value}.")
            self.assertIn("I can't read what follows", caught.exception.message)
            self.assertIn("(10 - 2)", caught.exception.hint)

    def test_a_property_of_that_name_is_still_the_property(self):
        out = []
        compile_source("""A pair has a larger (number).
There is a pair called Twins whose larger is 4.
Say the larger of Twins.
""").run(out.append)
        self.assertEqual(out, ["4"])


if __name__ == "__main__":
    unittest.main()
