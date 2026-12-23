"""The kinds and rules a rewritable verb that changes stored values is proved against."""
from __future__ import annotations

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


def _kinds_and_types(compiler, proc):
    from .compiler import base

    waiting = [param.type for param in proc.params]
    if proc.return_type is not None:
        waiting.append(proc.return_type)
    for target in proc.changes_only:
        if target[0] != "field":
            _refuse("A rewritable verb may change only stored properties of things.")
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
            _refuse(f'A rewritable verb that changes stored values cannot use "{compiler.type_text(name)}" yet.')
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


def _shape(kind):
    return (
        dict(kind.fields), kind.parent, frozenset(kind.private_fields), frozenset(kind.permanent_fields),
        frozenset(kind.starts), frozenset(name for name, _ in kind.adjectives.every()),
        tuple(rule.text for rule in kind.rules), kind.present_together,
    )


def prelude_for(compiler, proc) -> str:
    """The sentences that define the kinds, types and rules this verb needs, in the order they were written."""
    if not proc.changes_only:
        return ""
    from .compiler import article, compile_source

    kinds, types = _kinds_and_types(compiler, proc)
    _check_reactions(compiler, proc)
    lines = {}
    for kind in kinds.values():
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
    prelude = "\n".join(_block_text(line) for line in sorted(lines.values(), key=lambda line: line.number))
    alone = compile_source(prelude + "\n").compiler
    for name, kind in kinds.items():
        if name not in alone.kinds or _shape(alone.kinds[name]) != _shape(kind):
            _refuse(f'Describe {article(kind.word)} in full where it is first named, so that a rewrite can be proved.')
    return prelude


def disclose_stored_roles(proc):
    """A rewrite may store any input in a property that everyone can read, so no input may be private."""
    if getattr(proc, "may_be_rewritten", False) and proc.changes_only:
        for param in proc.params:
            proc.disclosed_roles.add(param.name)
            proc.disclosed_role_info.setdefault(param.name, ("a stored value that everyone can read", proc.changes_line))
