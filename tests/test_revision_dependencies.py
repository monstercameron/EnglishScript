import unittest
from englishscript._revision import _verify_revision_candidate, register_verified_revision, seal_contract
from englishscript.pgre import VerbSlot

BASE = "The answer is 10% of the purchase."
VOLUME = """If the purchase is at least $500:
  The answer is 20% of the purchase.
The answer is 5% of the purchase."""

class RevisionAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.contract = seal_contract(
            "calculate discount", (("for", "purchase", "money"),), "money",
            pre_texts=("the purchase is at least $0",),
            post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
        )
        self.slot = VerbSlot(self.contract.verb_id, self.contract, {}, 1)

    def test_admission_accepts_the_proof_bound_to_its_source_and_context(self):
        implementation, error = _verify_revision_candidate(self.slot, BASE)
        self.assertIsNone(error)
        invoke = lambda *_args, **_kwargs: None
        self.slot.revisions[1] = {"implementation": implementation, "invoke": invoke, "type_prelude": ""}
        self.assertTrue(register_verified_revision(self.slot, 1, implementation, invoke))

    def test_admission_rejects_proof_borrowed_from_another_source(self):
        implementation, error = _verify_revision_candidate(self.slot, BASE)
        borrowed, borrowed_error = _verify_revision_candidate(self.slot, VOLUME)
        self.assertIsNone(error)
        self.assertIsNone(borrowed_error)
        implementation = implementation.__class__(
            verb_id=implementation.verb_id,
            contract_sha256=implementation.contract_sha256,
            candidate_sha256=implementation.candidate_sha256,
            source=implementation.source,
            compiled_body=implementation.compiled_body,
            proof_summary=borrowed.proof_summary,
            backend=implementation.backend,
        )
        invoke = lambda *_args, **_kwargs: None
        record = {"implementation": implementation, "invoke": invoke, "type_prelude": ""}
        self.slot.revisions[1] = record
        self.assertFalse(register_verified_revision(self.slot, 1, implementation, invoke))

    def test_admission_rechecks_against_the_pinned_type_prelude(self):
        prelude = "A rate is a kind of thing."
        incompatible_prelude = "A fee is a kind of thing."
        contract = self.contract
        slot = VerbSlot(contract.verb_id, contract, {}, 1)
        implementation, error = _verify_revision_candidate(slot, BASE, type_prelude=prelude)
        self.assertIsNone(error)
        invoke = lambda *_args, **_kwargs: None
        record = {"implementation": implementation, "invoke": invoke, "type_prelude": incompatible_prelude}
        slot.revisions[1] = record
        self.assertFalse(register_verified_revision(slot, 1, implementation, invoke, type_prelude=incompatible_prelude))

if __name__ == "__main__":
    unittest.main()
