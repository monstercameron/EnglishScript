from dataclasses import replace
from fractions import Fraction
import unittest
from unittest.mock import patch

from englishscript._distill import (
    ConfirmedExample,
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
    _valid_confirmation,
    distill_rule,
)
from englishscript._revision import initialize_revisions, seal_contract
from englishscript.pgre import VerbSlot, verify_candidate_rewrite, distill_rule as _distill_rule
from englishscript.runtime import World


def contract_and_world(source="The answer is 10% of the purchase."):
    contract = seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )
    verifier_slot = VerbSlot(contract.verb_id, contract, {}, 1)
    initial, error = verify_candidate_rewrite(verifier_slot, source)
    if error is not None:
        raise AssertionError(error)
    world = World(out=lambda _text: None)
    slot, error = initialize_revisions(world, contract, initial)
    if error is not None:
        raise AssertionError(error)
    return world, slot


def confirmed(start, count, authority, expected=lambda value: Fraction(value, 10)):
    return [
        authority.confirm(f"purchase-{index}", {"purchase": index}, expected(index))
        for index in range(start, start + count)
    ]


def admit(world, slot, *, source="The answer is 10% of the purchase.", guard=None,
          drift=DistillationDriftPolicy(sample_every=1, maximum_samples=8)):
    authority = ConfirmationAuthority("reviewer", b"r" * 32)
    training = confirmed(1, 3, authority)
    held_out = confirmed(10, 2, authority)
    training = authority.seal_dataset(slot, "training", training)
    proposal = RuleProposal(source, guard or FieldCondition("purchase", "greater_than", 0))
    held_out = authority.seal_dataset(slot, "holdout", held_out, proposal=proposal)
    return _distill_rule(
        slot,
        training,
        held_out,
        proposal,
        policy=DistillationPolicy(minimum_support=3, minimum_held_out_matches=2,
                                  maximum_latency_ms=1000),
        drift_policy=drift,
        trusted_confirmers={"reviewer": b"r" * 32},
    )


class DistillationDriftTests(unittest.TestCase):
    def test_live_sample_disagreement_deactivates_and_returns_admitted_route(self):
        world, slot = contract_and_world("The answer is 5% of the purchase.")
        rule, decision = admit(world, slot)
        self.assertTrue(decision.admitted)
        fallback_calls = []
        fallback = lambda values: fallback_calls.append(values) or Fraction(99)
        answer = rule.run({"purchase": 100}, fallback, world=world)
        self.assertEqual(answer, Fraction(5))
        self.assertEqual(fallback_calls, [])
        self.assertEqual(world.distillation_audit[0].decision, "disagreement")
        self.assertEqual(world.distillation_audit[-1].decision, "deactivated")
        self.assertEqual(rule.run({"purchase": 100}, fallback, world=world), Fraction(99))
        self.assertEqual(len(fallback_calls), 1)

    def test_matching_samples_are_deterministic_and_do_not_call_fallback(self):
        world, slot = contract_and_world()
        rule, decision = admit(world, slot, drift=DistillationDriftPolicy(
            sample_every=2, maximum_samples=8,
        ))
        self.assertTrue(decision.admitted)
        fallback_calls = []
        fallback = lambda values: fallback_calls.append(values) or Fraction(99)
        self.assertEqual(rule.run({"purchase": 100}, fallback, world=world), Fraction(10))
        self.assertEqual(getattr(world, "distillation_audit", []), [])
        self.assertEqual(rule.run({"purchase": 100}, fallback, world=world), Fraction(10))
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched"])
        self.assertEqual(fallback_calls, [])

    def test_teacher_failure_deactivates_and_uses_fallback_once(self):
        world, slot = contract_and_world()
        rule, decision = admit(world, slot)
        self.assertTrue(decision.admitted)
        calls = []
        fallback = lambda values: calls.append(values) or Fraction(7)
        with patch.object(world, "consume_revision_step", side_effect=[None, RuntimeError("teacher failed")]):
            answer = rule.run({"purchase": 100}, fallback, world=world)
        self.assertEqual(answer, Fraction(7))
        self.assertEqual(len(calls), 1)
        self.assertEqual([row.decision for row in world.distillation_audit], ["teacher_failure", "deactivated"])

    def test_active_revision_binding_and_replaced_rule_fail_closed(self):
        world, slot = contract_and_world()
        rule, decision = admit(world, slot)
        self.assertTrue(decision.admitted)
        fallback = lambda values: "fallback"
        replacement = replace(rule, evaluate=lambda values: Fraction(0))
        self.assertEqual(replacement.run({"purchase": 100}, fallback, world=world), "fallback")
        self.assertTrue(rule.run({"purchase": 100}, fallback) == "fallback")
        slot.active_rev += 1
        self.assertEqual(rule.run({"purchase": 100}, fallback, world=world), "fallback")
        self.assertEqual(world.distillation_audit[-1].decision, "deactivated")

    def test_guard_precondition_failure_uses_fallback_once(self):
        world, slot = contract_and_world()
        rule, decision = admit(
            world,
            slot,
            guard=FieldCondition("purchase", "at_least", -10),
        )
        self.assertTrue(decision.admitted)
        calls = []
        fallback = lambda values: calls.append(values) or "teacher"
        self.assertEqual(rule.run({"purchase": -1}, fallback, world=world), "teacher")
        self.assertEqual(len(calls), 1)
        self.assertEqual(getattr(world, "distillation_audit", []), [])

    def test_duplicate_confirmed_inputs_cannot_inflate_support(self):
        world, slot = contract_and_world()
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        training = [
            authority.confirm("first", {"purchase": 10}, Fraction(1)),
            authority.confirm("second", {"purchase": 10}, Fraction(1)),
            authority.confirm("third", {"purchase": 10}, Fraction(1)),
        ]
        with self.assertRaisesRegex(ValueError, "distinct inputs"):
            authority.seal_dataset(slot, "training", training)

    def test_result_parity_preserves_boolean_and_number_types(self):
        _, slot = contract_and_world()
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        for index, wrong_type in enumerate((True, 1)):
            training = [
                authority.confirm(f"first-{index}", {"purchase": 10}, wrong_type),
                authority.confirm(f"second-{index}", {"purchase": 11}, Fraction(11, 10)),
                authority.confirm(f"third-{index}", {"purchase": 12}, Fraction(6, 5)),
            ]
            rule, decision = _distill_rule(
                slot,
                authority.seal_dataset(slot, "training", training),
                authority.seal_dataset(
                    slot, "holdout", confirmed(20 + index * 3, 2, authority),
                    proposal=RuleProposal("The answer is 10% of the purchase.",
                                          FieldCondition("purchase", "greater_than", 0)),
                ),
                RuleProposal("The answer is 10% of the purchase.", FieldCondition("purchase", "greater_than", 0)),
                policy=DistillationPolicy(minimum_support=3, minimum_held_out_matches=2,
                                          maximum_latency_ms=1000),
                trusted_confirmers={"reviewer": b"r" * 32},
            )
            self.assertIsNone(rule)
            self.assertIn("confirmed example", decision.reason)


    def test_confirmation_signature_binds_exact_numeric_types(self):
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        original = authority.confirm("purchase", {"purchase": 1}, 1)
        trusted = {"reviewer": b"r" * 32}
        self.assertTrue(_valid_confirmation(original, trusted))
        self.assertFalse(_valid_confirmation(replace(original, expected=Fraction(1)), trusted))
        self.assertFalse(_valid_confirmation(
            replace(original, inputs={"purchase": Fraction(1)}), trusted
        ))

    def test_missing_fallback_is_a_clear_error(self):
        world, slot = contract_and_world()
        rule, decision = admit(world, slot)
        self.assertTrue(decision.admitted)
        with self.assertRaisesRegex(TypeError, "fallback callable is required"):
            rule.run({"purchase": 100}, None, world=world)

    def test_monitor_state_uses_fresh_admission_identity(self):
        world, first_slot = contract_and_world()
        first, first_decision = admit(world, first_slot)
        self.assertTrue(first_decision.admitted)
        first.run({"purchase": 100}, lambda values: None, world=world)
        keys = tuple(world._distillation_monitor)
        self.assertEqual(len(keys), 1)
        self.assertNotIsInstance(keys[0], int)
        other_world, other_slot = contract_and_world()
        second, second_decision = admit(other_world, other_slot)
        self.assertTrue(second_decision.admitted)
        second.run({"purchase": 100}, lambda values: None, world=other_world)
        self.assertNotEqual(keys[0], next(iter(other_world._distillation_monitor)))

    def test_non_ascii_receipt_fails_closed(self):
        _, slot = contract_and_world()
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        training = confirmed(1, 3, authority)
        bad = replace(training[0], receipt="reviewer:" + "☃" * 64)
        training[0] = bad
        self.assertFalse(_valid_confirmation(bad, {"reviewer": b"r" * 32}))
        with self.assertRaisesRegex(ValueError, "valid confirmation"):
            authority.seal_dataset(slot, "training", training)

    def test_recursive_confirmation_payload_fails_closed(self):
        _, slot = contract_and_world()
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        cyclic = []
        cyclic.append(cyclic)
        training = [
            ConfirmedExample("cycle", {"purchase": cyclic}, Fraction(0), "reviewer:" + "0" * 64),
            *confirmed(2, 2, authority),
        ]
        self.assertFalse(_valid_confirmation(training[0], {"reviewer": b"r" * 32}))
        with self.assertRaisesRegex(ValueError, "valid confirmation"):
            authority.seal_dataset(slot, "training", training)


if __name__ == "__main__":
    unittest.main()
