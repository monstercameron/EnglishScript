from fractions import Fraction
import unittest

from englishscript._checked_rules import CheckedRuleEvidence, apply, bind, has_bound_rules, install, withdraw
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
)
from englishscript._revision import initialize_revisions, offer_revision, seal_contract
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World
from englishscript.lexer import EnglishError


KEYS = {"reviewer": b"r" * 32}
SOURCE = "The answer is 10% of the purchase."
PROPOSAL = RuleProposal(SOURCE, FieldCondition("purchase", "greater_than", 0))


def create_world(source=SOURCE):
    contract = seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )
    verifier_slot = VerbSlot(contract.verb_id, contract, {}, 1)
    implementation, error = verify_candidate_rewrite(verifier_slot, source)
    if error:
        raise AssertionError(error)
    world = World(out=lambda _text: None)
    slot, error = initialize_revisions(world, contract, implementation)
    if error:
        raise AssertionError(error)
    return world, slot


def evidence_for(slot, expected=lambda value: Fraction(value, 10)):
    authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])
    training_rows = [
        authority.confirm(f"train-{value}", {"purchase": value}, expected(value))
        for value in (1, 2, 3)
    ]
    held_rows = [
        authority.confirm(f"hold-{value}", {"purchase": value}, expected(value))
        for value in (10, 11)
    ]
    training = authority.seal_dataset(slot, "training", training_rows)
    holdout = authority.seal_dataset(slot, "holdout", held_rows, proposal=PROPOSAL)
    return CheckedRuleEvidence(
        training,
        holdout,
        PROPOSAL,
        DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
        DistillationDriftPolicy(sample_every=1, maximum_samples=8),
        KEYS,
    )


class CheckedRulesTests(unittest.TestCase):
    def test_admit_apply_guard_fallback_and_withdraw(self):
        world, slot = create_world()
        bind(world, {"discount fast path": evidence_for(slot)})
        self.assertTrue(has_bound_rules(world))
        installed = install(world, "discount fast path", "calculate discount")
        self.assertTrue(installed.provenance.startswith("distilled_rule("))
        seen = []
        fallback = lambda values: seen.append(values) or "teacher"
        self.assertEqual(apply(world, "calculate discount", {"purchase": 100}, fallback), Fraction(10))
        outside = {"purchase": 0}
        self.assertEqual(apply(world, "calculate discount", outside, fallback), "teacher")
        self.assertEqual(seen[-1], outside)
        withdraw(world, "discount fast path", "calculate discount")
        original = {"purchase": 100}
        self.assertEqual(apply(world, "calculate discount", original, fallback), "teacher")
        self.assertIs(seen[-1], original)

    def test_unbound_and_inactive_calls_pass_original_mapping_to_fallback(self):
        world, _ = create_world()
        original = {"purchase": 12}
        self.assertEqual(apply(world, "calculate discount", original, lambda values: values), original)
        self.assertIs(apply(world, "calculate discount", original, lambda values: values), original)
        empty_world, _ = create_world()
        bind(empty_world, None)
        self.assertFalse(has_bound_rules(empty_world))

    def test_signed_rows_must_agree_with_actual_teacher(self):
        world, slot = create_world("The answer is 5% of the purchase.")
        bind(world, {"discount fast path": evidence_for(slot)})
        with self.assertRaisesRegex(EnglishError, "does not match"):
            install(world, "discount fast path", "calculate discount")

    def test_binding_is_invalidated_when_active_revision_changes(self):
        world, slot = create_world()
        bind(world, {"discount fast path": evidence_for(slot)})
        result = offer_revision(world, "calculate discount", SOURCE)
        self.assertIsNotNone(result.revision)
        world._commit_pending_swaps()
        with self.assertRaisesRegex(EnglishError, "changed after"):
            install(world, "discount fast path", "calculate discount")

    def test_evidence_objects_are_copied_before_admission(self):
        world, slot = create_world()
        evidence = evidence_for(slot)
        bind(world, {"discount fast path": evidence})
        evidence.training.rows[0].inputs["purchase"] = 999
        installed = install(world, "discount fast path", "calculate discount")
        self.assertEqual(installed.run({"purchase": 100}, lambda _: None, world=world), Fraction(10))

    def test_invalid_mapping_entry_fails_closed(self):
        world, _ = create_world()
        with self.assertRaises(EnglishError):
            bind(world, {"discount fast path": object()})


if __name__ == "__main__":
    unittest.main()
