import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._distributions import (
    DiscreteDistribution,
    normal_find_comparison,
    probability_at_most,
    AnalyticalProbabilitySym,
)
from englishscript.prover import SCmp, SConst, SVar


class DiscreteProbabilityProofTests(unittest.TestCase):
    def test_fully_literal_discrete_cdf_uses_exact_quantile_in_find(self):
        distribution = DiscreteDistribution(
            (1, 5, 5),
            (Fraction(1, 4), Fraction(1, 4), Fraction(1, 2)),
            "number",
        )
        cutoff = SVar("cutoff", "cutoff", "number")
        comparison = SCmp(
            ">=",
            AnalyticalProbabilitySym(distribution, cutoff),
            SConst(Fraction(3, 4), "percent"),
        )
        self.assertEqual(
            normal_find_comparison(comparison),
            SCmp(">=", cutoff, SConst(Fraction(5), "number")),
        )

        source = '''EnglishScript 1.25.
Find a cutoff (number between 0 and 10) where:
  P(Discrete(1 at 50%, 5 at 50%), cutoff) >= 75%.
Minimize the cutoff.
If none exists:
  Fail because "none".
Say cutoff.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["5"])

    def test_false_discrete_probability_claim_has_no_witness(self):
        distribution = DiscreteDistribution(
            (1, 5), (Fraction(1, 4), Fraction(3, 4)), "number"
        )
        self.assertEqual(
            probability_at_most(distribution, 4).upper,
            Fraction(1, 4),
        )
        source = '''EnglishScript 1.25.
Find a cutoff (number between 0 and 4) where:
  P(Discrete(1 at 25%, 5 at 75%), cutoff) >= 50%.
Minimize the cutoff.
If none exists:
  Say "none".
Say cutoff.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output[0], "none")

    def test_unsupported_discrete_probability_comparisons_stay_unlowered(self):
        distribution = DiscreteDistribution((1, 5), (Fraction(1, 2), Fraction(1, 2)))
        cutoff = SVar("cutoff", "cutoff", "number")
        probability = AnalyticalProbabilitySym(distribution, cutoff)
        self.assertIsNone(
            normal_find_comparison(
                SCmp("<", probability, SConst(Fraction(3, 4), "percent"))
            )
        )
        self.assertIsNone(
            normal_find_comparison(
                SCmp(">=", probability, SConst(Fraction(3, 4), "number"))
            )
        )


if __name__ == "__main__":
    unittest.main()
