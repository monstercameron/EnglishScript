"""A rule about what a view may never reveal holds however the thing is looked at: as its own kind or a broader one."""

import unittest

from englishscript import EnglishError, compile_source

CLERKS = '''A clerk has a desk (number) and a note (text).
A senior clerk is a kind of clerk.
There is a senior clerk called Ann whose desk is 4141 and whose note is "".
There is a clerk called Bob whose desk is 2 and whose note is "".
'''
BROAD = "A public view of a clerk shows:\n  Its desk.\n"
NARROW = "A public view of a senior clerk shows:\n  Its note.\n"
NO_NARROW = "A public view of a senior clerk may never reveal its desk.\n"
NO_BROAD = "A public view of a clerk may never reveal its desk.\n"
LOOK = '''For each clerk:
  Let v be the public view of the clerk.
  Say the json of v.
'''
ANN = "Let v be the public view of Ann.\nSay the json of v.\n"


class KindViews(unittest.TestCase):
    def test_a_narrower_rule_holds_in_the_broader_view(self):
        for name, declared in (("views first", BROAD + NARROW + NO_NARROW), ("rule first", NARROW + NO_NARROW + BROAD)):
            with self.subTest(name), self.assertRaises(EnglishError) as raised:
                compile_source(CLERKS + declared + LOOK)
            self.assertIn('may never reveal its "desk"', raised.exception.message)
            self.assertIn("a senior clerk is also a clerk", raised.exception.message)

    def test_a_broader_rule_holds_in_the_narrower_view(self):
        note = "A public view of a clerk shows:\n  Its note.\n"
        desk = "A public view of a senior clerk shows:\n  Its desk.\n"
        for name, declared in (("views first", note + desk + NO_BROAD), ("rule first", note + NO_BROAD + desk)):
            with self.subTest(name), self.assertRaises(EnglishError) as raised:
                compile_source(CLERKS + declared + ANN)
            self.assertIn('may never reveal its "desk"', raised.exception.message)

    def test_views_that_keep_the_rule_still_work(self):
        note = "A public view of a clerk shows:\n  Its note.\n"
        out = []
        compile_source(CLERKS + note + NARROW + NO_NARROW + LOOK).run(out=out.append)
        self.assertEqual(out, ['{"note": ""}', '{"note": ""}'])

    def test_a_rule_about_one_view_leaves_another_alone(self):
        staff = "A staff view of a clerk shows:\n  Its desk.\n"
        look = "For each clerk:\n  Let v be the staff view of the clerk.\n  Say v's desk.\n"
        compile_source(CLERKS + staff + NARROW + NO_NARROW + look)


if __name__ == "__main__":
    unittest.main()
