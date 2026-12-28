import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


DELEGATED = '''A person has a title (text).
There is a person called Alice whose title is "Lead".
There is a person called Helper whose title is "Bot".
A till has a sum (money).
There is a till called Main whose sum is $100.
To purchase a total (money):
  This verb spends the total.
  Subtract the total from Main's sum.
Alice may purchase a total.
Authorize Helper on behalf of Alice to purchase up to $50 until tomorrow.
'''


class UndoGivesSpendingLimitsBack(unittest.TestCase):
    def test_undone_step_returns_the_delegated_limit(self):
        source = DELEGATED + '''Do as a step called "s":
  Acting as Helper:
    Purchase $40.
Undo the step called "s".
Acting as Helper:
  Purchase $50.
Say Main's sum.
'''
        self.assertEqual(said(source), ["$50"])

    def test_limit_is_returned_once_and_only_what_the_step_spent(self):
        source = DELEGATED + '''Acting as Helper:
  Purchase $10.
Do as a step called "s":
  Acting as Helper:
    Purchase $20.
Try:
  Undo the step called "s".
  Fail because "no".
If that fails:
  Say "kept".
Undo the step called "s".
Acting as Helper:
  Purchase $40.
Acting as Helper:
  Purchase $1.
'''
        out = []
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source).run(out=out.append)
        self.assertEqual(out, ["kept"])
        self.assertIn("only $0 remaining", ctx.exception.message)


class HistoryWorksAnywhereAValueDoes(unittest.TestCase):
    def test_history_and_corrections_in_values_loops_fill_ins_and_verbs(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $5.
Set Alice's salary to $7, effective on the date "2020-01-01", recorded on the date "2020-01-02".
Correct Alice's salary to $8, effective on the date "2020-01-01", recorded on the date "2021-01-01".
Let row be 1.
Let entry be 2.
Say the number of items in the history of Alice's salary.
Say "c={the number of items in the corrections of Alice's salary}".
Say "the history of Alice's salary".
For each change in the history of Alice's salary:
  Say change's value.
To count logs for a w (worker):
  Say the number of items in the history of w's salary.
Count logs for Alice.
If row is 0:
  Say "a".
Otherwise if the number of items in the history of Alice's salary is 2:
  Say "b".
'''
        self.assertEqual(said(source), ["2", "c=1", "the history of Alice's salary", "$7", "$8", "2", "b"])


class ReservedWordAfterTheIsNamed(unittest.TestCase):
    def test_message_names_the_word(self):
        with self.assertRaises(EnglishError) as ctx:
            compile_source("Let x be 5.\nSubtract the number from x.\n")
        self.assertIn('"number" already has a meaning', ctx.exception.message)
        self.assertNotIn('"the "', ctx.exception.message)


class MessagesPointToWhatWorks(unittest.TestCase):
    def refusal(self, source, path=None):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source) if path is None else compile_file(path)
        return ctx.exception

    def test_kinds_so_far_omits_the_built_in_explanation(self):
        error = self.refusal("A seat can be taken.\n")
        self.assertNotIn("explanation", error.hint or "")

    def test_dated_change_without_a_date_is_located(self):
        error = self.refusal('''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $10.
Set Alice's salary to $50.
''')
        self.assertEqual((error.line.number, error.line.text), (4, "Set Alice's salary to $50."))
        self.assertIn("effective on the date", error.hint)

    def test_aliased_chapter_name_suggests_the_possessive(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "stock.english").write_text(
                "A shelf has a count (number).\nThere is a shelf called Top whose count is 0.\n", encoding="utf-8")
            main = Path(folder, "main.english")
            main.write_text("Use the stock chapter as stock.\nSay Top's count.\n", encoding="utf-8")
            error = self.refusal(None, main)
        self.assertIn('stock\'s Top', error.hint)

    def test_math_braces_without_the_version_line_name_it(self):
        error = self.refusal("Let scores be a list of 1 and 2.\nLet doubled be {x * 2 for x ∈ scores}.\n")
        self.assertIn("EnglishScript 1.25.", error.message)


if __name__ == "__main__":
    unittest.main()
