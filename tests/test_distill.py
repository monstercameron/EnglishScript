from dataclasses import replace
from fractions import Fraction
import unittest
from unittest.mock import patch

from englishscript._distill import (
    ConfirmedExample,
    ConfirmationAuthority,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
)
from englishscript._revision import seal_contract
from englishscript.pgre import VerbSlot, distill_rule


def make_slot():
    contract = seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )
    return VerbSlot(contract.verb_id, contract, {}, 1)


def examples(start, count, authority):
    return [
        authority.confirm(
            f"ticket-{purchase}",
            {"purchase": purchase},
            Fraction(purchase, 10),
        )
        for purchase in range(start, start + count)
    ]


def proposal(source="The answer is 10% of the purchase.", guard=None):
    return RuleProposal(
        source,
        guard or FieldCondition("purchase", "greater_than", 0),
    )


def admit_examples(slot, confirmed, held_out, proposal, **options):
    authority_id, key = next(iter(options["trusted_confirmers"].items()))
    authority = ConfirmationAuthority(authority_id, key)
    training_set = authority.seal_dataset(slot, "training", confirmed)
    held_out_set = authority.seal_dataset(slot, "holdout", held_out, proposal=proposal)
    return distill_rule(slot, training_set, held_out_set, proposal, **options)


class DistillTests(unittest.TestCase):
    def setUp(self):
        self.policy = DistillationPolicy(minimum_support=3, minimum_held_out_matches=2)
        self.authority = ConfirmationAuthority("reviewer", b"r" * 32)
        self.trusted = {"reviewer": b"r" * 32}


    def test_dataset_manifest_is_required_and_contract_bound(self):
        first = make_slot()
        other_contract = seal_contract(
            "calculate fee",
            (("for", "purchase", "money"),),
            "money",
            pre_texts=("the purchase is at least $0",),
            post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
        )
        other = VerbSlot(other_contract.verb_id, other_contract, {}, 1)
        training_rows = examples(1, 3, self.authority)
        held_rows = examples(10, 2, self.authority)
        training = self.authority.seal_dataset(first, "training", training_rows)
        held = self.authority.seal_dataset(first, "holdout", held_rows, proposal=proposal())
        rule, decision = distill_rule(
            first, training_rows, held_rows, proposal(), policy=self.policy, trusted_confirmers=self.trusted
        )
        self.assertIsNone(rule)
        self.assertIn("separately sealed", decision.reason)
        rule, decision = distill_rule(
            other, training, held, proposal(), policy=self.policy, trusted_confirmers=self.trusted
        )
        self.assertIsNone(rule)
        self.assertIn("separately sealed", decision.reason)
        removed = replace(training, rows=training.rows[:-1])
        rule, decision = distill_rule(
            first, removed, held, proposal(), policy=self.policy, trusted_confirmers=self.trusted
        )
        self.assertIsNone(rule)
        self.assertIn("separately sealed", decision.reason)
        replacement = self.authority.confirm("replacement", {"purchase": 4}, Fraction(2, 5))
        changed = replace(training, rows=(training.rows[0], replacement, training.rows[2]))
        rule, decision = distill_rule(
            first, changed, held, proposal(), policy=self.policy, trusted_confirmers=self.trusted
        )
        self.assertIsNone(rule)
        self.assertIn("separately sealed", decision.reason)

    def test_public_entry_requires_real_proof_and_disjoint_held_out_parity(self):
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), proposal(),
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertTrue(decision.admitted)
        self.assertEqual(decision.precision, 1.0)
        self.assertEqual(rule.implementation.backend, "prover")
        self.assertEqual(rule.implementation.proof_summary["status"], "holds")
        self.assertTrue(rule.provenance.startswith("distilled_rule("))
        self.assertEqual(rule.run({"Purchase": 100}, lambda _: "fallback"), Fraction(10))
        self.assertEqual(rule.run({"purchase": -1}, lambda _: "fallback"), "fallback")

    def test_unknown_prover_outcome_fails_closed(self):
        with patch("englishscript._distill.verify_candidate_rewrite",
                   return_value=(None, "[unknown] solver could not decide")):
            rule, decision = admit_examples(
                make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), proposal(),
                policy=self.policy, trusted_confirmers=self.trusted,
            )
        self.assertIsNone(rule)
        self.assertFalse(decision.admitted)
        self.assertIn("unknown", decision.reason)

    def test_held_out_overlap_by_input_is_rejected(self):
        training = examples(1, 3, self.authority)
        held_out = [self.authority.confirm("held-out", {"purchase": 1}, Fraction(1, 10))]
        rule, decision = admit_examples(
            make_slot(), training, held_out, proposal(), policy=self.policy, trusted_confirmers=self.trusted
        )
        self.assertIsNone(rule)
        self.assertIn("disjoint", decision.reason)

    def test_confirmed_mismatch_is_rejected_before_admission(self):
        training = examples(1, 3, self.authority)
        training[0] = self.authority.confirm("ticket-1", {"purchase": 1}, Fraction(99))
        rule, decision = admit_examples(
            make_slot(), training, examples(10, 2, self.authority), proposal(),
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("confirmed example", decision.reason)

    def test_held_out_parity_miss_and_insufficient_support_are_rejected(self):
        wrong = proposal(source="""If the purchase is at least $500:
  The answer is 20% of the purchase.
Otherwise:
  The answer is 10% of the purchase.""", guard=FieldCondition("purchase", "greater_than", 0))
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, self.authority), examples(500, 2, self.authority), wrong,
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIsNone(decision.precision)
        self.assertEqual(decision.held_out_matches, 0)
        self.assertIsNone(decision.max_latency_ms)

    def test_holdout_is_signed_for_one_proposal_and_rejection_reveals_no_metrics(self):
        slot = make_slot()
        training = self.authority.seal_dataset(slot, "training", examples(1, 3, self.authority))
        held_rows = examples(10, 2, self.authority)
        intended = proposal()
        held = self.authority.seal_dataset(slot, "holdout", held_rows, proposal=intended)
        narrower = proposal(guard=FieldCondition("purchase", "at_least", 11))
        rule, decision = distill_rule(
            slot, training, held, narrower, policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("proposal", decision.reason)
        self.assertIsNone(decision.implementation)
        self.assertIsNone(decision.precision)
        self.assertEqual(decision.held_out_matches, 0)
        self.assertIsNone(decision.max_latency_ms)
        same, repeated = distill_rule(
            slot, training, held, intended, policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertTrue(repeated.admitted, repeated.reason)
        self.assertTrue(same)
        changed_source = RuleProposal("The answer is 5% of the purchase.", intended.guard)
        changed, changed_decision = distill_rule(
            slot, training, held, changed_source, policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(changed)
        self.assertIn("proposal", changed_decision.reason)
        self.assertIsNone(changed_decision.precision)
        tampered = replace(held, proposal_sha256="0" * 64)
        changed, changed_decision = distill_rule(
            slot, training, tampered, intended, policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(changed)
        self.assertIn("proposal", changed_decision.reason)

    def test_holdout_sealing_requires_proposal_binding(self):
        with self.assertRaisesRegex(ValueError, "sealed for one valid"):
            self.authority.seal_dataset(make_slot(), "holdout", examples(10, 2, self.authority))
        rule, decision = admit_examples(
            make_slot(), examples(1, 2, self.authority), examples(10, 2, self.authority), proposal(),
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("support", decision.reason)

    def test_held_out_guard_error_fails_closed(self):
        raising = proposal(guard=object())
        with self.assertRaisesRegex(ValueError, "one valid"):
            admit_examples(
                make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), raising,
                policy=self.policy, trusted_confirmers=self.trusted,
            )

    def test_fake_confirmation_receipt_is_rejected(self):
        training = examples(1, 3, self.authority)
        training[0] = ConfirmedExample("ticket-1", {"purchase": 1}, Fraction(1, 10), "reviewer:" + "0" * 64)
        with self.assertRaisesRegex(ValueError, "valid confirmation"):
            self.authority.seal_dataset(make_slot(), "training", training)

    def test_guard_is_evaluated_from_typed_fields_and_uses_fallback_outside(self):
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), proposal(),
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertTrue(decision.admitted)
        self.assertEqual(rule.run({"purchase": 100}, lambda _: "fallback"), Fraction(10))
        self.assertEqual(rule.run({"purchase": -1}, lambda _: "fallback"), "fallback")

    def test_guard_cannot_read_unsealed_fields_or_mismatched_types(self):
        invalid = proposal(guard=FieldCondition("subject", "contains", "outage"))
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), invalid,
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("outside the sealed inputs", decision.reason)

    def test_int_and_fraction_forms_cannot_cross_the_training_holdout_split(self):
        training = [self.authority.confirm("train", {"purchase": 1}, Fraction(1, 10))]
        held_out = [self.authority.confirm("holdout", {"Purchase": Fraction(1, 1)}, Fraction(1, 10))]
        rule, decision = admit_examples(
            make_slot(), training, held_out, proposal(guard=FieldCondition("purchase", "equals", 1)),
            policy=DistillationPolicy(minimum_support=1), trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("disjoint", decision.reason)

    def test_duplicate_ids_and_non_finite_inputs_are_rejected(self):
        duplicate_train = [self.authority.confirm("same", {"purchase": 1}, Fraction(1, 10))]
        duplicate_holdout = [self.authority.confirm("same", {"purchase": 2}, Fraction(1, 5))]
        rule, decision = admit_examples(
            make_slot(), duplicate_train, duplicate_holdout, proposal(),
            policy=DistillationPolicy(minimum_support=1), trusted_confirmers=self.trusted,
        )
        self.assertIsNone(rule)
        self.assertIn("unique", decision.reason)
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(TypeError):
                self.authority.confirm("invalid", {"purchase": value}, Fraction(0))

    def test_runtime_checks_proved_action_precondition_before_using_fast_path(self):
        guard = FieldCondition("purchase", "at_least", -10)
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, self.authority), examples(10, 2, self.authority), proposal(guard=guard),
            policy=self.policy, trusted_confirmers=self.trusted,
        )
        self.assertTrue(decision.admitted)
        self.assertEqual(rule.run({"purchase": -1}, lambda _: "fallback"), "fallback")


if __name__ == "__main__":
    unittest.main()
