"""Dated changes inside other blocks, for several kinds, with a version, in brackets, and in messages."""

import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, lint


WORLD = '''EnglishScript 1.41.
Use structured English.
A box has a size (number).
There is a box called B whose size is 0.
A worker has a historical pay (number).
There is a worker called Ann whose pay is 0.
'''
WHEN = 'effective on the date "2025-01-01", recorded on the date "2025-01-01"'
CHANGE = f"Set Ann's pay to 7, {WHEN}."
READ = '''(Ann's pay as of the date "2025-01-05" or else 0)'''
LOOK = '''Look 1 step ahead, giving the act (text, if any) and the best size (number, if any):
  Option "wait" does nothing.
  Option "go":
    {}
  Score by B's size.
  Search at most 10 states.
Say the best size or else 0.
'''


def run(source):
    said = []
    compile_source(source).run(out=said.append, testing=True)
    return said


class DatedCase(unittest.TestCase):
    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message) as caught:
            compile_source(source)
        return caught.exception


class PlacesTests(DatedCase):
    def test_a_dated_change_in_a_block_that_goes_on_from_another(self):
        self.assertEqual(["7"], run(WORLD + f"If 1 is 2:\n  Say 1.\nOtherwise:\n  {CHANGE}\nSay {READ}.\n"))
        self.assertEqual(["7"], run(WORLD + f'Try:\n  Fail because "x".\nIf that fails:\n  {CHANGE}\nSay {READ}.\n'))
        self.assertEqual(["1", "7"], run(WORLD + f"Try:\n  Say 1.\nEither way:\n  {CHANGE}\nSay {READ}.\n"))
        self.assertEqual(["7"], run(WORLD + "Find an n (whole number between 1 and 3) where:\n  n is more than 5.\nMaximize n.\n"
                                    f"If none exists:\n  {CHANGE}\nSay {READ}.\n"))

    def test_a_dated_change_is_tried_when_looking_ahead(self):
        self.assertEqual(["7", "0"], run(WORLD + LOOK.format(f"{CHANGE}\n    Set B's size to {READ}.") + "Say Ann's pay.\n"))

    def test_the_version_stays_on_the_first_line(self):
        self.assertEqual(["7"], run(WORLD + CHANGE + f"\nSay {READ}.\n"))

    def test_a_dated_reading_in_brackets_is_a_value(self):
        dated = WORLD + CHANGE + "\n"
        self.assertEqual(["8"], run(dated + f"Let sum be {READ} + 1.\nSay sum.\n"))
        self.assertEqual(["yes"], run(dated + f'If {READ} is 7:\n  Say "yes".\n'))
        self.assertEqual(["0"], run(dated + '''Say (Ann's pay as recorded on the date "2024-01-05" or else 0).\n'''))
        self.assertEqual(['(Ann\'s pay as of the date 2025)'], run(dated + '''Say "(Ann's pay as of the date 2025)".\n'''))


class KindsTests(DatedCase):
    TWO = WORLD + "A boss has a historical pay (number).\nThere is a boss called Bo whose pay is 0.\n"

    def test_two_kinds_may_have_a_historical_property_of_one_name(self):
        self.assertEqual(["7", "9"], run(
            self.TWO + CHANGE + f"\nSet Bo's pay to 9, {WHEN}.\nSay {READ}.\nSay {READ.replace('Ann', 'Bo')}.\n"))

    def test_the_first_kind_keeps_the_name_that_saved_data_is_under(self):
        def names(source):
            return {binding.name for binding in compile_source(source).compiler.globals.names.values()}

        self.assertIn("pay records", names(WORLD + CHANGE + "\n"))
        self.assertLessEqual({"pay records", "boss pay records"}, names(self.TWO + CHANGE + f"\nSet Bo's pay to 9, {WHEN}.\n"))

    def test_a_chapter_and_its_program_agree_on_the_names(self):
        chapter = ("Use structured English.\nThis chapter shares only boss, promote.\nA boss has a historical pay (number).\n"
                   f"To promote a boss:\n  Set the boss's pay to 9, {WHEN}.\n")
        source = WORLD.replace("A box", "Use the bosses chapter.\nA box", 1) + (
            "There is a boss called Bo whose pay is 0.\n" + CHANGE + "\nPromote Bo.\nSay Bo's pay.\nSay Ann's pay.\n")
        said = []
        compile_source(source, folder="/", name="/main.english",
                       read=lambda path: chapter if Path(path).name == "bosses.english" else None).run(out=said.append)
        self.assertEqual(["9", "7"], said)

    def test_an_owner_of_either_kind_is_asked_about(self):
        error = self.refused(self.TWO + f"Let who be Ann.\nSet who's pay to 9, {WHEN}.\n", "More than one kind has a historical pay")
        self.assertIn("a worker", error.hint)


class LookingAheadTests(DatedCase):
    LIBRARY = WORLD.replace("A box", "Use the random library.\nA box", 1)
    DRAW = "Draw a whole number from 1 to 6 and let x be the result."

    def test_the_calendar_may_be_read(self):
        self.assertEqual(["7"], run(WORLD + LOOK.format('If today is more than the date "2020-01-01":\n      Set B\'s size to 7.')))

    def test_other_outside_reads_are_refused_directly_and_through_a_verb(self):
        self.refused(self.LIBRARY + LOOK.format(self.DRAW), "nothing is read from outside the program")
        through = f"To roll:\n  {self.DRAW}\n  Set B's size to x.\nTo play:\n  Roll.\n"
        self.refused(self.LIBRARY + through + LOOK.format("Roll."), 'outside the program, and "roll" does')
        self.refused(self.LIBRARY + through + LOOK.format("Play."), 'outside the program, and "roll" does')


class WordingTests(DatedCase):
    def test_messages_name_nothing_the_author_did_not_write(self):
        guess = "Imagine guess (number):\n  The answer is 7.\n"
        for line in (f"Set Ann's pay to wibble, {WHEN}.", f'Set Ann\'s pay to "x", {WHEN}.', f"Set Ann's pay to guess, {WHEN}."):
            source = WORLD + guess + line + "\n"
            error = self.refused(source, ".")
            told = [error.message, error.hint or ""]
            told += [text or "" for problem in lint(source) for text in (problem.message, problem.hint)]
            for text in told:
                self.assertNotRegex(text, "pay records|history entr|known correction")

    def test_decimal_places_of_an_exact_amount_names_the_step(self):
        error = self.refused("Let n be $7.50.\nSay (n rounded to 2 decimal places).\n", "say the step")
        self.assertIn("to the nearest $0.01", error.hint)


if __name__ == "__main__":
    unittest.main()
