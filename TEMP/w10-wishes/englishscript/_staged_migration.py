from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from threading import Lock
import weakref

from ._migrations import Dataset, Field, MigrationError, Upgrade, migrate_program, parse_upgrade
from .compiler import Program
from .runtime import RecordValue, Thing, World


_SEAL = object()
_ISSUED = weakref.WeakSet()
_CONSUMED = weakref.WeakSet()
_IN_FLIGHT = weakref.WeakSet()
_PROPOSAL_LOCK = Lock()
_SCALAR_KINDS = {"text", "number", "yes or no", "text, if any", "number, if any", "yes or no, if any"}
_ENVELOPE_KIND = "EnglishScript staged migration data"


class StagedMigrationError(MigrationError):
    pass


def make_record_set(entity, version, schema_pin, records):
    if (type(entity) is not str or type(version) is not str or type(schema_pin) is not str
            or type(records) is not tuple or any(type(record) is not RecordValue for record in records)):
        _fail("A record set needs text version metadata and a tuple of immutable records.")
    return RecordValue(_ENVELOPE_KIND, (("entity", entity), ("version", version),
                                        ("schema pin", schema_pin), ("records", records)))


def _record_set(value):
    if type(value) is not RecordValue or value.kind != _ENVELOPE_KIND:
        _fail("The selected global must hold a typed, versioned record set.")
    fields = ("entity", "version", "schema pin", "records")
    if (tuple(name for name, _ in value.fields) != fields or type(value._map) is not dict
            or len(value._map) != len(fields) or any(value._map.get(name) is not item for name, item in value.fields)):
        _fail("The selected record set has malformed version metadata.")
    entity, version, pin, records = (value.field(name) for name in fields)
    if (type(entity) is not str or type(version) is not str or type(pin) is not str
            or type(records) is not tuple or any(type(record) is not RecordValue for record in records)):
        _fail("The selected record set has malformed version metadata or record values.")
    return entity, version, pin, records


@dataclass(frozen=True, eq=False)
class StagedMigration:
    world_id: int
    world_ref: object
    program: object
    slot: str
    dataset_entity: str
    dataset_version: str
    dataset_pin: str
    to_version: str
    target_pin: str
    source_rows: tuple[tuple[tuple[str, object], ...], ...]
    target_rows: tuple[tuple[tuple[str, object], ...], ...]
    record_kinds: tuple[str, ...]
    source_container: object
    source_records: tuple[RecordValue, ...]
    base_snapshot: object
    upgrade: object
    seal: object

    @property
    def consumed(self):
        with _PROPOSAL_LOCK:
            return self in _CONSUMED


def _fail(message):
    raise StagedMigrationError(message)


def _allowed_world(world):
    if type(world) is not World:
        _fail("A staged migration needs a live EnglishScript world.")
    if world.busy:
        _fail("A staged migration cannot run while the world is carrying out a turn.")
    if (world.ended or world.hold is not None or world.strands is not None or world.actor_stack or world.model_tainted
            or world.pending_swaps or world.keepers or world.reactions or world.settlers or world.reacting
            or world.rules and any(world.rules.values()) or world.unique_rules or world.on_step):
        _fail("This world has active callbacks, rules, authority, or pending changes that the migration cannot review.")
    if world.libraries:
        _fail("A world with library state cannot use staged migration because library effects are outside its proof.")
    if world.globals.parent is not None or type(world.globals.vars) is not dict:
        _fail("A staged migration needs the world's plain top-level value table.")


def _scalar(value):
    return value is None or type(value) in (bool, int, float, str, Fraction) and (
        type(value) is not float or math.isfinite(value))


def _field_value(value, kind):
    if kind.endswith(", if any"):
        return value is None or _field_value(value, kind.removesuffix(", if any"))
    if kind == "text":
        return type(value) is str
    if kind == "number":
        return type(value) in (int, float, Fraction) and (type(value) is not float or math.isfinite(value))
    return type(value) is bool


def _migration(program, dataset, to_version):
    if type(program) is not Program:
        _fail("A staged migration needs a compiled EnglishScript program.")
    if type(dataset) is not Dataset or (type(dataset.records) not in (tuple, list)):
        _fail("A staged migration needs a typed Dataset with a sequence of records.")
    if (type(dataset.entity) is not str or type(dataset.version) is not str
            or type(dataset.schema_pin) is not str):
        _fail("The migration data needs text entity, version, and schema pin values.")
    if to_version is not None and type(to_version) is not str:
        _fail("The requested destination version must be text.")
    migrations = getattr(getattr(program, "compiler", None), "migrations_by_unit", None)
    if type(migrations) is not dict or any(type(upgrades) is not tuple for upgrades in migrations.values()):
        _fail("The compiled program has no migration declarations.")
    matches = [upgrade for upgrades in migrations.values() for upgrade in upgrades
               if isinstance(upgrade, Upgrade) and upgrade.entity == dataset.entity.casefold()
               and upgrade.from_version == dataset.version
               and (to_version is None or upgrade.to_version == to_version)]
    if len(matches) != 1:
        _fail("The compiled program needs exactly one matching migration for this source version.")
    upgrade = matches[0]
    if (not isinstance(upgrade, Upgrade) or type(upgrade.old_fields) is not tuple
            or type(upgrade.new_fields) is not tuple or type(upgrade.proof) is not tuple
            or any(type(item) is not tuple or len(item) != 2 or item[1] != "holds" for item in upgrade.proof)
            or not upgrade.proof):
        _fail("Only proved scalar migrations are supported by this staged transaction.")
    if (any(type(field) is not Field or type(field.name) is not str or type(field.kind) is not str
            for field in (*upgrade.old_fields, *upgrade.new_fields))
            or type(upgrade.mappings) is not tuple
            or any(type(pair) is not tuple or len(pair) != 2
                   or any(type(name) is not str for name in pair) for pair in upgrade.mappings)):
        _fail("The compiled migration does not contain a trusted typed field mapping.")
    sources = tuple(source for source, _ in upgrade.mappings)
    targets = tuple(target for _, target in upgrade.mappings)
    if (len(set(sources)) != len(sources) or len(set(targets)) != len(targets)
            or set(sources) != {field.name for field in upgrade.old_fields}
            or set(targets) != {field.name for field in upgrade.new_fields}):
        _fail("The compiled migration does not preserve every declared field exactly once.")
    if any(source_kind not in _SCALAR_KINDS or target_kind not in _SCALAR_KINDS
           for source_kind, target_kind in _mapping_kinds(upgrade)):
        _fail("Only proved scalar migrations are supported by this staged transaction.")
    old = " and ".join(f'{field.name} ({field.kind})' for field in upgrade.old_fields)
    new = " and ".join(f'{field.name} ({field.kind})' for field in upgrade.new_fields)
    block = [f'Upgrade {upgrade.entity} from version {upgrade.from_version} to version {upgrade.to_version} pinned "{upgrade.old_pin}":',
             f'  Previously, a {upgrade.entity} had {old}.',
             f'  Now, a {upgrade.entity} has {new}.']
    block.extend(f'  Copy the previous "{source}" to the migrated "{target}".'
                 for source, target in upgrade.mappings)
    block.extend(f'  By the end, the migrated "{target}" is the previous "{source}".'
                 for source, target in upgrade.mappings)
    try:
        checked = parse_upgrade("\n".join(block))
    except MigrationError:
        _fail("The compiled migration cannot be re-proved from its typed declaration.")
    if checked != upgrade:
        _fail("The compiled migration's proof does not match its typed declaration.")
    return upgrade


def _mapping_kinds(upgrade):
    old = {field.name: field.kind for field in upgrade.old_fields}
    new = {field.name: field.kind for field in upgrade.new_fields}
    return tuple((old[source], new[target]) for source, target in upgrade.mappings)


def _rows_from_records(records, fields):
    expected = tuple(field.name for field in fields)
    rows = []
    for index, record in enumerate(records):
        if type(record) is not RecordValue or tuple(name for name, _ in record.fields) != expected:
            _fail(f"Record {index + 1} does not match the declared field order and identity.")
        if (type(record._map) is not dict or set(record._map) != set(expected)
                or any(type(record._map[name]) is not type(value) or record._map[name] != value
                       for name, value in record.fields)):
            _fail(f"Record {index + 1} has an inconsistent field index.")
        row = tuple(record.fields)
        if any(not _scalar(value) or not _field_value(value, field.kind)
               for (name, value), field in zip(row, fields)):
            _fail(f"Record {index + 1} contains a mutable, unsafe, or wrongly typed value.")
        rows.append(row)
    return tuple(rows)


def _scan(value, target_ids, active, visited):
    if id(value) in target_ids:
        _fail("A target record is aliased outside the selected world slot.")
    if _scalar(value) or value is None:
        return
    identity = id(value)
    if identity in active:
        _fail("A world value contains a cycle that cannot be reviewed safely.")
    if identity in visited:
        return
    visited.add(identity)
    active.add(identity)
    if type(value) in (tuple, frozenset, list, set):
        for item in value:
            _scan(item, target_ids, active, visited)
    elif type(value) is dict:
        for key, item in value.items():
            _scan(key, target_ids, active, visited)
            _scan(item, target_ids, active, visited)
    elif type(value) is RecordValue:
        _scan(value.fields, target_ids, active, visited)
        _scan(value._map, target_ids, active, visited)
    elif type(value) is Thing:
        _scan(value.fields, target_ids, active, visited)
    else:
        _fail("A world value has an unsupported object whose dependencies cannot be ruled out.")
    active.remove(identity)


def _check_aliases(world, slot, source_records):
    envelope = world.globals.vars[slot]
    record_ids = {id(record) for record in source_records}
    if len(record_ids) != len(source_records):
        _fail("The selected records contain an aliased record identity.")
    target_ids = {id(envelope), *record_ids}
    target_ids.update(id(value) for record in source_records for value in (record.fields, record._map))
    target_ids.update((id(envelope.fields), id(envelope._map)))
    for name, value in world.globals.vars.items():
        if name != slot:
            _scan(value, target_ids, set(), set())
    _scan(world.globals.provenance, target_ids, set(), set())
    seen = set()
    for things in world.things.values():
        for thing in things:
            if id(thing) not in seen:
                seen.add(id(thing))
                _scan(thing.fields, target_ids, set(), set())


def _dataset_rows(dataset, fields):
    if not isinstance(dataset, Dataset) or type(dataset.records) not in (tuple, list):
        _fail("A staged migration needs a Dataset from the verified migration interface.")
    if any(type(row) is not dict for row in dataset.records):
        _fail("Migration input records must be plain data mappings.")
    expected = {field.name for field in fields}
    rows = []
    for index, row in enumerate(dataset.records):
        if (any(type(key) is not str for key in row) or set(row) != expected
                or any(not _scalar(row[field.name]) or not _field_value(row[field.name], field.kind)
                       for field in fields)):
            _fail(f"Dataset row {index + 1} has an unexpected field or a mutable value.")
        rows.append(tuple((field.name, row[field.name]) for field in fields))
    return tuple(rows)


def _rows_equal(left, right):
    return (len(left) == len(right)
            and all(len(a) == len(b)
                    and all(name_a == name_b and type(value_a) is type(value_b) and value_a == value_b
                            for (name_a, value_a), (name_b, value_b) in zip(a, b))
                    for a, b in zip(left, right)))


def _target_rows(program, dataset, to_version, upgrade):
    result = migrate_program(program, dataset, to_version)
    fields = tuple(field.name for field in upgrade.new_fields)
    rows = tuple(tuple((name, record[name]) for name in fields) for record in result.records)
    if len(rows) != len(dataset.records):
        _fail("The migration did not preserve the record count.")
    for old_row, new_row in zip(dataset.records, rows):
        old = dict(old_row)
        new = dict(new_row)
        if len(old) != len(upgrade.old_fields) or len(new) != len(upgrade.new_fields):
            _fail("The migration would omit a declared field.")
        for source, target in upgrade.mappings:
            old_kind = next(field.kind for field in upgrade.old_fields if field.name == source)
            new_kind = next(field.kind for field in upgrade.new_fields if field.name == target)
            if old_kind != new_kind or type(new[target]) is not type(old[source]) or new[target] != old[source]:
                _fail("The staged subset cannot prove identity for this transformation.")
    return result, rows


def stage_migration(program, world, slot, dataset, to_version=None):
    _allowed_world(world)
    if (type(slot) is not str or not slot or slot.startswith("\0") or slot not in world.globals.vars
            or slot in getattr(world, "history_slots", ())):
        _fail("The selected value must be a present, ordinary global slot.")
    upgrade = _migration(program, dataset, to_version)
    if dataset.entity.casefold() != upgrade.entity or dataset.version != upgrade.from_version:
        _fail("The supplied data does not match the migration's source version.")
    container = world.globals.vars[slot]
    entity, version, pin, records = _record_set(container)
    if (entity.casefold(), version, pin) != (dataset.entity.casefold(), dataset.version, dataset.schema_pin):
        _fail("The dataset metadata does not match the versioned record set in the world.")
    if any(record.kind.casefold() != dataset.entity.casefold() for record in records):
        _fail("Every selected record must have the migrated entity identity.")
    source_rows = _rows_from_records(records, upgrade.old_fields)
    supplied_rows = _dataset_rows(dataset, upgrade.old_fields)
    if not _rows_equal(source_rows, supplied_rows):
        _fail("The supplied dataset is not the exact data currently stored in the selected world slot.")
    _check_aliases(world, slot, records)
    from . import _snapshots
    try:
        base_snapshot = _snapshots.capture(world)
    except Exception as error:
        raise StagedMigrationError(f"The world cannot be snapshotted safely: {error}") from None
    result, target_rows = _target_rows(program, dataset, to_version, upgrade)
    kinds = tuple(record.kind for record in records)
    proposal = StagedMigration(id(world), weakref.ref(world), program, slot, dataset.entity, dataset.version,
                               dataset.schema_pin, result.version, result.schema_pin, source_rows, target_rows,
                               kinds, container, records, base_snapshot, upgrade, _SEAL)
    with _PROPOSAL_LOCK:
        _ISSUED.add(proposal)
    return proposal


def _check_commit(world, proposal, replacement):
    if (not world.busy or world.keepers or world.reactions or world.settlers or world.unique_rules
            or world.rules and any(world.rules.values()) or world.libraries):
        _fail("The world gained an effect or rule during the staged change.")
    if world.globals.vars.get(proposal.slot) is not replacement:
        _fail("The migrated value was not installed as one change.")
    entity, version, pin, records = _record_set(replacement)
    if (entity.casefold(), version, pin) != (proposal.dataset_entity.casefold(), proposal.to_version, proposal.target_pin):
        _fail("The installed schema metadata does not match the staged migration result.")
    current_rows = _rows_from_records(records, proposal.upgrade.new_fields)
    if (tuple(record.kind for record in records) != proposal.record_kinds
            or not _rows_equal(current_rows, proposal.target_rows)):
        _fail("The installed records do not match the proved migration result.")
    from . import _snapshots
    _snapshots.capture(world)


def _activate_migration(proposal):
    if type(proposal) is not StagedMigration or proposal.seal is not _SEAL or proposal not in _ISSUED:
        _fail("This migration proposal is unknown or has already been used.")
    world = proposal.world_ref()
    if world is None or id(world) != proposal.world_id:
        _fail("The world that owns this migration proposal no longer exists.")
    _allowed_world(world)
    world.busy = True
    try:
        from . import _snapshots
        try:
            current_snapshot = _snapshots.capture(world)
        except Exception as error:
            raise StagedMigrationError(f"The world can no longer be checked against the proposal: {error}") from None
        if current_snapshot != proposal.base_snapshot or world.globals.vars.get(proposal.slot) is not proposal.source_container:
            _fail("The world changed after this migration was staged; make a new proposal.")
        dataset = Dataset(proposal.dataset_entity, proposal.dataset_version, proposal.dataset_pin,
                          tuple(dict(row) for row in proposal.source_rows))
        upgrade = _migration(proposal.program, dataset, proposal.to_version)
        if upgrade is not proposal.upgrade:
            _fail("The compiled migration changed after this proposal was staged.")
        _, _, _, live_records = _record_set(proposal.source_container)
        if live_records is not proposal.source_records:
            _fail("The source records changed after staging.")
        _check_aliases(world, proposal.slot, live_records)
        current_rows = _rows_from_records(proposal.source_records, upgrade.old_fields)
        if not _rows_equal(current_rows, proposal.source_rows):
            _fail("The source records changed after staging.")
        if tuple(record.kind for record in proposal.source_records) != proposal.record_kinds:
            _fail("The source record identities no longer match the staged proposal.")
        result, target_rows = _target_rows(proposal.program, dataset, proposal.to_version, upgrade)
        if not _rows_equal(target_rows, proposal.target_rows):
            _fail("The staged result no longer matches its checked migration.")
        replacement_records = tuple(RecordValue(kind, row) for kind, row in zip(proposal.record_kinds, target_rows))
        replacement = make_record_set(proposal.dataset_entity, proposal.to_version, result.schema_pin, replacement_records)
        rollback = world.snapshot(world.globals)
        try:
            world.globals.vars[proposal.slot] = replacement
            _check_commit(world, proposal, replacement)
        except BaseException:
            rollback()
            raise
        return replacement
    finally:
        world.busy = False


def activate_migration(proposal):
    if type(proposal) is not StagedMigration or proposal.seal is not _SEAL:
        _fail("This migration proposal is unknown or has already been used.")
    with _PROPOSAL_LOCK:
        if proposal not in _ISSUED or proposal in _CONSUMED or proposal in _IN_FLIGHT:
            _fail("This migration proposal is unknown or has already been used.")
        _IN_FLIGHT.add(proposal)
    try:
        result = _activate_migration(proposal)
        with _PROPOSAL_LOCK:
            _CONSUMED.add(proposal)
        return result
    finally:
        with _PROPOSAL_LOCK:
            _IN_FLIGHT.discard(proposal)
