from __future__ import annotations

from .lexer import EnglishError
from ._order import ProgramOrder
from ._policy_syntax import _collect_reachable_procs


def _find_opinion(c, owner, deps, callables):
    in_order = c.program_order
    globals_, roles, calls, fields = deps
    for slot in in_order(globals_):
        item = c.opinion_globals.get(slot)
        if item is not None:
            return item[0]
    for key in in_order(fields):
        item = c.opinion_fields.get(key)
        if item is not None:
            return item[0]
    for cid in in_order(calls):
        if isinstance(cid, tuple) and len(cid) == 3 and cid[0] in ("contract", "contract-workout"):
            members = "verbs" if cid[0] == "contract" else "workouts"
            found = _find_opinion(c, owner, (frozenset(), frozenset(), tuple(
                id(getattr(provider, members)[cid[2]]) for (_, kind), provider in c.providers.items()
                if kind == cid[1] and cid[2] in getattr(provider, members)
            ), frozenset()), callables)
            if found is not None:
                return found
            continue
        if isinstance(cid, tuple) and len(cid) == 2 and cid[0] == "explain":
            cid = cid[1]
        target = callables.get(cid)
        if target is None:
            continue
        if getattr(target, "returns_integrity", "verified") == "opinion":
            return getattr(target, "returns_integrity_from", None) or getattr(target, "verb", "an opinion")
        for slot in in_order(getattr(target, "result_global_deps", ())):
            item = c.opinion_globals.get(slot)
            if item is not None:
                return item[0]
        for key in in_order(getattr(target, "result_field_deps", ())):
            item = c.opinion_fields.get(key)
            if item is not None:
                return item[0]
    return None


def _resolve_role_writes(c, callables):
    incoming = {}
    for caller, callee, arguments, _, _ in c.integrity_call_sites:
        incoming.setdefault(id(callee), []).append((caller, arguments))
    groups = (
        (c.global_write_role_deps, c.opinion_globals),
        (c.field_write_role_deps, c.opinion_fields),
    )
    changed = True
    while changed:
        changed = False
        for writes, opinions in groups:
            seen = {(id(owner), key, frozenset(roles)) for owner, key, roles, _ in writes}
            for owner, key, roles, line in writes:
                for caller, arguments in incoming.get(id(owner), ()):
                    for role, arg in arguments.items():
                        if role not in roles:
                            continue
                        source = _arg_opinion(c, caller, arg, callables)
                        if source is not None and not (opinions.has(key) if opinions is c.opinion_fields else key in opinions):
                            opinions[key] = (source, line)
                            if opinions is c.opinion_fields:
                                c.opinion_mutated_kinds.setdefault(key[0], (source, line))
                            changed = True
                        if caller is not None and arg[2]:
                            dependency = (id(caller), key, frozenset(arg[2]))
                            if dependency not in seen:
                                seen.add(dependency)
                                writes.append((caller, key, arg[2], line))
                                changed = True


def _arg_opinion(c, owner, arg, callables):
    integrity, source, _, _, globals_, fields, calls = arg
    if integrity == "opinion":
        return source
    return _find_opinion(c, owner, (globals_, frozenset(), calls, fields), callables)


def _unsafe_target(c, target):
    if getattr(target, "unconfirmed_establishes", ()):
        return True
    return any(key in c.no_opinion_establish_rules for key in getattr(target, "written_fields_set", ()))


def _unsafe_reachable(c, target):
    return any(_unsafe_target(c, proc) for proc in _collect_reachable_procs(c, target))


def _compatible_targets(c, signature):
    from .compiler import verb_type_info
    arg_types, ret_type, pure, forbid = verb_type_info(signature)
    targets = []
    for target in c._all_procs():
        if tuple(param.type for param in target.params) != tuple(arg_types):
            continue
        if target.return_type != ret_type:
            continue
        if pure and not c._looks_pure_now(target):
            continue
        targets.append(target)
    return tuple(targets)


def _propagate_failure_opinions(c, callables):
    for owner, deps, _ in getattr(c, "e5_failure_deps", ()):
        roles = deps[1]
        if owner is not None and roles:
            owner.may_fail_from_roles = set(getattr(owner, "may_fail_from_roles", ())) | set(roles)
        if _find_opinion(c, owner, deps, callables) is not None and owner is not None:
            owner.may_fail_from_opinion = True
    changed = True
    while changed:
        changed = False
        for caller, callee, arg_info, call_line, _ in getattr(c, "integrity_call_sites", ()):
            if caller is not None and getattr(callee, "may_fail_from_opinion", False) and not getattr(caller, "may_fail_from_opinion", False):
                caller.may_fail_from_opinion = True
                changed = True
            fail_roles = getattr(callee, "may_fail_from_roles", set())
            for pname, arg in arg_info.items():
                if pname not in fail_roles:
                    continue
                if _arg_opinion(c, caller, arg, callables) is not None:
                    if not getattr(callee, "may_fail_from_opinion", False):
                        callee.may_fail_from_opinion = True
                        changed = True
                    if caller is not None and not getattr(caller, "may_fail_from_opinion", False):
                        caller.may_fail_from_opinion = True
                        changed = True
                if caller is None:
                    continue
                for role in arg[2]:
                    if role not in getattr(caller, "may_fail_from_roles", set()):
                        if not hasattr(caller, "may_fail_from_roles"):
                            caller.may_fail_from_roles = set()
                        caller.may_fail_from_roles.add(role)
                        changed = True


def try_call_opinion(c, call_sites):
    if not c.e5_failure_deps:
        return next(((getattr(callee, "verb", "a helper"), line.number if line else 0)
                     for _, callee, _, line, _ in call_sites if getattr(callee, "may_fail_from_opinion", False)), None)
    c.program_order = ProgramOrder(c)
    callables = c.callables_by_id()
    failure_roles = {}
    failure_sources = {}
    for owner, deps, line in getattr(c, "e5_failure_deps", ()):
        if owner is not None:
            failure_roles.setdefault(id(owner), set()).update(deps[1])
            source = _find_opinion(c, owner, deps, callables)
            if source is not None:
                failure_sources[id(owner)] = (source, line.number if line else 0)
    changed = True
    while changed:
        changed = False
        for caller, callee, arg_info, _, _ in getattr(c, "integrity_call_sites", ()):
            callee_roles = failure_roles.get(id(callee), set())
            if not callee_roles:
                continue
            for pname in callee_roles:
                arg = arg_info.get(pname)
                if arg is None:
                    continue
                if caller is not None:
                    roles = failure_roles.setdefault(id(caller), set())
                    before = len(roles)
                    roles.update(arg[2])
                    if len(roles) != before:
                        changed = True
    for caller, callee, arg_info, call_line, _ in call_sites:
        source = failure_sources.get(id(callee))
        if source is not None:
            return source
        if getattr(callee, "may_fail_from_opinion", False):
            return (getattr(callee, "verb", "a helper"), call_line.number if call_line else 0)
        for pname, arg in arg_info.items():
            if pname not in failure_roles.get(id(callee), ()):
                continue
            source_name = _arg_opinion(c, caller, arg, callables)
            if source_name is not None:
                return (source_name, call_line.number if call_line else 0)
    return None


def _propagate_pc_role_effects(c, callables):
    unsafe = {}

    def reaches_unsafe(target):
        if id(target) not in unsafe:
            unsafe[id(target)] = _unsafe_reachable(c, target)
        return unsafe[id(target)]

    changed = True
    while changed:
        changed = False
        for owner, targets, deps, _, _, _, _, _ in getattr(c, "e5_pc_call_sites", ()):
            if owner is None or not deps[1]:
                continue
            if any(reaches_unsafe(target) for target in targets):
                roles = getattr(owner, "opinion_roles", set())
                before = len(roles)
                roles.update(deps[1])
                if len(roles) != before:
                    changed = True
                for role in deps[1]:
                    owner.opinion_role_info.setdefault(role, ("a verified condition", None))
        for owner, kind, deps, _, _, _, _, _ in getattr(c, "e5_pc_mutations", ()):
            if owner is None or not deps[1] or not _kind_mutation_unsafe(c, kind):
                continue
            before = len(owner.opinion_roles)
            owner.opinion_roles.update(deps[1])
            if len(owner.opinion_roles) != before:
                changed = True
            for role in deps[1]:
                owner.opinion_role_info.setdefault(role, ("a verified condition", None))
        for caller, callee, arg_info, _, _ in getattr(c, "integrity_call_sites", ()):
            if caller is None:
                continue
            for pname, arg in arg_info.items():
                if pname not in getattr(callee, "opinion_roles", ()):
                    continue
                for role in arg[2]:
                    if role not in getattr(caller, "opinion_roles", ()):
                        caller.opinion_roles.add(role)
                        caller.opinion_role_info[role] = callee.opinion_role_info.get(pname, ("a verified target", None))
                        changed = True


def _check_pc_calls(c, callables):
    errors = []
    for owner, targets, deps, level, source, source_line, call_line, token in getattr(c, "e5_pc_call_sites", ()):
        opinion = _find_opinion(c, owner, deps, callables)
        if opinion is None:
            continue
        for target in targets:
            if not _unsafe_reachable(c, target):
                continue
            name = getattr(target, "verb", getattr(target, "name", "this action"))
            col = getattr(token, "col", call_line.indent)
            width = max(1, len(getattr(token, "text", "")))
            errors.append(EnglishError(
                f'Calling "{name}" inside a branch that depends on {opinion} (an opinion) cannot establish verified evidence or a protected value.',
                call_line, col, width, teach="evidence",
            ))
            break
    return errors


def _check_role_calls(c, callables):
    errors = []
    for caller, callee, arg_info, call_line, _ in getattr(c, "integrity_call_sites", ()):
        for pname, arg in arg_info.items():
            if pname not in getattr(callee, "opinion_roles", ()):
                continue
            opinion = _arg_opinion(c, caller, arg, callables)
            if opinion is None:
                continue
            desc, _ = callee.opinion_role_info.get(pname, ("a verified target", call_line))
            span = arg[3]
            col = span[0] if span else call_line.indent
            width = max(1, span[1] - span[0]) if span else 1
            name = getattr(callee, "verb", getattr(callee, "name", "this action"))
            errors.append(EnglishError(
                f'You cannot pass an opinion ({opinion}) to "{name}", because it uses "{pname}" to establish {desc}.',
                call_line, col, width, teach="evidence",
            ))
    return errors


def _propagate_opaque_roles(c):
    for record in getattr(c, "e5_opaque_performs", ()):
        owner, signature, args, _, _, deps = record[:6]
        verb_info = record[11] if len(record) > 11 else None
        targets = _compatible_targets(c, signature)
        if not any(_unsafe_reachable(c, target) for target in targets) or owner is None:
            continue
        for role in deps[1]:
            owner.opinion_roles.add(role)
            owner.opinion_role_info.setdefault(role, ("a verified condition", None))
        if verb_info is not None:
            for role in verb_info[2]:
                owner.opinion_roles.add(role)
                owner.opinion_role_info.setdefault(role, ("an action that may establish a protected value", None))
        for target in targets:
            for index, arg in enumerate(args):
                if index < len(target.params) and target.params[index].name in getattr(target, "opinion_roles", ()):
                    for role in arg[2]:
                        owner.opinion_roles.add(role)
                        owner.opinion_role_info.setdefault(
                            role, target.opinion_role_info.get(target.params[index].name, ("a verified target", None)),
                        )


def _check_opaque_performs(c, callables):
    errors = []
    for record in getattr(c, "e5_opaque_performs", ()):
        owner, signature, args, pure, forbid, deps, level, source, source_line, line, token = record[:11]
        verb_info = record[11] if len(record) > 11 else None
        opinion = source or "a model" if level == "opinion" else _find_opinion(c, owner, deps, callables)
        targets = _compatible_targets(c, signature)
        if opinion is not None and not pure:
            errors.append(EnglishError(
                f'Performing an opaque verb inside a branch that depends on {opinion} (an opinion) is not allowed because its effects are unknown.',
                line, token.col, max(1, len(token.text)), teach="evidence",
            ))
            continue
        unsafe = next((target for target in targets if _unsafe_reachable(c, target)), None)
        verb_opinion = _arg_opinion(c, owner, verb_info, callables) if verb_info is not None else None
        if unsafe is not None and verb_opinion is not None:
            errors.append(EnglishError(
                f'Performing an opaque action that depends on {verb_opinion} (an opinion) could establish verified evidence or a protected value.',
                line, token.col, max(1, len(token.text)), teach="evidence",
            ))
            continue
        if opinion is not None and unsafe is not None:
            errors.append(EnglishError(
                f'Performing an opaque verb inside a branch that depends on {opinion} (an opinion) could establish verified evidence or a protected value.',
                line, token.col, max(1, len(token.text)), teach="evidence",
            ))
            continue
        for target in targets:
            for index, arg in enumerate(args):
                if index >= len(target.params):
                    continue
                pname = target.params[index].name
                if pname not in getattr(target, "opinion_roles", ()):
                    continue
                source = _arg_opinion(c, owner, arg, callables)
                if source is not None:
                    desc, _ = target.opinion_role_info.get(pname, ("a verified target", line))
                    errors.append(EnglishError(
                        f'You cannot pass an opinion ({source}) through an opaque verb that uses its parameter to establish {desc}.',
                        line, token.col, max(1, len(token.text)), teach="evidence",
                    ))
                    break
    return errors


def _kind_mutation_unsafe(c, kind):
    for key, effects, _ in getattr(c, "reaction_integrity_records", ()):
        if key != kind:
            continue
        if getattr(effects, "establishes", ()):
            return True
        if any(field in c.no_opinion_establish_rules for field in getattr(effects, "written_fields_set", ())):
            return True
        if any(_unsafe_reachable(c, proc) for proc, _ in getattr(effects, "called_procs", ())):
            return True
    return False


def _resolve_pc_mutations(c, callables):
    for owner, kind, deps, _, _, _, line, token in getattr(c, "e5_pc_mutations", ()):
        opinion = _find_opinion(c, owner, deps, callables)
        if opinion is not None:
            c.opinion_mutated_kinds.setdefault(kind, (opinion, line.number))


def _check_pc_mutations(c, callables):
    errors = []
    for owner, kind, deps, _, _, _, line, token in getattr(c, "e5_pc_mutations", ()):
        opinion = _find_opinion(c, owner, deps, callables)
        if opinion is None or not _kind_mutation_unsafe(c, kind):
            continue
        errors.append(EnglishError(
            f'Changing {kind} state inside a branch that depends on {opinion} (an opinion) could establish verified evidence or a protected value through a reaction.',
            line, token.col, max(1, len(token.text)), teach="evidence",
        ))
    return errors


def _failing_proc(c, tried):
    return next((
        proc for root in tried for proc in _collect_reachable_procs(c, root)
        if getattr(proc, "may_fail_from_opinion", False)
    ), None)


def _taint_try_handler_globals(c):
    for record in getattr(c, "e5_try_sites", ()):
        tried, handler_calls = record[:2]
        handler_globals = set(record[5] if len(record) > 5 else ())
        failing = _failing_proc(c, tried)
        if failing is None:
            continue
        for _, target, _, _, _ in handler_calls:
            for proc in _collect_reachable_procs(c, target):
                handler_globals.update(getattr(proc, "written_globals_set", ()))
        for slot in handler_globals:
            c.opinion_globals.setdefault(
                slot, (f'the failure of "{failing.verb}"', record[4].number if record[4] else 0),
            )


def _check_try_handlers(c, callables):
    errors = []
    for record in getattr(c, "e5_try_sites", ()):
        tried, handler_calls, establishes, writes, try_line = record[:5]
        failing = _failing_proc(c, tried)
        if failing is None:
            continue
        for target in establishes:
            desc, line = target
            errors.append(EnglishError(
                f'This "Establish" runs in "If that fails:" after "{failing.verb}" may fail based on an opinion. Add ", confirmed by <actor>" or verify outside the failure handler.',
                line, line.indent, max(1, len(line.text.strip())), teach="evidence",
            ))
        for key, desc, line in writes:
            if key in c.no_opinion_establish_rules:
                errors.append(EnglishError(
                    f'This change to {desc} runs in "If that fails:" after "{failing.verb}" may fail based on an opinion, which violates "{c.no_opinion_establish_rules[key][3]}".',
                    line, line.indent, max(1, len(line.text.strip())), teach="evidence",
                ))
        for _, target, _, call_line, _ in handler_calls:
            for proc in _collect_reachable_procs(c, target):
                unsafe = getattr(proc, "unconfirmed_establishes", ())
                protected = [key for key in getattr(proc, "written_fields_set", ()) if key in c.no_opinion_establish_rules]
                if unsafe or protected:
                    name = target.verb
                    errors.append(EnglishError(
                        f'Calling "{name}" in "If that fails:" after "{failing.verb}" may fail based on an opinion, so it cannot establish verified evidence or a protected value.',
                        call_line, call_line.indent, max(1, len(call_line.text.strip())), teach="evidence",
                    ))
                    break
    return errors


def _check_establish_opinions(c, callables):
    errors = []
    for check in getattr(c, "establish_checks", ()):
        owner, target_desc, _, ev_text, gdeps, fdeps, rdeps, cdeps, line, span = check
        opinion = _find_opinion(c, owner, (gdeps, rdeps, cdeps, fdeps), callables)
        if opinion is None:
            continue
        col = span[0] if span else line.indent
        width = max(1, span[1] - span[0]) if span else 1
        errors.append(EnglishError(
            f'"{ev_text}" depends on {opinion} (an opinion), not verified evidence. '
            f"A model's or judge's opinion alone cannot establish {target_desc}.",
            line, col, width, teach="evidence",
        ))
    return errors


def _evidence_state(c, callables):
    return (
        dict(c.opinion_globals),
        dict(c.opinion_fields),
        dict(c.opinion_mutated_kinds),
        len(c.global_write_role_deps),
        len(c.field_write_role_deps),
        tuple(sorted((
            id(proc),
            bool(getattr(proc, "may_fail_from_opinion", False)),
            frozenset(getattr(proc, "may_fail_from_roles", ())),
            frozenset(getattr(proc, "opinion_roles", ())),
        ) for proc in callables.values())),
    )


def _propagate_evidence_facts(c, callables):
    while True:
        before = _evidence_state(c, callables)
        _resolve_role_writes(c, callables)
        _propagate_opaque_roles(c)
        _propagate_pc_role_effects(c, callables)
        _resolve_pc_mutations(c, callables)
        _propagate_failure_opinions(c, callables)
        _taint_try_handler_globals(c)
        if _evidence_state(c, callables) == before:
            return


def check_integrity_graph(c, linting=False):
    callables = c.callables_by_id()
    _propagate_evidence_facts(c, callables)
    errors = _check_opaque_performs(c, callables)
    errors.extend(_check_pc_calls(c, callables))
    errors.extend(_check_role_calls(c, callables))
    errors.extend(_check_pc_mutations(c, callables))
    errors.extend(_check_try_handlers(c, callables))
    errors.extend(_check_establish_opinions(c, callables))
    if errors:
        if linting and getattr(c, "lint", None) is not None:
            for error in errors:
                c.lint.add(error, "error")
        else:
            raise errors[0]
    return errors
