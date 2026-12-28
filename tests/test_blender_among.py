import unittest

from englishscript import EnglishError, compile_source

GOBLINS = (
    "A goblin has a loot (number).\n"
    "There is a goblin called Nib whose loot is 3.\n"
    "There is a goblin called Pock whose loot is 1.\n"
    "There is a goblin called Grub whose loot is 2.\n"
    "Let pals be a list of Nib and Pock.\n"
)


def said(source):
    out = []
    compile_source(GOBLINS + source).run(out=out.append)
    return out


class AmongTests(unittest.TestCase):
    def refused(self, source, message, hint=""):
        with self.assertRaises(EnglishError) as caught:
            compile_source(GOBLINS + source)
        self.assertIn(message, caught.exception.message)
        self.assertIn(hint, caught.exception.hint or "")

    def test_values_written_in_the_heading_are_gone_through_in_turn(self):
        for source, told in (
                ("For each goblin among Nib and Pock, say the goblin.\n", ["Nib", "Pock"]),
                ("For each goblin among Nib, Pock and Grub:\n  Say the goblin.\n", ["Nib", "Pock", "Grub"]),
                ("For each size among 3, 5 and 8, say the size.\n", ["3", "5", "8"]),
                ('For each goblin at place among Nib and Pock, say "{place} {goblin}".\n', ["1 Nib", "2 Pock"]),
                ("For each size among 3, 8 and 5 in reverse order:\n  Say the size.\n", ["8", "5", "3"]),
                ("For each goblin among Nib, Pock and Grub in order of loot:\n  Say the goblin.\n",
                 ["Pock", "Grub", "Nib"]),
                ("For each goblin among Nib and Pock at the same time:\n  Say the goblin.\n", ["Nib", "Pock"])):
            with self.subTest(source=source):
                self.assertEqual(said(source), told)

    def test_the_old_heading_shows_the_new_one(self):
        self.refused("For each goblin in a list of Nib and Pock, say it.\n", '"in" goes through a list that is held',
                     "For each goblin among Nib and Pock:")
        self.refused("For each size in (a list of 3 and 5) in reverse order:\n  Say the size.\n",
                     '"in" goes through a list that is held', "For each size among 3 and 5 in reverse order:")

    def test_among_takes_the_values_themselves(self):
        self.refused("For each goblin among pals, say the goblin.\n", "pals already holds them",
                     "For each goblin in pals:")
        self.refused("For each goblin among goblins, say the goblin.\n", 'A group is gone through with "in"')
        self.refused("For each goblin among Nib and Pock where the goblin's loot is 1:\n  Say the goblin.\n",
                     '"where" can\'t follow them')

    def test_adding_each_of_a_list_still_works(self):
        self.assertEqual(said("Add each of (a list of Grub) to pals.\nSay the number of items in pals.\n"), ["3"])

    def test_a_search_goes_through_them_too(self):
        self.assertEqual(said(
            "Find a total (whole number between 0 and 20) where:\n"
            "  For each size among 3, 5 and 8:\n"
            "    The total is more than the size.\n"
            "  The total is less than 10.\n"
            "Say the total.\n"), ["9"])


if __name__ == "__main__":
    unittest.main()
