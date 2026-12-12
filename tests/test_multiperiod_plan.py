import unittest

from englishscript._horizon import HorizonError, MacroAction, StateSpec, Transition, explore_horizon
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class MultiperiodPlanTests(unittest.TestCase):
    def test_action_limit_composes_across_all_periods(self):
        states = {
            "start": StateSpec(True),
            "ready": StateSpec(True),
            "done": StateSpec(True, terminal=True),
        }
        actions = {
            "work": MacroAction({
                "start": Transition("ready", 3, "work creates a ready state"),
                "ready": Transition("ready", 3, "work adds three more units"),
            }),
            "finish": MacroAction({"ready": Transition("done", 1, "finishing preserves the work")}),
        }
        plan = explore_horizon(states, "start", actions, 3, action_limits={"work": 1})
        self.assertEqual(plan.status, "complete")
        self.assertEqual(plan.first_action, "work")
        self.assertEqual(plan.total_reward, 4)
        self.assertEqual([step.action for step in plan.evidence], ["work", "finish"])
        self.assertEqual(plan.stopping_condition, "terminal")

    def test_receding_horizon_accounts_for_action_consumed_in_prior_period(self):
        states = {
            "start": StateSpec(True),
            "ready": StateSpec(True),
            "done": StateSpec(True, terminal=True),
        }
        actions = {
            "invest": MacroAction({
                "start": Transition("ready", 0, "investment creates capacity"),
                "ready": Transition("done", 10, "a second investment pays off"),
            }),
        }
        first_period = explore_horizon(states, "start", actions, 1, action_limits={"invest": 1})
        self.assertEqual(first_period.first_action, "invest")
        next_period = explore_horizon(
            states, "ready", actions, 1,
            action_limits={"invest": 1}, already_used={"invest": 1},
        )
        self.assertEqual(next_period.status, "blocked")
        self.assertIsNone(next_period.first_action)
        self.assertIsNone(next_period.total_reward)
        without_prior_use = explore_horizon(states, "ready", actions, 1, action_limits={"invest": 1})
        self.assertEqual(without_prior_use.first_action, "invest")

    def test_source_can_declare_action_limits_and_prior_use(self):
        source = '''EnglishScript 1.36.
Look 2 steps ahead from "start", giving the first action (text, if any) and the total reward (number, if any):
  State "start" is safe.
  State "ready" is safe.
  State "done" is safe and terminal.
  "work" takes "start" to "ready" and earns 3 because "creates readiness".
  "work" takes "ready" to "ready" and earns 3 because "adds more work".
  "finish" takes "ready" to "done" and earns 1 because "reaches the terminal state".
  Use "work" at most 1 time.
  Search at most 100 states.
Say "Next: {first action}; total: {total reward}".
Look 1 step ahead from "ready", giving the later action (text, if any) and the later reward (number, if any):
  State "ready" is safe.
  State "done" is safe and terminal.
  "work" takes "ready" to "done" and earns 10 because "the second investment pays off".
  Use "work" at most 1 time.
  Already used "work" 1 time.
  Search at most 100 states.
Say "Later: {later action}; total: {later reward}".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["Next: work; total: 4", "Later: nothing; total: nothing"])

    def test_source_rejects_action_limit_without_a_declared_action_and_excess_prior_use(self):
        source = '''EnglishScript 1.36.
Look 1 step ahead from "start", giving the first action (text, if any) and the total reward (number, if any):
  State "start" is safe.
  State "done" is safe and terminal.
  "finish" takes "start" to "done" and earns 1 because "finishes".
  Use "missing" at most 1 time.
  Search at most 10 states.
'''
        with self.assertRaisesRegex(EnglishError, "undeclared action"):
            compile_source(source)
        source = source.replace('Use "missing" at most 1 time.', 'Use "finish" at most 1 time.\n  Already used "finish" 2 times.')
        with self.assertRaisesRegex(EnglishError, "(?i)already-used count"):
            compile_source(source)

    def test_api_rejects_limits_outside_horizon_and_unbounded_prior_use(self):
        states = {"start": StateSpec(True), "done": StateSpec(True, terminal=True)}
        actions = {"finish": MacroAction({"start": Transition("done", 1, "finishes")})}
        with self.assertRaisesRegex(HorizonError, "from 0 to the horizon"):
            explore_horizon(states, "start", actions, 1, action_limits={"finish": 2})
        with self.assertRaisesRegex(HorizonError, "needs an action-use limit"):
            explore_horizon(states, "start", actions, 1, already_used={"finish": 1})


if __name__ == "__main__":
    unittest.main()
