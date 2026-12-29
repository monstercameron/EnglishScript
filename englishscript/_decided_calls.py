"""What a call inside a verb or a worked-out value tells about what decided it: how deeply one that uses itself goes,
and whether something that would show is done because of what a role holds."""

from . import _private_flow as flow
from ._reasons import fullest
from .lexer import EnglishError


def settle(c, tainted_by):
    """Puts a step that can stop the program into each body that can use itself, and gives the calls that pass private
    data to a role that decides whether something that would show it is done."""
    used_by = {}
    for owner, used, *_ in c.guarded_uses:
        used_by.setdefault(id(owner), {})[id(used)] = used
    reach = {key: _reached(used_by, key) for key in used_by}

    def cycle_of(key):
        return frozenset(other for other in reach.get(key, ()) if key in reach.get(other, ()))

    cycles = {cycle for cycle in map(cycle_of, used_by) if cycle}
    for cycle in cycles:
        _deepen(c, [use for use in c.guarded_uses if id(use[0]) in cycle and id(use[1]) in cycle], tainted_by)

    deciding, showing = {}, {}
    for owner, used, _, (_, roles, _), _ in c.guarded_uses:
        if not roles:
            continue
        if id(used) not in showing:
            showing[id(used)] = _shows(c, used)
        cycle = cycle_of(id(owner))
        show = _shows_each_round(c, used) if id(used) in cycle else showing[id(used)]
        for role in roles if show else ():
            deciding.setdefault((id(owner), role), (used, show))
    _carried(c, deciding)
    refused = {}
    for line, callee, role, reason, span in _private_into(c, deciding, tainted_by):
        used, show = deciding[id(callee), role]
        refused.setdefault((line.number, id(callee)), EnglishError(
            f'You cannot pass private data ({reason}) to "{_named(callee)}", because "{role}" decides there whether '
            f'"{_named(used)}" is done, which would reveal it. "{_named(used).capitalize()}" {show}.',
            line, span[0], max(1, span[1] - span[0]), teach="privacy"))
    return list(refused.values())


def _named(used):
    return getattr(used, "verb", None) or f"the {used.name}"


def _reached(used_by, start):
    seen, waiting = set(), list(used_by.get(start, ()))
    while waiting:
        key = waiting.pop()
        if key not in seen:
            seen.add(key)
            waiting += used_by.get(key, ())
    return seen


def _is_verb(used):
    return hasattr(used, "actual_asks_user")


def _shows(c, used):
    if _is_verb(used):
        return flow.shows_it_ran(c, used)
    return "can fail or end the program" if flow.ways_out(c, used) else None


def _shows_each_round(c, used):
    """What of a body that uses itself could count the rounds, apart from how deep it goes."""
    if not _is_verb(used):
        return None
    changes, ran = flow.reached(c, (), [used], True)
    if any(getattr(item, "actual_effects", None) for item in ran):
        return "sends or says something each time round"
    if any(flow.is_public(c, key) for key, _, _ in changes):
        return "changes something that is not private each time round"
    return None


def _carried(c, deciding):
    """A role passed on into a role that decides, decides too."""
    grew = True
    while grew:
        grew = False
        for caller, callee, arg_info, _, _ in c.privacy_call_sites:
            if caller is None:
                continue
            for name, info in arg_info.items():
                found = deciding.get((id(callee), name))
                for role in info[2] if found else ():
                    if (id(caller), role) not in deciding:
                        deciding[id(caller), role] = found
                        grew = True


def _private_into(c, deciding, tainted_by):
    for _, callee, arg_info, line, _ in c.privacy_call_sites:
        for name, (private, source, _, span, global_deps, call_deps) in arg_info.items():
            if (id(callee), name) not in deciding:
                continue
            reason = source if private else tainted_by(global_deps, call_deps)
            if reason:
                yield line, callee, name, reason, span


def _deepen(c, inner, tainted_by):
    """What decides whether a body uses itself again decides how deep it goes, and too deep ends the program."""
    private = fullest(source or tainted_by(global_deps, call_deps)
                      for _, _, source, (global_deps, _, call_deps), _ in inner)
    deciding = {(id(owner), role): True for owner, _, _, (_, roles, _), _ in inner for role in roles}
    _carried(c, deciding)
    private = private or fullest(reason for _, _, _, reason, _ in _private_into(c, deciding, tainted_by))
    for owner, _, _, _, step in inner:
        body = c.bodies[id(owner)][1]
        at = next((at for at, each in enumerate(body) if each is step), len(body))
        body.insert(at, ("deep", step[1], False, private))
    if private:
        c.may_fail_on_private = True
