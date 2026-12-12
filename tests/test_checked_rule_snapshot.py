from fractions import Fraction
import unittest

from englishscript import compile_source
from englishscript._checked_rules import CheckedRuleEvidence, bind, install, withdraw, apply
from englishscript._distill import (
    ConfirmationAuthority, DistillationDriftPolicy, DistillationPolicy,
    FieldCondition, RuleProposal,
)
from englishscript._snapshots import capture, restore
from englishscript.lexer import EnglishError

TARGET = """To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
"""


def evidence_for(world):
    slot = world.revisions["calculate discount"]
    invoke = slot.revisions[slot.active_rev]["invoke"]
    authority = ConfirmationAuthority("reviewer", b"r" * 32)
    proposal = RuleProposal(
        "The answer is 10% of the purchase.",
        FieldCondition("purchase", "greater_than", 0),
    )
    def rows(start, count):
        result = []
        for value in range(start, start + count):
            inputs = {"purchase": value}
            result.append(authority.confirm(f"purchase-{value}", inputs,
                                            invoke(world, inputs, nested=False)))
        return result
    training = authority.seal_dataset(slot, "training", rows(100, 3))
    holdout = authority.seal_dataset(slot, "holdout", rows(200, 2), proposal=proposal)
    return CheckedRuleEvidence(
        training, holdout, proposal,
        DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
        DistillationDriftPolicy(sample_every=1, maximum_samples=8),
        {"reviewer": b"r" * 32},
    )


class CheckedRuleSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.world = compile_source(TARGET).run(out=lambda _text: None, testing=True)
        self.world._forgettable_fields = frozenset()
        self.world.history_slots = frozenset()
        bind(self.world, {"weekday rate": evidence_for(self.world)})

    def test_restore_refuses_a_snapshot_predating_admission(self):
        snapshot = capture(self.world)
        install(self.world, "weekday rate", "calculate discount")
        with self.assertRaisesRegex(EnglishError, "changed its authority"):
            restore(self.world, snapshot)
        self.assertIn("weekday rate", self.world._checked_rules_active)

    def test_restore_refuses_a_snapshot_predating_withdrawal(self):
        install(self.world, "weekday rate", "calculate discount")
        snapshot = capture(self.world)
        withdraw(self.world, "weekday rate", "calculate discount")
        with self.assertRaisesRegex(EnglishError, "changed its authority"):
            restore(self.world, snapshot)
        self.assertNotIn("weekday rate", self.world._checked_rules_active)

    def test_admit_then_withdraw_cannot_cross_an_older_snapshot(self):
        snapshot = capture(self.world)
        install(self.world, "weekday rate", "calculate discount")
        withdraw(self.world, "weekday rate", "calculate discount")
        self.assertEqual(self.world._checked_rules_active, {})
        with self.assertRaisesRegex(EnglishError, "changed its authority"):
            restore(self.world, snapshot)

    def test_sampled_dispatch_changes_drift_counters_and_invalidates_snapshot(self):
        install(self.world, "weekday rate", "calculate discount")
        snapshot = capture(self.world)
        answer = apply(self.world, "calculate discount", {"purchase": Fraction(100)},
                       lambda inputs: Fraction(inputs["purchase"], 10))
        self.assertEqual(answer, Fraction(10))
        self.assertEqual(self.world._distillation_monitor[next(iter(self.world._distillation_monitor))]["samples"], 1)
        with self.assertRaisesRegex(EnglishError, "changed its authority"):
            restore(self.world, snapshot)


if __name__ == "__main__":
    unittest.main()
