"""Messages that named the wrong thing while the night market was written."""
import unittest

from englishscript import EnglishError, compile_source, lint
from englishscript.linter import Problem, tally

STALL = "A stall has a till (money).\nThere is a stall called Pot whose till is $10.\n"


def unproved(*kinds):
    return [Problem(1, 0, 1, kind, "I can't tell whether this holds: why.", None, "", category="promises") for kind in kinds]


class Messages(unittest.TestCase):
    def refusal(self, source):
        with self.assertRaises(EnglishError) as refused:
            compile_source(source)
        return refused.exception

    def test_a_word_that_does_not_link_is_the_one_marked(self):
        found = self.refusal("A place is one of river or arcade.\nTo send a gust along a place:\n  Say 1.\n")
        self.assertIn('"Along" is not a linking word', found.message)
        self.assertEqual(found.col, len("To send a gust "))
        self.assertIn("over", found.hint)

    def test_a_kind_has_no_choices_to_give_meanings(self):
        found = self.refusal(STALL + 'For a stall, warmth means "it is kind".\n')
        self.assertIn('"Stall" is a kind of thing, not a set of choices', found.message)

    def test_a_guard_never_names_a_value_the_verb_makes_itself(self):
        rule = "A stall's till is never less than $0.\n"
        for body, wanted in (("To collect from a stall:\n  This verb never fails.\n  Let the fee be $3.\n", 'under an "If"'),
                             ("To collect a fee (money) from a stall:\n  This verb never fails.\n",
                              "the stall's till is at least the fee")):
            with self.subTest(body):
                hints = [found.hint or "" for found in lint(STALL + rule + body + "  Subtract the fee from the stall's till.\n")]
                self.assertTrue(any(wanted in hint for hint in hints), hints)

    def test_the_tally_says_a_program_will_not_run_only_when_it_will_not(self):
        self.assertEqual(tally(unproved("warning", "warning")), "2 promises I can't tell about.")
        self.assertEqual(tally(unproved("error", "warning")),
                         "2 promises I can't tell about (the program won't run until 1 of them can be proved).")
        self.assertEqual(tally(unproved("error", "error")),
                         "2 promises I can't tell about (the program won't run until they can be proved).")


if __name__ == "__main__":
    unittest.main()
