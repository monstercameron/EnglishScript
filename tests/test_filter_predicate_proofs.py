import unittest

from englishscript import prove_source


class FilterPredicateProofTests(unittest.TestCase):
    statement = "In every case, every n in matches is at least 2."

    def proof_status(self, source):
        results, _, _ = prove_source(source)
        result = next(result for result in results
                      if result.line is not None
                      and result.line.text.strip() == self.statement)
        return result.status

    def test_filter_predicate_is_proved_from_the_expression_ast(self):
        source = '''Let source be a list of 1, 2 and 3.
Let matches be source where each n is at least 2.
In every case, every n in matches is at least 2.
'''
        self.assertEqual(self.proof_status(source), "holds")

    def test_source_mutation_does_not_change_the_filtered_snapshot(self):
        source = '''Let source be a list of 1, 2 and 3.
Let matches be source where each n is at least 2.
Remove the last item from source.
In every case, every n in matches is at least 2.
'''
        self.assertEqual(self.proof_status(source), "holds")

    def test_result_mutation_does_not_reuse_the_filter_predicate(self):
        source = '''Let source be a list of 1, 2 and 3.
Let matches be source where each n is at least 2.
Add 1 to matches.
In every case, every n in matches is at least 2.
'''
        self.assertNotEqual(self.proof_status(source), "holds")


if __name__ == "__main__":
    unittest.main()
