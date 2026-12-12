import unittest
from unittest.mock import patch

from englishscript import compile_source
from englishscript._chapter_pin import canonical_chapter_pin, verify_chapter_pin
from englishscript._snapshots import capture
from englishscript._staged_migration import (
    StagedMigrationError,
    activate_reaction_upgrade,
    stage_reaction_upgrade,
)


SOURCE = '''A knight is a kind of thing.
A knight has a score (number).
A knight can be sworn.
There is a knight called Gawain whose score is 0.
Whenever Gawain becomes sworn:
  Say "old:{Gawain}".
  Add 1 to Gawain's score.
'''
CANDIDATE = SOURCE.replace('Say "old:{Gawain}".', 'Say "new:{Gawain}".').replace(
    "Add 1 to Gawain's score.", "Add 10 to Gawain's score.")


class LiveChapterUpgradeTests(unittest.TestCase):
    def make_world(self, source=SOURCE):
        output = []
        program = compile_source(source)
        world = program.run(out=output.append, testing=True)
        self.assertEqual(output, [])
        return program, world

    def toggle(self, world, target, sworn):
        before = world.noting()
        if sworn:
            target.marks.add("sworn")
        else:
            target.marks.remove("sworn")
        world.react(before)

    def test_old_then_new_reaction_updates_same_live_gawain(self):
        program, world = self.make_world()
        target = world.named["gawain"]
        out = []
        world._out = out.append
        self.toggle(world, target, True)
        self.assertEqual(out, ["old:Gawain"])
        self.assertEqual(target.fields["score"], 1)
        self.toggle(world, target, False)

        snapshot = capture(world)
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
        self.assertIs(world.reactions[0], proposal.old_reaction)
        self.assertEqual(capture(world), snapshot)
        upgraded_program = activate_reaction_upgrade(proposal)
        self.assertIs(world.reactions[0], proposal.replacement)
        self.assertTrue(verify_chapter_pin(upgraded_program.compiler.main.source,
                                           canonical_chapter_pin(CANDIDATE))[0])
        self.assertIs(world._staged_reactive_program, upgraded_program)
        self.assertEqual(world._staged_reactive_pin, canonical_chapter_pin(CANDIDATE))

        self.toggle(world, target, True)
        self.assertEqual(out, ["old:Gawain", "new:Gawain"])
        self.assertEqual(target.fields["score"], 11)
        self.assertIs(world.named["gawain"], target)

    def test_repeated_upgrade_uses_returned_candidate_program_and_new_pin(self):
        program, world = self.make_world()
        target = world.named["gawain"]
        first_source = CANDIDATE
        first_program = activate_reaction_upgrade(stage_reaction_upgrade(
            program, world, canonical_chapter_pin(SOURCE), first_source))
        second_source = first_source.replace('Say "new:{Gawain}".', 'Say "latest:{Gawain}".')
        second_program = activate_reaction_upgrade(stage_reaction_upgrade(
            first_program, world, canonical_chapter_pin(first_source), second_source))
        out = []
        world._out = out.append
        self.toggle(world, target, True)
        self.assertEqual(out, ["latest:Gawain"])
        self.assertEqual(target.fields["score"], 10)
        self.assertIs(world._staged_reactive_program, second_program)

    def test_wrong_world_or_wrong_source_pin_refuses_without_mutation(self):
        program, world = self.make_world()
        _other_program, other_world = self.make_world()
        snapshot = capture(world)
        reaction = world.reactions[0]
        with self.assertRaisesRegex(StagedMigrationError, "did not register"):
            stage_reaction_upgrade(program, other_world, canonical_chapter_pin(SOURCE), CANDIDATE)
        wrong_pin = canonical_chapter_pin(SOURCE.replace("old", "other"))
        with self.assertRaisesRegex(StagedMigrationError, "pinned"):
            stage_reaction_upgrade(program, world, wrong_pin, CANDIDATE)
        self.assertIs(world.reactions[0], reaction)
        self.assertEqual(capture(world), snapshot)

    def test_dry_run_does_not_replace_live_reaction_or_change_state(self):
        program, world = self.make_world()
        snapshot = capture(world)
        reaction = world.reactions[0]
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
        self.assertIsNotNone(proposal.candidate_program)
        self.assertIs(world.reactions[0], reaction)
        self.assertEqual(capture(world), snapshot)

    def test_busy_world_is_not_reset_when_activation_refuses(self):
        program, world = self.make_world()
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
        world.busy = True
        with self.assertRaisesRegex(StagedMigrationError, "idle"):
            activate_reaction_upgrade(proposal)
        self.assertTrue(world.busy)
        world.busy = False
        upgraded_program = activate_reaction_upgrade(proposal)
        self.assertFalse(world.busy)
        self.assertIs(upgraded_program, proposal.candidate_program)

    def test_ask_and_error_stream_are_rejected_before_candidate_runs(self):
        program, world = self.make_world()
        candidates = (
            SOURCE.replace(
                '  Say "old:{Gawain}".',
                '  Ask the model "Hi" and let note (text) be the reply.\n  Say note.'),
            SOURCE.replace('Say "old:{Gawain}".', 'Say "bad" to the error stream.'),
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate), patch.object(
                    type(program), "run", side_effect=AssertionError("candidate ran")) as run:
                with self.assertRaises(StagedMigrationError):
                    stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), candidate)
                run.assert_not_called()

    def test_imported_program_is_rejected_before_candidate_compilation(self):
        program, world = self.make_world()
        program.compiler.chapters["C:\\unused\\chapter.english"] = object()
        with patch("englishscript.compiler.compile_source", side_effect=AssertionError("candidate compiled")) as compile_candidate:
            with self.assertRaisesRegex(StagedMigrationError, "self-contained"):
                stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
            compile_candidate.assert_not_called()

    def test_imports_are_rejected_without_loading_candidate_chapters(self):
        program, world = self.make_world()
        candidate = SOURCE.replace("A knight is a kind of thing.",
                                   "Use Imported chapter.\nA knight is a kind of thing.")
        with self.assertRaisesRegex(StagedMigrationError, "only one Whenever"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), candidate)

    def test_second_upgrade_cannot_reuse_old_program_or_pin(self):
        program, world = self.make_world()
        activate_reaction_upgrade(stage_reaction_upgrade(
            program, world, canonical_chapter_pin(SOURCE), CANDIDATE))
        second = CANDIDATE.replace('Say "new:{Gawain}".', 'Say "again:{Gawain}".')
        with self.assertRaisesRegex(StagedMigrationError, "did not register"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), second)

    def test_source_change_after_staging_invalidates_proposal(self):
        program, world = self.make_world()
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
        program.compiler.main.source = SOURCE.replace("old", "changed")
        with self.assertRaisesRegex(StagedMigrationError, "pinned chapter"):
            activate_reaction_upgrade(proposal)
        self.assertFalse(world.busy)

    def test_candidate_may_not_change_nonreaction_source(self):
        program, world = self.make_world()
        candidate = CANDIDATE.replace("There is a knight called Gawain whose score is 0.",
                                      "There is a knight called Arthur whose score is 0.")
        with self.assertRaisesRegex(StagedMigrationError, "only one Whenever"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), candidate)


if __name__ == "__main__":
    unittest.main()
