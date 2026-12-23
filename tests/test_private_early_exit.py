import unittest

from englishscript import EnglishError, compile_source

NOTES = '''A note has a private body (text) and a title (text).
There is a note called Secret whose body is "hidden" and whose title is "Plan".
'''
ASK = '  Ask the model "Hello." and let summary (text) be the reply.\n'


class PrivateEarlyExitTests(unittest.TestCase):
    def loop(self, header, condition, leaving):
        return (f'{NOTES}To look{header}:\n  For each note in notes:\n    If {condition}:\n      {leaving}\n{ASK}')

    def test_leaving_a_verb_from_a_loop_reveals_the_private_check(self):
        private = 'the note\'s body is "hidden"'
        for source in (self.loop("", private, "Stop.") + "Look.\n",
                       self.loop(", giving (text)", private, 'The answer is "a".')
                       + '  The answer is "b".\nLook and let sight be the result.\n'):
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertEqual(caught.exception.key, "privacy")

    def test_leaving_because_of_public_data_is_allowed(self):
        compile_source(self.loop("", 'the note\'s title is "Plan"', "Stop.") + "Look.\n")


if __name__ == "__main__":
    unittest.main()
