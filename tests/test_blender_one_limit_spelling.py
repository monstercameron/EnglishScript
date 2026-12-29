import unittest

from englishscript import EnglishError, compile_source

GOBLIN = "A goblin has a loot (money), a count (whole number) and a nap (time).\n"


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    raise AssertionError("it compiled")


class OneSpellingForALimit(unittest.TestCase):
    def test_a_rule_names_never_less_than_and_never_more_than(self):
        for written, right in (
            ("always at least 1", "never less than"),
            ("at least 1", "never less than"),
            ("not less than 1", "never less than"),
            ("always at most 9", "never more than"),
            ("at most 9", "never more than"),
            ("never greater than 9", "never more than"),
            ("never negative", "never less than 0"),
            ("always positive", "always more than 0"),
        ):
            self.assertIn(f'is written "{right}"', refusal(f"{GOBLIN}A goblin's count is {written}.\n"), written)

    def test_the_zero_named_is_written_as_the_value_is(self):
        for prop, zero in (("loot", "$0"), ("nap", "0 seconds"), ("count", "0")):
            said = refusal(f"{GOBLIN}A goblin's {prop} is never negative.\n")
            self.assertIn(f'is written "never less than {zero}"', said)
            compile_source(f"{GOBLIN}A goblin's {prop} is never less than {zero}.\n")

    def test_both_limits_in_one_rule_are_written_with_between(self):
        with self.assertRaises(EnglishError) as refused:
            compile_source(f"{GOBLIN}A goblin's count is always at least 1 and at most 9.\n")
        self.assertIn("is always between", refused.exception.hint)
        compile_source(f"{GOBLIN}A goblin's count is always between 1 and 9.\n")

    def test_a_type_names_at_least_and_at_most(self):
        for written, right in (
            ("never less than 1", "at least"),
            ("never more than 9", "at most"),
            ("never negative", "at least 0"),
            ("always positive", "more than 0"),
            ("positive", "more than 0"),
            ("not less than 1", "at least"),
            ("always at least 1", "at least"),
        ):
            self.assertIn(f'is written "{right}"', refusal(f"A size is a whole number that is {written}.\n"), written)

    def test_of_at_least_names_that_is_at_least(self):
        self.assertIn('"that is at least"', refusal("A size is a whole number of at least 1.\n"))

    def test_a_type_takes_no_always(self):
        self.assertIn('without "always"', refusal("A size is a whole number that is always between 1 and 9.\n"))


if __name__ == "__main__":
    unittest.main()
