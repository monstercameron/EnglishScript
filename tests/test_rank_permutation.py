import unittest

from englishscript import prove_source


class RankPermutationProofTests(unittest.TestCase):
    def proof_for(self, source, statement):
        results, _, _ = prove_source(source)
        return next(result for result in results
                    if result.line is not None and result.line.text.strip() == statement)

    def test_rank_preserves_length_and_membership_with_duplicates(self):
        source = '''Let drafts be a list of "A", "A" and "B".
Rank drafts by "clarity" and let ordered be the result.
In every case, the number of items in ordered is the number of items in drafts.
In every case, "A" is in ordered.
In every case, "B" is in ordered.
In every case, for every item in ordered, item is in drafts.
In every case, for every item in drafts, item is in ordered.
'''
        statements = (
            "In every case, the number of items in ordered is the number of items in drafts.",
            'In every case, "A" is in ordered.',
            'In every case, "B" is in ordered.',
            "In every case, for every item in ordered, item is in drafts.",
            "In every case, for every item in drafts, item is in ordered.",
        )
        self.assertEqual([self.proof_for(source, statement).status for statement in statements],
                         ["holds", "holds", "holds", "holds", "holds"])

    def test_rank_permutation_fact_does_not_survive_source_or_result_mutation(self):
        statement = "In every case, the number of items in ordered is the number of items in drafts."
        for mutation in ('Add "C" to drafts.', "Remove the last item from ordered."):
            source = f'''Let drafts be a list of "A", "A" and "B".
Rank drafts by "clarity" and let ordered be the result.
{mutation}
{statement}
'''
            with self.subTest(mutation=mutation):
                self.assertNotEqual(self.proof_for(source, statement).status, "holds")


if __name__ == "__main__":
    unittest.main()
