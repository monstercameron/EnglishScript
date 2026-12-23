import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import page


def css(rules, extra=""):
    source = f"""Use the page library.
A look called Box has:
{rules}There is a panel called Shell, dressed as Box.
{extra}"""
    world = compile_source(source).run(out=lambda *_: None)
    return world, page.generated_css(world)


def body_rules(text):
    return [line.strip() for line in text.splitlines()
            if line.strip().startswith(".look-box.es-panel > .es-panel-body")]


class LayoutCombinationTests(unittest.TestCase):
    def test_a_stack_does_not_wrap_unless_asked(self):
        _, plain = css("  Stack with a gap of 8 pixels.\n")
        self.assertIn("flex-wrap: nowrap", body_rules(plain)[0])
        _, asked = css("  Stack with a gap of 8 pixels.\n  Wrapped.\n")
        self.assertIn("flex-wrap: wrap", body_rules(asked)[0])
        self.assertNotIn("nowrap", asked.split("@layer es-look")[-1])

    def test_a_stack_that_becomes_a_row_wraps_as_rows_do(self):
        _, text = css("  Stack.\n  On a wide screen:\n    Row.\n")
        base, wide = body_rules(text)
        self.assertIn("nowrap", base)
        self.assertIn("flex-wrap: revert-layer", wide)

    def test_arranging_again_forgets_how_a_stack_wrapped(self):
        world, _ = css("  Padding is 4 pixels.\n", "Arrange Shell as a stack.\n")
        styles = page.element(world, "Shell").parts["body"].styles
        self.assertEqual(styles.get("flex-wrap"), "nowrap")
        world, _ = css("  Padding is 4 pixels.\n", "Arrange Shell as a stack.\nArrange Shell as a row.\n")
        self.assertFalse(page.element(world, "Shell").parts["body"].styles.get("flex-wrap"))

    def test_a_growing_box_may_have_a_least_width_in_either_order(self):
        for rules in ("  Growing.\n  Width is at least 180 pixels.\n",
                      "  Width is at least 180 pixels.\n  Growing.\n"):
            _, text = css(rules)
            self.assertIn("min-width: 180px", text)
            self.assertIn("flex: 1 1 0%", text)
        _, alone = css("  Growing.\n")
        self.assertIn("min-width: 0", alone)

    def test_the_same_sentence_twice_is_still_refused(self):
        for rules in ("  Growing.\n  Growing.\n",
                      "  Width is at least 10 pixels.\n  Width is at least 20 pixels.\n"):
            with self.assertRaises(EnglishError):
                css(rules)


if __name__ == "__main__":
    unittest.main()
