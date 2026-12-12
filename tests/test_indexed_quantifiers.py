import unittest

from englishscript import prove_source


class FiniteListInvariantProofTests(unittest.TestCase):
    def test_exact_finite_invariant_and_counterexample(self):
        holds = '''EnglishScript 1.25.
Let scores be a list of 1, 2 and 3.
In every case, for every score in scores, score is at least 1.
'''
        fails = '''EnglishScript 1.25.
Let scores be a list of 1, -1 and 3.
In every case, for every score in scores, score is at least 1.
'''
        empty = '''EnglishScript 1.25.
Let scores be an empty list of numbers.
In every case, for every score in scores, score is at least 1.
'''
        holds_result, _, _ = prove_source(holds)
        fails_result, _, _ = prove_source(fails)
        empty_result, _, _ = prove_source(empty)
        self.assertEqual([result.status for result in holds_result], ["holds"], holds_result)
        self.assertEqual([result.status for result in fails_result], ["fails"], fails_result)
        self.assertIn("score is -1", fails_result[0].message)
        self.assertEqual([result.status for result in empty_result], ["holds"], empty_result)

    def test_exact_unrolling_limit_fails_closed(self):
        values = ", ".join(str(value) for value in range(65))
        source = f'''EnglishScript 1.25.
Let scores be a list of {values}.
In every case, for every score in scores, score is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"], results)
        self.assertIn("more than 64", results[0].message)

    def test_nested_quantifiers_report_both_witnesses_without_binding_leakage(self):
        source = '''EnglishScript 1.25.
Let scores be a list of 1 and -2.
In every case, for every outer in scores, for every inner in scores, outer + inner is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"], results)
        self.assertIn("outer is 1", results[0].message)
        self.assertIn("inner is -2", results[0].message)


if __name__ == "__main__":
    unittest.main()
