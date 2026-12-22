import unittest

from englishscript import EnglishError, compile_source, run_source

PATIENT = """EnglishScript 1.13.
A patient has a chart version (number).
A patient can be discharged.
"""
ORDER = """EnglishScript 1.13.
An order has a total (money).
An order can be paid.
An order can be shipped.
An order can be cancelled.
"""


class HistoryRulesTests(unittest.TestCase):
    def output(self, source):
        lines = []
        run_source(source, out=lines.append)
        return "".join(line if line.endswith("\n") else line + "\n" for line in lines).splitlines()

    def refused(self, source, *parts, stage=None):
        with self.assertRaises(EnglishError) as caught:
            run_source(source, out=lambda _text: None)
        text = f"{caught.exception.message} {caught.exception.hint or ''}"
        for part in parts:
            self.assertIn(part, text)
        if stage is not None:
            self.assertEqual(caught.exception.stage, stage)

    def test_a_value_may_never_decrease(self):
        source = PATIENT + """A patient's chart version may never decrease.
There is a patient called Ann whose chart version is 3.
Set Ann's chart version to 5.
Set Ann's chart version to 5.
Try:
  Set Ann's chart version to 4.
If that fails:
  Say "refused at {Ann's chart version}".
Set Ann's chart version to 6.
Say Ann's chart version.
"""
        self.assertEqual(self.output(source), ["refused at 5", "6"])

    def test_a_value_may_never_increase(self):
        source = ORDER + """An order's total may never increase.
There is an order called First whose total is $20.
Set First's total to $15.
Set First's total to $16.
"""
        self.refused(source, 'break a rule: "An order\'s total may never increase."', "$15", "$16", stage="run")

    def test_a_missing_value_does_not_erase_the_memory(self):
        source = """EnglishScript 1.13.
A patient has a chart version (number, if any).
A patient's chart version may never decrease.
There is a patient called Ann whose chart version is 3.
Set Ann's chart version to nothing.
Set Ann's chart version to 2.
"""
        self.refused(source, "may never decrease", stage="run")

    def test_once_starts_the_rule_and_it_stays_started(self):
        for owner in ("the patient's", "its"):
            source = PATIENT + f"""Once a patient is discharged, {owner} chart version may never decrease.
There is a patient called Ann whose chart version is 3.
Set Ann's chart version to 1.
Now Ann is discharged.
Set Ann's chart version to 2.
Now Ann is not discharged.
Set Ann's chart version to 1.
"""
            self.refused(source, "Once a patient is discharged", "is 2 and would become 1", stage="run")

    def test_once_an_order_is_shipped_it_may_never_become_cancelled(self):
        source = ORDER + """Once an order is shipped, it may never become cancelled.
There is an order called First whose total is $20.
There is an order called Second whose total is $20.
Now Second is cancelled.
Now First is shipped.
Try:
  Now First is cancelled.
If that fails:
  Say "too late".
Say whether First is cancelled.
"""
        self.assertEqual(self.output(source), ["too late", "no"])

    def test_one_state_must_come_before_another(self):
        rule = "An order may never become shipped before it is paid.\n"
        made = "There is an order called First whose total is $20.\n"
        self.refused(ORDER + rule + made + "Now First is shipped.\n", "before it is paid", stage="run")
        earlier = ORDER + rule + made + "Now First is paid.\nNow First is not paid.\nNow First is shipped.\nSay \"sent\".\n"
        self.assertEqual(self.output(earlier), ["sent"])

    def test_worked_out_adjectives_are_followed(self):
        source = """EnglishScript 1.13.
An order has a balance (money).
An order can be shipped.
An order is settled when its balance is $0.
Once an order is shipped, it may never become settled.
There is an order called First whose balance is $5.
Now First is shipped.
Set First's balance to $0.
"""
        self.refused(source, "may never become settled", stage="run")

    def test_the_rule_covers_kinds_below_and_values_kept_in_step(self):
        source = """EnglishScript 1.13.
A record book has an edition (number).
An atlas is a kind of record book.
A record book's edition may never decrease.
Let the latest be 4.
There is an atlas called World whose edition is 4.
Keep World's edition as the latest.
Set the latest to 3.
"""
        self.refused(source, "edition may never decrease", stage="run")

    def test_a_failed_attempt_leaves_no_memory(self):
        source = PATIENT + """A patient's chart version may never decrease.
There is a patient called Ann whose chart version is 3.
Try:
  Set Ann's chart version to 9.
  Fail because "no".
If that fails:
  Say "undone".
Set Ann's chart version to 4.
Say Ann's chart version.
"""
        self.assertEqual(self.output(source), ["undone", "4"])

    def test_a_rule_stated_late_starts_from_what_is_true_then(self):
        source = PATIENT + """There is a patient called Ann whose chart version is 3.
A patient's chart version may never decrease.
Set Ann's chart version to 2.
"""
        self.refused(source, "is 3 and would become 2", stage="run")

    def test_a_guarded_change_is_proved(self):
        source = PATIENT + """A patient's chart version may provably never decrease.
To revise a patient to a version (number):
  If the version is more than the patient's chart version:
    Set the patient's chart version to the version.
There is a patient called Ann whose chart version is 3.
Revise Ann to 2.
Say Ann's chart version.
"""
        proved = compile_source(source).compiler.proved_rules
        self.assertIn("A patient's chart version may provably never decrease.", proved)
        self.assertEqual(self.output(source), ["3"])

    def test_an_unguarded_change_is_not_proved(self):
        source = PATIENT + """A patient's chart version may provably never decrease.
To revise a patient to a version (number):
  Set the patient's chart version to the version.
There is a patient called Ann whose chart version is 3.
Revise Ann to 4.
"""
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("This can break", caught.exception.message)

    def test_rules_that_cannot_be_followed_are_refused(self):
        cases = {
            "A patient's chart version may never decrease.": None,
            "Once a patient is lost, it may never become discharged.": 'what "lost" means',
            "Once a patient is discharged, it may never become discharged.": "must differ",
            "Once a patient is discharged, it may provably never become discharged.": "ahead of time",
            "A patient's name may never decrease.": None,
        }
        for rule, message in cases.items():
            with self.subTest(rule=rule):
                if message is not None:
                    self.refused(PATIENT + rule + "\n", message, stage="compile")
        text = PATIENT.replace("(number)", "(text)")
        self.refused(text + "A patient's chart version may never decrease.\n", "cannot decrease or increase")
        crowded = PATIENT + "A patient is crowded when there is a patient whose chart version is 9.\n"
        self.refused(crowded + "Once a patient is discharged, it may never become crowded.\n", "depends on more than")


if __name__ == "__main__":
    unittest.main()
