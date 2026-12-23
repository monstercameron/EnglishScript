import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class StatefulHorizonTests(unittest.TestCase):
    def test_multi_period_cash_flow_beats_greedy_and_leaves_real_world_untouched(self):
        source = '''A company has a cash (USD) and a debt (USD).
There is a company called Acme whose cash is $60 and whose debt is $0.
Look 3 steps ahead, giving the first action (text, if any) and the total value (money, if any):
  Each step:
    Subtract $50 from Acme's cash.
  Stay safe when Acme's cash is at least $0.
  Score by Acme's cash - Acme's debt.
  Option "wait" does nothing.
  Option "cheap credit":
    If Acme's cash is less than $50:
      Fail because "Credit line requires at least $50 cash on hand.".
    Add $100 to Acme's cash.
    Add $110 to Acme's debt.
  Option "emergency loan":
    Add $100 to Acme's cash.
    Add $140 to Acme's debt.
  Search at most 120 states.
If the first action is not nothing:
  Say "action:{the first action}".
If the total value is not nothing:
  Say "value:{the total value}".
Say "real:{Acme's cash},{Acme's debt}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["action:cheap credit", "value:-$100", "real:$60,$0"])

    def test_per_step_reward_and_terminal_score_combine_exactly(self):
        source = '''A shop has a stock (number).
There is a shop called Store whose stock is 2.
Look 3 steps ahead, giving the best move (text, if any) and the best total (number, if any):
  Stay safe when Store's stock is at least 0.
  Reward by Store's stock.
  Score by Store's stock * 2.
  Option "restock":
    Add 2 to Store's stock.
  Option "sell":
    Subtract 1 from Store's stock.
  Search at most 100 states.
Say "{the best move}:{the best total}".
Say "stock:{Store's stock}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["restock:34", "stock:2"])

    def test_stop_when_terminates_early_and_already_terminal_gives_no_action(self):
        source = '''A robot has a position (number).
There is a robot called Bot whose position is 0.
Look 5 steps ahead, giving the first step (text, if any) and the score (number, if any):
  Stop when Bot's position is 2.
  Reward by -1.
  Score by Bot's position * 10.
  Option "step":
    Add 1 to Bot's position.
  Option "hold" does nothing.
  Search at most 100 states.
Say "move:{the first step},score:{the score}".
Set Bot's position to 2.
Look 5 steps ahead, giving the next step (text, if any) and the next score (number, if any):
  Stop when Bot's position is 2.
  Reward by -1.
  Score by Bot's position * 10.
  Option "step":
    Add 1 to Bot's position.
  Search at most 20 states.
If the next step is nothing:
  Say "already_done:{the next score}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["move:step,score:18", "already_done:20"])

    def test_action_use_limits_and_already_used_enforce_budget(self):
        source = '''A racer has a speed (number).
There is a racer called Car whose speed is 1.
Look 3 steps ahead, giving the first move (text, if any) and the peak speed (number, if any):
  Score by Car's speed.
  Option "boost":
    Add 5 to Car's speed.
  Option "cruise":
    Add 1 to Car's speed.
  Use "boost" at most 2 times.
  Already used "boost" 1 time.
  Search at most 100 states.
Say "{the first move}:{the peak speed}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["boost:8"])

    def test_kind_rules_prune_unsafe_transitions_and_helper_verbs_work(self):
        source = '''A warehouse has a stock (number).
A warehouse's stock is never less than 0.
To ship from a w (warehouse):
  Subtract 4 from w's stock.
To restock a w (warehouse):
  Add 2 to w's stock.
There is a warehouse called Depot whose stock is 3.
Look 2 steps ahead, giving the first action (text, if any) and the final stock (number, if any):
  Score by Depot's stock.
  Option "ship":
    Ship from Depot.
  Option "restock":
    Restock Depot.
  Search at most 40 states.
Say "{the first action}:{the final stock}:real={Depot's stock}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["restock:7:real=3"])

    def test_memoization_and_lexicographic_tie_breaking_over_commuting_paths(self):
        source = '''A counter has a total (number).
There is a counter called Tally whose total is 0.
Look 5 steps ahead, giving the chosen move (text, if any) and the ending total (number, if any):
  Score by Tally's total.
  Option "beta":
    Add 1 to Tally's total.
  Option "alpha":
    Add 1 to Tally's total.
  Search at most 20 states.
Say "{the chosen move}:{the ending total}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["alpha:5"])

    def test_node_budget_exhaustion_is_recoverable_and_stores_no_partial_result(self):
        source = '''A ledger has a balance (number).
There is a ledger called Book whose balance is 0.
Let recovered be "no".
Try:
  Look 4 steps ahead, giving the move (text, if any) and the ending balance (number, if any):
    Score by Book's balance.
    Option "plus one":
      Add 1 to Book's balance.
    Option "plus two":
      Add 2 to Book's balance.
    Search at most 2 states.
If that fails:
  Set recovered to "yes".
Say "recovered:{recovered},balance:{Book's balance}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["recovered:yes,balance:0"])

    def test_no_safe_plan_binds_nothing_for_action_and_value(self):
        source = '''A tank has a level (number).
There is a tank called Main whose level is 0.
Look 2 steps ahead, giving the first step (text, if any) and the best level (number, if any):
  Stay safe when Main's level is at least 5.
  Score by Main's level.
  Option "add one":
    Add 1 to Main's level.
  Search at most 20 states.
If the first step is nothing and the best level is nothing:
  Say "none".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["none"])

    def test_supports_percent_and_time_score_types(self):
        percent_source = '''A battery has a charge (percent).
There is a battery called Cell whose charge is 40%.
Look 2 steps ahead, giving the move (text, if any) and the ending charge (percent, if any):
  Stay safe when Cell's charge is at most 100%.
  Score by Cell's charge.
  Option "trickle":
    Add 25% to Cell's charge.
  Option "surge":
    Add 70% to Cell's charge.
  Search at most 30 states.
Say "{the move}:{the ending charge}".
'''
        out = []
        compile_source(percent_source).run(out=out.append)
        self.assertEqual(out, ["trickle:90%"])

        time_source = '''A task has a duration (time).
There is a task called Job whose duration is 10 minutes.
Look 1 step ahead, giving the plan (text, if any) and the ending time (time, if any):
  Score by Job's duration.
  Option "quick":
    Subtract 4 minutes from Job's duration.
  Option "extend":
    Add 5 minutes to Job's duration.
  Search at most 10 states.
Say "{the plan}:{the ending time}".
'''
        out = []
        compile_source(time_source).run(out=out.append)
        self.assertEqual(out, ["extend:900 seconds"])

    def test_say_inside_option_is_silent_and_external_effects_are_refused(self):
        silent_source = '''A counter has a value (number).
There is a counter called Box whose value is 0.
Look 1 step ahead, giving the move (text, if any) and the total (number, if any):
  Score by Box's value.
  Option "step":
    Say "must never appear".
    Add 1 to Box's value.
  Search at most 10 states.
Say "{the move}:{the total}".
'''
        out = []
        compile_source(silent_source).run(out=out.append)
        self.assertEqual(out, ["step:1"])

        file_source = '''A company has a cash (USD).
To log a msg (text):
  Write msg to the file "/tmp/horizon_forbidden.txt".
There is a company called Acme whose cash is $100.
Look 1 step ahead, giving the move (text, if any) and the value (money, if any):
  Score by Acme's cash.
  Option "leak":
    Log "nope".
  Search at most 10 states.
'''
        with self.assertRaises(EnglishError):
            compile_source(file_source)

        model_source = '''A company has a cash (USD).
To consult a prompt (text):
  Ask the model prompt and let n (number) be the reply.
There is a company called Acme whose cash is $100.
Look 1 step ahead, giving the move (text, if any) and the value (money, if any):
  Score by Acme's cash.
  Option "ask":
    Consult "Pick".
  Search at most 10 states.
'''
        with self.assertRaisesRegex(EnglishError, "model or judge"):
            compile_source(model_source)

    def test_private_field_in_horizon_score_marks_outputs_protected(self):
        source = '''A vault has a private balance (USD).
There is a vault called Safe whose balance is $100.
Look 1 step ahead, giving the move (text, if any) and the value (money, if any):
  Score by Safe's balance.
  Option "hold" does nothing.
  Search at most 10 states.
If the value is not nothing:
  Write "{the value}" to the file "/tmp/horizon_private_leak.txt".
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_validation_rejects_invalid_stateful_horizon_clauses(self):
        bad_cases = [
            '''A box has a count (number).
There is a box called Item whose count is 1.
Look 11 steps ahead, giving the move (text, if any) and the value (number, if any):
  Score by Item's count.
  Option "wait" does nothing.
  Search at most 10 states.
''',
            '''A box has a count (number).
There is a box called Item whose count is 1.
Look 2 steps ahead, giving the move (text, if any) and the value (number, if any):
  Score by Item's count.
  Option "wait" does nothing.
''',
            '''A box has a count (number).
There is a box called Item whose count is 1.
Look 2 steps ahead, giving the move (text, if any) and the value (number, if any):
  Option "wait" does nothing.
  Search at most 10 states.
''',
            '''A box has a count (USD).
There is a box called Item whose count is $1.
Look 2 steps ahead, giving the move (text, if any) and the value (number, if any):
  Score by Item's count.
  Option "wait" does nothing.
  Search at most 10 states.
''',
            '''A box has a count (number).
There is a box called Item whose count is 1.
Look 2 steps ahead, giving the move (text, if any) and the value (number, if any):
  Score by Item's count.
  Option "wait" does nothing.
  Use "ghost" at most 1 time.
  Search at most 10 states.
''',
        ]
        for bad in bad_cases:
            with self.assertRaises(EnglishError):
                compile_source(bad)


class RememberedHistoryTests(unittest.TestCase):
    def test_paths_that_leave_different_histories_are_not_treated_as_the_same(self):
        from englishscript import _horizon
        source = '''A lamp has a power (number).
There is a lamp called Desk whose power is 0.
Look 2 steps ahead, giving the next action (text, if any) and the score (number, if any):
  Option "brighten":
    Add 1 to Desk's power.
  Option "dim":
    Subtract 1 from Desk's power.
  Score by Desk's power.
  Search at most {} states.
Say score.
'''
        original, counter = _horizon._remembered, iter(range(1000))
        _horizon._remembered = lambda world: next(counter)
        try:
            with self.assertRaisesRegex(EnglishError, "state limit"):
                compile_source(source.format(6)).run(out=lambda _: None)
        finally:
            _horizon._remembered = original
        output = []
        compile_source(source.format(6)).run(out=output.append)
        self.assertEqual(output, ["2"])


if __name__ == "__main__":
    unittest.main()
