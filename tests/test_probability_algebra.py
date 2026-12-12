import unittest

from englishscript import EnglishError, compile_source
from englishscript._distributions import DiscreteDistribution, NormalDistribution, UniformDistribution, independent_sum, probability_at_most
from fractions import Fraction


class ProbabilityAlgebraTests(unittest.TestCase):
    def test_authored_independent_sum_combines_normal_means_and_exact_variance(self):
        source = '''EnglishScript 1.25.
Say P(independent sum of Normal(10 minutes, 3 minutes) and Normal(20 minutes, 4 minutes), 35 minutes).
'''
        output = []
        compile_source(source).run(out=output.append)
        expected = probability_at_most(NormalDistribution(30, 5, "minutes"), 35, "minutes").lower
        self.assertEqual(output, [f"{expected.numerator}/{expected.denominator} analytical lower bound"])

    def test_authored_independent_sum_is_used_by_the_find_reducer(self):
        source = '''EnglishScript 1.25.
Find a delivery (time between 0 minutes and 60 minutes) where:
  P(independent sum of Normal(10 minutes, 3 minutes) and Normal(20 minutes, 4 minutes), 60 minutes - delivery) >= 99%.
Maximize delivery.
If none exists:
  Fail because "none".
Say delivery.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["1,102.0955 seconds"])

    def test_irrational_standard_deviation_refuses_instead_of_approximating(self):
        source = '''EnglishScript 1.25.
Say P(independent sum of Normal(0, 1) and Normal(0, 1), 0) >= 50%.
'''
        with self.assertRaisesRegex(EnglishError, "exactly rational combined standard deviation"):
            compile_source(source)

    def test_reused_source_refuses_even_when_nested(self):
        source = '''EnglishScript 1.25.
Let first be Normal(0, 3).
Let second be Normal(0, 4).
Say P(independent sum of first and first, 0).
'''
        program = compile_source(source)
        with self.assertRaisesRegex(EnglishError, "share a source"):
            program.run(out=lambda _value: None)

    def test_dynamic_unsupported_family_is_a_recoverable_refusal(self):
        source = '''EnglishScript 1.25.
Let first be Normal(0, 3).
Let second be Uniform(0, 4).
Say P(independent sum of first and second, 0).
'''
        program = compile_source(source)
        with self.assertRaisesRegex(EnglishError, "cannot mix Normal and Uniform") as raised:
            program.run(out=lambda _value: None)
        self.assertTrue(raised.exception.recoverable)

    def test_independent_uniform_sum_has_exact_piecewise_cdf(self):
        source = '''EnglishScript 1.25.
Say P(independent sum of Uniform(0, 1) and Uniform(0, 1), 0.5).
Say P(independent sum of Uniform(0, 1) and Uniform(0, 1), 1).
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["1/8 analytical lower bound", "1/2 analytical lower bound"])

    def test_mixed_distribution_families_refuse(self):
        source = '''EnglishScript 1.25.
Say P(independent sum of Normal(0, 1) and Uniform(0, 1), 0).
'''
        with self.assertRaisesRegex(EnglishError, "cannot mix Normal and Uniform"):
            compile_source(source)

    def test_sum_helper_preserves_units_and_rejects_overlap(self):
        first = NormalDistribution(0, 3, "minutes")
        second = NormalDistribution(0, 4, "minutes")
        combined = independent_sum(first, second)
        self.assertEqual((combined.mean, combined.standard_deviation, combined.unit), (Fraction(0), Fraction(5), "minutes"))
        with self.assertRaisesRegex(TypeError, "same unit"):
            independent_sum(first, NormalDistribution(0, 4, "hours"))
        with self.assertRaisesRegex(ValueError, "share a source"):
            independent_sum(combined, first)

    def test_independent_discrete_convolution_stays_exact(self):
        first = DiscreteDistribution((0, 1), (Fraction(1, 2), Fraction(1, 2)))
        second = DiscreteDistribution((0, 2), (Fraction(1, 4), Fraction(3, 4)))
        total = independent_sum(first, second)
        self.assertEqual(
            probability_at_most(total, 1),
            probability_at_most(DiscreteDistribution((0, 1, 2, 3), (Fraction(1, 8), Fraction(1, 8), Fraction(3, 8), Fraction(3, 8))), 1),
        )


if __name__ == "__main__":
    unittest.main()
