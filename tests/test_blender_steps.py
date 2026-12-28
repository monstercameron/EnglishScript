import unittest

from englishscript import EnglishError, compile_source


def ran(source, **kwargs):
    out = []
    compile_source(source).run(out=out.append, **kwargs)
    return out


TANK = '''Use the dynamics library.
A tank has a level (approximate length) and a flow (approximate speed).
Continuously for each tank:
  Its level changes at its flow.
There is a tank called T whose level is 0 metres and whose flow is 1 metre per second.
'''


class ApproximateValuesInStepsAndWaitingTries(unittest.TestCase):
    def test_undo_puts_back_an_approximate_value(self):
        for work in ("Set T's level to 5 metres.", "Simulate every tank for 5 seconds with a step of 0.1 seconds."):
            source = TANK + f'''Do as a step called "fill":
  {work}
Say whether (T's level is at least 4.9 metres).
Undo the step called "fill".
Say whether (T's level is at most 0.1 metres).
'''
            self.assertEqual(ran(source), ["yes", "yes"], work)

    def test_a_failed_waiting_try_puts_back_an_approximate_value(self):
        for work in ("Set T's level to 5 metres.", "Add 5 metres to T's level."):
            source = TANK + f'''To run:
  Try:
    {work}
    Wait 1 second.
    Fail because "no".
  If that fails:
    Say the problem.
At the same time:
  Run.
  Say "other".
Say whether (T's level is at most 0.1 metres).
'''
            self.assertEqual(ran(source), ["other", "no", "yes"], work)


SALARIES = '''Use structured English.
A worker has a historical salary (money) and a debt (money).
'''


class RulesAboutHistoricalProperties(unittest.TestCase):
    def test_a_rule_is_checked_on_every_dated_change(self):
        source = SALARIES + '''A worker's salary is never more than $60.
There is a worker called Alice whose salary is $10 and whose debt is $0.
Set Alice's salary to $50, effective on the date "2026-01-01".
Say Alice's salary.
Set Alice's salary to $70, effective on the date "2026-02-01".
'''
        out = []
        with self.assertRaisesRegex(EnglishError, "That would break a rule"):
            compile_source(source).run(out=out.append)
        self.assertEqual(out, ["$50"])

    def test_a_rule_that_reads_a_historical_property_sees_the_dated_value(self):
        source = SALARIES + '''A worker's debt is never more than their salary.
There is a worker called Alice whose salary is $10 and whose debt is $0.
Set Alice's salary to $50, effective on the date "2026-01-01".
Set Alice's debt to $40.
Set Alice's salary to $20, effective on the date "2026-02-01".
'''
        with self.assertRaisesRegex(EnglishError, "That would break a rule"):
            ran(source)

    def test_a_ruled_property_cannot_be_dated_ahead(self):
        source = SALARIES + '''A worker's salary is never more than $60.
There is a worker called Alice whose salary is $10 and whose debt is $0.
Set Alice's salary to $50, effective on the date "2999-01-01".
'''
        with self.assertRaisesRegex(EnglishError, "can't be dated ahead of today"):
            ran(source)


class PausingOnAThingMadeWithItsProperties(unittest.TestCase):
    def test_a_named_thing_with_a_whose_clause_can_keep_the_rest_of_a_verb(self):
        source = '''Use structured English.
A job has a plan (continuation, if any) and a grade (number).
There is a job called J whose grade is 0.
To work a value (number):
  Pause and save the rest in J's plan.
  Say the value.
To proceed:
  Let step be J's plan.
  If step is not nothing:
    Resume step.
Work 5.
Proceed.
'''
        self.assertEqual(ran(source), ["5"])


class WhatCannotBeUndoneIsRefusedBeforeRunning(unittest.TestCase):
    def test_a_new_obligation_in_a_step_even_through_a_verb(self):
        parties = '''A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
'''
        direct = parties + 'Do as a step called "s":\n  Record that Store owes Alice a delivery within 2 seconds.\n'
        through = parties + '''To promise:
  Record that Store owes Alice a delivery within 2 seconds.
Do as a step called "s":
  Promise.
'''
        for source in (direct, through):
            with self.assertRaisesRegex(EnglishError, "makes an obligation .*can't be undone"):
                compile_source(source)

    def test_a_dated_change_in_a_step(self):
        source = SALARIES + '''There is a worker called Alice whose salary is $10 and whose debt is $0.
To raise a worker:
  Set the worker's salary to $50, effective on the date "2026-01-01".
Do as a step called "raise":
  Raise Alice.
'''
        with self.assertRaisesRegex(EnglishError, "changes a historical value"):
            compile_source(source)

    def test_reading_history_in_a_step_is_fine(self):
        source = SALARIES + '''There is a worker called Alice whose salary is $10 and whose debt is $0.
Set Alice's salary to $50, effective on the date "2026-01-01".
Do as a step called "note":
  Set Alice's debt to Alice's salary.
Undo the step called "note".
Say Alice's debt.
'''
        self.assertEqual(ran(source), ["$0"])

    def test_undoing_a_discharge_after_the_deadline_leaves_the_obligation_overdue(self):
        source = '''A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
Let n be 0.
Whenever an obligation becomes overdue:
  Add 1 to n.
Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.
Do as a step called "s":
  Discharge commitment.
Wait 5 seconds.
Undo the step called "s".
Say commitment's status.
Say n.
'''
        self.assertEqual(ran(source, simulated=True), ["overdue", "1"])


if __name__ == "__main__":
    unittest.main()
