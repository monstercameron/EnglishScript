from dataclasses import dataclass, field, replace
from enum import Enum

from .lexer import EnglishError


class Missing(Enum):
    VALUE = 'missing'


MISSING = Missing.VALUE
_PATCH_SEAL = object()


@dataclass(frozen=True)
class Change:
    section: str
    owner: object
    key: object
    before: object
    after: object


@dataclass(frozen=True)
class Patch:
    world_id: object
    changes: tuple[Change, ...]
    _registry: tuple = field(default=(), repr=False, compare=False)
    _identities: tuple = field(default=(), repr=False)
    _token: object = field(default=None, repr=False)
    _retention_guard: object = field(default=None, repr=False)
    _history_guard: object = field(default=None, repr=False)
    _history_slots: object = field(default=None, repr=False)
    _seal: object = field(default=None, repr=False, compare=False)


def _conflict(message):
    raise EnglishError(message, stage='run', recoverable=True, problem='patch conflict')


def _changes(section, owner, before, after):
    left, right = dict(before), dict(after)
    for key in sorted(left.keys() | right.keys(), key=str):
        old, new = left.get(key, MISSING), right.get(key, MISSING)
        if old != new:
            yield Change(section, owner, key, old, new)


def _ledger(snapshot):
    from . import _snapshots

    value = dict(snapshot.globals).get('\0obligations', MISSING)
    if value is MISSING:
        return False, frozenset()
    if not isinstance(value, _snapshots.FrozenContainer) or value.kind != 'tuple':
        _conflict('The obligation ledger has an unsupported representation.')
    if any(not isinstance(item, _snapshots.ThingRef) for item in value.items):
        _conflict('The obligation ledger has an unsupported identity.')
    return True, frozenset(item.serial for item in value.items)


def _check_restricted(changes, identities, snapshots):
    from . import _snapshots

    ledgers = tuple(_ledger(snapshot) for snapshot in snapshots)
    active = any(found for found, _ in ledgers)
    registered = frozenset().union(*(serials for _, serials in ledgers))
    history_sets = tuple(getattr(snapshot, 'history_slots', None) for snapshot in snapshots)
    unknown_history = any(slots is None for slots in history_sets)
    history_slots = frozenset().union(*(slots for slots in history_sets if slots is not None))
    for change in changes:
        if change.section in ('globals', 'provenance') and isinstance(change.key, str):
            if change.key.startswith('\0'):
                _conflict('Patches cannot change internal ledgers.')
            if change.key in history_slots:
                _conflict('Patches cannot change recorded history.')
            if (unknown_history and change.section == 'globals'
                    and any(isinstance(value, _snapshots.FrozenContainer) and value.kind in ('list', 'tuple')
                            for value in (change.before, change.after))):
                _conflict('List globals cannot be patched until recorded history slots are registered.')
        if change.section in ('thing', 'field', 'mark', 'removed'):
            identity = identities.get(change.owner)
            kind = identity[0] if identity is not None else ''
            if kind.startswith('\0') or change.owner in registered or active and kind == 'obligation':
                _conflict('Patches cannot change internal or registered obligation entities.')
        if change.section in ('order', 'made') and isinstance(change.key, str):
            if change.key.startswith('\0') or active and change.key == 'obligation':
                _conflict('Patches cannot change internal entity indexes.')
        if change.section == 'named':
            if (isinstance(change.key, str) and change.key.startswith('\0')
                    or change.before in registered or change.after in registered):
                _conflict('Patches cannot change internal entity names.')


def differences(before, after, *, allow_callbacks=False):
    from . import _snapshots

    if (not isinstance(before, _snapshots.WorldSnapshot) or not isinstance(after, _snapshots.WorldSnapshot)
            or before._seal is not _snapshots._SEAL or after._seal is not _snapshots._SEAL):
        _conflict('Patches require trusted world snapshots.')
    if before.world_id != after.world_id or before._token is not after._token:
        _conflict('Snapshots belong to different worlds.')
    if before.retention_guard != after.retention_guard:
        _conflict('A patch cannot span a change to erased data.')
    if before.shapes != after.shapes:
        _conflict('A schema revision changed which properties things have between these two states, so the world '
                  "can't be put back or patched across it. Take the snapshot after the revision is installed.")
    if (getattr(before, 'history_slots', None) != getattr(after, 'history_slots', None)
            or getattr(before, 'history_guard', None) != getattr(after, 'history_guard', None)):
        _conflict('Recorded history changed between these two states, and history is never rewound, so the world '
                  "can't be put back or patched across that change. Take the snapshot after the last change to recorded "
                  "history.")
    if before.forgettable_fields or after.forgettable_fields:
        _conflict('Patches cannot be made from worlds with forgettable fields.')
    if not allow_callbacks and (before.has_callbacks or after.has_callbacks):
        _conflict('Patches cannot yet be made from snapshots with reactive callbacks.')
    for name in ('thing_parts', 'kept_owners', 'kept_order', 'kept_lists', 'beliefs_present', 'beliefs'):
        if getattr(before, name) != getattr(after, name):
            _conflict('These snapshots contain unsupported ownership or belief changes.')
    left = {thing.serial: thing for thing in before.things}
    right = {thing.serial: thing for thing in after.things}
    changes = []
    for serial in sorted(left.keys() | right.keys()):
        old, new = left.get(serial, MISSING), right.get(serial, MISSING)
        if old is MISSING or new is MISSING:
            changes.append(Change('thing', serial, None, old, new))
            continue
        if (old.kind, old.name) != (new.kind, new.name):
            _conflict('A thing identity changed between snapshots.')
        changes.extend(_changes('field', serial, old.fields, new.fields))
        for mark in sorted(set(old.marks) | set(new.marks)):
            was, now = mark in old.marks, mark in new.marks
            if was != now:
                changes.append(Change('mark', serial, mark, was, now))
        if old.removed != new.removed:
            changes.append(Change('removed', serial, None, old.removed, new.removed))
    for section in ('order', 'named', 'made', 'globals', 'provenance'):
        changes.extend(_changes(section, None, getattr(before, section), getattr(after, section)))
    registry = dict(before._entity_refs)
    for serial, thing in after._entity_refs:
        if serial in registry and registry[serial] is not thing:
            _conflict('A thing identity changed between snapshots.')
        registry[serial] = thing
    identities = tuple((serial, (right.get(serial) or left[serial]).kind, (right.get(serial) or left[serial]).name)
                       for serial in sorted(left.keys() | right.keys()))
    _check_restricted(changes, {serial: (kind, name) for serial, kind, name in identities}, (before, after))
    return Patch(before.world_id, tuple(changes), tuple(sorted(registry.items())), identities,
                 before._token, before.retention_guard, getattr(before, 'history_guard', None),
                 getattr(before, 'history_slots', None), _PATCH_SEAL)


def reverse(patch):
    if not isinstance(patch, Patch) or patch._seal is not _PATCH_SEAL:
        _conflict('This is not a trusted patch.')
    return Patch(patch.world_id, tuple(Change(c.section, c.owner, c.key, c.after, c.before)
                                        for c in reversed(patch.changes)), patch._registry,
                 patch._identities, patch._token, patch._retention_guard, patch._history_guard,
                 patch._history_slots, _PATCH_SEAL)


def summary(patch):
    if not isinstance(patch, Patch) or patch._seal is not _PATCH_SEAL:
        _conflict('This is not a trusted patch.')
    counts = {}
    for change in patch.changes:
        counts[change.section] = counts.get(change.section, 0) + 1
    return ', '.join(f'{counts[name]} {name} change' + ('' if counts[name] == 1 else 's')
                     for name in sorted(counts)) or 'No changes.'


def _has_mutable(value):
    from . import _snapshots

    if isinstance(value, _snapshots.FrozenContainer):
        return value.kind in ('list', 'set') or any(_has_mutable(item) for item in value.items)
    if isinstance(value, _snapshots.FrozenMapping):
        return value.kind == 'dict' or any(_has_mutable(key) or _has_mutable(item) for key, item in value.pairs)
    if isinstance(value, (_snapshots.FrozenRecord, _snapshots.FrozenTagged)):
        return any(_has_mutable(item) for _, item in value.fields)
    if isinstance(value, _snapshots.FrozenSnapshot):
        return True
    return False


def _check_immutable_values(snapshot):
    if any(_has_mutable(value) for thing in snapshot.things for _, value in thing.fields):
        _conflict('Patches cannot yet preserve aliases of mutable host values.')
    if any(_has_mutable(value) for _, value in snapshot.globals + snapshot.provenance):
        _conflict('Patches cannot yet preserve aliases of mutable host values.')


@dataclass(frozen=True)
class PreparedOperation:
    target: object
    key: object
    action: str
    change: Change


@dataclass(frozen=True)
class PreparedPatch:
    current: object
    replacement: object
    registry: tuple
    operations: tuple[PreparedOperation, ...]


def changes_overlap(left, right):
    if (left.section, left.owner, left.key) == (right.section, right.owner, right.key):
        return True
    related = {'field', 'mark', 'removed'}
    return ((left.section == 'thing' and right.section in related and left.owner == right.owner)
            or (right.section == 'thing' and left.section in related and right.owner == left.owner))


def patches_overlap(left, right):
    if not isinstance(left, Patch) or not isinstance(right, Patch):
        return False
    return any(changes_overlap(a, b) for a in left.changes for b in right.changes)


def _prepare_apply(world, patch, *, current=None, allow_callbacks=False):
    from . import _retention, _snapshots

    if not isinstance(patch, Patch) or patch._seal is not _PATCH_SEAL:
        _conflict('This is not a trusted patch.')
    if world is None and current is None:
        _conflict('Preparing a patch needs a world or a current trusted snapshot.')
    if not allow_callbacks and world is not None and (world.keepers or world.reactions or world.settlers):
        _conflict('Patches cannot yet be applied while reactive callbacks are active.')
    if current is None:
        current = _snapshots.capture(world)
    if not isinstance(current, _snapshots.WorldSnapshot) or current._seal is not _snapshots._SEAL:
        _conflict('Patch preparation requires a trusted current world snapshot.')
    if not allow_callbacks and current.has_callbacks:
        _conflict('Patches cannot yet be applied while reactive callbacks are active.')
    if world is not None and current._owner_ref is not None and current._owner_ref() is not world:
        _conflict('This snapshot belongs to another world.')
    if current.world_id != patch.world_id or current._token is not patch._token:
        _conflict('This patch belongs to a different world.')
    if current.retention_guard != patch._retention_guard:
        _conflict('This patch predates a change to erased data.')
    if (getattr(current, 'history_slots', None) != patch._history_slots
            or getattr(current, 'history_guard', None) != patch._history_guard):
        _conflict('This patch predates a change to recorded history.')
    _check_immutable_values(current)
    registry = dict(current._entity_refs)
    for serial, thing in patch._registry:
        if serial in registry and registry[serial] is not thing:
            _conflict('A thing identity no longer matches this patch.')
        registry[serial] = thing
    things = {thing.serial: thing for thing in current.things}
    identities = {serial: (kind, name) for serial, kind, name in patch._identities}
    _check_restricted(patch.changes, identities, (current,))
    for change in patch.changes:
        if change.section in ('thing', 'field', 'mark', 'removed'):
            expected = identities.get(change.owner)
            existing = things.get(change.owner)
            original = registry.get(change.owner)
            if (expected is None or original is None or original.serial != change.owner
                    or (original.kind, original.name) != expected
                    or existing is not None and (existing.kind, existing.name) != expected):
                _conflict('A patched thing no longer has its original identity.')
    sections = {name: dict(getattr(current, name)) for name in ('order', 'named', 'made', 'globals', 'provenance')}
    operations = []
    for change in patch.changes:
        if change.section == 'thing':
            actual = things.get(change.owner, MISSING)
        elif change.section in ('field', 'mark', 'removed'):
            thing = things.get(change.owner)
            if thing is None:
                _conflict('A patched thing is no longer available.')
            if change.section == 'field':
                actual = dict(thing.fields).get(change.key, MISSING)
            elif change.section == 'mark':
                actual = change.key in thing.marks
            else:
                actual = thing.removed
        elif change.section in sections:
            if (world is not None and change.section == 'globals' and change.key in world.globals.vars
                    and _snapshots._is_handle(world.globals.vars[change.key])):
                _conflict('A snapshot or patch handle occupies this global binding.')
            actual = sections[change.section].get(change.key, MISSING)
        else:
            _conflict('The patch contains an unsupported change.')
        if actual != change.before:
            _conflict('The world has changed since this patch was made.')
        if change.section == 'thing' and change.before is MISSING:
            restored = registry.get(change.owner)
            expected = change.after
            if (restored is None or restored.serial != expected.serial or restored.kind != expected.kind
                    or restored.name != expected.name):
                _conflict('A removed thing no longer matches the identity captured by the patch.')
        target = registry.get(change.owner) if change.section in ('thing', 'field', 'mark', 'removed') else world
        if target is None:
            _conflict('A patched thing identity is unavailable.')
        action = ('create' if change.before is MISSING else 'remove' if change.after is MISSING else 'set')
        if change.section == 'removed':
            action = 'remove' if change.after else 'create'
        if world is not None and change.section == 'field':
            _retention.assert_writable(world, target, change.key, None if change.after is MISSING else change.after)
        elif world is not None and change.section == 'thing' and change.after is not MISSING:
            for name, value in change.after.fields:
                _retention.assert_writable(world, target, name, value)
        operations.append(PreparedOperation(target, (change.section, change.key), action, change))
        if change.section == 'thing':
            if change.after is MISSING:
                del things[change.owner]
            else:
                things[change.owner] = change.after
        elif change.section in ('field', 'mark', 'removed'):
            thing = things[change.owner]
            if change.section == 'field':
                values = dict(thing.fields)
                if change.after is MISSING:
                    values.pop(change.key, None)
                else:
                    values[change.key] = change.after
                things[change.owner] = replace(thing, fields=tuple(sorted(values.items())))
            elif change.section == 'mark':
                marks = set(thing.marks)
                if change.after:
                    marks.add(change.key)
                else:
                    marks.discard(change.key)
                things[change.owner] = replace(thing, marks=frozenset(marks))
            else:
                things[change.owner] = replace(thing, removed=change.after)
        else:
            values = sections[change.section]
            if change.after is MISSING:
                values.pop(change.key, None)
            else:
                values[change.key] = change.after
    replacement = replace(current, things=tuple(things[key] for key in sorted(things)),
                          _entity_refs=tuple((key, registry[key]) for key in sorted(things)),
                          **{name: tuple(sorted(values.items())) for name, values in sections.items()})
    _check_immutable_values(replacement)
    return PreparedPatch(current, replacement, tuple(sorted(registry.items())), tuple(operations))


def _validate_replacement(world, replacement, registry, *, keep_applied, allow_callbacks=False):
    from . import _snapshots

    restore, _ = world._snapshot(world.globals, extra_things=tuple(registry.values()))
    original_beliefs = world.beliefs if hasattr(world, 'beliefs') else MISSING
    saved_beliefs = dict(original_beliefs) if original_beliefs is not MISSING else None
    failed = False
    try:
        _snapshots.restore(world, replacement, authorize=lambda _: True, allow_callbacks=allow_callbacks)
        if original_beliefs is MISSING:
            if hasattr(world, 'beliefs'):
                delattr(world, 'beliefs')
        else:
            world.beliefs = original_beliefs
        for group in world.things.values():
            for thing in group:
                if not thing.removed:
                    for rule in world.rules_for(thing.kind):
                        if not rule.fn(world, thing):
                            _conflict('Applying the patch would break a world rule.')
        if world.formal_assumptions:
            world.check_formal_assumptions(None)
        if original_beliefs is not MISSING and (world.beliefs is not original_beliefs or world.beliefs != saved_beliefs):
            _conflict('World rules changed the belief ledger during patch validation.')
    except BaseException:
        failed = True
        raise
    finally:
        if failed or not keep_applied:
            restore()
            if original_beliefs is MISSING:
                if hasattr(world, 'beliefs'):
                    delattr(world, 'beliefs')
            else:
                original_beliefs.clear()
                original_beliefs.update(saved_beliefs)
                world.beliefs = original_beliefs


def apply(world, patch, *, authorize=None, allow_callbacks=False):
    from . import _snapshots

    prepared = _prepare_apply(world, patch, allow_callbacks=allow_callbacks)
    if authorize is None:
        _conflict('Applying a patch requires explicit authorization for each change.')
    if not patch.changes:
        return
    for operation in prepared.operations:
        if authorize(world, operation.target, operation.key, operation.action, operation.change) is not True:
            _conflict('A patch change is not authorized.')
    if _snapshots.capture(world) != prepared.current:
        _conflict('The world changed during patch authorization.')
    _validate_replacement(world, prepared.replacement, dict(prepared.registry),
                          keep_applied=True, allow_callbacks=allow_callbacks)


def apply_to_snapshot(world, snapshot, patch, *, authorize=None, allow_callbacks=False):
    prepared = _prepare_apply(world, patch, current=snapshot, allow_callbacks=allow_callbacks)
    if authorize is None:
        _conflict('Applying a patch requires explicit authorization for each change.')
    if not patch.changes:
        return snapshot
    for operation in prepared.operations:
        if authorize(world, operation.target, operation.key, operation.action, operation.change) is not True:
            _conflict('A patch change is not authorized.')
    _validate_replacement(world, prepared.replacement, dict(prepared.registry),
                          keep_applied=False, allow_callbacks=allow_callbacks)
    return prepared.replacement
