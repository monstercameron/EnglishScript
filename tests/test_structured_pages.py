import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import page

APP = """# A note about the program.

Use structured English.
Use the page library.
A palette called Chart has:
  Surface is "#efe7d3".
  Ink is "#182634".
Use the palette Chart.
A look called Bar has:
  Row.
A ship has:
  a draught (number).
  a title (text).
There is a ship called Gull whose draught is 4 and whose title is "Gull".
There is a panel called Side, dressed as Bar.
There is a note called Info, dressed as Bar.
Keep Info's wording as Gull's title.
"""


class StructuredPageTests(unittest.TestCase):
    def test_a_message_names_another_line_as_it_is_numbered_in_the_file(self):
        source = APP + """To unload a ship:
  This verb works only when the ship's draught is at least 1.
  Subtract 1 from the ship's draught.
For each ship:
  Unload the ship.
"""
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        written = source.splitlines().index("For each ship:") + 1
        self.assertIn(f"the loop on line {written} has no", caught.exception.message)

    def test_looks_and_grouped_descriptions_go_together_below_a_note(self):
        world = compile_source(APP).run(out=lambda *_: None)
        self.assertEqual(page.element(world, "Info").node.textContent, "Gull")
        self.assertIn("--es-token-surface: #efe7d3", page.generated_css(world))

    def test_a_repeated_or_annotated_sentence_keeps_its_line(self):
        for source, line in (
            ("Use structured English.\nSay 1.\nSay nope.\nSay nope.\n", 3),
            ("# note\n\nUse structured English.\nSay 1.  # one\nSay 1.\nSay nope.  # two\nSay nope.\n", 6),
        ):
            with self.subTest(source), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertIn(f"line {line})", caught.exception.render())


class ArticleTests(unittest.TestCase):
    def test_messages_go_by_the_sound_of_a_word(self):
        for kind, expected in (("hour", "an hour"), ("user", "a user"), ("ox", "an ox"), ("unit price", "a unit price")):
            with self.subTest(kind), self.assertRaises(EnglishError) as caught:
                compile_source(f"A {kind} has a size (number).\nThere is a {kind} called Zed.\n")
            self.assertIn(expected, caught.exception.render().lower())


if __name__ == "__main__":
    unittest.main()
