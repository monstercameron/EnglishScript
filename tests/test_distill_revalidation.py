from fractions import Fraction
import unittest
from unittest.mock import patch

from englishscript._distill import ConfirmationAuthority, DistillationPolicy, distill_rule
from tests.test_distill import make_slot, examples, proposal, admit_examples
import englishscript._distill as distill_module


class DistillRevalidationTests(unittest.TestCase):
    def test_signed_inputs_are_snapshotted_before_proof_and_validation(self):
        slot = make_slot()
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        training = [authority.confirm(f"train-{value}", {"purchase": value}, Fraction(1))
                    for value in (10, 11, 12)]
        held_out = [authority.confirm(f"held-{value}", {"purchase": value}, Fraction(1))
                    for value in (13, 14)]
        proposal_value = proposal()
        training_set = authority.seal_dataset(slot, "training", training)
        holdout_set = authority.seal_dataset(slot, "holdout", held_out, proposal=proposal_value)
        verifier = distill_module.verify_candidate_rewrite

        def mutate_after_signature_check(*args, **kwargs):
            result = verifier(*args, **kwargs)
            for row in training_set.rows + holdout_set.rows:
                row.inputs["purchase"] = 10
            return result

        with patch.object(distill_module, "verify_candidate_rewrite", side_effect=mutate_after_signature_check):
            rule, decision = distill_rule(
                slot, training_set, holdout_set, proposal_value,
                policy=DistillationPolicy(minimum_support=3, minimum_held_out_matches=2),
                trusted_confirmers={"reviewer": b"r" * 32},
            )
        self.assertIsNone(rule)
        self.assertFalse(decision.admitted)
        self.assertIn("confirmed example", decision.reason)

    def test_unchanged_signed_examples_still_admit(self):
        authority = ConfirmationAuthority("reviewer", b"r" * 32)
        rule, decision = admit_examples(
            make_slot(), examples(1, 3, authority), examples(10, 2, authority), proposal(),
            policy=DistillationPolicy(minimum_support=3, minimum_held_out_matches=2),
            trusted_confirmers={"reviewer": b"r" * 32},
        )
        self.assertTrue(decision.admitted, decision.reason)
        self.assertIsNotNone(rule)


if __name__ == "__main__":
    unittest.main()
