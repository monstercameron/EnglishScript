import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.web_targets import build_static_site


class UnnamedMarkupTests(unittest.TestCase):
    def test_public_markup_creates_ordinary_parented_page_elements(self):
        source = '''Use the page library.
There is a panel called Top Nav Inner.
Inside Top Nav Inner:
  A link to "#/playground" saying "The playground".
  A heading saying "Shopping Cart".
  A paragraph saying "Free shipping on orders over $50.".
  A note saying "Updated today.".
  A prose saying "A longer introduction.".
  A badge saying "New".
  A quote saying "A short quotation.".
  A divider.
  A picture from "/cart.png" captioned "A shopping cart".
  A button labeled "Checkout".
'''
        program = compile_source(source)
        world = program.run(lambda *_: None, testing=True)
        parent = world.named["top nav inner"]
        expected = {
            "link": {"target": "#/playground", "wording": "The playground"},
            "heading": {"wording": "Shopping Cart"},
            "paragraph": {"wording": "Free shipping on orders over $50."},
            "note": {"wording": "Updated today."},
            "prose": {"wording": "A longer introduction."},
            "badge": {"wording": "New"},
            "quote": {"wording": "A short quotation."},
            "picture": {"source": "/cart.png", "caption": "A shopping cart"},
            "button": {"label": "Checkout"},
        }
        for kind, fields in expected.items():
            child = world.things[kind][0]
            self.assertIs(child.fields["panel"], parent)
            for name, value in fields.items():
                self.assertEqual(child.fields[name], value)
        divider = world.things["divider"][0]
        self.assertIs(divider.fields["panel"], parent)
        self.assertEqual(set(program.compiler.names), {"top nav inner"})

    def test_quoted_literal_is_preserved(self):
        source = '''Use the page library.
There is a panel called Content.
Inside Content:
  A paragraph saying "She said ""go."" and left.".
'''
        world = compile_source(source).run(lambda *_: None, testing=True)
        self.assertEqual(world.things["paragraph"][0].fields["wording"], 'She said "go." and left.')

    def test_static_target_keeps_semantics_and_accessible_names(self):
        source = '''Use the page library.
There is a panel called Top Nav Inner.
Inside Top Nav Inner:
  A link to "#/playground" saying "The playground".
  A heading saying "Shopping Cart".
  A paragraph saying "<script>ordinary text</script>".
  A picture from "/cart.png" captioned "A shopping cart".
  A button labeled "Checkout".
'''
        html = build_static_site(source).files["index.html"].decode("utf-8")
        self.assertIn('<a class="es-link"', html)
        self.assertIn('href="#/playground">The playground</a>', html)
        self.assertIn("<h1 class=\"es-heading\"", html)
        self.assertIn('alt="A shopping cart"', html)
        self.assertIn('<button class="es-button"', html)
        self.assertIn("&lt;script&gt;ordinary text&lt;/script&gt;", html)

    def test_markup_requires_a_concrete_inside_holder(self):
        source = '''Use the page library.
A paragraph saying "Outside".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_invalid_parenting_uses_ordinary_page_kind_rules(self):
        source = '''Use the page library.
There is a paragraph called Copy Area.
Inside Copy Area:
  A heading saying "Nested".
'''
        with self.assertRaisesRegex(EnglishError, "has no property for a paragraph") as caught:
            compile_source(source)
        self.assertEqual(caught.exception.line.number, 4)
        self.assertEqual(caught.exception.line.text.strip(), 'A heading saying "Nested".')

    def test_page_markup_is_not_allowed_inside_component_definition(self):
        source = '''Use the page library.
A card has a title (text).
Inside each card:
  A paragraph saying "Title".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_kind_definitions_are_not_captured_as_markup(self):
        source = '''Use the page library.
There is a panel called Content.
Inside Content:
  A paragraph has a summary (text).
'''
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
