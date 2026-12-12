from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Mapping

from ..runtime import Thing, World

_WORLD_ATTRIBUTES = frozenset(vars(World(testing=True)))


class WorldStorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class KindColumns:
    table_id: int
    values: Mapping[str, int]
    adjectives: Mapping[str, int]
    unprotected_fields: frozenset[str] = frozenset()


class NativeWorldStorage:
    def __init__(self, library, kinds: Mapping[str, KindColumns]):
        self._library = library
        self._kinds = dict(kinds)
        self._entities: dict[int, tuple[object, str, int]] = {}
        self._source_world = None
        self._baseline = None
        self._world = library.es_world_create()
        if not self._world:
            raise WorldStorageError("The native world could not be created.")
        self._bind()
        try:
            table_ids = set()
            for kind, columns in self._kinds.items():
                if not isinstance(columns.table_id, int) or not 1 <= columns.table_id <= 65535:
                    raise WorldStorageError(f"Kind {kind!r} has an invalid native table id.")
                if columns.table_id in table_ids:
                    raise WorldStorageError(f"Kind {kind!r} shares a native table id.")
                table_ids.add(columns.table_id)
                if not columns.values:
                    raise WorldStorageError(f"Kind {kind!r} needs at least one numeric column.")
                if not set(columns.values).issubset(columns.unprotected_fields):
                    raise WorldStorageError(f"Kind {kind!r} must explicitly mark every mapped field unprotected.")
                if len(set(columns.values.values())) != len(columns.values):
                    raise WorldStorageError(f"Kind {kind!r} maps two fields to one column.")
                if any(not isinstance(i, int) or i < 0 for i in columns.values.values()):
                    raise WorldStorageError(f"Kind {kind!r} has an invalid value column id.")
                if set(columns.values.values()) != set(range(len(columns.values))):
                    raise WorldStorageError(f"Kind {kind!r} value column ids must be dense from zero.")
                if any(not isinstance(i, int) or i < 0 for i in columns.adjectives.values()):
                    raise WorldStorageError(f"Kind {kind!r} has an invalid adjective id.")
                if len(set(columns.adjectives.values())) != len(columns.adjectives):
                    raise WorldStorageError(f"Kind {kind!r} maps two adjectives to one bit.")
                if not library.es_world_define_table(self._world, columns.table_id, len(columns.values)):
                    raise WorldStorageError(f"The native table for {kind!r} could not be defined.")
                for adjective_id in columns.adjectives.values():
                    if not library.es_world_define_adjective(self._world, columns.table_id, adjective_id):
                        raise WorldStorageError(f"An adjective for {kind!r} could not be defined.")
        except Exception:
            library.es_world_destroy(self._world)
            self._world = None
            raise

    def _bind(self):
        lib = self._library
        ptr = ctypes.c_void_p
        i64 = ctypes.c_int64
        u64 = ctypes.c_uint64
        boolean = ctypes.c_bool
        lib.es_world_destroy.argtypes = [ptr]
        lib.es_world_destroy.restype = None
        lib.es_world_define_table.argtypes = [ptr, i64, i64]
        lib.es_world_define_table.restype = boolean
        lib.es_world_define_adjective.argtypes = [ptr, i64, i64]
        lib.es_world_define_adjective.restype = boolean
        lib.es_world_create_thing.argtypes = [ptr, i64, ctypes.POINTER(i64)]
        lib.es_world_create_thing.restype = boolean
        lib.es_world_remove_thing.argtypes = [ptr, i64]
        lib.es_world_remove_thing.restype = boolean
        lib.es_world_has_thing.argtypes = [ptr, i64, ctypes.POINTER(boolean)]
        lib.es_world_has_thing.restype = boolean
        lib.es_world_get_u64.argtypes = [ptr, i64, i64, ctypes.POINTER(u64)]
        lib.es_world_get_u64.restype = boolean
        lib.es_world_set_u64.argtypes = [ptr, i64, i64, u64]
        lib.es_world_set_u64.restype = boolean
        lib.es_world_has_adjective.argtypes = [ptr, i64, i64, ctypes.POINTER(boolean)]
        lib.es_world_has_adjective.restype = boolean
        lib.es_world_set_adjective.argtypes = [ptr, i64, i64, boolean]
        lib.es_world_set_adjective.restype = boolean
        lib.es_world_begin.argtypes = [ptr, ctypes.POINTER(i64)]
        lib.es_world_begin.restype = boolean
        lib.es_world_commit.argtypes = [ptr, i64]
        lib.es_world_commit.restype = boolean
        lib.es_world_rollback.argtypes = [ptr, i64]
        lib.es_world_rollback.restype = boolean

    @property
    def handle_count(self):
        return len(self._entities)

    @property
    def native_world(self):
        if not self._world:
            raise WorldStorageError("The native world is closed.")
        return self._world

    def handle_for(self, thing):
        entry = self._entities.get(id(thing))
        if entry is None or entry[0] is not thing:
            raise WorldStorageError(f"{getattr(thing, 'name', 'Thing')!r} has not been transferred.")
        exists = ctypes.c_bool()
        if not self._library.es_world_has_thing(self._world, entry[2], ctypes.byref(exists)) or not exists.value:
            raise WorldStorageError(f"Native identity for {thing.name!r} is no longer live.")
        return entry[2]

    def close(self):
        if self._world:
            self._library.es_world_destroy(self._world)
            self._world = None
        self._entities.clear()

    def __enter__(self):
        if not self._world:
            raise WorldStorageError("The native world is closed.")
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    @staticmethod
    def _unsigned(value, kind, field):
        if isinstance(value, bool):
            value = int(value)
        if not isinstance(value, int) or value < 0 or value > (1 << 64) - 1:
            raise WorldStorageError(f"{kind}.{field} must be an integer from 0 through 2^64-1.")
        return value

    def _check_world_scope(self, world):
        if type(world) is not World:
            raise WorldStorageError("Native transfer accepts only an unextended EnglishScript World.")
        if frozenset(vars(world)) != _WORLD_ATTRIBUTES:
            raise WorldStorageError("Native transfer refuses a World with added or missing runtime metadata.")
        if world.project is not None:
            raise WorldStorageError("Native transfer cannot bypass project permissions or protected-field metadata.")
        if type(world.things) is not dict or type(world.named) is not dict:
            raise WorldStorageError("Native transfer requires the standard World population and name indexes.")
        stateful = (
            "libraries", "reactions", "settlers", "keepers", "rules", "unique_rules", "unique_index",
            "indexes", "thing_parts", "component_slots", "kept_owners", "kept_order", "kept_lists",
            "strands", "handler_stacks", "actor_stack", "authorizations", "provenance_log", "beliefs",
            "pending_swaps", "revisions", "formal_assumptions", "answers", "given", "tool_traces",
        )
        providers = (world.model, world.judge, world.judges, world.web)
        if any(getattr(world, name, None) for name in stateful) or any(providers) or world.model_tainted:
            raise WorldStorageError("Native transfer is limited to a plain world without rules, authority, or provenance state.")
        if self._source_world is not None and world is not self._source_world:
            raise WorldStorageError("Native transfer is bound to the exact World instance first pushed.")

    def _capture_baseline(self, world):
        entities = {}
        for key, (thing, kind, _) in self._entities.items():
            entities[key] = (thing, kind, thing.name, thing.serial, dict(thing.fields), frozenset(thing.marks), thing.removed)
        populations = {kind: tuple(world.things.get(kind, ())) for kind in self._kinds}
        self._baseline = (entities, populations, dict(world.named))

    def _check_baseline(self, world):
        if self._baseline is None:
            raise WorldStorageError("No successful transfer exists to pull.")
        entities, populations, named = self._baseline
        if dict(world.named) != named:
            raise WorldStorageError("The World name index changed after transfer.")
        if any(tuple(world.things.get(kind, ())) != population for kind, population in populations.items()):
            raise WorldStorageError("A World population changed after transfer.")
        for key, (thing, kind, name, serial, fields, marks, removed) in entities.items():
            if key not in self._entities or self._entities[key][0] is not thing:
                raise WorldStorageError("Native entity identity changed after transfer.")
            if (type(thing.fields) is not dict or type(thing.marks) is not set or thing.kind != kind or
                    thing.name != name or thing.serial != serial or thing.fields != fields or
                    thing.marks != marks or thing.removed != removed):
                raise WorldStorageError(f"{thing.name!r} changed in Python after transfer; pull was refused.")

    def _checked_rows(self, source_world):
        self._check_world_scope(source_world)
        rows = []
        seen = set()
        for kind, columns in self._kinds.items():
            population = source_world.things.get(kind, ())
            if type(population) is not list:
                raise WorldStorageError(f"The {kind!r} population is not a standard list.")
            for thing in population:
                if type(thing) is not Thing or type(thing.fields) is not dict or type(thing.marks) is not set:
                    raise WorldStorageError("Native transfer accepts only plain Things with dict fields and set adjectives.")
                marker = id(thing)
                if marker in seen:
                    raise WorldStorageError("One thing appears more than once in the world population.")
                seen.add(marker)
                if thing.removed:
                    continue
                if any(type(value) not in (str, int, bool, float, bytes, type(None)) for value in thing.fields.values()):
                    raise WorldStorageError(f"{thing.name!r} has a structured field that native transfer cannot safely merge.")
                values = []
                for field, column_id in columns.values.items():
                    if field not in thing.fields:
                        raise WorldStorageError(f"{kind}.{field} is missing from {thing.name!r}.")
                    values.append((column_id, self._unsigned(thing.fields[field], kind, field)))
                rows.append((thing, columns, values, set(thing.marks)))
        return rows, seen

    def push(self, source_world):
        if not self._world:
            raise WorldStorageError("The native world is closed.")
        rows, seen = self._checked_rows(source_world)
        stale = [key for key in self._entities if key not in seen]
        stale.extend(key for key, (thing, _, _) in self._entities.items() if thing.removed and key not in stale)
        transaction = ctypes.c_int64()
        lib = self._library
        if not lib.es_world_begin(self._world, ctypes.byref(transaction)):
            raise WorldStorageError("A native world transaction could not begin.")
        pending = {}
        try:
            for key in stale:
                thing, _, handle = self._entities[key]
                exists = ctypes.c_bool()
                if not lib.es_world_has_thing(self._world, handle, ctypes.byref(exists)):
                    raise WorldStorageError(f"Native identity for {thing.name!r} is invalid.")
                if exists.value and not lib.es_world_remove_thing(self._world, handle):
                    raise WorldStorageError(f"Native identity for {thing.name!r} could not be removed.")
            for thing, columns, values, marks in rows:
                key = id(thing)
                known = self._entities.get(key)
                if known is not None and known[0] is not thing:
                    raise WorldStorageError("A Python object identity was reused while its native handle remains live.")
                if known is not None and known[1] != thing.kind:
                    raise WorldStorageError(f"{thing.name!r} changed kind after transfer.")
                if known is None:
                    handle = ctypes.c_int64()
                    if not lib.es_world_create_thing(self._world, columns.table_id, ctypes.byref(handle)):
                        raise WorldStorageError(f"Native storage could not create {thing.name!r}.")
                    pending[key] = (thing, thing.kind, handle.value)
                else:
                    handle = ctypes.c_int64(known[2])
                    exists = ctypes.c_bool()
                    if not lib.es_world_has_thing(self._world, handle.value, ctypes.byref(exists)) or not exists.value:
                        raise WorldStorageError(f"Native identity for {thing.name!r} is no longer live.")
                for column_id, value in values:
                    if not lib.es_world_set_u64(self._world, handle.value, column_id, value):
                        raise WorldStorageError(f"Native storage could not write a column for {thing.name!r}.")
                for adjective, adjective_id in columns.adjectives.items():
                    if not lib.es_world_set_adjective(self._world, handle.value, adjective_id, adjective in marks):
                        raise WorldStorageError(f"Native storage could not write an adjective for {thing.name!r}.")
            if not lib.es_world_commit(self._world, transaction.value):
                raise WorldStorageError("The native world transaction could not commit.")
        except Exception:
            lib.es_world_rollback(self._world, transaction.value)
            raise
        for key in stale:
            self._entities.pop(key, None)
        self._entities.update(pending)
        self._source_world = source_world
        self._capture_baseline(source_world)

    def pull(self, target_world):
        if not self._world:
            raise WorldStorageError("The native world is closed.")
        self._check_world_scope(target_world)
        self._check_baseline(target_world)
        staged = []
        lib = self._library
        for thing, kind, handle in self._entities.values():
            if thing.kind != kind:
                raise WorldStorageError(f"{thing.name!r} changed kind after transfer.")
            exists = ctypes.c_bool()
            if not lib.es_world_has_thing(self._world, handle, ctypes.byref(exists)):
                raise WorldStorageError(f"Native identity for {thing.name!r} cannot be checked.")
            if not exists.value:
                staged.append((thing, None, None))
                continue
            columns = self._kinds[kind]
            values = {}
            for field, column_id in columns.values.items():
                value = ctypes.c_uint64()
                if not lib.es_world_get_u64(self._world, handle, column_id, ctypes.byref(value)):
                    raise WorldStorageError(f"Native column {field!r} for {thing.name!r} cannot be read.")
                values[field] = value.value
            marks = set(thing.marks)
            for adjective, adjective_id in columns.adjectives.items():
                present = ctypes.c_bool()
                if not lib.es_world_has_adjective(self._world, handle, adjective_id, ctypes.byref(present)):
                    raise WorldStorageError(f"Native adjective {adjective!r} for {thing.name!r} cannot be read.")
                if present.value:
                    marks.add(adjective)
                else:
                    marks.discard(adjective)
            staged.append((thing, values, marks))
        for thing, values, marks in staged:
            if values is None:
                thing.removed = True
                for name, named in list(target_world.named.items()):
                    if named is thing:
                        target_world.named.pop(name, None)
                continue
            thing.fields.update(values)
            thing.marks = marks
        self._capture_baseline(target_world)
