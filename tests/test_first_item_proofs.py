import unittest

from englishscript.compiler import compile_source, prove_source


class FirstOfListProofTests(unittest.TestCase):
    def test_rank_can_fail_when_a_judge_is_needed(self):
        source = '''EnglishScript 1.36.
To prioritize:
  This verb never fails.
  Let drafts be a list of "A" and "B".
  Rank drafts by "fit" and let ordered be the result.
Prioritize.
'''
        status, message = self.proof_status(source)[0]
        self.assertEqual(status, "fails")
        self.assertIn("judge", message)
        empty = source.replace('a list of "A" and "B"', 'an empty list of text')
        self.assertEqual(self.proof_status(empty)[0][0], "holds")

    def proof_status(self, source):
        results, _, _ = prove_source(source)
        return [(result.status, result.message) for result in results]

    def test_ranked_nonempty_list_proves_first_is_not_nothing(self):
        source = '''EnglishScript 1.36.
Let drafts be a list of "A" and "B".
Rank drafts by "fit" and let ordered be the result.
In every case, the number of items in ordered is at least 1.
In every case, the first of ordered is not nothing.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds"])
        compile_source(source)

    def test_empty_ranked_list_makes_first_nothing(self):
        source = '''EnglishScript 1.36.
Let drafts be an empty list of text.
Rank drafts by "fit" and let ordered be the result.
In every case, the first of ordered is not nothing.
'''
        self.assertEqual(self.proof_status(source)[0][0], "fails")

    def test_absent_first_item_remains_nothing(self):
        source = '''EnglishScript 1.36.
Let empty be an empty list of text.
Let absent (text, if any) be the first of empty.
In every case, absent is not nothing.
'''
        status, message = self.proof_status(source)[0]
        self.assertEqual(status, "fails")
        self.assertIn("absent is nothing", message)

    def test_removing_the_only_item_makes_first_nothing(self):
        source = '''EnglishScript 1.36.
Let drafts be a list of "A".
Rank drafts by "fit" and let ordered be the result.
Remove the first item from ordered.
In every case, the first of ordered is not nothing.
'''
        self.assertEqual(self.proof_status(source)[0][0], "fails")

    def test_unknown_length_does_not_prove_first_exists(self):
        source = '''EnglishScript 1.36.
To inspect a candidates (list of text):
  In every case, the first of candidates is not nothing.
'''
        status, message = self.proof_status(source)[0]
        self.assertEqual(status, "unknown")
        self.assertIn("exact number of items is not known", message)

    def test_rank_does_not_prove_the_identity_of_its_first_item(self):
        source = '''EnglishScript 1.36.
Let drafts be a list of "A" and "B".
Rank drafts by "fit" and let ordered be the result.
In every case, the first of ordered is "A".
'''
        self.assertEqual(self.proof_status(source)[0][0], "unknown")


if __name__ == "__main__":
    unittest.main()
