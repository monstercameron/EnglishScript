"""Every part of the world that a waiting "Try:" or a race contender can change, and how each is taken out
while the strand waits, put back when it goes on, and given up if the block fails.

A new attribute of World belongs in one of the groups below; tests/test_blender_held_state.py fails until it is."""

from __future__ import annotations

from ._step_changes import _same

# Seen only by the strand until its changes are applied: each entry is kept or dropped by itself.
MAPS = ("named", "thing_parts", "component_slots", "kept_owners", "kept_order", "kept_lists", "beliefs",
        "assumptions", "provenance_log")
# The maps whose values are tables or lists of things that others add to meanwhile, so each item is kept by itself.
SHARED = ("kept_lists", "kept_owners", "thing_parts")
LISTS = ("keepers", "formal_assumptions", "find_certificates")
VALUES = ("today_override",)
# Seen only by the strand, and handled by name here or in HeldChanges.
OTHER = ("things", "globals", "past", "authorizations", "confirmed_caches", "undo_steps", "unique_index", "indexes",
         "lasting")
# Never hidden, so that two strands are never given the same one. A block that fails gives its own back,
# unless others have taken later ones meanwhile.
COUNTERS = ("made", "rng_state", "random_seed", "belief_clock", "grants_made")
# Money and time used, and what is said or done outside: a failed block does not take these back.
CHARGES = ("charges", "allowance_stack")
STAYS = (
    "answers", "answered", "asker", "ask", "given", "awaiting", "observations", "questions_asked", "output_buffer",
    "external_spend", "libraries", "libraries_state", "replay_log", "replay_reports", "replaying", "tool_traces",
    "trace", "trace_stack", "trace_transcript", "traced", "last_workout_trace", "distillation_audit",
    "_distillation_monitor", "said_in_example", "examples", "testing", "serials", "changed", "_out", "out", "err",
    "exit_status", "ended", "has_origins", "location_ledger", "location_committed", "location_open",
    "location_tries", "location_place",
    "location_try_seq", "page_form_values", "panel_providers", "decision_claims", "decision_lock",
    "decision_request_id", "decision_request_keys", "decision_session", "decision_store", "decision_suspended",
    "decision_values", "decision_workflow_id", "assessment_request_serial", "referrals", "pairing",
    "proving_check", "undo_active", "dirtyAll", "_dynamics_firing", "_gil_warning_emitted",
    "_forgettable_fields", "_forgettable_expirations", "_retention_origins", "_retention_reports",
    "_retention_tombstones", "_retention_epoch", "_retention_expiry_deadlines", "_retention_expiry_tasks",
    "_retention_expiry_tokens", "_last_erasure_report", "_snapshot_public_fields", "_snapshot_forgettable_fields",
)
# The strand machinery's own, swapped as strands take turns.
MACHINERY = (
    "strands", "named_works", "hold", "busy", "handler_stacks", "_next_handler_identity", "actor_stack", "model_tainted",
    "reacting", "chain", "searches", "settling", "depth", "_building_component", "reaction_strands",
    "supervisors", "on_step", "on_async_error", "hosted",
)
# Set when the program starts, by definitions, or by sentences that are refused inside a block.
SETUP = (
    "model", "judge", "judges", "judge_forms", "web", "cli_args", "blocked_env", "max_threads", "_fraction_cls",
    "project", "project_arguments", "program", "folder", "currencies", "history_slots", "number_bits", "reactions",
    "settlers", "rules", "keeps_history", "unique_rules", "superkinds", "scripts", "revisions", "pending_swaps",
    "revision_compiler", "revision_previous", "revision_trials", "revision_rollback_reasons", "revision_fuel",
    "revision_ledger", "live_upgrades", "code_epoch", "in_test_mode", "offline_from_caller", "sandboxed",
    "sandbox_shelf", "places", "keepers_made", "_staged_reactive_pin", "_staged_reactive_program",
    "_staged_reactive_reactions", "_checked_rule_fallback_preludes", "_checked_rule_fallback_slots",
    "_checked_rules_active", "_checked_rules_epoch", "_checked_rules_evidence", "_checked_rules_revision",
    "_checked_rules_spent_proposals", "_checked_rules_switch_epochs",
)
CLASSIFIED = frozenset(MAPS + LISTS + VALUES + OTHER + COUNTERS + CHARGES + STAYS + MACHINERY + SETUP)

_GONE = object()


def _copy(value):
    if type(value) is list:
        return list(value)
    if type(value) is dict:
        return dict(value)
    return value


def _entries(world, name):
    if name == "authorizations":
        return {grant["number"]: grant for grant in world.authorizations}
    return getattr(world, name)


def taken(world):
    """A copy of what a block can change, to compare with and to put back."""
    return {
        "maps": {name: {key: _copy(value) for key, value in getattr(world, name).items()} for name in MAPS},
        "authorizations": {key: dict(grant) for key, grant in _entries(world, "authorizations").items()},
        "lists": {name: list(getattr(world, name)) for name in LISTS},
        "values": {name: getattr(world, name) for name in VALUES},
        "provenance": dict(world.globals.provenance),
        "undone": [(step, (step.reversed_done, step.reversed_log))
                   for step in getattr(world, "undo_steps", {}).values()],
    }


def differences(before, world):
    """What has changed since `before` was taken, as changes `apply` can make again."""
    changes = []
    for name in SHARED:
        changes += _shared_differences(name, before["maps"][name], getattr(world, name))
    for name in (*(name for name in MAPS if name not in SHARED), "authorizations", "provenance"):
        was = before["maps"][name] if name in before["maps"] else before[name]
        now = world.globals.provenance if name == "provenance" else _entries(world, name)
        changes += [("entry", name, key, _copy(value)) for key, value in now.items()
                    if not (key in was and _same(was[key], value))]
        changes += [("gone", name, key) for key in was if key not in now]
    for name in LISTS:
        was, now = before["lists"][name], getattr(world, name)
        changes += [("removed item", name, item) for item in was if all(item is not each for each in now)]
        changes += [("item", name, item) for item in now if all(item is not each for each in was)]
    changes += [("value", name, getattr(world, name)) for name in VALUES if getattr(world, name) != before["values"][name]]
    changes += [("undone", step, (step.reversed_done, step.reversed_log)) for step, was in before["undone"]
                if (step.reversed_done, step.reversed_log) != was]
    return changes


def _shared_differences(name, before, after):
    changes = []
    for key in {**before, **after}:
        if name == "kept_lists":
            was, now = before.get(key, {}), after.get(key, {})
        else:
            was, now = ({id(thing): thing for thing in table.get(key, ())} for table in (before, after))
        changes += [("shared gone", name, key, inner, thing) for inner, thing in was.items()
                    if now.get(inner) is not thing]
        changes += [("shared", name, key, inner, thing) for inner, thing in now.items()
                    if was.get(inner) is not thing]
    return changes


def _apply_shared(world, change):
    what, name, key, inner, thing = change
    table = getattr(world, name)
    if name != "kept_lists":
        things = [each for each in table.get(key, ()) if each is not thing]
        table[key] = things + [thing] if what == "shared" and not thing.removed else things
        return
    kept = table.setdefault(key, {})
    if what == "shared gone":
        if kept.get(inner) is thing:
            del kept[inner]
        return
    theirs = kept.get(inner)
    if theirs is None or theirs.removed:
        kept[inner] = thing
    elif theirs is not thing:  # others have made the thing kept for the same item meanwhile
        thing.removed = True
        for items in world.things.values():
            items[:] = [each for each in items if each is not thing]


def apply(world, change):
    """Make one change `differences` found. False if it is not one of them."""
    what = change[0]
    if what in ("entry", "gone"):
        name, key = change[1], change[2]
        if name == "authorizations":
            grants = {grant["number"]: grant for grant in world.authorizations}
            grants.pop(key, None)
            if what == "entry":
                grants[key] = dict(change[3])
            world.authorizations = [grants[number] for number in sorted(grants)]
        else:
            table = world.globals.provenance if name == "provenance" else getattr(world, name)
            if what == "entry":
                table[key] = _copy(change[3])
            else:
                table.pop(key, None)
    elif what in ("shared", "shared gone"):
        _apply_shared(world, change)
    elif what == "item":
        getattr(world, change[1]).append(change[2])
    elif what == "removed item":
        items = getattr(world, change[1])
        items[:] = [each for each in items if each is not change[2]]
    elif what == "value":
        setattr(world, change[1], change[2])
    elif what == "undone":
        change[1].reversed_done, change[1].reversed_log = change[2]
    else:
        return False
    return True


def put_back(world, before):
    """Make everything `taken` copied what it was."""
    for name in MAPS:
        setattr(world, name, {key: _copy(value) for key, value in before["maps"][name].items()})
    world.authorizations = [dict(grant) for grant in before["authorizations"].values()]
    for name in LISTS:
        getattr(world, name)[:] = before["lists"][name]
    for name, value in before["values"].items():
        setattr(world, name, value)
    world.globals.provenance.clear()
    world.globals.provenance.update(before["provenance"])
    for step, was in before["undone"]:
        step.reversed_done, step.reversed_log = was


def counted(world):
    """The counters as they stand, one for each kind of thing made."""
    found = {("made", kind): count for kind, count in world.made.items()}
    found.update({(name, None): getattr(world, name) for name in COUNTERS[1:]})
    return found


def give_back(world, before, others):
    """Return each counter to `before`, unless someone else has moved it (`others`) since."""
    for key, value in counted(world).items():
        name, kind = key
        if key in others or before.get(key, _GONE) == value:
            continue
        if name == "made":
            if key in before:
                world.made[kind] = before[key]
            else:
                world.made.pop(kind, None)
        else:
            setattr(world, name, before[key])
