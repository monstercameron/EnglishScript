import unittest

from englishscript import EnglishError, compile_source


GUESTS = """A guest has a table (number).
A guest can be seated.
There is a guest called Ann whose table is 1.
There is a guest called Bo whose table is 2.
There is a guest called Cy whose table is 1.
Now Ann is seated.
Now Bo is seated.
"""
LOAVES = """A loaf (plural loaves) has a table (number).
There is a loaf called Rye whose table is 2.
"""
LOOP = """For each batch of {} grouped by table:
  Say "{{the batch's key}}: {{the number of items in the batch's items}}".
"""


def indented(text):
    return "".join("  " + line for line in text.splitlines(keepends=True))


class GroupSourceTests(unittest.TestCase):
    def said(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(words, caught.exception.message)

    def test_a_name_for_a_chosen_list(self):
        for making, name, expected in (
            ("Let here be all seated guests.\n", "here", ["1: 1", "2: 1"]),
            ("Let folk be all guests whose table is 1.\n", "folk", ["1: 2"]),
            ("Let folk be all guests.\nLet near be folk where its table is 1.\n", "near", ["1: 2"]),
            ("Let folk be all seated guests.\nLet same be folk.\n", "same", ["1: 1", "2: 1"]),
            ("Let folk be all seated guests.\n", "the folk", ["1: 1", "2: 1"]),
        ):
            with self.subTest(making):
                self.assertEqual(self.said(GUESTS + making + LOOP.format(name)), expected)

    def test_a_list_that_a_property_holds(self):
        party = ("A party has a size (number) and some members (list of {}guests).\n"
                 "There is a party called Gala whose size is 1.\nAdd Ann to Gala's members.\n")
        for limit in ("", "at most 3 distinct "):
            with self.subTest(limit):
                self.assertEqual(self.said(GUESTS + party.format(limit) + LOOP.format("Gala's members")), ["1: 1"])

    def test_a_stated_plural(self):
        self.assertEqual(self.said(LOAVES + LOOP.format("all loaves")), ["2: 1"])
        self.assertEqual(self.said(LOAVES + "Let old be all loaves whose table is 2.\n" + LOOP.format("old")), ["2: 1"])

    def test_one_name_holding_different_things_in_two_verbs(self):
        source = (GUESTS + LOAVES
                  + "To seat everyone:\n  Let these be all guests whose table is 1.\n"
                  + indented(LOOP.format("these"))
                  + "To bake everything:\n  Let these be all loaves whose table is 2.\n"
                  + indented(LOOP.format("these").replace("batch", "tray"))
                  + "Seat everyone.\nBake everything.\n")
        self.assertEqual(self.said(source), ["1: 2", "2: 1"])

    def test_the_first_kind_named_is_the_one_grouped(self):
        source = GUESTS + LOAVES + "Let folk be all guests whose table is at least the number of loaves.\n"
        self.assertEqual(self.said(source + LOOP.format("folk")), ["1: 2", "2: 1"])

    def test_kinds_described_in_other_forms(self):
        ann = 'There is a guest called Ann whose tag is "a" and whose table is 1.\n'
        for kind in ("A guest has:\n  A tag (text).\n  A table (number).\n",
                     "A guest has a tag (text).\nA guest also has a table (number).\n"):
            with self.subTest(kind):
                self.assertEqual(self.said(kind + ann + LOOP.format("all guests")), ["1: 1"])
                self.refused(kind.replace("A table", "A private table").replace("a table", "a private table")
                             + ann + LOOP.format("all guests"), "private property")
        star = "A star is a kind of guest.\nThere is a star called Di whose table is 5.\n"
        self.assertEqual(self.said(GUESTS + star + LOOP.format("all stars")), ["5: 1"])
        self.refused((GUESTS + star).replace("a table", "a private table") + LOOP.format("all stars"),
                     "private property")

    def test_a_private_choice_of_things_stays_private(self):
        source = ("A guest has a table (number) and a private debt (number).\n"
                  "There is a guest called Ann whose table is 1 and whose debt is 3.\n"
                  "Let owing be all guests whose debt is 3.\n")
        self.refused(source + LOOP.format("owing"), "private")

    def test_a_name_that_holds_no_things_is_refused(self):
        self.refused(GUESTS + "Let folk be 3.\n" + LOOP.format("folk"), "I can't tell what kind of thing")


if __name__ == "__main__":
    unittest.main()
