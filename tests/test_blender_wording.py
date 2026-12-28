import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


HEAD = '''A parcel has a weight (number) and a status (text).
There is a parcel called Book whose weight is 1 and whose status is "late".
There is a parcel called Sofa whose weight is 40 and whose status is "sent".
'''


def said(body):
    lines = []
    compile_source(HEAD + body + "\n").run(out=lines.append)
    return lines


class FilterWordTests(unittest.TestCase):
    def test_whose_filters_a_list_of_things_as_it_filters_a_group(self):
        self.assertEqual(
            said('Let ps be all parcels.\nLet qs be ps whose status is "late".\nSay the number of items in qs.'),
            ["1"])

    def test_two_whose_parts_filter_a_list_in_a_loop(self):
        self.assertEqual(
            said('Let ps be all parcels.\nFor each p in ps whose status is "late" and whose weight is 1:\n  Say p\'s name.'),
            ["Book"])

    def test_where_filters_a_group_when_counting(self):
        self.assertEqual(said('Say the number of parcels where its status is "late".'), ["1"])
        self.assertEqual(said('Say the number of parcels whose weight is 40 where its status is "late".'), ["0"])

    def test_where_filters_a_group_when_adding_up(self):
        self.assertEqual(said('Say the total weight of parcels where its status is "late".'), ["1"])

    def test_where_filters_a_group_in_a_loop(self):
        self.assertEqual(said('For each parcel where its status is "late":\n  Say the parcel\'s name.'), ["Book"])
        self.assertEqual(
            said('For each parcel where the parcel\'s weight is more than 0 in reverse order of weight:\n  Say the parcel\'s name.'),
            ["Sofa", "Book"])

    def test_a_filtered_loop_proves_nothing_about_the_whole_kind(self):
        source = HEAD + '''A shelf has a load (number).
There is a shelf called Low whose load is 0.
A shelf's load is never more than 10.

For each parcel where its weight is at most 10:
  Set Low's load to the parcel's weight.
Say Low's load.
'''
        lines = []
        compile_source(source).run(out=lines.append)
        self.assertEqual(lines, ["1"])


class ItemWordTests(unittest.TestCase):
    def test_number_and_name_stand_for_the_items_of_a_plain_list(self):
        for body in (
            'If every number in ns is more than 0:\n  Say "ok".',
            'If for every number in ns, number is more than 0:\n  Say "ok".',
            'If every name in ns is more than 0:\n  Say "ok".',
        ):
            with self.subTest(body=body):
                self.assertEqual(said("Let ns be a list of 1, 2.\n" + body), ["ok"])

    def test_a_word_that_cannot_stand_for_the_items_names_the_form_that_works(self):
        for body, lead in (
            ('Let ns be a list of 1, 2.\nIf every text in ns is more than 0:\n  Say "ok".', "every item in ns"),
            ('Let ns be all parcels.\nIf every name in ns is "Book":\n  Say "ok".', "every item in ns"),
            ('Let ns be a list of 1, 2.\nLet total be 3.\nIf no total in ns is 1:\n  Say "ok".', "no item in ns"),
        ):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    said(body)
                self.assertIn(lead, caught.exception.message + " " + (caught.exception.hint or ""))

    def test_there_is_no_empty_test_and_the_message_names_the_form_that_works(self):
        for body, form in (
            ('Let t be "a".\nIf t is empty:\n  Say "no".', 't is ""'),
            ('Let t be "a".\nIf t is not empty:\n  Say "no".', 't is not ""'),
            ('Let ns be a list of 1.\nIf ns is empty:\n  Say "no".', 'the number of items in ns is 0'),
            ('Let ns be a list of 1.\nIf ns is not empty:\n  Say "no".', 'the number of items in ns is more than 0'),
        ):
            with self.subTest(body=body):
                with self.assertRaises(EnglishError) as caught:
                    said(body)
                self.assertIn(form, caught.exception.message)

    def test_a_wrong_condition_in_a_loop_shows_its_own_mistake(self):
        for body in (
            'Let ps be all parcels.\nFor each p in ps whose colour is "red":\n  Say "no".',
            'Let ps be all parcels.\nFor each p in ps where its colour is "red":\n  Say "no".',
        ):
            with self.subTest(body=body):
                with self.assertRaisesRegex(EnglishError, 'A parcel has no "colour"'):
                    said(body)
        with self.assertRaisesRegex(EnglishError, "can't compare text with a plain number"):
            said('Let ps be all parcels.\nFor each p in ps where its status is 4:\n  Say "no".')

    def test_a_plural_without_all_says_to_write_all(self):
        with self.assertRaises(EnglishError) as caught:
            said("For each p in the parcels:\n  Say p's name.")
        self.assertIn('all parcels', (caught.exception.hint or ""))


if __name__ == "__main__":
    unittest.main()
