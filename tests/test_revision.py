from dataclasses import replace
from fractions import Fraction
import unittest
import hashlib
import textwrap

from englishscript._revision import (
    RevisionResult,
    dispatch_revision,
    initialize_revisions,
    offer_revision,
    prepare_compiled_program,
    restore_revision,
    seal_contract,
)
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript.pgre import VerbSlot, VerifiedImpl, verify_candidate_rewrite
from englishscript.runtime import World


BASE = "The answer is 10% of the purchase."
VOLUME = """If the purchase is at least $500:
  The answer is 20% of the purchase.
The answer is 5% of the purchase."""
AGGRESSIVE = "The answer is 30% of the purchase."
NEGATIVE = "The answer is -$5."
FIXED = "The answer is $50."
CAPPED = """Let raw (money) be 20% of the purchase.
If raw is more than $50:
  The answer is $50.
The answer is raw."""


def discount_contract():
    return seal_contract(
        "calculate discount",
        (("for", "purchase", "money"),),
        "money",
        pre_texts=("the purchase is at least $0",),
        post_texts=("the answer is at least $0", "the answer is at most 20% of the purchase"),
    )


def verify(slot, source):
    return verify_candidate_rewrite(slot, source)


class RevisionTests(unittest.TestCase):
    def test_public_source_dispatches_proposed_and_accepted_revision(self):
        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let first be the result.
Calculate discount for $600 and let second be the result.
""")
        world = World(out=lambda _text: None)
        prepare_compiled_program(world, program.compiler)

        program.steps[0](world.globals)
        world.settle()
        self.assertEqual(world.globals.vars["first"], Fraction(60))

        rejected = offer_revision(
            world,
            "calculate discount",
            "The answer is purchase * (purchase / $1) / (purchase / $1 * 10 + 1).",
        )
        self.assertIn("I can't tell", rejected.error)
        broken = offer_revision(world, "calculate discount", "The answer is (purchase / $1) * (purchase / $1) * $1.")
        self.assertIn("When the purchase is $1, the answer is $1", broken.error)
        self.assertEqual(world.revisions["calculate discount"].active_rev, 1)
        self.assertEqual(world.pending_swaps, {})

        accepted = offer_revision(world, "calculate discount", VOLUME)
        self.assertEqual(accepted.revision, 2)
        world.settle()
        program.steps[1](world.globals)
        world.settle()
        self.assertEqual(world.globals.vars["second"], Fraction(120))
        self.assertEqual(world.things, {})
        self.assertEqual(world.libraries, {})
        self.assertTrue(all(result.status == "holds" for result in program.compiler.proof_results))
        self.assertTrue(all(item["status"] == "holds" for item in world.revisions["calculate discount"].revisions[2]["implementation"].proof_summary["obligations"]))

    def test_compiled_program_run_keeps_the_original_revision(self):
        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let original be the result.
""")

        world = program.run(out=lambda _text: None)

        self.assertEqual(world.globals.vars["original"], Fraction(60))
        self.assertEqual(world.revisions["calculate discount"].active_rev, 1)

    def test_rewritable_opt_in_refuses_an_unproved_original_at_compile_time(self):
        source = """To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 30% of the purchase.
"""

        with self.assertRaises(EnglishError) as raised:
            compile_source(source)

        self.assertIn("doesn't hold", str(raised.exception))

    def test_async_program_stages_and_dispatches_the_original_revision(self):
        import asyncio

        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let original be the result.
Calculate discount for $600 and let revised be the result.
""")
        proposals = []

        def propose(world):
            proposals.append(offer_revision(world, "calculate discount", VOLUME))

        world = asyncio.run(program.run_async(out=lambda _text: None, on_world=propose))

        self.assertEqual(world.globals.vars["original"], Fraction(60))
        self.assertEqual(world.globals.vars["revised"], Fraction(120))
        self.assertEqual(len(proposals), 1)
        self.assertIsNone(proposals[0].error)
        self.assertEqual(world.revisions["calculate discount"].active_rev, 2)

    def test_async_strand_keeps_its_first_revision_across_swap_and_refusal(self):
        import asyncio

        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let before be the result.
Ask "Install?" and let confirmation (text) be the reply.
Calculate discount for $600 and let after be the result.
""")
        state = {}
        observed = []

        def on_world(world):
            state["world"] = world

        async def ask(_question):
            world = state["world"]
            strand = world.strands.strands[0]
            observed.append(dict(strand.revision_pins))
            rejected = offer_revision(world, "calculate discount", NEGATIVE)
            self.assertIsNotNone(rejected.error)
            self.assertEqual(strand.revision_pins, {"calculate discount": 1})
            accepted = offer_revision(world, "calculate discount", VOLUME)
            self.assertIsNone(accepted.error)
            world.settle()
            return "yes"

        world = asyncio.run(program.run_async(out=lambda _text: None, ask=ask, on_world=on_world))
        self.assertEqual(world.globals.vars["before"], Fraction(60))
        self.assertEqual(world.globals.vars["after"], Fraction(60))
        self.assertEqual(observed, [{"calculate discount": 1}])
        self.assertEqual(world.revisions["calculate discount"].active_rev, 2)
        self.assertEqual(world.strands.strands, [])
        self.assertEqual(dispatch_revision(world, "calculate discount", {"purchase": 600}), Fraction(120))

    def test_new_strand_pins_active_revision_independently(self):
        from englishscript.runtime import Pause, Strands

        contract = discount_contract()
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        initialize_revisions(world, contract, initial)
        world.strands = Strands(world, simulated=True)
        observed = {}

        async def child():
            observed["value"] = dispatch_revision(world, contract.verb_id, {"purchase": 600})
            observed["pins"] = dict(world.strands.current.revision_pins)

        async def parent():
            observed["before"] = dispatch_revision(world, contract.verb_id, {"purchase": 600})
            accepted = offer_revision(world, contract.verb_id, VOLUME)
            self.assertIsNone(accepted.error)
            world.settle()
            child_strand = world.strands.begin(child(), alone=False)
            await Pause(("join", [child_strand]))
            observed["after"] = dispatch_revision(world, contract.verb_id, {"purchase": 600})
            observed["parent_pins"] = dict(world.strands.current.revision_pins)

        world.strands.begin(parent())
        world.strands.drive()
        self.assertEqual(observed["before"], Fraction(60))
        self.assertEqual(observed["value"], Fraction(120))
        self.assertEqual(observed["pins"], {"calculate discount": 2})
        self.assertEqual(observed["after"], Fraction(60))
        self.assertEqual(observed["parent_pins"], {"calculate discount": 1})

    def test_strand_expiry_drops_revision_pins(self):
        from englishscript.runtime import Limit, Pause, Strands

        contract = discount_contract()
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        initialize_revisions(world, contract, initial)
        world.strands = Strands(world, simulated=True)
        captured = []

        async def work():
            dispatch_revision(world, contract.verb_id, {"purchase": 100})
            captured.append(world.strands.current)
            await Pause(("time", Fraction(5)))

        strand = world.strands.begin(work(), alone=False)
        strand.limits.append(Limit(Fraction(1), None, 1, "the strand is active"))
        world.strands.drive()
        self.assertEqual(len(captured), 1)
        self.assertTrue(strand.done)
        self.assertEqual(strand.revision_pins, {})
        self.assertIsNone(strand.revision_fuel)
        self.assertEqual(world.strands.strands, [])


    def test_revision_step_fuel_refuses_excess_work(self):
        from englishscript import _revision

        contract = discount_contract()
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        slot, error = initialize_revisions(world, contract, initial)
        self.assertIsNone(error)
        accepted = offer_revision(world, contract.verb_id, VOLUME)
        self.assertIsNone(accepted.error)
        world.settle()
        old_fuel = _revision.REVISION_STEP_FUEL
        _revision.REVISION_STEP_FUEL = 1
        try:
            with self.assertRaises(EnglishError) as raised:
                dispatch_revision(world, contract.verb_id, {"purchase": 600})
        finally:
            _revision.REVISION_STEP_FUEL = old_fuel
        self.assertEqual(raised.exception.key, "loop_limit")
        self.assertIsNone(world.revision_fuel)
        self.assertEqual(slot.active_rev, 2)


    def test_try_rollback_preserves_host_revision_staged_during_ask(self):
        import asyncio

        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Try:
  Ask "Install?" and let confirmation (text) be the reply.
  Fail because "declined".
If that fails:
  Say "rolled back".
""")
        state = {}
        offers = []

        async def ask(_question):
            offers.append(offer_revision(state["world"], "calculate discount", VOLUME))
            return "yes"

        world = asyncio.run(program.run_async(
            out=lambda _text: None, ask=ask, on_world=lambda value: state.setdefault("world", value)))
        self.assertEqual(offers, [RevisionResult(2, None)])
        self.assertEqual(world.revisions["calculate discount"].active_rev, 2)
        self.assertEqual(world.pending_swaps, {})
        self.assertEqual(world.code_epoch, 1)
        self.assertEqual(dispatch_revision(world, "calculate discount", {"purchase": 600}), Fraction(120))

    def test_try_rollback_preserves_settled_revision_and_strand_pin(self):
        import asyncio

        program = compile_source("""To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Calculate discount for $600 and let before be the result.
Try:
  Ask "Install?" and let confirmation (text) be the reply.
  Fail because "declined".
If that fails:
  Say "rolled back".
Calculate discount for $600 and let after be the result.
""")
        state = {}
        offers = []

        async def ask(_question):
            world = state["world"]
            offers.append(offer_revision(world, "calculate discount", VOLUME))
            world.settle()
            return "yes"

        world = asyncio.run(program.run_async(
            out=lambda _text: None, ask=ask, on_world=lambda value: state.setdefault("world", value)))
        self.assertEqual(offers, [RevisionResult(2, None)])
        self.assertEqual(world.revisions["calculate discount"].active_rev, 2)
        self.assertEqual(world.code_epoch, 1)
        self.assertEqual(world.globals.vars["before"], Fraction(60))
        self.assertEqual(world.globals.vars["after"], Fraction(60))
        self.assertEqual(dispatch_revision(world, "calculate discount", {"purchase": 600}), Fraction(120))
        next_offer = offer_revision(world, "calculate discount", CAPPED)
        self.assertEqual(next_offer.revision, 3)
        world.settle()
        self.assertEqual(world.code_epoch, 2)

    def test_public_discount_candidates_use_the_real_prover(self):
        contract = discount_contract()
        slot = VerbSlot(contract.verb_id, contract, {}, 1)

        base, base_error = verify(slot, BASE)
        volume, volume_error = verify(slot, VOLUME)
        aggressive, aggressive_error = verify(slot, AGGRESSIVE)
        negative, negative_error = verify(slot, NEGATIVE)
        fixed, fixed_error = verify(slot, FIXED)
        capped, capped_error = verify(slot, CAPPED)

        self.assertIsNone(base_error)
        self.assertIsNone(volume_error)
        self.assertIsNone(capped_error)
        self.assertEqual(base.proof_summary["backend"], "prover")
        self.assertEqual(volume.proof_summary["backend"], "prover")
        self.assertEqual(capped.proof_summary["backend"], "prover")
        self.assertIn("purchase is $1", aggressive_error)
        self.assertIn("purchase is $0", negative_error)
        self.assertIn("purchase is $0", fixed_error)
        self.assertIsNone(aggressive)
        self.assertIsNone(negative)
        self.assertIsNone(fixed)

    def test_live_dispatch_changes_only_after_settle_and_restores(self):
        contract = discount_contract()
        verifier_slot = VerbSlot(contract.verb_id, contract, {}, 1)
        initial, error = verify(verifier_slot, BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        slot, error = initialize_revisions(world, contract, initial)
        self.assertIsNone(error)
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 100}), Fraction(10))

        offered = offer_revision(world, contract.verb_id, VOLUME)
        self.assertIsNone(offered.error)
        self.assertEqual(offered.revision, 2)
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 600}), Fraction(60))

        world.settle()
        self.assertEqual(slot.active_rev, 2)
        self.assertEqual(world.code_epoch, 1)
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 600}), Fraction(120))
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 100}), Fraction(5))

        offered = offer_revision(world, contract.verb_id, CAPPED)
        self.assertEqual(offered.revision, 3)
        world.settle()
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 600}), Fraction(50))

        self.assertIsNone(restore_revision(world, contract.verb_id, 1))
        self.assertEqual(slot.active_rev, 3)
        world.settle()
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(dispatch_revision(world, contract.verb_id, {"purchase": 600}), Fraction(60))

    def test_proof_unknown_shape_drift_and_effects_fail_closed(self):
        contract = discount_contract()
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        slot, error = initialize_revisions(world, contract, initial)
        self.assertIsNone(error)
        before = dict(slot.revisions)

        unknown = offer_revision(
            world,
            contract.verb_id,
            "The answer is purchase * (purchase / $1) / (purchase / $1 * 10 + 1).",
        )
        shape = offer_revision(
            world,
            contract.verb_id,
            "To calculate another discount for purchase (money), giving (money):\nThe answer is 10% of the purchase.",
        )
        effects = offer_revision(world, contract.verb_id, 'Say "changed the world".\nThe answer is 10% of the purchase.')

        self.assertIn("I can't tell", unknown.error)
        self.assertIsNotNone(shape.error)
        self.assertIsNotNone(effects.error)
        self.assertEqual(slot.revisions, before)
        self.assertEqual(world.pending_swaps, {})
        self.assertEqual(slot.active_rev, 1)

    def test_dispatch_checks_input_bounds_and_argument_shape(self):
        contract = discount_contract()
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        initialize_revisions(world, contract, initial)

        with self.assertRaises(EnglishError):
            dispatch_revision(world, contract.verb_id, {"purchase": -1})
        with self.assertRaisesRegex(ValueError, "Missing values"):
            dispatch_revision(world, contract.verb_id, {})
        with self.assertRaisesRegex(ValueError, "Unexpected values"):
            dispatch_revision(world, contract.verb_id, {"purchase": 100, "other": 2})

    def test_contract_hash_detects_shape_or_rule_drift(self):
        contract = discount_contract()
        changed = replace(contract, post_texts=("the answer is at most 50% of the purchase",))
        initial, error = verify(VerbSlot(contract.verb_id, contract, {}, 1), BASE)
        self.assertIsNone(error)

        slot, error = initialize_revisions(World(out=lambda _text: None), changed, initial)

        self.assertIsNone(slot)
        self.assertEqual(error, "The sealed contract is damaged.")

    def test_initial_revision_is_reproved_instead_of_trusting_a_claim(self):
        contract = discount_contract()
        fake = VerifiedImpl(
            verb_id=contract.verb_id,
            contract_sha256=contract.contract_sha256,
            candidate_sha256=hashlib.sha256(textwrap.dedent(AGGRESSIVE).strip().encode("utf-8")).hexdigest(),
            source=AGGRESSIVE,
            compiled_body=[lambda _env: None],
            proof_summary={
                "status": "holds",
                "backend": "prover",
                "obligations": [{"status": "holds"}],
            },
            backend="prover",
        )

        slot, error = initialize_revisions(World(out=lambda _text: None), contract, fake)

        self.assertIsNone(slot)
        self.assertIn("doesn't hold", error)


if __name__ == "__main__":
    unittest.main()
