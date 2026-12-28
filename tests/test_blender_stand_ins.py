import unittest

from englishscript import EnglishError, compile_source

NOTICES = '''A notice has a wording (text).
A warning is a kind of notice.
A memo has a wording (text).
There is a warning called Red whose wording is "red".
There is a memo called Note whose wording is "memo".
Let every be all notices whose wording is "none".
'''


class NarrowerStandIns(unittest.TestCase):
    def test_a_thing_of_a_narrower_kind_may_stand_in(self):
        out = []
        compile_source(NOTICES + "Let top be the first of every or else Red.\nSay top's wording.\n").run(out=out.append)
        self.assertEqual(out, ["red"])

    def test_a_thing_of_another_kind_may_not(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(NOTICES + "Let top be the first of every or else Note.\n")
        self.assertIn("stand-in", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
