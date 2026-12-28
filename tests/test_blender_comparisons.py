import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

DOG = 'A dog has an age (number).\n'
REX = 'There is a dog called Rex whose age is 3.\n'


def said(source):
    out = []
    compile_source(source).run(out.append)
    return out


def refusal(source):
    try:
        compile_source(source).run(lambda _: None)
    except EnglishError as error:
        return str(error)
    raise AssertionError("not refused")


class ComparisonTests(unittest.TestCase):
    def test_a_rule_takes_a_comparison_without_never_or_always(self):
        for rule, value, holds in (
            ("is at most 9", 9, True), ("is at most 9", 10, False), ("is at least 1", 0, False),
            ("is more than 1", 2, True), ("is greater than 1", 1, False), ("is less than 9", 9, False),
            ("is between 1 and 9", 5, True), ("is between 1 and 9", 10, False),
            ("is not more than 9", 10, False), ("is not less than 1", 1, True),
        ):
            with self.subTest(rule=rule, value=value):
                source = f"{DOG}A dog's age {rule}.\n{REX}Set Rex's age to {value}.\nSay \"ok\".\n"
                if holds:
                    self.assertEqual(said(source), ["ok"])
                else:
                    self.assertIn("age", refusal(source))

    def test_a_case_takes_the_comparisons_a_condition_takes(self):
        for row, expected in (("greater than 2", "y"), ("not more than 2", "n"), ("not less than 3", "y")):
            with self.subTest(row):
                source = f'Let n be 3.\nDepending on n:\n  For {row}:\n    Say "y".\n  Otherwise:\n    Say "n".\n'
                self.assertEqual(said(source), [expected])

    def test_a_value_type_rule_takes_not_more_than(self):
        source = "A score is a number that is not more than 9.\nLet s (score) be {}.\nSay s.\n"
        self.assertEqual(said(source.format(9)), ["9"])
        self.assertIn("9", refusal(source.format(10)))

    def test_never_more_than_in_a_condition_says_what_to_write(self):
        self.assertIn('"at most"', refusal(f'{DOG}{REX}If Rex\'s age is never more than 9, say "y".\n'))

    def test_one_to_nine_reads_the_same_in_a_verb_guard_and_an_adjective(self):
        guard = ("To check an amount (number):\n  This verb works only when the amount is 1 to 9.\n"
                 "  Say the amount.\nCheck 3.\n")
        self.assertEqual(said(guard), ["3"])
        adjective = f"{DOG}A dog is ripe when its age is 1 to 9.\n{REX}Say the number of ripe dogs.\n"
        self.assertEqual(said(adjective), ["1"])


if __name__ == "__main__":
    unittest.main()
