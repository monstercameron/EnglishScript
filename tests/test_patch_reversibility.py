import unittest

from englishscript import EnglishError, compile_source, prove_source


class PatchReversibilityTests(unittest.TestCase):
    def test_created_named_and_unnamed_things_round_trip_through_patch(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let before be a snapshot of the world.
There is a dial called Spare whose reading is 5.
There is a new dial whose reading is 7.
Let patch be the changes from before to the world.
Restore the world to before.
Say "{the number of dials}".
Apply patch to the world.
Say "{the number of dials}, {Spare's reading}".
Reverse patch on the world.
Say "{the number of dials}, {the world is the same as before}".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["1", "3, 5", "1, yes"])
        self.assertNotIn("spare", world.named)
        self.assertEqual(len(world.things["dial"]), 1)

    def test_removed_thing_after_mutation_reverses_and_reapplies_cleanly(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
There is a dial called Spare whose reading is 5.
Let before be a snapshot of the world.
Set Spare's reading to 9.
Remove Spare.
Let patch be the changes from before to the world.
Say "{the number of dials}".
Reverse patch on the world.
Say "{the number of dials}, {Spare's reading}, {the world is the same as before}".
Apply patch to the world.
Say "{the number of dials}".
Reverse patch on the world.
Say "{the number of dials}, {Spare's reading}, {the world is the same as before}".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["1", "2, 5, yes", "1", "2, 5, yes"])
        self.assertIn("spare", world.named)
        self.assertEqual(world.named["spare"].fields["reading"], 5)

    def test_apply_and_reverse_patch_on_another_held_world_keeps_unrelated_changes(self):
        source = '''Use structured English.
A dial has a reading (number) and a label (text).
There is a dial called Gauge whose reading is 0 and whose label is "A".
Let base be a snapshot of the world.
Set Gauge's label to "B".
Let warehouse b be a snapshot of the world.
Let backup be a snapshot of the world.
Restore the world to base.
Set Gauge's reading to 5.
There is a dial called Spare whose reading is 7 and whose label is "S".
Let diff be the changes from base to the world.
Apply diff to warehouse b.
Say "{the reading of Gauge in warehouse b}, {the label of Gauge in warehouse b}, {the reading of Spare in warehouse b}, {Gauge's label}".
Reverse diff on warehouse b.
Say "{the reading of Gauge in warehouse b}, {the label of Gauge in warehouse b}, {warehouse b is the same as backup}".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["5, B, 7, A", "0, B, yes"])
        self.assertEqual(world.named["gauge"].fields["reading"], 5)
        self.assertEqual(world.named["gauge"].fields["label"], "A")

    def test_held_world_conflict_is_atomic_recoverable_and_tagged_patch_conflict(self):
        source = '''Use structured English.
A dial has a reading (number) and a label (text).
There is a dial called Gauge whose reading is 0 and whose label is "A".
Let base be a snapshot of the world.
Set Gauge's reading to 3.
Let warehouse b be a snapshot of the world.
Let backup be a snapshot of the world.
Restore the world to base.
Set Gauge's label to "C".
Set Gauge's reading to 5.
Let diff be the changes from base to the world.
Apply diff to warehouse b.
'''
        program = compile_source(source)
        with self.assertRaises(EnglishError) as raised:
            program.run(lambda _: None)
        self.assertTrue(raised.exception.recoverable)
        self.assertEqual(raised.exception.problem, "patch conflict")
        self.assertEqual(raised.exception.kind, "patch conflict")

        recovered = source.replace(
            "Apply diff to warehouse b.",
            'Try:\n  Apply diff to warehouse b.\nIf that fails:\n  Say "conflict".\n'
            'Say "{the reading of Gauge in warehouse b}, {the label of Gauge in warehouse b}, {warehouse b is the same as backup}".',
        )
        output = []
        compile_source(recovered).run(output.append)
        self.assertEqual(output, ["conflict", "3, A, yes"])

    def test_held_world_rule_violation_rolls_back_both_held_and_live_world(self):
        source = '''Use structured English.
A ticket has a code (text) and a label (text).
No two tickets may have the same code.
There is a ticket called T1 whose code is "A1" and whose label is "first".
There is a ticket called T2 whose code is "A2" and whose label is "second".
Let base be a snapshot of the world.
Set T2's code to "A3".
Let warehouse b be a snapshot of the world.
Let backup be a snapshot of the world.
Restore the world to base.
Set T1's code to "A3".
Set T1's label to "updated".
Let diff be the changes from base to the world.
Try:
  Apply diff to warehouse b.
If that fails:
  Say "rule blocked".
Say "{the code of T1 in warehouse b}, {the label of T1 in warehouse b}, {warehouse b is the same as backup}, {T1's code}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["rule blocked", "A1, first, yes, A3"])

    def test_differences_between_two_held_snapshots(self):
        source = '''Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let first be a snapshot of the world.
Set Gauge's reading to 4.
Let second be a snapshot of the world.
Restore the world to first.
Let diff be the differences from first to second.
Apply diff to the world.
Say Gauge's reading.
Reverse diff on the world.
Say "{Gauge's reading}, {the world is the same as first}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["4", "0, yes"])

    def test_general_conflict_free_inverse_proof_on_diverged_world(self):
        source = '''Use structured English.
A dial has a reading (number) and a label (text).
There is a dial called Gauge whose reading is 0 and whose label is "A".
Let before be a snapshot of the world.
Set Gauge's reading to 5.
Let patch be the changes from before to the world.
Restore the world to before.
Set Gauge's label to "B".
Let current be a snapshot of the world.
Apply patch to the world.
Reverse patch on the world.
In every case, the world is the same as current.
In every case, Gauge's label is "B".
In every case, Gauge's reading is 0.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds", "holds"])
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.named["gauge"].fields["label"], "B")
        self.assertEqual(world.named["gauge"].fields["reading"], 0)

    def test_general_inverse_proof_rejects_intervening_mutation(self):
        source = '''Use structured English.
A dial has a reading (number) and a label (text).
There is a dial called Gauge whose reading is 0 and whose label is "A".
Let before be a snapshot of the world.
Set Gauge's reading to 5.
Let patch be the changes from before to the world.
Restore the world to before.
Set Gauge's label to "B".
Let current be a snapshot of the world.
Apply patch to the world.
Set Gauge's label to "C".
Reverse patch on the world.
In every case, the world is the same as current.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_snapshot_comparison_still_refuses_private_worlds(self):
        source = '''Use structured English.
A vault has a label (text) and a private code (number).
There is a vault called Safe whose label is "front" and whose code is 4321.
Let first be a snapshot of the world.
Let second be a snapshot of the world.
Say first is the same as second.
'''
        with self.assertRaisesRegex(EnglishError, "protected data"):
            compile_source(source)

    def statuses(self, ending):
        source = """Use structured English.
A dial has a reading (number) and a label (text).
A dial can be broken.
There is a dial called Gauge whose reading is 0 and whose label is "A".
Let total be 1.
Let held be a snapshot of the world.
Let base be a snapshot of the world.
""" + ending
        return [result.status for result in prove_source(source)[0]]

    def test_a_patched_snapshot_no_longer_proves_its_old_values(self):
        ending = """Set Gauge's reading to 5.
Let diff be the changes from base to the world.
{patch}Restore the world to held.
In every case, Gauge's reading is 0.
"""
        self.assertEqual(self.statuses(ending.format(patch="")), ["holds"])
        self.assertNotIn("holds", self.statuses(ending.format(patch="Apply diff to held.\n")))

    def test_a_patch_may_change_variables_marks_and_things(self):
        for ending in (
            "Set total to 5.\nLet diff be the changes from base to the world.\nSet total to 1.\n"
            "Apply diff to the world.\nIn every case, total is 1.\n",
            "Now Gauge is broken.\nLet diff be the changes from base to the world.\nNow Gauge is not broken.\n"
            "Apply diff to the world.\nIn every case, Gauge is not broken.\n",
            'There is a dial called Spare whose reading is 7 and whose label is "S".\nRestore the world to base.\n'
            "In every case, Spare's reading is 7.\n",
        ):
            with self.subTest(ending=ending):
                self.assertNotIn("holds", self.statuses(ending))

    def test_a_patch_conflict_can_be_handled_by_name(self):
        output = []
        compile_source("""Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let base be a snapshot of the world.
Set Gauge's reading to 5.
Let diff be the changes from base to the world.
Set Gauge's reading to 9.
Try:
  Apply diff to the world.
If that fails because of a patch conflict:
  Say "Kept {Gauge's reading}.".
""").run(out=output.append)
        self.assertEqual(output, ["Kept 9."])


if __name__ == "__main__":
    unittest.main()
