from dataclasses import dataclass


@dataclass(frozen=True)
class PatchAtom:
    section: str
    owner: object
    key: object
    before: object
    after: object


@dataclass(frozen=True)
class SSnapshotCapture:
    slot: object
    world_id: object
    line: object


@dataclass(frozen=True)
class SSnapshotRead:
    slot: object
    atom: PatchAtom
    line: object


@dataclass(frozen=True)
class SPatchValue:
    slot: object
    patch_id: object
    source_world_id: object
    changes: object
    immutable: bool
    line: object = None
    before_snapshot_slot: object = None
    before_snapshot_id: object = None


@dataclass(frozen=True)
class SPatchApply:
    patch_id: object
    world_id: object
    changes: object
    inverse: bool
    conflict_checked: bool
    atomic: bool
    authority_key: object
    failure_kind: str
    line: object = None


@dataclass(frozen=True)
class SSnapshotRestore:
    slot: object
    world_id: object
    authority_key: object
    line: object


@dataclass(frozen=True)
class SPatchWorldSame:
    world_id: object
    snapshot_slot: object
    line: object = None


@dataclass(frozen=True)
class PatchRoundTrip:
    patch_id: object
    world_id: object
    snapshot_slot: object
    snapshot_id: object
    authority_key: object


@dataclass(frozen=True)
class PendingPatchApply:
    value: SPatchValue
    forward: SPatchApply
    snapshot_slot: object
    snapshot_id: object


def begin_patch_apply(value, forward, current_snapshot_slot):
    if not isinstance(value, SPatchValue) or not isinstance(forward, SPatchApply):
        return None
    if not value.immutable or value.patch_id is None or value.source_world_id is None:
        return None
    if value.before_snapshot_slot is None or value.before_snapshot_id is None:
        return None
    if isinstance(current_snapshot_slot, tuple) and len(current_snapshot_slot) == 3:
        if current_snapshot_slot[2] != forward.authority_key:
            return None
        current_snapshot_slot = current_snapshot_slot[:2]
    if not isinstance(current_snapshot_slot, tuple) or len(current_snapshot_slot) != 2:
        return None
    target_slot, target_id = current_snapshot_slot
    if target_slot is None or target_id is None:
        return None
    same_origin = (target_slot == value.before_snapshot_slot and target_id == value.before_snapshot_id)
    distinct_target = (target_slot != value.before_snapshot_slot and target_id != value.before_snapshot_id)
    if not same_origin and not distinct_target:
        return None
    if forward.inverse or not forward.conflict_checked or not forward.atomic:
        return None
    if forward.failure_kind != "patch conflict" or forward.patch_id != value.patch_id:
        return None
    if forward.world_id != value.source_world_id or forward.authority_key is None:
        return None
    if not _supported_changes(value.changes) or forward.changes != value.changes:
        return None
    return PendingPatchApply(value, forward, target_slot, target_id)


def finish_patch_inverse(pending, inverse):
    if not isinstance(pending, PendingPatchApply) or not isinstance(inverse, SPatchApply):
        return None
    value, forward = pending.value, pending.forward
    if not inverse.inverse or not inverse.conflict_checked or not inverse.atomic:
        return None
    if inverse.failure_kind != "patch conflict" or inverse.patch_id != value.patch_id:
        return None
    if inverse.world_id != value.source_world_id or inverse.authority_key != forward.authority_key:
        return None
    if inverse.changes != value.changes:
        return None
    return PatchRoundTrip(value.patch_id, value.source_world_id, pending.snapshot_slot,
                          pending.snapshot_id, forward.authority_key)


def _supported_changes(changes):
    if changes is None:
        return True
    if not isinstance(changes, tuple):
        return False
    seen = set()
    for atom in changes:
        if not isinstance(atom, PatchAtom):
            return False
        try:
            key = (atom.section, atom.owner, atom.key)
            hash(key)
        except (TypeError, ValueError):
            return False
        if key in seen or atom.before == atom.after:
            return False
        seen.add(key)
    return True


def round_trip_witness(value, forward, inverse, current_snapshot_slot):
    pending = begin_patch_apply(value, forward, current_snapshot_slot)
    return finish_patch_inverse(pending, inverse)
