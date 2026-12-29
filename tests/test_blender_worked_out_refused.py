"""What a built page or a native program would work out wrongly is refused by name."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native.c_program import emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.web_targets import build_web_app

GEMS = '''A gem has a cost (number).
A gem can be shiny.
A gem is dear when its cost is more than 5.
The worth of a gem is its cost * 2.
There is a shiny gem called Ace whose cost is 9.
There is a gem called Cat whose cost is 7.
'''
PAGE = "Use the page library.\n" + GEMS + '''There is a heading called Board whose wording is "".
There is a button called Go whose label is "Go".
Whenever Go is pressed:
  {press}
'''


def page(press):
    return build_web_app(PAGE.format(press=press))


def native(value):
    return emit_c_program(compile_source(GEMS + f'Say "{{{value}}}".\n'))


class WorkedOutOnAPage(unittest.TestCase):
    def refused(self, words, press):
        with self.assertRaises(EnglishError) as caught:
            page(press)
        self.assertIn(words, caught.exception.message)
        self.assertIn("--build-hybrid", caught.exception.message)

    def test_an_adjective_told_by_a_when(self):
        self.refused('"dear"', "If Ace is dear:\n    Now Ace is not shiny.")
        self.refused('"dear"', "While Ace is dear:\n    Subtract 1 from Ace's cost.")

    def test_a_property_that_is_worked_out(self):
        self.refused('"worth"', 'Set Board\'s wording to "{the worth of Ace}".')

    def test_the_name_of_a_thing(self):
        self.refused("a thing's name", "Set Board's wording to Ace's name.")

    def test_the_typed_value_of_a_field(self):
        with self.assertRaisesRegex(EnglishError, '"value"'):
            build_web_app("""Use the page library.
There is a field called Count whose label is "Count", expecting a number.
There is a button called Go whose label is "Go".
Whenever Go is pressed:
  Let amount be Count's value or else 0.
  Set Go's label to "{amount}".
""")

    def test_or_else_fail_is_built(self):
        self.assertIn('if (_v == void 0) throw new EsFailure("failure", w.fmt("no hint", ', build_web_app("""Use the page library.
There is a field called Count whose label is "Count".
There is a button called Go whose label is "Go".
Whenever Go is pressed:
  Let words be Count's hint or else fail because "no hint".
  Set Go's label to words.
""").files["app.js"].decode("utf-8"))

    def test_what_a_thing_holds_still_builds(self):
        self.assertIn("app.js", page("If Ace is shiny:\n    Set Board's wording to \"{Ace's cost} {Ace}\".").files)


class PartOfAKindInANativeBuild(unittest.TestCase):
    def test_a_described_group_is_refused(self):
        for group in ("all shiny gems", "all dear gems", "all gems whose cost is more than 8", "all gems except Ace"):
            with self.subTest(group), self.assertRaisesRegex(UnsupportedSemanticsError, "only some of a kind"):
                native(f"the total of one's cost for each one in {group}")

    def test_the_whole_kind_still_builds(self):
        self.assertTrue(native("the total of one's cost for each one in all gems"))


if __name__ == "__main__":
    unittest.main()
