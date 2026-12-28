from fractions import Fraction
from types import SimpleNamespace
import unittest

from englishscript._checked_rules import CheckedRuleEvidence, apply, bind, install, withdraw
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
)
from englishscript._revision import initialize_revisions, offer_revision, restore_revision, seal_contract
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World
from englishscript.lexer import EnglishError


TARGET = "calculate discount"
KEYS = {"reviewer": b"r" * 32}
RULE_SOURCE = "The answer is 10% of the purchase."
RULE_PROPOSAL = RuleProposal(RULE_SOURCE, FieldCondition("purchase", "greater_than", 0))
TEACHER_WITH_DRIFT = """If the purchase is greater than $100:
  The answer is 5% of the purchase.
Otherwise:
  The answer is 10% of the purchase."""


def make_world(source=RULE_SOURCE, *, drift=DistillationDriftPolicy()):
    contract = seal_contract(
        TARGET,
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
    authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])

    def confirm(value, split):
        return authority.confirm(f"{split}-{value}", {"purchase": value}, Fraction(value, 10))

    training = authority.seal_dataset(slot, "training", [confirm(i, "train") for i in (1, 2, 3)])
    holdout = authority.seal_dataset(slot, "holdout", [confirm(i, "hold") for i in (10, 11)],
                                     proposal=RULE_PROPOSAL)
    evidence = CheckedRuleEvidence(
        training,
        holdout,
        RULE_PROPOSAL,
        DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
        drift,
        KEYS,
    )
    return world, slot, evidence


def apply_evidence(world, evidence, *names):
    bind(world, {name: evidence for name in names})
    install(world, names[0], TARGET)


def switch(world, revision):
    error = restore_revision(world, TARGET, revision)
    if error is not None:
        raise AssertionError(error)
    world._commit_pending_swaps()


class CheckedRuleStaleRouteTests(unittest.TestCase):
    def test_switch_away_and_back_without_dispatch_discards_old_route(self):
        world, slot, evidence = make_world()
        apply_evidence(world, evidence, "discount")
        proposed = offer_revision(world, TARGET, "The answer is 5% of the purchase.")
        self.assertIsNotNone(proposed.revision)
        world._commit_pending_swaps()
        self.assertEqual(world._checked_rules_active, {})
        switch(world, 1)
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(world._checked_rules_switch_epochs[TARGET], 2)
        calls = []
        result = apply(world, TARGET, {"purchase": 100}, lambda inputs: calls.append(inputs) or "teacher")
        self.assertEqual(result, "teacher")
        self.assertEqual(len(calls), 1)
        self.assertEqual(world._checked_rules_active, {})

    def test_a_different_strand_pin_falls_back_without_removing_admission(self):
        world, slot, evidence = make_world()
        apply_evidence(world, evidence, "discount")
        proposed = offer_revision(world, TARGET, "The answer is 5% of the purchase.")
        self.assertEqual(proposed.revision, 2)
        strand = SimpleNamespace(revision_pins={TARGET: 2}, revision_fuel=None)
        world.strands = SimpleNamespace(current=strand, count=1)
        result = apply(world, TARGET, {"purchase": 100}, lambda _inputs: "pinned teacher")
        self.assertEqual(result, "pinned teacher")
        self.assertEqual(len(world._checked_rules_active), 1)
        world.strands = None
        self.assertEqual(apply(world, TARGET, {"purchase": 100}, lambda _inputs: "fallback"), Fraction(10))
        self.assertEqual(len(world._checked_rules_active), 1)

    def test_drift_disabled_evidence_cannot_be_readmitted_through_another_name(self):
        drift = DistillationDriftPolicy(sample_every=1, maximum_samples=8, maximum_disagreements=0)
        world, _slot, evidence = make_world(TEACHER_WITH_DRIFT, drift=drift)
        apply_evidence(world, evidence, "weekday rate", "alternate name")
        result = apply(world, TARGET, {"purchase": 200}, lambda _inputs: "fallback")
        self.assertEqual(result, Fraction(10))
        withdraw(world, "weekday rate", TARGET)
        with self.assertRaisesRegex(EnglishError, "disabled after drift"):
            install(world, "alternate name", TARGET)

    def test_install_uses_world_fuel_when_strand_manager_has_no_current_strand(self):
        world, _slot, evidence = make_world()
        bind(world, {"discount": evidence})
        world.strands = SimpleNamespace(current=None, count=0)
        self.assertTrue(install(world, "discount", TARGET))
        self.assertIsNone(world.revision_fuel)

    def test_intentional_withdrawal_allows_a_fresh_admission(self):
        world, _slot, evidence = make_world()
        apply_evidence(world, evidence, "discount")
        withdraw(world, "discount", TARGET)
        self.assertTrue(install(world, "discount", TARGET))


if __name__ == "__main__":
    unittest.main()
