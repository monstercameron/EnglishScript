from fractions import Fraction
import unittest

from englishscript._distill import (
    ConfirmedExample,
    ConfirmedDataset,
    ConfirmationAuthority,
    _freeze,
    _snapshot_attested_value,
    _snapshot_dataset,
    _typed_fingerprint,
    _valid_dataset,
)
from englishscript._revision import seal_contract
from englishscript.pgre import VerbSlot


class DistillValueBoundsTests(unittest.TestCase):
    def setUp(self):
        contract = seal_contract(
            "calculate discount",
            (("for", "purchase", "money"),),
            "money",
            pre_texts=("the purchase is at least $0",),
            post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
        )
        self.slot = VerbSlot(contract.verb_id, contract, {}, 1)
        self.authority = ConfirmationAuthority("reviewer", b"r" * 32)
        self.trusted = {"reviewer": b"r" * 32}

    @staticmethod
    def shared_dag(levels=13):
        value = ["leaf"]
        for _ in range(levels):
            value = [value, value]
        return value

    def test_shallow_shared_values_remain_valid(self):
        shared = ["memo", 7]
        reused = [shared, shared]
        self.assertEqual(_typed_fingerprint(reused)[0], "list")
        self.assertEqual(_freeze(reused)[0], "list")
        self.assertEqual(_snapshot_attested_value(reused), reused)
        row = self.authority.confirm("small-reuse", {"purchase": 1, "metadata": reused}, Fraction(1, 10))
        dataset = self.authority.seal_dataset(self.slot, "training", [row])
        self.assertTrue(_valid_dataset(self.slot, dataset, "training", self.trusted))

    def test_exponential_shared_values_fail_closed_with_bounded_work(self):
        oversized = self.shared_dag()
        for operation in (_typed_fingerprint, _freeze, _snapshot_attested_value):
            with self.subTest(operation=operation.__name__):
                with self.assertRaises(TypeError):
                    operation(oversized)
        with self.assertRaises(TypeError):
            self.authority.confirm("oversized", {"purchase": 1, "metadata": oversized}, Fraction(1, 10))

    def test_sealing_and_revalidation_reject_oversized_mutated_evidence(self):
        row = self.authority.confirm("mutable", {"purchase": 1}, Fraction(1, 10))
        dataset = self.authority.seal_dataset(self.slot, "training", [row])
        row.inputs["metadata"] = self.shared_dag()
        self.assertFalse(_valid_dataset(self.slot, dataset, "training", self.trusted))
        forged = ConfirmedExample("oversized", {"purchase": 1, "metadata": self.shared_dag()},
                                  Fraction(1, 10), "reviewer:" + "0" * 64)
        with self.assertRaisesRegex(ValueError, "valid confirmation"):
            self.authority.seal_dataset(self.slot, "training", [forged])
        untrusted_dataset = ConfirmedDataset(
            self.slot.verb_id, self.slot.sealed_contract.contract_sha256, "training", (forged,),
            "reviewer", "0" * 64,
        )
        self.assertIsNone(_snapshot_dataset(untrusted_dataset))
        self.assertFalse(_valid_dataset(self.slot, untrusted_dataset, "training", self.trusted))


if __name__ == "__main__":
    unittest.main()
