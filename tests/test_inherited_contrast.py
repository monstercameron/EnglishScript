import unittest

from englishscript import compile_source, lint
from englishscript._accessibility import (
    check_contrast,
    check_inherited_contrast,
    contrast_ratio,
    resolve_element_colors,
)
from englishscript.libraries import page


class InheritedContrastTests(unittest.TestCase):
    def only_warned(self, source):
        compile_source(source)
        warnings = [p for p in lint(source) if p.category == "accessibility"]
        self.assertTrue(warnings)
        return "\n".join(p.message for p in warnings)

    def test_exact_wcag_21_linearization_and_css_color_forms(self):
        def expected_wcag21(r, g, b):
            channels = [c / 255.0 for c in (r, g, b)]
            lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

        lum_a = expected_wcag21(10, 10, 10)
        lum_white = expected_wcag21(255, 255, 255)
        self.assertAlmostEqual(
            contrast_ratio("#0a0a0a", "#ffffff"),
            (lum_white + 0.05) / (lum_a + 0.05),
            places=10,
        )
        self.assertAlmostEqual(contrast_ratio("rgb(0, 0, 0)", "rgb(255, 255, 255)"), 21.0, places=6)
        self.assertAlmostEqual(contrast_ratio("rgba(0, 0, 0, 0.5)", "#ffffff"), 3.98, places=2)
        self.assertAlmostEqual(contrast_ratio("rgb(0 0 0 / 50%)", "rgb(255 255 255)"), 3.98, places=2)
        self.assertGreaterEqual(contrast_ratio("#767676", "#ffffff"), 4.5)
        self.assertLess(contrast_ratio("#777777", "#ffffff"), 4.5)

    def test_look_with_only_text_color_inherits_page_surface_in_both_modes(self):
        source = '''Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Faint is "#CCCCCC".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Faint is "#EDF2EC".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Faint Note has:
  Text color is faint.
'''
        message = self.only_warned(source)
        self.assertIn("inherited background", message.lower())
        self.assertIn("1.61:1", message)

    def test_look_with_only_background_inherits_page_ink_and_catches_dark_mode_bug(self):
        source = '''Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Banner is "#F5F2EC".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Banner is "#EEEEEE".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Banner Box has:
  Background is banner.
'''
        message = self.only_warned(source)
        self.assertIn("dark mode", message.lower())
        self.assertIn("inherited text color", message.lower())

    def test_dark_mode_surface_without_dark_ink_override_is_caught(self):
        source = '''Use the page library.
A palette called Half Dark has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  In dark mode:
    Surface is "#181C19".
Use the palette Half Dark.
Every look meets WCAG AA contrast.
A look called Plain Text has:
  Text size is 16 pixels.
'''
        message = self.only_warned(source)
        self.assertIn("dark mode", message.lower())
        self.assertIn("inherited", message.lower())

    def test_transparent_and_translucent_backgrounds_composite_over_inherited_surface(self):
        palette = {
            "light": {"surface": "#FFFFFF", "ink": "#1B1917"},
            "dark": {"surface": "#181C19", "ink": "#EDF2EC"},
        }
        looks = {
            "ghost": {
                "name": "Ghost",
                "base": [
                    ("background-color", "transparent"),
                    ("color", {"kind": "hex", "value": "#CCCCCC"}),
                ],
                "states": {},
                "dark": [],
            },
            "veil": {
                "name": "Veil",
                "base": [
                    ("background-color", "color-mix(in srgb, #000000 50%, transparent)"),
                    ("color", {"kind": "hex", "value": "#666666"}),
                ],
                "states": {},
                "dark": [],
            },
        }
        failures = check_contrast(looks, palette, "AA")
        ghost_light = [f for f in failures if f.subject == "Ghost" and f.mode == "light"]
        veil_light = [f for f in failures if f.subject == "Veil" and f.mode == "light"]
        self.assertTrue(ghost_light)
        self.assertAlmostEqual(ghost_light[0].ratio, 1.61, places=2)
        self.assertTrue(veil_light)
        self.assertAlmostEqual(veil_light[0].ratio, contrast_ratio("#666666", (0.5, 0.5, 0.5, 1.0)), places=6)

    def test_inherited_look_passes_when_valid_in_both_modes(self):
        source = '''Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Accent is "#1F5C35".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Accent is "#8EC5A4".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Accent Text has:
  Text color is accent.
'''
        compile_source(source)
        problems = [p for p in lint(source) if p.category == "accessibility"]
        self.assertEqual(problems, [])

    def test_runtime_palette_switch_catches_inherited_look_contrast_failure(self):
        world = compile_source('''Use the page library.
A palette called Good has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Accent is "#1F5C35".
A palette called Bad has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Accent is "#CCCCCC".
Use the palette Good.
Every look meets WCAG AA contrast.
A look called Accent Note has:
  Text color is accent.
There is a note called Greeting whose wording is "Hello" and whose look is "Accent Note".
''').run(out=lambda *_: None)
        page.sync(world)
        self.assertFalse(any("contrast" in p.lower() for p in page._state(world)["problems"]))
        page.use_palette(world, "bad")
        page.sync(world)
        problems = page._state(world)["problems"]
        self.assertTrue(any("Greeting" in p and "1.61:1" in p for p in problems))

    def test_light_text_on_a_dark_panel_is_accepted_and_on_the_page_is_warned_about(self):
        source = '''Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#1B1917".
  Night is "#101010".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Night Box has:
  Background is night.
  Text color is surface.
A look called Light Words has:
  Text color is surface.
There is a panel called Hero whose look is "Night Box".
There is a note called Inside whose wording is "Hello", whose look is "Light Words" and whose panel is Hero.
There is a note called Outside whose wording is "Hello" and whose look is "Light Words".
'''
        world = compile_source(source).run(out=lambda *_: None)
        page.sync(world)
        problems = [p for p in page._state(world)["problems"] if "contrast" in p.lower()]
        self.assertTrue(any("Outside" in p and "1.00:1" in p for p in problems))
        self.assertFalse(any("Inside" in p for p in problems))

    def test_tree_child_inherits_dark_parent_panel_background(self):
        palette = {
            "light": {"surface": "#FFFFFF", "ink": "#1B1917"},
            "dark": {"surface": "#181C19", "ink": "#EDF2EC"},
        }
        looks = {
            "dark card": {
                "name": "Dark Card",
                "base": [("background-color", "#181C19"), ("color", "#EDF2EC")],
                "states": {},
                "dark": [],
            },
            "slate label": {
                "name": "Slate Label",
                "base": [("color", "#2B302C")],
                "states": {},
                "dark": [],
            },
        }
        elements = [
            {"id": "card", "parent": None, "kind": "panel", "name": "Card", "look": "Dark Card"},
            {"id": "note", "parent": "card", "kind": "paragraph", "name": "Note", "look": "Slate Label"},
        ]
        resolved = resolve_element_colors(elements, looks, palette, mode="light")
        self.assertAlmostEqual(resolved["note"]["ratio"], contrast_ratio("#2B302C", "#181C19"), places=4)
        self.assertTrue(resolved["note"]["bg_inherited"])
        findings = check_inherited_contrast(elements, looks, palette, "AA", modes=("light",))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].subject, "Note")
        self.assertIn("inherited background", findings[0].message)

    def test_tree_child_inherits_parent_text_color_and_multilevel_backdrop(self):
        palette = {"light": {"surface": "#FFFFFF", "ink": "#1B1917"}, "dark": {}}
        looks = {
            "dark card": {
                "name": "Dark Card",
                "base": [("background-color", "#181C19"), ("color", "#EDF2EC")],
                "states": {},
                "dark": [],
            },
            "pale box": {
                "name": "Pale Box",
                "base": [("background-color", "#F5F5F5")],
                "states": {},
                "dark": [],
            },
        }
        elements = [
            {"id": "card", "parent": None, "kind": "panel", "name": "Card", "look": "Dark Card"},
            {"id": "wrap", "parent": "card", "kind": "panel", "name": "Wrap"},
            {"id": "inner", "parent": "wrap", "kind": "paragraph", "name": "Inner", "look": "Pale Box"},
            {"id": "ok", "parent": "wrap", "kind": "paragraph", "name": "Ok", "style": [("color", "currentColor")]},
        ]
        resolved = resolve_element_colors(elements, looks, palette, mode="light")
        self.assertAlmostEqual(resolved["ok"]["ratio"], contrast_ratio("#EDF2EC", "#181C19"), places=4)
        self.assertAlmostEqual(resolved["inner"]["ratio"], contrast_ratio("#EDF2EC", "#F5F5F5"), places=4)
        findings = check_inherited_contrast(elements, looks, palette, "AA", modes=("light",))
        self.assertEqual([f.subject for f in findings], ["Inner"])
        self.assertIn("inherited text color", findings[0].message)

    def test_tree_inherits_typography_for_wcag_large_text_threshold_and_translucent_overlays(self):
        palette = {"light": {"surface": "#FFFFFF", "ink": "#1B1917", "mid": "#767676"}, "dark": {}}
        looks = {
            "hero": {
                "name": "Hero",
                "base": [
                    ("font-size", "20px"),
                    ("font-weight", "700"),
                    ("background-color", "#101010"),
                    ("color", "#FFFFFF"),
                ],
                "states": {},
                "dark": [],
            },
            "muted": {
                "name": "Muted",
                "base": [("color", "#767676")],
                "states": {},
                "dark": [],
            },
        }
        elements = [
            {"id": "hero", "parent": None, "kind": "panel", "name": "Hero", "look": "Hero"},
            {"id": "sub", "parent": "hero", "kind": "paragraph", "name": "Sub", "look": "Muted"},
            {"id": "overlay", "parent": "hero", "kind": "panel", "name": "Overlay",
             "style": [("background-color", "rgba(255, 255, 255, 0.5)"), ("color", "var(--es-token-mid)")]},
            {"id": "hidden", "parent": "hero", "kind": "paragraph", "name": "Hidden", "hidden": True,
             "style": [("color", "#111111")]},
        ]
        resolved = resolve_element_colors(elements, looks, palette, mode="light")
        self.assertTrue(resolved["sub"]["large"])
        self.assertGreaterEqual(resolved["sub"]["ratio"], 3.0)
        self.assertLess(resolved["sub"]["ratio"], 4.5)
        findings = check_inherited_contrast(elements, looks, palette, "AA", modes=("light",))
        self.assertEqual([f.subject for f in findings], ["Overlay"])
        self.assertEqual(len(check_inherited_contrast(elements, looks, palette, "AAA", modes=("light",))), 2)


if __name__ == "__main__":
    unittest.main()
