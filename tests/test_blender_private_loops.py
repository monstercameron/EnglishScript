import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

HEAD = '''A pet has a private weight (number) and a private mood (number).
There is a pet called Rex whose weight is 9 and whose mood is 0.
'''
TAIL = '''If Rex's weight is more than 5:
  Act.
Write "done" to the file "o".
'''


class PrivateLoops(unittest.TestCase):
    def refused(self, verbs, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(HEAD + verbs + TAIL)
        self.assertIn(words, str(caught.exception))

    def test_a_verb_that_can_use_itself_is_refused_under_a_private_check(self):
        for verbs in ("To act:\n  Set Rex's mood to 1.\n  Act.\n",
                      "To act:\n  Set Rex's mood to 1.\n  React.\nTo react:\n  Set Rex's mood to 2.\n  Act.\n",
                      "To work out the depth (number):\n  The answer is 1 + the depth.\n"
                      "To act:\n  Set Rex's mood to the depth.\n"):
            with self.subTest(verbs=verbs):
                self.refused(verbs, "it can use itself again, so it may never come back.")
                compile_source(HEAD + verbs + TAIL.replace('Write "done" to the file "o".', 'Say "done".'))

    def test_a_verb_whose_change_sets_itself_off_is_refused(self):
        self.refused("Whenever a pet's mood changes:\n  Add 1 to the pet's mood.\nTo act:\n  Set Rex's mood to 1.\n",
                     '"Act" can set itself off again, so it may never come back.')

    def test_a_verb_that_uses_another_twice_is_accepted(self):
        for verbs in ("To act:\n  Set Rex's mood to 1.\n",
                      "To soothe a pet:\n  Set the pet's mood to 3.\nTo act:\n  Soothe Rex.\n  Soothe Rex.\n"):
            with self.subTest(verbs=verbs):
                compile_source(HEAD + verbs + TAIL)


if __name__ == "__main__":
    unittest.main()
