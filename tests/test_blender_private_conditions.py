"""Bodies a private check may or may not decide, each run for two private weights: whatever is accepted shows the
public the same thing for both."""

import unittest

from englishscript import EnglishError, compile_source

HEAD = '''Use the random library.
A pet has a private weight (number), a private score (number), a private stash (money) and an age (number).
A desk has a private hidden (list of pets) and a private tally (list of numbers).
A lobby has a count (number) and a bell (number).
There is a lobby called Front whose count is 0 and whose bell is 0.
There is a pet called Rex whose weight is WEIGHT and whose score is 1 and whose stash is $10 and whose age is 3.
There is a pet called Tom whose weight is 5 and whose score is 2 and whose stash is $20 and whose age is 4.
There is a desk called D whose hidden is an empty list of pets and whose tally is a list of 1 and 2.
'''
CONDITION = "Rex's weight is more than 7"
SEEN = '''Say "count {Front's count} bell {Front's bell}".
Say "pets {the number of items in all pets}".
Draw a whole number from 1 to 1000000 and let later be the result.
Say "draw {later}".
'''

ALLOWED = [
    ("", "Set Rex's score to 9."),
    ("", "Add 4 to D's tally."),
    ("", "Add Rex to D's hidden."),
    ("", "Transfer $5 from Rex's stash to Tom's stash."),
    ("To train a pet:\n  Add 1 to the pet's score.\n", "Train Rex."),
    ("To note:\n  Add Rex to D's hidden.\n", "Note."),
]
REFUSED = [
    ("", "Set Front's count to 1."),
    ("", "Add 1 to Rex's age."),
    ("To tally:\n  Add 1 to Front's count.\n", "Tally."),
    ("To roll:\n  Draw a whole number from 1 to 6 and let roll be the result.\n", "Roll."),
    ("Whenever a pet's score changes, set Front's count to 1.\n", "Set Rex's score to 9."),
]


def indented(text):
    return "".join(f"  {line}\n" for line in text.split("\n"))


def shapes(setup, change):
    yield setup + f"If {CONDITION}:\n" + indented(change)
    yield setup + f"If {CONDITION}, {change[0].lower()}{change[1:]}\n"
    yield setup + "To alter:\n" + indented(f"If {CONDITION}:") + indented(indented(change).rstrip("\n")) + "Alter.\n"


def shown(body, weight):
    out = []
    compile_source(HEAD.replace("WEIGHT", weight) + body + SEEN, prove=False).run(
        out=out.append, simulated=True, seed=3)
    return out


class WhatAPrivateCheckDecidesStaysUnseen(unittest.TestCase):
    def test_what_it_may_decide_shows_the_same_either_way(self):
        for setup, change in ALLOWED:
            for body in shapes(setup, change):
                with self.subTest(body=body):
                    self.assertEqual(shown(body, "9"), shown(body, "5"))

    def test_what_would_show_is_refused(self):
        for setup, change in REFUSED:
            for body in shapes(setup, change):
                with self.subTest(body=body):
                    with self.assertRaises(EnglishError) as caught:
                        shown(body, "9")
                    self.assertIn("private", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
