import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._patch_proof import (
    PatchAtom,
    SPatchApply,
    SPatchValue,
    begin_patch_apply,
    finish_patch_inverse,
    round_trip_witness,
)


class PatchProofTests(unittest.TestCase):
    def make_nodes(self, **changes):
        change_tuple = changes.pop("changes", None)
        value = SPatchValue(
            "patch", "patch-id", "world-id", change_tuple, True,
            before_snapshot_slot="before",
            before_snapshot_id="capture-id",
        )
        forward = SPatchApply(
            "patch-id", "world-id", change_tuple, False, True, True,
            "authority", "patch conflict",
        )
        inverse = SPatchApply(
            "patch-id", "world-id", change_tuple, True, True, True,
            "authority", "patch conflict",
        )
        return value, forward, inverse

    def test_opaque_immutable_patch_proves_only_for_the_same_world_snapshot_and_authority(self):
        value, forward, inverse = self.make_nodes()
        proof = round_trip_witness(value, forward, inverse, ("before", "capture-id"))
        self.assertEqual(proof.patch_id, "patch-id")
        self.assertEqual(proof.world_id, "world-id")

        self.assertIsNone(round_trip_witness(value, forward, inverse, ("later", "capture-id")))
        self.assertIsNone(round_trip_witness(value, forward, inverse, ("before", "capture-id", "changed-authority")))
        wrong_world = SPatchApply(
            "patch-id", "other-world", None, True, True, True,
            "authority", "patch conflict",
        )
        self.assertIsNone(round_trip_witness(value, forward, wrong_world, ("before", "capture-id")))
        wrong_authority = SPatchApply(
            "patch-id", "world-id", None, True, True, True,
            "changed-authority", "patch conflict",
        )
        self.assertIsNone(round_trip_witness(value, forward, wrong_authority, ("before", "capture-id")))

    def test_intervening_effect_or_caught_apply_failure_cannot_complete_a_witness(self):
        value, forward, inverse = self.make_nodes()
        pending = begin_patch_apply(value, forward, ("before", "capture-id"))
        self.assertIsNotNone(pending)
        self.assertIsNone(finish_patch_inverse(None, inverse))

        failed_forward = SPatchApply(
            "patch-id", "world-id", None, False, False, True,
            "authority", "patch conflict",
        )
        caught_apply = begin_patch_apply(value, failed_forward, ("before", "capture-id"))
        self.assertIsNone(caught_apply)
        self.assertIsNone(finish_patch_inverse(caught_apply, inverse))

    def test_untrusted_or_non_atomic_apply_never_proves(self):
        value, forward, inverse = self.make_nodes()
        self.assertIsNone(round_trip_witness(
            SPatchValue("patch", "patch-id", "world-id", None, False, before_snapshot_slot="before", before_snapshot_id="capture-id"),
            forward, inverse, ("before", "capture-id"),
        ))
        self.assertIsNone(round_trip_witness(
            value,
            SPatchApply("patch-id", "world-id", None, False, False, True, "authority", "patch conflict"),
            inverse,
            ("before", "capture-id"),
        ))
        self.assertIsNone(round_trip_witness(
            value,
            forward,
            SPatchApply("patch-id", "world-id", None, True, True, False, "authority", "patch conflict"),
            ("before", "capture-id"),
        ))

    def test_duplicate_or_mutated_atoms_do_not_form_a_patch_witness(self):
        atom = PatchAtom("field", "Ada", "balance", ("lit", 10), ("lit", 20))
        duplicated = (atom, atom)
        value, forward, inverse = self.make_nodes(changes=duplicated)
        self.assertIsNone(round_trip_witness(value, forward, inverse, ("before", "capture-id")))
        changed = (PatchAtom("field", "Ada", "balance", ("lit", 10), ("lit", 30)),)
        value, forward, inverse = self.make_nodes(changes=(atom,))
        inverse = SPatchApply("patch-id", "world-id", changed, True, True, True, "authority", "patch conflict")
        self.assertIsNone(round_trip_witness(value, forward, inverse, ("before", "capture-id")))

    def test_reactive_world_cannot_certify_an_unreachable_round_trip(self):
        source = '''Use structured English.
A dial has a reading (number) and a note (text).
A dial is high when its reading is more than 0.
There is a dial called Gauge whose reading is 0 and whose note is "original".
Whenever a dial becomes not high:
  Set its note to "reset".
Let before be a snapshot of the world.
Set Gauge's reading to 1.
Let patch be the changes from before to the world.
Restore the world to before.
Apply patch to the world.
Reverse patch on the world.
'''
        with self.assertRaisesRegex(EnglishError, "no longer match the values put back"):
            prove_source(source + "In every case, the world is the same as before.")
        with self.assertRaisesRegex(EnglishError, "no longer match the values put back"):
            compile_source(source)

    def test_public_source_proves_and_executes_conflict_free_round_trip(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let before be a snapshot of the world.
Set Gauge's reading to 1.
Let patch be the changes from before to the world.
Restore the world to before.
Apply patch to the world.
Reverse patch on the world.
In every case, the world is the same as before.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        world = compile_source(source).run()
        self.assertEqual(world.named["gauge"].fields["reading"], 0)

    def test_restore_does_not_leave_the_mutated_value_known(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let before be a snapshot of the world.
Set Gauge's reading to 5.
Restore the world to before.
In every case, Gauge's reading is 5.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))
        world = compile_source(source.replace(
            "In every case, Gauge's reading is 5.",
            "Say whether Gauge's reading is 5.",
        )).run(out=lambda _: None)
        self.assertEqual(world.named["gauge"].fields["reading"], 0)

    def test_global_restore_is_not_proved_from_a_snapshot(self):
        source = '''Use structured English.
Let count be 0.
Let saved be a snapshot of the world.
Add 5 to count.
Restore the world to saved.
In every case, count is 5.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_rebinding_snapshot_cannot_reuse_the_old_patch_witness(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let before be a snapshot of the world.
Set Gauge's reading to 1.
Let patch be the changes from before to the world.
Set before to a snapshot of the world.
Restore the world to before.
Apply patch to the world.
Reverse patch on the world.
In every case, the world is the same as before.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_write_after_inverse_invalidates_the_round_trip_fact(self):
        source = '''Use structured English.
A dial has a reading (number) and a note (text).
There is a dial called Gauge whose reading is 0 and whose note is "original".
Let before be a snapshot of the world.
Set Gauge's reading to 1.
Let patch be the changes from before to the world.
Restore the world to before.
Apply patch to the world.
Reverse patch on the world.
Set Gauge's note to "changed after the inverse".
In every case, the world is the same as before.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_intervening_unrelated_write_keeps_world_equality_unknown(self):
        source = '''Use structured English.
A dial has a reading (number) and a note (text).
There is a dial called Gauge whose reading is 0 and whose note is "original".
Let before be a snapshot of the world.
Set Gauge's reading to 1.
Let patch be the changes from before to the world.
Restore the world to before.
Apply patch to the world.
Set Gauge's note to "changed after the patch".
Reverse patch on the world.
In every case, the world is the same as before.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))
        output = []
        runtime_source = source.replace("In every case, the world is the same as before.",
                                        "Say whether the world is the same as before.")
        world = compile_source(runtime_source).run(out=output.append)
        self.assertEqual(output, ["no"])
        self.assertEqual(world.named["gauge"].fields["reading"], 0)
        self.assertEqual(world.named["gauge"].fields["note"], "changed after the patch")


if __name__ == "__main__":
    unittest.main()
