import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript._distributions import (
    DiscreteDistribution,
    DiscreteUniformSumDistribution,
    EmpiricalChance,
    MixtureDistribution,
    NormalDistribution,
    UniformDistribution,
    distribution_quantile_upper,
    independent_sum,
    mixture,
    probability_at_most,
)


class NormalMixtureTests(unittest.TestCase):
    def test_finite_normal_mixture_evaluates_with_sound_outward_bounds(self):
        source = '''EnglishScript 1.25.
Let normal_day be Normal(30 minutes, 5 minutes).
Let storm_day be Normal(50 minutes, 10 minutes).
If P(Mixture(normal_day at 60%, storm_day at 40%), 60 minutes) >= 85%:
  Say "on time".
Otherwise:
  Say "late".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["on time"])

    def test_far_apart_normal_mixture_uses_sound_tail_bounds(self):
        left = NormalDistribution(0, 1, "minutes")
        right = NormalDistribution(500, 1, "minutes")
        combined = mixture((left, right), (Fraction(1, 2), Fraction(1, 2)))
        interval = probability_at_most(combined, 500, "minutes")
        self.assertGreater(interval.lower, Fraction(74, 100))
        self.assertLessEqual(interval.lower, interval.upper)
        self.assertLessEqual(interval.upper, Fraction(76, 100))

        source = '''EnglishScript 1.25.
If P(Mixture(Normal(0 minutes, 1 minute) at 50%, Normal(500 minutes, 1 minute) at 50%), 500 minutes) >= 74%:
  Say "holds".
Otherwise:
  Say "misses".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["holds"])

    def test_discrete_plus_normal_forms_exact_shifted_normal_mixture(self):
        source = '''EnglishScript 1.25.
Let delay be Discrete(0 minutes at 60%, 15 minutes at 40%).
Let transit be Normal(30 minutes, 5 minutes).
If P(independent sum of delay and transit, 55 minutes) >= 90%:
  Say "safe".
Otherwise:
  Say "risky".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["safe"])

        delay = DiscreteDistribution((0, 15), (Fraction(3, 5), Fraction(2, 5)), "minutes")
        transit = NormalDistribution(30, 5, "minutes")
        combined = independent_sum(delay, transit)
        self.assertIsInstance(combined, MixtureDistribution)
        self.assertEqual(len(combined.components), 2)
        self.assertEqual(combined.weights, (Fraction(3, 5), Fraction(2, 5)))
        self.assertEqual(combined.components[0].mean, Fraction(30))
        self.assertEqual(combined.components[1].mean, Fraction(45))

    def test_find_supports_normal_mixtures_and_certifies_bound(self):
        source = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 120 minutes) where:
  P(Mixture(Normal(30 minutes, 5 minutes) at 60%, Normal(50 minutes, 10 minutes) at 40%), 120 minutes - departure) >= 90%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        output = []
        world = compile_source(source).run(out=output.append)
        departure = world.globals.vars["departure"]
        combined = mixture(
            (NormalDistribution(1800, 300, "time"), NormalDistribution(3000, 600, "time")),
            (Fraction(3, 5), Fraction(2, 5)),
        )
        interval = probability_at_most(combined, Fraction(7200) - departure, "time")
        self.assertGreaterEqual(interval.lower, Fraction(9, 10))
        self.assertLess(interval.upper, Fraction(91, 100))

    def test_find_supports_discrete_plus_normal_uniform_and_discrete_uniform(self):
        discrete_normal_src = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 120 minutes) where:
  P(independent sum of Discrete(0 minutes at 50%, 10 minutes at 50%) and Normal(30 minutes, 5 minutes), 120 minutes - departure) >= 95%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        world = compile_source(discrete_normal_src).run(out=lambda _text: None)
        departure = world.globals.vars["departure"]
        combined = independent_sum(
            DiscreteDistribution((0, 600), (Fraction(1, 2), Fraction(1, 2)), "time"),
            NormalDistribution(1800, 300, "time"),
        )
        self.assertGreaterEqual(
            probability_at_most(combined, Fraction(7200) - departure, "time").lower,
            Fraction(95, 100),
        )

        uniform_100 = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 100 minutes) where:
  P(Uniform(20 minutes, 40 minutes), 100 minutes - departure) >= 100%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        world_u = compile_source(uniform_100).run(out=lambda _text: None)
        self.assertEqual(world_u.globals.vars["departure"], Fraction(3600))

        discrete_uniform = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 100 minutes) where:
  P(independent sum of Discrete(0 minutes at 50%, 10 minutes at 50%) and Uniform(20 minutes, 30 minutes), 100 minutes - departure) >= 90%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        world_du = compile_source(discrete_uniform).run(out=lambda _text: None)
        du_dist = independent_sum(
            DiscreteDistribution((0, 600), (Fraction(1, 2), Fraction(1, 2)), "time"),
            UniformDistribution(1200, 1800, "time"),
        )
        self.assertGreaterEqual(
            probability_at_most(du_dist, Fraction(6000) - world_du.globals.vars["departure"], "time").lower,
            Fraction(9, 10),
        )

    def test_find_refuses_100_percent_on_unbounded_normal_mixture(self):
        source = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 120 minutes) where:
  P(Mixture(Normal(30 minutes, 5 minutes) at 60%, Normal(50 minutes, 10 minutes) at 40%), 120 minutes - departure) >= 100%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        with self.assertRaisesRegex(EnglishError, "only linear rules"):
            compile_source(source).run(out=lambda _text: None)

    def test_shared_sources_are_refused_across_mixtures_aliases_and_nested_sums(self):
        via_mixture = '''EnglishScript 1.25.
Let leg be Normal(20 minutes, 3 minutes).
Let other be Normal(30 minutes, 4 minutes).
If P(independent sum of Mixture(leg at 50%, other at 50%) and leg, 80 minutes) >= 50%:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "share a source"):
            compile_source(via_mixture).run(out=lambda _text: None)

        via_nested = '''EnglishScript 1.25.
Let base be Normal(20 minutes, 3 minutes).
Let delay be Discrete(0 minutes at 50%, 10 minutes at 50%).
If P(independent sum of (independent sum of base and delay) and base, 80 minutes) >= 50%:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "share a source"):
            compile_source(via_nested).run(out=lambda _text: None)

        via_alias = '''EnglishScript 1.25.
Let leg be Normal(20 minutes, 3 minutes).
Let alias be leg.
If P(independent sum of leg and alias, 60 minutes) >= 50%:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "share a source"):
            compile_source(via_alias).run(out=lambda _text: None)

        leg = NormalDistribution(20, 3, "minutes")
        other = NormalDistribution(30, 4, "minutes")
        zero_weighted = mixture((leg, other), (Fraction(0), Fraction(1)))
        with self.assertRaisesRegex(ValueError, "share a source"):
            independent_sum(zero_weighted, leg)

    def test_epistemological_firewall_blocks_judge_chances_in_mixtures_and_sums(self):
        judge_weight = '''EnglishScript 1.25.
Judge "storm?" about "today" and let p (percent) be the chance.
If P(Mixture(Normal(30 minutes, 5 minutes) at p, Normal(50 minutes, 10 minutes) at 40%), 60 minutes) >= 85%:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(judge_weight)

        judge_component = '''EnglishScript 1.25.
Judge "storm?" about "today" and let p (percent) be the chance.
If P(Mixture(p at 50%, Normal(50 minutes, 10 minutes) at 50%), 60 minutes) >= 85%:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(judge_component)

        judge_rhs = '''EnglishScript 1.25.
Judge "storm?" about "today" and let p (percent) be the chance.
If P(Normal(30 minutes, 5 minutes), 40 minutes) >= p:
  Say "bad".
'''
        with self.assertRaisesRegex(EnglishError, "explicit percentage threshold"):
            compile_source(judge_rhs)

        judge_discrete = '''EnglishScript 1.25.
Judge "storm?" about "today" and let p (percent) be the chance.
Let d be Discrete(p at 100%).
'''
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(judge_discrete)

        with self.assertRaisesRegex(TypeError, "empirical Judge chance"):
            mixture((EmpiricalChance(Fraction(1, 2), "judge"), NormalDistribution(1, 1)), (Fraction(1, 2), Fraction(1, 2)))

    def test_invalid_mixture_weights_and_units_are_refused(self):
        bad_sum = '''EnglishScript 1.25.
Say P(Mixture(Normal(10, 2) at 60%, Normal(20, 2) at 60%), 15) >= 50%.
'''
        with self.assertRaisesRegex(EnglishError, "sum exactly to 100%"):
            compile_source(bad_sum)

        bad_units = '''EnglishScript 1.25.
Say P(Mixture(Normal(10 minutes, 2 minutes) at 50%, Normal(20, 2) at 50%), 15 minutes) >= 50%.
'''
        with self.assertRaisesRegex(EnglishError, "same time unit"):
            compile_source(bad_units)

    def test_prover_does_not_falsely_prove_false_probability_statement(self):
        source = '''EnglishScript 1.25.
In every case, P(Mixture(Normal(30 minutes, 5 minutes) at 60%, Normal(50 minutes, 10 minutes) at 40%), 30 minutes) >= 90%.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_quantile_bound_handles_degenerate_normal_and_bounded_mixtures(self):
        degenerate = mixture(
            (NormalDistribution(10, 0, "minutes"), NormalDistribution(20, 0, "minutes")),
            (Fraction(1, 2), Fraction(1, 2)),
        )
        self.assertEqual(distribution_quantile_upper(degenerate, Fraction(1, 2)), Fraction(10))
        self.assertEqual(distribution_quantile_upper(degenerate, Fraction(1)), Fraction(20))

        normal_plus_uniform_mix = mixture(
            (NormalDistribution(30, 5, "minutes"), UniformDistribution(10, 20, "minutes")),
            (Fraction(1, 2), Fraction(1, 2)),
        )
        bound = distribution_quantile_upper(normal_plus_uniform_mix, Fraction(9, 10))
        self.assertGreaterEqual(probability_at_most(normal_plus_uniform_mix, bound, "minutes").lower, Fraction(9, 10))

        with self.assertRaises(TypeError):
            independent_sum(
                DiscreteUniformSumDistribution((0, 5), (Fraction(1, 2), Fraction(1, 2)), ((0, 10),), "minutes"),
                NormalDistribution(10, 2, "minutes"),
            )


FIND = """EnglishScript 1.25.
{setup}Find a departure (time between 0 minutes and 120 minutes) where:
  {rule}.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
"""


class NamedDistributionInFindTests(unittest.TestCase):
    def departure(self, setup, rule):
        output = []
        compile_source(FIND.format(setup=setup, rule=rule)).run(out=output.append)
        return output

    def test_a_named_distribution_finds_the_same_answer_as_one_written_in_place(self):
        rule = "P({}, 120 minutes - departure) >= 95%"
        for distribution in ("Normal(30 minutes, 5 minutes)", "Uniform(30 minutes, 40 minutes)",
                             "Discrete(30 minutes at 50%, 40 minutes at 50%)",
                             "Mixture(Normal(30 minutes, 5 minutes) at 60%, Normal(50 minutes, 10 minutes) at 40%)"):
            with self.subTest(distribution):
                named = self.departure(f"Let commute be {distribution}.\n", rule.format("commute"))
                self.assertEqual(named, self.departure("", rule.format(distribution)))

    def test_a_rule_that_find_cannot_use_is_refused_rather_than_unsatisfiable(self):
        for rule in ('the length of "{departure}" is at least 1', "P(Normal(5 minutes, departure), 9 minutes) >= 50%"):
            with self.subTest(rule), self.assertRaisesRegex(EnglishError, "only linear rules"):
                self.departure("", rule)


if __name__ == "__main__":
    unittest.main()
