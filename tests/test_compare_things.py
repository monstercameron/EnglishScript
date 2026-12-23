import unittest

from englishscript import EnglishError, compile_source, prove_source

ARTICLES = '''EnglishScript 1.41.
An article has a headline (text).
There is an article called One whose headline is "Tax forms".
There is an article called Two whose headline is "Bread recipes".
There is an article called Three whose headline is "Tax dates".
'''
PAPERS = '''EnglishScript 1.41.
An invoice has a body (text).
A purchase order has a body (text).
There is an invoice called Bill whose body is "Ten chairs".
There is a purchase order called Request whose body is "Nine chairs".
'''


def run(source, judge):
    said = []
    compile_source(source).run(said.append, judge=judge)
    return said


class CompareThingsTests(unittest.TestCase):
    def test_the_judge_reads_the_properties_of_the_things_it_compares(self):
        source = ARTICLES + '''Compare One and Two by "help with taxes" and let preferred be the verdict and let certainty (percent) be the likelihood.
If preferred is One:
  Say certainty.
'''

        def judge(question, state, choices, meanings):
            first = state.split("Second item:")[0]
            return {"first": 0.8, "second": 0.2} if "Tax forms" in first else {"first": 0.3, "second": 0.7}

        self.assertEqual(run(source, judge), ["75%"])

    def test_a_whole_kind_can_be_ranked(self):
        for named in ("the articles", "articles", "all the articles"):
            source = ARTICLES + f'''Rank {named} by "help with taxes" and let ordered be the result.
For each item in ordered:
  Say item.
'''
            scores = {"Tax forms": 0.5, "Bread recipes": 0.1, "Tax dates": 0.9}

            def judge(question, state, choices, meanings):
                score = next(value for words, value in scores.items() if words in state)
                return {"0": 1 - score, "1": score}

            with self.subTest(named=named):
                self.assertEqual(run(source, judge), ["Three", "One", "Two"])

    def test_the_prover_knows_a_ranking_keeps_exactly_the_same_items(self):
        source = '''EnglishScript 1.41.
To sort a batch (list of text), giving (list of text):
  This verb works only when the number of items in the batch is at least 1.
  By the end, the number of items in the answer is the number of items in the batch.
  By the end, every item in the answer is in the batch.
  By the end, every item in the batch is in the answer.
  Rank the batch by "beauty" and let ordered be the result.
  Say the first of ordered.
  The answer is ordered.
'''
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds"] * 3)

    def test_membership_of_an_unrelated_list_is_not_assumed(self):
        source = '''EnglishScript 1.41.
To pick from a batch (list of text) with a spare (list of text), giving (list of text):
  By the end, every item in the answer is in the spare.
  The answer is the batch.
'''
        self.assertNotIn("holds", [result.status for result in prove_source(source)[0]])


class RelationTests(unittest.TestCase):
    RISK = PAPERS + '''Judge whether Bill contradicts Request and let discrepancy risk (percent) be the chance.
Say discrepancy risk.
'''

    def test_a_judge_gives_the_chance_that_one_thing_contradicts_another(self):
        asked = []
        said = run(self.RISK, lambda *question: asked.append(question) or 0.9)
        self.assertEqual(said, ["90%"])
        self.assertIn("contradicts", asked[0][0])
        self.assertLess(asked[0][1].index("Ten chairs"), asked[0][1].index("Nine chairs"))

    def test_the_prover_treats_the_chance_as_a_chance_and_nothing_more(self):
        source = self.RISK + '''In every case, discrepancy risk is at most 100%.
In every case, discrepancy risk is at least 50%.
'''
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds", "fails"])

    def test_a_relation_needs_two_values_and_a_judge(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(PAPERS + "Judge whether Bill and let risk (percent) be the chance.\n")
        self.assertIn("two values", caught.exception.message)
        with self.assertRaises(EnglishError):
            run(self.RISK, None)


if __name__ == "__main__":
    unittest.main()
