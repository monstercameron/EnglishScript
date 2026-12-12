import unittest
from fractions import Fraction

from englishscript._horizon import MacroAction, StateSpec, Transition, explore_horizon


class HorizonMemoizationTests(unittest.TestCase):
    def test_converged_state_keeps_distinct_prior_action_use(self):
        states = {
            "start": StateSpec(True),
            "left": StateSpec(True),
            "right": StateSpec(True),
            "join": StateSpec(True),
            "done": StateSpec(True, terminal=True),
        }
        actions = {
            "alpha": MacroAction({"start": Transition("left", 0, "takes the left route")}),
            "beta": MacroAction({"start": Transition("right", 0, "takes the right route")}),
            "epsilon": MacroAction({
                "left": Transition("join", 0, "left route uses epsilon"),
                "join": Transition("done", 100, "unused epsilon completes the plan"),
            }),
            "gamma": MacroAction({"right": Transition("join", 0, "right route avoids epsilon")}),
        }

        plan = explore_horizon(states, "start", actions, 3, action_limits={"epsilon": 1})

        self.assertEqual(plan.status, "complete")
        self.assertEqual(plan.first_action, "beta")
        self.assertEqual(plan.total_reward, Fraction(100))
        self.assertEqual([step.action for step in plan.evidence], ["beta", "gamma", "epsilon"])

    def test_cycle_ends_at_horizon_with_exact_reward_and_node_bound(self):
        states = {"loop": StateSpec(True)}
        actions = {
            "repeat": MacroAction({"loop": Transition("loop", Fraction(1, 7), "one exact gain per step")})
        }

        plan = explore_horizon(states, "loop", actions, 10)

        self.assertEqual(plan.status, "complete")
        self.assertEqual(plan.total_reward, Fraction(10, 7))
        self.assertEqual(len(plan.evidence), 10)
        self.assertEqual(plan.stopping_condition, "horizon")
        self.assertEqual(plan.nodes_expanded, 11)

        limited = explore_horizon(states, "loop", actions, 10, max_nodes=10)
        self.assertEqual(limited.status, "unknown")
        self.assertIsNone(limited.first_action)
        self.assertIsNone(limited.total_reward)
        self.assertEqual(limited.evidence, ())
        self.assertEqual(limited.nodes_expanded, 10)


if __name__ == "__main__":
    unittest.main()
