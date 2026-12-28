import unittest

from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import EnglishError


BOX = ("A box has a size (number) and a tier (number).\n"
       "There is a box called B whose size is 1 and whose tier is 2.\n")
LIMIT = "A box's tier is never more than 6.\n"
GROW = ("To grow a box to an amount (number):\n"
        "  This verb never fails.\n"
        "  Set the box's size to the amount.\n")
KEEP = "Keep each box's tier as its size * 2.\n"
REACTION = "Whenever a box's size changes:\n  Set the box's tier to the box's size * 2.\n"


def verdict(source):
    found = [one for one in prove_source(source)[0]
             if one.line is not None and one.line.text.strip() == "This verb never fails."]
    assert len(found) == 1, found
    return found[0]


def failure(source):
    try:
        compile_source(source, prove=False).run(out=lambda _: None)
    except EnglishError as error:
        return str(error.message)
    return None


class NeverFailsAndWhatItSetsOff(unittest.TestCase):
    def cannot_tell(self, source, sentence, stops=True):
        found = verdict(source)
        self.assertEqual(found.status, "unknown", found.message)
        self.assertIn(sentence, found.message)
        if stops:
            self.assertIsNotNone(failure(source))

    def holds(self, source):
        found = verdict(source)
        self.assertEqual(found.status, "holds", found.message)
        self.assertIsNone(failure(source))

    def test_a_kept_value_that_breaks_a_rule(self):
        self.cannot_tell(BOX + LIMIT + KEEP + GROW + "Grow B to 5.\n", "Keep each box's tier")

    def test_a_reaction_that_breaks_a_rule(self):
        self.cannot_tell(BOX + LIMIT + REACTION + GROW + "Grow B to 5.\n", "Whenever a box's size changes")

    def test_the_failure_is_outside_a_callers_try(self):
        self.cannot_tell(BOX + LIMIT + KEEP + GROW + "Try:\n  Grow B to 5.\nIf that fails:\n  Say \"caught\".\n",
                         "Keep each box's tier")

    def test_a_reaction_that_fails(self):
        self.cannot_tell(BOX + "Whenever a box's size changes:\n  Fail because \"too big\".\n" + GROW
                         + "Grow B to 5.\n", "Whenever a box's size changes")

    def test_a_reaction_to_what_a_reaction_changes(self):
        self.cannot_tell(
            BOX + "A tally has a count (number).\nThere is a tally called T whose count is 0.\n"
            "A tally's count is never more than 2.\n"
            "Whenever a box's size changes:\n  Set T's count to T's count + 5.\n" + GROW + "Grow B to 5.\n",
            "Whenever a box's size changes")

    def test_a_block_for_when_everything_has_settled(self):
        self.cannot_tell(BOX + "Whenever everything has settled:\n  Fail because \"too big\".\n" + GROW
                         + "Grow B to 5.\n", "Whenever everything has settled")

    def test_a_harmless_settled_block_leaves_the_promise_proved(self):
        self.holds(BOX + "Whenever everything has settled:\n  Say \"done\".\n" + GROW + "Grow B to 5.\n")

    def test_a_kept_adjective_that_may_break_a_rule(self):
        self.cannot_tell(BOX + LIMIT + "A box is heavy when its size is more than 3.\nA box can be flagged.\n"
                         "Keep each box flagged when it is heavy.\n" + GROW + "Grow B to 5.\n",
                         "Keep each box flagged", stops=False)

    def test_reactions_that_set_each_other_off(self):
        self.cannot_tell(
            BOX + "Whenever a box's size changes:\n  Add 1 to the box's tier.\n"
            "Whenever a box's tier changes:\n  Add 1 to the box's size.\n" + GROW + "Grow B to 5.\n",
            "may never come to rest")

    def test_a_kept_value_that_never_settles(self):
        self.cannot_tell(BOX + "Keep each box's tier as its size + its tier.\n" + GROW + "Grow B to 5.\n",
                         "may never come to rest")

    def test_a_kept_value_that_cannot_fail_is_proved(self):
        self.holds(BOX + KEEP + GROW + "Grow B to 5.\n")

    def test_a_reaction_that_cannot_fail_is_proved(self):
        self.holds(BOX + REACTION + GROW + "Grow B to 5.\n")

    def test_a_verb_that_changes_nothing_sets_nothing_off(self):
        self.holds(BOX + LIMIT + KEEP + "To greet:\n  This verb never fails.\n  Say \"hello\".\nGreet.\n")


if __name__ == "__main__":
    unittest.main()
