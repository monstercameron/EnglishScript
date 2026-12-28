"""The kinds, rules and helper verbs a rewritable verb is proved against."""
from __future__ import annotations

import re
import textwrap

_PLAIN_TYPES = frozenset({"number", "money", "percent", "time", "date", "text", "yes or no"})


def _block_text(line) -> str:
    output = []

    def visit(entry):
        output.append(entry.text)
        for child in entry.children or ():
            visit(child)

    visit(line)
    return "\n".join(output)


def _refuse(message):
    raise ValueError(message)


def _kinds_and_types(compiler, proc, extra_procs=()):
    from .compiler import base

    waiting = [param.type for param in proc.params]
    if proc.return_type is not None:
        waiting.append(proc.return_type)
    for target in proc.changes_only or ():
        if target[0] != "field":
            _refuse("A rewritable verb may change only stored properties of things.")
        waiting.append(target[1])
    for helper in extra_procs:
        for param in helper.params:
            waiting.append(param.type)
        if helper.return_type is not None:
            waiting.append(helper.return_type)
        for target in helper.changes_only or ():
            if target[0] == "field":
                waiting.append(target[1])
    kinds, types = {}, {}
    while waiting:
        name = base(waiting.pop())
        if name in kinds or name in types or name in _PLAIN_TYPES or name in compiler.currencies:
            continue
        if name in compiler.kinds:
            kinds[name] = compiler.kinds[name]
            waiting.extend(kinds[name].fields.values())
        elif name in compiler.choice_sets:
            types[name] = compiler.choice_sets[name]
        elif name in compiler.refinements:
            types[name] = compiler.refinements[name]
            waiting.append(types[name].parent or types[name].base_type)
        else:
            _refuse(f'A rewritable verb cannot use "{compiler.type_text(name)}" yet.')
    return kinds, types


def _check_kind(compiler, kind):
    from .compiler import article

    unsupported = (
        (kind.parent is not None or kind.children, "belongs to a family of kinds"),
        (kind.private_fields, "has private properties"),
        (kind.permanent_fields, "has permanent properties"),
        (kind.history_rules, "has rules about its past"),
        (kind.kept, "has values that a Keep sentence sets"),
        (kind.components, "has parts"),
        (kind.is_record, "is a record"),
        (kind.name in compiler.kind_lifecycles, "has a lifecycle"),
        (any(rule.kind == kind.name for rule in compiler.unique_rules), "has a rule about unique values"),
        (any(name == kind.name for name, _ in compiler.linked_kind_fields), "has linked properties"),
        (any(rule.global_deps for rule in kind.rules), "has a rule about a named value"),
    )
    for present, reason in unsupported:
        if present:
            _refuse(f'A rewritable verb cannot change stored values yet when {article(kind.word)} {reason}.')


def _check_reactions(compiler, proc):
    from .compiler import Effects

    changes = Effects()
    changes.changes = [(("field", target[1], target[2], None), "set", None) for target in proc.changes_only]
    if compiler.has_keeps_or_settled or len(compiler.with_reactions(changes).changes) != len(changes.changes):
        _refuse('A rewritable verb cannot change values that a "Whenever" or "Keep" sentence follows.')
    if any(reacting in {target[1] for target in proc.changes_only} for reacting, _ in compiler.reaction_effects):
        _refuse('A rewritable verb cannot change values that a "Whenever" or "Keep" sentence follows.')
    changed = {(target[1], target[2]) for target in proc.changes_only}
    if any(changed & set(adjective.field_deps)
           for _, _, adjectives in compiler.reaction_integrity_records for adjective in adjectives):
        _refuse('A rewritable verb cannot change values that a "Whenever" or "Keep" sentence follows.')


def _shape(kind):
    return (
        dict(kind.fields), kind.parent, frozenset(kind.private_fields), frozenset(kind.permanent_fields),
        frozenset(kind.starts), frozenset(name for name, _ in kind.adjectives.every()),
        tuple(rule.text for rule in kind.rules), kind.present_together,
    )


def _mentions_verb(text: str, verb: str) -> bool:
    if not text or not verb:
        return False
    pattern = r"(?<![a-z0-9_])" + re.escape(verb.lower()) + r"(?![a-z0-9_])"
    return re.search(pattern, text.lower()) is not None


def _helper_body_lines(helper, active_bodies=None) -> list[str]:
    if active_bodies and helper.verb in active_bodies:
        raw = textwrap.dedent(active_bodies[helper.verb]).strip("\r\n")
        return [f"  {ln.rstrip()}" for ln in raw.splitlines() if ln.strip()]
    contract_ids = {
        id(line)
        for _, line in (
            *getattr(helper, "pre_clauses", ()),
            *getattr(helper, "post_clauses", ()),
            *getattr(helper, "fail_clauses", ()),
        )
    }
    for attr in (
        "changes_line", "never_fails_line", "no_external_line", "rewritable_line",
        "pre_line", "post_line", "fail_line", "decreases_line",
    ):
        ln = getattr(helper, attr, None)
        if ln is not None:
            contract_ids.add(id(ln))

    out = []

    def walk(line):
        for child in sorted(getattr(line, "children", ()) or (), key=lambda item: item.number):
            if id(child) not in contract_ids:
                out.append(child.text)
            walk(child)

    walk(helper.line)
    return out


def _derive_pure_summary(body_lines: list[str], existing_posts: set[str]) -> list[str]:
    stripped = [ln.strip() for ln in body_lines if ln.strip()]
    if len(stripped) == 1:
        m = re.fullmatch(r"The answer is (.+)\.", stripped[0], re.I)
        if m:
            clause = f"By the end, the answer is {m.group(1)}."
            if clause.lower() not in existing_posts:
                return [f"  {clause}"]
    if len(stripped) == 4:
        m_if = re.fullmatch(r"If (.+):", stripped[0], re.I)
        m_a1 = re.fullmatch(r"The answer is (.+)\.", stripped[1], re.I)
        m_else = re.fullmatch(r"Otherwise:", stripped[2], re.I)
        m_a2 = re.fullmatch(r"The answer is (.+)\.", stripped[3], re.I)
        if m_if and m_a1 and m_else and m_a2:
            cond = m_if.group(1).strip()
            c1 = f"By the end, if {cond}, the answer is {m_a1.group(1)}."
            c2 = f"By the end, if not ({cond}), the answer is {m_a2.group(1)}."
            out = []
            if c1.lower() not in existing_posts:
                out.append(f"  {c1}")
            if c2.lower() not in existing_posts:
                out.append(f"  {c2}")
            return out
    return []


def _helper_is_pure_value(helper) -> bool:
    if helper.return_type is None:
        return False
    if helper.actual_effects or helper.actual_asks_user is not None or helper.actual_reads_external is not None:
        return False
    if helper.actual_waits is not None or helper.actual_ends is not None:
        return False
    effects = getattr(helper, "effects", None)
    if effects is None:
        return True
    boundary = effects.boundary
    locals_ = set(boundary.names.values()) if boundary is not None else set()
    return all(key[0] == "var" and key[1] in locals_ for key, _, _ in effects.changes)


def _render_helper(helper, active_bodies=None) -> str:
    body_lines = _helper_body_lines(helper, active_bodies)
    lines = [helper.line.text.rstrip()]
    existing_posts = set()
    for _, pre_line in getattr(helper, "pre_clauses", ()):
        lines.append("  " + pre_line.text.strip())
    if getattr(helper, "changes_line", None) is not None:
        lines.append("  " + helper.changes_line.text.strip())
    elif _helper_is_pure_value(helper):
        lines.append("  This verb changes nothing.")
    if getattr(helper, "no_external_line", None) is not None:
        lines.append("  " + helper.no_external_line.text.strip())
    elif _helper_is_pure_value(helper):
        lines.append("  This verb produces no external effects.")
    if getattr(helper, "never_fails_line", None) is not None:
        lines.append("  " + helper.never_fails_line.text.strip())
    elif _helper_is_pure_value(helper):
        lines.append("  This verb never fails.")
    for _, post_line in getattr(helper, "post_clauses", ()):
        text = post_line.text.strip()
        existing_posts.add(text.lower())
        lines.append("  " + text)
    if _helper_is_pure_value(helper):
        lines.extend(_derive_pure_summary(body_lines, existing_posts))
    lines.extend(body_lines)
    return "\n".join(lines)


def _eligible_helpers(compiler, target_proc):
    helpers = {}
    for _, proc in compiler.procs.every():
        shapes = getattr(proc, "shapes", ()) or (proc,)
        if len(shapes) != 1:
            continue
        shape = shapes[0]
        if shape is target_proc or shape.verb == target_proc.verb:
            continue
        if shape.unit is not compiler.main or shape.line is None:
            continue
        if shape.actual_effects or shape.actual_asks_user is not None or shape.actual_reads_external is not None:
            continue
        if shape.actual_waits is not None or shape.actual_ends is not None:
            continue
        effects = getattr(shape, "effects", None)
        if effects is not None:
            reads_global = any(
                key[0] in ("things", "file", "library")
                or (key[0] == "var" and key[1] in compiler.globals.names)
                for key, _ in effects.reads
            )
            if reads_global:
                continue
        helpers[shape.verb] = shape
    return helpers


def _reachable_helpers(compiler, target_proc, candidate_source: str, active_bodies=None):
    eligible = _eligible_helpers(compiler, target_proc)
    if not eligible:
        return ()
    found = {}
    queue = []
    for verb, helper in eligible.items():
        if _mentions_verb(candidate_source, verb):
            found[verb] = helper
            queue.append(helper)
    while queue:
        cur = queue.pop()
        cur_text = "\n".join(_helper_body_lines(cur, active_bodies))
        if _mentions_verb(cur_text, target_proc.verb):
            _refuse(f'Helper "{cur.verb}" calls "{target_proc.verb}" back in a cycle; recursive rewrites are not allowed.')
        for verb, helper in eligible.items():
            if verb == cur.verb and _mentions_verb(cur_text, verb):
                _refuse(f'Helper "{verb}" calls itself recursively; recursive helpers cannot be used in a revision.')
            if verb not in found and _mentions_verb(cur_text, verb):
                found[verb] = helper
                queue.append(helper)
    return tuple(sorted(found.values(), key=lambda item: item.line.number))


def helper_prelude_for(compiler, proc, candidate_source: str | None = None, *, active_bodies=None):
    """Build the kinds, rules, and reachable entry-program helpers needed to verify a candidate."""
    from .compiler import article, compile_source

    source_text = candidate_source if candidate_source is not None else getattr(proc, "revision_source", "")
    helpers = _reachable_helpers(compiler, proc, source_text, active_bodies=active_bodies)
    need_kinds = bool(proc.changes_only) or any(
        param.type not in _PLAIN_TYPES or any(True for _ in (helper.changes_only or ()))
        for helper in (proc, *helpers) for param in helper.params
    ) or (proc.return_type is not None and proc.return_type.rstrip("?") not in _PLAIN_TYPES)
    kinds, types = _kinds_and_types(compiler, proc, helpers) if need_kinds else ({}, {})
    if proc.changes_only:
        _check_reactions(compiler, proc)
    lines = {}
    for kind in kinds.values():
        if proc.changes_only or any(helper.changes_only for helper in helpers):
            _check_kind(compiler, kind)
        sources = [kind.line, *(rule.line for rule in kind.rules), *(adj.line for _, adj in kind.adjectives.every())]
        for line in sources:
            if line is not None:
                lines[id(line)] = line
    for type_ in types.values():
        if getattr(type_, "lifecycle", None) is not None:
            _refuse(f'A rewritable verb cannot change stored values yet when "{type_.word}" has a lifecycle.')
        lines[id(type_.line)] = type_.line
    if any(getattr(line, "unit", None) not in (None, compiler.main) for line in lines.values()):
        _refuse("The kinds a rewritable verb changes have to be described in the entry program.")
    amounts = [f"{article(name).capitalize()} is a whole number of {unit}." for name, unit in compiler.amounts.items()]
    type_prelude = "\n".join(amounts + [_block_text(line) for line in sorted(lines.values(), key=lambda line: line.number)])
    if kinds and (proc.changes_only or any(helper.changes_only for helper in helpers)):
        alone = compile_source(type_prelude + "\n").compiler
        for name, kind in kinds.items():
            if name not in alone.kinds or _shape(alone.kinds[name]) != _shape(kind):
                _refuse(f'Describe {article(kind.word)} in full where it is first named, so that a rewrite can be proved.')
    blocks = []
    if type_prelude.strip():
        blocks.append(type_prelude.strip())
    for helper in helpers:
        blocks.append(_render_helper(helper, active_bodies=active_bodies))
    full_prelude = "\n\n".join(blocks)
    helper_names = tuple(helper.verb for helper in helpers)
    rewritable_names = tuple(helper.verb for helper in helpers if getattr(helper, "may_be_rewritten", False))
    return full_prelude, helper_names, rewritable_names


def prelude_for(compiler, proc) -> str:
    """The sentences that define the kinds, types, rules and helper verbs this verb needs."""
    prelude, _, _ = helper_prelude_for(compiler, proc)
    return prelude


def disclose_stored_roles(proc):
    """A rewrite may store any input in a property that everyone can read, so no input may be private."""
    if getattr(proc, "may_be_rewritten", False) and proc.changes_only:
        for param in proc.params:
            proc.disclosed_roles.add(param.name)
            proc.disclosed_role_info.setdefault(param.name, ("a stored value that everyone can read", proc.changes_line))
