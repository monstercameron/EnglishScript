import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import compile_source
from englishscript.compiler import ChoiceSet, from_library, _MISMATCH
from englishscript.lexer import EnglishError
from englishscript.libraries import page
from tests.test_page import open_page


class PageRefinementTests(unittest.TestCase):
    def canvas(self):
        world, _ = open_page('Use the page library.\nThere is a canvas called Screen whose width is 8 and whose height is 6.\n')
        return world, page.element(world, 'Screen').thing

    def pixel(self, world, canvas, x, y):
        return page.value_pixel(world, canvas, x, y)

    def test_shades_through_english(self):
        for shade, number in [('white', 0), ('light gray', 1), ('dark gray', 2), ('black', 3),
                              ('0', 0), ('1', 1), ('2', 2), ('3', 3)]:
            with self.subTest(shade=shade):
                source = f'''Use the page library.
There is a canvas called Screen whose width is 4 and whose height is 4.
Let the vertices be a list of 0, 0, 1, 0, 0 and 1.
Fill Screen from 0 by 0 with 1 over 1 as {shade}.
Paint Screen at 1 by 0 with {shade}.
Trace Screen from 2 by 0 to 2 at 1 with {shade}.
Shade Screen at 0 by 2 with the vertices as {shade}.
Say the pixel of Screen at 0 by 0.
Say the pixel of Screen at 1 by 0.
Say the pixel of Screen at 2 by 0.
Say the pixel of Screen at 0 by 2.
'''
                _, lines = open_page(source)
                self.assertEqual(lines[:4], [str(number)] * 4)

    def test_invalid_shades(self):
        world, canvas = self.canvas()
        calls = [lambda n: page.verb_fill(world, canvas, 0, 0, 1, 1, n),
                 lambda n: page.verb_paint(world, canvas, 0, 0, n),
                 lambda n: page.verb_trace(world, canvas, 0, 0, 1, 1, n),
                 lambda n: page.verb_shade(world, canvas, 0, 0, [0, 0, 1, 0, 0, 1], n)]
        for call in calls:
            for invalid in [-1, 4, Fraction(3, 2), 'purple']:
                with self.subTest(invalid=invalid), self.assertRaises(EnglishError) as caught:
                    call(invalid)
                self.assertTrue(caught.exception.recoverable)

    def test_pen_and_absolute_pixel(self):
        source = '''Use the page library.
There is a canvas called Screen whose width is 8 and whose height is 6.
Let the vertices be a list of 0, 0, 1, 0, 0 and 1.
Move the pen to 2 by 1.
Fill Screen from 0 by 0 with 1 over 1 as black.
Paint Screen at 1 by 0 with black.
Trace Screen from 2 by 0 to 2 at 1 with black.
Shade Screen at 3 by 0 with the vertices as black.
Draw the row "#" on Screen at 5 by 0.
Move the pen to 0 by 0.
Paint Screen at 0 by 0 with dark gray.
'''
        world, _ = open_page(source)
        canvas = page.element(world, 'Screen').thing
        self.assertEqual([self.pixel(world, canvas, x, 1) for x in range(2, 8)], [3] * 6)
        self.assertEqual(self.pixel(world, canvas, 0, 0), 2)
        with self.assertRaises(EnglishError):
            page.verb_move_the_pen(world, Fraction(1, 2), 0)

    def test_rows_legend_transparency_clipping_and_error(self):
        world, canvas = self.canvas()
        page.verb_fill(world, canvas, 0, 0, 8, 6, 3)
        page.verb_move_the_pen(world, -2, 1)
        for text, expected in [('0wW1:lL', [0, 0, 0, 1, 1, 1, 1]),
                               ('2+dD3#bB', [2, 2, 2, 2, 3, 3, 3, 3])]:
            page.verb_draw_the_row(world, text, canvas, 2, 0)
            self.assertEqual([self.pixel(world, canvas, x, 1) for x in range(len(expected))], expected)
        page.verb_draw_the_row(world, '0 .·1', canvas, 0, 1)
        self.assertEqual([self.pixel(world, canvas, x, 2) for x in range(3)], [3, 3, 1])
        page.verb_draw_the_row(world, '000', canvas, 9, 1)
        page.verb_draw_the_row(world, '000', canvas, 0, -3)
        with self.assertRaises(EnglishError) as caught:
            page.verb_draw_the_row(world, '?', canvas, 0, 0)
        self.assertIn('?', str(caught.exception))
        self.assertTrue(caught.exception.recoverable)

    def test_library_choice_conversion(self):
        choices = {'colour': ChoiceSet('colour', 'colour', ['red', 'blue'], displays=['Red', 'BLUE'])}
        self.assertEqual(from_library('red', 'colour', choices), 'Red')
        self.assertEqual(from_library('BLUE', 'colour', choices), 'BLUE')
        self.assertEqual(from_library(['blue'], 'list of colour', choices), ('BLUE',))
        self.assertIs(from_library('green', 'colour', choices), _MISMATCH)
        with patch.object(page, 'SOURCE', page.SOURCE + '\nTo work out the default shade (shade) is done by the library.\n'), \
             patch.object(page, 'value_default_shade', lambda world: 'BLACK', create=True):
            _, lines = open_page('Use the page library.\nSay the default shade.\n')
        self.assertEqual(lines[0], 'black')
