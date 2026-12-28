import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

DOGS = (
    'A dog has a tag (text) and an age (number).\n'
    'There is a dog called Rex whose tag is "Rex" and whose age is 2.\n'
    'There is a dog called Fido whose tag is "Fido" and whose age is 3.\n'
    'Let ds be a list of Rex and Fido.\n'
    'Let xs be a list of 1, 2 and 4.\n'
)


def said(source):
    out = []
    compile_source(DOGS + source).run(out.append)
    return out


def refusal(source):
    try:
        compile_source(DOGS + source)
    except EnglishError as error:
        return f"{error} {error.hint or ''}"
    raise AssertionError("not refused")


class FilteringTests(unittest.TestCase):
    def test_counts_and_totals_filter_a_list(self):
        for sentence, expected in (
            ("the number of items in ds whose age is 2", "1"),
            ("the number of items in ds where the dog's age is 2", "1"),
            ("the number of items in xs where each item is more than 1", "2"),
            ("the total of xs where each item is more than 1", "6"),
            ("the largest of xs where each item is less than 4", "2"),
            ("the number of ds whose age is 2", "1"),
            ("the total age of ds whose age is 3", "3"),
        ):
            with self.subTest(sentence):
                self.assertEqual(said(f"Say {sentence}.\n"), [expected])

    def test_a_loop_name_can_be_used_in_its_where(self):
        for head in ("x in xs where x is more than 1:\n  Say x.\n",
                     "d in ds where d's age is 3:\n  Say d's age.\n",
                     "d in all dogs where d's age is 3:\n  Say d's age.\n"):
            with self.subTest(head):
                self.assertTrue(said("For each " + head))

    def test_a_later_where_still_belongs_to_the_outer_filter(self):
        source = ("Let ys be xs where each item is more than the number of items in xs where each item is less than 4.\n"
                  "Say the number of items in ys.\n")
        self.assertEqual(said(source), ["0"])

    def test_brackets_keep_a_filter_with_the_inner_list(self):
        source = ("Let ys be xs where each item is more than (the number of items in xs where each other is less than 2).\n"
                  "Say the number of items in ys.\n")
        self.assertEqual(said(source), ["2"])

    def test_arithmetic_after_whose_is_refused_for_a_list_too(self):
        for group in ("dogs", "ds", "items in ds"):
            with self.subTest(group):
                self.assertIn("two ways", refusal(f"Say the number of {group} whose age is 1 + 1.\n"))

    def test_or_whose_says_what_to_write(self):
        for group in ("dogs", "items in ds"):
            with self.subTest(group):
                self.assertIn('write "where"', refusal(f"Say the number of {group} whose age is 2 or whose age is 3.\n"))


class AggregateTests(unittest.TestCase):
    def test_every_aggregate_takes_a_property_of_a_group(self):
        for sentence, expected in (
            ("the largest age of dogs", "3"),
            ("the smallest age of dogs", "2"),
            ("the average age of dogs", "2.5"),
            ("the median age of dogs", "2.5"),
            ("the largest age of ds", "3"),
        ):
            with self.subTest(sentence):
                self.assertEqual(said(f"Say ({sentence}) or else 0.\n"), [expected])

    def test_every_aggregate_takes_a_value_for_each(self):
        for sentence, expected in (
            ("the largest of x*2 for each x in xs", "8"),
            ("the smallest of x*2 for each x in xs", "2"),
            ("the average of x for each x in xs where x is more than 1", "3"),
        ):
            with self.subTest(sentence):
                self.assertEqual(said(f"Say ({sentence}) or else 0.\n"), [expected])

    def test_a_declared_largest_property_keeps_its_name(self):
        source = ('A box has a largest age (number).\nThere is a box called Crate whose largest age is 7.\n'
                  "Say the largest age of Crate.\n")
        self.assertEqual(said(source), ["7"])

    def test_a_list_is_counted_and_searched_like_its_siblings(self):
        source = ('Say the number of xs.\nIf xs contains 4, say "has".\nIf xs does not contain 5, say "lacks".\n'
                  'If ds contains Rex, say "Rex".\n')
        self.assertEqual(said(source), ["3", "has", "lacks", "Rex"])

    def test_contains_on_a_list_refuses_the_wrong_type(self):
        self.assertIn("can't be one of its items", refusal('If xs contains "a", say "y".\n'))


class BracketAndConstructorTests(unittest.TestCase):
    def test_a_collection_can_be_written_in_brackets(self):
        for sentence, expected in (
            ("the number of items in (a list of 1 and 2)", "2"),
            ("the number of items in (a set of 1 and 2)", "2"),
            ("the number of entries in (an empty map from text to number)", "0"),
            ("item 1 of (a list of 5)", "5"),
            ("the total of (a list of 5 and 6)", "11"),
        ):
            with self.subTest(sentence):
                self.assertEqual(said(f"Say {sentence}.\n"), [expected])

    def test_a_list_outside_brackets_says_to_add_them(self):
        self.assertIn("in brackets", refusal("Say the number of items in a list of 1 and 2.\n"))

    def test_an_unbracketed_inline_condition_says_to_add_brackets(self):
        self.assertIn("goes in brackets", refusal('Say "a" if 1 is 1, otherwise "b".\n'))

    def test_all_of_a_kind_is_a_list_anywhere(self):
        source = 'Say the number of items in all dogs.\nIf Rex is in all dogs, say "in".\n'
        self.assertEqual(said(source), ["2", "in"])

    def test_things_and_records_are_made_the_same_ways(self):
        record = "A dot is a record with an x (number) and a y (number).\n"
        for made in ("a dot whose x is 1 and whose y is 2", "a dot whose x is 1, y is 2"):
            with self.subTest(made):
                self.assertEqual(said(record + f"Let d be {made}.\nSay d's x + d's y.\n"), ["3"])
        self.assertIn('write "a dot whose x is 1"', refusal(record + "Let d be a new dot whose x is 1.\n"))
        for made in ('a new dog whose tag is "A", age is 4', 'a new dog whose tag is "A" and age is 4'):
            with self.subTest(made):
                self.assertEqual(said(f"Let r be {made}.\nSay r's age.\n"), ["4"])


if __name__ == "__main__":
    unittest.main()
