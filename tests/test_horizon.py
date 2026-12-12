import unittest
from fractions import Fraction

from englishscript._distributions import EmpiricalChance
from englishscript._horizon import MAX_NODES, HorizonError, MacroAction, StateSpec, Transition, explore_horizon
from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import EnglishError
from englishscript.runtime import Env, World


class HorizonTests(unittest.TestCase):
    SOURCE = '''EnglishScript 1.36.
Look 2 steps ahead from "start", giving the first action (text, if any) and the total reward (number, if any):
  State "start" is safe.
  State "trap" is safe.
  State "safe middle" is safe.
  State "hole" is unsafe.
  State "done" is safe and terminal.
  State "done" has terminal reward 0.
  "risk" takes "start" to "trap" and earns 100 because "large immediate reward".
  "safe route" takes "start" to "safe middle" and earns 1 because "small safe reward".
  "blocked continuation" takes "trap" to "hole" and earns 0 because "continuation violates safety".
  "finish" takes "safe middle" to "done" and earns 0 because "reaches the terminal state".
  Search at most 100 states.
Say "Next: {first action}; total: {total reward}".
'''

    def delayed_model(self):
        return (
            {"start": StateSpec(True), "ready": StateSpec(True), "done": StateSpec(True, terminal=True)},
            "start",
            {
                "coast": MacroAction({"start": Transition("start", 0, "coasting preserves the current state")}),
                "invest": MacroAction({"start": Transition("ready", 0, "the setup action creates a ready state")}),
                "harvest": MacroAction({"ready": Transition("done", 10, "the ready state yields ten units")}),
            },
        )

    def test_source_plans_can_coexist_with_named_outputs_and_singular_step(self):
        second = '''Look 1 step ahead from "begin", giving the alternate choice (text, if any) and the alternate value (number, if any):
  State "begin" is safe.
  State "end" is safe and terminal.
  "go" takes "begin" to "end" and earns 2 because "reaches the end".
  Search at most 10 states.
Say "Alternate: {alternate choice}; value: {alternate value}".
'''
        output = []
        program = compile_source(self.SOURCE + second)
        program.run(out=output.append)
        self.assertEqual(output, ["Next: safe route; total: 1", "Alternate: go; value: 2"])
        types = {name: detail["type"] for kind, name, _of, _line, _col, _width, detail
                 in program.compiler.defined if kind == "variable"}
        self.assertEqual(types["alternate choice"], "text, if any")
        self.assertEqual(types["alternate value"], "number, if any")

    def test_source_rejects_terminal_outgoing_rows_contradictions_and_bad_limits(self):
        outgoing = self.SOURCE.replace(
            '  "risk" takes "start" to "trap" and earns 100 because "large immediate reward".\n',
            '  "risk" takes "done" to "trap" and earns 100 because "leaves a terminal".\n')
        with self.assertRaisesRegex(EnglishError, "cannot leave terminal"):
            compile_source(outgoing)
        contradictory = self.SOURCE.replace(
            '  State "start" is safe.\n',
            '  State "start" is safe.\n  State "start" is unsafe.\n')
        with self.assertRaisesRegex(EnglishError, "contradictory safety"):
            compile_source(contradictory)
        missing_evidence = self.SOURCE.replace(
            ' because "small safe reward"', '')
        with self.assertRaisesRegex(EnglishError, "written evidence"):
            compile_source(missing_evidence)
        bad_limit = self.SOURCE.replace("Search at most 100 states.", "Search at most 2001 states.")
        with self.assertRaisesRegex(EnglishError, "search node limit"):
            compile_source(bad_limit)

    def test_source_rejects_blank_model_names_and_evidence_on_the_row(self):
        cases = (
            (self.SOURCE.replace("large immediate reward", "   "), "written evidence", '"risk" takes'),
            (self.SOURCE.replace('"trap"', '"  "'), "nonempty text name", 'State "  "'),
            (self.SOURCE.replace('"risk"', '"   "'), "nonempty text name", '"   " takes'),
        )
        for source, expected, child_prefix in cases:
            with self.subTest(expected=expected, child_prefix=child_prefix):
                with self.assertRaisesRegex(EnglishError, expected) as caught:
                    compile_source(source)
                self.assertIsNotNone(caught.exception.line)
                self.assertIn(child_prefix, caught.exception.line.text)

    def test_source_rejects_nested_rows_at_the_parent_line(self):
        source = self.SOURCE.replace(
            '  State "start" is safe.\n',
            '  State "start" is safe:\n    Say "not a transition".\n')
        with self.assertRaisesRegex(EnglishError, "cannot contain nested steps") as caught:
            compile_source(source)
        self.assertIsNotNone(caught.exception.line)

    def test_source_plan_returns_safe_first_action_and_typed_values(self):
        program = compile_source(self.SOURCE)
        output = []
        world = program.run(out=output.append)
        self.assertEqual(output, ["Next: safe route; total: 1"])
        self.assertEqual(world.external_spend, {})
        types = {name: detail["type"] for kind, name, _of, _line, _col, _width, detail
                 in program.compiler.defined if kind == "variable"}
        self.assertEqual(types["first action"], "text, if any")
        self.assertEqual(types["total reward"], "number, if any")

    def test_blocked_source_plan_has_no_recommended_action_or_reward(self):
        source = self.SOURCE.replace(
            '  "safe route" takes "start" to "safe middle" and earns 1 because "small safe reward".\n',
            '')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["Next: nothing; total: nothing"])

    def test_source_plan_is_opaque_to_prover(self):
        source = self.SOURCE + "In every case, the total reward is 1.\n"
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"])

    def test_source_exhaustion_stores_no_partial_results(self):
        source = self.SOURCE.replace("Search at most 100 states.", "Search at most 1 state.")
        program = compile_source(source)
        world = World(testing=True)
        env = Env(None, world)
        with self.assertRaisesRegex(EnglishError, "no result was stored"):
            program.steps[0](env)
        self.assertEqual(env.vars, {})

    def test_delayed_benefit_is_invisible_to_one_step_but_found_at_depth_two(self):
        states, initial, actions = self.delayed_model()
        one = explore_horizon(states, initial, actions, 1)
        self.assertEqual(one.first_action, "coast")
        self.assertEqual(one.total_reward, 0)
        self.assertEqual(one.stopping_condition, "horizon")
        two = explore_horizon(states, initial, actions, 2)
        self.assertEqual(two.status, "complete")
        self.assertEqual(two.first_action, "invest")
        self.assertEqual(two.total_reward, 10)
        self.assertEqual(two.stopping_condition, "terminal")
        self.assertEqual([step.action for step in two.evidence], ["invest", "harvest"])
        self.assertEqual(two.evidence[0].evidence, "the setup action creates a ready state")
        self.assertIn("declared deterministic", two.conditional_on)

    def test_ties_use_action_names_not_mapping_insertion_order(self):
        states = {"start": StateSpec(True), "done": StateSpec(True, terminal=True)}
        actions = {
            "zeta": MacroAction({"start": Transition("done", 3, "zeta evidence")}),
            "alpha": MacroAction({"start": Transition("done", 3, "alpha evidence")}),
        }
        forward = explore_horizon(states, "start", actions, 1)
        reverse = explore_horizon(states, "start", dict(reversed(tuple(actions.items()))), 1)
        self.assertEqual(forward.first_action, "alpha")
        self.assertEqual(reverse.first_action, "alpha")

    def test_unsafe_transition_is_pruned_even_with_a_larger_reward(self):
        states = {"start": StateSpec(True), "safe end": StateSpec(True, terminal=True), "bankrupt": StateSpec(False)}
        actions = {
            "safe": MacroAction({"start": Transition("safe end", 2, "keeps the reserve positive")}),
            "risky": MacroAction({"start": Transition("bankrupt", 100, "violates the reserve rule")}),
        }
        plan = explore_horizon(states, "start", actions, 1)
        self.assertEqual(plan.first_action, "safe")
        self.assertEqual(plan.total_reward, 2)
        self.assertEqual(plan.pruned_unsafe, 1)

    def test_lucrative_dead_end_loses_to_a_complete_low_value_safe_path(self):
        states = {
            "start": StateSpec(True),
            "trap": StateSpec(True),
            "safe middle": StateSpec(True),
            "hole": StateSpec(False),
            "done": StateSpec(True, terminal=True),
        }
        actions = {
            "risk": MacroAction({"start": Transition("trap", 100, "large immediate reward")}),
            "safe route": MacroAction({"start": Transition("safe middle", 1, "small immediate reward")}),
            "blocked continuation": MacroAction({"trap": Transition("hole", 0, "all continuations breach safety")}),
            "finish": MacroAction({"safe middle": Transition("done", 0, "reaches explicit terminal")}),
        }
        plan = explore_horizon(states, "start", actions, 2)
        self.assertEqual(plan.status, "complete")
        self.assertEqual(plan.first_action, "safe route")
        self.assertEqual(plan.total_reward, 1)
        self.assertEqual([step.action for step in plan.evidence], ["safe route", "finish"])
        blocked = explore_horizon(
            {"start": StateSpec(True), "hole": StateSpec(False)},
            "start",
            {"risk": MacroAction({"start": Transition("hole", 100, "unsafe continuation")})},
            2,
        )
        self.assertEqual(blocked.status, "blocked")
        self.assertIsNone(blocked.first_action)
        self.assertIsNone(blocked.total_reward)

    def test_explicit_terminal_can_end_before_the_full_horizon(self):
        states = {"start": StateSpec(True), "done": StateSpec(True, terminal=True)}
        actions = {"finish": MacroAction({"start": Transition("done", 4, "reaches the terminal state")})}
        plan = explore_horizon(states, "start", actions, 5)
        self.assertEqual(plan.status, "complete")
        self.assertEqual(plan.first_action, "finish")
        self.assertEqual(plan.total_reward, 4)
        self.assertEqual(len(plan.evidence), 1)
        self.assertEqual(plan.stopping_condition, "terminal")

    def test_node_budget_returns_unknown_without_partial_preview(self):
        states, initial, actions = self.delayed_model()
        plan = explore_horizon(states, initial, actions, 2, max_nodes=1)
        self.assertEqual(plan.status, "unknown")
        self.assertIsNone(plan.first_action)
        self.assertIsNone(plan.total_reward)
        self.assertEqual(plan.evidence, ())
        self.assertEqual(plan.nodes_expanded, 1)

    def test_rewards_are_exact_and_empirical_judgements_are_refused(self):
        states = {"start": StateSpec(True), "done": StateSpec(True, terminal=True)}
        action = MacroAction({"start": Transition("done", Fraction(1, 3), "exact reward")})
        plan = explore_horizon(states, "start", {"act": action}, 1)
        self.assertEqual(plan.total_reward, Fraction(1, 3))
        bad = MacroAction({"start": Transition("done", EmpiricalChance(Fraction(1, 2), "Judge"), "opinion")})
        with self.assertRaisesRegex(HorizonError, "empirical Judge"):
            explore_horizon(states, "start", {"act": bad}, 1)
        with self.assertRaisesRegex(HorizonError, "exact"):
            explore_horizon(states, "start", {"act": MacroAction({
                "start": Transition("done", 0.5, "float")})}, 1)

    def test_limits_and_explicit_tables_are_enforced(self):
        states = {"start": StateSpec(True), "done": StateSpec(True, terminal=True)}
        action = MacroAction({"start": Transition("done", 1, "one step")})
        with self.assertRaisesRegex(HorizonError, "horizon"):
            explore_horizon(states, "start", {"act": action}, 11)
        too_many = {f"action {index}": action for index in range(9)}
        with self.assertRaisesRegex(HorizonError, "8"):
            explore_horizon(states, "start", too_many, 1)
        with self.assertRaisesRegex(HorizonError, "explicit transition"):
            explore_horizon(states, "start", {"callable": lambda state: state}, 1)
        with self.assertRaisesRegex(HorizonError, "written evidence"):
            explore_horizon(states, "start", {"act": MacroAction({
                "start": Transition("done", 1, "")})}, 1)
        with self.assertRaisesRegex(HorizonError, "undeclared state"):
            explore_horizon(states, "start", {"act": MacroAction({
                "start": Transition("missing", 1, "bad target")})}, 1)
        with self.assertRaisesRegex(HorizonError, "written evidence"):
            explore_horizon(states, "start", {"act": MacroAction({
                "start": Transition("done", 1, "")})}, 1)
        with self.assertRaisesRegex(HorizonError, "node limit"):
            explore_horizon(states, "start", {"act": action}, 1, max_nodes=0)
        with self.assertRaisesRegex(HorizonError, "node limit"):
            explore_horizon(states, "start", {"act": action}, 1, max_nodes=MAX_NODES + 1)
        with self.assertRaisesRegex(HorizonError, "cannot also be unsafe"):
            explore_horizon({"start": StateSpec(False, terminal=True)}, "start", {"act": action}, 1)

    def test_initially_unsafe_state_returns_no_recommendation(self):
        plan = explore_horizon(
            {"start": StateSpec(False), "done": StateSpec(True, terminal=True)},
            "start", {"act": MacroAction({"start": Transition("done", 1, "a valid transition")})}, 1)
        self.assertEqual(plan.status, "unsafe initial state")
        self.assertIsNone(plan.first_action)
        self.assertIsNone(plan.total_reward)


if __name__ == "__main__":
    unittest.main()
