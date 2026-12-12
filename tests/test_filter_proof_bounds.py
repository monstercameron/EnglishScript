import unittest

from englishscript import prove_source


class FilterProofBoundsTests(unittest.TestCase):
    def proof_for(self, source, statement):
        results, _, _ = prove_source(source)
        return next(result for result in results
                    if result.line is not None and result.line.text.strip() == statement)

    def test_filtered_list_length_is_bounded_by_its_source_snapshot(self):
        source = '''An item has a score (number).
There is an item called Red whose score is 1.
There is an item called Blue whose score is 2.
There is an item called Green whose score is 3.
Let source be a list of Red, Blue and Green.
Let matches be source where the item's score is at least 1.
In every case, the number of items in matches is at least 0.
In every case, the number of items in matches is at most the number of items in source.
'''
        lower = "In every case, the number of items in matches is at least 0."
        upper = "In every case, the number of items in matches is at most the number of items in source."

        self.assertEqual(self.proof_for(source, lower).status, "holds")
        self.assertEqual(self.proof_for(source, upper).status, "holds")

    def test_source_and_result_mutations_do_not_reuse_filter_bound(self):
        source_mutation = '''An item has a score (number).
There is an item called Red whose score is 1.
There is an item called Blue whose score is 2.
There is an item called Green whose score is 3.
Let source be a list of Red, Blue and Green.
Let matches be source where the item's score is at least 1.
Remove the last item from source.
In every case, the number of items in matches is at most the number of items in source.
'''
        source_bound = "In every case, the number of items in matches is at most the number of items in source."
        self.assertNotEqual(self.proof_for(source_mutation, source_bound).status, "holds")

        result_mutation = '''An item has a score (number).
There is an item called Red whose score is 1.
There is an item called Blue whose score is 2.
There is an item called Green whose score is 3.
Let source be a list of Red, Blue and Green.
Let original_count be the number of items in source.
Let matches be source where the item's score is at least 1.
Add Red to matches.
In every case, the number of items in matches is at most original_count.
'''
        result_bound = "In every case, the number of items in matches is at most original_count."
        self.assertNotEqual(self.proof_for(result_mutation, result_bound).status, "holds")


if __name__ == "__main__":
    unittest.main()
