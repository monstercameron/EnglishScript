from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass

from .prover import detail_of


@dataclass(frozen=True)
class NativeParallelSafety:
    eligible: bool
    reason: str


@dataclass(frozen=True)
class FreeThreadSafety:
    eligible: bool
    reason: str
    estimated_work: int = 0
    uses_random: bool = False
    reads_world_things: bool = False
    writes_own_thing: bool = False
    outer_add_slots: tuple = ()


_SUPPORTED_SYMBOLS = frozenset((
    "SAssign", "SAugAssign", "SBin", "SBool", "SConst", "SCmp", "SIf", "SIsNone", "SIsWhole",
    "SListLit", "SMethodOrigin", "SMinMax", "SNeg", "SNot", "SSeq", "SSetLit", "SVar",
))

_ALLOWED_THREAD_STMTS = frozenset((
    "SAssign", "SAugAssign", "SCall", "SDrawChance", "SDrawInt", "SFail", "SIf",
    "SLoop", "SLoopCtrl", "SNoop", "SOutput", "SPick", "SRefinementCheck",
    "SReturn", "SSeq", "SSetAdj", "SShuffle",
))

_ALLOWED_THREAD_EXPRS = frozenset((
    "SAbs", "SAnswer", "SBetween", "SBin", "SBool", "SCmp", "SCollFirst", "SCollLen",
    "SCollUpdate", "SCond", "SConst", "SConvert", "SField", "SHasOrigin", "SIn",
    "SIntervalCondition", "SIntervalRange", "SIsKind", "SIsNone", "SIsWhole", "SListLit",
    "SMapGet", "SMapLit", "SMethodOrigin", "SMinMax", "SNeg", "SNot", "SOrElse", "SQuant",
    "SRealCall", "SRealRound", "SReadAs", "SRecordCopy", "SRound", "SSetLit", "SStrConcat", "SStrLen",
    "SStrSlice", "SStrTrim", "STagged", "STextTest", "SVar", "SWhether", "SWordCount",
    "SWorkout", "SAdj",
))

_EXACT_ADD_TYPES = frozenset(("number", "money", "percent", "time"))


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


def _expr_references_slot(node, target_slot):
    if node is None:
        return False
    if isinstance(node, (tuple, list)):
        return any(_expr_references_slot(item, target_slot) for item in node)
    if is_dataclass(node) and type(node).__module__.startswith("englishscript."):
        if type(node).__name__ == "SVar" and getattr(node, "slot", None) == target_slot:
            return True
        return any(_expr_references_slot(getattr(node, f.name), target_slot) for f in fields(node))
    return False


def _expr_is_safe(node, allowed_workouts):
    if node is None:
        return True
    if isinstance(node, (tuple, list)):
        return all(_expr_is_safe(item, allowed_workouts) for item in node)
    if not (is_dataclass(node) and type(node).__module__.startswith("englishscript.")):
        return True
    name = type(node).__name__
    if name not in _ALLOWED_THREAD_EXPRS:
        return False
    if name == "SWorkout":
        if id(getattr(node, "workout", None)) not in allowed_workouts:
            return False
    for f in fields(node):
        if f.name in ("line", "workout", "proc"):
            continue
        if not _expr_is_safe(getattr(node, f.name), allowed_workouts):
            return False
    return True


def _is_valid_outer_add_expr(expr, target_slot):
    if type(expr).__name__ != "SBin" or getattr(expr, "op", None) not in ("+", "-"):
        return False
    left = getattr(expr, "left", None)
    right = getattr(expr, "right", None)
    if type(left).__name__ != "SVar" or getattr(left, "slot", None) != target_slot:
        return False
    return not _expr_references_slot(right, target_slot)


def _stmt_is_safe(node, outer_slots, outer_add_slots, own_slots, allowed_procs, allowed_workouts, in_callable=False):
    if node is None:
        return False
    if not (is_dataclass(node) and type(node).__module__.startswith("englishscript.")):
        return False
    name = type(node).__name__
    if name not in _ALLOWED_THREAD_STMTS:
        return False
    if name == "SSeq":
        if detail_of(node).get("turns"):
            return False
        return all(
            _stmt_is_safe(st, outer_slots, outer_add_slots, own_slots, allowed_procs, allowed_workouts, in_callable)
            for st in node.steps
        )
    if name == "SNoop":
        if detail_of(node).get("sentence") == "blank line":
            return True
        return False
    if name == "SFail":
        if getattr(node, "kind", None) == "end":
            return False
        return True
    if name == "SOutput":
        return all(_expr_is_safe(e, allowed_workouts) for e in getattr(node, "exprs", ()))
    if name == "SRefinementCheck":
        return _expr_is_safe(getattr(node, "expr", None), allowed_workouts)
    if name == "SLoopCtrl":
        return True
    if name == "SReturn":
        return _expr_is_safe(getattr(node, "expr", None), allowed_workouts)
    if name == "SIf":
        for cond, steps in node.branches:
            if not _expr_is_safe(cond, allowed_workouts):
                return False
            if not all(
                _stmt_is_safe(st, outer_slots, outer_add_slots, own_slots, allowed_procs, allowed_workouts, in_callable)
                for st in steps
            ):
                return False
        return all(
            _stmt_is_safe(st, outer_slots, outer_add_slots, own_slots, allowed_procs, allowed_workouts, in_callable)
            for st in node.else_steps
        )
    if name == "SLoop":
        if not _expr_is_safe(getattr(node, "cond", None), allowed_workouts):
            return False
        if not _expr_is_safe(getattr(node, "count_expr", None), allowed_workouts):
            return False
        if not _expr_is_safe(getattr(node, "source", None), allowed_workouts):
            return False
        return all(
            _stmt_is_safe(st, outer_slots, outer_add_slots, own_slots, allowed_procs, allowed_workouts, in_callable)
            for st in node.body
        )
    if name == "SCall":
        if id(getattr(node, "proc", None)) not in allowed_procs:
            return False
        return all(_expr_is_safe(a, allowed_workouts) for a in getattr(node, "args", ()))
    if name in ("SAssign", "SAugAssign"):
        tkind = getattr(node, "target_kind", None)
        target = getattr(node, "target", None)
        expr = getattr(node, "expr", None)
        if not _expr_is_safe(expr, allowed_workouts):
            return False
        if tkind == "var":
            if target in outer_slots:
                if target not in outer_add_slots:
                    return False
                if name == "SAssign" and not _is_valid_outer_add_expr(expr, target):
                    return False
                if name == "SAugAssign" and getattr(node, "op", None) not in ("+", "-"):
                    return False
            return True
        if tkind == "field":
            if not _expr_is_safe(target, allowed_workouts):
                return False
            if not in_callable:
                if type(target).__name__ != "SVar" or getattr(target, "slot", None) not in own_slots:
                    return False
            return True
        return False
    if name == "SSetAdj":
        target = getattr(node, "target", None)
        if not _expr_is_safe(target, allowed_workouts):
            return False
        if not in_callable:
            if type(target).__name__ != "SVar" or getattr(target, "slot", None) not in own_slots:
                return False
        return True
    if name in ("SDrawInt", "SDrawChance", "SPick", "SShuffle"):
        for f in fields(node):
            if f.name in ("line", "ret_slot", "ret_name", "sym_target", "ret_type", "item_type"):
                continue
            if not _expr_is_safe(getattr(node, f.name), allowed_workouts):
                return False
        sym_target = getattr(node, "sym_target", None)
        if sym_target is not None:
            if sym_target[0] == "var" and sym_target[1] in outer_slots:
                return False
            if sym_target[0] == "field" and not in_callable:
                owner = sym_target[1]
                if type(owner).__name__ != "SVar" or getattr(owner, "slot", None) not in own_slots:
                    return False
        return True
    return False


def _estimate_sym_work(node, callable_work):
    if node is None:
        return 1
    if isinstance(node, (tuple, list)):
        return sum(_estimate_sym_work(item, callable_work) for item in node)
    name = type(node).__name__
    if name == "SSeq":
        return sum(_estimate_sym_work(item, callable_work) for item in node.steps)
    if name == "SIf":
        branch_costs = [
            _estimate_sym_work(branch[1], callable_work)
            for branch in node.branches
            if isinstance(branch, tuple) and len(branch) >= 2
        ]
        if node.else_steps:
            branch_costs.append(_estimate_sym_work(node.else_steps, callable_work))
        return 1 + (max(branch_costs) if branch_costs else 0)
    if name == "SLoop":
        inner = max(1, _estimate_sym_work(node.body, callable_work))
        count = 20
        count_expr = getattr(node, "count_expr", None)
        if count_expr is not None and type(count_expr).__name__ == "SConst":
            raw = getattr(count_expr, "value", None)
            if isinstance(raw, (int, float)) or hasattr(raw, "numerator"):
                try:
                    n = int(raw)
                    if n >= 0:
                        count = min(n, 100000)
                except (ValueError, TypeError):
                    pass
        return 1 + count * inner
    if name == "SCall":
        proc = getattr(node, "proc", None)
        return 2 + callable_work.get(id(proc), 0)
    if name == "SWorkout":
        workout = getattr(node, "workout", None)
        return 2 + callable_work.get(id(workout), 0)
    return 1


def _estimate_body_work(body, callable_work):
    total = 0
    for step in body:
        total += _estimate_sym_work(getattr(step, "sym", None), callable_work)
    return max(1, total)


def _kinds_overlap(kind_a, kind_b, ancestors):
    if kind_a == kind_b:
        return True
    if ancestors is None:
        return False
    return kind_a in ancestors(kind_b) or kind_b in ancestors(kind_a)


def _collect_outer_slots(boundary):
    slots = set()
    scope = boundary.parent if boundary is not None else None
    while scope is not None:
        slots.update(binding.slot for binding in scope.names.values())
        scope = scope.parent
    return slots


def _is_exact_add_type(type_name, currencies, refinements):
    if not type_name or type_name.endswith("?"):
        return False
    if refinements and type_name in refinements:
        return False
    if type_name in _EXACT_ADD_TYPES:
        return True
    if currencies and type_name in currencies:
        return True
    return False


def _callable_disqualification(target, is_workout):
    if target.body is None:
        return "The loop calls a built-in or outside operation."
    if getattr(target, "asks", False):
        return "The loop asks a model."
    if getattr(target, "may_be_rewritten", False) or getattr(target, "may_use_checked_rules", False):
        return "The loop calls a replaceable verb."
    if getattr(target, "traced_for_explain", False):
        return "The loop traces calls for explanations."
    if getattr(target, "needs_actor", False) or getattr(target, "spends_expr", None) is not None:
        return "The loop uses permissions or spending limits."
    if getattr(target, "is_contract_stub", False):
        return "The loop calls an abstract contract verb."
    for attr in ("direct_effects", "actual_effects"):
        effects_map = getattr(target, attr, None) or {}
        if any(cat != "user" for cat in effects_map):
            return "The loop calls an operation with outside effects."
    for attr in ("direct_asks_user", "actual_asks_user", "direct_waits", "actual_waits", "direct_ends", "actual_ends"):
        if getattr(target, attr, None) is not None:
            return "The loop waits, asks the user, or ends the program."
    if getattr(target, "direct_non_random_external", None) is not None:
        return "The loop reads outside state."
    if (
        getattr(target, "used_providers", None)
        or getattr(target, "uses_opaque_verb", False)
        or getattr(target, "uses_contract_dispatch", False)
        or getattr(target, "referenced_callables", None)
        or getattr(target, "referenced_verb_bindings", None)
        or getattr(target, "has_establish", False)
    ):
        return "The loop uses runtime services that cannot run on worker threads."
    if not is_workout:
        if any(getattr(st, "waits", None) is not None or getattr(st, "leaves", False) for st in target.body):
            return "The loop calls a verb that waits or ends the program."
    return None


def assess_free_threaded_loop(
    source,
    item_type,
    effects,
    body,
    known_kinds,
    *,
    item_slot=None,
    forgettable_fields=None,
    expiring_fields=None,
    structured=None,
    ancestors=None,
    currencies=None,
    refinements=None,
    has_links=False,
):
    """Assess whether a 'For each ... at the same time' loop can run safely on worker threads."""
    uses_random = any(
        key == ("library", "random") and way == "draw"
        for key, way, _ in effects.changes
    )
    if has_links and effects.changes:
        return FreeThreadSafety(False, "The loop changes values linked to other values.", uses_random=uses_random)
    if any(cat != "user" for cat in effects.direct_effects):
        return FreeThreadSafety(False, "The loop has outside effects.", uses_random=uses_random)
    if (
        effects.direct_asks_user
        or effects.direct_waits
        or effects.direct_ends
        or getattr(effects, "direct_non_random_external", None)
        or effects.referenced_callables
        or effects.referenced_verb_bindings
        or effects.used_providers
        or effects.uses_opaque_verb
        or effects.uses_contract_dispatch
        or effects.establishes
    ):
        return FreeThreadSafety(False, "The loop uses runtime services that must stay on the main thread.", uses_random=uses_random)
    if effects.direct_reads_external and not uses_random:
        return FreeThreadSafety(False, "The loop reads outside state.", uses_random=uses_random)
    if any(getattr(step, "waits", None) is not None or getattr(step, "leaves", False) for step in body):
        return FreeThreadSafety(False, "The loop waits or ends the program.", uses_random=uses_random)

    callable_work = {}
    queue = [(p, False) for p, _ in effects.called_procs] + [(w, True) for w, _ in effects.called_workouts]
    seen_callables = set()
    ordered_callables = []
    allowed_procs = set()
    allowed_workouts = set()
    while queue:
        target, is_workout = queue.pop()
        tid = id(target)
        if tid in seen_callables:
            continue
        seen_callables.add(tid)
        reason = _callable_disqualification(target, is_workout)
        if reason is not None:
            return FreeThreadSafety(False, reason, uses_random=uses_random)
        ordered_callables.append((target, is_workout))
        if is_workout:
            allowed_workouts.add(tid)
        else:
            allowed_procs.add(tid)
        for sub_w, _ in getattr(target, "called_workouts", ()):
            queue.append((sub_w, True))
        target_effects = getattr(target, "effects", None)
        if target_effects is not None:
            for sub_p, _ in target_effects.called_procs:
                queue.append((sub_p, False))
            for sub_w, _ in target_effects.called_workouts:
                queue.append((sub_w, True))
            if any(key == ("library", "random") and way == "draw" for key, way, _ in target_effects.changes):
                uses_random = True

    outer_slots = _collect_outer_slots(effects.boundary)
    read_var_bindings = {key[1] for key, _ in effects.reads if key[0] == "var"}
    outer_add_map = {}
    written_kinds = set()
    writes_own_thing = False
    bounds = getattr(structured, "bounds", None) if structured is not None else None
    for key, way, _ in effects.changes:
        kind_tag = key[0]
        if kind_tag == "var":
            binding = key[1]
            if binding.slot in outer_slots:
                if way != "add":
                    return FreeThreadSafety(False, "The loop overwrites an outer variable.", uses_random=uses_random)
                if binding in read_var_bindings:
                    return FreeThreadSafety(False, "The loop both reads and changes an outer variable.", uses_random=uses_random)
                if not _is_exact_add_type(binding.type, currencies, refinements):
                    return FreeThreadSafety(False, "The loop adds to an outer variable whose type cannot be merged safely.", uses_random=uses_random)
                outer_add_map[binding.slot] = binding
        elif kind_tag in ("field", "mark"):
            if key[3] != "own":
                return FreeThreadSafety(False, "The loop changes another thing in the world.", uses_random=uses_random)
            thing_kind = key[1]
            fname = key[2]
            if forgettable_fields is not None and fname in forgettable_fields(thing_kind):
                return FreeThreadSafety(False, "The loop writes a forgettable property.", uses_random=uses_random)
            if expiring_fields is not None and fname in expiring_fields(thing_kind):
                return FreeThreadSafety(False, "The loop writes an expiring property.", uses_random=uses_random)
            if bounds is not None and thing_kind in known_kinds:
                if (known_kinds[thing_kind].word, fname) in bounds:
                    return FreeThreadSafety(False, "The loop writes a bounded property.", uses_random=uses_random)
            written_kinds.add(thing_kind)
            writes_own_thing = True
        elif kind_tag == "library" and key[1] == "random" and way == "draw":
            uses_random = True
        else:
            return FreeThreadSafety(False, "The loop changes shared world state.", uses_random=uses_random)

    outer_add_slots = tuple(outer_add_map.keys())
    outer_add_set = frozenset(outer_add_slots)
    own_slots = frozenset((item_slot,)) if item_slot is not None else frozenset()

    for step in body:
        if not _stmt_is_safe(
            getattr(step, "sym", None),
            outer_slots,
            outer_add_set,
            own_slots,
            allowed_procs,
            allowed_workouts,
            in_callable=False,
        ):
            return FreeThreadSafety(False, "The loop uses a construct that runs on the main thread.", uses_random=uses_random)

    for target, is_workout in ordered_callables:
        if not is_workout:
            target_effects = getattr(target, "effects", None)
            if target_effects is not None:
                for key, way, _ in target_effects.changes:
                    if key[0] == "var" and key[1].slot in outer_slots:
                        if way != "add" or key[1].slot not in outer_add_set:
                            return FreeThreadSafety(False, "A called verb changes an outer variable.", uses_random=uses_random)
        for step in target.body:
            if not _stmt_is_safe(
                getattr(step, "sym", None),
                outer_slots,
                outer_add_set,
                own_slots,
                allowed_procs,
                allowed_workouts,
                in_callable=True,
            ):
                return FreeThreadSafety(False, "A called verb or calculation uses a construct that runs on the main thread.", uses_random=uses_random)

    reads_world_things = False
    for key, _ in effects.reads:
        kind_tag = key[0]
        if kind_tag == "things":
            reads_world_things = True
            if any(_kinds_overlap(key[1], wk, ancestors) for wk in written_kinds):
                return FreeThreadSafety(False, "The loop reads the same group of things it changes.", uses_random=uses_random)
        elif kind_tag in ("field", "mark"):
            if key[3] != "own":
                reads_world_things = True
                if any(_kinds_overlap(key[1], wk, ancestors) for wk in written_kinds):
                    return FreeThreadSafety(False, "The loop reads another thing of a kind it changes.", uses_random=uses_random)
        elif kind_tag not in ("var",):
            return FreeThreadSafety(False, "The loop reads shared state that stays on the main thread.", uses_random=uses_random)

    for target, _ in reversed(ordered_callables):
        callable_work[id(target)] = _estimate_body_work(target.body, callable_work)
    estimated = _estimate_body_work(body, callable_work)
    for target, _ in ordered_callables:
        estimated += callable_work[id(target)]
    return FreeThreadSafety(
        True,
        "The loop strands are independent and safe for worker threads.",
        estimated_work=estimated,
        uses_random=uses_random,
        reads_world_things=reads_world_things,
        writes_own_thing=writes_own_thing,
        outer_add_slots=outer_add_slots,
    )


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
