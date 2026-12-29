"""A reaction that runs on its own and fails puts back what it changed since its last wait."""
import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

CAVE = """EnglishScript 1.41.
A dragon has a hoard (number) and a temper (number).
A dragon is awake when its temper is at least 3.
A dragon's hoard is never less than 0.
A goblin has a loot (number) and a private stash (number).
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
There is a goblin called Nib whose loot is 0 and whose stash is 0.
Let the seen be 0.
"""
SAID = "That could not be done: "


class Late(unittest.TestCase):
    def run_it(self, defined, how, body, after):
        out = []
        compile_source(f"{CAVE}{defined}Whenever Smaug becomes awake, {how}:\n{body}"
                       f"Set Smaug's temper to 4.\nWait for 5 seconds.\n{after}").run(out=out.append, testing=True)
        return [str(line).rstrip("\n") for line in out]


class PutBack(Late):
    def test_what_it_changed_is_put_back_and_the_program_goes_on(self):
        for how in ("after 1 second of stillness", "stopping any earlier run"):
            with self.subTest(how):
                self.assertEqual(self.run_it("", how, "  Add 5 to Nib's loot.\n  Add 1 to the seen.\n"
                                             "  Let the thief be a new goblin whose loot is 1 and whose stash is 0.\n"
                                             '  Say "horn".\n  Fail because "no horn".\n',
                                             'Say "{Nib\'s loot} {the seen} {the number of goblins} {Smaug\'s temper}".\n'),
                                 ["horn", SAID + "no horn", "0 0 1 4"])

    def test_what_it_changed_before_a_wait_stays(self):
        self.assertEqual(self.run_it("", "stopping any earlier run", "  Add 5 to Nib's loot.\n  Wait for 1 second.\n"
                                     "  Add 7 to Nib's loot.\n  Subtract 21 from Smaug's hoard.\n", "Say Nib's loot.\n")[-1], "5")

    def test_what_it_set_off_is_put_back_or_never_starts(self):
        said = self.run_it("Whenever a goblin's loot changes, add 1 to the seen.\n", "stopping any earlier run",
                           "  Add 5 to Nib's loot.\n  Meanwhile:\n    Wait for 1 second.\n    Say \"never\".\n  Fail because \"x\".\n",
                           "Say the seen.\n")
        self.assertEqual(said, [SAID + "x", "0"])

    def test_one_that_succeeds_or_ends_the_program_keeps_its_changes(self):
        self.assertEqual(self.run_it("", "stopping any earlier run", "  Add 5 to Nib's loot.\n  Stop.\n", "Say Nib's loot.\n"), ["5"])

    def test_reactions_without_end(self):
        said = self.run_it("Whenever a goblin's loot changes, add 1 to Nib's loot.\n", "after 1 second of stillness",
                           "  Add 1 to Nib's loot.\n", "Say Nib's loot.\n")
        self.assertIn("200 levels", said[0])
        self.assertEqual(said[-1], "0")


class Private(Late):
    FAILS = "  Set Nib's stash to 5 / Nib's stash.\n"
    SEEN = "  Set the seen to 1.\n"

    def refused(self, body, defined=""):
        with self.assertRaises(EnglishError) as caught:
            self.run_it(defined, "stopping any earlier run", body, "")
        self.assertIn("would reveal private data", caught.exception.message)

    def runs(self, body, last, defined=""):
        self.assertEqual(self.run_it(defined, "stopping any earlier run", body, "Say the seen.\n")[-1], last)

    def test_a_public_change_tells_of_a_private_failure_before_or_after_it(self):
        self.refused(self.SEEN + self.FAILS)
        self.refused(self.FAILS + self.SEEN)
        self.refused(self.FAILS + "  Wait for 1 second.\n" + self.SEEN)
        self.refused(self.SEEN + "  If the seen is 2, wait for 1 second.\n" + self.FAILS)

    def test_a_change_before_a_sure_wait_does_not_tell(self):
        self.runs(self.SEEN + "  Wait for 1 second.\n" + self.FAILS, "1")

    def test_a_failure_that_is_handled_or_ruled_out_does_not_tell(self):
        self.runs(self.SEEN + "  If Nib's stash is not 0, set Nib's stash to 5 / Nib's stash.\n", "1")
        self.runs("  Try, set Nib's stash to 5 / Nib's stash.\n  If that fails, set Nib's stash to 9.\n" + self.SEEN, "1")

    def test_a_handler_whose_verb_fails(self):
        self.refused(self.SEEN + "  Try, set Nib's stash to 5 / Nib's stash.\n  If that fails, give up.\n",
                     'To give up:\n  Fail because "x".\n')

    def test_a_private_rule_and_who_may(self):
        self.refused(self.SEEN + "  Acting as Nib:\n    Peek.\n",
                     "To peek:\n  Set Nib's stash to 1.\nOnly a goblin may peek when the goblin's stash is more than 0.\n")
        self.runs(self.SEEN + "  Acting as Nib:\n    Peek.\n", "1",
                  "To peek:\n  Set Nib's stash to 1.\nOnly a goblin may peek when the goblin's loot is 0.\n")


if __name__ == "__main__":
    unittest.main()
