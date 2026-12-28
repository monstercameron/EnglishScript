from __future__ import annotations

import json
from fractions import Fraction

from . import _dimensions
from .lexer import EnglishError
from .runtime import Env, ProviderValue, RecordValue, TaggedValue, alive, as_recorded, held_types


EXTERNAL_LIBRARIES = frozenset({"system", "web", "page", "vulkan", "sandbox", "random"})


def init_ai_state(c):
    c.i4_tool_checks = []


def _json_safe(obj):
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Fraction):
        return float(obj)
    if isinstance(obj, (list, tuple)):
        return [_json_safe(x) for x in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                continue
            if k.startswith("\0") or k in ("spec", "defs"):
                continue
            if callable(v):
                continue
            out[k] = _json_safe(v)
        return out
    return str(obj)


def _json_safe_shape(shape):
    if shape is None:
        return None
    return _json_safe(shape)


def _format_tool_arg_for_read(compiler, raw_val, ptype, pshape=None):
    from .compiler import base
    plain = base(ptype)
    bprim = compiler.base_prim(plain)
    if raw_val is None:
        return "nothing"
    if isinstance(pshape, dict) and pshape.get("type") == "json" and isinstance(raw_val, (list, dict)):
        return json.dumps(raw_val, ensure_ascii=False)
    if isinstance(raw_val, bool):
        return "yes" if raw_val else "no"
    if isinstance(raw_val, (int, float, Fraction)):
        if bprim == "money":
            return f"${raw_val}"
        if bprim in compiler.currencies:
            sym, _ = compiler.currencies[bprim]
            return f"{sym}{raw_val}" if sym else f"{raw_val} {bprim}"
        if bprim == "percent":
            return f"{raw_val}%"
        return str(raw_val)
    if isinstance(raw_val, list):
        return "\n".join(str(x) for x in raw_val)
    if isinstance(raw_val, dict):
        return json.dumps(raw_val, ensure_ascii=False)
    return str(raw_val)


def _format_clean_tool_val(compiler, val, ptype):
    from .compiler import base, is_list, is_map, is_set, item_type, map_types, set_item_type
    if val is None:
        return "nothing"
    plain = base(compiler.runtime_type(ptype))
    if is_list(plain) or is_set(plain):
        et = item_type(plain) if is_list(plain) else set_item_type(plain)
        return [_format_clean_tool_val(compiler, item, et) for item in val]
    if is_map(plain):
        kt, vt = map_types(plain)
        return {
            as_recorded(k, compiler.runtime_type(kt)): _format_clean_tool_val(compiler, v, vt)
            for k, v in val.pairs
        }
    if isinstance(val, (RecordValue, TaggedValue)) and val.fields and (
            plain in compiler.kinds or plain in compiler.choice_sets):
        held = held_types(val, plain)
        shown = {name: _format_clean_tool_val(compiler, part, held.get(name, "")) for name, part in val.fields}
        return {"variant": val.tag, **shown} if isinstance(val, TaggedValue) else shown
    if compiler.is_measure_type(plain):
        return _with_unit(compiler, as_recorded(val, plain), plain)
    return as_recorded(val, plain)


def _with_unit(compiler, number, type_):
    dimensions = sorted(_dimensions.dimensions_for_type(type_))
    units = [unit for registry in compiler.measure_registries.values() for unit in registry.units.values()
             if unit.scale == 1 and not unit.offset]
    one = number.lstrip("-−") == "1"

    def unit_for(wanted):
        return min((unit for unit in units if sorted(unit.dimensions) == wanted), key=lambda u: u.plural,
                   default=None)

    whole = unit_for(dimensions)
    if whole is not None:
        return f"{number} {whole.name if one else whole.plural}"
    above, below = [], []
    for measure, power in dimensions:
        unit = unit_for([(measure, 1)])
        if unit is None:
            return f"{number} {compiler.measure_label(type_)}"
        prefix = {1: "", 2: "square ", 3: "cubic "}.get(abs(power))
        side = above if power > 0 else below
        side.append((prefix, unit, "" if prefix is not None else f" to the {abs(power)}"))
    words = [f"{prefix or ''}{unit.name if one or place < len(above) - 1 else unit.plural}{suffix}"
             for place, (prefix, unit, suffix) in enumerate(above)]
    words += [f"per {prefix or ''}{unit.name}{suffix}" for prefix, unit, suffix in below]
    return " ".join([number, *words])


def _extract_tool_call(reply):
    if isinstance(reply, dict) and "tool_call" in reply and isinstance(reply["tool_call"], dict):
        tc = reply["tool_call"]
        if isinstance(tc.get("name"), str):
            args = tc.get("args")
            return tc["name"], args if isinstance(args, dict) else {}
    if isinstance(reply, str):
        text = reply.strip()
        if text.startswith("{") and text.endswith("}"):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and "tool_call" in parsed and isinstance(parsed["tool_call"], dict):
                tc = parsed["tool_call"]
                if isinstance(tc.get("name"), str):
                    args = tc.get("args")
                    return tc["name"], args if isinstance(args, dict) else {}
    return None


def _read_tool_limit(c, s):
    s.expect_word("up", hint='Write: allowing up to 4 calls to:', teach="model_form")
    s.expect_word("to", hint='Write: allowing up to 4 calls to:', teach="model_form")
    lim_expr = c.primary(s)
    c.need(s, lim_expr)
    if not lim_expr.literal or c.base_prim(lim_expr.type) != "number":
        s.fail_span('"allowing up to <K> calls" requires a whole number between 1 and 32.', lim_expr.span, teach="count")
    val = lim_expr.fn(None)
    if val.denominator != 1 or not (1 <= int(val) <= 32):
        s.fail_span('"allowing up to <K> calls" requires a whole number between 1 and 32.', lim_expr.span, teach="count")
    if not s.eat_word("calls", "call"):
        s.expect_word("calls", hint='Write: allowing up to 4 calls to:', teach="model_form")
    return int(val)


def _read_changes_under(c, s):
    s.expect_word("changes", teach="authority")
    s.expect_word("under", teach="authority")
    actor_expr = c.primary(s)
    c.need(s, actor_expr)
    if actor_expr.type not in c.kinds or c.kinds[actor_expr.type].is_record:
        s.fail_span('"allowing changes under" needs a thing representing an actor.', actor_expr.span, teach="authority")
    if getattr(actor_expr, "integrity", None) == "opinion":
        s.fail_span(
            f'"{actor_expr.text}" comes from a model or judge opinion and cannot be used as an actor.',
            actor_expr.span,
            teach="evidence",
        )
    return actor_expr


def _match_tool_params(s, params):
    for p in params:
        if s.at_end():
            return False
        if p.prep is not None:
            if not s.eat_word(p.prep):
                return False
        s.eat_word("a", "an", "the")
        pwords = p.name.split()
        for w in pwords:
            if not s.eat_word(w):
                return False
        if s.eat_punct("("):
            depth = 1
            while not s.at_end() and depth > 0:
                tok = s.next()
                if tok.is_punct("("):
                    depth += 1
                elif tok.is_punct(")"):
                    depth -= 1
    return s.at_end()


def _parse_one_tool_line(c, line, allow_changes_actor):
    from .compiler import Sentence, EFFECT_LABELS
    c.line = line
    s = Sentence(line)
    c.needs_block(s, False)
    if s.at_words("work", "out", "the"):
        for _ in range(3):
            s.next()
        wm = c.match_words(s, c.workouts)
        if wm is None:
            s.fail(f'I don\'t know a worked-out value starting with "{s.peek().text}".', s.peek(), teach="unknown")
        wname, wcount = wm
        wtok = s.peek()
        for _ in range(wcount):
            s.next()
        w = c.workouts[wname]
        w.used = True
        if not s.at_end():
            if not _match_tool_params(s, w.params):
                s.fail(f'The roles listed for "the {w.name}" do not match its definition.', wtok, teach="verb_roles")
        c.end(s)
        caller_verb = c.verb
        in_actor = allow_changes_actor is not None or c.in_actor_scope > 0 or getattr(caller_verb, "needs_actor", False)
        c.i4_tool_checks.append(("workout", w, allow_changes_actor is not None, in_actor, caller_verb, line, wtok))
        c.needed_ability_calls.append((w, set(c._active_abilities()), c.verb or c.workout, line, wtok))
        if w.unit is not None and w.unit.kind == "library" and w.unit.name in EXTERNAL_LIBRARIES:
            s.fail(f'"The {w.name}" comes from the {w.unit.name} library, so it cannot be offered as a tool to a model.', wtok, teach="capability")
        if w.asks:
            s.fail(f'"The {w.name}" asks a model or judge, so it cannot be offered as a tool to a model.', wtok, teach="capability")
        for eff in w.direct_effects:
            s.fail(f'"The {w.name}" {EFFECT_LABELS.get(eff, "has external effects")}, so it cannot be offered as a tool to a model.', wtok, teach="capability")
        if getattr(w, "direct_reads_external", None) is not None:
            s.fail(f'"The {w.name}" reads outside state (such as files or the clock), so it cannot be offered as a tool to a model.', wtok, teach="capability")
        if w.returns_protected or c.type_contains_protected(w.type):
            s.fail(f'"The {w.name}" returns private data, so it cannot be offered as a tool to a model.', wtok, teach="privacy")
        param_specs = []
        param_readers = []
        for p in w.params:
            pshape = c.reply_shape(p.type)
            if pshape is None:
                s.fail(f'"The {w.name}" takes {c.describe(p.type)}, which a model cannot pass as a tool argument.', wtok, teach="model_form")
            param_specs.append({"name": p.name, "type": p.type, "shape": _json_safe_shape(pshape)})
            param_readers.append((p.name, p.type, pshape))
        tool_name = f"work out the {w.name}"
        spec = {
            "name": tool_name,
            "kind": "workout",
            "params": param_specs,
            "returns": w.type,
        }
        return {
            "name": tool_name,
            "aliases": (tool_name, f"the {w.name}", w.name),
            "kind": "workout",
            "target": w,
            "spec": spec,
            "param_readers": param_readers,
            "return_type": w.type,
            "line": line,
            "tok": wtok,
        }

    verbs = c.verbs_ahead(s)
    if not verbs:
        s.fail(f'I don\'t know a verb or worked-out value starting with "{s.peek().text}".', s.peek(), teach="unknown_verb")
    vkey, vcount = verbs[0]
    vtok = s.peek()
    for _ in range(vcount):
        s.next()
    shapes = list(c.procs[vkey].shapes)
    chosen = None
    saved_i = s.i
    for sh in shapes:
        s.i = saved_i
        if s.at_end() and len(shapes) == 1:
            chosen = sh
            break
        if _match_tool_params(s, sh.params):
            chosen = sh
            break
    if chosen is None:
        if len(shapes) == 1 and s.at_end():
            chosen = shapes[0]
        else:
            s.i = saved_i
            s.fail(f'The roles listed for "{vkey}" do not match its definition.', vtok, teach="verb_roles")
    c.end(s)
    chosen.used = True
    from . import _counterfactual_syntax as counterfactual_syntax
    counterfactual_syntax.record_counterfactual_call(c, chosen, line)
    if getattr(c.verb, "effects", None) is not None:
        c.call_edges.append((c.verb, chosen, {}, line))
    if c.current_reaction_effects is not None:
        c.current_reaction_effects.called_procs.append((chosen, line))
    caller_verb = c.verb
    in_actor = allow_changes_actor is not None or c.in_actor_scope > 0 or getattr(caller_verb, "needs_actor", False)
    c.i4_tool_checks.append(("proc", chosen, allow_changes_actor is not None, in_actor, caller_verb, line, vtok))
    c.needed_ability_calls.append((chosen, set(c._active_abilities()), c.verb or c.workout, line, vtok))
    c.authority_checks.append((chosen, allow_changes_actor is not None or c.in_actor_scope > 0, c.verb, line, vtok))
    if chosen.unit is not None and chosen.unit.kind == "library" and chosen.unit.name in EXTERNAL_LIBRARIES:
        s.fail(f'"{chosen.verb.capitalize()}" comes from the {chosen.unit.name} library, so it cannot be offered as a tool to a model.', vtok, teach="capability")
    for eff in chosen.direct_effects:
        s.fail(f'"{chosen.verb.capitalize()}" {EFFECT_LABELS.get(eff, "has external effects")}, so it cannot be offered as a tool to a model.', vtok, teach="capability")
    if getattr(chosen, "direct_reads_external", None) is not None:
        s.fail(f'"{chosen.verb.capitalize()}" reads outside state (such as files or the clock), so it cannot be offered as a tool to a model.', vtok, teach="capability")
    if getattr(chosen, "direct_waits", None) is not None:
        s.fail(f'"{chosen.verb.capitalize()}" waits or runs concurrently, so it cannot be offered as a tool to a model.', vtok, teach="capability")
    if getattr(chosen, "direct_ends", None) is not None:
        s.fail(f'"{chosen.verb.capitalize()}" ends the program, so it cannot be offered as a tool to a model.', vtok, teach="capability")
    if chosen.returns_protected or (chosen.return_type is not None and c.type_contains_protected(chosen.return_type)):
        s.fail(f'"{chosen.verb.capitalize()}" returns private data, so it cannot be offered as a tool to a model.', vtok, teach="privacy")
    if allow_changes_actor is None and _tool_proc_mutates(c, chosen):
        s.fail(
            f'"{chosen.verb.capitalize()}" changes world state, so a model cannot call it unless changes are explicitly permitted under an actor.',
            vtok,
            teach="authority",
        )
    if chosen.verb in c.authority_rules:
        for r in c.authority_rules[chosen.verb]:
            if r.kind == "deny_model" and r.cond_sym is None:
                s.fail(f'"{chosen.verb.capitalize()}" cannot be offered to a model: {r.text}', vtok, teach="authority")
            if r.kind == "deny_all" and r.cond_sym is None:
                s.fail(f'"{chosen.verb.capitalize()}" is forbidden: {r.text}', vtok, teach="authority")
    param_specs = []
    param_readers = []
    for p in chosen.params:
        pshape = c.reply_shape(p.type)
        if pshape is None:
            s.fail(f'"{chosen.verb.capitalize()}" takes {c.describe(p.type)}, which a model cannot pass as a tool argument.', vtok, teach="model_form")
        param_specs.append({"name": p.name, "type": p.type, "shape": _json_safe_shape(pshape)})
        param_readers.append((p.name, p.type, pshape))
    spec = {
        "name": chosen.verb,
        "kind": "verb",
        "params": param_specs,
        "returns": chosen.return_type or "nothing",
    }
    return {
        "name": chosen.verb,
        "aliases": (chosen.verb,),
        "kind": "proc",
        "target": chosen,
        "spec": spec,
        "param_readers": param_readers,
        "return_type": chosen.return_type,
        "line": line,
        "tok": vtok,
    }


def _triggered_reactions_for_effects(c, eff_obj, nonlocal_ids):
    if eff_obj is None:
        return ()
    boundary = getattr(eff_obj, "boundary", None)
    scope_locals = set(boundary.names.values()) if boundary is not None else set()
    kinds = {k[1] for k, _, _ in eff_obj.changes if k[0] in ("field", "mark", "things")}
    touches_global = any(
        (k[0] == "var" and k[1] not in scope_locals and k[1].slot in c.globals.names)
        or k[0] in ("things", "file", "library")
        for k, _, _ in eff_obj.changes
    )
    hit = []
    for reacting, rx_eff in c.reaction_effects:
        triggers = (touches_global and id(rx_eff) in nonlocal_ids) or any(
            reacting == k or c.is_subkind(k, reacting) or c.is_subkind(reacting, k)
            for k in kinds
        )
        if triggers:
            hit.append(rx_eff)
    return hit


def _tool_proc_mutates(compiler, proc):
    reachable, _ = _reachable_callables(compiler, proc)
    return any(compiler._proc_mutates_world(item) for item in reachable)


def _private_roles_for_tool(c, reachable, all_callables_by_id, global_tainted):
    reachable_ids = {id(item) for item in reachable}
    private_roles = set()
    changed = True
    while changed:
        changed = False
        for caller, callee, arg_info, _, _ in getattr(c, "privacy_call_sites", ()):
            if caller is None or callee is None or id(caller) not in reachable_ids or id(callee) not in reachable_ids:
                continue
            for pname, info in arg_info.items():
                is_protected, _, role_deps, _, global_deps, call_deps = info
                is_private = bool(is_protected)
                if not is_private and any(dep in global_tainted for dep in global_deps):
                    is_private = True
                if not is_private:
                    for dep in call_deps:
                        source = all_callables_by_id.get(dep)
                        if source is not None and (
                            getattr(source, "returns_protected", False)
                            or any(gdep in global_tainted for gdep in getattr(source, "result_global_deps", ()))
                        ):
                            is_private = True
                            break
                if not is_private and any((id(caller), role) in private_roles for role in role_deps):
                    is_private = True
                key = (id(callee), pname)
                if is_private and key not in private_roles:
                    private_roles.add(key)
                    changed = True
    return private_roles


def _resolve_verb_bindings(bindings):
    targets = []
    opaque = False
    seen = set()
    queue = list(bindings)
    while queue:
        vb = queue.pop(0)
        if vb is None or id(vb) in seen:
            continue
        seen.add(id(vb))
        if getattr(vb, "empty", False):
            continue
        if getattr(vb, "verb_opaque", False):
            opaque = True
        vts = getattr(vb, "verb_targets", ())
        srcs = getattr(vb, "verb_source_bindings", ())
        if not vts and not srcs:
            opaque = True
        targets.extend(vts)
        queue.extend(srcs)
    return targets, opaque


def _reachable_callables(c, start_target):
    from .compiler import Effects
    adj = {}
    for caller, callee, _, _ in c.call_edges:
        adj.setdefault(id(caller), []).append(callee)
    nonlocal_ids = {id(e) for e in getattr(c, "nonlocal_reactions", ())}
    settled_effs = list(getattr(c, "settled_effects", ()))
    keeper_effs = list(getattr(c, "keeper_effects", ()))
    seen = {id(start_target)}
    queue = [start_target]
    out = [start_target]
    opaque_verb = False
    added_global_reactive = False
    while queue:
        cur = queue.pop(0)
        neighbors = list(adj.get(id(cur), ()))
        for cw, _ in getattr(cur, "called_workouts", ()):
            neighbors.append(cw)
        for cp, _ in getattr(cur, "called_procs", ()):
            neighbors.append(cp)
        for rc in getattr(cur, "referenced_callables", ()):
            neighbors.append(rc)
        vbindings = getattr(cur, "referenced_verb_bindings", ())
        if vbindings:
            vts, is_op = _resolve_verb_bindings(vbindings)
            if is_op:
                opaque_verb = True
            neighbors.extend(vts)
        eff_obj = cur if isinstance(cur, Effects) else getattr(cur, "effects", None)
        if eff_obj is not None:
            neighbors.extend(_triggered_reactions_for_effects(c, eff_obj, nonlocal_ids))
            if eff_obj.changes and not added_global_reactive:
                added_global_reactive = True
                neighbors.extend(settled_effs)
                neighbors.extend(keeper_effs)
        for nxt in neighbors:
            if id(nxt) not in seen:
                seen.add(id(nxt))
                queue.append(nxt)
                out.append(nxt)
    return out, opaque_verb


def _mutated_kinds_for_reachable(c, reachable):
    from .compiler import Effects
    mutated = set()
    any_change = False
    for r in reachable:
        eff = r if isinstance(r, Effects) else getattr(r, "effects", None)
        if eff is None or not eff.changes:
            continue
        any_change = True
        for k, _, _ in eff.changes:
            if k[0] in ("field", "mark", "things"):
                mutated.add(k[1])
    return mutated, any_change


def _kind_or_parent_has_private_rule(c, kind_name, global_tainted):
    seen = set()
    cur = kind_name
    while cur is not None and cur not in seen:
        seen.add(cur)
        K = c.kinds.get(cur)
        if K is None:
            break
        for rule in getattr(K, "rules", ()):
            if getattr(rule, "has_private_dep", False) or any(d in global_tainted for d in getattr(rule, "global_deps", ())):
                return True
        for ur in getattr(c, "unique_rules", ()):
            if ur.kind == cur or c.is_subkind(cur, ur.kind) or c.is_subkind(ur.kind, cur):
                UK = c.kinds.get(ur.kind)
                if (UK is not None and ur.prop in UK.private_fields) or ur.prop in K.private_fields:
                    return True
        cur = K.parent
    return False


def check_i4_tools_post(c, linting=False):
    from .compiler import EFFECT_LABELS
    global_tainted = getattr(c, "privacy_global_tainted", {})
    all_callables_by_id = c.callables_by_id()
    errors = []
    for kind, target, allow_changes, in_actor, caller_verb, line, tok in c.i4_tool_checks:
        label = f'"The {target.name}"' if kind == "workout" else f'"{target.verb.capitalize()}"'
        reachable, opaque_verb = _reachable_callables(c, target)
        reachable_ids = {id(r) for r in reachable}
        seed_targets = []
        for item in tuple(reachable):
            spends_expr = getattr(item, "spends_expr", None)
            for dep in getattr(spends_expr, "call_deps", ()):
                callee = all_callables_by_id.get(dep)
                if callee is not None:
                    seed_targets.append(callee)
            spends_effects = getattr(spends_expr, "effects", None)
            if spends_effects is not None:
                seed_targets.append(spends_effects)
            verb = getattr(item, "verb", None)
            if verb is not None:
                for rule in c.authority_rules.get(verb, ()):
                    for dep in getattr(rule, "call_deps", ()):
                        callee = all_callables_by_id.get(dep)
                        if callee is not None:
                            seed_targets.append(callee)
                    effects = getattr(rule, "effects", None)
                    if effects is not None:
                        seed_targets.append(effects)
        assumptions_checked = _mutated_kinds_for_reachable(c, reachable)[1] or any(
            getattr(item, "spends_expr", None) is not None for item in reachable
        )
        if assumptions_checked:
            for assumption in getattr(c, "assumptions", {}).values():
                for dep in getattr(assumption, "call_deps", ()):
                    callee = all_callables_by_id.get(dep)
                    if callee is not None:
                        seed_targets.append(callee)
                effects = getattr(assumption, "effects", None)
                if effects is not None:
                    seed_targets.append(effects)
        for seed in seed_targets:
            extra, extra_opaque = _reachable_callables(c, seed)
            opaque_verb = opaque_verb or extra_opaque
            for item in extra:
                if id(item) not in reachable_ids:
                    reachable_ids.add(id(item))
                    reachable.append(item)
        private_roles = _private_roles_for_tool(c, reachable, all_callables_by_id, global_tainted)
        ext_lib = next(
            (r.unit.name for r in reachable if getattr(r, "unit", None) is not None and r.unit.kind == "library" and r.unit.name in EXTERNAL_LIBRARIES),
            None,
        )
        if ext_lib is not None:
            errors.append(EnglishError(
                f'{label} uses the {ext_lib} library, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        actual_eff = getattr(target, "actual_effects", {})
        if actual_eff:
            eff = next(iter(actual_eff))
            errors.append(EnglishError(
                f'{label} {EFFECT_LABELS.get(eff, "has external effects")}, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if getattr(target, "actual_reads_external", None) is not None or getattr(target, "direct_reads_external", None) is not None:
            errors.append(EnglishError(
                f'{label} reads outside state (such as files or the clock), so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(getattr(r, "actual_waits", None) is not None or getattr(r, "direct_waits", None) is not None for r in reachable):
            errors.append(EnglishError(
                f'{label} waits or runs concurrently, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(getattr(r, "actual_ends", None) is not None or getattr(r, "direct_ends", None) is not None for r in reachable):
            errors.append(EnglishError(
                f'{label} ends the program, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(getattr(r, "asks", False) for r in reachable):
            errors.append(EnglishError(
                f'{label} asks a model or judge, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if opaque_verb or any(getattr(r, "uses_opaque_verb", False) for r in reachable):
            errors.append(EnglishError(
                f'{label} calls a dynamic verb value, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(
            getattr(r, "uses_contract_dispatch", False)
            or getattr(r, "is_contract_stub", False)
            or getattr(r, "needed_abilities", None)
            for r in reachable
        ):
            errors.append(EnglishError(
                f'{label} calls a contract ability, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(getattr(r, "actual_reads_external", None) is not None or getattr(r, "direct_reads_external", None) is not None for r in reachable):
            errors.append(EnglishError(
                f'{label} reads outside state (such as files or the clock), so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        if any(getattr(r, "actual_effects", None) or getattr(r, "direct_effects", None) for r in reachable):
            eff_target = next(r for r in reachable if getattr(r, "actual_effects", None) or getattr(r, "direct_effects", None))
            eff_map = getattr(eff_target, "actual_effects", None) or getattr(eff_target, "direct_effects", None)
            eff = next(iter(eff_map))
            errors.append(EnglishError(
                f'{label} {EFFECT_LABELS.get(eff, "has external effects")}, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="capability",
            ))
            continue
        ret_tainted = getattr(target, "returns_protected", False) or any(
            dep in global_tainted for dep in getattr(target, "result_global_deps", ())
        )
        if not ret_tainted:
            for cid in getattr(target, "result_call_deps", ()):
                callee = all_callables_by_id.get(cid)
                if callee is not None and (
                    getattr(callee, "returns_protected", False)
                    or any(dep in global_tainted for dep in getattr(callee, "result_global_deps", ()))
                ):
                    ret_tainted = True
                    break
        oracle_tainted = False
        authority_tainted = False
        for r in reachable:
            if getattr(r, "protected_oracle", False):
                oracle_tainted = True
                break
            if any(dep in global_tainted for dep in getattr(r, "oracle_global_deps", ())):
                oracle_tainted = True
                break
            for cid in getattr(r, "oracle_call_deps", ()):
                callee = all_callables_by_id.get(cid)
                if callee is not None and (
                    getattr(callee, "returns_protected", False)
                    or any(dep in global_tainted for dep in getattr(callee, "result_global_deps", ()))
                ):
                    oracle_tainted = True
                    break
            if oracle_tainted:
                break
        for item in reachable:
            spends_expr = getattr(item, "spends_expr", None)
            if spends_expr is not None and (
                getattr(spends_expr, "protected", False)
                or any(dep in global_tainted for dep in getattr(spends_expr, "global_deps", ()))
                or any((id(item), role) in private_roles for role in getattr(spends_expr, "role_deps", ()))
                or any(
                    (callee := all_callables_by_id.get(dep)) is not None and (
                        getattr(callee, "returns_protected", False)
                        or any(gdep in global_tainted for gdep in getattr(callee, "result_global_deps", ()))
                    )
                    for dep in getattr(spends_expr, "call_deps", ())
                )
            ):
                authority_tainted = True
                break
            verb = getattr(item, "verb", None)
            rules = c.authority_rules.get(verb, ()) if verb is not None else ()
            for rule in rules:
                if (
                    getattr(rule, "has_private_dep", False)
                    or any(dep in global_tainted for dep in getattr(rule, "global_deps", ()))
                    or any((id(item), role) in private_roles for role in getattr(rule, "role_deps", ()))
                    or any(
                        (callee := all_callables_by_id.get(dep)) is not None and (
                            getattr(callee, "returns_protected", False)
                            or any(gdep in global_tainted for gdep in getattr(callee, "result_global_deps", ()))
                        )
                        for dep in getattr(rule, "call_deps", ())
                    )
                ):
                    authority_tainted = True
                    break
            if authority_tainted:
                break
        mut_kinds, any_change = _mutated_kinds_for_reachable(c, reachable)
        if not oracle_tainted and any_change:
            if any(_kind_or_parent_has_private_rule(c, mk, global_tainted) for mk in mut_kinds):
                oracle_tainted = True
            elif any(
                getattr(a, "has_private_dep", False)
                or any(dep in global_tainted for dep in getattr(a, "global_deps", ()))
                or any(
                    (id(item), role) in private_roles
                    for item in reachable
                    for role in getattr(a, "role_deps", ())
                )
                or any(
                    (callee := all_callables_by_id.get(dep)) is not None and (
                        getattr(callee, "returns_protected", False)
                        or any(gdep in global_tainted for gdep in getattr(callee, "result_global_deps", ()))
                    )
                    for dep in getattr(a, "call_deps", ())
                )
                for a in getattr(c, "assumptions", {}).values()
            ):
                oracle_tainted = True
        if ret_tainted or oracle_tainted or authority_tainted:
            errors.append(EnglishError(
                f'{label} depends on private data, so it cannot be offered as a tool to a model.',
                line, tok.col, max(1, len(tok.text)), teach="privacy",
            ))
            continue
        if kind == "proc":
            mutates = _tool_proc_mutates(c, target)
            if not allow_changes and mutates:
                errors.append(EnglishError(
                    f'{label} changes world state, so a model cannot call it unless changes are explicitly permitted under an actor.',
                    line, tok.col, max(1, len(tok.text)), teach="authority",
                ))
                continue
        if not in_actor:
            if any(getattr(r, "needs_actor", False) for r in reachable) and not getattr(caller_verb, "needs_actor", False):
                errors.append(EnglishError(
                    f'{label} needs an actor, so a model cannot call it without an actor in scope.',
                    line, tok.col, max(1, len(tok.text)), teach="authority",
                ))
                continue
        blocked_rule = None
        for r_proc in reachable:
            rverb = getattr(r_proc, "verb", None)
            if rverb is None:
                continue
            for r in c.authority_rules.get(rverb, ()):
                if r.kind in ("deny_model", "deny_all") and r.cond_sym is None:
                    blocked_rule = r
                    break
            if blocked_rule is not None:
                break
        if blocked_rule is not None:
            errors.append(EnglishError(
                f'{label} cannot be offered to a model: {blocked_rule.text}',
                line, tok.col, max(1, len(tok.text)), teach="authority",
            ))
            continue
        est_blocked = False
        for r_proc in reachable:
            if getattr(r_proc, "has_establish", False):
                errors.append(EnglishError(
                    f'{label} establishes verified evidence, so it cannot be offered as a tool to a model.',
                    line, tok.col, max(1, len(tok.text)), teach="evidence",
                ))
                est_blocked = True
                break
            for fkey in getattr(r_proc, "written_fields_set", ()):
                if fkey in getattr(c, "no_opinion_establish_rules", {}):
                    rule_txt = c.no_opinion_establish_rules[fkey][3]
                    errors.append(EnglishError(
                        f'{label} cannot be offered as a tool to a model because "{rule_txt}" forbids a model from establishing that property.',
                        line, tok.col, max(1, len(tok.text)), teach="evidence",
                    ))
                    est_blocked = True
                    break
            if est_blocked:
                break
        if est_blocked:
            continue
    if errors:
        if linting and c.lint is not None:
            for e in errors:
                c.lint.add(e, "error")
        else:
            raise errors[0]


def parse_ask_model_tools(c, s):
    s.eat_punct(",")
    s.expect_word("allowing", teach="model_form")
    max_calls = None
    actor_expr = None
    if s.at_word("changes"):
        actor_expr = _read_changes_under(c, s)
        s.eat_punct(",")
        s.eat_word("and")
        s.eat_word("allowing")
        max_calls = _read_tool_limit(c, s)
    else:
        max_calls = _read_tool_limit(c, s)
        if s.eat_punct(","):
            s.eat_word("allowing")
            actor_expr = _read_changes_under(c, s)
            s.eat_punct(",")
        elif s.at_words("and", "allowing") or s.at_words("and", "changes"):
            s.next()
            s.eat_word("allowing")
            actor_expr = _read_changes_under(c, s)
        elif s.at_words("allowing", "changes"):
            s.next()
            actor_expr = _read_changes_under(c, s)
            s.eat_punct(",")
    s.expect_word("to", hint='Write: allowing up to 4 calls to:', teach="model_form")
    c.end(s)
    if not s.line.children:
        s.fail('List at least one allowed tool indented under "allowing up to ... calls to:".', s.toks[0], teach="model_form")
    tools = []
    seen_targets = set()
    name_counts = {}
    for child in s.line.children:
        entry = _parse_one_tool_line(c, child, actor_expr)
        tid = (entry["kind"], id(entry["target"]))
        if tid in seen_targets:
            raise EnglishError(
                f'"{entry["name"]}" is listed twice in the allowed tools.',
                entry["line"], entry["tok"].col, max(1, len(entry["tok"].text)), teach="taken",
            )
        seen_targets.add(tid)
        name_counts[entry["name"].lower()] = name_counts.get(entry["name"].lower(), 0) + 1
        tools.append(entry)
    for entry in tools:
        if name_counts[entry["name"].lower()] > 1 and entry["kind"] == "proc":
            sig = " ".join(
                (f"{p.prep} {p.name}" if p.prep else p.name)
                for p in entry["target"].params
            )
            full_name = f"{entry['name']} ({sig})" if sig else entry["name"]
            entry["name"] = full_name
            entry["aliases"] = (full_name,)
            entry["spec"] = dict(entry["spec"], name=full_name)
    return {
        "max_calls": max_calls,
        "actor_expr": actor_expr,
        "tools": tools,
    }


def _validate_and_invoke_tool(compiler, env, tool_entry, raw_args, actor_obj, line):
    from ._live_upgrades import steps_in_use
    from .compiler import CALL_LIMIT, ModelRequest, _Answer, _StopVerb, base, is_list, is_opt, item_type
    from . import _policy_syntax as policy_syntax

    world = env.world
    target = tool_entry["target"]
    parsed_vals = {}
    clean_args = {}
    for pname, ptype, pshape in tool_entry["param_readers"]:
        if pname not in raw_args:
            return None, clean_args, f'Missing argument "{pname}" for "{tool_entry["name"]}".'
        raw_item = raw_args[pname]
        if raw_item is None and not is_opt(ptype):
            return None, clean_args, f'Argument "{pname}" for "{tool_entry["name"]}" cannot be nothing.'
        if (
            isinstance(raw_item, list)
            and is_list(base(ptype))
            and isinstance(pshape, dict)
            and pshape.get("type") == "list"
        ):
            et = item_type(base(ptype))
            eshape = compiler.reply_shape(et)
            parsed_items = []
            for elem in raw_item:
                if elem is None:
                    return None, clean_args, f'An item in "{pname}" for "{tool_entry["name"]}" cannot be nothing.'
                et_text = _format_tool_arg_for_read(compiler, elem, et, eshape)
                ereq = ModelRequest(f"tool argument {pname}", None, eshape)
                ereq.attempts = 1
                try:
                    eok, eval_v = ereq.read(et_text)
                except EnglishError as err:
                    return None, clean_args, err.message
                if not eok:
                    return None, clean_args, ereq.complaint or f'An item in "{pname}" does not fit {et}.'
                parsed_items.append(eval_v)
            val = tuple(parsed_items)
        else:
            raw_text = _format_tool_arg_for_read(compiler, raw_item, ptype, pshape)
            req = ModelRequest(f"tool argument {pname}", None, pshape)
            req.attempts = 1
            try:
                ok, val = req.read(raw_text)
            except EnglishError as err:
                return None, clean_args, err.message
            if not ok:
                return None, clean_args, req.complaint or f'Argument "{pname}" does not fit {ptype}.'
        parsed_vals[pname] = val
        clean_args[pname] = _format_clean_tool_val(compiler, val, ptype)

    frame = Env(world.globals)
    for p in target.params:
        frame.vars[p.name] = parsed_vals[p.name]

    for pre_fn, pre_text in getattr(target, "pre_fns", ()):
        try:
            ok_pre = bool(pre_fn(frame))
        except EnglishError as err:
            if err.recoverable:
                return None, clean_args, f'The tool rejected those arguments: {err.message}'
            raise
        if not ok_pre:
            return None, clean_args, f'The tool rejected those arguments because {pre_text}.'

    is_mut = tool_entry["kind"] == "proc" and _tool_proc_mutates(compiler, target)
    undo = world.snapshot(env) if is_mut else None
    saved_tainted = world.model_tainted
    world.model_tainted = True
    pushed_actor = False
    if actor_obj is not None:
        world.actor_stack.append(actor_obj)
        pushed_actor = True
    world.depth += 1
    answered = False
    answer_val = None
    try:
        if world.depth > CALL_LIMIT:
            raise EnglishError(f'"{tool_entry["name"]}" nested too deeply.', line, stage="run", recoverable=True, teach="depth")
        if tool_entry["kind"] == "proc":
            auth_rules = compiler.authority_rules.get(target.verb)
            if auth_rules:
                policy_syntax.evaluate_authority_for_call(world, target, frame.vars, auth_rules, line)
        for st in steps_in_use(world, target, frame):
            st(frame)
    except _Answer as ans:
        answered = True
        answer_val = ans.value
    except _StopVerb:
        pass
    except EnglishError as err:
        if err.recoverable:
            if undo is not None:
                undo()
            return None, clean_args, err.message
        raise
    finally:
        world.depth -= 1
        if pushed_actor:
            world.actor_stack.pop()
        world.model_tainted = saved_tainted

    ret_type = tool_entry["return_type"]
    if ret_type is not None:
        if not answered:
            if undo is not None:
                undo()
            return None, clean_args, f'"{tool_entry["name"]}" finished without an answer.'
        return _format_clean_tool_val(compiler, answer_val, ret_type), clean_args, None
    return "done", clean_args, None


async def _run_model_with_tools_async(compiler, env, asked, about, shape, tool_cfg, where_check, where_text, line, key):
    from .compiler import ModelRequest, metered_answer

    world = env.world
    listener = _model_tool_listener(world)
    actor_obj = alive(tool_cfg["actor_expr"].fn(env)) if tool_cfg["actor_expr"] is not None else None
    max_calls = tool_cfg["max_calls"]
    tool_map = {}
    tool_specs = []
    for entry in tool_cfg["tools"]:
        tool_specs.append(_json_safe(entry["spec"]))
        for alias in entry["aliases"]:
            tool_map[alias.lower()] = entry
    request = ModelRequest(asked, about, shape, where_check=where_check, where_text=where_text)
    tool_history = []
    tool_trace = []
    calls_used = 0
    final_turn_sent = False
    while True:
        fresh, complaint = request.arguments()
        fresh = _json_safe(fresh)
        fresh["tools"] = [dict(ts) for ts in tool_specs]
        fresh["max_tool_calls"] = 0 if final_turn_sent else max_calls - calls_used
        fresh["tool_history"] = [dict(h) for h in tool_history]
        raw_reply = await metered_answer(world, "model", listener, asked, about, fresh, complaint)
        tc = _extract_tool_call(raw_reply)
        if tc is not None:
            tname, raw_args = tc
            if final_turn_sent:
                raise EnglishError(
                    f"The model used all {max_calls} allowed tool calls without giving a final reply.",
                    line, stage="run", recoverable=True, problem="model budget", teach="model_budget",
                )
            calls_used += 1
            if calls_used > max_calls:
                final_turn_sent = True
                request.attempts = max(0, request.attempts - 1)
                request.complaint = "No more tool calls are allowed; give your final reply now."
                continue
            entry = tool_map.get(tname.strip().lower())
            if entry is None:
                err_msg = f'"{tname}" is not an allowed tool.'
                rec = {"tool": tname, "args": _json_safe(dict(raw_args)), "result": None, "error": err_msg}
                tool_history.append(rec)
                tool_trace.append(rec)
                request.attempts = max(0, request.attempts - 1)
                request.complaint = err_msg
                if calls_used == max_calls:
                    final_turn_sent = True
                    request.complaint = err_msg + " No more tool calls are allowed; give your final reply now."
                continue
            res_text, clean_args, err_msg = _validate_and_invoke_tool(compiler, env, entry, raw_args, actor_obj, line)
            rec = {"tool": entry["name"], "args": clean_args, "result": res_text, "error": err_msg}
            tool_history.append(rec)
            tool_trace.append(rec)
            request.attempts = max(0, request.attempts - 1)
            request.complaint = err_msg
            if calls_used == max_calls:
                final_turn_sent = True
                if request.complaint:
                    request.complaint += " No more tool calls are allowed; give your final reply now."
                else:
                    request.complaint = "No more tool calls are allowed; give your final reply now."
            continue
        read, value = request.read(raw_reply)
        if read:
            world.tool_traces.append({"kind": "ask_tools", "question": asked, "tool_trace": list(tool_trace)})
            world.given[key] = value
            return
        if final_turn_sent:
            raise EnglishError(
                f"The model used all {max_calls} allowed tool calls without giving a final reply.",
                line, stage="run", recoverable=True, problem="model budget", teach="model_budget",
            )


def _model_tool_listener(world):
    from .compiler import _Answer

    active_m = world.active_handler("model")
    listener = world.model
    if active_m is not None:
        if isinstance(active_m, tuple) and len(active_m) >= 2:
            listener = active_m[1]
        elif isinstance(active_m, ProviderValue):
            pverb = (
                active_m.verbs.get("reply")
                or active_m.verbs.get("respond")
                or active_m.verbs.get("answer")
                or (next(iter(active_m.verbs.values())) if active_m.verbs else None)
            )
            if pverb is not None:
                def provider_listener(q, st, sh, comp, pv=pverb):
                    frame = Env(world.globals)
                    for p, v in zip(pv.params, [q, st or ""]):
                        frame.vars[p.name] = v
                    try:
                        for sentence in pv.body:
                            sentence(frame)
                    except _Answer as answer:
                        return answer.value
                    return ""
                listener = provider_listener
        elif callable(active_m):
            listener = active_m
    return listener


def run_model_with_tools(compiler, env, asked, about, shape, tool_cfg, where_check=None, where_text=None, line=None):
    from .compiler import ModelRequest, metered_call

    world = env.world
    if world.awaiting:
        from .compiler import _NeedAnswer
        key = ("model_tools", world.strands.current)
        if key in world.given:
            return world.given.pop(key)
        raise _NeedAnswer(lambda: _run_model_with_tools_async(
            compiler, env, asked, about, shape, tool_cfg, where_check, where_text, line, key,
        ))
    listener = _model_tool_listener(world)

    actor_obj = alive(tool_cfg["actor_expr"].fn(env)) if tool_cfg["actor_expr"] is not None else None
    max_calls = tool_cfg["max_calls"]
    tool_map = {}
    tool_specs = []
    for entry in tool_cfg["tools"]:
        tool_specs.append(_json_safe(entry["spec"]))
        for alias in entry["aliases"]:
            tool_map[alias.lower()] = entry

    request = ModelRequest(asked, about, shape, where_check=where_check, where_text=where_text)
    tool_history = []
    tool_trace = []
    calls_used = 0
    final_turn_sent = False

    while True:
        fresh, complaint = request.arguments()
        fresh = _json_safe(fresh)
        fresh["tools"] = [dict(ts) for ts in tool_specs]
        fresh["max_tool_calls"] = 0 if final_turn_sent else (max_calls - calls_used)
        fresh["tool_history"] = [dict(h) for h in tool_history]
        raw_reply = metered_call(world, "model", listener, asked, about, fresh, complaint)
        tc = _extract_tool_call(raw_reply)
        if tc is not None:
            tname, raw_args = tc
            if final_turn_sent:
                raise EnglishError(
                    f"The model used all {max_calls} allowed tool calls without giving a final reply.",
                    line, stage="run", recoverable=True, problem="model budget", teach="model_budget",
                )
            calls_used += 1
            if calls_used > max_calls:
                final_turn_sent = True
                request.attempts = max(0, request.attempts - 1)
                request.complaint = "No more tool calls are allowed; give your final reply now."
                continue
            entry = tool_map.get(tname.strip().lower())
            if entry is None:
                err_msg = f'"{tname}" is not an allowed tool.'
                rec = {"tool": tname, "args": _json_safe(dict(raw_args)), "result": None, "error": err_msg}
                tool_history.append(rec)
                tool_trace.append(rec)
                request.attempts = max(0, request.attempts - 1)
                request.complaint = err_msg
                if calls_used == max_calls:
                    final_turn_sent = True
                    request.complaint = err_msg + " No more tool calls are allowed; give your final reply now."
                continue
            res_text, clean_args, err_msg = _validate_and_invoke_tool(compiler, env, entry, raw_args, actor_obj, line)
            rec = {"tool": entry["name"], "args": clean_args, "result": res_text, "error": err_msg}
            tool_history.append(rec)
            tool_trace.append(rec)
            request.attempts = max(0, request.attempts - 1)
            if err_msg is not None:
                request.complaint = err_msg
            else:
                request.complaint = None
            if calls_used == max_calls:
                final_turn_sent = True
                if request.complaint:
                    request.complaint += " No more tool calls are allowed; give your final reply now."
                else:
                    request.complaint = "No more tool calls are allowed; give your final reply now."
            continue

        read, value = request.read(raw_reply)
        if read:
            world.tool_traces.append({
                "kind": "ask_tools",
                "question": asked,
                "tool_trace": list(tool_trace),
            })
            return value
        if final_turn_sent:
            raise EnglishError(
                f"The model used all {max_calls} allowed tool calls without giving a final reply.",
                line, stage="run", recoverable=True, problem="model budget", teach="model_budget",
            )
