"""Nothing may keep a forgettable value where "Forget" can't reach it."""

import unittest

from englishscript import EnglishError, compile_source

CLERK = '''A clerk has a forgettable note (text, if any) and a tag (text).
There is a clerk called Ann whose note is "private" and whose tag is "t".
'''
HEADERS = ("", "Use structured English.\n")


class ForgettableCopies(unittest.TestCase):
    def refused(self, body, said):
        for header in HEADERS:
            with self.subTest(header=header), self.assertRaises(EnglishError) as raised:
                compile_source(header + CLERK + body)
            self.assertIn(said, raised.exception.message)

    def test_a_view_can_not_show_a_forgettable_property(self):
        self.refused("A public view of a clerk shows:\n  Its note.\n", '"note" is forgettable')

    def test_a_view_can_not_show_what_is_worked_out_from_one(self):
        self.refused('The short form of a clerk is its note or else "".\n'
                     "A public view of a clerk shows:\n  Its short form.\n", 'depends on "note", which is forgettable')

    def test_a_verb_can_not_be_handed_a_forgettable_value(self):
        self.refused('To show a word (text):\n  Say the word.\nShow Ann\'s note or else "".\n',
                     "can't be handed to \"show\"")

    def test_a_verb_that_keeps_or_passes_on_what_it_is_handed_is_refused(self):
        keeping = {
            "a private property": "  Set Rex's memo to the word.\n",
            "what is worked out from it": "  Set Rex's count to the length of the word.\n",
            "a local": '  Let x be "".\n  Set x to the word.\n  Set Rex\'s memo to x.\n',
            "a private bit": '  If the word is "private":\n    Set Rex\'s count to 1.\n',
            "another verb": "  Shout the word.\n",
        }
        for name, lines in keeping.items():
            with self.subTest(name):
                self.refused("A dog has a private memo (text) and a private count (number).\n"
                             'There is a dog called Rex whose memo is "" and whose count is 0.\n'
                             "To shout a message (text):\n  Say the message.\n"
                             f"To pass a word (text):\n{lines}Pass (Ann's note or else \"\").\n",
                             "can't be handed to \"pass\"")

    def test_a_verb_that_only_reads_what_it_is_handed_is_accepted(self):
        reading = ('To check a word (text):\n  If the word is "private":\n    Say "yes".\n',
                   'To check a word (text):\n  Let x be the word.\n  Say "yes".\n',
                   'To test a message (text):\n  If the message is "private":\n    Say "yes".\n'
                   'To check a word (text):\n  Test the word.\n')
        for header in HEADERS:
            for body in reading:
                with self.subTest(header=header, body=body):
                    out = []
                    compile_source(header + CLERK + body + 'Check Ann\'s note or else "".\n').run(out=out.append)
                    self.assertEqual(out, ["yes"])

    def test_a_view_and_a_verb_of_other_properties_still_work(self):
        out = []
        compile_source(CLERK + "A public view of a clerk shows:\n  Its tag.\n"
                       "To show a word (text):\n  Say the word.\n"
                       "Let v be the public view of Ann.\nForget Ann's note.\nShow v's tag.\nShow Ann's tag.\n"
                       ).run(out=out.append)
        self.assertEqual(out, ["t", "t"])


if __name__ == "__main__":
    unittest.main()
