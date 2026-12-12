import unittest

from englishscript import prove_source


class RefinementDomainProofTests(unittest.TestCase):
    def prove_confidence_claim(self, claim):
        source = f'''EnglishScript 1.35.
A confidence belongs to [0%, 100%].
To check a confidence (confidence), giving (text):
  By the end, {claim}.
  The answer is "checked".
'''
        results, _, _ = prove_source(source)
        self.assertEqual(len(results), 1)
        return results[0]

    def test_interval_refinement_proves_inclusive_lower_and_upper_bounds(self):
        lower = self.prove_confidence_claim("the confidence is at least 0%")
        upper = self.prove_confidence_claim("the confidence is at most 100%")

        self.assertEqual(lower.status, "holds", lower)
        self.assertEqual(upper.status, "holds", upper)

    def test_interval_refinement_rejects_false_lower_and_upper_claims(self):
        false_lower = self.prove_confidence_claim("the confidence is at least 1%")
        false_upper = self.prove_confidence_claim("the confidence is at most 99%")

        self.assertEqual(false_lower.status, "fails", false_lower)
        self.assertEqual(false_lower.counterexample["the confidence"], "0%")
        self.assertEqual(false_upper.status, "fails", false_upper)
        self.assertEqual(false_upper.counterexample["the confidence"], "100%")


if __name__ == "__main__":
    unittest.main()
