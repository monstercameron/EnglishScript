import unittest

from englishscript import EnglishError, compile_source
from englishscript._proposals import revise_bounded


class ScoredProposalTests(unittest.TestCase):
    def test_invalid_later_candidate_does_not_replace_best_valid_plan(self):
        candidates = iter(("safe plan", "unsafe plan"))
        scores = {"original": 1, "safe plan": 7, "unsafe plan": 100}
        best, transcript = revise_bounded(
            "original", lambda _: "improve", lambda *_: next(candidates),
            lambda plan: plan != "unsafe plan", 2,
            score=lambda plan: scores[plan],
        )
        self.assertEqual(best, "safe plan")
        self.assertEqual([row[4] for row in transcript], [True, False])

    def test_equal_candidate_scores_keep_the_first_valid_candidate(self):
        candidates = iter(("first", "second"))
        best, _ = revise_bounded(
            "original", lambda _: "improve", lambda *_: next(candidates),
            lambda _: True, 2,
            score=lambda plan: 0 if plan == "original" else 3,
        )
        self.assertEqual(best, "first")

    def test_score_callback_cannot_execute_a_plan(self):
        class Plan:
            def __init__(self, action):
                self.action = action
                self.executed = False

        original = Plan("ship tomorrow")
        candidate = Plan("ship today")
        best, _ = revise_bounded(
            original, lambda _: "earlier is better", lambda *_: candidate,
            lambda _: True, 1,
            score=lambda plan: 2 if plan.action == "ship today" else 1,
        )
        self.assertIs(best, candidate)
        self.assertFalse(original.executed)
        self.assertFalse(candidate.executed)

    def test_scorer_must_return_exact_number(self):
        with self.assertRaises(TypeError):
            revise_bounded("draft", lambda _: "feedback", lambda *_: "next",
                           lambda _: True, 1, score=lambda _: True)

    def test_public_revise_selects_the_highest_typed_expression_score(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 2 rounds preserving "ACME" and "42" and let polished (text) be the result, scored by the number of items in the words of polished.
Say polished.
'''

        class Model:
            def __init__(self):
                self.revision = 0

            def __call__(self, question, state, shape, complaint):
                if "Critique" in question:
                    return "Make it clearer."
                self.revision += 1
                return ("ACME 42 ships now" if self.revision == 1
                        else "ACME order 42 ships today")

        output = []
        compile_source(source).run(output.append, model=Model(), testing=True)
        self.assertEqual(output, ["ACME order 42 ships today"])

    def test_public_revise_equal_scores_keep_first_valid_candidate(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 2 rounds preserving "ACME" and "42" and let polished (text) be the result, scored by the number of items in the words of polished.
Say polished.
'''
        revisions = iter(("ACME 42 is ready", "ACME 42 ships now"))

        def model(question, state, shape, complaint):
            return "Make it clearer." if "Critique" in question else next(revisions)

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["ACME 42 is ready"])

    def test_public_revise_score_must_be_required_number(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 2 rounds preserving "ACME" and "42" and let polished (text) be the result, scored by polished.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "types")

    def test_public_revise_score_cannot_call_effectful_verb(self):
        source = '''EnglishScript 1.36.
To work out the score (number):
  Say "scoring".
  The answer is 1.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 2 rounds preserving "ACME" and "42" and let polished (text) be the result, scored by the score.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_unscored_revise_keeps_existing_latest_valid_behavior(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 2 rounds preserving "ACME" and "42" and let polished (text) be the result.
Say polished.
'''
        revisions = iter(("ACME 42 is ready", "ACME 42 ships now"))

        def model(question, state, shape, complaint):
            return "Make it clearer." if "Critique" in question else next(revisions)

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["ACME 42 ships now"])


if __name__ == "__main__":
    unittest.main()
