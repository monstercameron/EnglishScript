import unittest

from englishscript import EnglishError, compile_source

START = '''A mood is one of calm, wild or sour.
A crate has a weight (number) and a temper (mood).
There is a crate called Birch whose weight is 3 and whose temper is wild.
'''


class NamesOfChoices(unittest.TestCase):
    def test_a_bare_choice_with_that_name_in_view_is_refused(self):
        for body in ("To check a calm (mood):\n  Say calm.\nCheck wild.\n",
                     "To check a crate:\n  Let calm (mood) be wild.\n  Say calm.\nCheck Birch.\n",
                     "Let feels be a list of wild and sour.\nFor each calm in feels:\n  Say calm.\n",
                     'To check a calm (number):\n  If Birch\'s temper is calm, say "calm".\nCheck 2.\n'):
            with self.subTest(body=body), self.assertRaises(EnglishError) as caught:
                compile_source(START + body)
            self.assertIn('"calm" can be read two ways here: the calm in view, and the choice calm.',
                          caught.exception.render())

    def test_the_name_in_view_is_read_with_the(self):
        said = []
        compile_source(START + "To check a calm (mood):\n  Say the calm.\nCheck wild.\nSay calm.\n").run(said.append)
        self.assertEqual(said, ["wild", "calm"])


if __name__ == "__main__":
    unittest.main()
