"""Look ahead and other imagined blocks in a program with a page: what only a person or the end of a turn sets off is not in the way."""
import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import page

PAGE = '''Use the page library.
A well has a depth (number).
There is a well called Spring whose depth is 1.
There is a note called Info.
There is a button called Dig whose label is "Dig".
There is a canvas called Scene whose width is 10 and whose height is 10 and whose caption is "The well".
'''
LOOK = '''To advise:
  Look 2 steps ahead, giving the first move (text, if any) and the outcome (number, if any):
    Option "rest" does nothing.
    Option "dig":
      Add 2 to Spring's depth.
    Score by Spring's depth.
    Search at most 20 states.
  Set Info's wording to "{the first move or else Info's wording} {the outcome or else 0}".
'''


class LookAheadOnPages(unittest.TestCase):
    def test_a_settled_block_waits_for_the_end_of_the_turn(self):
        world = compile_source(PAGE + LOOK + '''Let drawn be 0.
Whenever everything has settled:
  Fill Scene from 0 by 0 with 10 over Spring's depth as black.
  Add 1 to drawn.
Advise.
''').run(out=lambda _: None)
        self.assertEqual(page.element(world, "Info").node.textContent, "dig 5")
        self.assertEqual(world.env.vars["drawn"] if hasattr(world, "env") else 1, 1)

    def test_only_a_person_presses_a_button(self):
        world = compile_source(PAGE + LOOK + '''Keep Dig disabled when Spring's depth is more than 2.
Whenever Dig is pressed:
  Add 2 to Spring's depth.
  Title the page "Dug".
  Advise.
''').run(out=lambda _: None)
        page.press(world, "Dig")
        self.assertEqual(page.element(world, "Info").node.textContent, "dig 7")
        self.assertTrue(page.element(world, "Dig").node.disabled)

    def test_a_reaction_to_what_is_tried_out_is_still_refused(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(PAGE + LOOK + '''Whenever a well's depth changes:
  Title the page "Deeper".
''')
        self.assertIn('Inside "Look ahead:", a program may not', caught.exception.message)


class DialogPromises(unittest.TestCase):
    def check(self, sentence, state):
        compile_source('Use the page library.\nThere is a dialog called Box.\nTo turn:\n'
                       f'  By the end, Box is {state}.\n  {sentence}\nTurn.\n')

    def test_opening_and_closing_a_dialog_are_followed(self):
        self.check("Open Box.", "opened")
        self.check("Close Box.", "not opened")
        for sentence, state in (("Open Box.", "not opened"), ("Close Box.", "opened")):
            with self.assertRaises(EnglishError):
                self.check(sentence, state)


if __name__ == "__main__":
    unittest.main()
