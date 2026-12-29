import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

SHED = '''A member has a balance (money) and a loan count (number).
A tool has a deposit (money), a holder (member, if any) and a days out (number).
A tool can be broken.
A tool is out when its holder is not nothing.
Let the till be $0.
There is a member called Dev whose balance is $15 and whose loan count is 0.
There is a tool called Drill whose deposit is $20 and whose days out is 0.
To lend a tool to a member:
  This verb works only when the tool is not out and the tool is not broken and the tool's deposit is at most the member's balance.
  Set the tool's holder to the member.
  Add 1 to the member's loan count.
  Add the tool's deposit to the till.
'''
RICH = "Set Dev's balance to $30.\n"


class UnmetConditions(unittest.TestCase):
    def message(self, source, **options):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source, **options)
        return f"{caught.exception.message}\n{caught.exception.hint}"

    def shows(self, source, part, values):
        said = self.message(source)
        self.assertIn(f'and here "{part}" may not hold. This fails when {values}.', said)
        self.assertNotIn("till", said)
        self.assertNotIn("loan count", said)

    def test_money_shows_the_two_amounts(self):
        self.shows(SHED + "Lend Drill to Dev.\n", "the tool's deposit is at most the member's balance",
                   "Drill's deposit is $20 and Dev's balance is $15")

    def test_a_defined_adjective_shows_what_it_reads(self):
        self.shows(SHED + RICH + "Lend Drill to Dev.\nLend Drill to Dev.\n", "the tool is not out",
                   "Drill's holder is not nothing")

    def test_a_stored_adjective_is_said(self):
        self.shows(SHED + RICH + "Now Drill is broken.\nLend Drill to Dev.\n", "the tool is not broken",
                   "Drill is broken")

    def test_inside_another_verb(self):
        source = SHED + "To sweep a member:\n  Lend Drill to the member.\nSweep Dev.\n"
        said = self.message(source)
        self.assertIn('"the tool is not out" may not hold', said)
        self.assertNotIn("till", said)

    def test_a_verb_from_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "shed.english").write_text(SHED, encoding="utf-8")
            said = self.message("Use the shed chapter.\n" + RICH + "Now Drill is broken.\nLend Drill to Dev.\n",
                                folder=Path(folder))
            self.assertIn("This fails when Drill is broken.", said)
            self.assertNotIn("till", said)


if __name__ == "__main__":
    unittest.main()
