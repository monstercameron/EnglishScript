"""A served place can't tell who is asking. It is built to do what rests on that only when the program says so."""

import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._location_build import build_places
from englishscript.describe import describe_program

WORLD = '''A nurse has some nights (number) and some shifts (number).
A nurse can be senior.
A nurse lives on the front desk.
There is a nurse called Maren whose nights is 0 and whose shifts is 0.
Now Maren is senior.

To give a chosen nurse (nurse):
  Add 1 to the chosen nurse's nights.

A nurse may give when the nurse is senior.

To enquire:
  On the ward tablet:
    Try:
      On the front desk:
{body}
    If that fails because of a network outage:
      Say "no answer".

Enquire.
'''

TRUST = "Anyone who reaches the front desk may act there.\n"

ACTS = "        Acting as Maren:\n          Give Maren."
DEMOTES = "        Now Maren is not senior."
COUNTS = "        Add 1 to Maren's shifts."


def program(body, before="", after=""):
    return before + WORLD.format(body=body) + after


class Refused(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            build_places(source)
        self.assertIn("anyone who reaches the front desk could have it", caught.exception.message)
        self.assertIn(words, caught.exception.message)
        self.assertIn('write "Anyone who reaches the front desk may act there."', caught.exception.hint)

    def test_a_request_that_acts_for_someone(self):
        self.refused(program(ACTS), "act as Maren")

    def test_a_request_that_changes_what_a_may_rule_asks(self):
        self.refused(program(DEMOTES), 'change which nurse is senior, which decides who may "give"')

    def test_a_request_that_sets_off_a_reaction_that_acts(self):
        reaction = "Whenever a nurse's shifts changes:\n  Acting as Maren:\n    Give Maren.\n\n"
        self.refused(program(COUNTS).replace("To enquire:", reaction + "To enquire:"), "act as Maren")


class Built(unittest.TestCase):
    def test_a_change_that_no_rule_asks_about(self):
        self.assertFalse(any("may act there" in note for note in build_places(program(COUNTS)).notes))

    def test_the_program_says_anyone_may(self):
        source = program(ACTS, after=TRUST)
        built = build_places(source)
        self.assertTrue(any("anyone who reaches the front desk may act there" in note and "act as Maren" in note
                            for note in built.notes), built.notes)
        for path, data in built.files.items():
            if path.endswith(".english"):
                self.assertNotIn("Anyone who reaches", data.decode(), path)
        self.assertIn(TRUST.strip(), describe_program(source))

    def test_one_program_needs_no_such_sentence(self):
        said = []
        compile_source(program(ACTS)).run(out=said.append, simulated=True)
        self.assertEqual(said, [])

    def test_the_clinic_says_it(self):
        path = Path(__file__).resolve().parent.parent / "examples" / "clinic.english"
        notes = build_places(path.read_text(encoding="utf-8"), folder=path.parent, name=path.name).notes
        self.assertTrue(any("act as Maren" in note for note in notes), notes)


class Sentence(unittest.TestCase):
    def test_it_names_a_place_of_the_program(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(program(ACTS, after="Anyone who reaches the kitchen may act there.\n"))
        self.assertIn("called the kitchen", caught.exception.message)

    def test_it_has_one_form(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(program(ACTS, after="Anyone who reaches the front desk may do anything.\n"))
        self.assertIn("may act there", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
