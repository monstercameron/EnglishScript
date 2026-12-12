from __future__ import annotations

import builtins
import importlib.util
import unittest
import warnings
from fractions import Fraction
from unittest.mock import patch

from englishscript.lexer import EnglishError
from englishscript._revision import dispatch_revision, initialize_revisions, seal_contract
from englishscript.native.jit import JITError, offer_jit_revision
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World


def contract():
    return seal_contract(
        "calculate share",
        (("for", "amount", "number"),),
        "number",
        pre_texts=("the amount is at least 0",),
        post_texts=("the answer is at least 0", "the answer is at most the amount"),
    )


def initialized_world():
    sealed = contract()
    initial, error = verify_candidate_rewrite(
        VerbSlot(sealed.verb_id, sealed, {}, 1), "The answer is the amount divided by 10."
    )
    if error:
        raise AssertionError(error)
    world = World(out=lambda _text: None)
    slot, error = initialize_revisions(world, sealed, initial)
    if error:
        raise AssertionError(error)
    return world, slot


class RevisionJITTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_verified_numeric_revision_dispatches_through_jit(self):
        world, slot = initialized_world()
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        self.assertEqual(accepted.revision, 2)
        self.assertEqual(slot.active_rev, 1)
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(8))
        world.settle()
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(20))

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_pinned_strand_keeps_old_callable_after_jit_swap(self):
        from englishscript.runtime import Strands

        world, slot = initialized_world()
        world.strands = Strands(world, simulated=True)
        observed = []

        async def pinned_calls():
            observed.append(dispatch_revision(world, slot.verb_id, {"amount": 80}))
            accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
            self.assertIsNone(accepted.error)
            world.settle()
            observed.append(dispatch_revision(world, slot.verb_id, {"amount": 80}))

        strand = world.strands.begin(pinned_calls(), alone=False)
        world.strands.drive()
        self.assertEqual(observed, [Fraction(8), Fraction(8)])
        self.assertTrue(strand.done)
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(20))

    def test_unproved_candidate_is_rejected_before_jit_adapter(self):
        world, slot = initialized_world()
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is -1.")
        self.assertIsNotNone(accepted.error)
        self.assertEqual(tuple(slot.revisions), (1,))

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_jit_dispatch_preserves_checked_preconditions(self):
        world, slot = initialized_world()
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        world.settle()
        with self.assertRaises(EnglishError):
            dispatch_revision(world, slot.verb_id, {"amount": -4})

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_shadow_check_refuses_a_wrong_native_result(self):
        world, slot = initialized_world()
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        world.settle()
        with patch("englishscript.native.jit._call_revision_jit", return_value=Fraction(999)):
            with self.assertRaisesRegex(JITError, "disagrees with the checked interpreter result"):
                dispatch_revision(world, slot.verb_id, {"amount": 80})

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_jit_timeout_is_reported_without_returning_native_or_partial_result(self):
        world, slot = initialized_world()
        accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        world.settle()
        timeout = JITError("Verified revision JIT execution timed out in its isolated worker process.")
        with patch("englishscript.native.jit._call_revision_jit", side_effect=timeout):
            with self.assertRaisesRegex(JITError, "timed out"):
                dispatch_revision(world, slot.verb_id, {"amount": 80})

    def test_unsupported_but_proved_candidate_remains_checked_interpreter_revision(self):
        world, slot = initialized_world()
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            accepted = offer_jit_revision(world, slot.verb_id, "Let first (number) be 20% of the amount.\nThe answer is first.")
        self.assertIsNone(accepted.error)
        self.assertTrue(any("native lowering is unsupported" in str(item.message) for item in captured))
        self.assertEqual(accepted.revision, 2)
        world.settle()
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(16))

    def test_missing_optional_binding_keeps_checked_interpreter_revision(self):
        world, slot = initialized_world()
        original_import = builtins.__import__

        def without_llvmlite(name, *args, **kwargs):
            if name == "llvmlite.binding" or name.startswith("llvmlite."):
                raise ImportError("llvmlite hidden for test")
            return original_import(name, *args, **kwargs)

        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            with patch("builtins.__import__", side_effect=without_llvmlite):
                accepted = offer_jit_revision(world, slot.verb_id, "The answer is the amount divided by 4.")
        self.assertIsNone(accepted.error)
        self.assertTrue(any("optional llvmlite is unavailable" in str(item.message) for item in captured))
        world.settle()
        self.assertEqual(dispatch_revision(world, slot.verb_id, {"amount": 80}), Fraction(20))


if __name__ == "__main__":
    unittest.main()
