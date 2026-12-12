import gc
import unittest
from fractions import Fraction

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError
from englishscript._panels import (
    ConsensusPolicy,
    Panel,
    PanelError,
    PanelJudgeBinding,
    Perspective,
    assess,
    parse_panel_definition,
    perspective_request,
)


PANEL_SOURCE = '''A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
'''


class PanelSourceTests(unittest.TestCase):
    def test_public_panel_declaration_uses_quoted_perspectives(self):
        panel = parse_panel_definition(PANEL_SOURCE)
        self.assertEqual(panel.name, "review panel")
        self.assertEqual([item.name for item in panel.perspectives], [
            "financial advisor", "customer advocate", "operations manager",
        ])

    def test_panel_source_requires_quoted_distinct_perspectives(self):
        for source in (
            'A review panel has perspectives:\n  "advisor".\n  "Advisor".\n',
            'A review panel has perspectives:\n  advisor.\n',
            'A review panel has perspectives:\n',
        ):
            with self.subTest(source=source), self.assertRaises(PanelError):
                parse_panel_definition(source)

    def test_consensus_count_must_match_panel_size(self):
        panel = parse_panel_definition(PANEL_SOURCE)
        with self.assertRaisesRegex(PanelError, "strict majority"):
            ConsensusPolicy(1, 3)
        with self.assertRaisesRegex(PanelError, "counts 2 perspectives"):
            ConsensusPolicy(2, 2).require_panel(panel)


class PanelVotingTests(unittest.TestCase):
    def setUp(self):
        self.panel = parse_panel_definition(PANEL_SOURCE)
        self.policy = ConsensusPolicy(2, 3)

    def test_consensus_is_deterministic_and_breakdown_keeps_each_perspective(self):
        cache = {}
        calls = []

        def judge(request):
            calls.append(request)
            return "Approve" if request.perspective != "customer advocate" else "Reject"

        result = assess(self.panel, self.policy, "Approve this proposal?", {"amount": 10},
                        ["Approve", "Reject"], judge, cache=cache)
        self.assertEqual(result.consensus, "Approve")
        self.assertTrue(result.agreement_met)
        self.assertEqual(result.counts, {"Approve": 2, "Reject": 1})
        self.assertEqual([vote.perspective for vote in result.votes], [
            "financial advisor", "customer advocate", "operations manager",
        ])
        self.assertEqual(len({request.cache_key for request in calls}), 3)
        again = assess(self.panel, self.policy, "Approve this proposal?", {"amount": 10},
                       ["Approve", "Reject"], judge, cache=cache)
        self.assertEqual(again.consensus, "Approve")
        self.assertEqual(len(calls), 3)

    def test_a_boolean_does_not_reuse_a_numeric_review(self):
        cache = {}

        def judge(request):
            return "Approve" if request.state is True else "Reject"

        def review(value):
            return assess(self.panel, self.policy, "Ready?", value, ["Approve", "Reject"], judge, cache=cache)

        self.assertEqual(review(1).consensus, "Reject")
        self.assertEqual(review(True).consensus, "Approve")

    def test_no_threshold_vote_produces_no_consensus(self):
        result = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                        lambda request: "Approve" if request.perspective == "financial advisor"
                        else "Reject" if request.perspective == "customer advocate" else None)
        self.assertIsNone(result.consensus)
        self.assertFalse(result.agreement_met)

    def test_abstentions_are_not_counted_as_agreement(self):
        result = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                        lambda request: None if request.perspective == "customer advocate" else "Approve")
        self.assertEqual(result.counts, {"Approve": 2, "Reject": 0})
        self.assertEqual(result.consensus, "Approve")

    def test_unknown_vote_is_refused(self):
        with self.assertRaisesRegex(PanelError, "outside the panel choices"):
            assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                   lambda request: "Maybe")

    def test_cache_key_includes_panel_role_provider_and_judgement_inputs(self):
        perspective = Perspective("financial advisor", "provider A", "family A")
        panel = Panel("review panel", (perspective,))
        base = perspective_request(panel, perspective, "Question?", {"a": [1, 2]}, ["Approve", "Reject"])
        other_provider = perspective_request(
            Panel("review panel", (Perspective("financial advisor", "provider B", "family B"),)),
            Perspective("financial advisor", "provider B", "family B"),
            "Question?", {"a": [1, 2]}, ["Approve", "Reject"],
        )
        other_panel = perspective_request(
            Panel("second panel", (perspective,)), perspective,
            "Question?", {"a": [1, 2]}, ["Approve", "Reject"],
        )
        self.assertNotEqual(base.cache_key, other_provider.cache_key)
        self.assertNotEqual(base.cache_key, other_panel.cache_key)

    def test_cache_separates_judge_handlers_and_reuses_the_same_binding(self):
        cache = {}
        first_calls = []
        second_calls = []

        def first(request):
            first_calls.append(request)
            return "Approve"

        def second(request):
            second_calls.append(request)
            return "Reject"

        first_result = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                              first, cache=cache)
        repeated = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                          first, cache=cache)
        second_result = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                               second, cache=cache)
        self.assertEqual(first_result.consensus, "Approve")
        self.assertEqual(repeated.consensus, "Approve")
        self.assertEqual(second_result.consensus, "Reject")
        self.assertEqual(len(first_calls), 3)
        self.assertEqual(len(second_calls), 3)

    def test_cache_retains_judge_identity_even_for_temporary_callables(self):
        cache = {}
        first = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                       lambda request: "Approve", cache=cache)
        self.assertEqual(first.consensus, "Approve")
        del first
        gc.collect()
        second = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"],
                        lambda request: "Reject", cache=cache)
        self.assertEqual(second.consensus, "Reject")

    def test_batch_judge_identity_is_part_of_the_cache_key(self):
        cache = {}
        first = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"], None,
                       judge_many=lambda requests: ["Approve"] * len(requests), cache=cache)
        second = assess(self.panel, self.policy, "Question?", "state", ["Approve", "Reject"], None,
                        judge_many=lambda requests: ["Reject"] * len(requests), cache=cache)
        self.assertEqual(first.consensus, "Approve")
        self.assertEqual(second.consensus, "Reject")

    def test_independence_is_never_claimed_and_accuracy_is_empirical(self):
        generic = assess(self.panel, self.policy, "Q", "S", ["yes", "no"], lambda request: "yes")
        self.assertEqual(generic.independence_status, "provider-independence-unverified")
        self.assertEqual(generic.accuracy_status, "empirical")
        same_provider = Panel("same", tuple(Perspective(role, "one judge", "one model")
                                             for role in ("a", "b", "c")))
        one = assess(
            same_provider, self.policy, "Q", "S", ["yes", "no"], None,
            provider_bindings={"one judge": PanelJudgeBinding("one judge", "one model", lambda request: "yes")},
        )
        self.assertEqual(one.independence_status, "same-provider-correlated")
        self.assertEqual(one.accuracy_status, "empirical")
        self.assertIn("independence is not assumed", one.evidence_note)
        mixed = Panel("mixed", (Perspective("a", "provider A", "family A"),
                                 Perspective("b", "provider B", "family B"),
                                 Perspective("c", "provider C", None)))
        bindings = {spec: PanelJudgeBinding(spec, family, lambda request: "yes") for spec, family in (
            ("provider A", "family A"), ("provider B", "family B"), ("provider C", "family C"),
        )}
        two = assess(mixed, self.policy, "Q", "S", ["yes", "no"], lambda request: "yes",
                     provider_bindings=bindings)
        self.assertEqual(two.independence_status, "cross-provider-errors-may-still-correlate")

    def test_each_provider_spec_requires_its_exact_trusted_binding(self):
        first = Perspective("financial advisor", "provider A", "family A")
        second = Perspective("customer advocate", "provider B", "family B")
        third = Perspective("operations manager", "provider C", "family C")
        panel = Panel("review panel", (first, second, third))
        calls = {name: [] for name in ("A", "B", "C")}

        def binding(name, choice):
            return PanelJudgeBinding(name, f"family {name[-1]}", lambda request: calls[name[-1]].append(request) or choice)

        with self.assertRaisesRegex(PanelError, "No trusted judge is bound"):
            assess(panel, self.policy, "Question?", "state", ["Approve", "Reject"], None)

        result = assess(
            panel, self.policy, "Question?", "state", ["Approve", "Reject"], None,
            provider_bindings={"provider A": binding("provider A", "Approve"),
                               "provider B": binding("provider B", "Reject"),
                               "provider C": binding("provider C", "Approve")},
        )
        self.assertEqual(result.consensus, "Approve")
        self.assertEqual([len(calls[name]) for name in ("A", "B", "C")], [1, 1, 1])
        self.assertEqual([vote.provider_spec for vote in result.votes], ["provider A", "provider B", "provider C"])

    def test_provider_family_must_match_its_trusted_binding(self):
        panel = Panel("review", (Perspective("advisor", "provider A", "claimed family"),))
        binding = PanelJudgeBinding("provider A", "actual family", lambda request: "yes")
        with self.assertRaisesRegex(PanelError, "different provider family"):
            assess(panel, ConsensusPolicy(1, 1), "Question?", "state", ["yes", "no"], None,
                   provider_bindings={"provider A": binding})

    def test_panel_and_policy_reject_incorrect_python_types(self):
        with self.assertRaisesRegex(PanelError, "Every panel perspective"):
            Panel("review", ("advisor",))
        with self.assertRaisesRegex(PanelError, "whole number"):
            ConsensusPolicy(True, 3)
        with self.assertRaisesRegex(PanelError, "at least one perspective"):
            ConsensusPolicy(1, True)
        with self.assertRaisesRegex(PanelError, "needs an explicit provider specification"):
            Perspective("advisor", provider_family="family A")
        with self.assertRaisesRegex(PanelError, "named text choices"):
            perspective_request(self.panel, self.panel.perspectives[0], "Question?", "state", [1, 2])


class ExistingJudgeBoundaryTests(unittest.TestCase):
    def test_public_program_runs_three_distinct_panel_votes_and_consensus(self):
        prompts = []

        def judge(question, state, choices, meanings):
            prompts.append(question)
            chosen = "reject" if "customer advocate" in question else "approve"
            return {choice: Fraction(1) if choice == chosen else Fraction(0) for choice in choices}

        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a $10,000 marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus and let votes (list of text) be the breakdown.
'''
        program = compile_source(source)
        world = program.run(lambda *_: None, judge=judge, testing=True)
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(world.globals.vars["votes"], [
            "financial advisor: approve", "customer advocate: reject", "operations manager: approve",
        ])
        self.assertEqual(len(prompts), 3)
        self.assertEqual(len({question for question in prompts}), 3)
        self.assertTrue(all("Treat this as one perspective" in question for question in prompts))
        self.assertEqual(len(world.answers), 3)

    def test_real_panel_program_refuses_private_subject_at_compile_time(self):
        source = '''An approval is one of approve or reject.
A user has a private secret (text).
There is a user called Ada whose secret is "confidential".
A review panel has perspectives:
  "advisor".
  "advocate".
  "operator".
Assess Ada's secret with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_real_panel_program_requires_the_existing_judge_boundary(self):
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a $10,000 marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda *_: None, testing=True)
        self.assertEqual(caught.exception.key, "no_model")

    def test_public_program_rejects_a_non_majority_policy(self):
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a $10,000 marketing spend".
Assess the proposal with the review panel requiring at least 1 of 3 in agreement and let decision (approval, if any) be the consensus.
'''
        with self.assertRaisesRegex(EnglishError, "strict majority"):
            compile_source(source)

    def test_prover_does_not_claim_a_panel_winner_is_guaranteed(self):
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
In every case, the decision is approve.
'''
        results, _, _ = prove_source(source)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "unknown")
        self.assertIn("consensus is computed from panel votes", results[0].message)

    def test_panel_votes_join_the_existing_batch_judge_boundary(self):
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a $10,000 marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
'''
        batches = []

        def judges(requests):
            batches.append(requests)
            return [{choice: Fraction(1) if choice == ("reject" if "customer advocate" in request["question"]
                                       else "approve") else Fraction(0)
                     for choice in request["choices"]} for request in requests]

        world = compile_source(source).run(lambda *_: None, judges=judges, testing=True)
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 3)
        self.assertEqual(len({request["question"] for request in batches[0]}), 3)

    def test_distinct_panel_names_keep_their_judgements_separate(self):
        questions = []
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
A second review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let first decision (approval, if any) be the consensus.
Assess the proposal with the second review panel requiring at least 2 of 3 in agreement and let second decision (approval, if any) be the consensus.
'''

        def judge(question, state, choices, meanings):
            questions.append(question)
            return {choice: Fraction(1) for choice in choices}

        world = compile_source(source).run(lambda *_: None, judge=judge, testing=True)
        self.assertEqual(world.globals.vars["first decision"], "approve")
        self.assertEqual(world.globals.vars["second decision"], "approve")
        self.assertEqual(len(questions), 6)
        self.assertEqual(len(world.answers), 6)
        self.assertTrue(any("with the review panel" in question for question in questions))
        self.assertTrue(any("with the second review panel" in question for question in questions))


if __name__ == "__main__":
    unittest.main()
