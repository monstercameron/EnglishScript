import unittest

from englishscript import compile_source
from englishscript.libraries import page
from englishscript.web_targets import build_static_site, build_web_app


SOURCE = '''Use the page library.
A look called Adaptive has:
  Row with a gap of 16 pixels.
  When its box is under 400 pixels:
    Stack with a gap of 10 pixels.
A product card is a kind of panel.
There is a panel called Shelf.
There is a product card called Narrow Card whose title is "Narrow" and whose look is "Adaptive".
There is a product card called Wide Card whose title is "Wide" and whose look is "Adaptive".
Inside Shelf:
  There is a product card called Nested Card whose title is "Nested" and whose look is "Adaptive".
'''


class SelfContainerTests(unittest.TestCase):
    def test_panel_layout_queries_use_each_panel_as_its_own_container(self):
        program = compile_source(SOURCE)
        world = program.run(lambda *_: None)
        bindings = [page.element(world, name) for name in ("Narrow Card", "Wide Card", "Nested Card")]

        self.assertTrue(all(binding.container is None for binding in bindings))
        for binding in bindings:
            self.assertIn("es-container-adaptive", binding.node.className)
        css = page.generated_css(world)
        self.assertIn("@container es-self-box (max-width: 400px)", css)

    def test_static_markup_and_css_use_named_self_containers(self):
        artifact = build_static_site(SOURCE)
        html = artifact.files["index.html"].decode("utf-8")
        css = artifact.files["style.css"].decode("utf-8")

        self.assertIn('class="es-panel look-adaptive es-container-adaptive"', html)
        self.assertNotIn("es-self-container", html)
        self.assertIn("container-name: es-self-box", css)
        self.assertIn("@container es-self-box (max-width: 400px)", css)

    def test_web_runtime_recreates_scoped_containers(self):
        artifact = build_web_app(SOURCE)
        app = artifact.files["app.js"].decode("utf-8")

        self.assertIn('"containerLooks"', app)
        self.assertIn("this.domContainers = new Map()", app)
        self.assertIn("containerLooks: item.containerLooks || []", app)
        self.assertIn('"es-self-container " + classes.join(" ")', app)

    def test_outer_style_uses_a_reporting_wrapper_around_the_styled_element(self):
        source = '''Use the page library.
A look called Adaptive has:
  When its box is under 400 pixels:
    Padding is 8 pixels.
There is a panel called Shelf.
Inside Shelf:
  There is a paragraph called Message whose wording is "Ready", dressed as Adaptive.
'''
        world = compile_source(source).run(lambda *_: None)
        binding = page.element(world, "Message")
        self.assertIsNotNone(binding.container)
        self.assertIs(binding.container.children[0], binding.node)
        self.assertEqual(binding.container.parent, page.element(world, "Shelf").parts["body"])

        artifact = build_static_site(source)
        html = artifact.files["index.html"].decode("utf-8")
        self.assertIn('class="es-self-container es-container-adaptive"', html)

    def test_look_without_container_query_does_not_add_wrapper(self):
        source = '''Use the page library.
A look called Simple has:
  Padding is 8 pixels.
There is a panel called Shelf.
Inside Shelf:
  There is a paragraph called Message whose wording is "Ready", dressed as Simple.
'''
        world = compile_source(source).run(lambda *_: None)
        self.assertIsNone(page.element(world, "Message").container)

    def test_multiple_responsive_looks_share_the_same_reporting_container(self):
        source = '''Use the page library.
A look called Adaptive has:
  When its box is under 400 pixels:
    Padding is 8 pixels.
A look called Emphasized has:
  When its box is under 400 pixels:
    Background is "#eeeeee".
There is a panel called Shelf.
Inside Shelf:
  There is a paragraph called Message whose wording is "Ready", dressed as Adaptive.
Layer Emphasized onto Message.
'''
        world = compile_source(source).run(lambda *_: None)
        binding = page.element(world, "Message")
        self.assertIn("es-container-adaptive", binding.container.className)
        self.assertIn("es-container-emphasized", binding.container.className)
        css = page.generated_css(world)
        self.assertGreaterEqual(css.count("@container es-self-box (max-width: 400px)"), 2)
        self.assertIn(".look-adaptive { padding: 8px; }", css)
        self.assertIn(".look-emphasized { background-color: #eeeeee; }", css)

        artifact = build_static_site(source)
        html = artifact.files["index.html"].decode("utf-8")
        self.assertIn("es-self-container es-container-adaptive es-container-emphasized", html)


if __name__ == "__main__":
    unittest.main()
