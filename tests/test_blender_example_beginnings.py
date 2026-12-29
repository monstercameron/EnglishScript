"""Where an Example begins: after its own chapters, or before a start block that asks a person."""
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.compiler import prove_source
from englishscript.describe import analyze_questions

PURSE = '''A stall has a till (number).
There is a stall called Pot whose till is 10.
To spend a sum (number) from a stall:
  Subtract the sum from the stall's till.

Example "Spending from the fresh stall":
  Spend 6 from Pot.
  Expect Pot's till to be 4.
'''
FAIR = '''Use the purse chapter.
Set Pot's till to 100.

Example "The fair has filled the till":
  Expect Pot's till to be 100.
'''
USE = "Use the purse chapter of the book book.\n"


class Beginnings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "book").mkdir()
        for name, text in (("purse", PURSE), ("fair", FAIR)):
            (self.folder / "book" / f"{name}.english").write_text(text, encoding="utf-8")

    def results(self, source):
        report = compile_source(source, folder=self.folder).test_report()
        self.assertEqual(report.refused, [])
        return {run.block.title: [run.status, *(one.fact for one in run.outcomes if not one.held)] for run in report.runs}

    def test_a_chapters_example_does_not_see_what_the_program_did(self):
        for rest in ("Set Pot's till to 7.\n",
                     'Ask "Who?" and let the caller (text) be the reply.\n',
                     "Let the floor always be 5.\nA stall's till is never less than the floor.\n",
                     "Whenever a stall's till changes:\n  Set Pot's till to 9.\n",
                     "End the program.\n"):
            with self.subTest(rest):
                self.assertEqual(self.results(USE + rest), {"Spending from the fresh stall": ["passed"]})

    def test_however_the_chapters_are_reached(self):
        for use in ("Use the fair chapter of the book book.\n",
                    "Use the purse and fair chapters of the book book.\n",
                    "Use the fair and purse chapters of the book book.\n",
                    "Use the fair chapter of the book book.\nUse the purse chapter of the book book.\n",
                    "Use the purse chapter of the book book.\nUse the fair chapter of the book book.\n",
                    "Use the fair chapter of the book book as Fair.\n"):
            with self.subTest(use):
                self.assertEqual(self.results(use), {"Spending from the fresh stall": ["passed"],
                                                     "The fair has filled the till": ["passed"]})

    def test_the_programs_example_still_follows_everything(self):
        self.assertEqual(self.results(USE + '''Set Pot's till to 7.
When the program starts:
  Set Pot's till to 8.
Example "Main":
  Expect Pot's till to be 8.
''')["Main"], ["passed"])

    def test_the_programs_example_begins_before_a_start_block_that_asks(self):
        asking = '''Set Pot's till to 7.
When the program starts:
  Set Pot's till to 8.
  Ask "Who?" and let the caller (text) be the reply.
  Set Pot's till to 9.
'''
        self.assertEqual(self.results(USE + asking + 'Example "Main":\n  Expect Pot\'s till to be 7.\n')["Main"], ["passed"])
        cases = 'Example "Main" for each stall:\n  Expect the stall\'s till to be 7.\n'
        self.assertEqual(self.results(USE + asking + cases)["Main"], ["passed"])

    def test_a_question_among_the_other_sentences_says_where_to_put_it(self):
        found = self.results(USE + '''Ask "Who?" and let the caller (text) be the reply.
Example "Main":
  Expect 1 to be 1.
''')["Main"]
        self.assertIn('Put them under "When the program starts:"', found[1])

    def test_a_promise_is_proved_from_where_the_example_begins(self):
        def wrong(source):
            return [result.status for result in prove_source(source, folder=self.folder)[0] if result.status != "holds"]
        start = '''Let the tally be 7.
When the program starts:
  Ask "Who?" and let the caller (text) be the reply.
  Set the tally to 9.
Example "Main":
  In every case, the tally is %s.
'''
        self.assertTrue(wrong(start % "9"))
        self.assertTrue(wrong(start % "7"))
        self.assertFalse(wrong(start % "at least 7"))


class QuestionsAboutDates(unittest.TestCase):
    def test_a_condition_that_compares_dates_does_not_stop_the_questions(self):
        source = '''A cock has a historical wind (number).
There is a cock called Tom whose wind is 0.
Whenever a cock's wind is retroactively changed:
  Say "late".
Set Tom's wind to 5, effective on the date "2026-01-01", recorded on the date "2026-01-02".
A find is a kind of thing.
A find can be held.
It is undecided whether:
  A find is free.
Until decided:
  Now the find is held.
To clear away a find:
  If a find is free:
    Say "free".
'''
        self.assertTrue(any("free" in item["question"] for item in analyze_questions(source)))


if __name__ == "__main__":
    unittest.main()
