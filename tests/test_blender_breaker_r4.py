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


class RestoreWithReactionsIsRefusedBeforeRunning(unittest.TestCase):
    def test_restore_apply_and_differences_are_refused_at_compile_time(self):
        reaction = 'Whenever a seat\'s row changes:\n  Say "moved".\nLet saved be a snapshot of the world.\n'
        head = 'A seat has a row (number).\nThere is a seat called Front whose row is 1.\n'
        for sentence in ("Restore the world to saved.\n", "Let p be the differences from saved to the world.\n"):
            with self.assertRaises(EnglishError) as ctx:
                compile_source(head + reaction + sentence)
            self.assertIn('"Whenever" or "Keep"', ctx.exception.message)
            self.assertEqual(ctx.exception.line.number, 6)


class PauseAndResumeThroughRoles(unittest.TestCase):
    JOBS = '''Use structured English.
A job has a plan (continuation, if any), and a total (number).
There is a job called J whose total is 1.
There is a job called K whose total is 100.
'''
    CONTINUE = '''To continue a job:
  Let step be the job's plan.
  Set the job's plan to nothing.
  If step is not nothing:
    Resume step.
'''

    def test_each_thing_keeps_its_own_saved_steps_and_values(self):
        source = self.JOBS + '''To work a job:
  Let start be the job's total.
  Pause and save the rest in the job's plan.
  Set the job's total to start + 1.
  Say "done {the job's total}".
''' + self.CONTINUE + '''Work J.
Work K.
Continue K.
Continue J.
Continue J.
'''
        self.assertEqual(said(source), ["done 101", "done 2"])

    def test_a_role_can_resume_what_was_saved_on_a_named_thing(self):
        source = self.JOBS + '''Let n be 0.
To work a job:
  Pause and save the rest in J's plan.
  Add 1 to n.
''' + self.CONTINUE + '''Work J.
Continue J.
Say n.
'''
        self.assertEqual(said(source), ["1"])

    def test_saved_values_cannot_be_copied_to_another_thing_and_errors_are_located(self):
        copied = self.JOBS + '''To work a job:
  Let start be the job's total.
  Pause and save the rest in the job's plan.
  Say start.
''' + self.CONTINUE + "Set K's plan to J's plan.\n"
        missing = self.JOBS + "To work a job:\n  Pause and save the rest in the job's plan.\n  Say 1.\nWork J.\n"
        for source, part in ((copied, "cannot be copied"), (missing, "Resume step.")):
            with self.assertRaises(EnglishError) as ctx:
                compile_source(source)
            self.assertIn(part, ctx.exception.message)
            self.assertIsNotNone(ctx.exception.line)


class ActingAsANamedThingInsideImagine(unittest.TestCase):
    def test_a_named_actor_is_allowed_and_nothing_real_changes(self):
        source = '''A person has a title (text).
There is a person called Alice whose title is "Lead".
A till has a sum (money).
There is a till called Main whose sum is $100.
To purchase a total (money):
  This verb spends the total.
  Subtract the total from Main's sum.
Alice may purchase a total.
Imagine guess (number):
  Acting as Alice:
    Purchase $40.
  The answer is 1.
Say guess.
Say Main's sum.
'''
        self.assertEqual(said(source), ["1", "$100"])


if __name__ == "__main__":
    unittest.main()
