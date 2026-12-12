import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import page
from englishscript.web_targets import build_static_site


SOURCE = '''Use the page library.
A look called Adaptive has:
  Fade in over 1 second.
  When its box is under 400 pixels:
    Padding is 8 pixels.
  When reduced motion is preferred:
    Scaled to 100%.
There is a panel called Shell.
Inside Shell:
  There is a paragraph called Message whose wording is "Ready", dressed as Adaptive.
'''


class ContainerQueryTests(unittest.TestCase):
    def test_static_and_live_styles_emit_container_and_preference_queries(self):
        artifact = build_static_site(SOURCE)
        static_css = artifact.files["style.css"].decode("utf-8")
        static_html = artifact.files["index.html"].decode("utf-8")
        self.assertIn('<section class="es-panel"', static_html)
        self.assertIn('class="es-paragraph look-adaptive"', static_html)
        self.assertIn("container-type: inline-size", static_css)
        self.assertIn("@container es-self-box (max-width: 400px)", static_css)
        self.assertIn(".look-adaptive { padding: 8px; }", static_css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", static_css)
        self.assertIn(".look-adaptive { transform: scale(1); }", static_css)

        world = compile_source(SOURCE).run(lambda *_: None)
        live_css = page.generated_css(world)
        self.assertIn("container-type: inline-size", live_css)
        self.assertIn("@container es-self-box (max-width: 400px)", live_css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", live_css)
        self.assertIn("transform: scale(1)", live_css)

    def test_viewport_queries_do_not_activate_container_layout(self):
        source = '''Use the page library.
A look called Narrow has:
  On a narrow screen:
    Full width.
'''
        css = build_static_site(source).files["style.css"].decode("utf-8")
        self.assertIn("@media (max-width: 760px)", css)
        self.assertNotIn("container-type: inline-size", css)

    def test_negative_container_width_is_rejected_at_source(self):
        source = '''Use the page library.
A look called Bad has:
  When its box is under -4 pixels:
    Padding is 8 pixels.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_container_query_requires_supported_width_syntax(self):
        source = '''Use the page library.
A look called Bad has:
  When its box is narrower than 400 pixels:
    Padding is 8 pixels.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_duplicate_properties_in_one_container_block_are_refused(self):
        source = '''Use the page library.
A look called Bad has:
  When its box is under 400 pixels:
    Padding is 8 pixels.
    Padding is 12 pixels.
'''
        with self.assertRaisesRegex(EnglishError, "sets \"padding\" more than once"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
