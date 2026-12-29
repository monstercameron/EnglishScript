from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from html import escape
import hashlib
import hmac
import json
from pathlib import Path

from ._examples import scenarios as _scenarios
from .runtime import fmt


def _normal(value):
    return " ".join(str(value).replace("_", " ").replace("-", " ").split()).casefold()


def _proc_for(program, name):
    compiler = program.compiler
    wanted = _normal(name)
    for key, proc in compiler.procs.items():
        heading = _normal(_line_text(proc.line).strip().rstrip(":"))
        if heading.startswith("to "):
            heading = heading[3:]
        if _normal(key) == wanted or _normal(proc.verb) == wanted or heading == wanted:
            return proc
    raise ValueError(f'No visible compiled verb named "{name}".')


def _line_text(line):
    source_map = getattr(line, "source_map", None)
    if source_map is not None:
        original_at = getattr(line, "original_at", None)
        if original_at is not None:
            try:
                origin = original_at(0, len(getattr(line, "text", "")))
            except (IndexError, TypeError, ValueError):
                origin = None
            if origin is not None:
                original = source_map.line_text(origin.line)
                if original is not None:
                    return original
            return getattr(line, "raw", None) or getattr(line, "text", "")
    return getattr(line, "raw", None) or getattr(line, "text", "")


def _source_position(line):
    original_at = getattr(line, "original_at", None)
    if getattr(line, "source_map", None) is not None and original_at is not None:
        try:
            origin = original_at(0, len(getattr(line, "text", "")))
        except (IndexError, TypeError, ValueError):
            origin = None
        if origin is not None:
            return origin.line, _line_text(line)
        return -abs(getattr(line, "number", 0)), _line_text(line)
    mapped = getattr(line, "physical_at", None)
    if mapped is not None:
        try:
            number, text, _, _ = mapped(0, 1)
            return number, text
        except (IndexError, TypeError, ValueError):
            pass
    return getattr(line, "number", 0), _line_text(line)


def _lines_for(proc):
    found = {}

    def add(line):
        if line is None:
            return
        unit = getattr(line, "unit", None)
        number, _ = _source_position(line)
        key = (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>",
               number)
        found.setdefault(key, line)
        for child in getattr(line, "children", ()) or ():
            add(child)

    for line in (proc.line, proc.pre_line, proc.fail_line, proc.post_line, proc.changes_line,
                 proc.never_fails_line, proc.no_external_line):
        add(line)
    for step in proc.body or ():
        add(getattr(step, "line", None))
    return found


def _visible_from_entry(compiler, proc):
    unit = getattr(proc, "unit", None)
    main = compiler.main
    if unit is None or unit is main:
        return True
    return unit in main.uses and unit.shares_name(proc.verb)


def _intent_for(compiler, proc):
    if not _visible_from_entry(compiler, proc):
        return None
    for key, candidate in compiler.procs.items():
        if candidate is not proc:
            continue
        intent = compiler.intents.get(key)
        if intent is None or intent.target != key:
            continue
        unit = getattr(intent.line, "unit", None)
        main = compiler.main
        if unit is main or (unit in main.uses and unit.shares_name(proc.verb)):
            return intent
    return None


def _proof_evidence(compiler, proc, items, source_status):
    if source_status != "current":
        return ()
    try:
        from .compiler import _collect_owner_line_map
        from .prover import ProofResult
        owner_by_line = _collect_owner_line_map(compiler)
        shapes = getattr(proc, "shapes", None) or (proc,)
        owners = {f"proc:{id(shape)}" for shape in shapes}
        source_lines = {id(line) for _, line in items}
        results = getattr(compiler, "proof_results", None)
        if not isinstance(results, (tuple, list)):
            return ()
        evidence = []
        seen = set()
        for result in results:
            if type(result) is not ProofResult or result.status not in ("holds", "fails", "unknown"):
                continue
            line = result.line
            if line is None or id(line) not in source_lines:
                continue
            if owner_by_line.get(id(line)) not in owners:
                continue
            status = result.status
            if status == "holds" and "never reached" in result.message:
                status = "never reached"
            elif status == "holds" and (result.assumptions or result.declassifications):
                status = "holds under stated assumptions or permissions"
            key = (id(line), status)
            if key not in seen:
                seen.add(key)
                evidence.append((status, line))
        return tuple(sorted(evidence, key=lambda item: (getattr(item[1], "number", 0), item[0])))
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()


def _related_procs(compiler, root):
    outgoing = defaultdict(list)
    for caller, callee, _, _ in getattr(compiler, "call_edges", ()):
        outgoing[id(caller)].append(callee)
    related = []
    seen = {id(root)}
    pending = [root]
    while pending:
        caller = pending.pop(0)
        for shape in [caller, *getattr(caller, "shapes", ())]:
            for callee in outgoing.get(id(shape), ()):
                if id(callee) in seen:
                    continue
                seen.add(id(callee))
                if getattr(getattr(callee, "unit", None), "kind", None) == "library":
                    continue
                if _visible_from_entry(compiler, callee):
                    related.append(callee)
                    pending.append(callee)
    return related


def _source_lines(proc, related=()):
    found = _lines_for(proc)
    for other in related:
        found.update(_lines_for(other))
    return sorted(found.items(), key=lambda item: (item[0][0].casefold(), item[0][1]))


def _source_status(items):
    sources = {}
    checked = False
    unavailable = False
    for (file_name, number), line in items:
        unit = getattr(line, "unit", None)
        path = getattr(unit, "path", None)
        if not path:
            unavailable = True
            continue
        try:
            current = sources.get(str(path))
            if current is None:
                current = Path(path).read_text(encoding="utf-8").splitlines()
                sources[str(path)] = current
        except (OSError, UnicodeError):
            unavailable = True
            continue
        checked = True
        mapped_number, expected = _source_position(line)
        expected = expected.rstrip("\r\n")
        if mapped_number < 0:
            unavailable = True
            continue
        if mapped_number < 1 or mapped_number > len(current) or current[mapped_number - 1] != expected:
            return "stale"
    return "current" if checked and not unavailable else "unavailable"


def _location(line, file_name, number):
    number, _ = _source_position(line)
    if number < 0:
        return f"{file_name}:generated line {abs(number)} (source unmapped)"
    return f"{file_name}:{number}"


def _effects(proc):
    effects = getattr(proc, "actual_effects", None) or getattr(proc, "direct_effects", None) or {}
    if isinstance(effects, dict):
        values = sorted(str(key) for key, value in effects.items() if value)
    else:
        values = sorted(str(value) for value in effects)
    return values


def _effect_lines(proc):
    effects = getattr(proc, "actual_effects", None) or getattr(proc, "direct_effects", None) or {}
    found = []

    def collect(value, output):
        if hasattr(value, "number") and hasattr(value, "text"):
            output.append(value)
        elif isinstance(value, (tuple, list)):
            for item in value:
                collect(item, output)

    if isinstance(effects, dict):
        for category, value in sorted(effects.items(), key=lambda item: str(item[0])):
            lines = []
            collect(value, lines)
            found.extend((str(category), line) for line in lines)
    return found


def _sym_nodes(value, seen=None):
    if seen is None:
        seen = set()
    if value is None or id(value) in seen or isinstance(value, (str, int, float, bool, bytes)):
        return
    seen.add(id(value))
    if hasattr(value, "number") and hasattr(value, "text") or type(value).__name__ == "Scope":
        return
    if type(value).__name__.startswith("S"):
        yield value
    if isinstance(value, (tuple, list)):
        for item in value:
            yield from _sym_nodes(item, seen)
    elif hasattr(value, "__dict__"):
        for item in vars(value).values():
            yield from _sym_nodes(item, seen)


def _operation_lines(proc):
    records = {(category, id(line)): (category, line) for category, line in _effect_lines(proc)}
    categories = {"SJudge": "judge", "SAsk": None}
    for step in proc.body or ():
        for node in _sym_nodes(getattr(step, "sym", None)):
            name = type(node).__name__
            category = categories.get(name)
            if name == "SAsk":
                category = getattr(node, "source", "ask")
            line = getattr(node, "line", None)
            if category and line is not None:
                records.setdefault((category, id(line)), (category, line))
    return sorted(records.values(), key=lambda item: (getattr(item[1], "number", 0), item[0]))


def _is_private_field(compiler, kind_name, prop_name):
    if not kind_name or not prop_name or prop_name == "*":
        return False
    ancestors = compiler.ancestors(kind_name) if kind_name in compiler.kinds else ()
    for ancestor in ancestors:
        kind = compiler.kinds.get(ancestor)
        if kind is not None and prop_name in getattr(kind, "private_fields", ()):
            return True
    return kind_name in compiler.kinds and prop_name in compiler.forgettable_fields(kind_name)


def _field_kind(compiler, field_node):
    target = getattr(field_node, "target", None)
    kind_name = getattr(target, "type_", None)
    if kind_name in compiler.kinds:
        return kind_name
    return None


def _bound_slots(node):
    name = type(node).__name__
    if name == "SAssign":
        return (node.target,) if getattr(node, "target_kind", None) == "var" else ()
    return tuple(value for field, value in vars(node).items() if field.endswith("slot") and isinstance(value, str)
                 and name != "SVar")


def _private_locals(compiler, proc):
    """The names in this verb that may hold something private: every one not shown to be public."""
    nodes = [node for step in proc.body or () for node in _sym_nodes(getattr(step, "sym", None))]
    bindings = defaultdict(list)
    for node in nodes:
        for slot in _bound_slots(node):
            bindings[slot].append(node.expr if type(node).__name__ == "SAssign" else None)
    used = {node.slot for node in nodes if type(node).__name__ == "SVar"} - set(compiler.globals.names)
    private = used - {param.name for param in proc.params}
    if not any(getattr(getattr(node, "proc", None), "returns_protected", False) for node in nodes) and not any(
            _expr_contains_private(compiler, getattr(step, "sym", None)) for step in proc.body or ()):
        return frozenset()
    while True:
        public = {slot for slot in private if bindings.get(slot) and all(
            expr is not None and not _expr_contains_private(compiler, expr, private - {slot}) for expr in bindings[slot]
        )}
        if not public:
            return frozenset(private)
        private -= public


def _expr_contains_private(compiler, symbol, private_locals=frozenset()):
    for node in _sym_nodes(symbol):
        name = type(node).__name__
        if name == "SVar" and node.slot in private_locals:
            return True
        if name == "SField":
            if _is_private_field(compiler, _field_kind(compiler, node), getattr(node, "prop", None)):
                return True
        elif name == "SVar":
            binding = compiler.globals.names.get(getattr(node, "slot", None))
            if binding is not None and getattr(binding, "protected", False):
                return True
    return False


def _expr_public_fields(compiler, symbol):
    found = []
    seen = set()
    for node in _sym_nodes(symbol):
        if type(node).__name__ != "SField":
            continue
        kind_name = _field_kind(compiler, node)
        prop_name = getattr(node, "prop", None)
        if not kind_name or not prop_name or _is_private_field(compiler, kind_name, prop_name):
            continue
        pair = (kind_name, prop_name)
        if pair not in seen:
            seen.add(pair)
            found.append(pair)
    return tuple(found)


def _format_sym_expr(compiler, symbol):
    name = type(symbol).__name__
    if name == "SConst":
        return fmt(symbol.value, getattr(symbol, "type_", ""))
    if name == "SVar":
        binding = compiler.globals.names.get(getattr(symbol, "slot", None))
        if binding is not None and getattr(binding, "protected", False):
            return "[private value]"
        return getattr(symbol, "name", None) or str(getattr(symbol, "slot", ""))
    if name == "SField":
        kind_name = _field_kind(compiler, symbol)
        prop_name = getattr(symbol, "prop", "")
        if _is_private_field(compiler, kind_name, prop_name):
            return "[private field]"
        return f"{_format_sym_expr(compiler, symbol.target)}'s {prop_name}"
    if name == "SCmp":
        ops = {">": "is more than", ">=": "is at least", "<": "is less than",
               "<=": "is at most", "==": "is", "!=": "is not"}
        return f"{_format_sym_expr(compiler, symbol.left)} {ops.get(symbol.op, symbol.op)} {_format_sym_expr(compiler, symbol.right)}"
    if name == "SNot":
        return f"not ({_format_sym_expr(compiler, symbol.inner)})"
    if name == "SBool":
        joiner = f" {symbol.op} "
        return joiner.join(_format_sym_expr(compiler, part) for part in symbol.parts)
    if name == "SBin":
        return f"{_format_sym_expr(compiler, symbol.left)} {symbol.op} {_format_sym_expr(compiler, symbol.right)}"
    if name == "SNeg":
        return f"-{_format_sym_expr(compiler, symbol.inner)}"
    raise LookupError(name)


def _collect_proc_field_writes(compiler, proc, visited=None, guard_line=None):
    if visited is None:
        visited = set()
    if id(proc) in visited or not _visible_from_entry(compiler, proc):
        return {}
    visited.add(id(proc))
    writes = defaultdict(list)

    def walk(nodes, current_guard):
        for node in nodes:
            sym = getattr(node, "sym", node)
            sname = type(sym).__name__
            if sname == "SAssign" and getattr(sym, "target_kind", None) == "field":
                kind_name = getattr(sym, "thing_kind", None) or _field_kind(compiler, sym)
                prop_name = getattr(sym, "prop", None)
                if kind_name and prop_name and not _is_private_field(compiler, kind_name, prop_name):
                    writes[(kind_name, prop_name)].append((proc.verb, getattr(sym, "line", None), current_guard))
            elif sname == "SIf":
                if_line = getattr(sym, "line", None)
                for _, branch in getattr(sym, "branches", ()):
                    walk(branch, if_line or current_guard)
                if getattr(sym, "else_steps", ()):
                    walk(sym.else_steps, if_line or current_guard)
            elif sname == "STry":
                walk(getattr(sym, "body", ()), current_guard)
                walk(getattr(sym, "handler", ()), current_guard)
            elif sname == "SCall":
                callee = getattr(sym, "proc", None)
                if callee is not None and getattr(getattr(callee, "unit", None), "kind", None) != "library":
                    sub = _collect_proc_field_writes(compiler, callee, visited, current_guard)
                    for key, entries in sub.items():
                        writes[key].extend(entries)

    walk(proc.body or (), guard_line)
    return writes


def _ordered_decision_flow(compiler, proc):
    private_locals = _private_locals(compiler, proc)
    steps = []
    prior_writes = defaultdict(list)
    for step in proc.body or ():
        sym = getattr(step, "sym", None)
        sname = type(sym).__name__
        if sname == "SIf":
            line = getattr(sym, "line", None) or getattr(step, "line", None)
            branch_entries = []
            branch_writes = defaultdict(list)
            for condition, branch in getattr(sym, "branches", ()):
                has_private = _expr_contains_private(compiler, condition, private_locals)
                cond_fields = () if has_private else _expr_public_fields(compiler, condition)
                parts = []
                if not has_private and type(condition).__name__ == "SBool" and condition.op in ("and", "or"):
                    try:
                        parts = [_format_sym_expr(compiler, part) for part in condition.parts]
                    except LookupError:
                        parts = []
                dependencies = []
                for field_key in cond_fields:
                    writers = prior_writes.get(field_key, ())
                    if writers:
                        dependencies.append((field_key, tuple(writers)))
                actions = []
                stops = False
                fails = False
                for node in branch:
                    node_name = type(node).__name__
                    node_line = getattr(node, "line", None)
                    if node_name == "SReturn" and getattr(node, "is_stop", False):
                        stops = True
                    elif node_name == "SFail":
                        fails = True
                    if node_line is not None:
                        actions.append(node_line)
                    if node_name == "SAssign" and getattr(node, "target_kind", None) == "field":
                        kind_name = getattr(node, "thing_kind", None) or _field_kind(compiler, node)
                        prop_name = getattr(node, "prop", None)
                        if kind_name and prop_name and not _is_private_field(compiler, kind_name, prop_name):
                            branch_writes[(kind_name, prop_name)].append((proc.verb, node_line, line))
                    elif node_name == "SCall":
                        callee = getattr(node, "proc", None)
                        if callee is not None and _visible_from_entry(compiler, callee):
                            for key, entries in _collect_proc_field_writes(compiler, callee).items():
                                branch_writes[key].extend(entries)
                branch_entries.append({
                    "has_private": has_private,
                    "parts": tuple(parts),
                    "op": condition.op if type(condition).__name__ == "SBool" else None,
                    "cond_fields": cond_fields,
                    "dependencies": tuple(dependencies),
                    "actions": tuple(actions),
                    "stops": stops,
                    "fails": fails,
                })
            else_actions = tuple(
                getattr(node, "line", None) for node in getattr(sym, "else_steps", ())
                if getattr(node, "line", None) is not None
            )
            for key, entries in branch_writes.items():
                prior_writes[key].extend(entries)
            steps.append({
                "kind": "if",
                "line": line,
                "branches": tuple(branch_entries),
                "else_actions": else_actions,
            })
        elif sname == "SAssign" and getattr(sym, "target_kind", None) == "field":
            kind_name = getattr(sym, "thing_kind", None) or _field_kind(compiler, sym)
            prop_name = getattr(sym, "prop", None)
            if kind_name and prop_name and not _is_private_field(compiler, kind_name, prop_name):
                prior_writes[(kind_name, prop_name)].append((proc.verb, getattr(sym, "line", None), None))
        elif sname == "SCall":
            callee = getattr(sym, "proc", None)
            if callee is not None and _visible_from_entry(compiler, callee):
                for key, entries in _collect_proc_field_writes(compiler, callee).items():
                    prior_writes[key].extend(entries)
    return tuple(steps)


def _values_read_and_changed(compiler, proc, related):
    found = {"reads": defaultdict(list), "changes": defaultdict(list)}
    withheld = {"reads": 0, "changes": 0}
    for current, scope_label in [(proc, "direct"), *((other, f"via {other.verb}") for other in related)]:
        effects = getattr(current, "effects", None)
        if effects is None:
            continue
        for group, touched in (("reads", effects.reads), ("changes", ((key, line) for key, _, line in effects.changes))):
            for key, line in touched:
                if _is_private_key(compiler, key):
                    withheld[group] += 1
                    continue
                label = _value_label(compiler, key)
                if label is not None and not any(line is seen for seen in found[group][(label, scope_label)]):
                    found[group][(label, scope_label)].append(line)
    ordered = [sorted(found[group].items(), key=lambda item: (item[0][1] != "direct", item[0][0].casefold()))
               for group in ("reads", "changes")]
    return (*ordered, withheld["reads"], withheld["changes"])


def _applicable_rules_reactions_failures(compiler, proc, related):
    relevant_kinds = set()
    mutated_kinds = set()
    for param in getattr(proc, "params", ()):
        if param.type in compiler.kinds:
            relevant_kinds.add(param.type)
    for current in [proc, *related]:
        for kind_name, _ in getattr(current, "written_fields_set", ()):
            if kind_name in compiler.kinds:
                relevant_kinds.add(kind_name)
                mutated_kinds.add(kind_name)
        eff = getattr(current, "effects", None)
        if eff is not None:
            for key, _, _ in getattr(eff, "changes", ()):
                if key and key[0] == "field" and key[1] in compiler.kinds:
                    relevant_kinds.add(key[1])
                    mutated_kinds.add(key[1])

    rules = []
    seen_rules = set()
    for kind_name in sorted(relevant_kinds):
        for ancestor in compiler.ancestors(kind_name):
            kind = compiler.kinds.get(ancestor)
            if kind is None:
                continue
            for rule in getattr(kind, "rules", ()):
                line = getattr(rule, "line", None)
                if line is None:
                    continue
                unit = getattr(line, "unit", None)
                if unit is not None and unit is not compiler.main and unit not in compiler.main.uses:
                    continue
                key = (ancestor, id(line))
                if key not in seen_rules:
                    seen_rules.add(key)
                    rules.append((ancestor, rule))

    mutated_with_ancestors = set()
    for kind_name in mutated_kinds:
        mutated_with_ancestors.update(compiler.ancestors(kind_name))
    reactions = []
    seen_reactions = set()
    for entry in getattr(compiler, "reactions_sym", ()):
        if not isinstance(entry, (tuple, list)) or len(entry) < 2:
            continue
        rkind, body_syms = entry[0], entry[1]
        if rkind not in mutated_with_ancestors:
            continue
        first_line = next((getattr(node, "line", None) for node in body_syms if getattr(node, "line", None) is not None), None)
        if first_line is None:
            continue
        unit = getattr(first_line, "unit", None)
        if unit is not None and unit is not compiler.main and unit not in compiler.main.uses:
            continue
        key = (rkind, id(first_line))
        if key not in seen_reactions:
            seen_reactions.add(key)
            reactions.append((rkind, first_line))

    failures = []
    recoveries = []
    seen_fail = set()
    seen_try = set()
    for current in [proc, *related]:
        for step in current.body or ():
            for node in _sym_nodes(getattr(step, "sym", None)):
                nname = type(node).__name__
                line = getattr(node, "line", None)
                if nname == "SFail" and line is not None and id(line) not in seen_fail:
                    seen_fail.add(id(line))
                    failures.append((current.verb, line))
                elif nname == "STry" and line is not None and id(line) not in seen_try:
                    seen_try.add(id(line))
                    recoveries.append((current.verb, line))

    return tuple(rules), tuple(reactions), tuple(failures), tuple(recoveries)


def _writes_private(compiler, node):
    if type(node).__name__ != "SAssign":
        return False
    if getattr(node, "target_kind", None) == "field":
        return _is_private_field(compiler, getattr(node, "thing_kind", None) or _field_kind(compiler, node), node.prop)
    binding = compiler.globals.names.get(node.target)
    return binding is not None and getattr(binding, "protected", False)


def _outer_parts(node):
    """The parts of a sentence itself, without the sentences in its block."""
    name = type(node).__name__
    if name == "SIf":
        return tuple(condition for condition, _ in node.branches)
    return tuple(value for value in vars(node).values()
                 if not (isinstance(value, (tuple, list)) and any(getattr(item, "line", None) is not None for item in value)))


def _private_source_line_ids(compiler, proc, related, rules):
    ids = {id(rule.line) for rule in rules if rule.has_private_dep}
    for current in [proc, *related]:
        private_locals = _private_locals(compiler, current)
        for step in current.body or ():
            for node in _sym_nodes(getattr(step, "sym", None)):
                line = getattr(node, "line", None)
                if line is None:
                    continue
                if (_writes_private(compiler, node)
                        or any(slot in private_locals for slot in _bound_slots(node))
                        or _expr_contains_private(compiler, _outer_parts(node), private_locals)):
                    ids.add(id(line))
                    if type(node).__name__ == "SIf":
                        ids.update(id(other) for other in _otherwise_lines(current.line))
        effects = getattr(current, "effects", None)
        if effects is not None:
            touched = [*effects.reads, *((key, line) for key, _, line in effects.changes)]
            ids.update(id(line) for key, line in touched if line is not None and _is_private_key(compiler, key))
    return ids


def _otherwise_lines(line):
    for child in line.children or ():
        if _line_text(child).strip().casefold().startswith("otherwise"):
            yield child
        yield from _otherwise_lines(child)


def _is_private_key(compiler, key):
    if key[0] == "field":
        return _is_private_field(compiler, key[1], key[2])
    return key[0] == "var" and getattr(key[1], "protected", False)


def _value_label(compiler, key):
    from .compiler import article

    if key[0] == "field" and key[2] != "*":
        return f"{key[1]}'s {key[2]}"
    if key[0] == "mark" and key[2] != "*":
        return f"whether {article(key[1])} is {key[2]}"
    if key[0] == "things":
        return f"which {compiler.kinds[key[1]].plural if key[1] in compiler.kinds else key[1]} there are"
    if key[0] == "var":
        name = getattr(key[1], "name", None)
        return name if name and not name.startswith("\0") else None
    return None


def _boundary_decisions(compiler, proc):
    output = []
    private_locals = _private_locals(compiler, proc)
    for step in proc.body or ():
        tree = getattr(step, "sym", None)
        if type(tree).__name__ != "SIf" or len(getattr(tree, "branches", ())) != 1:
            continue
        condition, branch = tree.branches[0]
        if _expr_contains_private(compiler, condition, private_locals):
            continue
        if type(condition).__name__ != "SCmp" or condition.op not in (">", ">=", "<", "<=", "==", "!="):
            continue
        if type(condition.right).__name__ != "SConst" or type(condition.left).__name__ not in ("SVar", "SField"):
            continue
        value = condition.right.value
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
            continue
        label = fmt(value, getattr(condition.right, "type_", ""))
        exact_true = {
            ">": False, ">=": True, "<": False, "<=": True, "==": True, "!=": False,
        }[condition.op]
        above_true = condition.op in (">", ">=", "!=")
        below_true = condition.op in ("<", "<=", "!=")
        actions = [node.line for node in branch if type(node).__name__ != "SReturn" and getattr(node, "line", None)]
        stop_lines = [node.line for node in branch if type(node).__name__ == "SReturn"
                      and getattr(node, "is_stop", False) and getattr(node, "line", None)]
        line = getattr(tree, "line", None)
        later = []
        for category, effect_line in _operation_lines(proc):
            if line is not None and getattr(effect_line, "number", 0) > line.number:
                later.append((category, effect_line))
        output.append({"line": line, "label": label, "exact_true": exact_true, "above_true": above_true,
                       "below_true": below_true,
                       "actions": actions, "stop_lines": stop_lines, "stops": bool(stop_lines),
                       "continues": not getattr(tree, "else_steps", ()),
                       "later": sorted(later, key=lambda item: getattr(item[1], "number", 0))})
    return output


def _limits(compiler, node, line):
    """Each (kind, property, value) that a condition compares with a fixed value, and its sentence."""
    if isinstance(node, (tuple, list)):
        for item in node:
            yield from _limits(compiler, item, line)
        return
    if not type(node).__name__.startswith("S") or not hasattr(node, "__dict__"):
        return
    line = getattr(node, "line", None) or line
    if type(node).__name__ == "SCmp" and type(node.left).__name__ == "SField" and type(node.right).__name__ == "SConst":
        yield (_field_kind(compiler, node.left), node.left.prop, node.right.value, node.right.type_), line
    for item in vars(node).values():
        yield from _limits(compiler, item, line)


def _repeated_limits(compiler, proc):
    """Sentences outside this verb that test one of its limits, and how many more the entry can't see."""
    wanted = {limit for step in proc.body or () for limit, _ in _limits(compiler, getattr(step, "sym", None), None)
              if limit[0] and not _is_private_field(compiler, *limit[:2])}
    found, hidden = {}, set()

    def look(symbol, line, visible, private):
        for limit, at in _limits(compiler, symbol, line):
            if limit in wanted and at is not None:
                if visible and not private(at):
                    found.setdefault(id(at), (limit, at))
                else:
                    hidden.add(id(at))

    for kind in compiler.kinds.values():
        for adjective in kind.adjectives.values():
            unit = adjective.unit
            visible = unit in (None, compiler.main) or unit in compiler.main.uses and unit.shares_name(adjective.name)
            look(adjective.sym, adjective.line, visible, lambda _: _expr_contains_private(compiler, adjective.sym))
        for rule in kind.rules:
            look(rule.sym, rule.line, True, lambda _: rule.has_private_dep)
    for other in compiler._all_procs():
        if other is proc or any(other is shape for shape in getattr(proc, "shapes", ())):
            continue
        withheld = _private_source_line_ids(compiler, other, (), ())
        for step in other.body or ():
            look(getattr(step, "sym", None), getattr(step, "line", None), _visible_from_entry(compiler, other),
                 lambda at: id(at) in withheld)
    return sorted(found.values(), key=lambda item: item[1].number), len(hidden)


def _revision_status(compiler, items):
    status = _source_status(items)
    if status != "current":
        return status
    for unit in (compiler.main, *compiler.chapters.values()):
        if unit.kind == "library":
            continue
        if not unit.path or not isinstance(getattr(unit, "source", None), str):
            return "unavailable"
        try:
            text = Path(unit.path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            return "unavailable"
        if text != unit.source.replace("\r\n", "\n").replace("\r", "\n"):
            return "stale"
    return "current"


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _current_source_digest(compiler):
    sources = []
    for unit in (compiler.main, *compiler.chapters.values()):
        if unit.kind == "library":
            continue
        if not unit.path:
            return None
        try:
            source = Path(unit.path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            return None
        if not isinstance(getattr(unit, "source", None), str):
            return None
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        compiled_source = unit.source.replace("\r\n", "\n").replace("\r", "\n")
        if source != compiled_source:
            return None
        label = getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>"
        sources.append((str(label), source))
    from . import _shown
    return _shown.digest(_canonical_json(sorted(sources)).encode("utf-8"), _shown.holds_private(compiler))


def _evidence_digest(proc, proof_evidence, declared_examples, scenario_evidence):
    def line_identity(line):
        unit = getattr(line, "unit", None)
        number, text = _source_position(line)
        return (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>",
                number, text.rstrip("\r\n"))

    evidence = {
        "decision": proc.verb,
        "proofs": [(status, line_identity(line)) for status, line in proof_evidence],
        "examples": [(line_identity(line), list(outcomes)) for line, outcomes in declared_examples],
        "scenarios": None if scenario_evidence is None else [
            (title, line_identity(line), list(outcomes)) for title, line, outcomes, _ in scenario_evidence
        ],
    }
    return _digest(evidence)


def _review_payload(review):
    return {key: review[key] for key in
            ("reviewer", "decision", "reviewed_at", "source_digest", "evidence_digest")}


def _sign_human_review(review, key):
    key = key.encode("utf-8") if isinstance(key, str) else key
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("A trusted review signing key must contain at least 32 bytes.")
    payload = _review_payload(review)
    signature = hmac.new(key, _canonical_json(payload).encode("utf-8"), hashlib.sha256).hexdigest()
    return {**payload, "signature": signature}


def _verified_human_reviews(reviews, trusted_reviewers, decision, source_digest, evidence_digest):
    valid = []
    rejected = 0
    if not isinstance(reviews, (tuple, list)) or not isinstance(trusted_reviewers, dict):
        return (), 1
    expected = {"reviewer", "decision", "reviewed_at", "source_digest", "evidence_digest", "signature"}
    for review in reviews:
        if type(review) is not dict or set(review) != expected:
            rejected += 1
            continue
        if any(not isinstance(review[key], str) or not review[key] for key in expected):
            rejected += 1
            continue
        reviewer = review["reviewer"]
        key = trusted_reviewers.get(reviewer)
        if not isinstance(key, (str, bytes)):
            rejected += 1
            continue
        key_bytes = key.encode("utf-8") if isinstance(key, str) else key
        if len(key_bytes) < 32 or review["decision"] != decision:
            rejected += 1
            continue
        if (source_digest is None or evidence_digest is None
                or review["source_digest"] != source_digest
                or review["evidence_digest"] != evidence_digest):
            rejected += 1
            continue
        expected_signature = hmac.new(
            key_bytes, _canonical_json(_review_payload(review)).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(review["signature"], expected_signature):
            rejected += 1
            continue
        valid.append(review)
    return tuple(valid), rejected


def _proc_is_public_safe(compiler, called, cache=None):
    if cache is None:
        cache = {}
    if id(called) in cache:
        return cache[id(called)]
    if (called is None or not _visible_from_entry(compiler, called)
            or getattr(called, "uses_opaque_verb", False)
            or getattr(called, "uses_contract_dispatch", False)
            or getattr(called, "protected_oracle", False)
            or getattr(called, "returns_protected", False)):
        cache[id(called)] = False
        return False
    effects = getattr(called, "actual_effects", None)
    if effects is None:
        effects = getattr(called, "direct_effects", None)
    if effects is None:
        cache[id(called)] = False
        return False
    if isinstance(effects, dict):
        categories = {str(category).casefold() for category, value in effects.items() if value}
    else:
        categories = {str(category).casefold() for category in effects}
    if not categories.issubset({"user", "state"}):
        cache[id(called)] = False
        return False
    cache[id(called)] = True
    return True


def _reaches_target_proc(compiler, start, target):
    if start is target or target in (getattr(start, "shapes", ()) or ()):
        return "direct"
    outgoing = defaultdict(list)
    for caller, callee, _, _ in getattr(compiler, "call_edges", ()):
        outgoing[id(caller)].append(callee)
    seen = {id(start)}
    pending = [start]
    cache = {}
    while pending:
        current = pending.pop(0)
        if not _proc_is_public_safe(compiler, current, cache):
            return None
        for shape in [current, *getattr(current, "shapes", ())]:
            for callee in outgoing.get(id(shape), ()):
                if callee is target or target in (getattr(callee, "shapes", ()) or ()):
                    return f"indirect via {start.verb}"
                if id(callee) not in seen:
                    seen.add(id(callee))
                    pending.append(callee)
    return None


def _public_scenario_expression(compiler, symbol, slots):
    allowed = {"SConst", "SVar", "SCmp", "SBin", "SNeg", "SBool", "SField"}
    nodes = tuple(_sym_nodes(symbol))
    if not nodes:
        return False
    for node in nodes:
        name = type(node).__name__
        if name not in allowed:
            return False
        if name == "SVar":
            binding = compiler.globals.names.get(node.slot)
            if binding is not None and getattr(binding, "protected", False):
                return False
            if node.slot not in slots and binding is None:
                return False
        elif name == "SField":
            kind_name = _field_kind(compiler, node)
            if kind_name is None or _is_private_field(compiler, kind_name, getattr(node, "prop", None)):
                return False
    return True


def _scenario_candidates(compiler, proc):
    scenarios = _scenarios(compiler)
    found = []
    safe_cache = {}
    for key, steps in scenarios.items():
        if not isinstance(key, tuple) or len(key) != 2 or not isinstance(steps, (tuple, list)):
            continue
        title = key[1]
        if not isinstance(title, str) or not title.strip():
            continue
        lines = [getattr(step, "line", None) for step in steps]
        lines = [line for line in lines if line is not None]
        if not lines or any(getattr(line, "unit", None) is not compiler.main for line in lines):
            continue
        calls = []
        slots = set()
        safe = True
        for step in steps:
            symbol = getattr(step, "sym", None)
            if symbol is None:
                safe = False
                break
            for node in _scenario_nodes(symbol):
                nname = type(node).__name__
                if nname == "SAssign":
                    if getattr(node, "target_kind", None) == "var":
                        binding = compiler.globals.names.get(node.target)
                        if binding is not None and getattr(binding, "protected", False):
                            safe = False
                            break
                        if not _public_scenario_expression(compiler, node.expr, slots):
                            safe = False
                            break
                        slots.add(node.target)
                    elif getattr(node, "target_kind", None) == "field":
                        kind_name = getattr(node, "thing_kind", None) or _field_kind(compiler, node)
                        if kind_name is None or _is_private_field(compiler, kind_name, getattr(node, "prop", None)):
                            safe = False
                            break
                        if not _public_scenario_expression(compiler, node.expr, slots):
                            safe = False
                            break
                    else:
                        safe = False
                        break
                elif nname == "SNoop" and any(
                        not _public_scenario_expression(compiler, expr, slots) for expr in getattr(node, "exprs", ())):
                    safe = False
                    break
                elif nname == "SIf" and any(
                        not _public_scenario_expression(compiler, condition, slots) for condition, _ in getattr(node, "branches", ())):
                    safe = False
                    break
                elif nname == "SCall":
                    called = getattr(node, "proc", None)
                    if not _proc_is_public_safe(compiler, called, safe_cache):
                        safe = False
                        break
                    if any(not _public_scenario_expression(compiler, arg, slots) for arg in getattr(node, "args", ())):
                        safe = False
                        break
                    calls.append(called)
                elif nname not in {"SConst", "SVar", "SCmp", "SBin", "SNeg", "SBool", "SNoop", "SIf", "SField"}:
                    safe = False
                    break
            if not safe:
                break
        if not safe:
            continue
        relation = None
        for called in calls:
            found_rel = _reaches_target_proc(compiler, called, proc)
            if found_rel == "direct":
                relation = "direct"
                break
            if found_rel is not None and relation is None:
                relation = found_rel
        if relation is None:
            continue
        if any(getattr(line, "unit", None) is not compiler.main for line in lines):
            continue
        found.append((title.strip(), tuple(lines), tuple(steps), relation))
    return tuple(found)


def _scenario_nodes(value, seen=None):
    if seen is None:
        seen = set()
    if value is None or id(value) in seen or isinstance(value, (str, int, float, bool, bytes)):
        return
    seen.add(id(value))
    if type(value).__name__.startswith("S"):
        yield value
        for key, item in vars(value).items():
            if key in {"proc", "line", "unit"}:
                continue
            yield from _scenario_nodes(item, seen)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _scenario_nodes(item, seen)


def _scenario_items(candidates):
    found = {}
    for _, lines, _, _ in candidates:
        for line in lines:
            unit = getattr(line, "unit", None)
            number, _ = _source_position(line)
            key = (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>", number)
            found.setdefault(key, line)
    return found


def _example_identity(line):
    from ._languages import remap_line_from_source_map
    unit = getattr(line, "unit", None)
    file_name = getattr(unit, "file", None) if getattr(unit, "kind", None) == "chapter" else None
    shown_line = remap_line_from_source_map(line)
    return file_name, shown_line.number, shown_line.text.strip()


def _run_scenario_observations(program, candidates):
    if not candidates:
        return ()
    from .compiler import Program
    observations = []
    for title, lines, steps, relation in candidates:
        try:
            scenario = Program([*program.steps, *steps], program.notes, program.compiler)
            results = scenario.test(seed=0)
            identities = set()
            for line in lines:
                if not getattr(line, "review_example_visible", False):
                    continue
                identities.add(_example_identity(line))
            outcomes = []
            for item in results:
                identity = (getattr(item, "file", None), getattr(item, "line", None),
                            getattr(item, "sentence", "").strip())
                if identity in identities and type(getattr(item, "held", None)) is bool:
                    outcomes.append(item.held)
            observations.append((title, lines[0], tuple(outcomes), relation))
        except Exception:
            return None
    return tuple(observations)




def _public_expression(symbol, slots):
    allowed = {"SConst", "SVar", "SCmp", "SBin", "SNeg", "SBool"}
    nodes = tuple(_sym_nodes(symbol))
    if not nodes:
        return False
    return all(type(node).__name__ in allowed and
               (type(node).__name__ != "SVar" or node.slot in slots) for node in nodes)


def _public_example_execution(program, proc):
    public_slots = set()
    called = False
    for step in program.steps:
        symbol = getattr(step, "sym", None)
        if type(symbol).__name__ == "SAssign" and symbol.target_kind == "var":
            binding = program.compiler.globals.names.get(symbol.target)
            if binding is None or binding.protected or not _public_expression(symbol.expr, public_slots):
                return False
            public_slots.add(symbol.target)
        elif type(symbol).__name__ == "SCall" and symbol.proc is proc:
            if any(not _public_expression(arg, public_slots) for arg in symbol.args):
                return False
            called = True
        else:
            return False
    if not called or not proc.body:
        return False
    slots = public_slots | {parameter.name for parameter in proc.params}

    def public_steps(steps):
        for step in steps:
            symbol = getattr(step, "sym", step)
            if type(symbol).__name__ == "SNoop":
                if any(not _public_expression(expr, slots) for expr in symbol.exprs):
                    return False
            elif type(symbol).__name__ == "SIf":
                if any(not _public_expression(condition, slots) or not public_steps(branch)
                       for condition, branch in symbol.branches):
                    return False
                if not public_steps(symbol.else_steps):
                    return False
            else:
                return False
        return True

    return public_steps(proc.body)


def _examples(program, proc, source_status):
    if source_status != "current" or not _visible_from_entry(program.compiler, proc):
        return ()
    from .runtime import Example
    examples = []
    observations = getattr(program, "_review_example_results", ()) if _public_example_execution(program, proc) else ()
    if not isinstance(observations, tuple):
        observations = ()
    for (_, _), line in sorted(_lines_for(proc).items()):
        if not getattr(line, "review_example_visible", False):
            continue
        identity = _example_identity(line)
        same_identity = []
        for candidate in getattr(program.compiler, "review_example_lines", ()):
            if _example_identity(candidate) == identity:
                same_identity.append(candidate)
        matches = []
        if len(same_identity) != 1 or same_identity[0] is not line:
            examples.append((line, ()))
            continue
        for item, saved in observations:
            if type(item) is not Example or not isinstance(saved, tuple) or len(saved) != 5:
                continue
            current = (item.file, item.line, item.sentence, item.held, item.fact)
            if current != saved or type(item.held) is not bool:
                continue
            if current[:3] == identity:
                matches.append(item.held)
        examples.append((line, tuple(matches)))
    return tuple(examples)


_SECTION_ORDER = (
    "Steps", "Declared purpose", "Boundary consequences", "Decision branches (in execution order)",
    "Where else these limits are written", "Applicable rules, reactions, and possible failures", "Recorded effects and calls", "Compiler-recognized conditions",
    "Named scenario evidence", "Declared examples", "Compiler proof evidence", "Values read and changed",
    "Source lines and spans", "Human review attribution",
)


def _in_reading_order(body):
    """The sections that say something in the order a reader needs them, then what is not recorded."""
    first = next(at for at, part in enumerate(body) if part.startswith("<h2>"))
    sections = {}
    for part in body[first:]:
        if part.startswith("<h2>"):
            title = part[4:-5]
            sections[title] = []
        else:
            sections[title].append(part)
    said = {title: parts for title, parts in sections.items() if not all(part.startswith("<p>No ") for part in parts)}
    out = body[:first]
    for title in _SECTION_ORDER:
        if title in said:
            out += [f"<h2>{title}</h2>", *said[title]]
    absent = [title for title in _SECTION_ORDER if title in sections and title not in said]
    if absent:
        out += ["<h2>Not recorded</h2>", "<ul>",
                *(f"<li>{title}: {' '.join(part[3:-4] for part in sections[title])}</li>" for title in absent), "</ul>"]
    return out


def _listing(items, file_name, withheld, notes):
    """Source sentences as a numbered listing, with a gap wherever sentences are left out."""
    out, last = [], None
    for (source_file, number), line in items:
        loc = _location(line, source_file, number)
        if last is None or last[0] != source_file or number > last[1] + 1:
            out.append(("</div>" if out else "") + f'<div class="listing"><div class="label">{escape(loc.rsplit(":", 1)[0])}</div>')
        last = source_file, number
        reason = withheld(line)
        text = f"<em>{escape(reason)}</em>" if reason else escape(_line_text(line))
        out.append(f'<div class="line" id="source-{escape(loc, quote=True)}"><span title="{escape(loc, quote=True)}">'
                   f"{escape(loc.rsplit(':', 1)[1])}</span><code>{text}</code>{notes(line)}</div>")
    return [*out, "</div>"] if out else out


def render_decision(program, name, *, human_reviews=(), trusted_reviewers=None) -> str:
    """Render a read-only, source-linked review of one visible compiled verb."""
    proc = _proc_for(program, name)
    compiler = program.compiler
    related = _related_procs(compiler, proc)
    intent = _intent_for(compiler, proc)
    scenarios = _scenario_candidates(compiler, proc) if _visible_from_entry(compiler, proc) else ()
    applicable_rules, triggered_reactions, possible_failures, recovery_blocks = _applicable_rules_reactions_failures(
        compiler, proc, related
    )
    extra_rule_items = {}
    for _, rule in applicable_rules:
        rule_line = rule.line
        unit = getattr(rule_line, "unit", None)
        num, _ = _source_position(rule_line)
        extra_rule_items.setdefault((getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>", num), rule_line)
    for _, reaction_line in triggered_reactions:
        unit = getattr(reaction_line, "unit", None)
        num, _ = _source_position(reaction_line)
        extra_rule_items.setdefault((getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>", num), reaction_line)
    repeated_limits, unseen_limits = _repeated_limits(compiler, proc)
    for _, line in repeated_limits:
        unit = getattr(line, "unit", None)
        extra_rule_items.setdefault((getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>", _source_position(line)[0]), line)
    core_items = [item for item in _source_lines(proc, related)
                  if getattr(item[1], "review_example_visible", True)]
    core_items = sorted({**dict(core_items), **extra_rule_items}.items(),
                        key=lambda item: (item[0][0].casefold(), item[0][1]))
    items = core_items
    scenario_items = _scenario_items(scenarios)
    items = sorted({**dict(items), **scenario_items}.items(),
                   key=lambda item: (item[0][0].casefold(), item[0][1]))
    reviewed = items
    if intent is not None and intent.line is not None:
        reviewed = [*items, ((getattr(getattr(intent.line, "unit", None), "file", None)
                                 or getattr(getattr(intent.line, "unit", None), "name", None) or "<entry>",
                                 _source_position(intent.line)[0]), intent.line)]
    source_status = _revision_status(compiler, reviewed)
    if source_status == "current" and reviewed is not items:
        items = sorted(reviewed, key=lambda item: (item[0][0].casefold(), item[0][1]))
    proof_evidence = _proof_evidence(compiler, proc, items, source_status)
    declared_examples = _examples(program, proc, source_status)
    scenario_evidence = _run_scenario_observations(program, scenarios) if source_status == "current" else ()
    source_digest = _current_source_digest(compiler) if source_status == "current" else None
    evidence_digest = (_evidence_digest(proc, proof_evidence, declared_examples, scenario_evidence)
                       if source_status == "current" else None)
    human_reviews, rejected_reviews = _verified_human_reviews(
        human_reviews, trusted_reviewers or {}, proc.verb, source_digest, evidence_digest
    )
    has_observations = any(outcomes for _, outcomes in declared_examples)
    call_lines = defaultdict(list)
    visible_callers = [proc, *related]
    for caller, callee, _, line in getattr(compiler, "call_edges", ()):
        if any(caller is visible or any(caller is shape for shape in getattr(visible, "shapes", ()))
               for visible in visible_callers):
            call_lines[id(line)].append((callee.verb, line))

    file_name = getattr(getattr(proc, "unit", None), "file", None) or "<entry>"
    heading = _line_text(proc.line).strip()
    body = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Decision review: {escape(proc.verb)}</title>",
        "<style>body{font:16px/1.5 system-ui,sans-serif;max-width:64rem;margin:2rem auto;padding:0 1rem;color:#17202a}"
        "details{border:1px solid #ccd3d8;border-radius:.4rem;padding:.65rem;margin:.7rem 0}"
        "summary{cursor:pointer;font-weight:650}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7f8;"
        "padding:.7rem;border-radius:.3rem}.listing{background:#f5f7f8;border-radius:.3rem;padding:.5rem .7rem;margin:.7rem 0}"
        ".line{display:flex;gap:.8rem}.line span{color:#415563;min-width:2.6rem;text-align:right;font:14px/1.7 ui-monospace,monospace}"
        ".line code{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.7 ui-monospace,monospace}.line small{color:#415563}"
        ".line:target{background:#fbe9b0}.label{color:#415563;font-size:.9rem}.alert{color:#8a2c0d;font-weight:650}</style>",
        "</head><body>",
        f"<h1>Decision review: {escape(proc.verb)}</h1>",
        f'<p class="label">Compiled entry: {escape(file_name)} · source heading: {escape(heading)}</p>',
        "<p>The view shows compiled source and compiler-recorded relationships. It does not infer a business intent or claim that examples prove every outcome.</p>",
    ]
    if source_status == "stale":
        body.append('<p class="alert">Stale source detected. The program or a chapter has changed. Recompile before relying on this view.</p>')
    elif source_status == "current":
        if has_observations:
            body.append('<p class="label">Displayed lines match the current source files. Verified example observations are listed below.</p>')
        elif proof_evidence:
            body.append('<p class="label">Displayed lines match the current source files. Proof statuses below come from this compiled program and link to current source.</p>')
        else:
            body.append('<p class="label">Displayed lines match the current source files. No test, proof, or human review result is attached to this view.</p>')
    else:
        body.append('<p class="alert">Source freshness cannot be checked because the compiled lines have no readable on-disk source. This view shows the compiled program. No test or proof result is attached.</p>')

    body.append("<h2>Human review attribution</h2>")
    if source_status != "current":
        body.append('<p class="alert">Human reviews are withheld because the source is stale or unavailable.</p>')
    elif source_digest is None or evidence_digest is None:
        body.append('<p class="alert">Human reviews are withheld because a current source or evidence digest could not be established.</p>')
    else:
        body.append(f'<p>Source digest: <code>{source_digest}</code> · Evidence digest: <code>{evidence_digest}</code></p>')
    if source_status == "current" and source_digest is not None and evidence_digest is not None and human_reviews:
        body.append('<p class="label">Each attribution has a valid signature from a configured trusted reviewer and matches the current source and evidence digests.</p><ul>')
        for review in human_reviews:
            body.append(f'<li>{escape(review["reviewer"])} · reviewed {escape(review["reviewed_at"])}</li>')
        body.append("</ul>")
    elif source_status == "current" and source_digest is not None and evidence_digest is not None:
        body.append("<p>No verified human review attribution is attached.</p>")
    if rejected_reviews:
        body.append(f'<p class="alert">{rejected_reviews} review entr{"y was" if rejected_reviews == 1 else "ies were"} rejected because its signature, reviewer trust, decision, or source/evidence digest did not verify.</p>')

    body.append("<h2>Declared purpose</h2>")
    if intent is not None and source_status == "current":
        loc = _location(intent.line, getattr(getattr(intent.line, "unit", None), "file", None) or file_name,
                        getattr(intent.line, "number", 0))
        body.append(f'<p>{escape(intent.purpose)} · compiled declaration at '
                    f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>.</p>')
    elif intent is None:
        body.append("<p>No visible compiled purpose is declared for this verb.</p>")
    else:
        body.append('<p class="alert">A compiled purpose exists, but its source is stale or unavailable; the purpose is withheld.</p>')

    body.append("<h2>Compiler proof evidence</h2>")
    if source_status != "current":
        body.append('<p class="alert">Proof results are withheld because the compiled source is stale or unavailable.</p>')
    elif proof_evidence:
        body.append('<p class="label">These statuses are compiler results attached to this verb and exact current source lines. They describe only the linked proof obligations.</p><ul>')
        for status, proof_line in proof_evidence:
            loc = _location(proof_line, getattr(getattr(proof_line, "unit", None), "file", None) or file_name,
                            getattr(proof_line, "number", 0))
            body.append(f'<li>{escape(status)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    else:
        body.append("<p>No verb-owned compiler proof results are attached to this compiled program.</p>")

    body.append("<h2>Declared examples</h2>")
    if source_status != "current":
        body.append('<p class="alert">Examples are withheld because the compiled source is stale or unavailable.</p>')
    elif not declared_examples:
        body.append("<p>No visible verb-owned examples are available.</p>")
    else:
        body.append('<p class="label">Observed results are from a completed test of this compiled program, not universal guarantees.</p><ul>')
        for example_line, outcomes in declared_examples:
            loc = _location(example_line, getattr(getattr(example_line, "unit", None), "file", None) or file_name,
                            getattr(example_line, "number", 0))
            if not outcomes:
                status = "Declared; no verified observation"
            elif all(outcomes):
                status = "Observed: held"
            elif not any(outcomes):
                status = "Observed: did not hold"
            else:
                status = "Observed: held and did not hold on different evaluations"
            body.append(f'<li>{escape(status)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")

    body.append("<h2>Named scenario evidence</h2>")
    if source_status != "current":
        body.append('<p class="alert">Named scenario evidence is withheld because the compiled source is stale or unavailable.</p>')
    elif scenario_evidence is None:
        body.append('<p class="alert">A named scenario could not be attached because its simulated run did not complete; no scenario result is shown.</p>')
    elif scenario_evidence:
        body.append('<p class="label">Each result is an observation from one simulated run of a visible named scenario with public inputs and known effects. It is not a guarantee for other inputs or runs.</p><ul>')
        for title, scenario_line, outcomes, relation in scenario_evidence:
            source_file = getattr(getattr(scenario_line, "unit", None), "file", None) or file_name
            loc = _location(scenario_line, source_file, getattr(scenario_line, "number", 0))
            link = f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>'
            tag = "" if relation == "direct" else f" ({escape(relation)})"
            if not outcomes:
                status = f"Completed{tag} with no declared assertions"
            elif all(outcomes):
                status = f"Observed{tag}: {len(outcomes)} declared assertion{'s' if len(outcomes) != 1 else ''} held"
            else:
                held = sum(outcomes)
                status = f"Observed{tag}: {held} of {len(outcomes)} declared assertions held"
            body.append(f'<li>{escape(title)} · {status} · {link}</li>')
        body.append("</ul>")
    else:
        body.append("<p>No visible named scenario with public inputs and known effects reaches this verb. Private inputs, opaque or contract-dispatched behavior, and external effects are not attached.</p>")

    private_source_ids = _private_source_line_ids(compiler, proc, related, [rule for _, rule in applicable_rules])

    def shown_action(action):
        return "a step with private details" if id(action) in private_source_ids else _line_text(action).strip().rstrip(".")

    decisions = _boundary_decisions(compiler, proc)
    body.append("<h2>Boundary consequences</h2>")
    if decisions:
        body.append('<p class="label">Mechanically derived from the compiled comparison and its branch steps. These are local path outcomes, not a proof of every possible program run.</p>')
        for decision in decisions:
            line = decision["line"]
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            href = f'#source-{escape(loc, quote=True)}'
            exact = "true" if decision["exact_true"] else "false"
            above = "true" if decision["above_true"] else "false"
            below = "true" if decision["below_true"] else "false"
            asked = "A private condition" if id(line) in private_source_ids else _line_text(line).strip()
            body.append(f'<p><code>{escape(asked)}</code><br><strong>At exactly {escape(decision["label"])}</strong>, this condition is {exact} '
                        f'(<a href="{href}">{escape(loc)}</a>).')
            body.append(f'<br><strong>Below {escape(decision["label"])}</strong>, this condition is {below}.')
            body.append(f'<br><strong>Above {escape(decision["label"])}</strong>, this condition is {above}.')
            branch_links = []
            for action in decision["actions"]:
                action_loc = _location(action, getattr(getattr(action, "unit", None), "file", None) or file_name,
                                       getattr(action, "number", 0))
                written = shown_action(action)
                branch_links.append(f'<a href="#source-{escape(action_loc, quote=True)}">{escape(written)}</a>')
            if branch_links:
                body.append("When true, the branch runs " + " then ".join(branch_links) + ".")
            if decision["stops"]:
                stop = decision["stop_lines"][0]
                stop_loc = _location(stop, getattr(getattr(stop, "unit", None), "file", None) or file_name,
                                     getattr(stop, "number", 0))
                body.append(f'That path stops the verb at <a href="#source-{escape(stop_loc, quote=True)}">{escape(stop_loc)}</a>.')
                later = [(category, effect_line) for category, effect_line in decision["later"]
                         if getattr(getattr(effect_line, "unit", None), "kind", None) != "library"]
                if later:
                    cites = []
                    for category, effect_line in later:
                        effect_loc = _location(effect_line, getattr(getattr(effect_line, "unit", None), "file", None) or file_name,
                                               getattr(effect_line, "number", 0))
                        cites.append(f'{escape(category)} at <a href="#source-{escape(effect_loc, quote=True)}">{escape(effect_loc)}</a>')
                    body.append("Later compiler-recorded operations in this verb are skipped on that path: " + ", ".join(cites) + ".")
            else:
                body.append("No unconditional Stop in the true branch was established; later behavior remains unresolved here.")
            if decision["continues"]:
                body.append("When false, there is no else branch, so execution continues after this check.")
            else:
                body.append("An else branch exists; its specific consequences are shown only in the source below.")
            body.append("</p>")
    else:
        body.append("<p>No simple literal comparison is available for a mechanically derived boundary summary. Follow the source below.</p>")

    if repeated_limits or unseen_limits:
        body.append("<h2>Where else these limits are written</h2>")
        body.append("<p>These sentences test the same limit. If the limit changes, check whether they must change too.</p><ul>")
        for (kind_name, prop_name, value, type_), line in repeated_limits:
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name, getattr(line, "number", 0))
            body.append(f'<li>{escape(kind_name)}&#x27;s {escape(prop_name)} and {escape(fmt(value, type_))}: '
                        f'<a href="#source-{escape(loc, quote=True)}">{escape(_line_text(line).strip())}</a> · {escape(loc)}</li>')
        if unseen_limits:
            body.append(f"<li>{unseen_limits} more in sentences that this entry can't see.</li>")
        body.append("</ul>")

    ordered_flow = _ordered_decision_flow(compiler, proc)
    body.append("<h2>Decision branches (in execution order)</h2>")
    if ordered_flow:
        body.append('<p class="label">Mechanically derived from the compiled checks in execution order. Expand a check to inspect constituent conditions, cross-branch dependencies, and branch actions.</p>')
        for idx, entry in enumerate(ordered_flow, 1):
            line = entry["line"]
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            has_priv = id(line) in private_source_ids or any(b["has_private"] for b in entry["branches"])
            summary_text = "Private condition (details withheld)" if has_priv else _line_text(line).strip()
            body.append(f'<details open><summary>Check {idx}: {escape(summary_text)} · {escape(loc)}</summary>')
            body.append(f'<p>Source: <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></p>')
            for branch in entry["branches"]:
                if branch["has_private"]:
                    body.append("<p>This branch tests a private or confidential value; condition details are withheld.</p>")
                elif branch["parts"]:
                    join_word = "all of" if branch["op"] == "and" else "any of"
                    parts_html = "; ".join(escape(p) for p in branch["parts"])
                    body.append(f"<p>Requires {join_word}: {parts_html}.</p>")
                for (kind_name, prop_name), writers in branch["dependencies"]:
                    cites = []
                    seen_cite = set()
                    for wverb, wline, gline in writers:
                        if wline is None:
                            continue
                        wloc = _location(wline, getattr(getattr(wline, "unit", None), "file", None) or file_name,
                                         getattr(wline, "number", 0))
                        gloc = None
                        if gline is not None and gline is not wline:
                            gloc = _location(gline, getattr(getattr(gline, "unit", None), "file", None) or file_name,
                                             getattr(gline, "number", 0))
                        ckey = (wverb, wloc, gloc)
                        if ckey in seen_cite:
                            continue
                        seen_cite.add(ckey)
                        cite = f'{escape(wverb)} at <a href="#source-{escape(wloc, quote=True)}">{escape(wloc)}</a>'
                        if gloc is not None:
                            cite += f' (guarded at <a href="#source-{escape(gloc, quote=True)}">{escape(gloc)}</a>)'
                        cites.append(cite)
                    if cites:
                        body.append(
                            f'<p class="alert">Depends on <strong>{escape(kind_name)}&#x27;s {escape(prop_name)}</strong>, '
                            f'which an earlier step may change in {", ".join(cites)}; the outcome depends on that step.</p>'
                        )
                if branch["actions"]:
                    alinks = []
                    for act in branch["actions"]:
                        aloc = _location(act, getattr(getattr(act, "unit", None), "file", None) or file_name,
                                         getattr(act, "number", 0))
                        alinks.append(f'<a href="#source-{escape(aloc, quote=True)}">{escape(shown_action(act))}</a>')
                    body.append("<p>When true, runs: " + "; ".join(alinks) + ".</p>")
                if branch["stops"]:
                    body.append("<p>Stops this verb on this path.</p>")
                if branch["fails"]:
                    body.append("<p>May fail on this path.</p>")
            if entry["else_actions"]:
                elinks = []
                for act in entry["else_actions"]:
                    aloc = _location(act, getattr(getattr(act, "unit", None), "file", None) or file_name,
                                     getattr(act, "number", 0))
                    elinks.append(f'<a href="#source-{escape(aloc, quote=True)}">{escape(shown_action(act))}</a>')
                body.append("<p>Otherwise runs: " + "; ".join(elinks) + ".</p>")
            body.append("</details>")
    else:
        body.append("<p>No top-level conditional branches are recorded in this verb.</p>")

    reads_list, changes_list, private_reads, private_changes = _values_read_and_changed(compiler, proc, related)
    body.append("<h2>Values read and changed</h2>")
    body.append('<p class="label">Public fields and variables recorded by the compiler. Private or confidential values are withheld.</p>')
    if private_reads or private_changes:
        body.append('<p class="alert">Private or confidential data is accessed by this verb; private field names and values are withheld.</p>')
    if reads_list:
        body.append("<details><summary>Values read</summary><ul>")
        for (label, scope_label), rlines in reads_list:
            links = []
            for rline in sorted(rlines, key=lambda item: getattr(item, "number", 0)):
                if rline is None:
                    continue
                rloc = _location(rline, getattr(getattr(rline, "unit", None), "file", None) or file_name,
                                 getattr(rline, "number", 0))
                links.append(f'<a href="#source-{escape(rloc, quote=True)}">{escape(rloc)}</a>')
            where = f" ({escape(scope_label)})" if scope_label != "direct" else ""
            body.append(f'<li><strong>{escape(label)}</strong>{where}' + (f' · {", ".join(links)}' if links else "") + "</li>")
        body.append("</ul></details>")
    elif not private_reads:
        body.append("<p>No public field or variable reads are recorded.</p>")
    if changes_list:
        body.append("<details><summary>Values changed</summary><ul>")
        for (label, scope_label), clines in changes_list:
            links = []
            for cline in sorted(clines, key=lambda item: getattr(item, "number", 0)):
                if cline is None:
                    continue
                cloc = _location(cline, getattr(getattr(cline, "unit", None), "file", None) or file_name,
                                 getattr(cline, "number", 0))
                links.append(f'<a href="#source-{escape(cloc, quote=True)}">{escape(cloc)}</a>')
            where = f" ({escape(scope_label)})" if scope_label != "direct" else ""
            body.append(f'<li><strong>{escape(label)}</strong>{where}' + (f' · {", ".join(links)}' if links else "") + "</li>")
        body.append("</ul></details>")
    elif not private_changes:
        body.append("<p>No public field or variable changes are recorded.</p>")

    body.append("<h2>Applicable rules, reactions, and possible failures</h2>")
    if applicable_rules:
        body.append("<details><summary>Applicable kind rules</summary><ul>")
        for kind_name, rule in applicable_rules:
            rline = rule.line
            rule_text = "A rule about a private property (details withheld)" if rule.has_private_dep else rule.text
            rloc = _location(rline, getattr(getattr(rline, "unit", None), "file", None) or file_name,
                             getattr(rline, "number", 0))
            body.append(f'<li>{escape(kind_name)}: {escape(rule_text)} · <a href="#source-{escape(rloc, quote=True)}">{escape(rloc)}</a></li>')
        body.append("</ul></details>")
    else:
        body.append("<p>No visible kind rules apply to this verb&#x27;s inputs or changed kinds.</p>")
    if triggered_reactions:
        body.append("<details><summary>Reactions on changed kinds</summary><ul>")
        for rkind, rline in triggered_reactions:
            rloc = _location(rline, getattr(getattr(rline, "unit", None), "file", None) or file_name,
                             getattr(rline, "number", 0))
            body.append(f'<li>Reaction on {escape(rkind)} · <a href="#source-{escape(rloc, quote=True)}">{escape(rloc)}</a></li>')
        body.append("</ul></details>")
    if possible_failures or recovery_blocks:
        body.append("<details><summary>Possible failures and recovery blocks</summary><ul>")
        for fverb, fline in possible_failures:
            floc = _location(fline, getattr(getattr(fline, "unit", None), "file", None) or file_name,
                             getattr(fline, "number", 0))
            body.append(f'<li>Explicit failure in {escape(fverb)} · <a href="#source-{escape(floc, quote=True)}">{escape(floc)}</a></li>')
        for rverb, rline in recovery_blocks:
            rloc = _location(rline, getattr(getattr(rline, "unit", None), "file", None) or file_name,
                             getattr(rline, "number", 0))
            body.append(f'<li>Failure recovery block in {escape(rverb)} · <a href="#source-{escape(rloc, quote=True)}">{escape(rloc)}</a></li>')
        body.append("</ul></details>")
    elif getattr(proc, "never_fails_line", None) is not None:
        nline = proc.never_fails_line
        nloc = _location(nline, getattr(getattr(nline, "unit", None), "file", None) or file_name,
                         getattr(nline, "number", 0))
        body.append(f'<p>Declared never to fail at <a href="#source-{escape(nloc, quote=True)}">{escape(nloc)}</a>.</p>')
    else:
        body.append("<p>No explicit failure or recovery blocks are recorded in this verb or its visible callees.</p>")

    contracts = []
    for label, attr in (("Precondition", "pre_line"), ("Failure condition", "fail_line"),
                        ("Postcondition", "post_line"), ("Declared changes", "changes_line"),
                        ("Never fails", "never_fails_line"), ("No external effects", "no_external_line")):
        line = getattr(proc, attr, None)
        if line is not None:
            contracts.append((label, line))
    body.append("<h2>Compiler-recognized conditions</h2>")
    if contracts:
        body.append("<ul>")
        for label, line in contracts:
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            body.append(f'<li>{escape(label)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    else:
        body.append("<p>No separately declared precondition, failure condition, postcondition, or effect bound is recorded for this verb.</p>")

    effects = _effects(proc)
    body.append("<h2>Recorded effects and calls</h2>")
    if effects:
        body.append("<p>Compiler effect categories: " + ", ".join(escape(item) for item in effects) + ".</p>")
    else:
        body.append("<p>No effect categories are available on this compiled verb.</p>")
    external = _operation_lines(proc)
    if external:
        body.append("<p>Compiler-recorded operations, in source order:</p><ul>")
        for category, line in sorted(external, key=lambda entry: getattr(entry[1], "number", 0)):
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            body.append(f'<li>{escape(category)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    elif getattr(proc, "uses_opaque_verb", False) or getattr(proc, "uses_contract_dispatch", False):
        body.append("<p class=\"alert\">Opaque or contract-dispatched behavior is recorded, but this compiler did not attach a source location.</p>")
    if call_lines:
        body.append("<ol>")
        ordered_calls = sorted((entry for values in call_lines.values() for entry in values),
                               key=lambda entry: getattr(entry[1], "number", 0))
        for called, line in ordered_calls:
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            edge = next((edge for edge in compiler.call_edges if edge[3] is line and edge[1].verb == called), None)
            callee = edge[1] if edge else None
            if callee is not None and _visible_from_entry(compiler, callee):
                target = _location(callee.line, getattr(getattr(callee, "unit", None), "file", None) or file_name,
                                   getattr(callee.line, "number", 0))
                body.append(f'<li>Calls <strong>{escape(called)}</strong> at '
                            f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>; open its shared definition at '
                            f'<a href="#source-{escape(target, quote=True)}">{escape(target)}</a>.</li>')
            else:
                body.append(f'<li>Calls a procedure whose source is not shared with this entry at '
                            f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>.</li>')
        body.append("</ol>")
    else:
        body.append("<p>No statically recorded verb-call edges are available. Calls or effects expressed through opaque or external facilities may need separate review.</p>")
    if getattr(proc, "uses_opaque_verb", False) or getattr(proc, "uses_contract_dispatch", False):
        body.append("<p class=\"alert\">This verb uses opaque or contract-dispatched behavior; inspect the source and linked contracts.</p>")

    scenario_source_ids = {id(line) for line in scenario_items.values()}
    core_source_ids = {id(line) for _, line in core_items}

    def withheld(line):
        if id(line) in scenario_source_ids and id(line) not in core_source_ids:
            return "Scenario source is omitted from this view."
        if id(line) in private_source_ids:
            return "Source line withheld because it accesses a private or confidential value."
        return None

    def notes(line):
        return "<small>calls a verb</small>" if id(line) in call_lines else ""

    own = dict(_source_lines(proc))
    body.append("<h2>Steps</h2>")
    body += _listing([item for item in items if item[0] in own], file_name, withheld, notes) or [
        "<p>No source lines are attached to this compiled verb.</p>"]
    body.append("<h2>Source lines and spans</h2>")
    others = [item for item in items if item[0] not in own]
    if others:
        body.append("<p>Other sentences that these steps use, with their line numbers. Source from called procedures is included only when the entry can see that procedure.</p>")
    body += _listing(others, file_name, withheld, notes) or ["<p>No other source sentences are used.</p>"]
    body = _in_reading_order(body)
    body.extend(("</body></html>", ""))
    return "\n".join(body)
