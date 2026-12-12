from dataclasses import replace
from fractions import Fraction
import unittest

from englishscript._revision import (
    dispatch_revision,
    initialize_revisions,
    offer_revision,
    restore_revision,
    seal_contract,
)
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World


BASE = "The answer is 10% of the purchase."
REVISED = "The answer is 20% of the purchase."


def make_world():
    contract = seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )
    world = World(out=lambda _text: None)
    candidate, error = verify_candidate_rewrite(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
    if error:
        raise AssertionError(error)
    slot, error = initialize_revisions(world, contract, candidate)
    if error:
        raise AssertionError(error)
    return world


class RevisionIdentityTests(unittest.TestCase):
    def test_original_revision_rejects_replaced_callable_record(self):
        world = make_world()
        revision = world.revisions["calculate discount"].revisions[1]
        revision["invoke"] = lambda *_args, **_kwargs: Fraction(999)

        self.assertIn("not certified", restore_revision(world, "calculate discount", 1))
        with self.assertRaisesRegex(ValueError, "not executable"):
            dispatch_revision(world, "calculate discount", {"purchase": 100})

    def test_tuple_record_cannot_replace_a_certified_dictionary(self):
        world = make_world()
        slot = world.revisions["calculate discount"]
        record = slot.revisions[1]
        slot.revisions[1] = (record["implementation"], record["invoke"])

        self.assertIn("not certified", restore_revision(world, "calculate discount", 1))
        with self.assertRaisesRegex(ValueError, "not executable"):
            dispatch_revision(world, "calculate discount", {"purchase": 100})

    def test_revised_revision_rejects_record_replacement_and_cross_slot_swap(self):
        world = make_world()
        self.assertEqual(offer_revision(world, "calculate discount", REVISED).revision, 2)
        world.settle()
        slot = world.revisions["calculate discount"]
        original = slot.revisions[1]
        revised = slot.revisions[2]
        slot.revisions[1], slot.revisions[2] = revised, original

        with self.assertRaisesRegex(ValueError, "not executable"):
            dispatch_revision(world, "calculate discount", {"purchase": 100})
        self.assertIn("not certified", restore_revision(world, "calculate discount", 2))

    def test_certified_slot_cannot_be_substituted_from_another_world(self):
        first = make_world()
        second = make_world()
        first.revisions["calculate discount"] = second.revisions["calculate discount"]

        with self.assertRaisesRegex(ValueError, "not certified"):
            dispatch_revision(first, "calculate discount", {"purchase": 100})

    def test_changed_candidate_source_is_not_accepted_as_the_certified_revision(self):
        world = make_world()
        slot = world.revisions["calculate discount"]
        record = slot.revisions[1]
        record["implementation"] = replace(record["implementation"], source=REVISED)

        with self.assertRaisesRegex(ValueError, "not executable"):
            dispatch_revision(world, "calculate discount", {"purchase": 100})

    def test_proved_repeat_that_exceeds_revision_fuel_is_refused_before_dispatch(self):
        world = make_world()
        candidate = (
            "Repeat 100001 times:\n"
            "  Each time round, the purchase is at least $0.\n"
            "  Let step be 1.\n"
            "The answer is 10% of the purchase."
        )
        proposal = offer_revision(world, "calculate discount", candidate)

        self.assertIn("static execution bound", proposal.error)
        self.assertEqual(set(world.revisions["calculate discount"].revisions), {1})
        checked, error = verify_candidate_rewrite(
            VerbSlot("calculate discount", world.revisions["calculate discount"].sealed_contract, {}, 1),
            candidate,
        )
        self.assertIsNone(error)
        self.assertIsNotNone(checked)
        second_world = World(out=lambda _text: None)
        slot, error = initialize_revisions(second_world, world.revisions["calculate discount"].sealed_contract, checked)
        self.assertIsNone(slot)
        self.assertIn("static execution bound", error)


if __name__ == "__main__":
    unittest.main()
