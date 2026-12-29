"""A page that runs the interpreter says why the last thing somebody did failed, until the next thing works."""

import unittest

from englishscript import compile_source
from englishscript.libraries import page

SOURCE = '''Use the page library.
A dragon has a hoard (number).
A dragon's hoard is never less than 0.
There is a dragon called Smaug whose hoard is 5.
There is a button called Go whose label is "Go".
There is a button called Mend whose label is "Mend".
Whenever Go is pressed:
  Subtract 8 from Smaug's hoard.
Whenever Mend is pressed:
  Subtract 1 from Smaug's hoard.
'''


class PageAlert(unittest.TestCase):
    def test_a_failed_press_is_told_until_one_works(self):
        world = compile_source(SOURCE).run(out=lambda *_: None)
        backend = page._state(world)["backend"]
        told = []
        for name in ("Go", "Go", "Mend"):
            page.press(world, name)
            told.append(backend.told and (backend.told.textContent, backend.told.attributes["role"]))
        broken = ('That would break a rule: "A dragon\'s hoard is never less than 0."', "alert")
        self.assertEqual(told, [broken, broken, None])
        self.assertEqual(world.named["smaug"].fields["hoard"], 4)


if __name__ == "__main__":
    unittest.main()
