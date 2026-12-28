from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, prove_source, run_source


BANK = """A status is one of calm or busy.
A paper is a record with a title (text).
A percentage is a whole number between 0 and 100.
A stock code looks like "SKU-" and 4 digits.
An overdraft is a kind of problem.
A shelf of any item type is a record with:
  a count (number).
A fee engine must know how to:
  work out the charge (money) for an amount (money).
A box (plural boxes) has a mood (status), a fill (percentage), a label (text).
A box can be full.
There is a box called Crate whose mood is calm and whose fill is 0 and whose label is "none".
Keep Crate's label as "mood {Crate's mood}".
Whenever a box's mood changes:
  Say "changed to {the box's mood}".
Let total be 3.
To work out the doubled (number) of an amount (number):
  The answer is the amount times 2.
The prices are cost and weight, in that order:
  "a" has 1 and 2.
To shake a box:
  Set the box's mood to busy.
To pay an amount (number):
  Fail because of an overdraft.
"""

PAYROLL = """Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
"""


class ChapterUnderAnotherNameTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        Path(self.folder, "bank.english").write_text(BANK, encoding="utf-8")

    def run_body(self, body, use="Use the bank chapter as Bank."):
        output = []
        run_source(f"{use}\n{body}\n", out=output.append, folder=self.folder)
        return output

    def test_reactions_and_kept_values_are_seen(self):
        output = self.run_body("In Bank, shake Bank's Crate.\nSay Bank's Crate's label.")
        self.assertEqual(output, ["changed to busy", "mood busy"])

    def test_choices(self):
        cases = {
            "Say Bank's calm.": ["calm"],
            "Set Bank's Crate's mood to Bank's busy.": ["changed to busy"],
            "Set Bank's Crate's mood to busy.": ["changed to busy"],
            "Say whether Bank's Crate's mood is calm.": ["yes"],
            'If Bank\'s Crate\'s mood is Bank\'s calm:\n  Say "still".': ["still"],
            "Let s (Bank's status) be busy.\nSay s.": ["busy"],
            'Depending on Bank\'s Crate\'s mood:\n  For Bank\'s calm:\n    Say "c".\n'
            '  Otherwise:\n    Say "d".': ["c"],
        }
        for body, expected in cases.items():
            with self.subTest(body=body):
                self.assertEqual(self.run_body(body), expected)

    def test_every_other_kind_of_name(self):
        cases = {
            'Let p be a Bank\'s paper whose title is "x".\nSay p\'s title.': ["x"],
            "Let p (Bank's percentage) be 5.\nSay p.": ["5"],
            "Now Bank's Crate is full.\nSay whether (Bank's Crate is full).": ["yes"],
            'There is a Bank\'s box called Tin whose mood is calm and whose fill is 1 and whose label is "".\n'
            "Say Tin's fill.": ["1"],
            "For each Bank's box:\n  Say the box's fill.": ["0"],
            "Say the number of Bank's boxes.": ["1"],
            "Say Bank's total.": ["3"],
            "Say Bank's doubled of 4.": ["8"],
            'Say (Bank\'s prices for "a")\'s cost or else 0.': ["1"],
            'Let c be "SKU-1234" as a Bank\'s stock code or else fail because "no".\nSay c.': ["SKU-1234"],
            'Try:\n  In Bank, pay 3.\nIf that fails because of a Bank\'s overdraft:\n  Say "over".': ["over"],
            "Let s be a Bank's shelf of number whose count is 1.\nSay s's count.": ["1"],
            "Flat is a Bank's fee engine:\n  To work out the charge (money) for an amount (money):\n"
            '    The answer is $1.\nSay "ok".': ["ok"],
        }
        for body, expected in cases.items():
            with self.subTest(body=body):
                self.assertEqual(self.run_body(body), expected)

    def test_own_names_are_not_taken_by_the_other_chapter(self):
        self.assertEqual(self.run_body("Let calm be 4.\nSay calm."), ["4"])
        self.assertEqual(self.run_body("A mood is one of calm or wild.\nLet m be calm.\nSay m."), ["calm"])

    def test_a_choice_said_bare_with_no_set_known_is_refused(self):
        with self.assertRaises(EnglishError):
            self.run_body("Say calm.")

    def test_a_private_choice_stays_private(self):
        Path(self.folder, "vault.english").write_text(
            "This chapter shares nothing.\nA key is one of brass or iron.\n", encoding="utf-8")
        with self.assertRaises(EnglishError):
            self.run_body("Say Vault's brass.", use="Use the vault chapter as Vault.")


class StructuredHistoryChapterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def run_with(self, chapter, body):
        Path(self.folder, "payroll.english").write_text(chapter, encoding="utf-8")
        source = f"Use structured English.\nUse the payroll chapter.\n{body}\n"
        prove_source(source, folder=self.folder)
        output = []
        run_source(source, out=output.append, folder=self.folder)
        return output

    def test_history_is_read_and_written_from_the_program(self):
        output = self.run_with(PAYROLL, (
            'Say Alice\'s salary as of the date "2025-01-05".\n'
            'Set Alice\'s salary to $95,000, effective on the date "2025-02-01", '
            'recorded on the date "2025-02-01".\n'
            "Say Alice's salary."))
        self.assertEqual(output, ["$80,000", "$95,000"])

    def test_history_read_in_both_files(self):
        chapter = PAYROLL + 'Say Alice\'s salary as of the date "2025-01-05".\nSay Alice\'s salary.\n'
        output = self.run_with(chapter, 'Say Alice\'s salary as of the date "2025-01-05".\nSay Alice\'s salary.')
        self.assertEqual(output, ["$80,000"] * 4)

    def test_chapter_with_a_shares_sentence(self):
        chapter = PAYROLL.replace("Use structured English.\n",
                                  "Use structured English.\nThis chapter shares only worker and Alice.\n")
        output = self.run_with(chapter, "Say Alice's salary.")
        self.assertEqual(output, ["$80,000"])

    def test_change_that_would_skip_the_chapter_reaction_is_refused(self):
        chapter = PAYROLL.replace(
            "Set Alice", "Whenever a worker's salary is retroactively changed:\n  Say \"checked\".\nSet Alice")
        self.assertEqual(self.run_with(chapter, "Say Alice's salary."), ["$80,000"])
        with self.assertRaises(EnglishError) as caught:
            self.run_with(chapter, 'Set Alice\'s salary to $1, effective on the date "2025-03-01".')
        self.assertIn("is retroactively changed", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
