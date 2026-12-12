import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._proposals import (
    MAX_PROPOSALS, MAX_REVISION_ROUNDS, candidate_check, distinct,
    request_candidates, revise_bounded,
)
from englishscript.runtime import World
from englishscript._allowance import ExecutionProfile, MeteredReply


class ProposalPipelineTests(unittest.TestCase):
    def test_public_propose_requires_exact_distinct_list_and_retries(self):
        source = '''EnglishScript 1.36.
Propose 2 "Draft two distinct names." and let drafts (list of text) be the result.
Say item 1 of drafts.
'''
        class Model:
            def __init__(self):
                self.calls = []

            def __call__(self, question, state, shape, complaint):
                self.calls.append((question, state, shape, complaint))
                return "alpha\nalpha" if len(self.calls) == 1 else "alpha\nbeta"

        model = Model()
        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["alpha"])
        self.assertEqual(len(model.calls), 2)
        self.assertIn("exactly 2 distinct", model.calls[0][2]["where"])
        self.assertIsNotNone(model.calls[1][3])

    def test_candidate_retries_spend_through_existing_allowance_meter(self):
        source = '''An allowance called Monthly AI has a limit of $0.05.
Within an allowance of $0.04 from Monthly AI:
  Propose 2 "Draft two distinct names." and let drafts (list of text) be the result.
  Say item 1 of drafts.
If Monthly AI's remaining allowance is $0.0496:
  Say "both calls were counted".
'''

        class Model:
            f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))

            def __init__(self):
                self.calls = 0

            def __call__(self, question, state, shape, complaint):
                self.calls += 1
                answer = "same\nsame" if self.calls == 1 else "one\ntwo"
                return MeteredReply(answer, 10, 10)

        model = Model()
        output = []
        world = compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["one", "both calls were counted"])
        self.assertEqual(model.calls, 2)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 2500))

    def test_propose_about_passes_the_typed_state_to_the_provider(self):
        source = '''EnglishScript 1.36.
Let message be "The delivery is late.".
Propose 2 "Draft replies." about message and let drafts (list of text) be the result.
Say item 1 of drafts.
'''
        requests = []

        def model(question, state, shape, complaint):
            requests.append((question, state, complaint))
            return "Apologize\nOffer a refund"

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["Apologize"])
        self.assertEqual(requests[0][1], "The delivery is late.")

    def test_propose_about_refuses_private_state(self):
        source = '''EnglishScript 1.36.
A customer has a private address (text).
There is a customer called Ada whose address is "secret".
Propose 2 "Draft replies." about Ada's address and let drafts (list of text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_imagine_is_marked_as_opinion_and_cannot_establish_evidence(self):
        source = '''EnglishScript 1.36.
An order has a note (verified evidence of text, if any).
There is an order called Purchase.
Imagine 1 "Invent a note." and let hypotheses (list of text) be the result.
Let hypothesis be item 1 of hypotheses or else "nothing".
Establish Purchase's note using hypothesis.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")

    def test_plan_returns_one_inert_typed_value(self):
        source = '''EnglishScript 1.36.
A delivery plan is a record with a date (text).
Plan "Plan this delivery." and let schedule (delivery plan) be the result.
Say schedule's date.
'''
        output = []
        compile_source(source).run(
            output.append, model=lambda *_: '{"date":"Friday"}', testing=True,
        )
        self.assertEqual(output, ["Friday"])

    def test_typed_plan_where_constraint_retries_until_deterministically_valid(self):
        source = '''EnglishScript 1.36.
A delivery plan is a record with a load (number).
Plan "Plan this delivery." and let schedule (delivery plan) be the result where schedule's load is at most 10.
Say schedule's load.
'''
        calls = []

        def model(question, state, shape, complaint):
            calls.append((shape, complaint))
            return '{"load":15}' if len(calls) == 1 else '{"load":8}'

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["8"])
        self.assertEqual(len(calls), 2)
        self.assertIn("load is at most 10", calls[0][0]["where"])
        self.assertIsNotNone(calls[1][1])

    def test_typed_plan_constraint_failure_is_recoverable_after_bounded_retries(self):
        source = '''EnglishScript 1.36.
A delivery plan is a record with a load (number).
Plan "Plan this delivery." and let schedule (delivery plan) be the result where schedule's load is at most 10.
'''
        calls = []

        def model(*args):
            calls.append(args)
            return '{"load":15}'

        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda _: None, model=model, testing=True)
        self.assertTrue(caught.exception.recoverable)
        self.assertEqual(len(calls), 3)

    def test_plan_refuses_list_binding(self):
        source = '''EnglishScript 1.36.
Plan "Plan this delivery." and let schedule (list of text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "types")

    def test_revise_has_a_round_cap_preserves_terms_and_keeps_valid_draft(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42 ships tomorrow".
Revise draft using "accuracy and clarity" up to 3 rounds preserving "ACME" and "42" and let polished (text) be the result.
Say polished.
'''
        class Model:
            def __init__(self):
                self.calls = []

            def __call__(self, question, state, shape, complaint):
                self.calls.append(question)
                if "Critique" in question:
                    return "Make it clearer."
                return ("ACME order 42 ships Friday." if len(self.calls) == 2 else
                        "The order ships Friday.")

        model = Model()
        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["ACME order 42 ships Friday."])
        self.assertEqual(len(model.calls), 4)
        self.assertIn("Revision round 1", model.calls[0])
        self.assertIn("Revision round 2", model.calls[2])

    def test_revise_rejects_more_than_five_rounds_at_compile_time(self):
        source = '''EnglishScript 1.36.
Let draft be "ACME order 42".
Revise draft using "clarity" up to 6 rounds and let polished (text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "model_form")

    def test_revise_malformed_preserved_term_is_a_language_error(self):
        source = '''EnglishScript 1.36.
Let draft be "A-42".
Revise draft using "clarity" up to 1 round preserving "A-42" and 42 and let polished (text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "model_form")

    def test_propose_rejects_out_of_range_count_with_language_error(self):
        source = '''EnglishScript 1.36.
Propose 21 "Draft responses." and let drafts (list of text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "model_form")

    def test_exact_count_and_distinctness_include_unhashable_values(self):
        check = candidate_check(2)
        self.assertTrue(check(([1, 2], [3, 4])))
        self.assertFalse(check(([1, 2], [1, 2])))
        self.assertFalse(check(("one",)))
        self.assertFalse(check("one"))
        self.assertTrue(distinct(("same", "same ")))

    def test_model_request_retries_duplicate_or_wrong_count_and_returns_exact_batch(self):
        replies = iter(("red\nred", "red\nblue\ngreen", "red\nblue"))
        requests = []

        def model(question, state, shape, complaint):
            requests.append((question, state, shape, complaint))
            return next(replies)

        world = World(model=model, testing=True)
        result = request_candidates(world, "Suggest options.", None,
                                    {"type": "list", "items": "text", "optional": False}, 2)
        self.assertEqual(result, ("red", "blue"))
        self.assertEqual(len(requests), 3)
        self.assertIn("exactly 2 distinct text items", requests[0][2]["where"])
        self.assertIsNotNone(requests[1][3])
        self.assertIsNotNone(requests[2][3])

    def test_candidate_retry_exhaustion_fails_closed(self):
        calls = []

        def model(question, state, shape, complaint):
            calls.append(complaint)
            return "same\nsame"

        with self.assertRaises(EnglishError):
            request_candidates(World(model=model, testing=True), "Suggest.", None,
                               {"type": "list", "items": "text", "optional": False}, 2)
        self.assertEqual(len(calls), 3)

    def test_candidate_count_caps_are_checked_before_any_model_call(self):
        calls = []
        world = World(model=lambda *args: calls.append(args), testing=True)
        for count in (0, MAX_PROPOSALS + 1, True, Fraction(2, 1)):
            with self.assertRaises(ValueError):
                request_candidates(world, "Suggest.", None,
                                   {"type": "list", "items": "text"}, count)
        self.assertEqual(calls, [])

    def test_revision_stops_on_first_broken_invariant_and_keeps_last_valid(self):
        revisions = iter(("safe one", "unsafe", "never called"))
        best, transcript = revise_bounded(
            "original", lambda draft: f"critique of {draft}",
            lambda draft, feedback: next(revisions),
            lambda draft: "unsafe" not in draft, 3,
        )
        self.assertEqual(best, "safe one")
        self.assertEqual([record[0] for record in transcript], [1, 2])
        self.assertEqual([record[4] for record in transcript], [True, False])

    def test_revision_keeps_last_valid_draft_when_a_later_model_call_fails(self):
        attempts = []

        def critique(draft):
            attempts.append(draft)
            if len(attempts) > 1:
                raise EnglishError("provider unavailable", stage="run", recoverable=True)
            return "improve it"

        best, transcript = revise_bounded(
            "original", critique, lambda draft, feedback: "safe revision",
            lambda draft: True, 3,
        )
        self.assertEqual(best, "safe revision")
        self.assertEqual(len(transcript), 2)
        self.assertFalse(transcript[-1][4])

    def test_revision_cap_and_inputs_are_checked_before_callbacks(self):
        calls = []
        callbacks = (lambda value: calls.append(value),) * 3
        with self.assertRaises(ValueError):
            revise_bounded("draft", *callbacks, MAX_REVISION_ROUNDS + 1)
        self.assertEqual(calls, [])
        with self.assertRaises(ValueError):
            revise_bounded("draft", *callbacks, True)

    def test_zero_revision_rounds_returns_original_without_model_calls(self):
        def unexpected(*args):
            self.fail("zero rounds must not call the model")

        self.assertEqual(revise_bounded("draft", unexpected, unexpected, lambda _: True, 0),
                         ("draft", ()))


if __name__ == "__main__":
    unittest.main()
