from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import hashlib
import math
from typing import Any
from threading import Lock
from weakref import WeakKeyDictionary, ref

from .runtime import remembered_too
from .lexer import EnglishError


@dataclass(frozen=True)
class ThingRef:
    serial: int
    kind: str
    world_id: int
    _token: Any = field(repr=False)


@dataclass(frozen=True)
class FrozenRecord:
    kind: str
    fields: tuple[tuple[str, Any], ...]


@dataclass(frozen=True)
class FrozenTagged:
    tag: str
    fields: tuple[tuple[str, Any], ...]


@dataclass(frozen=True)
class FrozenContainer:
    kind: str
    items: tuple[Any, ...]


@dataclass(frozen=True)
class FrozenMapping:
    kind: str
    pairs: tuple[tuple[Any, Any], ...]


@dataclass(frozen=True)
class FrozenSnapshot:
    value: Any


@dataclass(frozen=True)
class ThingSnapshot:
    serial: int
    kind: str
    name: str
    fields: tuple[tuple[str, Any], ...]
    marks: frozenset[str]
    removed: bool


@dataclass(frozen=True, repr=False)
class WorldSnapshot:
    world_id: int
    things: tuple[ThingSnapshot, ...]
    order: tuple[tuple[str, tuple[int, ...]], ...]
    named: tuple[tuple[str, int], ...]
    made: tuple[tuple[str, int], ...]
    serials: int = field(compare=False)
    globals: tuple[tuple[str, Any], ...]
    provenance: tuple[tuple[str, Any], ...]
    thing_parts: tuple[tuple[Any, Any], ...]
    kept_owners: tuple[tuple[Any, Any], ...]
    kept_order: tuple[tuple[Any, Any], ...]
    kept_lists: tuple[tuple[Any, Any], ...]
    changed: bool = field(compare=False)
    has_callbacks: bool
    beliefs_present: bool
    beliefs: Any
    belief_clock: Any
    _entity_refs: tuple[tuple[int, Any], ...] = field(repr=False, compare=False)
    _guard: Any = field(repr=False, compare=False)
    _seal: Any = field(repr=False, compare=False)
    _token: Any = field(repr=False, compare=False)
    retention_guard: Any = None
    forgettable_fields: tuple[tuple[str, str], ...] = ()
    history_slots: tuple[str, ...] = ()
    history_guard: str = ""
    _owner_ref: Any = field(default=None, repr=False, compare=False)
    past: Any = field(default=None, compare=False)
    shapes: tuple[tuple[str, int], ...] = ()
    charges: tuple[tuple[Any, Any], ...] = field(default=(), repr=False, compare=False)
    steps: tuple[int, ...] = field(default=(), repr=False, compare=False)

    def __repr__(self):
        return "WorldSnapshot()"


_SEAL = object()
_WORLD_TOKENS = WeakKeyDictionary()
_WORLD_TOKENS_LOCK = Lock()


def _world_token(world):
    with _WORLD_TOKENS_LOCK:
        token = _WORLD_TOKENS.get(world)
        if token is None:
            token = object()
            _WORLD_TOKENS[world] = token
        return token


def _error(message, line=None):
    return EnglishError(message, line, stage="run", recoverable=True)


def _fail(message):
    raise _error(message)


def _runtime_types():
    from .runtime import ESMap, ESSet, RecordValue, TaggedValue, Thing
    return ESMap, ESSet, RecordValue, TaggedValue, Thing


def _registry_for(world):
    _, _, _, _, Thing = _runtime_types()
    found = {}
    for values in world.things.values():
        for thing in values:
            if not isinstance(thing, Thing):
                _fail("A world snapshot found an unsupported entity index entry.")
            if thing.serial in found and found[thing.serial] is not thing:
                _fail("A world contains two different things with the same serial number.")
            found[thing.serial] = thing
    for thing in world.named.values():
        if not isinstance(thing, Thing):
            _fail("A world snapshot found an unsupported named value.")
        if thing.serial in found and found[thing.serial] is not thing:
            _fail("A world contains two different things with the same serial number.")
        found[thing.serial] = thing
    return found


def _check_ledger_state(world):
    history_slots = getattr(world, "history_slots", None)
    if history_slots is None:
        _fail("A world snapshot needs the compiler's history-slot metadata.")
    history_slots = frozenset(history_slots)
    if any(isinstance(slot, str) and slot.startswith("\0") and slot not in history_slots for slot in world.globals.vars):
        _fail("A world with hidden ledger state cannot be captured or restored from a snapshot.")
    if "\0obligations" in world.globals.vars:
        _fail("A world with obligation history cannot be captured or restored from a snapshot.")
    indexed = _registry_for(world)
    named = {id(thing) for thing in world.named.values()}
    active = set()

    def visit(value):
        ESMap, ESSet, RecordValue, TaggedValue, Thing = _runtime_types()
        if isinstance(value, Thing):
            if indexed.get(value.serial) is not value:
                if value.removed and id(value) not in named:
                    _fail("A global still holds a removed unnamed entity; its identity cannot be restored safely.")
                _fail("A global holds an entity outside the current world's indexes.")
            return
        if value is None or isinstance(value, (bool, int, float, str, bytes, Fraction, Decimal, date, datetime, timedelta)):
            return
        identity = id(value)
        if identity in active:
            _fail("A world snapshot cannot contain a cyclic global value.")
        if isinstance(value, (RecordValue, TaggedValue)):
            active.add(identity)
            for _, item in value.fields:
                visit(item)
            active.remove(identity)
        elif isinstance(value, (tuple, list, set, frozenset, dict, ESMap, ESSet)):
            active.add(identity)
            if isinstance(value, dict):
                items = (item for pair in value.items() for item in pair)
            elif isinstance(value, ESMap):
                items = (item for pair in value.pairs for item in pair)
            elif isinstance(value, ESSet):
                items = iter(value.items)
            else:
                items = value
            for item in items:
                visit(item)
            active.remove(identity)

    for value in world.globals.vars.values():
        if not _is_handle(value):
            visit(value)


def _freeze(value, entities, active=None, world_id=None, token=None):
    from .runtime import ESMap, ESSet, RecordValue, TaggedValue, Thing
    if isinstance(value, WorldSnapshot):
        if value._seal is not _SEAL or value.world_id != world_id or value._token is not token:
            _fail("A world snapshot cannot include a snapshot from another world.")
        return FrozenSnapshot(value)
    if value is None or isinstance(value, (bool, int, str, bytes, Fraction, Decimal, date, datetime, timedelta)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail("A world snapshot cannot contain an infinite or undefined number.")
        return value
    if isinstance(value, Thing):
        if entities.get(value.serial) is not value:
            if value.removed:
                _fail("A world snapshot cannot include a removed unnamed entity held by a value.")
            _fail("A world snapshot cannot include a thing outside this world's indexed entities.")
        return ThingRef(value.serial, value.kind, world_id, token)
    active = active if active is not None else set()
    identity = id(value)
    if identity in active:
        _fail("A world snapshot cannot contain a cyclic collection.")
    if isinstance(value, RecordValue):
        active.add(identity)
        result = FrozenRecord(value.kind, tuple((name, _freeze(item, entities, active, world_id, token)) for name, item in value.fields))
        active.remove(identity)
        return result
    if isinstance(value, TaggedValue):
        active.add(identity)
        result = FrozenTagged(value.tag, tuple((name, _freeze(item, entities, active, world_id, token)) for name, item in value.fields))
        active.remove(identity)
        return result
    if isinstance(value, (tuple, list, set, frozenset, ESSet)):
        active.add(identity)
        items = value.items if isinstance(value, ESSet) else value
        frozen = tuple(_freeze(item, entities, active, world_id, token) for item in items)
        active.remove(identity)
        if isinstance(value, set | frozenset):
            frozen = tuple(sorted(frozen, key=repr))
        kind = "es_set" if isinstance(value, ESSet) else "tuple" if isinstance(value, tuple) else "list" if isinstance(value, list) else "set" if isinstance(value, set) else "frozenset"
        return FrozenContainer(kind, frozen)
    if isinstance(value, (dict, ESMap)):
        active.add(identity)
        pairs = value.pairs if isinstance(value, ESMap) else value.items()
        frozen = tuple((_freeze(key, entities, active, world_id, token), _freeze(item, entities, active, world_id, token)) for key, item in pairs)
        active.remove(identity)
        return FrozenMapping("es_map" if isinstance(value, ESMap) else "dict", frozen)
    _fail(f"A world snapshot cannot freeze values of type {type(value).__name__}.")


def _thaw(value, entities, world_id, token):
    from .runtime import ESMap, ESSet, RecordValue, TaggedValue
    if isinstance(value, FrozenSnapshot):
        if value.value.world_id != world_id or value.value._token is not token or value.value._seal is not _SEAL:
            _fail("A world snapshot contains a nested snapshot from another world.")
        return value.value
    if isinstance(value, ThingRef):
        if value.world_id != world_id or value._token is not token:
            _fail("A world snapshot contains a thing reference from another world.")
        thing = entities.get(value.serial)
        if thing is None or thing.kind != value.kind:
            _fail("A world snapshot refers to an entity that cannot be restored.")
        return thing
    if isinstance(value, FrozenRecord):
        return RecordValue(value.kind, tuple((name, _thaw(item, entities, world_id, token)) for name, item in value.fields))
    if isinstance(value, FrozenTagged):
        return TaggedValue(value.tag, tuple((name, _thaw(item, entities, world_id, token)) for name, item in value.fields))
    if isinstance(value, FrozenContainer):
        items = tuple(_thaw(item, entities, world_id, token) for item in value.items)
        return {
            "tuple": lambda: items,
            "list": lambda: list(items),
            "set": lambda: set(items),
            "frozenset": lambda: frozenset(items),
            "es_set": lambda: ESSet(items),
        }[value.kind]()
    if isinstance(value, FrozenMapping):
        pairs = tuple((_thaw(key, entities, world_id, token), _thaw(item, entities, world_id, token)) for key, item in value.pairs)
        return ESMap(pairs) if value.kind == "es_map" else dict(pairs)
    if value is None or isinstance(value, (bool, int, float, str, bytes, Fraction, Decimal, date, datetime, timedelta)):
        return value
    _fail("A world snapshot contains an unsupported frozen value.")


def _library_guard(world):
    states = {}
    modules = []
    for name, entry in sorted(world.libraries.items()):
        if isinstance(entry, tuple) and len(entry) == 2:
            module, state = entry
            states[name] = state
            modules.append((name, id(module)))
        else:
            states[name] = entry
            modules.append((name, None))
    return states, tuple(modules)


def _guard(world, entities):
    history_guard = _history_guard(world, entities)
    library_states, library_modules = _library_guard(world)
    values = (
        [{key: value for key, value in grant.items() if key != "remaining"} for grant in world.authorizations],
        world.answers,
        world.given,
        world.provenance_log,
        world.tool_traces,
        library_states,
        world.today_override,
        world.random_seed,
        world.rng_state,
        world.code_epoch,
        world.pending_swaps,
        world.assumptions,
        world.confirmed_caches,
        tuple(sorted((kind, tuple((id(rule), id(getattr(rule, "fn", None))) for rule in rules)) for kind, rules in world.rules.items())),
        tuple(id(rule) for rule in world.unique_rules),
        tuple(id(item) for item in world.formal_assumptions),
        id(world.project),
        world.superkinds,
        getattr(world, "currencies", {}),
        getattr(world, "beliefs", None),
        tuple(getattr(world, "_forgettable_fields", getattr(world, "_snapshot_forgettable_fields", ()))),
        history_guard,
        world.belief_clock if hasattr(world, "belief_clock") else None,
        library_modules,
        tuple(sorted((name, tuple(frame.identity for frame in stack)) for name, stack in world.handler_stacks.items())),
        _checked_rules_guard(world),
    )
    token = _world_token(world)
    from ._retention import retention_guard
    values += (retention_guard(world),)
    return _freeze(values, entities, world_id=id(world), token=token)


def _history_guard(world, entities):
    slots = tuple(sorted(getattr(world, "history_slots", ())))
    frozen = tuple((slot, slot in world.globals.vars,
                    _freeze(world.globals.vars[slot], entities, world_id=id(world), token=_world_token(world))
                    if slot in world.globals.vars else None) for slot in slots)
    return hashlib.sha256(repr(frozen).encode("utf-8")).hexdigest()


def _checked_rules_guard(world):
    epoch = getattr(world, "_checked_rules_epoch", None)
    if epoch is not None and (type(epoch) is not int or epoch < 0):
        _fail("A world has invalid checked-rule history and cannot be snapshotted.")
    active = getattr(world, "_checked_rules_active", None)
    if active is None:
        active_guard = None
    elif type(active) is dict:
        rows = []
        for name, item in active.items():
            target = getattr(item, "target", None)
            slot = getattr(item, "slot", None)
            revision = getattr(item, "revision", None)
            record = getattr(item, "record", None)
            rule = getattr(item, "rule", None)
            if (type(name) is not str or type(target) is not str or type(revision) is not int
                    or slot is None or record is None or rule is None):
                _fail("A world has invalid active checked-rule state and cannot be snapshotted.")
            rows.append((name, target, id(slot), revision, id(record), id(rule)))
        active_guard = tuple(sorted(rows))
    else:
        _fail("A world has invalid active checked-rule state and cannot be snapshotted.")
    monitor = getattr(world, "_distillation_monitor", None)
    if monitor is None:
        monitor_guard = None
    elif type(monitor) is dict:
        rows = []
        for key, state in monitor.items():
            if type(state) is not dict:
                _fail("A world has invalid checked-rule drift counters and cannot be snapshotted.")
            counters = tuple((name, state.get(name)) for name in ("eligible", "samples", "disagreements", "failures"))
            if any(type(value) is not int or value < 0 for _, value in counters):
                _fail("A world has invalid checked-rule drift counters and cannot be snapshotted.")
            if set(state) != {name for name, _ in counters}:
                _fail("A world has unsupported checked-rule drift state and cannot be snapshotted.")
            rows.append((id(key), counters))
        monitor_guard = tuple(sorted(rows))
    else:
        _fail("A world has invalid checked-rule drift counters and cannot be snapshotted.")
    return epoch, active_guard, monitor_guard


def _freeze_fields(fields, entities, world_id, token):
    return tuple((name, _freeze(value, entities, world_id=world_id, token=token)) for name, value in sorted(fields.items()))


def _is_handle(value):
    if isinstance(value, WorldSnapshot):
        return True
    try:
        from ._patches import Patch
    except ImportError:
        return False
    return isinstance(value, Patch)


def capture(world):
    _check_ledger_state(world)
    token = _world_token(world)
    from ._retention import assert_snapshot_safe, retention_guard
    registered = getattr(world, "_forgettable_fields", getattr(world, "_snapshot_forgettable_fields", None))
    if registered is None:
        _fail("A world snapshot needs the compiler's forgettable-field metadata.")
    registered = tuple(tuple(item) for item in registered)
    if registered:
        _fail("World snapshots are unavailable while the program declares forgettable fields.")
    assert_snapshot_safe(world)
    registry = _registry_for(world)
    order = tuple((kind, tuple(thing.serial for thing in values)) for kind, values in world.things.items())
    named = tuple(sorted((name, thing.serial) for name, thing in world.named.items()))
    things = tuple(
        ThingSnapshot(thing.serial, thing.kind, thing.name, _freeze_fields(thing.fields, registry, id(world), token),
                      frozenset(thing.marks), bool(thing.removed))
        for thing in sorted(registry.values(), key=lambda item: item.serial)
    )
    beliefs_present = hasattr(world, "beliefs")
    beliefs = _freeze(getattr(world, "beliefs", None), registry, world_id=id(world), token=token)
    history_slots = tuple(sorted(world.history_slots))
    history_guard = _history_guard(world, registry)
    globals_ = {name: value for name, value in world.globals.vars.items()
                if name not in history_slots and not _is_handle(value)}
    past_items = sorted(getattr(world, "past", {}).items(), key=lambda item: repr(item[0]))
    past = _freeze(dict(past_items), registry, world_id=id(world), token=token)
    return WorldSnapshot(
        id(world), things, order, named, tuple(sorted(world.made.items())), world.serials,
        _freeze_fields(globals_, registry, id(world), token), _freeze_fields(world.globals.provenance, registry, id(world), token),
        _freeze(world.thing_parts, registry, world_id=id(world), token=token), _freeze(world.kept_owners, registry, world_id=id(world), token=token),
        _freeze(world.kept_order, registry, world_id=id(world), token=token), _freeze(world.kept_lists, registry, world_id=id(world), token=token), bool(world.changed),
        bool(world.keepers or world.reactions or world.settlers), beliefs_present, beliefs,
        getattr(world, "belief_clock", None), tuple(sorted(registry.items())), _guard(world, registry), _SEAL,
        token, retention_guard(world), registered, history_slots, history_guard, ref(world), past, _shapes(world),
        tuple(world.charges.items()), _steps_done(world),
    )


def _steps_done(world):
    from ._undo_syntax import steps_done

    return steps_done(world)


def _shapes(world):
    """Which revision of its properties each kind of thing is on, for the kinds that have left their first."""
    live = getattr(world, "live_upgrades", None)
    return tuple(sorted((kind, slot.active_rev) for kind, slot in getattr(live, "shapes", {}).items()
                        if slot.active_rev != 1))


def _validate(world, snapshot, authorize, *, allow_callbacks=False):
    from .runtime import Thing
    from ._retention import validate_restore
    token = _world_token(world)
    if not isinstance(snapshot, WorldSnapshot) or snapshot._seal is not _SEAL:
        _fail("This is not a trusted world snapshot.")
    if snapshot.world_id != id(world) or snapshot._token is not token:
        _fail("A world snapshot can be restored only into the world that created it.")
    _check_ledger_state(world)
    if any(isinstance(slot, str) and slot.startswith("\0") and slot not in snapshot.history_slots
           for slot, _ in snapshot.globals):
        _fail("A snapshot containing hidden ledger history cannot be restored.")
    validate_restore(world, snapshot.retention_guard)
    if world.model_tainted:
        _fail("A model cannot restore a world snapshot.")
    if world.actor_stack:
        if authorize is None or not authorize(world):
            _fail("Restoring this world snapshot is not authorized for the active actor.")
    elif authorize is not None and not authorize(world):
        _fail("Restoring this world snapshot is not authorized.")
    if not allow_callbacks and (snapshot.has_callbacks or world.keepers or world.reactions or world.settlers):
        _fail("A world with Keep or Whenever callbacks cannot be restored from a snapshot.")
    if _shapes(world) != snapshot.shapes:
        _fail("Things have gained or lost properties since this snapshot was taken, so putting the world back "
              "would lose values. Take the snapshot after the change to the properties.")
    current_entities = _registry_for(world)
    current_guard = _guard(world, current_entities)
    current_history_guard = _history_guard(world, current_entities)
    if (current_guard != snapshot._guard or current_history_guard != snapshot.history_guard
            or snapshot.history_slots != tuple(sorted(world.history_slots))):
        _fail("The world has changed its authority, external observations, time, randomness or code since this snapshot was taken.")
    entities = dict(snapshot._entity_refs)
    if len(entities) != len(snapshot._entity_refs):
        _fail("A world snapshot has duplicate entity identities.")
    records = {thing.serial: thing for thing in snapshot.things}
    if len(records) != len(snapshot.things) or set(records) != set(entities):
        _fail("A world snapshot has an inconsistent entity table.")
    for serial, thing in entities.items():
        if not isinstance(thing, Thing) or thing.serial != serial or records[serial].kind != thing.kind:
            _fail("A world snapshot has a mismatched entity identity.")
    target_order = {}
    for kind, serials in snapshot.order:
        if kind in target_order or len(set(serials)) != len(serials):
            _fail("A world snapshot has duplicate entity ordering entries.")
        if any(serial not in records or records[serial].removed for serial in serials):
            _fail("A world snapshot orders an entity that is missing or removed.")
        target_order[kind] = [entities[serial] for serial in serials]
    names = {}
    folded_names = set()
    for name, serial in snapshot.named:
        folded = name.casefold()
        if name in names or folded in folded_names or serial not in records:
            _fail("A world snapshot has an invalid name index.")
        item = records[serial]
        if item.name.casefold() != name.casefold():
            _fail("A world snapshot's name index does not match its entity.")
        names[name] = entities[serial]
        folded_names.add(folded)
    restored_fields = {}
    for serial, record in records.items():
        if not isinstance(record.kind, str) or not isinstance(record.name, str) or not isinstance(record.removed, bool):
            _fail("A world snapshot has invalid entity identity fields.")
        if not isinstance(record.fields, tuple) or any(not isinstance(name, str) for name, _ in record.fields):
            _fail("A world snapshot has invalid entity fields.")
        if not isinstance(record.marks, frozenset) or any(not isinstance(mark, str) for mark in record.marks):
            _fail("A world snapshot has invalid entity marks.")
        restored_fields[serial] = {name: _thaw(value, entities, id(world), token) for name, value in record.fields}
    globals_ = {name: _thaw(value, entities, id(world), token) for name, value in snapshot.globals}
    provenance = {name: _thaw(value, entities, id(world), token) for name, value in snapshot.provenance}
    thing_parts = _thaw(snapshot.thing_parts, entities, id(world), token)
    kept_owners = _thaw(snapshot.kept_owners, entities, id(world), token)
    kept_order = _thaw(snapshot.kept_order, entities, id(world), token)
    kept_lists = _thaw(snapshot.kept_lists, entities, id(world), token)
    beliefs = _thaw(snapshot.beliefs, entities, id(world), token)
    past = {} if snapshot.past is None else _thaw(snapshot.past, entities, id(world), token)
    if not all(isinstance(value, dict) for value in (thing_parts, kept_owners, kept_order, kept_lists)):
        _fail("A world snapshot has invalid ownership indexes.")
    if not isinstance(past, dict):
        _fail("This snapshot of the world is damaged: what it saved of earlier values can't be read.")
    unique_index = {}
    for kind, prop, rule_text, value_type in world.unique_rules:
        entries = {}
        for thing in target_order.get(kind, ()):
            value = restored_fields[thing.serial].get(prop)
            if value is None:
                continue
            key = world._key(value)
            if key in entries and entries[key] is not thing:
                _fail(f'Restoring this snapshot would break "{rule_text}": two things would share {prop}.')
            entries[key] = thing
        unique_index[(kind, prop)] = entries
    made = dict(snapshot.made)
    if any(not isinstance(kind, str) or not isinstance(count, int) or count < 0 for kind, count in made.items()):
        _fail("A world snapshot has invalid creation counters.")
    if not isinstance(globals_, dict) or not isinstance(provenance, dict):
        _fail("A world snapshot has invalid global bindings.")
    prepared = (entities, records, target_order, names, restored_fields, globals_, provenance, thing_parts,
                kept_owners, kept_order, kept_lists, beliefs, made, unique_index, past)
    _check_rules(world, snapshot, prepared)
    return prepared


def _install(world, snapshot, prepared):
    entities, records, target_order, names, restored_fields, globals_, provenance, thing_parts, kept_owners, kept_order, kept_lists, beliefs, made, unique_index, past = prepared
    globals_.update((name, value) for name, value in world.globals.vars.items()
                    if name in snapshot.history_slots or _is_handle(value))
    current = _registry_for(world)
    for serial, thing in current.items():
        if serial not in entities or entities[serial] is not thing:
            thing.removed = True
    for serial, record in records.items():
        thing = entities[serial]
        thing.name = record.name
        thing.fields = restored_fields[serial]
        thing.marks = set(record.marks)
        thing.removed = record.removed
    world.things = target_order
    world.named = names
    world.made = made
    world.serials = max(world.serials, snapshot.serials)
    world.globals.vars.clear()
    world.globals.vars.update(globals_)
    world.globals.provenance.clear()
    world.globals.provenance.update(provenance)
    world.has_origins = world.has_origins or any(type(key) is tuple for key in provenance)
    world.thing_parts = thing_parts
    world.kept_owners = kept_owners
    world.kept_order = kept_order
    world.kept_lists = kept_lists
    world.past = {key: remembered_too(world.past.get(key), past.get(key, world.past.get(key)))
                  for key in {*past, *world.past}}
    world.indexes = {}
    world.unique_index = unique_index
    world.changed = snapshot.changed


def _check_rules(world, snapshot, prepared):
    if not any(world.rules.values()):
        return
    rollback = world.snapshot(world.globals)
    try:
        _install(world, snapshot, prepared)
        seen = set()
        for items in world.things.values():
            for thing in items:
                if id(thing) in seen or thing.removed:
                    continue
                seen.add(id(thing))
                for rule in world.rules_for(thing.kind):
                    if not rule.fn(world, thing):
                        text = getattr(rule, "text", "a world rule")
                        _fail(f'Restoring this snapshot would break a rule: "{text}".')
    finally:
        rollback()


def restore(world, snapshot, authorize=None, *, allow_callbacks=False):
    prepared = _validate(world, snapshot, authorize, allow_callbacks=allow_callbacks)
    _install(world, snapshot, prepared)
    from ._allowance import charged_since, refund
    refund(world, {entry: amount for entry, amount in charged_since(world, dict(snapshot.charges)).items()
                   if not entry[2]})
    from ._undo_syntax import give_nothing_back_twice
    give_nothing_back_twice(world, snapshot.steps)
    world.remember_changes(())
    return None


def thing_ref(snapshot, serial):
    _ensure_trusted(snapshot)
    record = next((thing for thing in snapshot.things if thing.serial == serial), None)
    return ThingRef(record.serial, record.kind, snapshot.world_id, snapshot._token) if record is not None else None


def _ensure_trusted(snapshot):
    if not isinstance(snapshot, WorldSnapshot) or snapshot._seal is not _SEAL:
        raise _error("This is not a trusted world snapshot.")
    if snapshot._owner_ref is None or snapshot._owner_ref() is None:
        raise _error("This snapshot's world is no longer available.")


def _record(snapshot, target):
    _ensure_trusted(snapshot)
    _, _, _, _, Thing = _runtime_types()
    if isinstance(target, Thing):
        known = dict(snapshot._entity_refs).get(target.serial)
        if known is not target:
            raise _error("That thing is not the same entity captured in this snapshot.")
        ref = ThingRef(target.serial, target.kind, snapshot.world_id, snapshot._token)
    elif isinstance(target, ThingRef):
        if target.world_id != snapshot.world_id or target._token is not snapshot._token:
            raise _error("That thing reference belongs to another world.")
        ref = target
    else:
        raise _error("A snapshot lookup needs a thing or a frozen thing reference.")
    record = next((thing for thing in snapshot.things if thing.serial == ref.serial and thing.kind == ref.kind), None)
    if record is None:
        raise _error("That thing is not part of this snapshot.")
    return record


def read(snapshot, target, property_name):
    record = _record(snapshot, target)
    if record.removed:
        raise _error(f'{record.name} had been removed in this snapshot.')
    for name, value in record.fields:
        if name == property_name:
            from ._retention import validate_snapshot_read
            world = snapshot._owner_ref() if snapshot._owner_ref is not None else None
            if world is None:
                raise _error("This snapshot's world is no longer available for retention checks.")
            validate_snapshot_read(world, snapshot.retention_guard, record.serial, record.kind, property_name)
            return value
    raise _error(f'The snapshot has no "{property_name}" property for {record.name}.')


def exists(snapshot, target):
    try:
        return not _record(snapshot, target).removed
    except EnglishError:
        return False


def has_mark(snapshot, target, mark):
    record = _record(snapshot, target)
    return mark in record.marks
