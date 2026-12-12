import unittest
from dataclasses import replace
from fractions import Fraction
from types import SimpleNamespace

from englishscript import compile_source
from englishscript._snapshots import (
    FrozenRecord, FrozenSnapshot, FrozenTagged, capture, exists, has_mark, read, restore, thing_ref,
)
from englishscript.lexer import EnglishError
from englishscript.runtime import ESMap, ESSet, RecordValue, TaggedValue, Thing, World


class SnapshotTests(unittest.TestCase):
    def make_world(self, source):
        world = compile_source(source).run(out=lambda _: None, testing=True)
        world._forgettable_fields = frozenset()
        world.history_slots = frozenset()
        return world

    def test_compiled_world_snapshot_freezes_values_and_restores_aliases_removals_and_creations(self):
        world = self.make_world(
            "A knight has a courage (number).\n"
            'There is a knight called Ada whose courage is 3.\n'
        )
        ada = world.named["ada"]
        world.globals.vars["aliases"] = (ada, ada)
        world.globals.vars["record"] = RecordValue("audit", (("subject", ada), ("tags", ESSet(("trusted", "reviewed")))))
        snapshot = capture(world)
        self.assertNotIn("Ada", repr(snapshot))
        reference = thing_ref(snapshot, ada.serial)
        self.assertEqual(read(snapshot, reference, "courage"), Fraction(3))
        self.assertTrue(exists(snapshot, ada))
        self.assertFalse(has_mark(snapshot, ada, "brave"))
        frozen_record = dict(snapshot.globals)["record"]
        self.assertIsInstance(frozen_record, FrozenRecord)
        self.assertEqual(dict(frozen_record.fields)["subject"], reference)
        with self.assertRaises(EnglishError):
            read(snapshot, Thing(ada.kind, ada.name, dict(ada.fields), serial=ada.serial), "courage")

        ada.fields["courage"] = Fraction(9)
        ada.marks.add("brave")
        created = Thing(ada.kind, "Bert", {"courage": Fraction(5)}, serial=world.serials + 1)
        world.serials = created.serial
        world.things.setdefault(created.kind, []).append(created)
        world.named["bert"] = created
        world.made[created.kind] = world.made.get(created.kind, 0) + 1
        world.indexes[(ada.kind, "courage")] = {}
        world.unique_index["derived"] = object()

        from englishscript.compiler import Compiler
        Compiler.remove_thing(world, ada, compile_source("A knight has a courage (number).\n").compiler.kinds)
        self.assertTrue(ada.removed)
        restore(world, snapshot)

        self.assertIs(world.named["ada"], ada)
        self.assertEqual(ada.fields["courage"], Fraction(3))
        self.assertNotIn("brave", ada.marks)
        self.assertIs(world.globals.vars["aliases"][0], ada)
        self.assertIs(world.globals.vars["aliases"][1], ada)
        restored_record = world.globals.vars["record"]
        self.assertIsInstance(restored_record, RecordValue)
        self.assertIs(restored_record.field("subject"), ada)
        self.assertEqual(restored_record.field("tags"), ESSet(("trusted", "reviewed")))
        self.assertTrue(created.removed)
        self.assertNotIn(created, world.things[created.kind])
        self.assertNotIn("bert", world.named)
        self.assertGreaterEqual(world.serials, created.serial)
        self.assertEqual(world.indexes, {})
        self.assertEqual(world.unique_index, {})

    def test_compiled_world_snapshot_round_trips_tagged_maps_and_nested_snapshot_handles(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        ada = world.named["ada"]
        world.globals.vars["typed"] = TaggedValue("known", (("value", ESMap((("owner", ada),))), ("verified at", Fraction(2, 3))))
        inner = capture(world)
        world.globals.vars["prior"] = inner
        world.globals.vars["wrapper"] = (inner,)
        outer = capture(world)
        self.assertNotIn("prior", dict(outer.globals))
        self.assertIsInstance(dict(outer.globals)["typed"], FrozenTagged)
        self.assertIsInstance(dict(outer.globals)["wrapper"].items[0], FrozenSnapshot)
        world.globals.vars["typed"] = None
        restore(world, outer)
        self.assertIs(world.globals.vars["prior"], inner)
        self.assertIs(world.globals.vars["wrapper"][0], inner)
        value = world.globals.vars["typed"]
        self.assertIsInstance(value, TaggedValue)
        self.assertIs(value.field("value").get("owner"), ada)
        self.assertEqual(value.field("verified at"), Fraction(2, 3))

    def test_restore_rejects_another_world_and_forgotten_values(self):
        source = "A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n"
        world = self.make_world(source)
        snapshot = capture(world)
        other = self.make_world(source)
        with self.assertRaisesRegex(EnglishError, "only into the world"):
            restore(other, snapshot)

        from englishscript._retention import mark_forgotten
        mark_forgotten(world, world.named["ada"], "courage")
        with self.assertRaisesRegex(EnglishError, "predates forgetting"):
            restore(world, snapshot)
        with self.assertRaisesRegex(EnglishError, "cannot reveal erased data"):
            read(snapshot, world.named["ada"], "courage")

    def test_capture_refuses_declared_forgettable_fields(self):
        world = self.make_world("A person has a note (text, if any).\nThere is a person called Ada.\n")
        world._forgettable_fields = frozenset({("person", "note")})
        with self.assertRaisesRegex(EnglishError, "declares forgettable fields"):
            capture(world)

    def test_registered_history_is_excluded_and_never_rewound(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        world.history_slots = frozenset({"case history"})
        world.globals.vars["case history"] = ("recorded",)
        snapshot = capture(world)
        self.assertNotIn("case history", dict(snapshot.globals))
        ada = world.named["ada"]
        ada.fields["courage"] = Fraction(9)
        restore(world, snapshot)
        self.assertEqual(ada.fields["courage"], Fraction(3))
        self.assertEqual(world.globals.vars["case history"], ("recorded",))

        ada.fields["courage"] = Fraction(12)
        world.globals.vars["case history"] = ("new event",)
        with self.assertRaises(EnglishError):
            restore(world, snapshot)
        self.assertEqual(ada.fields["courage"], Fraction(12))
        self.assertEqual(world.globals.vars["case history"], ("new event",))

    def test_claim_ledger_is_never_rewound(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        world.beliefs = {}
        world.belief_clock = 0
        snapshot = capture(world)
        world.beliefs[(1, 2, "field", "courage")] = (world.named["ada"], Fraction(8), 1, "number", (False, None, True, None, (), (), (), ()))
        world.belief_clock = 1
        with self.assertRaises(EnglishError):
            restore(world, snapshot)
        self.assertEqual(world.belief_clock, 1)
        self.assertEqual(next(iter(world.beliefs.values()))[1], Fraction(8))

    def test_hidden_ledgers_and_obligations_cannot_be_rolled_back(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        snapshot = capture(world)
        world.globals.vars["\0page:actions"] = ("sensitive action",)
        with self.assertRaisesRegex(EnglishError, "hidden ledger"):
            restore(world, snapshot)

        source = '''A person has a title (text).
There is a person called Ada whose title is "Ada".
There is a person called Bob whose title is "Bob".
Record that Ada owes Bob a favor within 2 seconds and let the loan be the obligation.
Discharge the loan.
'''
        program = compile_source(source)
        run_world = World(out=lambda _: None, testing=True)
        program._bind_project(run_world, ())
        run_world.rules = {}
        run_world.currencies = dict(program.compiler.currencies)
        run_world.superkinds = {kind: value.parent for kind, value in program.compiler.kinds.items() if value.parent is not None}
        run_world._forgettable_fields = frozenset()
        run_world.history_slots = frozenset()
        program.steps[0](run_world.globals)
        program.steps[1](run_world.globals)
        before = capture(run_world)
        program.steps[2](run_world.globals)
        program.steps[3](run_world.globals)
        with self.assertRaisesRegex(EnglishError, "hidden ledger|obligation history"):
            restore(run_world, before)
        self.assertEqual(run_world.globals.vars["\0obligations"][0].fields["status"], "fulfilled")
        self.assertEqual(run_world.globals.vars["loan"].fields["status"], "fulfilled")

    def test_user_defined_obligation_kind_is_not_treated_as_internal_ledger(self):
        world = self.make_world(
            "An obligation has a label (text).\n"
            'There is an obligation called Memo whose label is "review later".\n'
        )
        snapshot = capture(world)
        self.assertEqual(read(snapshot, world.named["memo"], "label"), "review later")

    def test_restore_rebuilds_unique_index_and_refuses_duplicate_snapshot(self):
        world = self.make_world(
            "A ticket has a code (text).\n"
            "No two tickets may have the same code.\n"
            'There is a ticket called T1 whose code is "A1".\n'
            'There is a ticket called T2 whose code is "A2".\n'
        )
        snapshot = capture(world)
        t1, t2 = world.named["t1"], world.named["t2"]
        t2.fields["code"] = "A3"
        world.unique_index = {}
        restore(world, snapshot)
        self.assertEqual(set(world.unique_index[(t1.kind, "code")].values()), {t1, t2})
        with self.assertRaises(EnglishError):
            world.check_and_update_unique(t1, "code", "A1", "A2")

        original = next(item for item in snapshot.things if item.serial == t2.serial)
        duplicate = replace(original, fields=(("code", "A1"),))
        bad = replace(snapshot, things=tuple(duplicate if item.serial == t2.serial else item for item in snapshot.things))
        before = (dict(t1.fields), dict(t2.fields), dict(world.named))
        with self.assertRaisesRegex(EnglishError, "break"):
            restore(world, bad)
        self.assertEqual((dict(t1.fields), dict(t2.fields), dict(world.named)), before)

    def test_restore_preflights_world_rules_atomically(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        world.rules["knight"] = [SimpleNamespace(fn=lambda current, thing: thing.fields["courage"] <= 10,
                                                 text="courage must stay at most 10")]
        snapshot = capture(world)
        ada = world.named["ada"]
        record = next(item for item in snapshot.things if item.serial == ada.serial)
        changed = replace(record, fields=(("courage", Fraction(11)),))
        invalid = replace(snapshot, things=tuple(changed if item.serial == ada.serial else item for item in snapshot.things))
        with self.assertRaisesRegex(EnglishError, "courage must stay at most 10"):
            restore(world, invalid)
        self.assertEqual(ada.fields["courage"], Fraction(3))
        self.assertIs(world.named["ada"], ada)

    def test_capture_and_restore_refuse_unsupported_live_values_and_callbacks(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        world.globals.vars["external"] = object()
        with self.assertRaisesRegex(EnglishError, "cannot freeze"):
            capture(world)
        world.globals.vars.pop("external")
        snapshot = capture(world)
        world.keepers.append((None, lambda _: None))
        with self.assertRaisesRegex(EnglishError, "Keep or Whenever"):
            restore(world, snapshot)

    def test_restore_refuses_current_global_holding_removed_unnamed_entity(self):
        world = self.make_world("A knight has a courage (number).\nThere is a knight called Ada whose courage is 3.\n")
        snapshot = capture(world)
        stale = Thing("knight", "Gone", {"courage": Fraction(0)}, serial=world.serials + 1)
        stale.removed = True
        world.globals.vars["stale"] = stale
        with self.assertRaisesRegex(EnglishError, "removed unnamed entity"):
            restore(world, snapshot)
        self.assertIs(world.globals.vars["stale"], stale)


if __name__ == "__main__":
    unittest.main()
