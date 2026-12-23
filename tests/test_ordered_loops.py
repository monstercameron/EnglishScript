import unittest

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError

SHIPS = """A ship has a draught (number).
A ship can be waiting.
There is a ship called Gull whose draught is 4.
There is a ship called Tern whose draught is 9.
There is a ship called Auk whose draught is 6.
Now Gull is waiting.
Now Tern is waiting.
"""


def said(source):
    out = []
    compile_source(SHIPS + source).run(out=out.append)
    return out


class OrderedLoopTests(unittest.TestCase):
    def test_a_loop_goes_through_a_group_in_order(self):
        for heading, name, expected in (
            ("For each ship in order of draught:", "ship", ["4", "6", "9"]),
            ("For each waiting ship in reverse order of draught:", "ship", ["9", "4"]),
            ("For each ship whose draught is more than 5 in order of draught:", "ship", ["6", "9"]),
            ("For each ship in order of draught descending then name ascending:", "ship", ["9", "6", "4"]),
            ("For each vessel in waiting ships in reverse order of draught:", "vessel", ["9", "4"]),
        ):
            with self.subTest(heading):
                self.assertEqual(said(f"{heading}\n  Say the {name}'s draught.\n"), expected)

    def test_a_thing_removed_before_its_turn_is_passed_over(self):
        for heading in ("For each ship in reverse order of draught:", "For each ship in ships in reverse order of draught:"):
            with self.subTest(heading):
                self.assertEqual(said(heading + "\n  Say the ship's draught.\n  If the number of ships is 3:\n    Remove Auk.\n"),
                                 ["9", "4"])

    def test_an_unknown_property_is_refused(self):
        with self.assertRaisesRegex(EnglishError, "I don't know that property of a ship"):
            said("For each ship in order of width:\n  Say 1.\n")

    def test_rules_are_checked_inside(self):
        rule = "A ship's draught is never less than 0.\n"
        _, good, _ = prove_source(SHIPS + rule + "For each ship in order of draught:\n  Add 1 to its draught.\n")
        _, bad, _ = prove_source(SHIPS + rule + "For each ship in order of draught:\n  Subtract 5 from its draught.\n")
        self.assertTrue(good)
        self.assertFalse(bad)


if __name__ == "__main__":
    unittest.main()
