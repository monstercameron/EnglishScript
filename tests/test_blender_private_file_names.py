"""A file whose name is private: its name stays out of the problem, and what it holds is as private as the name."""

import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

WORLD = '''A patient has a private ailment (text).
There is a patient called Ann whose ailment is "no-such-gout".
'''

ELSEWHERE = "You cannot send private data"
TELLS = "which would reveal private information"


def refused(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    raise AssertionError("compiled")


class Reading(unittest.TestCase):
    def test_the_problem_does_not_name_the_file(self):
        for read in ("Let got be the text of the file Ann's ailment.\n",
                     "Let got be the lines of the file Ann's ailment.\n",
                     "For each entry in the lines of the file Ann's ailment:\n  Say entry.\n",
                     "Use the system library.\n" + WORLD + "Let got be the base64 of the file Ann's ailment.\n"):
            source = read if read.startswith("Use") else WORLD + read
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=[].append, simulated=True)
            self.assertNotIn("gout", str(caught.exception), read)
            self.assertIn("(private)", str(caught.exception), read)

    def test_what_it_holds_goes_nowhere_public(self):
        for read in ("Let got be the text of the file Ann's ailment.\nWrite got to the file \"out.txt\".\n",
                     "For each entry in the lines of the file Ann's ailment:\n  Write entry to the file \"out.txt\".\n"):
            message = refused(WORLD + read)
            self.assertTrue(ELSEWHERE in message or TELLS in message, message)

    def test_whether_it_was_there_goes_nowhere_public(self):
        for tried in ("  Let got be the text of the file Ann's ailment.\n",
                      "  Say the text of the file Ann's ailment.\n"):
            for told in ('"no"', "the problem"):
                source = WORLD + "Try:\n" + tried + f'If that fails:\n  Write {told} to the file "out.txt".\n'
                self.assertIn(TELLS, refused(source))

    def test_nor_does_asking_whether_it_exists(self):
        for asked in ("If the file Ann's ailment exists:\n", "If the folder Ann's ailment does not exist:\n"):
            source = "Use the system library.\n" + WORLD + asked + '  Write "yes" to the file "out.txt".\n'
            self.assertIn(TELLS, refused(source))
            compile_source("Use the system library.\n" + WORLD + asked + '  Say "yes".\n')

    def test_it_can_still_be_read_and_said(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "gout.txt").write_text("rest", encoding="utf-8")
            source = f'''A patient has a private ailment (text).
There is a patient called Ann whose ailment is "gout".
Say the text of the file "{Path(folder).as_posix()}/{{Ann's ailment}}.txt".
'''
            said = []
            compile_source(source).run(out=said.append)
        self.assertEqual(said, ["rest"])

    def test_a_public_name_is_still_given(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('Say the text of the file "no-such-file".\n').run(out=[].append)
        self.assertIn("no-such-file", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
