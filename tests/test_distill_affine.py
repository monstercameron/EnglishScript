from fractions import Fraction
import unittest

from englishscript._distill import ConfirmationAuthority, DistillationPolicy
from englishscript._distill_mining import mine_proposals
from englishscript._revision import seal_contract
from englishscript.pgre import VerbSlot, distill_rule


KEY = b"a" * 32
TRUST = {"reviewer": KEY}
AUTHORITY = ConfirmationAuthority("reviewer", KEY)
POLICY = DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=100)


def make_slot(params=(("for", "purchase", "number"),)):
    contract = seal_contract("calculate adjustment", params, "number")
    return VerbSlot(contract.verb_id, contract, {}, 1)


def examples(values, intercept=Fraction(7, 3), slope=Fraction(2, 5), prefix="train"):
    return [AUTHORITY.confirm(f"{prefix}-{x}", {"purchase": x}, slope * x + intercept)
            for x in values]


def dataset(slot, purpose, rows, proposal=None):
    return AUTHORITY.seal_dataset(slot, purpose, rows, proposal=proposal)


class AffineMiningTests(unittest.TestCase):
    def test_nonzero_fractional_intercept_passes_proof_and_heldout_gates(self):
        verb = make_slot()
        training_rows = examples((1, 2, 3, 4, 5))
        holdout_rows = examples((10, 11), prefix="held")
        training = dataset(verb, "training", training_rows)
        mined = mine_proposals(verb, training, trusted_confirmers=TRUST, minimum_support=3)
        held_out = dataset(verb, "holdout", holdout_rows, proposal=mined[0].proposal)
        self.assertEqual(len(mined), 1)
        self.assertEqual(mined[0].support, 5)
        self.assertIn("+ 35", mined[0].proposal.source)
        self.assertIn("/ 15", mined[0].proposal.source)
        rule, decision = distill_rule(verb, training, held_out, mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertTrue(decision.admitted, decision.reason)
        self.assertEqual(rule.run({"purchase": 20}, lambda _: "fallback"), Fraction(31, 3))

    def test_negative_intercept_and_outlier_boundary_are_exact(self):
        verb = make_slot()
        training_rows = [AUTHORITY.confirm(f"train-{x}", {"purchase": x},
                                           Fraction(3 * x - 2, 4) if x != 2 else 99)
                         for x in (1, 2, 3, 4, 5, 6)]
        mined = mine_proposals(verb, dataset(verb, "training", training_rows),
                               trusted_confirmers=TRUST, minimum_support=3)
        candidate = next(item for item in mined if item.proposal.guard.field == "purchase")
        self.assertEqual(candidate.proposal.guard.value, 3)
        self.assertEqual(candidate.support, 4)
        self.assertIn("- 2", candidate.proposal.source)

    def test_two_distinct_points_still_mine_a_proportional_rule(self):
        verb = make_slot()
        rows = [AUTHORITY.confirm("ratio-one", {"purchase": 1}, Fraction(1, 10)),
                AUTHORITY.confirm("ratio-two", {"purchase": 2}, Fraction(1, 5))]
        mined = mine_proposals(verb, dataset(verb, "training", rows),
                               trusted_confirmers=TRUST, minimum_support=2)
        self.assertEqual(len(mined), 1)
        self.assertEqual(mined[0].support, 2)
        self.assertEqual(mined[0].proposal.guard.value, Fraction(1))

    def test_two_points_are_underdetermined_for_affine_mining(self):
        verb = make_slot()
        training = dataset(verb, "training", examples((1, 2)))
        self.assertEqual(mine_proposals(verb, training, trusted_confirmers=TRUST, minimum_support=2), ())

    def test_conflicting_outputs_for_one_parameter_value_are_not_mined(self):
        verb = make_slot((("for", "purchase", "number"), ("with", "region code", "number")))
        rows = [AUTHORITY.confirm(f"row-{index}", {"purchase": x, "region code": index}, y)
                for index, (x, y) in enumerate(((1, 1), (1, 2), (2, 3), (3, 4)))]
        training = dataset(verb, "training", rows)
        mined = mine_proposals(verb, training, trusted_confirmers=TRUST, minimum_support=2)
        self.assertNotIn("purchase", [item.proposal.guard.field for item in mined])

    def test_unsealed_or_untrusted_training_is_rejected(self):
        verb = make_slot()
        rows = examples((1, 2, 3))
        with self.assertRaisesRegex(ValueError, "training dataset"):
            mine_proposals(verb, rows, trusted_confirmers=TRUST, minimum_support=2)
        sealed = dataset(verb, "training", rows)
        with self.assertRaises(ValueError):
            mine_proposals(verb, sealed, trusted_confirmers={}, minimum_support=2)


if __name__ == "__main__":
    unittest.main()
