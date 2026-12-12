import unittest
from fractions import Fraction

from englishscript._allowance import AllowanceFrame, ExecutionProfile, reserve_call
from englishscript._distributions import EmpiricalChance
from englishscript._information import DiagnosticTest, InformationError, assess_information, reserve_information_cost
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript.runtime import Env, World


class InformationTests(unittest.TestCase):
    SOURCE = '''EnglishScript 1.36.
Within an allowance of $0.02:
  Plan investigations, giving the next question (text, if any) and the expected gain (money):
    The prior for "danger" is 50%.
    The prior for "safe" is 50%.
    "act" earns $1 under "danger".
    "act" earns -$4 under "safe".
    "wait" earns $0 under "danger".
    "wait" earns $0 under "safe".
    "probe one" costs $0.01.
    "probe two" costs $0.01.
    "positive" has a 70% chance under "danger" when "probe one".
    "negative" has a 30% chance under "danger" when "probe one".
    "positive" has a 30% chance under "safe" when "probe one".
    "negative" has a 70% chance under "safe" when "probe one".
    "positive" has a 70% chance under "danger" when "probe two".
    "negative" has a 30% chance under "danger" when "probe two".
    "positive" has a 30% chance under "safe" when "probe two".
    "negative" has a 70% chance under "safe" when "probe two".
    Assume results are conditionally independent given the cause.
    Consider up to 2 questions.
    Search at most 1000 states.
  Say "Next: {next question}; gain: {expected gain}".
'''

    def setUp(self):
        self.priors = {"bearing failure": Fraction(1, 2), "electrical failure": Fraction(1, 2)}
        self.utilities = {
            "replace bearing": {"bearing failure": 10, "electrical failure": -2},
            "replace controller": {"bearing failure": -1, "electrical failure": 8},
        }
        self.tests = {
            "listen for noise": DiagnosticTest(Fraction(1), {
                "grinding": {"bearing failure": Fraction(9, 10), "electrical failure": Fraction(1, 10)},
                "quiet": {"bearing failure": Fraction(1, 10), "electrical failure": Fraction(9, 10)},
            }),
        }

    def test_public_source_plan_is_read_only_and_binds_typed_results(self):
        calls = []
        program = compile_source(self.SOURCE)
        lines = []
        world = program.run(out=lines.append,
                            judges=lambda *args: calls.append(args))
        self.assertEqual(lines, ["Next: probe one; gain: $0.05"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})
        definitions = {name: details["type"] for kind, name, _of, _line, _col, _width, details
                       in program.compiler.defined if kind == "variable"}
        self.assertEqual(definitions["next question"], "text, if any")
        self.assertEqual(definitions["expected gain"], "money")

    def test_public_search_cap_stores_no_partial_results(self):
        lines = self.SOURCE.splitlines()
        unwrapped = [lines[0]] + [line[2:] for line in lines[2:]]
        source = "\n".join(unwrapped).replace("Search at most 1000 states.", "Search at most 1 state.")
        program = compile_source(source)
        world = World(testing=True)
        env = Env(None, world)
        with self.assertRaisesRegex(EnglishError, "no result was stored"):
            program.steps[0](env)
        self.assertEqual(env.vars, {})

    def test_public_plan_outputs_are_not_claimed_by_the_prover(self):
        from englishscript.compiler import prove_source
        lines = self.SOURCE.splitlines()
        unwrapped = [lines[0]] + [line[2:] for line in lines[2:]]
        source = "\n".join(unwrapped) + "\nIn every case, the expected gain is $0.05.\n"
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"])

    def test_public_plan_validates_result_names_and_clause_shape(self):
        reserved = self.SOURCE.replace("giving the next question", "giving the if")
        with self.assertRaisesRegex(EnglishError, "already has a meaning"):
            compile_source(reserved)
        malformed_money = self.SOURCE.replace('"probe one" costs $0.01.', '"probe one" costs $1,00.')
        with self.assertRaisesRegex(EnglishError, "prior, utility, cost"):
            compile_source(malformed_money)
        nested = self.SOURCE.replace(
            '    The prior for "danger" is 50%.\n',
            '    The prior for "danger" is 50%:\n      Say "hidden work".\n')
        with self.assertRaisesRegex(EnglishError, "cannot contain nested steps"):
            compile_source(nested)

    def test_public_plan_requires_an_explicit_finite_node_limit(self):
        source = self.SOURCE.replace("    Search at most 1000 states.\n", "")
        with self.assertRaisesRegex(EnglishError, "finite search limit"):
            compile_source(source)

    def test_public_source_rejects_incomplete_input_and_unstated_dependence(self):
        missing = '    "negative" has a 70% chance under "safe" when "probe two".\n'
        bad_likelihood = self.SOURCE.replace(missing, "")
        with self.assertRaisesRegex(EnglishError, "every declared cause"):
            compile_source(bad_likelihood)
        unstated = self.SOURCE.replace(
            '    Assume results are conditionally independent given the cause.\n', "")
        with self.assertRaisesRegex(EnglishError, "conditional independence"):
            compile_source(unstated)

    def test_public_source_rejects_subcent_expected_money(self):
        source = self.SOURCE.replace("70%", "71%").replace("30%", "29%")
        with self.assertRaisesRegex(EnglishError, "fraction of a cent"):
            compile_source(source).run(out=lambda _line: None)

    def test_exact_evoi_and_observation_posteriors(self):
        plan = assess_information(self.priors, self.utilities, self.tests)
        self.assertEqual(plan.baseline_action, "replace bearing")
        self.assertEqual(plan.baseline_utility, 4)
        self.assertEqual(plan.best_test.name, "listen for noise")
        self.assertEqual(plan.best_test.expected_value, Fraction(79, 20))
        self.assertEqual(plan.best_test.cost, 1)
        self.assertEqual(plan.best_test.net_value, Fraction(59, 20))
        self.assertEqual(plan.best_test.conditional_on, "the declared likelihood model")
        self.assertEqual(plan.best_test.observations[0].probability, Fraction(1, 2))
        self.assertEqual(plan.best_test.observations[0].best_action, "replace bearing")
        self.assertEqual(plan.best_test.observations[1].best_action, "replace controller")

    def test_decision_invariant_investigation_is_skipped_even_if_free(self):
        utilities = {"repair now": {"a": 5, "b": 5}, "wait": {"a": 0, "b": 0}}
        tests = {"irrelevant check": DiagnosticTest(0, {
            "yes": {"a": 1, "b": 0}, "no": {"a": 0, "b": 1},
        })}
        plan = assess_information({"a": Fraction(1, 2), "b": Fraction(1, 2)}, utilities, tests)
        self.assertTrue(plan.tests[0].decision_invariant)
        self.assertEqual(plan.tests[0].expected_value, 0)
        self.assertIsNone(plan.best_test)
        self.assertIn("decision-invariant", plan.stop_reason)

    def test_selects_first_investigation_on_exact_tie_and_stops_nonpositive(self):
        tests = dict(self.tests)
        tests["repeat listening"] = self.tests["listen for noise"]
        plan = assess_information(self.priors, self.utilities, tests)
        self.assertEqual(plan.best_test.name, "listen for noise")
        costly = {"expensive test": DiagnosticTest(10, self.tests["listen for noise"].likelihoods)}
        no_value = assess_information(self.priors, self.utilities, costly)
        self.assertIsNone(no_value.best_test)
        self.assertLessEqual(no_value.tests[0].net_value, 0)

    def test_allowance_excludes_unaffordable_tests_without_dispatch(self):
        plan = assess_information(self.priors, self.utilities, self.tests, allowance=Fraction(1, 2))
        self.assertIsNone(plan.best_test)
        self.assertIn("allowance", plan.stop_reason)
        self.assertFalse(plan.tests[0].affordable)
        self.assertEqual(plan.tests[0].expected_value, Fraction(79, 20))
        world = World(testing=True)
        frame = AllowanceFrame(("named-allowance", "diagnostics"), Fraction(3), "diagnostics")
        world.allowance_stack.append(frame)
        self.assertEqual(reserve_information_cost(world, Fraction(1)), Fraction(1))
        self.assertEqual(world.external_spend[frame.key], Fraction(1))
        with self.assertRaises(EnglishError):
            reserve_information_cost(world, 3)
        self.assertEqual(world.external_spend[frame.key], Fraction(1))

    def test_refuses_empirical_judgements_and_inexact_likelihoods(self):
        empirical = {"a": EmpiricalChance(Fraction(1, 2), "Judge"), "b": Fraction(1, 2)}
        with self.assertRaisesRegex(InformationError, "empirical Judge"):
            assess_information(empirical, {"stay": {"a": 1, "b": 1}}, {})
        bad = {"check": DiagnosticTest(0, {"yes": {"a": 0.5, "b": Fraction(1, 2)},
                                           "no": {"a": Fraction(1, 2), "b": Fraction(1, 2)}})}
        with self.assertRaisesRegex(InformationError, "exact"):
            assess_information({"a": Fraction(1, 2), "b": Fraction(1, 2)},
                               {"stay": {"a": 0, "b": 0}}, bad)
        with self.assertRaisesRegex(InformationError, "exact"):
            assess_information({"a": Fraction(1, 2), "b": Fraction(1, 2)},
                               {"stay": {"a": 0, "b": 0}}, bad, allowance=0)

    def test_enforces_finite_model_bounds_and_complete_tables(self):
        large = {str(index): Fraction(1, 64) for index in range(65)}
        with self.assertRaisesRegex(InformationError, "64"):
            assess_information(large, {"stay": {name: 1 for name in large}}, {})
        with self.assertRaisesRegex(InformationError, "every hypothesis"):
            assess_information(self.priors, self.utilities,
                               {"bad": DiagnosticTest(0, {"yes": {"bearing failure": 1}})})

    def test_two_decision_invariant_probes_can_have_positive_joint_value(self):
        priors = {"danger": Fraction(1, 2), "safe": Fraction(1, 2)}
        utilities = {"act": {"danger": 1, "safe": -4}, "wait": {"danger": 0, "safe": 0}}
        likelihoods = {
            "positive": {"danger": Fraction(7, 10), "safe": Fraction(3, 10)},
            "negative": {"danger": Fraction(3, 10), "safe": Fraction(7, 10)},
        }
        tests = {
            "probe one": DiagnosticTest(Fraction(1, 100), likelihoods),
            "probe two": DiagnosticTest(Fraction(1, 100), likelihoods),
        }
        with self.assertRaisesRegex(InformationError, "conditional independence"):
            assess_information(priors, utilities, tests, depth=2)
        plan = assess_information(priors, utilities, tests, allowance=Fraction(1, 50),
                                  depth=2, conditional_independence=True)
        self.assertTrue(plan.complete)
        self.assertTrue(all(result.decision_invariant for result in plan.tests))
        self.assertIsNotNone(plan.best_policy)
        self.assertEqual(plan.best_test.name, "probe one")
        self.assertEqual(plan.expected_net_value, Fraction(1, 20))
        positive_branch = next(branch for branch in plan.best_policy.branches
                               if branch.observation == "positive")
        self.assertEqual(positive_branch.next_step.test, "probe two")
        negative_branch = next(branch for branch in plan.best_policy.branches
                               if branch.observation == "negative")
        self.assertIsNone(negative_branch.next_step.test)
        def assert_no_repeat(node, seen=()):
            if node.test is None:
                return
            self.assertNotIn(node.test, seen)
            for branch in node.branches:
                assert_no_repeat(branch.next_step, seen + (node.test,))
        assert_no_repeat(plan.best_policy)

    def test_path_allowance_accounts_for_each_experiment(self):
        priors = {"danger": Fraction(1, 2), "safe": Fraction(1, 2)}
        utilities = {"act": {"danger": 1, "safe": -4}, "wait": {"danger": 0, "safe": 0}}
        likelihoods = {
            "positive": {"danger": Fraction(7, 10), "safe": Fraction(3, 10)},
            "negative": {"danger": Fraction(3, 10), "safe": Fraction(7, 10)},
        }
        tests = {name: DiagnosticTest(Fraction(1, 100), likelihoods)
                 for name in ("probe one", "probe two")}
        plan = assess_information(priors, utilities, tests, allowance=Fraction(3, 200),
                                  depth=2, conditional_independence=True)
        self.assertIsNone(plan.best_policy)
        self.assertEqual(plan.expected_net_value, 0)
        self.assertIn("no bounded", plan.stop_reason)

    def test_search_cap_fails_closed_and_depth_is_bounded(self):
        with self.assertRaisesRegex(InformationError, "depth"):
            assess_information(self.priors, self.utilities, self.tests, depth=5)
        plan = assess_information(self.priors, self.utilities, self.tests, max_nodes=1)
        self.assertFalse(plan.complete)
        self.assertIsNone(plan.best_test)
        self.assertIsNone(plan.best_policy)
        self.assertEqual(plan.nodes_expanded, 1)
        self.assertIn("no recommendation is certified", plan.stop_reason)

    def test_core_f4_reservation_uses_captured_allowances(self):
        world = World(testing=True)
        frame = AllowanceFrame(("named-allowance", "captured"), Fraction(1, 100), "captured")
        world.allowance_stack.append(frame)
        def ask():
            return None
        profile = ExecutionProfile(1, 0, 200000, 0)
        def change_allowances(_kind, *_args):
            world.allowance_stack.clear()
            return profile
        ask.f4_profile = change_allowances
        with self.assertRaises(EnglishError):
            reserve_call(world, ask, "question", ())
        self.assertEqual(world.external_spend, {})

    def test_core_f4_nested_reservation_is_also_atomic(self):
        world = World(testing=True)
        outer = AllowanceFrame(("named-allowance", "outer"), Fraction(3), "outer")
        inner = AllowanceFrame(object(), Fraction(1, 2), "inner")
        world.allowance_stack.extend((outer, inner))
        world.external_spend[outer.key] = Fraction(1)
        world.external_spend[inner.key] = Fraction(2, 5)
        before = dict(world.external_spend)
        def ask():
            return None
        ask.f4_profile = ExecutionProfile(1, 0, 200000, 0)
        with self.assertRaises(EnglishError):
            reserve_call(world, ask, "question", ())
        self.assertEqual(world.external_spend, before)

    def test_nested_allowance_reservation_is_atomic(self):
        world = World(testing=True)
        outer = AllowanceFrame(("named-allowance", "outer"), Fraction(3), "outer")
        inner = AllowanceFrame(object(), Fraction(1, 2), "inner")
        world.allowance_stack.extend((outer, inner))
        world.external_spend[outer.key] = Fraction(1)
        world.external_spend[inner.key] = Fraction(2, 5)
        before = dict(world.external_spend)
        with self.assertRaises(EnglishError):
            reserve_information_cost(world, Fraction(1, 5))
        self.assertEqual(world.external_spend, before)


if __name__ == "__main__":
    unittest.main()
