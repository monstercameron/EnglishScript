import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

PRE = "Let nums be a list of 1, 2, 3 and 2.\nLet gone be a list of 2 and 9.\n"
SHOW = "For each n in nums:\n  Say n.\n"


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class RemoveEachTests(unittest.TestCase):
    def test_each_item_is_removed_once(self):
        self.assertEqual(said(PRE + "Remove each of gone from nums.\n" + SHOW), ["1", "3", "2"])

    def test_a_list_can_be_emptied_of_its_own_items(self):
        self.assertEqual(said(PRE + "Remove each of nums from nums.\nSay the number of items in nums.\n"), ["0"])

    def test_one_value_is_removed_without_each(self):
        with self.assertRaisesRegex(EnglishError, 'not a list, so there is no "each of" it'):
            compile_source(PRE + "Remove each of 2 from nums.\n")

    def test_the_two_lists_hold_the_same_kind(self):
        with self.assertRaisesRegex(EnglishError, "Nums holds numbers, but words holds text"):
            compile_source(PRE + 'Let words be a list of "a".\nRemove each of words from nums.\n')


if __name__ == "__main__":
    unittest.main()
