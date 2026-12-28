"""Can what a change sets off fail? `This verb never fails.` answers for that too.

A "Whenever" runs at the change; a "Keep" and what happens "when everything has settled" run at the end of the
turn. Each one that the changes can reach is tried by itself. One that may fail, or that can't be followed, or a
ring of them that may never come to rest, leaves the promise unproved."""
from __future__ import annotations

from dataclasses import fields, is_dataclass

from .prover import SNoop, _CantTell, _keys

ROUNDS = 8


def of(verifier, proc):
    """Why what `proc` changes may make it fail after all, or None."""
    changes = _lasting(verifier.compiler, proc.effects)
    if not changes:
        return None
    reached = _reached(verifier, changes)
    for name, line, _, _, trial in reached:
        if trial():
            return f'what it changes sets off "{name}" (line {line.number}), which may fail'
    ring = _ring(verifier, reached)
    if ring is not None:
        name, line = ring[0], ring[1]
        return f'what it sets off may never come to rest: "{name}" (line {line.number}) may set itself off again'
    return None


def _lasting(c, effects):
    return [(key, how) for key, how, _ in effects.changes if key[0] != "var" or key[1].slot in c.globals.names]


def _reached(verifier, changes):
    """(sentence, line, effects, how it is set off, a test that says whether it may fail) for all that is set off."""
    c = verifier.compiler
    found = []
    changes = list(changes)
    if c.has_keeps_or_settled:
        changes += [(key, "set") for key in c.keep_and_settled_changes]
        for effects, sym, line in c.kept_sym:
            found.append((_said(line), line, effects, ("keep", _read_names(c, sym)), _keep(verifier, effects, sym, line)))
        for (sym_body, line), effects in zip(c.settled_sym, c.settled_effects):
            found.append((_said(line), line, effects, "settled", _body(verifier, None, sym_body, line)))
    bodies = {id(line): (kind, sym_body) for kind, sym_body, line in c.reactions_sym}
    nonlocal_ids = {id(e) for e in c.nonlocal_reactions}
    waiting = list(verifier._own_reactions())
    again = True
    while again:
        again = False
        for reacting, effects in list(waiting):
            if not _sets_off(c, changes, reacting, effects, id(effects) in nonlocal_ids):
                continue
            waiting.remove((reacting, effects))
            again = True
            changes += [(key, how) for key, how, _ in effects.changes]
            line = effects.line
            kind, sym_body = bodies.get(id(line), (None, None))
            found.append((_said(line), line, effects, (reacting, id(effects) in nonlocal_ids),
                          _body(verifier, kind, sym_body, line)))
    return found


def _said(line):
    return line.text.strip().rstrip(":")


def _sets_off(c, changes, reacting, effects, watches_outside):
    parts = [(key, how) for key, how in changes if key[0] in ("field", "mark")]
    if watches_outside and any(key[0] in ("var", "things", "file", "library", "beliefs") for key, _ in changes):
        return True
    return c.sets_off(parts, reacting, effects)


def _read_names(c, sym):
    """Every name that working out a kept value may read, or None when that can't be told."""
    found, waiting = set(), [sym]
    adjectives = {}
    for kind in c.kinds.values():
        for name, adjective in kind.adjectives.items():
            adjectives.setdefault(name, []).append(adjective)
    while waiting:
        node = waiting.pop()
        if isinstance(node, str):
            if node not in found:
                found.add(node)
                for adjective in adjectives.get(node, ()):
                    if not adjective.stored and adjective.sym is None:
                        return None
                    found.update(name for _, name in adjective.field_deps)
                    waiting.append(adjective.sym)
        elif isinstance(node, (tuple, list, frozenset)):
            waiting.extend(node)
        elif is_dataclass(node):
            if "Call" in type(node).__name__:
                return None
            waiting.extend(getattr(node, each.name) for each in fields(node) if each.name != "line")
    return None if sym is None else found


def _tries(verifier, state_and_steps, line):
    """Run the steps by themselves, and say whether anything in them may fail."""
    probe = type(verifier)(verifier.compiler, check_rules=True)
    probe.fail_record = []
    state, steps = state_and_steps(probe)
    try:
        probe._exec_steps(steps, [state])
    except _CantTell:
        return True
    return probe._finalize_never_fails("it", line).status != "holds"


def _body(verifier, kind, sym_body, line):
    def may_fail():
        if sym_body is None or any(step is None for step in sym_body):
            return True
        return _tries(verifier, lambda probe: (probe._reaction_state(kind), sym_body), line)
    return may_fail


def _keep(verifier, effects, sym, line):
    c = verifier.compiler

    def may_fail():
        if sym is None:
            return True
        for key in _keys(effects.changes):
            if key[0] == "mark":
                if c.unique_rules or any(kind.rules for kind in c.kinds.values()):
                    return True
                return _tries(verifier, lambda probe: (probe._reaction_state(key[1]), (SNoop(exprs=(sym,)),)), line)
        entry = next((entry for entry in c.keepers_sym if entry[-1] is line), None)
        if entry is None:
            return True
        return _tries(verifier, lambda probe: probe._keeper_state(entry), line)

    return may_fail


def _ring(verifier, reached):
    """One of those reached that may set itself off again, at once or through others, or in too long a run."""
    c = verifier.compiler

    def read(names, key):
        if names is None or key[0] not in ("field", "mark", "var"):
            return True
        return str(key[1].slot if key[0] == "var" else key[2]) in names

    def follows(first, second):
        _, _, effects, _, _ = first
        _, _, after, how, _ = second
        if how == "settled":
            return False
        changed = _lasting(c, effects)
        if how[0] == "keep":
            return any(read(how[1], key) for key, _ in changed)
        reacting, watches_outside = how
        return _sets_off(c, changed, reacting, after, watches_outside)

    after = [[j for j, second in enumerate(reached) if follows(first, second)] for first in reached]
    longest = {}

    def length(i, path):
        if i in path:
            return None
        if i not in longest:
            most = 0
            for j in after[i]:
                more = length(j, path | {i})
                if more is None:
                    return None
                most = max(most, more)
            longest[i] = most + 1
        return longest[i]

    for i, one in enumerate(reached):
        steps = length(i, frozenset())
        if steps is None or steps > ROUNDS:
            return one
    return None
