import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


FIND = ('The shelf gives a size (number) and a tint (text) for a place (number):\n'
        '  1 gives 5 and "red".\n'
        'Let the tries be 0.\n'
        'Let the find be the shelf for 1.\n')
REQUIRE = "Require the find to exist.\n"
USE = "Say the find's size + 1.\n"
LOSE = "To lose:\n  Set the find to the shelf for 2.\n"


def said(source):
    heard = []
    compile_source(source).run(out=heard.append)
    return heard


class WhatACallLeavesAlone(unittest.TestCase):
    def forgotten(self, verbs, call, after=""):
        with self.assertRaises(EnglishError) as caught:
            compile_source(FIND + verbs + REQUIRE + call + USE + after)
        self.assertIn("may be nothing", caught.exception.message)

    def test_a_call_that_changes_nothing(self):
        self.assertEqual(said(FIND + 'To shout:\n  Say "h".\n' + REQUIRE + "Shout.\n" + USE), ["h", "6"])

    def test_a_call_that_changes_another_variable(self):
        verbs = "To count:\n  Add 1 to the tries.\nTo fuss:\n  Count.\n"
        self.assertEqual(said(FIND + verbs + REQUIRE + "Fuss.\n" + USE), ["6"])

    def test_a_call_that_sets_it(self):
        self.forgotten(LOSE, "Lose.\n")

    def test_a_call_of_a_call_that_sets_it(self):
        self.forgotten(LOSE + "To fuss:\n  Lose.\n", "Fuss.\n")

    def test_a_call_of_a_verb_that_performs_one_it_is_given(self):
        verbs = ("To lose an amount (number):\n  Set the find to the shelf for amount.\n"
                 "To run an action (verb taking (number)):\n  Perform the action with 2.\n"
                 "To fuss:\n  Run the verb lose.\n")
        self.forgotten(verbs, "Fuss.\n")

    def test_a_verb_that_calls_itself(self):
        verbs = ("To dig an amount (number):\n  If amount is more than 0:\n    Dig amount - 1.\n"
                 "  Otherwise:\n    Set the find to the shelf for 2.\n")
        self.forgotten(verbs, "Dig 2.\n")

    def test_a_verb_that_waits(self):
        self.forgotten("To rest:\n  Wait for 1 second.\n", "Rest.\n")

    def test_a_reaction_written_later(self):
        verbs = ("A box has a size (number).\nThere is a box called B whose size is 1.\n"
                 "To grow:\n  Set B's size to 2.\n")
        self.forgotten(verbs, "Grow.\n",
                       "Whenever a box's size changes:\n  Set the find to the shelf for 2.\n")


if __name__ == "__main__":
    unittest.main()
