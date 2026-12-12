import unittest

from englishscript import compile_source
from englishscript.libraries import page


class RuntimeContrastTests(unittest.TestCase):
    def test_runtime_inline_color_change_is_checked_after_sync(self):
        world = compile_source('''
Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#000000".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Plain has:
  Background is surface.
  Text color is ink.
There is a button called Save whose label is "Save" and whose look is "Plain".
''').run(out=lambda *_: None)
        button = page.element(world, "Save")
        page.sync(world)
        self.assertFalse(any("contrast" in problem.lower() for problem in page._state(world)["problems"]))
        page.apply_style(world, button.thing, [("color", "#FFFFFF"), ("background-color", "#8EC5A4")])
        page.sync(world)
        problems = page._state(world)["problems"]
        self.assertTrue(any("1.97:1" in problem and "inline" in problem for problem in problems))

    def test_runtime_palette_change_rechecks_registered_looks(self):
        world = compile_source('''
Use the page library.
A palette called Paper has:
  Surface is "#FFFFFF".
  Ink is "#000000".
A palette called Daybook has:
  Surface is "#8EC5A4".
  Ink is "#FFFFFF".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Plain has:
  Background is surface.
  Text color is ink.
''').run(out=lambda *_: None)
        page.use_palette(world, "daybook")
        page.sync(world)
        problems = page._state(world)["problems"]
        self.assertTrue(any("1.97:1" in problem and "Plain" in problem for problem in problems))


if __name__ == "__main__":
    unittest.main()
