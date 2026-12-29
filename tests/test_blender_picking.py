import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

WARDS = """A ward has a floor (number).
A patient has a ward (ward), a score (number) and a wait (number, if any).
A patient can be seen.
A patient is waiting when the patient is not seen.
There is a ward called East whose floor is 1.
There is a ward called West whose floor is 2.
There is a patient called Ada whose ward is East and whose score is 3.
There is a patient called Bo whose ward is West and whose score is 7 and whose wait is 4.
There is a patient called Cy whose ward is East and whose score is 7 and whose wait is 9.
"""


class PickingTests(unittest.TestCase):
    def says(self, source, *lines):
        said = []
        compile_source(WARDS + source, name="t.english").run(out=said.append)
        self.assertEqual(said, list(lines))

    def refused(self, source, part):
        with self.assertRaises(EnglishError) as caught:
            compile_source(WARDS + source, name="t.english")
        self.assertIn(part, str(caught.exception))

    def test_largest_and_smallest_with_ties_going_to_the_first_made(self):
        self.says("Say the patient with the largest score or else Ada.\n"
                  "Say the patient with the smallest score or else Cy.\n", "Bo", "Ada")

    def test_an_empty_group_gives_nothing(self):
        self.says("Now Ada is seen.\nNow Bo is seen.\nNow Cy is seen.\n"
                  "If the waiting patient with the largest score is nothing:\n  Say \"none\".\n", "none")

    def test_a_verb_an_owner_and_an_adjective_together(self):
        self.says("To call someone from a ward (ward):\n"
                  "  Let next be the waiting patient of the ward with the largest score.\n"
                  "  If next is not nothing:\n    Say \"See {next}.\".\n    Now next is seen.\n"
                  "  Otherwise, if the ward's floor is 1:\n    Say \"Nobody downstairs.\".\n"
                  "Call someone from East.\nCall someone from East.\nCall someone from East.\n",
                  "See Cy.", "See Ada.", "Nobody downstairs.")

    def test_things_without_the_property_are_passed_over(self):
        self.says("Say the patient with the smallest wait or else Ada.\n", "Bo")

    def test_a_whose_part_before_the_pick_and_a_property_of_the_pick(self):
        self.says("Say the score of the patient whose score is less than 5 with the largest score or else 0.\n", "3")

    def test_the_adjective_group_is_all_of_them(self):
        self.says("Now Cy is seen.\nSay the number of the waiting patients.\n"
                  "For each patient in the waiting patients in reverse order of score:\n  Say the patient.\n",
                  "2", "Bo", "Ada")

    def test_in_a_reaction(self):
        self.says("Whenever a patient becomes seen:\n"
                  "  Say \"next {the waiting patient with the largest score or else Ada}\".\nNow Cy is seen.\n",
                  "next Bo")

    def test_a_pick_may_be_nothing_where_a_thing_is_needed(self):
        self.refused("To greet a patient:\n  Say the patient.\nGreet the patient with the largest score.\n",
                     "may be nothing")

    def test_which_ones_goes_before_with(self):
        self.refused("Say the patient with the smallest wait of East or else Ada.\n", 'before "with"')

    def test_only_sizes_are_compared(self):
        self.refused("Say the patient with the largest name or else Ada.\n", "There is no largest or smallest")

    def test_a_pick_proves_nothing_it_should_not(self):
        self.refused("To drain:\n  Let top be the patient with the largest score or else Ada.\n"
                     "  Subtract 9 from top's score.\nDrain.\nIn every case, Bo's score is at least 0.\n",
                     "in every case")


if __name__ == "__main__":
    unittest.main()
