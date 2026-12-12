from dataclasses import FrozenInstanceError
from types import SimpleNamespace
import unittest

from englishscript import _patches, _snapshots
from englishscript._causal_repair import (
    CausalEdge,
    IrreversibleEffect,
    RepairEvent,
    plan_repair,
)
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing, World


def allow(world, target, key, action, change):
    return True


def make_world():
    world = World()
    world._forgettable_fields = frozenset()
    world.history_slots = frozenset()
    thing = Thing("account", "Ada", {"balance": 10, "note": "private"}, serial=1)
    world.things["account"] = [thing]
    world.named["ada"] = thing
    world.made["account"] = 1
    world.serials = 1
    world.globals.vars["held"] = thing
    return world, thing


def patch_field(world, thing, field, value):
    before = _snapshots.capture(world)
    thing.fields[field] = value
    return _patches.differences(before, _snapshots.capture(world))


class CausalRepairTests(unittest.TestCase):
    def test_causal_chain_reverses_in_reverse_topological_order(self):
        world, account = make_world()
        approval = patch_field(world, account, "balance", 20)
        shipment = patch_field(world, account, "balance", 25)
        plan = plan_repair(
            world, "approval",
            (RepairEvent("approval", approval), RepairEvent("shipment", shipment)),
            (CausalEdge("approval", "shipment", "shipment record references approval"),),
            caller_asserts_complete=True,
        )
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual(plan.event_ids, ("approval", "shipment"))
        self.assertEqual([step.event_id for step in plan.inverse_actions], ["shipment", "approval"])
        self.assertFalse(plan.provenance_authenticated)
        self.assertTrue(plan.authorization_pending)
        self.assertTrue(plan.world_rules_pending)
        self.assertEqual(account.fields["balance"], 25)
        for action in plan.inverse_actions:
            _patches.apply(world, action.patch, authorize=allow)
        self.assertEqual(account.fields["balance"], 10)

    def test_causal_deletion_is_restored_before_its_field_change_is_reversed(self):
        world, account = make_world()
        approval = patch_field(world, account, "balance", 20)
        before_deletion = _snapshots.capture(world)
        del world.named["ada"]
        del world.globals.vars["held"]
        world.things["account"].remove(account)
        deletion = _patches.differences(before_deletion, _snapshots.capture(world))
        plan = plan_repair(
            world, "approval",
            (RepairEvent("approval", approval), RepairEvent("deletion", deletion)),
            (CausalEdge("approval", "deletion", "deletion references approval"),),
            caller_asserts_complete=True,
        )
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual([step.event_id for step in plan.inverse_actions], ["deletion", "approval"])
        for action in plan.inverse_actions:
            _patches.apply(world, action.patch, authorize=allow)
        self.assertIs(world.named["ada"], account)
        self.assertIs(world.globals.vars["held"], account)
        self.assertEqual(account.fields["balance"], 10)

    def test_parent_creation_and_child_field_change_prepare_as_one_virtual_state(self):
        world, _ = make_world()
        before_creation = _snapshots.capture(world)
        created = Thing("account", "Bea", {"balance": 5, "note": "new"}, serial=2)
        world.things["account"].append(created)
        world.named["bea"] = created
        world.made["account"] = 2
        world.serials = 2
        world.globals.vars["created"] = created
        creation = _patches.differences(before_creation, _snapshots.capture(world))
        field_change = patch_field(world, created, "balance", 8)
        plan = plan_repair(
            world, "create",
            (RepairEvent("create", creation), RepairEvent("field", field_change)),
            (CausalEdge("create", "field", "field change belongs to created account"),),
            caller_asserts_complete=True,
        )
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual([step.event_id for step in plan.inverse_actions], ["field", "create"])
        self.assertEqual(created.fields["balance"], 8)
        for action in plan.inverse_actions:
            _patches.apply(world, action.patch, authorize=allow)
        self.assertNotIn("bea", world.named)
        self.assertNotIn("created", world.globals.vars)

    def test_planning_never_runs_world_rules_and_marks_them_pending(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        calls = []
        world.rules["account"] = [SimpleNamespace(fn=lambda current, thing: calls.append(thing) or True)]
        plan = plan_repair(world, "approval", (RepairEvent("approval", patch),),
                           caller_asserts_complete=True)
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual(calls, [])
        self.assertTrue(plan.authorization_pending)
        self.assertTrue(plan.world_rules_pending)
        self.assertEqual(account.fields["balance"], 20)

    def test_identity_mismatch_refuses_a_preview(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        del world.named["ada"]
        account.name = "Renamed"
        world.named["renamed"] = account
        plan = plan_repair(world, "approval", (RepairEvent("approval", patch),),
                           caller_asserts_complete=True)
        self.assertEqual(plan.status, "refused_conflict")
        self.assertEqual(plan.inverse_actions, ())
        self.assertIn("original identity", plan.reason)

    def test_unrelated_edit_is_preserved_by_the_inverse(self):
        world, account = make_world()
        approval = patch_field(world, account, "balance", 20)
        account.fields["note"] = "later unrelated edit"
        plan = plan_repair(world, "approval", (RepairEvent("approval", approval),),
                           caller_asserts_complete=True)
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual(len(plan.inverse_actions), 1)
        _patches.apply(world, plan.inverse_actions[0].patch, authorize=allow)
        self.assertEqual(account.fields["balance"], 10)
        self.assertEqual(account.fields["note"], "later unrelated edit")

    def test_unrelated_conflicts_outside_the_causal_cone_do_not_block_repair(self):
        world, account = make_world()
        approval = patch_field(world, account, "note", "approved")
        first_unrelated = patch_field(world, account, "balance", 20)
        second_unrelated = patch_field(world, account, "balance", 30)
        plan = plan_repair(
            world, "approval",
            (RepairEvent("approval", approval),
             RepairEvent("unrelated-1", first_unrelated),
             RepairEvent("unrelated-2", second_unrelated)),
            caller_asserts_complete=True,
        )
        self.assertEqual(plan.status, "unverified_preview")
        self.assertEqual([step.event_id for step in plan.inverse_actions], ["approval"])
        _patches.apply(world, plan.inverse_actions[0].patch, authorize=allow)
        self.assertEqual(account.fields["note"], "private")
        self.assertEqual(account.fields["balance"], 30)

    def test_incomparable_overlapping_writes_are_refused(self):
        world, account = make_world()
        approval = patch_field(world, account, "balance", 20)
        later_edit = patch_field(world, account, "balance", 30)
        plan = plan_repair(world, "approval",
                           (RepairEvent("approval", approval), RepairEvent("unrelated", later_edit)),
                           caller_asserts_complete=True)
        self.assertEqual(plan.status, "refused_conflict")
        self.assertEqual(plan.inverse_actions, ())
        self.assertIn("no causal edge orders them", plan.reason)
        self.assertEqual(account.fields["balance"], 30)

    def test_missing_provenance_does_not_guess_a_consequence(self):
        world, account = make_world()
        approval = patch_field(world, account, "balance", 20)
        followup = patch_field(world, account, "note", "follow-up")
        plan = plan_repair(
            world, "approval",
            (RepairEvent("approval", approval), RepairEvent("followup", followup)),
            caller_asserts_complete=False,
        )
        self.assertEqual(plan.status, "provenance_incomplete")
        self.assertEqual(plan.inverse_actions, ())
        self.assertFalse(plan.provenance_authenticated)
        self.assertFalse(plan.caller_asserts_complete)
        self.assertEqual(account.fields["balance"], 20)
        self.assertEqual(account.fields["note"], "follow-up")

    def test_inverse_action_does_not_bypass_patch_authorization(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        plan = plan_repair(world, "approval", (RepairEvent("approval", patch),),
                           caller_asserts_complete=True)
        self.assertTrue(plan.inverse_actions[0].authorization_required)
        with self.assertRaisesRegex(EnglishError, "requires explicit authorization"):
            _patches.apply(world, plan.inverse_actions[0].patch)
        self.assertEqual(account.fields["balance"], 20)

    def test_irreversible_effects_become_unexecuted_explicit_handoffs(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        event = RepairEvent("approval", patch, (
            IrreversibleEffect("supplier-email", "Email sent to supplier", "Send cancellation notice"),
            IrreversibleEffect("truck-dispatch", "Truck dispatched"),
        ))
        plan = plan_repair(world, "approval", (event,), caller_asserts_complete=True)
        self.assertEqual(plan.status, "needs_compensation")
        self.assertEqual(plan.inverse_actions, ())
        self.assertEqual(len(plan.compensation_handoffs), 2)
        declared, missing = plan.compensation_handoffs
        self.assertEqual(declared.compensator, "Send cancellation notice")
        self.assertEqual(declared.status, "declared_compensator_requires_human_approval")
        self.assertEqual(missing.compensator, None)
        self.assertEqual(missing.status, "no_compensator_declared_manual_review_required")
        self.assertFalse(declared.executed)
        self.assertFalse(missing.executed)
        self.assertEqual(account.fields["balance"], 20)

    def test_edges_need_evidence_and_cycles_are_rejected(self):
        world, account = make_world()
        first = patch_field(world, account, "balance", 20)
        second = patch_field(world, account, "note", "changed")
        events = (RepairEvent("a", first), RepairEvent("b", second))
        with self.assertRaisesRegex(ValueError, "explicit evidence"):
            plan_repair(world, "a", events, (CausalEdge("a", "b", " "),), caller_asserts_complete=True)
        with self.assertRaisesRegex(ValueError, "cycle"):
            plan_repair(world, "a", events,
                        (CausalEdge("a", "b", "record 1"), CausalEdge("b", "a", "record 2")),
                        caller_asserts_complete=True)

    def test_plan_types_are_immutable_and_bounded(self):
        world, account = make_world()
        patch = patch_field(world, account, "balance", 20)
        plan = plan_repair(world, "approval", (RepairEvent("approval", patch),),
                           caller_asserts_complete=True)
        with self.assertRaises(FrozenInstanceError):
            plan.status = "executed"
        with self.assertRaisesRegex(ValueError, "limit of"):
            plan_repair(world, "approval",
                        tuple(RepairEvent(f"e{i}", patch) for i in range(129)),
                        caller_asserts_complete=True)


if __name__ == "__main__":
    unittest.main()
