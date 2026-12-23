from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass


@dataclass(frozen=True)
class NativeParallelSafety:
    eligible: bool
    reason: str


_SUPPORTED_SYMBOLS = frozenset((
    "SAssign", "SAugAssign", "SBin", "SBool", "SConst", "SCmp", "SIf", "SIsNone", "SIsWhole",
    "SListLit", "SMethodOrigin", "SMinMax", "SNeg", "SNot", "SSeq", "SSetLit", "SVar",
))


def _has_unsupported_symbol(value, local_slots, shared_slots):
    if value is None:
        return False
    if isinstance(value, (tuple, list)):
        return any(_has_unsupported_symbol(item, local_slots, shared_slots) for item in value)
    if type(value).__module__ == "englishscript.prover" and is_dataclass(value):
        if type(value).__name__ not in _SUPPORTED_SYMBOLS:
            return True
        if type(value).__name__ == "SVar":
            slot = getattr(value, "slot", None)
            if slot in shared_slots and slot not in local_slots:
                return True
            if isinstance(slot, str) and slot.startswith("\0") and slot not in local_slots:
                return True
        return any(_has_unsupported_symbol(getattr(value, field.name), local_slots, shared_slots) for field in fields(value))
    return False


def assess_native_loop(source, item_type, effects, body, known_kinds):
    if item_type in known_kinds:
        return NativeParallelSafety(False, "The loop item is a World thing.")
    if source is None or source.sym is None:
        return NativeParallelSafety(False, "The loop source is not a literal collection.")
    source_symbol = type(source.sym).__name__
    if source_symbol not in ("SListLit", "SSetLit", "SVar"):
        return NativeParallelSafety(False, "The loop source is not a stable collection value.")
    if _has_unsupported_symbol(source.sym, set(), set()):
        return NativeParallelSafety(False, "The loop source contains an unverified operation.")
    if source.type.startswith("list of "):
        item_type = source.type[len("list of "):]
    elif source.type.startswith("set of "):
        item_type = source.type[len("set of "):]
    else:
        return NativeParallelSafety(False, "The loop source is not a list or set.")
    if item_type != "number":
        return NativeParallelSafety(False, "The loop items are not scalar values.")
    if any((source.role_deps, source.call_deps, source.field_deps)) or (
        source_symbol != "SVar" and any((source.global_deps, source.source_deps))
    ):
        return NativeParallelSafety(False, "The loop source depends on outside state.")
    if (
        effects.direct_effects
        or effects.direct_unmocked_effects
        or effects.direct_asks_user
        or effects.direct_reads_external
        or effects.direct_waits
        or effects.direct_ends
        or effects.called_procs
        or effects.called_workouts
        or effects.referenced_callables
        or effects.referenced_verb_bindings
        or effects.used_providers
        or effects.uses_opaque_verb
        or effects.uses_contract_dispatch
        or effects.establishes
    ):
        return NativeParallelSafety(False, "The loop has effects that need World or runtime services.")
    local_bindings = set(effects.boundary.names.values()) if effects.boundary is not None else set()
    local_slots = {binding.slot for binding in local_bindings}
    for key, _ in effects.reads:
        if key[0] != "var" or key[1] not in local_bindings:
            return NativeParallelSafety(False, "The loop reads shared World state.")
    for key, _, _ in effects.changes:
        if key[0] != "var" or key[1] not in local_bindings:
            return NativeParallelSafety(False, "The loop changes shared World state.")
    if any(getattr(step, "waits", None) is not None for step in body):
        return NativeParallelSafety(False, "The loop waits or runs concurrently.")
    shared_slots = set()
    scope = effects.boundary.parent if effects.boundary is not None else None
    while scope is not None:
        shared_slots.update(binding.slot for binding in scope.names.values())
        scope = scope.parent
    if any(
        getattr(step, "sym", None) is None or _has_unsupported_symbol(step.sym, local_slots, shared_slots)
        for step in body
    ):
        return NativeParallelSafety(False, "The loop uses an unverified operation or shared World control flow.")
    return NativeParallelSafety(True, "The loop uses only local scalar work.")
