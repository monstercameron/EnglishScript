import unittest
from unittest.mock import patch

from englishscript import compile_source
from englishscript._chapter_pin import canonical_chapter_pin
from englishscript._snapshots import capture
from englishscript._staged_migration import (
    StagedMigrationError,
    activate_reaction_upgrade,
    stage_reaction_upgrade,
)
from tests.test_live_chapter_upgrade import CANDIDATE, SOURCE


class MultiReactionUpgradeTests(unittest.TestCase):
    def make_world(self, source):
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

    def test_selected_reaction_changes_while_sibling_and_world_state_survive(self):
        source = '''A knight is a kind of thing.
A knight has a score (number).
A knight can be sworn.
A knight can be famous.
There is a knight called Gawain whose score is 0.
Whenever Gawain becomes sworn:
  Say "first:{Gawain}".
  Add 1 to Gawain's score.
Whenever Gawain becomes famous:
  Say "old:{Gawain}".
  Add 2 to Gawain's score.
'''
        candidate = source.replace('Say "old:{Gawain}".', 'Say "new:{Gawain}".').replace(
            "Add 2 to Gawain's score.", "Add 5 to Gawain's score.")
        program, world = self.make_world(source)
        target = world.named["gawain"]
        target.fields["score"] = 17
        siblings = world.reactions[0]
        snapshot = capture(world)
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate, 1)
        self.assertIs(world.reactions[0], siblings)
        self.assertEqual(capture(world), snapshot)
        upgraded = activate_reaction_upgrade(proposal)
        self.assertIs(world.reactions[0], siblings)
        self.assertIs(world.reactions[1], proposal.replacement)
        self.assertIs(world.named["gawain"], target)
        self.assertEqual(target.fields["score"], 17)
        out = []
        world._out = out.append
        self.toggle(world, target, True)
        self.assertEqual(out, ["first:Gawain"])
        self.toggle(world, target, False)
        before = world.noting()
        target.marks.add("famous")
        world.react(before)
        self.assertEqual(out, ["first:Gawain", "new:Gawain"])
        self.assertIs(world._staged_reactive_program, upgraded)
        next_source = candidate.replace('Say "first:{Gawain}".', 'Say "first-updated:{Gawain}".')
        next_proposal = stage_reaction_upgrade(upgraded, world, canonical_chapter_pin(candidate), next_source, 0)
        latest = activate_reaction_upgrade(next_proposal)
        self.assertIs(world.reactions[1], proposal.replacement)
        self.assertIs(world.reactions[0], next_proposal.replacement)
        self.assertIs(world._staged_reactive_program, latest)

    def test_multiple_reactions_require_exact_trigger_and_sibling_pins(self):
        source = '''A knight is a kind of thing.
A knight can be sworn.
A knight can be famous.
There is a knight called Gawain.
Whenever Gawain becomes sworn:
  Say "first".
Whenever Gawain becomes famous:
  Say "old".
'''
        program, world = self.make_world(source)
        changed_trigger = source.replace("Whenever Gawain becomes famous:",
                                         "Whenever Gawain becomes not famous:").replace('Say "old".', 'Say "new".')
        changed_sibling = source.replace('Say "first".', 'Say "changed sibling".').replace(
            'Say "old".', 'Say "new".')
        for candidate in (changed_trigger, changed_sibling):
            with self.subTest(candidate=candidate), self.assertRaises(StagedMigrationError):
                stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate, 1)

    def test_nonreaction_suffix_stays_outside_the_selected_declaration(self):
        source = SOURCE + "\nLet audit value be 1.\n"
        candidate = source.replace('Say "old:{Gawain}".', 'Say "new:{Gawain}".').replace(
            "Let audit value be 1.", "Let audit value be 2.")
        program, world = self.make_world(source)
        with self.assertRaisesRegex(StagedMigrationError, "only the selected reaction body"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate)

    def test_replaced_live_sibling_is_rejected(self):
        source = '''A knight is a kind of thing.
A knight can be sworn.
A knight can be famous.
There is a knight called Gawain.
Whenever Gawain becomes sworn:
  Say "first".
Whenever Gawain becomes famous:
  Say "old".
'''
        candidate = source.replace('Say "old".', 'Say "new".')
        program, world = self.make_world(source)
        _sibling_program, sibling_world = self.make_world(source.replace('Say "first".', 'Say "alien".'))
        world.reactions[0] = sibling_world.reactions[0]
        with self.assertRaisesRegex(StagedMigrationError, "did not register"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate, 1)

    def test_tabbed_import_is_rejected_without_candidate_compilation(self):
        source = '''A knight is a kind of thing.
A knight can be sworn.
There is a knight called Gawain.
Whenever Gawain becomes sworn:
  Say "old".
'''
        program, world = self.make_world(source)
        candidate = source.replace('  Say "old".',
                                   '  Say "new".\n\tUse Imported chapter.')
        with patch("englishscript.compiler.compile_source", side_effect=AssertionError("candidate compiled")) as compile_candidate:
            with self.assertRaises(StagedMigrationError):
                stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate)
            compile_candidate.assert_not_called()

    def test_candidate_that_writes_its_own_trigger_is_rejected_as_a_cycle(self):
        source = '''A knight is a kind of thing.
A knight can be sworn.
A knight can be famous.
There is a knight called Gawain.
Whenever Gawain becomes sworn:
  Say "old".
Whenever Gawain becomes famous:
  Say "sibling".
'''
        candidate = source.replace('  Say "old".', '  Say "new".\n  Now Gawain is not sworn.')
        program, world = self.make_world(source)
        with self.assertRaisesRegex(StagedMigrationError, "reactive cycle"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate, 0)

    def test_candidate_field_write_that_can_retrigger_a_derived_adjective_is_rejected(self):
        source = '''A knight is a kind of thing.
A knight has a score (number).
A knight is threatened when its score is less than 5.
A knight can be famous.
There is a knight called Gawain whose score is 0.
Whenever Gawain becomes threatened:
  Say "old".
Whenever Gawain becomes famous:
  Say "sibling".
'''
        candidate = source.replace('  Say "old".', '  Say "new".\n  Add 1 to Gawain\'s score.')
        program, world = self.make_world(source)
        with self.assertRaisesRegex(StagedMigrationError, "reactive cycle"):
            stage_reaction_upgrade(program, world, canonical_chapter_pin(source), candidate, 0)

    def test_activation_failure_after_swap_restores_callbacks_and_upgrade_metadata(self):
        from englishscript import _snapshots

        program, world = self.make_world(SOURCE)
        proposal = stage_reaction_upgrade(program, world, canonical_chapter_pin(SOURCE), CANDIDATE)
        old_reactions = list(world.reactions)
        with patch.object(_snapshots, "capture", side_effect=(proposal.base_snapshot, RuntimeError("forced"))):
            with self.assertRaisesRegex(RuntimeError, "forced"):
                activate_reaction_upgrade(proposal)
        self.assertEqual(len(world.reactions), len(old_reactions))
        self.assertTrue(all(current is old for current, old in zip(world.reactions, old_reactions)))
        self.assertFalse(hasattr(world, "_staged_reactive_program"))
        self.assertFalse(hasattr(world, "_staged_reactive_pin"))
        self.assertFalse(hasattr(world, "_staged_reactive_reactions"))
        self.assertFalse(world.busy)


if __name__ == "__main__":
    unittest.main()
