import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._distributions import (
    DiscreteDistribution,
    DiscreteUniformSumDistribution,
    NormalDistribution,
    ProbabilityInterval,
    UniformDistribution,
    UniformSumDistribution,
    independent_sum,
    probability_at_most,
)


class MixedDistributionTests(unittest.TestCase):
    def setUp(self):
        self.discrete = DiscreteDistribution((0, 2), (Fraction(1, 4), Fraction(3, 4)), "widgets")
        self.uniform = UniformDistribution(0, 2, "widgets")
        self.mixed = independent_sum(self.discrete, self.uniform)

    def test_mixed_cdf_is_exact_at_support_and_piecewise_boundaries(self):
        self.assertIsInstance(self.mixed, DiscreteUniformSumDistribution)
        expected = {
            -1: Fraction(0),
            0: Fraction(0),
            1: Fraction(1, 8),
            2: Fraction(1, 4),
            3: Fraction(5, 8),
            4: Fraction(1),
            5: Fraction(1),
        }
        for threshold, probability in expected.items():
            with self.subTest(threshold=threshold):
                self.assertEqual(
                    probability_at_most(self.mixed, threshold, "widgets"),
                    ProbabilityInterval(
                        probability,
                        probability,
                        "the declared independent discrete and uniform distributions",
                    ),
                )

    def test_mixed_cdf_composes_more_independent_discrete_and_uniform_terms(self):
        extra_discrete = DiscreteDistribution((1, 3), (Fraction(3, 4), Fraction(1, 4)), "widgets")
        extra_uniform = UniformDistribution(-1, 1, "widgets")
        combined = independent_sum(independent_sum(self.mixed, extra_discrete), extra_uniform)
        self.assertEqual(len(combined.outcomes), 3)
        self.assertEqual(len(combined.bounds), 2)
        self.assertEqual(combined.sources, self.discrete.sources + self.uniform.sources + extra_discrete.sources + extra_uniform.sources)
        self.assertEqual(probability_at_most(combined, -2, "widgets").lower, 0)
        self.assertEqual(probability_at_most(combined, 8, "widgets").lower, 1)

    def test_mixed_cdf_accepts_a_precombined_uniform_sum(self):
        first = UniformDistribution(0, 1, "widgets")
        second = UniformDistribution(0, 1, "widgets")
        uniform_sum = independent_sum(first, second)
        self.assertIsInstance(uniform_sum, UniformSumDistribution)
        mixed = independent_sum(self.discrete, uniform_sum)
        self.assertEqual(probability_at_most(mixed, 0, "widgets").lower, 0)
        self.assertEqual(probability_at_most(mixed, 1, "widgets").lower, Fraction(1, 8))
        self.assertEqual(probability_at_most(mixed, 4, "widgets").lower, 1)

    def test_mixed_sum_refuses_reused_origins_and_mismatched_units(self):
        with self.assertRaisesRegex(ValueError, "share a source"):
            independent_sum(self.mixed, self.discrete)
        with self.assertRaisesRegex(TypeError, "same unit"):
            independent_sum(self.discrete, UniformDistribution(0, 2, "seconds"))
        with self.assertRaisesRegex(TypeError, "does not match"):
            probability_at_most(self.mixed, 1, "seconds")

    def test_mixed_sum_does_not_admit_normal_distributions(self):
        with self.assertRaisesRegex(TypeError, "cannot mix Normal"):
            independent_sum(self.mixed, NormalDistribution(0, 1, "widgets"))

    def test_source_language_discrete_and_uniform_probability_runs_exactly(self):
        program = compile_source('''EnglishScript 1.25.
Let roll be Discrete(0 minutes at 25%, 2 minutes at 75%).
Say P(Independent sum of roll and Uniform(0 minutes, 2 minutes), 3 minutes).
''')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["5/8 analytical lower bound"])

    def test_source_language_rejects_bad_weights_units_and_reused_origins(self):
        weights_do_not_sum = '''EnglishScript 1.25.
Say Discrete(0 at 25%, 2 at 50%).
'''
        nonliteral_weight = '''EnglishScript 1.25.
Let weight be 25%.
Say Discrete(0 at weight, 2 at 75%).
'''
        mismatched_outcome_units = '''EnglishScript 1.25.
Say Discrete(0 minutes at 25%, 2 dollars at 75%).
'''
        reused_origin = '''EnglishScript 1.25.
Let roll be Discrete(0 at 25%, 2 at 75%).
Say P(Independent sum of roll and roll, 3).
'''
        with self.assertRaisesRegex(EnglishError, "sum exactly to 100%"):
            compile_source(weights_do_not_sum)
        with self.assertRaisesRegex(EnglishError, "verified literal percentage"):
            compile_source(nonliteral_weight)
        with self.assertRaisesRegex(EnglishError, "same time unit"):
            compile_source(mismatched_outcome_units)
        program = compile_source(reused_origin)
        with self.assertRaisesRegex(EnglishError, "share a source"):
            program.run(out=lambda _value: None)

    def test_unverified_private_discrete_outcomes_are_refused(self):
        source = '''EnglishScript 1.25.
A parcel has a confidential delay (time).
There is a parcel called Delivery whose delay is 30 minutes.
Let model be Discrete(Delivery's delay at 50%, 60 minutes at 50%).
Judge "Will it arrive?" about P(model, 45 minutes) and let p (percent) be the chance.
'''
        with self.assertRaisesRegex(EnglishError, "analytical discrete outcome needs verified input"):
            compile_source(source)

    def test_cross_product_limit_is_checked_before_materializing_sum(self):
        first_count = 317
        second_count = 316
        first = DiscreteDistribution(
            range(first_count), (Fraction(1, first_count),) * first_count, "widgets"
        )
        second = DiscreteDistribution(
            range(second_count), (Fraction(1, second_count),) * second_count, "widgets"
        )
        with self.assertRaisesRegex(ValueError, "at most 100000 discrete outcomes"):
            independent_sum(first, second)


if __name__ == "__main__":
    unittest.main()
