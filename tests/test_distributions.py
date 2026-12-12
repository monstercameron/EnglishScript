import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._distributions import (
    DiscreteDistribution,
    EmpiricalChance,
    NormalDistribution,
    ProbabilityInterval,
    UniformDistribution,
    normal_departure_limit,
    normal_find_comparison,
    normal_quantile_upper,
    probability_at_most,
    AnalyticalProbabilitySym,
)
from englishscript.prover import SCmp, SConst, SVar


class DistributionTests(unittest.TestCase):
    def test_public_find_path_uses_conservative_normal_bound(self):
        source = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 60 minutes) where:
  P(Normal(30 minutes, 5 minutes), 60 minutes - departure) >= 99%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["1,102.0955 seconds"])

    def test_public_syntax_rejects_bad_units_invalid_models_and_empirical_inputs(self):
        bad_unit = '''EnglishScript 1.25.
Say P(Normal(30 minutes, 5 minutes), 1) >= 99%.
'''
        bad_model = '''EnglishScript 1.25.
Say P(Normal(0, -1), 2) >= 99%.
'''
        empirical = '''EnglishScript 1.25.
Judge "Q?" about "x" and let p (percent) be the chance.
Let d be Normal(p, 5%).
Say "done".
'''
        empirical_alias = '''EnglishScript 1.25.
Judge "Q?" about "x" and let p (percent) be the chance.
Let q be p + 0%.
Let d be Normal(q, 5%).
Say "done".
'''
        empirical_field = '''EnglishScript 1.25.
A reading has a risk score (percent).
There is a reading called Sample whose risk score is 50%.
Judge "Q?" about "x" and let p (percent) be the chance.
Set Sample's risk score to p.
Let d be Normal(Sample's risk score, 5%).
Say d.
'''
        with self.assertRaisesRegex(EnglishError, "distribution's time unit"):
            compile_source(bad_unit)
        with self.assertRaisesRegex(EnglishError, "negative standard deviation"):
            compile_source(bad_model)
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(empirical)
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(empirical_alias)
        with self.assertRaisesRegex(EnglishError, "Judge chance is empirical"):
            compile_source(empirical_field)
        impossible = '''EnglishScript 1.25.
Find a departure (time between 0 minutes and 60 minutes) where:
  P(Normal(30 minutes, 5 minutes), 60 minutes - departure) >= 100%.
Maximize the departure.
If none exists:
  Fail because "none".
Say departure.
'''
        with self.assertRaisesRegex(EnglishError, "only linear rules"):
            program = compile_source(impossible)
            program.run(out=lambda _value: None)

    def test_private_distribution_inputs_cannot_reach_judge(self):
        source = '''EnglishScript 1.25.
A parcel has a confidential expected delay (time).
There is a parcel called Delivery whose expected delay is 30 minutes.
Judge "Q?" about P(Normal(Delivery's expected delay, 5 minutes), 45 minutes) and let p (percent) be the chance.
'''
        with self.assertRaisesRegex(EnglishError, "analytical distribution needs verified input"):
            compile_source(source)

    def test_existing_p_names_remain_values_and_math_symbols_still_require_opt_in(self):
        old = compile_source('''EnglishScript 1.24.
Let p be 0.5.
Say p.
''')
        output = []
        old.run(out=output.append)
        self.assertEqual(output, ["0.5"])
        with self.assertRaises(EnglishError):
            compile_source('''EnglishScript 1.24.
Say P(Normal(0, 1), 2) >= 99%.
''')

    def test_distribution_and_probability_values_have_readable_display(self):
        program = compile_source('''EnglishScript 1.25.
Say Normal(1, 2).
Say P(Uniform(0, 2), 1).
''')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["Normal(1, 2) in number", "1/2 analytical lower bound"])

    def test_uniform_and_discrete_probabilities_are_exact(self):
        uniform = UniformDistribution(0, 10, "minutes")
        self.assertEqual(probability_at_most(uniform, 3, "minutes"), ProbabilityInterval(Fraction(3, 10), Fraction(3, 10), "the declared uniform distribution"))
        discrete = DiscreteDistribution((0, 1, 1, 2), (Fraction(1, 4), Fraction(1, 8), Fraction(3, 8), Fraction(1, 4)))
        self.assertEqual(probability_at_most(discrete, 1), ProbabilityInterval(Fraction(3, 4), Fraction(3, 4), "the declared discrete distribution"))

    def test_normal_cdf_bounds_contain_known_values(self):
        normal = NormalDistribution(30, 5, "minutes")
        below_mean = probability_at_most(normal, 30, "minutes")
        one_sigma = probability_at_most(normal, 35, "minutes")
        self.assertEqual((below_mean.lower, below_mean.upper), (Fraction(1, 2), Fraction(1, 2)))
        self.assertLessEqual(Fraction(84, 100), one_sigma.lower)
        self.assertGreaterEqual(Fraction(85, 100), one_sigma.upper)
        self.assertLess(one_sigma.lower, one_sigma.upper)

    def test_certified_quantile_upper_bound_reduces_to_linear_deadline(self):
        quantile = normal_quantile_upper(Fraction(99, 100))
        self.assertGreaterEqual(quantile, Fraction(2326, 1000))
        self.assertLessEqual(quantile, Fraction(2327, 1000))
        self.assertGreaterEqual(probability_at_most(NormalDistribution(0, 1), quantile).lower, Fraction(99, 100))
        limit, proof = normal_departure_limit(60, NormalDistribution(30, 5, "minutes"), Fraction(99, 100), "minutes")
        self.assertGreaterEqual(limit, Fraction(18, 1))
        self.assertLessEqual(limit, Fraction(184, 10))
        self.assertTrue(proof.guarantees_at_least(Fraction(99, 100)))

    def test_linear_lowering_is_only_a_sufficient_normal_probability_comparison(self):
        distribution = NormalDistribution(30, 5, "minutes")
        decision = SVar("departure", "departure", "minutes")
        probability = AnalyticalProbabilitySym(distribution, decision)
        comparison = SCmp(">=", probability, SConst(Fraction(99, 100), "percent"))
        lowered = normal_find_comparison(comparison)
        self.assertEqual(lowered, SCmp(">=", decision, SConst(Fraction(30) + 5 * normal_quantile_upper(Fraction(99, 100)), "minutes")))
        self.assertIsNone(normal_find_comparison(SCmp("<", probability, SConst(Fraction(99, 100), "percent"))))
        self.assertIsNone(normal_find_comparison(SCmp(">=", probability, SConst(Fraction(99, 100), "number"))))

    def test_distribution_parameters_and_probability_bounds_are_checked(self):
        with self.assertRaises(ValueError):
            NormalDistribution(0, -1)
        with self.assertRaises(ValueError):
            UniformDistribution(2, 2)
        with self.assertRaises(ValueError):
            DiscreteDistribution((1, 2), (Fraction(1, 3), Fraction(1, 3)))
        with self.assertRaises(ValueError):
            ProbabilityInterval(Fraction(3, 4), Fraction(1, 2), "model")

    def test_judge_confidence_cannot_enter_analytical_probability(self):
        empirical = EmpiricalChance(Fraction(99, 100), "Judge")
        with self.assertRaisesRegex(TypeError, "not an analytical distribution"):
            probability_at_most(empirical, Fraction(1, 2))
        with self.assertRaisesRegex(TypeError, "cannot model delivery time"):
            normal_departure_limit(60, empirical, Fraction(99, 100))
        with self.assertRaisesRegex(TypeError, "explicit analytical distribution"):
            probability_at_most(Fraction(99, 100), Fraction(1, 2))

    def test_units_are_not_silently_mixed(self):
        normal = NormalDistribution(30, 5, "minutes")
        with self.assertRaisesRegex(TypeError, "does not match"):
            probability_at_most(normal, 45, "hours")
        with self.assertRaisesRegex(TypeError, "does not match"):
            normal_departure_limit(60, normal, Fraction(99, 100), "hours")

    def test_confidence_range_is_open_at_one(self):
        for confidence in (0, 1, Fraction(-1, 10), Fraction(11, 10)):
            with self.subTest(confidence=confidence), self.assertRaises(ValueError):
                normal_quantile_upper(confidence)


if __name__ == "__main__":
    unittest.main()
