"""A reason written out in full is shown as written, private information or not: no value decided its words."""

import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from tests.test_native_program_text import compare_program

HEAD = ('A clerk has a private pin (number).\nThere is a clerk called Bob whose pin is 4821.\n'
        'A missing move is a kind of problem.\n')
POLICY = '''Policy for the leave (yes or no) of an age (number):
  Refuse when the age is more than 60 because "Over 60 days old.".
  Normally, the answer is no.

'''


def ran(body):
    said = []
    try:
        compile_source(HEAD + body).run(out=said.append)
    except EnglishError as error:
        said.append(error.message)
    return said


class WrittenReasons(unittest.TestCase):
    def test_a_reason_without_a_hole_keeps_its_numbers(self):
        for body, words in (
                ('Fail because "More than 60 days.".\n', "More than 60 days."),
                ('Try:\n  Fail because "Over 60.".\nIf that fails:\n  Fail again.\n', "Over 60."),
                ('Fail because of a missing move, saying "After 3 moves.".\n', "After 3 moves."),
                (POLICY + 'Say the leave of 70.\n', "Over 60 days old."),
                (POLICY + 'Try:\n  Say the leave of 70.\nIf that fails:\n  Say the problem.\n', "Over 60 days old.")):
            with self.subTest(body=body):
                self.assertEqual(ran(body), [words])

    def test_a_reason_filled_in_still_hides_them(self):
        self.assertEqual(ran('Let n be 7.\nFail because "More than {n} days.".\n'), ["More than (private) days."])
        self.assertEqual(ran('Fail because "More than {60} days.".\n'), ["More than (private) days."])

    def test_a_native_build_says_the_same(self):
        for body in ('Fail because "More than 60 days.".\n',
                     'Try:\n  Fail because "Over 60.".\nIf that fails:\n  Fail again.\n',
                     'Fail because of a missing move, saying "After 3 moves.".\n',
                     'Let n be 7.\nFail because "More than {n} days.".\n'):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as folder:
                interpreted, native = compare_program(HEAD + body, Path(folder))
                self.assertEqual(interpreted[1].split("line ")[1], native[1].split("line ")[1])


SCORES = 'Let the scores be a list of 1.\n'


def caught(sentence):
    return f"Try:\n  {sentence}\nIf that fails:\n  Say the problem.\n"


class OwnMessages(unittest.TestCase):
    def test_public_values_in_a_message_are_said(self):
        self.assertEqual(ran(SCORES + caught("Set item 2 of the scores to 5.")),
                         ["There is no item 2 of the scores: it has 1 item."])
        self.assertEqual(ran(SCORES + caught("Remove item 3 from the scores.")),
                         ["There is no item 3 of the scores: it has 1 item."])
        self.assertEqual(ran(caught('Say the text of the file "no/big2024.csv".')),
                         ["I couldn't read the file no/big2024.csv: No such file or directory."])

    def test_values_private_data_decided_are_not(self):
        found = "Let the found be all clerks whose pin is 4821.\n"
        self.assertEqual(ran(found + caught("Remove item 9 from the found.")),
                         ["There is no item (private) of the found: it has (private) item."])
        said = ran('A vault has a private path (text).\nThere is a vault called Tin whose path is "no/9999.csv".\n'
                   + caught("Say the text of the file (Tin's path)."))
        self.assertNotIn("9999", said[0])

    def test_a_native_build_says_the_same(self):
        for sentence in ("Set item 2 of the scores to 5.", "Remove item 3 from the scores."):
            with self.subTest(sentence=sentence), tempfile.TemporaryDirectory() as folder:
                interpreted, native = compare_program(HEAD + SCORES + caught(sentence), Path(folder))
                self.assertEqual(interpreted, native)


if __name__ == "__main__":
    unittest.main()
