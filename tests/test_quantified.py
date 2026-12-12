import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript.compiler import SIf
from englishscript._quantified import SQuantifiedPair


class FinitePairQuantifierTests(unittest.TestCase):
    def test_unicode_quantifier_proves_all_pairs_in_a_finite_list(self):
        source = '''EnglishScript 1.25.
Let values be a list of 0, 1 and 2.
In every case, ∀ a, b ∈ values, a + b is at least 0.
'''
        program = compile_source(source)
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        output = []
        program.run(output.append)
        self.assertEqual(output, [])

    def test_ascii_math_dual_proves_with_two_independent_binders(self):
        source = '''EnglishScript 1.25.
Let values be a list of 0 and 1.
In every case, forall a, b in values, a is not b ⇒ a + b is at least 1.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"], results)

    def test_plain_english_pair_quantifier_does_not_require_math_notation(self):
        source = '''EnglishScript 1.24.
Let values be a list of 0 and 1.
In every case, for every a and b in values, a + b is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"], results)

    def test_public_if_uses_the_same_pair_predicate_at_runtime(self):
        source = '''EnglishScript 1.25.
Let values be a list of 0 and 1.
If ∀ a, b ∈ values, a + b is at least 0:
  Say "all pairs".
'''
        program = compile_source(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["all pairs"])
        conditional = program.steps[-1].sym
        self.assertIsInstance(conditional, SIf)
        pair = conditional.branches[0][0]
        self.assertIsInstance(pair, SQuantifiedPair)
        self.assertIsNotNone(pair.coll_sym)
        self.assertIsNotNone(pair.body_cond)
        self.assertNotEqual(pair.left_slot, pair.right_slot)

    def test_failed_universal_reports_a_concrete_pair_witness(self):
        source = '''EnglishScript 1.25.
Let values be a list of -1 and 1.
In every case, ∀ a, b ∈ values, a + b is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"], results)
        self.assertIn("a is -1", results[0].message)
        self.assertIn("b is -1", results[0].message)

    def test_pair_unrolling_fails_closed_above_the_finite_domain_limit(self):
        values = ", ".join(str(value) for value in range(65))
        source = f'''EnglishScript 1.25.
Let values be a list of {values}.
In every case, ∀ a, b ∈ values, a + b is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"], results)
        self.assertIn("more than 64", results[0].message)

    def test_pair_proof_fails_closed_for_a_collection_without_exact_members(self):
        source = '''EnglishScript 1.25.
A group has some scores (list of numbers).
There is a group called G.
In every case, forall a, b in G's scores, a + b is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"], results)

    def test_quantified_private_data_remains_private(self):
        source = '''EnglishScript 1.25.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
A person has a private secret (text).
There is a person called Alice whose secret is "private".
Let ticket be "public".
Let values be a list of 0 and 1.
If forall a, b in values, a is at least 0 and Alice's secret is "private":
  Assess ticket on the urgency scale and let score be the result.
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_pair_body_preserves_nested_workout_preconditions(self):
        source = '''EnglishScript 1.25.
To work out the safe echo (number) of a x (number):
  This value works only when the x is more than 0.
  The answer is x.
Let values be a list of 0 and 1.
In every case, forall a, b in values, the safe echo of a is at least 0.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(
            result.status == "fails" and "works only when" in result.message and "x is 0" in result.message
            for result in results
        ), results)

    def test_math_symbols_still_require_the_versioned_math_opt_in(self):
        with self.assertRaises(EnglishError):
            compile_source('''EnglishScript 1.24.
Let values be a list of 0 and 1.
If ∀ a, b ∈ values, a + b is at least 0:
  Say "safe".
''')

    def test_duplicate_binder_names_are_rejected(self):
        with self.assertRaisesRegex(EnglishError, "two different names"):
            compile_source('''EnglishScript 1.25.
Let values be a list of 0 and 1.
In every case, ∀ a, a ∈ values, a is at least 0.
''')


if __name__ == "__main__":
    unittest.main()
