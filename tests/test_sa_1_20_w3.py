import unittest

from englishscript import compile_source, lint
from englishscript._accessibility import check_contrast, check_structure, contrast_ratio
from englishscript.lexer import EnglishError
from englishscript.libraries import page


def checked_page(source):
    world = compile_source(source).run(out=lambda *_: None)
    state = page._state(world)
    return state.get("looks", {}), state.get("palettes", {})


class W3AccessibilityTests(unittest.TestCase):
    def test_wcag_21_boundary_and_alpha(self):
        self.assertAlmostEqual(contrast_ratio("#000000", "#ffffff"), 21.0)
        self.assertAlmostEqual(contrast_ratio("#ffffff", "#8ec5a4"), 1.97, places=2)
        self.assertAlmostEqual(contrast_ratio("#00000080", "#ffffff"), 4.00, places=2)
        self.assertIsNone(contrast_ratio("current", "#ffffff"))

    def test_static_color_modifiers_are_resolved_before_contrast(self):
        look = {
            "base": [
                ("background", {"kind": "hex", "value": "#ffffff"}),
                ("color", {
                    "kind": "mod",
                    "base": {"kind": "hex", "value": "#000000"},
                    "op": "lightened",
                    "percent": 50,
                }),
            ],
            "states": {},
            "dark": [],
        }
        failures = check_contrast({"Soft Gray": look}, {"light": {}, "dark": {}}, "AA")
        self.assertTrue(failures)
        self.assertAlmostEqual(failures[0].ratio, 3.98, places=2)

    def test_dynamic_colors_remain_an_empirical_warning(self):
        source = '''
Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#000000".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Current Ink has:
  Background is surface.
  Text color is current.
'''
        compile_source(source)
        problems = lint(source)
        dynamic = [p for p in problems if p.category == "accessibility" and "dynamic color" in p.message]
        self.assertTrue(dynamic)

    def test_public_spec_palette_passes_in_both_modes(self):
        source = '''
Use the page library.
A palette called Paper has:
  Surface is "#F7F5EF".
  Ink is "#292D28".
  Accent is "#477A62".
  Accent Ink is "#FFFFFF".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Accent is "#8EC5A4".
    Accent Ink is "#132119".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Primary Button has:
  Background is accent.
  Text color is accent ink.
'''
        looks, palettes = checked_page(source.replace("Every look meets WCAG AA contrast.\n", ""))
        failures = check_contrast(looks, palettes["paper"], "AA")
        self.assertEqual(failures, [])
        compile_source(source)

    def test_public_issue_dark_mode_failure_is_found(self):
        source = '''
Use the page library.
A palette called Daybook has:
  Surface is "#FFFFFF".
  Accent is "#477A62".
  Accent Ink is "#FFFFFF".
  In dark mode:
    Surface is "#181C19".
    Accent is "#8EC5A4".
    Accent Ink is "#FFFFFF".
Use the palette Daybook.
Every look meets WCAG AA contrast.
A look called Theme Button has:
  Background is accent.
  Text color is accent ink.
'''
        looks, palettes = checked_page(source.replace("Every look meets WCAG AA contrast.\n", ""))
        failures = check_contrast(looks, palettes["daybook"], "AA")
        dark = [finding for finding in failures if finding.mode == "dark" and finding.state == "base"]
        self.assertTrue(dark)
        self.assertAlmostEqual(dark[0].ratio, 1.97, places=2)
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("contrast", caught.exception.message.lower())
        self.assertIn("dark mode", caught.exception.message.lower())
        self.assertIn("1.97:1", caught.exception.message)
        problems = lint(source)
        self.assertTrue(any(p.kind == "warning" and p.category == "accessibility" for p in problems))

    def test_structural_checks_are_presence_and_order_only(self):
        findings = check_structure([
            {"kind": "heading", "name": "Start", "level": 1},
            {"kind": "field", "name": "Search", "label": " "},
            {"kind": "picture", "name": "Banner"},
            {"kind": "heading", "name": "Details", "level": 4},
        ], require_labels=True, require_picture_alt=True)
        self.assertEqual(len(findings), 3)
        self.assertIn("no label", findings[0].message)
        self.assertIn("caption", findings[1].message)
        self.assertIn("skips", findings[2].message)

    def test_dialog_opened_from_keeps_the_button_identity(self):
        world = compile_source('''
Use the page library.
There is a button called Launch whose label is "Open help".
There is a dialog called Help opened from Launch.
Whenever Launch becomes pressed:
  Open Help.
''').run(out=lambda *_: None)
        opener = page.element(world, "Launch")
        self.assertIs(page.element(world, "Help").thing.fields["opener"], opener.thing)
        page.press(world, "Launch")
        self.assertTrue(page.element(world, "Help").node.open)
        page.close_dialog(world, "Help")
        self.assertIs(opener.node.paper_doc.activeElement, opener.node)

    def test_control_labels_are_separate_from_hints_and_decorative_images_are_hidden(self):
        world = compile_source('''
Use the page library.
There is a field called Book Finder whose label is "Search books" and whose hint is "Title or author".
There is an editor called Draft Editor whose label is "Notes" and whose hint is "Write a note".
There is a menu called Category whose label is "Category" and whose hint is "Choose one".
There is a decorative picture called Mark whose source is "/mark.png".
''').run(out=lambda *_: None)
        search = page.element(world, "Book Finder").node
        self.assertEqual(search.attributes.get("aria-label"), "Search books")
        self.assertEqual(search.attributes.get("placeholder"), "Title or author")
        notes = page.element(world, "Draft Editor").node
        self.assertEqual(notes.attributes.get("aria-label"), "Notes")
        self.assertEqual(notes.attributes.get("placeholder"), "Write a note")
        menu = page.element(world, "Category").node
        self.assertEqual(menu.attributes.get("aria-label"), "Category")
        self.assertEqual(page.element(world, "Mark").node.attributes.get("alt"), "")
        self.assertEqual(page.element(world, "Mark").node.attributes.get("aria-hidden"), "true")

    def test_declared_structural_requirements_fail_on_missing_names(self):
        with self.assertRaises(EnglishError) as field_error:
            compile_source('''
Use the page library.
Every field has a label.
There is a field called Customer Reference whose hint is "Optional".
''')
        self.assertIn("label", field_error.exception.message.lower())
        with self.assertRaises(EnglishError) as image_error:
            compile_source('''
Use the page library.
Every picture is captioned or decorative.
There is a picture called Banner whose source is "/banner.png".
''')
        self.assertIn("caption", image_error.exception.message.lower())
        compile_source('''
Use the page library.
Every picture is captioned or decorative.
There is a picture called Wordless Mark whose source is "/mark.png".
Now Wordless Mark is decorative.
''')

    def test_heading_level_skips_are_reported_by_lint(self):
        problems = lint('''
Use the page library.
There is a heading called Opening whose level is 1.
There is a heading called Details whose level is 4.
''')
        self.assertTrue(any(p.category == "accessibility" and "skips" in p.message for p in problems))


if __name__ == "__main__":
    unittest.main()
