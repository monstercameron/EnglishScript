from dataclasses import replace
from fractions import Fraction
import unittest
from unittest.mock import Mock, patch

from englishscript._checked_rules import CheckedRuleEvidence, apply, bind, install
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
    distill_rule,
)
from englishscript._revision import initialize_revisions, offer_revision, seal_contract
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World
from englishscript.lexer import EnglishError


KEYS = {"reviewer": b"r" * 32}
SOURCE = "The answer is 10% of the purchase."
GUARD = FieldCondition("purchase", "greater_than", 0)
PROPOSAL = RuleProposal(SOURCE, GUARD)


def make_world(source=SOURCE):
    contract = seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )
    seed = VerbSlot(contract.verb_id, contract, {}, 1)
    implementation, error = verify_candidate_rewrite(seed, source)
    if error:
        raise AssertionError(error)
    world = World(out=lambda _text: None)
    slot, error = initialize_revisions(world, contract, implementation)
    if error:
        raise AssertionError(error)
    return world, slot


def make_evidence(slot, *, proposal=PROPOSAL, policy=None):
    authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])

    def row(value, split):
        return authority.confirm(f"{split}-{value}", {"purchase": value}, Fraction(value, 10))

    training = authority.seal_dataset(slot, "training", [row(i, "train") for i in (1, 2, 3)])
    holdout = authority.seal_dataset(slot, "holdout", [row(i, "hold") for i in (10, 11)], proposal=PROPOSAL)
    return CheckedRuleEvidence(
        training,
        holdout,
        proposal,
        policy or DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
        DistillationDriftPolicy(sample_every=1, maximum_samples=8),
        KEYS,
    )


def watch_teacher(world, slot):
    record = slot.revisions[slot.active_rev]
    teacher = Mock(return_value=Fraction(1, 10))
    original = record["invoke"]
    record["invoke"] = teacher
    return record, original, teacher


def allow_test_record(world, slot):
    return patch("englishscript._checked_rules.revision_record_is_intact", return_value=True)


class CheckedRulePreflightTests(unittest.TestCase):
    def test_bad_signature_rejected_before_guard_or_teacher(self):
        world, slot = make_world()
        evidence = make_evidence(slot)
        evidence = replace(evidence, holdout=replace(evidence.holdout, signature="0" * 64))
        bind(world, {"discount": evidence})
        record, original, teacher = watch_teacher(world, slot)
        try:
            with allow_test_record(world, slot), patch("englishscript._checked_rules._guard_matches") as guard, \
                    patch("englishscript._distill._guard_matches") as candidate_guard:
                with self.assertRaises(EnglishError):
                    install(world, "discount", "calculate discount")
                teacher.assert_not_called()
                guard.assert_not_called()
                candidate_guard.assert_not_called()
        finally:
            record["invoke"] = original

    def test_holdout_guard_binding_mismatch_rejected_before_teacher(self):
        world, slot = make_world()
        narrowed = RuleProposal(SOURCE, FieldCondition("purchase", "at_least", 10))
        bind(world, {"discount": make_evidence(slot, proposal=narrowed)})
        record, original, teacher = watch_teacher(world, slot)
        try:
            with allow_test_record(world, slot), patch("englishscript._checked_rules._guard_matches") as guard, \
                    patch("englishscript._distill._guard_matches") as candidate_guard:
                with self.assertRaisesRegex(EnglishError, "not admitted"):
                    install(world, "discount", "calculate discount")
                teacher.assert_not_called()
                guard.assert_not_called()
                candidate_guard.assert_not_called()
        finally:
            record["invoke"] = original

    def test_malformed_confirmation_keys_are_rejected_before_binding(self):
        world, slot = make_world()
        evidence = replace(make_evidence(slot), trusted_confirmers={1: b"x" * 32})
        with patch("englishscript._checked_rules._snapshot_dataset") as snapshot:
            with self.assertRaises(EnglishError):
                bind(world, {"discount": evidence})
            snapshot.assert_not_called()

    def test_invalid_policy_does_not_run_guard_or_teacher(self):
        world, slot = make_world()
        policy = DistillationPolicy(minimum_support=0)
        bind(world, {"discount": make_evidence(slot, policy=policy)})
        record, original, teacher = watch_teacher(world, slot)
        try:
            with allow_test_record(world, slot), patch("englishscript._checked_rules._guard_matches") as guard, \
                    patch("englishscript._distill._guard_matches") as candidate_guard:
                with self.assertRaises(EnglishError):
                    install(world, "discount", "calculate discount")
                teacher.assert_not_called()
                guard.assert_not_called()
                candidate_guard.assert_not_called()
        finally:
            record["invoke"] = original

    def test_oversized_dataset_is_rejected_before_snapshot_copy(self):
        world, slot = make_world()
        evidence = make_evidence(slot)
        oversized = replace(evidence.training, rows=evidence.training.rows * 683)
        evidence = replace(evidence, training=oversized)
        with patch("englishscript._checked_rules._snapshot_dataset") as snapshot:
            with self.assertRaisesRegex(EnglishError, "1 to 2,048"):
                bind(world, {"discount": evidence})
            snapshot.assert_not_called()

    def test_unbounded_candidate_is_rejected_before_guard_evaluation(self):
        world, slot = make_world()
        evidence = make_evidence(slot)
        with patch("englishscript._revision._valid_implementation", return_value=False), \
                patch("englishscript._distill._guard_matches") as guard:
            rule, decision = distill_rule(
                slot,
                evidence.training,
                evidence.holdout,
                evidence.proposal,
                policy=evidence.policy,
                drift_policy=evidence.drift_policy,
                trusted_confirmers=evidence.trusted_confirmers,
            )
        self.assertIsNone(rule)
        self.assertIn("static revision execution allowance", decision.reason)
        guard.assert_not_called()

    def test_successful_admission_stays_pinned_to_its_proved_revision(self):
        world, slot = make_world()
        bind(world, {"discount": make_evidence(slot)})
        install(world, "discount", "calculate discount")
        result = offer_revision(world, "calculate discount", "The answer is 5% of the purchase.")
        self.assertIsNotNone(result.revision)
        world._commit_pending_swaps()
        fallback_calls = []

        def fallback(inputs):
            fallback_calls.append(inputs)
            current = slot.revisions[slot.active_rev]["invoke"]
            return current(world, inputs, nested=False)

        self.assertEqual(apply(world, "calculate discount", {"purchase": 100}, fallback), Fraction(5))
        self.assertEqual(len(fallback_calls), 1)


if __name__ == "__main__":
    unittest.main()
