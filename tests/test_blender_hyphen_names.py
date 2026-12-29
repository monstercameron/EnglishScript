import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

GUESTS = """A guest has a room (number) and a late fee (money).
A guest can be checked_in.
The rates give a price (money) for a room (number):
  1 gives $5.
  2 gives $8.
"""


class HyphenNameTests(unittest.TestCase):
    def refused(self, source, spelling):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source, name="t.english")
        error = caught.exception
        self.assertEqual(error.message, f'A name can\'t have a hyphen in it. Write "{spelling}".')
        return error

    def written_as_suggested(self, source, spelling):
        error = self.refused(source, spelling)
        lines = source.splitlines()
        lines[error.line.number - 1] = error.fix_text
        compile_source("\n".join(lines) + "\n", name="t.english")

    def test_a_name_made_by_let_with_a_kind_and_a_table(self):
        self.written_as_suggested(GUESTS + "Let first-price be the rates for 1.\n", "first price")

    def test_a_property_of_a_kind(self):
        self.written_as_suggested("A guest has a first-visit (number).\n", "first visit")

    def test_a_role_of_a_verb_that_changes_a_thing(self):
        source = GUESTS + "To greet a new-guest (guest):\n  Now the new_guest is checked_in.\n"
        self.written_as_suggested(source, "new_guest")

    def test_a_kind_and_a_set_of_choices(self):
        self.written_as_suggested("A guest-book has a page (number).\n", "guest book")
        self.refused("A mood is one of happy, half-asleep or cross.\n", "half asleep")

    def test_an_adjective_is_one_word(self):
        self.written_as_suggested(GUESTS + "A guest can be booked-in.\n", "booked_in")

    def test_an_adjective_asked_about(self):
        source = (GUESTS + "Let ada be a new guest whose room is 1 and whose late fee is $2.\n"
                  "If ada is checked-in:\n  Say \"in\".\n")
        self.written_as_suggested(source, "checked_in")

    def test_a_reserved_word_is_joined_with_an_underscore(self):
        self.written_as_suggested('Let guest-name be "Ada".\n', "guest_name")

    def test_taking_one_number_from_another_still_works(self):
        compile_source("Let x be 5.\nLet y be 2.\nSay x-y.\nSay x - y.\n", name="t.english")

    def test_a_hyphen_in_text_is_left_alone(self):
        compile_source('Say "a well-known guest".\n', name="t.english")


if __name__ == "__main__":
    unittest.main()
