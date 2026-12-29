from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import inspect

from . import _policy_syntax, _retention, _snapshot_syntax, _step_changes
from .lexer import EnglishError, swap
from ._allowance import charged_since, refund
from .runtime import Env, Thing


@dataclass(frozen=True)
class SUndoStep:
    line: object
    step_name: str | None = None


@dataclass(frozen=True)
class Compensator:
    target_proc: object
    params: tuple
    body: tuple
    line: object
    comp_proc: object = None
    effects: object = None


@dataclass
class _StepEffectTracker:
    line: object
    literal_name: str | None = None
    step_sym: object = None
    direct_effects: dict = field(default_factory=dict)
    direct_waits: object = None
    may_wait: bool = False
    direct_ends: object = None
    called_procs: list = field(default_factory=list)
    called_workouts: list = field(default_factory=list)
    mutated_kinds: set = field(default_factory=set)
    touches_global: bool = False


@dataclass
class _ActiveStep:
    name: str
    calls: list = field(default_factory=list)
    uncompensated_effects: list = field(default_factory=list)
    compensated_depth: int = 0
    in_flight: tuple | None = None
    reacting: int = 0
    governed: list = field(default_factory=list)


@dataclass
class _StepRecord:
    name: str
    changes: object
    calls: tuple
    uncompensated_effects: tuple
    reversed_done: bool = False
    forgotten: bool = False
    compensated_count: int = 0
    reversed_log: tuple = ()
    compensated_log: list = field(default_factory=list)
    left_log: tuple = ()
    spent: dict = field(default_factory=dict)
    governed: tuple = ()
    later: dict = field(default_factory=dict)  # index of a change -> [(what it became, the line that did that)]


def _own_call(compiler, verb, env):
    """The call of a governed verb that a step written inside it belongs to, if any."""
    if verb is None or not compiler.authority_rules.get(verb.verb):
        return []
    names = [param.name for param in verb.params]
    while env is not None and not all(name in env.vars for name in names):
        env = env.parent
    return [(verb, {} if env is None else {name: env.vars[name] for name in names})]


def _give_back(world, record, stays):
    """Return the step's declared charges: those for what has been put back, then those for what was compensated."""
    refund(world, {entry: amount for entry, amount in record.spent.items() if entry[2] == stays})


def _bucket(owner, attr, factory):
    value = getattr(owner, attr, None)
    if value is None:
        value = factory()
        setattr(owner, attr, value)
    return value


def _line_starts(line, terminator, *words):
    toks = line.tokens
    return (
        len(toks) > len(words)
        and line.terminator == terminator
        and all(toks[i].is_word(word) for i, word in enumerate(words))
    )


def compensation_procs(c):
    return [comp.comp_proc for comp in _bucket(c, "undo_compensators", dict).values() if comp.comp_proc is not None]


def compensations_of(c, step_name):
    """The compensations an "Undo" of this step may run; of any step, if its name is only known while running."""
    reach = _bucket(c, "undo_reach", dict)
    if step_name is None or None in reach or step_name not in reach:
        procs = set().union(*reach.values()) if reach else set()
    else:
        procs = reach[step_name]
    return [comp.comp_proc for proc, comp in _bucket(c, "undo_compensators", dict).items()
            if proc in procs and comp.comp_proc is not None]


def compensator_line_ahead(line):
    return _line_starts(line, ":", "to", "compensate", "for")


def compensator_ahead(s):
    return s.at_words("compensate", "for")


def step_line_ahead(line):
    return _line_starts(line, ":", "do", "as", "a", "step", "called")


def undo_line_ahead(line, verbs):
    toks = line.tokens
    if line.terminator != "." or len(toks) < 2 or not toks[0].is_word("undo"):
        return False
    if _line_starts(line, ".", "undo", "the", "step", "called"):
        return True
    return "undo" not in verbs


def report_ahead(s):
    return (
        s.at_words("reversed", "changes", "of", "the", "step", "called")
        or s.at_words("compensated", "actions", "of", "the", "step", "called")
        or s.at_words("remaining", "effects", "of", "the", "step", "called")
        or s.at_words("left", "effects", "of", "the", "step", "called")
    )


def _base_verb_candidates(words):
    candidates = [" ".join(words)]
    head = words[0]
    tail = " ".join(words[1:])
    suffix = f" {tail}" if tail else ""
    if head.endswith("ing") and len(head) > 4:
        stem = head[:-3]
        candidates.append(stem + suffix)
        candidates.append(stem + "e" + suffix)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            candidates.append(stem[:-1] + suffix)
        if head.endswith("ying") and len(head) > 4:
            candidates.append(head[:-4] + "ie" + suffix)
    return tuple(dict.fromkeys(candidates))


def _resolve_target_proc(c, words, params, s, vtok):
    preps = tuple(p.prep for p in params)
    types = tuple(p.type for p in params)
    matched_verb = next((c.procs.get(cand) for cand in _base_verb_candidates(words) if c.procs.get(cand) is not None), None)
    if matched_verb is None:
        s.fail(
            f'I could not find a verb matching "{" ".join(words)}" to compensate for.',
            vtok,
            hint='Define the verb first (for example, "To charge an order:") and match its roles.',
            teach="unknown",
        )
    for shape in matched_verb.shapes:
        if tuple(p.prep for p in shape.params) == preps and tuple(p.type for p in shape.params) == types:
            return shape
    s.fail(
        f'The roles of "To compensate for {" ".join(words)}" do not match "{matched_verb.usage()}".',
        vtok,
        teach="verb_shapes",
    )


def define_compensator(c, s):
    from .compiler import Effects, Proc, VERB_LINKS

    if c.scope is not c.globals:
        s.fail('"To compensate for" belongs at the top level.', s.peek(), teach="top_level")
    c.needs_block(s, True)
    s.next()
    s.next()
    vtoks = c.verb_words(s)
    vtok = vtoks[0]
    words = [t.low for t in vtoks]
    params = []
    if s.at_word("a", "an"):
        params.append(c.param(s, None))
    while not s.at_end():
        ptok = s.next()
        if ptok.kind != "WORD" or ptok.low not in VERB_LINKS:
            s.fail('This needs a linking word here, such as "to" or "for", to join the next role.', ptok, teach="verb_form")
        if any(p.prep == ptok.low for p in params):
            s.fail(f'"{ptok.text}" is used twice in this compensation header.', ptok, teach="verb_form")
        params.append(c.param(s, ptok.low))
    c.end(s)

    target_proc = _resolve_target_proc(c, words, params, s, vtok)
    table = _bucket(c, "undo_compensators", dict)
    if id(target_proc) in table:
        s.fail(f'A compensation for "{target_proc.verb}" is already defined.', vtok, teach="taken")

    scope = c.role_scope(s, params, vtok)
    comp_effects = Effects(scope)
    comp_proc = Proc(f"compensation for {target_proc.verb}", list(params), s.line, unit=c.unit)
    comp_proc.effects = comp_effects
    with c.fresh(verb=comp_proc), c.recording(comp_effects):
        body = tuple(c.block(s.line.children, scope))
    comp_proc.body = list(body)
    comp_proc.sym_body = tuple(getattr(st, "sym", None) for st in body)
    comp = Compensator(target_proc, tuple(params), body, s.line, comp_proc=comp_proc, effects=comp_effects)
    table[id(target_proc)] = comp
    target_proc.undo_compensator = comp
    if target_proc.params and params:
        arg_info = {
            comp_param.name: (False, "", frozenset({target_param.name}), None, frozenset(), frozenset())
            for target_param, comp_param in zip(target_proc.params, params)
        }
        c.privacy_call_sites.append((target_proc, comp_proc, arg_info, s.line, None))
    return None


def _format_args(proc, arg_map):
    parts = []
    for param in proc.params:
        if param.name in arg_map:
            val = arg_map[param.name]
            parts.append(val.name if isinstance(val, Thing) else param.name)
    return ", ".join(parts)


def enter_verb(world, proc, frame_vars):
    active = getattr(world, "undo_active", None)
    if active is None or getattr(proc, "undo_compensator", None) is None:
        return None
    if active.compensated_depth > 0 and world.reacting == active.reacting:
        return None
    outer = active.compensated_depth, active.in_flight, active.reacting
    active.compensated_depth, active.in_flight, active.reacting = 1, (proc, dict(frame_vars)), world.reacting
    return (active, proc, dict(frame_vars), outer)


def finish_verb(world, token):
    if token is None:
        return
    active, proc, saved_args, _ = token
    if active.in_flight is not None and active.in_flight[0] is proc:
        active.in_flight = None
        active.calls.append((proc, saved_args))


def exit_verb(world, token):
    if token is None:
        return
    active, proc, saved_args, outer = token
    if active.in_flight is not None and active.in_flight[0] is proc:
        active.in_flight = None
        arg_summary = _format_args(proc, saved_args)
        label = f"unfinished {proc.verb} ({arg_summary})" if arg_summary else f"unfinished {proc.verb}"
        if label not in active.uncompensated_effects:
            active.uncompensated_effects.append(label)
    active.compensated_depth, active.in_flight, active.reacting = outer


def _outside_and_uncompensated(c, effects, compensators):
    """(what it does, its line) for the first outside effect of a reaction that no compensation covers, or None."""
    from .compiler import EFFECT_LABELS

    asks = effects.direct_asks_user
    found = {cat: line for cat, line in effects.direct_effects.items()}
    for workout, _ in effects.called_workouts:
        found.update({cat: line for cat, (line, _) in workout.actual_effects.items() if cat not in found})
    for callee in c.passed_verbs.called_by(effects):
        if id(getattr(callee, "version_of", callee)) not in compensators:
            asks = asks or (callee.actual_asks_user or (None,))[0]
            found.update({cat: line for cat, (line, _) in callee.actual_effects.items() if cat not in found})
    if asks is not None:
        return "asks a person for input", asks
    return next(((EFFECT_LABELS.get(cat, cat), line) for cat, line in found.items()), None)


def cannot_be_taken_back(c, line, what):
    for effects in (*c.open_tries, *c.recorders):
        effects.cannot_take_back = (line, what)


def _refuse_what_stays(c, step_line, effects_in_step, written_targets):
    from ._history import resolved_slots

    found = next((effects.cannot_take_back for effects in effects_in_step
                  if getattr(effects, "cannot_take_back", None)), None)
    history = resolved_slots(c)
    if found is None and any(target[0] == "var" and target[1] in history for target in written_targets):
        found = (None, "changes a historical value")
    if found is None:
        return
    line, what = found
    where = f" (line {line.number})" if line is not None else ""
    raise EnglishError(f"This step {what}{where}, and that can't be undone.", step_line,
                       hint="Write that sentence after the step.", teach="undo_step")


def _asks_at(line):
    """The first sentence in `line` or under it that asks a model, a person or the web."""
    if line.tokens and line.tokens[0].is_word("ask", "judge"):
        return line
    return next(filter(None, map(_asks_at, line.children)), None)


def _step_waits(line):
    asks = _asks_at(line)
    return EnglishError(
        "A reversible step cannot ask, because the answer takes time, and other work could change things meanwhile."
        if asks else
        "A reversible step cannot wait or pause while running, because other work could change things meanwhile.",
        asks or line, teach="strands", hint="Ask before the step." if asks else "Wait before the step, or after it.")


def compile_step(c, s):
    from .compiler import Effects, may_wait
    from .prover import SConst, SSeq

    line = s.line
    if "undo" in c.procs:
        raise EnglishError('A program with steps can\'t have a verb that starts with "Undo", because "Undo "pay"." '
                           'would be read two ways.', line, teach="undo_step", hint="Start the verb with another word.")
    c.needs_block(s, True)
    for _ in range(5):
        s.next()
    name_expr = c.expr(s)
    c.need(s, name_expr)
    c.end(s)
    if not c.fits(name_expr.type, "text"):
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', teach="types")
    c.check_public_name(s, name_expr, "a step")
    literal_name = None
    if isinstance(name_expr.sym, SConst) and isinstance(name_expr.sym.value, str):
        literal_name = name_expr.sym.value
        seen_names = getattr(c, "undo_step_names", None)
        if seen_names is None:
            seen_names = c.undo_step_names = {}
        if seen_names.get(literal_name, line) is not line:
            raise EnglishError(
                f'A step called "{literal_name}" is already defined in this program; give each step its own name.',
                line,
                teach="taken",
            )
        seen_names[literal_name] = line

    if any(isinstance(entry, _StepEffectTracker) for entry in c.atomic_stack):
        raise EnglishError("A step can't be done inside another step.", line, teach="capability")
    tracker = _StepEffectTracker(line, literal_name=literal_name)
    step_effects = Effects()
    step_effects.every = True
    c.atomic_stack.append(tracker)
    try:
        with c.recording(step_effects):
            body = tuple(c.block(line.children, c.scope))
    finally:
        c.atomic_stack.pop()
    tracker.step_sym = SSeq(tuple(getattr(st, "sym", None) for st in body))

    tracker.may_wait = may_wait(body)
    if tracker.direct_waits is not None or tracker.may_wait and not tracker.called_procs:
        raise _step_waits(tracker.direct_waits or line)
    if tracker.direct_ends is not None:
        raise EnglishError(
            "A reversible step cannot end the program.",
            tracker.direct_ends or line,
            teach="capability",
        )
    if tracker.direct_effects:
        cat, origin = next(iter(tracker.direct_effects.items()))
        raise EnglishError(
            f'Outside effect ({cat}) directly inside a reversible step cannot be undone; '
            'put it inside a verb that has a "To compensate for ..." definition.',
            origin or line,
            teach="capability",
        )
    if getattr(step_effects, "direct_asks_user", None) is not None:
        raise EnglishError(
            'Asking the user directly inside a reversible step cannot be undone; '
            'put it inside a verb that has a "To compensate for ..." definition.',
            step_effects.direct_asks_user or line,
            teach="capability",
        )

    _bucket(c, "undo_step_checks", list).append((line, tracker, step_effects))
    name_fn = name_expr.fn
    enclosing = c.verb

    def execute(env):
        world = env.world
        step_name = name_fn(env)
        if not isinstance(step_name, str) or not step_name.strip():
            raise EnglishError("A step name must be non-empty text.", line, stage="run", recoverable=True)
        steps = _bucket(world, "undo_steps", dict)
        earlier = steps.get(step_name)
        if earlier is not None and not _fully_undone(earlier):
            raise EnglishError(f'A step called "{step_name}" has already been recorded.', line, stage="run", recoverable=True)
        if getattr(world, "undo_active", None) is not None:
            raise EnglishError("A step can't be done inside another step.", line, stage="run", recoverable=True)
        restore = world.snapshot(env)
        before, epoch = _step_changes.picture(world), _retention.epoch(world)
        granted = [grant["revoked"] for grant in world.authorizations]
        charges = dict(world.charges)
        active = _ActiveStep(step_name, governed=_own_call(c, enclosing, env))
        saved_out = world.out

        def tracked_out(text):
            if active.compensated_depth == 0:
                note = "uncompensated user output during step"
                if note not in active.uncompensated_effects:
                    active.uncompensated_effects.append(note)
            if saved_out is not None:
                saved_out(text)

        world.undo_active = active
        world.out = tracked_out
        marked = world.heard("step_began", step_name)
        try:
            for inner in body:
                inner(env)
        finally:
            world.heard("label_ended", marked)
            world.undo_active = None
            world.out = saved_out
            changes = _step_changes.between(world, before, _step_changes.picture(world))
            if _step_changes.ledger_change(world, changes) is not None:
                restore()
                raise EnglishError("This step records an event or makes an obligation, and that can't be undone.", line,
                                   stage="run", recoverable=True, hint="Write that sentence after the step.",
                                   teach="undo_step")
            if granted != [grant["revoked"] for grant in world.authorizations]:
                restore()
                raise EnglishError("This step gives or takes back an authorization, and that can't be undone.", line,
                                   stage="run", recoverable=True, hint="Write that sentence before or after the step.")
            if world.hold is not None:
                world.hold.steps_done.append((step_name, earlier))
            steps[step_name] = _StepRecord(
                name=step_name,
                changes=changes,
                calls=tuple(active.calls),
                uncompensated_effects=tuple(active.uncompensated_effects),
                left_log=tuple(active.uncompensated_effects),
                spent=charged_since(world, charges),
                governed=tuple(active.governed),
            )
            if _retention.epoch(world) != epoch:
                _forget(steps[step_name])

    execute.sym = SSeq(tuple(getattr(st, "sym", None) for st in body))
    return execute


def _proc_call_graph(c):
    graph = {}
    for caller, callee, _, _ in c.passed_verbs.settle(c):
        graph.setdefault(id(caller), []).append(callee)
    for version in c.passed_verbs.versions():
        graph.setdefault(id(version), []).append(version.version_of)
    return graph


def _reachable_procs(seed_procs, graph):
    seen = {}
    pending = list(seed_procs)
    while pending:
        proc = pending.pop()
        pid = id(proc)
        if pid in seen:
            continue
        seen[pid] = proc
        pending.extend(graph.get(pid, ()))
    return tuple(seen.values())


def _kinds_related(c, left, right):
    return left == right or c.is_subkind(left, right) or c.is_subkind(right, left)


def _collect_effect_mutations(c, eff, kinds, targets):
    if eff is None:
        return False
    touches_global = False
    boundary = getattr(eff, "boundary", None)
    scope_locals = set(boundary.names.values()) if boundary is not None else set()
    for key, _, _ in getattr(eff, "changes", ()):
        if key[0] == "field":
            kinds.add(key[1])
            targets.add(("field", key[1], key[2]))
        elif key[0] == "mark":
            kinds.add(key[1])
            targets.add(("mark", key[1], key[2]))
        elif key[0] == "things":
            kinds.add(key[1])
            targets.add(("things", key[1]))
            touches_global = True
        elif key[0] == "var":
            binding = key[1]
            if binding not in scope_locals and getattr(binding, "slot", None) in c.globals.names:
                targets.add(("var", binding.slot))
                touches_global = True
        elif key[0] in ("file", "library"):
            touches_global = True
    return touches_global


def _targets_overlap(c, left, right):
    for a in left:
        for b in right:
            if a[0] != b[0]:
                continue
            if a[0] == "var":
                if a[1] == b[1]:
                    return True
            elif a[0] == "things":
                if _kinds_related(c, a[1], b[1]):
                    return True
            elif a[2] == b[2] and _kinds_related(c, a[1], b[1]):
                return True
    return False


def _consuming_role_names(c, proc, param_names=None):
    handles = getattr(c, "linear_handles", None)
    if handles is None or proc is None:
        return ()
    line = getattr(proc, "line", None)
    if line is None:
        return ()
    unit = getattr(line, "unit", None)
    normalized = " ".join((getattr(line, "text", "") or "").split()).casefold()
    roles = handles.consumers_by_header.get((unit, normalized))
    if roles:
        return roles
    roles = handles.consumers.get((unit, getattr(line, "number", None)), ())
    if not roles:
        return ()
    if param_names is not None and not set(param_names) >= set(roles):
        return ()
    return roles


def _linear_types(c):
    handles = getattr(c, "linear_handles", None)
    if handles is None or not handles.records:
        return set()
    return {
        key for key, kind in c.kinds.items()
        if kind.is_record and (kind.unit, kind.word.lower()) in handles.records
    }


def _check_no_outer_linear_consume(c, sym_body, linear_types, context_label, fallback_line):
    if not linear_types or not sym_body:
        return
    from ._linear_handles import _iter_nodes, _type_contains_linear
    local_slots = {
        node.target
        for node in _iter_nodes(sym_body)
        if node.__class__.__name__ == "SAssign"
        and node.target_kind == "var"
        and _type_contains_linear(c, node.val_type, linear_types)
    }
    for node in _iter_nodes(sym_body):
        if node.__class__.__name__ != "SCall":
            continue
        callee = getattr(node, "proc", None)
        if callee is None:
            continue
        params = getattr(callee, "params", ())
        consuming = set(_consuming_role_names(c, callee, (p.name.lower() for p in params)))
        if not consuming:
            continue
        for param, arg in zip(params, node.args):
            if param.name.lower() not in consuming:
                continue
            if arg.__class__.__name__ == "SVar" and arg.slot not in local_slots:
                raise EnglishError(
                    f'"{arg.name}" can be used only once, so it cannot be consumed inside {context_label}: undoing can\'t make it unused again.',
                    node.line or fallback_line,
                    hint=f'Use "{arg.name}" before the step, or make a new one inside it.',
                    teach="fit",
                )


def _check_compensator_linearity(c, comp, linear_types):
    consuming_roles = _consuming_role_names(c, comp.comp_proc or comp, (p.name.lower() for p in comp.params))
    if consuming_roles:
        role_list = ", ".join(f'"{r}"' for r in consuming_roles)
        raise EnglishError(
            f'A compensation for "{comp.target_proc.verb}" cannot use up {role_list}: "{comp.target_proc.verb}" has already used it.',
            comp.line,
            hint='Take "consuming" out of the brackets here.',
            teach="verb_roles",
        )
    if linear_types:
        from ._linear_handles import _type_contains_linear
        for param in comp.params:
            if _type_contains_linear(c, param.type, linear_types):
                raise EnglishError(
                    f'"{param.name}" can be used only once, so there is no copy of it left for a compensation of "{comp.target_proc.verb}".',
                    comp.line,
                    hint="Give the verb a role that says which one it was, such as a number or a name, and use that here.",
                    teach="fit",
                )
        if comp.comp_proc is not None:
            _check_no_outer_linear_consume(
                c,
                comp.comp_proc.sym_body,
                linear_types,
                f'the compensation for "{comp.target_proc.verb}"',
                comp.line,
            )


def _compute_compensator_effects(c, comp, call_graph, rx_map, rx_extra, nonlocal_ids):
    proc = comp.comp_proc
    if proc is None:
        return {}, {}, None, None, None, None
    effects = dict((cat, (ln, ())) for cat, ln in proc.direct_effects.items())
    unmocked = dict((cat, (ln, ())) for cat, ln in proc.direct_unmocked_effects.items())
    asks = (proc.direct_asks_user, ()) if proc.direct_asks_user is not None else None
    waits = (proc.direct_waits, ()) if proc.direct_waits is not None else None
    ends = (proc.direct_ends, ()) if proc.direct_ends is not None else None
    reads_ext = (proc.direct_reads_external, ()) if proc.direct_reads_external is not None else None
    for cw, _ in proc.called_workouts:
        for cat, (oln, chain) in cw.actual_effects.items():
            effects.setdefault(cat, (oln, (f"the {cw.name}",) + chain))
        for cat, (oln, chain) in cw.actual_unmocked_effects.items():
            unmocked.setdefault(cat, (oln, (f"the {cw.name}",) + chain))
        if reads_ext is None and cw.actual_reads_external is not None:
            reads_ext = (cw.actual_reads_external[0], (f"the {cw.name}",) + cw.actual_reads_external[1])
    comp_eff = comp.effects
    seeds = list(call_graph.get(id(proc), ()))
    for callee in _reachable_procs(seeds, call_graph):
        clabel = callee.verb.capitalize()
        for cat, (oln, chain) in callee.actual_effects.items():
            effects.setdefault(cat, (oln, (clabel,) + chain))
        for cat, (oln, chain) in callee.actual_unmocked_effects.items():
            unmocked.setdefault(cat, (oln, (clabel,) + chain))
        if asks is None and callee.actual_asks_user is not None:
            asks = (callee.actual_asks_user[0], (clabel,) + callee.actual_asks_user[1])
        if waits is None and callee.actual_waits is not None:
            waits = (callee.actual_waits[0], (clabel,) + callee.actual_waits[1])
        if ends is None and callee.actual_ends is not None:
            ends = (callee.actual_ends[0], (clabel,) + callee.actual_ends[1])
        if reads_ext is None and callee.actual_reads_external is not None:
            reads_ext = (callee.actual_reads_external[0], (clabel,) + callee.actual_reads_external[1])
    if comp_eff is not None:
        kinds = set()
        targets = set()
        touches_global = _collect_effect_mutations(c, comp_eff, kinds, targets)
        for callee in _reachable_procs(seeds, call_graph):
            if _collect_effect_mutations(c, getattr(callee, "effects", None), kinds, targets):
                touches_global = True
        for reacting, reff in getattr(c, "reaction_effects", ()):
            triggers = (touches_global and id(reff) in nonlocal_ids) or any(
                _kinds_related(c, reacting, k) for k in kinds
            )
            if not triggers:
                continue
            entry = rx_map.get(id(reff))
            if entry is None:
                continue
            r_cats, r_waits, r_ends, _, r_reads_ext = entry
            r_unmocked, r_asks = rx_extra.get(id(reff), ({}, None))
            rlabel = f"a reaction on line {reff.line.number}" if getattr(reff, "line", None) else "a reaction"
            for cat, (oln, chain) in r_cats.items():
                effects.setdefault(cat, (oln, (rlabel,) + chain))
            for cat, (oln, chain) in r_unmocked.items():
                unmocked.setdefault(cat, (oln, (rlabel,) + chain))
            if asks is None and r_asks is not None:
                asks = (r_asks[0], (rlabel,) + r_asks[1])
            if waits is None and r_waits is not None:
                waits = (r_waits[0], (rlabel,) + r_waits[1])
            if ends is None and r_ends is not None:
                ends = (r_ends[0], (rlabel,) + r_ends[1])
            if reads_ext is None and r_reads_ext is not None:
                reads_ext = (r_reads_ext[0], (rlabel,) + r_reads_ext[1])
    return effects, unmocked, asks, waits, ends, reads_ext


def _merge_effects_into_proc(target, label, effects, unmocked, asks, waits, ends, reads_ext):
    changed = False
    for cat, (oln, chain) in effects.items():
        if cat not in target.actual_effects:
            target.actual_effects[cat] = (oln, (label,) + chain)
            changed = True
    for cat, (oln, chain) in unmocked.items():
        if cat not in target.actual_unmocked_effects:
            target.actual_unmocked_effects[cat] = (oln, (label,) + chain)
            changed = True
    if target.actual_asks_user is None and asks is not None:
        target.actual_asks_user = (asks[0], (label,) + asks[1])
        changed = True
    if target.actual_waits is None and waits is not None:
        target.actual_waits = (waits[0], (label,) + waits[1])
        changed = True
    if target.actual_ends is None and ends is not None:
        target.actual_ends = (ends[0], (label,) + ends[1])
        changed = True
    if target.actual_reads_external is None and reads_ext is not None:
        target.actual_reads_external = (reads_ext[0], (label,) + reads_ext[1])
        changed = True
    return changed


def _restorable_targets(c, written, call_graph):
    """Everything an undo might put back: the step's own changes, and any made by kept values or verbs passed as values."""
    targets = set(written)
    passed = [target for target, is_workout, *_ in getattr(c, "verb_value_checks", ()) if not is_workout]
    changing = [getattr(proc, "effects", None) for proc in _reachable_procs(passed, call_graph)]
    if any(getattr(effects, "changes", None) for effects in changing):
        for _, effects in getattr(c, "reaction_effects", ()):
            changing.append(effects)
            called = c.passed_verbs.called_by(effects)
            changing.extend(getattr(proc, "effects", None) for proc in _reachable_procs(called, call_graph))
    changing.extend(getattr(c, "keeper_effects", ()))
    for effects in changing:
        _collect_effect_mutations(c, effects, set(), targets)
    return targets


def _propagate_undo_effects(c, compensators, step_procs_by_name, all_step_procs, has_dynamic_step, call_graph, rx_map, rx_extra, nonlocal_ids):
    verb_targets = _bucket(c, "undo_verb_targets", dict)
    if not verb_targets or not compensators:
        return
    comp_summaries = {
        pid: (comp.comp_proc.verb.capitalize(), _compute_compensator_effects(c, comp, call_graph, rx_map, rx_extra, nonlocal_ids))
        for pid, comp in compensators.items()
        if comp.comp_proc is not None
    }
    changed = False
    for entries in verb_targets.values():
        for verb, _, literal_name in entries:
            if not has_dynamic_step and literal_name is not None and literal_name in step_procs_by_name:
                proc_ids = step_procs_by_name[literal_name]
            else:
                proc_ids = all_step_procs
            for pid in proc_ids:
                summary = comp_summaries.get(pid)
                if summary is None:
                    continue
                label, payload = summary
                for undoing in (verb, *c.passed_verbs.versions(verb)):
                    if _merge_effects_into_proc(undoing, label, *payload):
                        changed = True
    while changed:
        changed = False
        for caller, callee, _, _ in c.passed_verbs.settle(c):
            clabel = callee.verb.capitalize()
            if _merge_effects_into_proc(
                caller,
                clabel,
                callee.actual_effects,
                callee.actual_unmocked_effects,
                callee.actual_asks_user,
                callee.actual_waits,
                callee.actual_ends,
                callee.actual_reads_external,
            ):
                changed = True


def check_steps(c):
    compensators = _bucket(c, "undo_compensators", dict)
    undo_verbs = _bucket(c, "undo_verbs", dict)
    call_graph = _proc_call_graph(c)
    nonlocal_ids = {id(e) for e in getattr(c, "nonlocal_reactions", ())}
    rx_map = getattr(c, "_rx_transitive", {})
    rx_extra = getattr(c, "_rx_extra", {})
    linear_types = _linear_types(c)

    for comp in compensators.values():
        _check_compensator_linearity(c, comp, linear_types)

    if undo_verbs:
        seen_check = set()
        for eff in [e for _, e in getattr(c, "reaction_effects", ())] + list(getattr(c, "settled_effects", ())):
            if id(eff) in seen_check or getattr(eff, "answers_outside", False):
                continue
            seen_check.add(id(eff))
            for proc in _reachable_procs(c.passed_verbs.called_by(eff), call_graph):
                if id(proc) in undo_verbs:
                    rline = eff.line.number if getattr(eff, "line", None) is not None else undo_verbs[id(proc)].number
                    raise EnglishError(
                        f'The reaction on line {rline} cannot call "{proc.verb}", because it undoes a step.',
                        eff.line or undo_verbs[id(proc)],
                        teach="capability",
                    )

    step_procs_by_name = {}
    all_step_procs = set()
    has_dynamic_step = False
    c.undo_written = set()
    for step_line, tracker, step_effects in _bucket(c, "undo_step_checks", list):
        _check_no_outer_linear_consume(c, tracker.step_sym, linear_types, "a reversible step", step_line)
        step_reachable = {id(proc) for proc in _reachable_procs([callee for callee, _ in tracker.called_procs], call_graph)}
        all_step_procs.update(step_reachable)
        if tracker.literal_name is not None:
            step_procs_by_name[tracker.literal_name] = step_reachable
        else:
            has_dynamic_step = True
        kinds = set(tracker.mutated_kinds)
        touches_global = bool(tracker.touches_global)
        written_targets = set()
        if _collect_effect_mutations(c, step_effects, kinds, written_targets):
            touches_global = True
        for proc in _reachable_procs([callee for callee, _ in tracker.called_procs], call_graph):
            if _collect_effect_mutations(c, getattr(proc, "effects", None), kinds, written_targets):
                touches_global = True

        triggered_rx = []
        seen_rx = set()
        changed = True
        while changed:
            changed = False
            for reacting, eff in getattr(c, "reaction_effects", ()):
                if id(eff) in seen_rx:
                    continue
                triggers = (touches_global and id(eff) in nonlocal_ids) or any(
                    _kinds_related(c, reacting, k) for k in kinds
                )
                if not triggers:
                    continue
                seen_rx.add(id(eff))
                triggered_rx.append(eff)
                changed = True
                if _collect_effect_mutations(c, eff, kinds, written_targets):
                    touches_global = True
                for proc in _reachable_procs(c.passed_verbs.called_by(eff), call_graph):
                    if _collect_effect_mutations(c, getattr(proc, "effects", None), kinds, written_targets):
                        touches_global = True

        reached = _reachable_procs([callee for callee, _ in tracker.called_procs], call_graph)
        for eff in triggered_rx:
            reached = [*reached, *_reachable_procs(c.passed_verbs.called_by(eff), call_graph)]
        _bucket(c, "undo_reach", dict).setdefault(tracker.literal_name, set()).update(id(proc) for proc in reached)
        _refuse_what_stays(c, step_line, [step_effects, *triggered_rx,
                                          *(proc.effects for proc in reached if getattr(proc, "effects", None))],
                           written_targets)
        c.undo_written |= _restorable_targets(c, written_targets, call_graph)

        for eff in triggered_rx:
            rline = eff.line.number if getattr(eff, "line", None) is not None else step_line.number
            if getattr(eff, "debounced", False):
                raise EnglishError(
                    f'This step can set off a delayed reaction on line {rline}, which runs after the step ends and cannot be undone.',
                    step_line,
                    teach="capability",
                )
            entry = rx_map.get(id(eff))
            if entry is not None:
                _, r_waits, r_ends, _, _ = entry
                if r_waits is not None:
                    raise EnglishError(
                        f'This step can set off the reaction on line {rline}, which waits on line {r_waits[0].number} and cannot run inside a reversible step.',
                        step_line,
                        teach="strands",
                    )
                if r_ends is not None:
                    raise EnglishError(
                        f'This step can set off the reaction on line {rline}, which ends the program on line {r_ends[0].number} and cannot run inside a reversible step.',
                        step_line,
                        teach="capability",
                    )
                stays = _outside_and_uncompensated(c, eff, compensators)
                if stays is not None:
                    raise EnglishError(
                        f'This step can set off the reaction on line {rline}, which {stays[0]} on line {stays[1].number} and has no compensation.',
                        step_line,
                        hint='Do that in a verb, and say how to take it back: "To compensate for <doing it>:".',
                        teach="capability",
                    )

        for keff in getattr(c, "keeper_effects", ()):
            field_deps = getattr(keff, "field_deps", frozenset())
            global_deps = getattr(keff, "oracle_global_deps", frozenset())
            may_recompute = (
                any(_kinds_related(c, fk, k) for fk, _ in field_deps for k in kinds)
                or (bool(global_deps) and touches_global)
                or (not field_deps and not global_deps and (bool(kinds) or touches_global))
            )
            if not may_recompute:
                continue
            kept_watched = []
            kept_lists = []
            for key, _, _ in getattr(keff, "changes", ()):
                if key[0] == "field":
                    kept_watched.append((key[1], key[2]))
                elif key[0] == "mark":
                    kept_watched.append((key[1], f"is {key[2]}"))
                elif key[0] == "things":
                    kept_lists.append(key[1])
            seen_krx = set()
            for _, reff in getattr(c, "reaction_effects", ()):
                if id(reff) in seen_krx:
                    continue
                seen_krx.add(id(reff))
                watched = getattr(reff, "watched", ())
                fires = any(
                    wprop == kprop and _kinds_related(c, kk, wk)
                    for kk, kprop in kept_watched
                    for wk, wprop in watched
                ) or (bool(kept_lists) and id(reff) in nonlocal_ids)
                if not fires:
                    continue
                entry = rx_map.get(id(reff))
                has_action = bool(getattr(reff, "changes", ()) or getattr(reff, "called_procs", ()))
                if entry is not None and (entry[0] or entry[1] is not None or entry[2] is not None):
                    has_action = True
                if has_action:
                    kline = keff.line.number if getattr(keff, "line", None) is not None else step_line.number
                    rline = reff.line.number if getattr(reff, "line", None) is not None else step_line.number
                    raise EnglishError(
                        f'This step can trigger "Keep" on line {kline} at the end of the turn, which sets off the reaction on line {rline} after the step is recorded; undoing the step would leave those changes behind.',
                        step_line,
                        teach="capability",
                    )

        if written_targets:
            for seff in getattr(c, "settled_effects", ()):
                settled_kinds = set()
                settled_targets = set()
                _collect_effect_mutations(c, seff, settled_kinds, settled_targets)
                for proc in _reachable_procs(c.passed_verbs.called_by(seff), call_graph):
                    _collect_effect_mutations(c, getattr(proc, "effects", None), settled_kinds, settled_targets)
                if _targets_overlap(c, written_targets, settled_targets):
                    sline = seff.line.number if getattr(seff, "line", None) is not None else step_line.number
                    raise EnglishError(
                        f'The "Whenever everything has settled" block on line {sline} changes values that this step also changes; because settled blocks run after a step is recorded, undoing the step would conflict or leave the wrong value.',
                        step_line,
                        teach="capability",
                    )

        for callee, call_line in tracker.called_procs:
            unbounded = c.unbounded_perform_message(callee, "inside a reversible step")
            if unbounded is not None:
                raise EnglishError(unbounded, call_line or step_line, teach="capability")
            if getattr(callee, "actual_waits", None) is not None:
                raise EnglishError(
                    f'Verb "{callee.verb}" waits while running, and a reversible step cannot wait.',
                    call_line or step_line,
                    teach="strands",
                    hint="Do that before the step, or after it.",
                )
            if getattr(callee, "actual_ends", None) is not None:
                raise EnglishError(
                    f'Verb "{callee.verb}" ends the program and cannot be used inside a reversible step.',
                    call_line or step_line,
                    teach="capability",
                )
            outside = dict(getattr(callee, "actual_effects", {}))
            if getattr(callee, "actual_asks_user", None) is not None:
                outside.setdefault("user", callee.actual_asks_user)
            if outside and tracker.may_wait:
                raise _step_waits(call_line or step_line)
            if outside and id(getattr(callee, "version_of", callee)) not in compensators:
                cat = next(iter(outside))
                raise EnglishError(
                    f'Verb "{callee.verb}" has an outside effect ({cat}) and cannot be used inside a reversible step '
                    'without a "To compensate for ..." definition.',
                    call_line or step_line,
                    teach="capability",
                )
        for workout, call_line in tracker.called_workouts:
            if getattr(workout, "actual_effects", {}):
                cat = next(iter(workout.actual_effects))
                raise EnglishError(
                    f'"{workout.name}" has an outside effect ({cat}) and cannot be used inside a reversible step.',
                    call_line or step_line,
                    teach="capability",
                )

    _propagate_undo_effects(c, compensators, step_procs_by_name, all_step_procs, has_dynamic_step, call_graph, rx_map, rx_extra, nonlocal_ids)


def _fully_undone(record):
    return record.reversed_done and record.compensated_count >= len(record.calls)


def steps_done(world):
    return tuple(id(record) for record in _bucket(world, "undo_steps", dict).values())


def give_nothing_back_twice(world, done_before):
    """A restored snapshot has given back the charges of the steps done since it, so undoing one gives none back."""
    for record in _bucket(world, "undo_steps", dict).values():
        if id(record) not in done_before:
            record.spent = {}


def _forget(record):
    record.changes = _step_changes.StepChanges()
    record.calls = ()
    record.reversed_log = ()
    record.left_log = ()
    record.compensated_log = []
    record.spent = {}
    record.forgotten = True


def forget_steps(world):
    """After data is forgotten, no earlier step may keep a copy of it."""
    for record in getattr(world, "undo_steps", {}).values():
        _forget(record)


def _lifecycle_refusal(compiler, change):
    kind = compiler.kinds.get(change.owner.kind)
    ftype = (kind.fields.get(change.key) or "").removesuffix("?") if kind is not None else ""
    spec = compiler.lifecycles.get(ftype)
    if spec is None:
        return None
    from . import _policy_syntax
    choices = compiler.choice_sets.get(ftype)
    try:
        _policy_syntax.verify_lifecycle_transition_runtime(spec, choices.word if choices else ftype, change.after,
                                                           change.before, None)
    except EnglishError as error:
        return error.message
    return None


def _change_key(change, compiler):
    if change.section in ("field", "mark"):
        return change.section, change.owner.kind, change.key, None
    if change.section == "variable":
        return "var", compiler.globals.names.get(change.key)
    return "things", change.owner.kind


def _refusal(compiler, guard, unit, verb, change):
    """Why this sentence may not put back `change`, or None."""
    if change.section == "variable" and change.key.startswith("\0"):
        return None
    if verb is not None and verb.changes_only is not None:
        if not compiler._target_covers(verb.changes_only, _change_key(change, compiler)):
            return f'this verb may not change {_changed_words(change)}'
    if change.section != "field":
        return None
    if guard is not None:
        kind = compiler.kinds[change.owner.kind]
        writers = tuple(compiler.kinds[name] for name in compiler.ancestors(kind.name) if name in compiler.kinds)
        if guard.check(writers, change.key, unit, verb) is not None:
            return f"only some verbs may change {_changed_words(change)}"
    return _lifecycle_refusal(compiler, change)


def _changed_words(change):
    if change.section == "variable":
        return change.key
    if change.section == "field":
        return f"{change.owner.name}'s {change.key}"
    return change.owner.name if change.section != "mark" else f"whether {change.owner.name} is {change.key}"


def _where(line):
    unit = getattr(line, "unit", None)
    file = f" of {unit.file}" if unit is not None and getattr(unit, "kind", None) == "chapter" else ""
    return f" (line {line.number}{file})"


def _said(c, value, type_):
    """A value as a refusal writes it, or None where it can't be written out."""
    from .compiler import is_list, is_map, is_set, unwrap_verified
    from .runtime import fmt

    if value is _step_changes.GONE or value is None:
        return "nothing"
    plain = unwrap_verified((type_ or "").removesuffix("?")).removesuffix("?")
    if not plain or is_list(plain) or is_set(plain) or is_map(plain) or c.type_contains_protected(plain):
        return None
    if plain in c.kinds:
        return getattr(value, "name", None)
    text = fmt(value, c.runtime_type(plain))
    return f'"{text}"' if plain == "text" else text


def _field_words(c, thing, name, left, now, when):
    kind = c.kinds.get(thing.kind)
    hidden = kind is None or name in kind.private_fields or name in c.forgettable_fields(thing.kind)
    old, new = (None, None) if hidden else (_said(c, left, kind.fields.get(name)), _said(c, now, kind.fields.get(name)))
    if old is None or new is None:
        return f"{thing.name}'s {name} has changed since"
    return f"{thing.name}'s {name} was {old} when {when} and is {new} now"


def _mark_words(thing, mark, left, now, when):
    was, is_now = (mark if state else f"not {mark}" for state in (left, now))
    return f"{thing.name} was {was} when {when} and is {is_now} now"


def _change_words(c, world, change, undone):
    left = change.before if undone else change.after
    when = "it was undone" if undone else "the step ended"
    thing = change.owner
    if change.section == "removed":
        return f"{thing.name}, which it removed, is {'gone again' if undone else 'back'}"
    if change.section == "made":
        if undone or thing.removed:
            return f"{thing.name}, which it made, has been {'brought back' if undone else 'removed'} since"
        fields, marks = left
        name = next((name for name in {**fields, **thing.fields}
                     if not _step_changes._same(fields.get(name), thing.fields.get(name))), None)
        if name is None:
            mark = min(set(marks) ^ thing.marks)
            words = _mark_words(thing, mark, mark in marks, mark in thing.marks, when)
        else:
            words = _field_words(c, thing, name, fields.get(name), thing.fields.get(name), when)
        return f"{thing.name}, which it made, has changed since: {words}"
    if thing is not None and thing.removed:
        return f"{thing.name} has been removed since"
    if change.section == "field":
        return _field_words(c, thing, change.key, left, thing.fields.get(change.key), when)
    if change.section == "mark":
        return _mark_words(thing, change.key, left, change.key in thing.marks, when)
    binding = next((binding for binding in c.globals.names.values() if binding.slot == change.key), None)
    if binding is None:
        return "something it changed has changed again since"
    old, new = (None, None) if binding.protected else (
        _said(c, left, binding.type), _said(c, world.globals.vars.get(change.key), binding.type))
    if old is None or new is None:
        return f"{binding.name} has changed since"
    return f"{binding.name} was {old} when {when} and is {new} now"


def _what_changed(c, world, record):
    """The first thing that is no longer as the step left it, and the line that made it so."""
    undone = record.reversed_done
    for index, change in enumerate(record.changes.changes):
        if not _step_changes.stands(world, change, undone):
            history = record.later.get(index)
            where = _where(history[-1][1]) if history and not undone else ""
            return f"{_change_words(c, world, change, undone)}{where}."
    return "something it changed has changed again since."


def _bind_compensator_frame(world, comp: Compensator, saved_args: dict):
    frame = Env(world.globals)
    for target_param, comp_param in zip(comp.target_proc.params, comp.params):
        if target_param.name in saved_args:
            frame.vars[comp_param.name] = saved_args[target_param.name]
    return frame


def _pending_compensations(world, record: _StepRecord):
    items = []
    reversed_calls = tuple(reversed(record.calls))
    for idx in range(record.compensated_count, len(reversed_calls)):
        proc, saved_args = reversed_calls[idx]
        comp = getattr(proc, "undo_compensator", None)
        if comp is None:
            continue
        frame = _bind_compensator_frame(world, comp, saved_args)
        arg_summary = _format_args(proc, saved_args)
        label = f"compensated {proc.verb} ({arg_summary})" if arg_summary else f"compensated {proc.verb}"
        items.append((idx + 1, proc, comp, frame, label))
    return items


def _record_effects(c):
    if c.verb is not None and c.verb.changes_only is not None:
        _snapshot_syntax._record_world_effects(c)
        return
    for name, kind in list(c.kinds.items()):
        if name.startswith("\0") or kind.is_record:
            continue
        c.affects("set", ("things", name))
        for field_name in kind.fields:
            c.affects("set", ("field", name, field_name, None))
        for adjective in kind.adjectives.values():
            if adjective.stored:
                c.affects("set", ("mark", name, adjective.mark, None))
    for binding in list(c.globals.names.values()):
        if not binding.fixed:
            c.affects("set", ("var", binding), binding)


def compile_undo(c, s):
    from .compiler import carry_out, may_wait
    from .prover import SConst

    line = s.line
    if _line_starts(line, ".", "undo", "the", "step", "called"):
        named = line.tokens[4:]
        name = f'"{named[0].value}"' if named and named[0].kind == "STRING" else " ".join(t.text for t in named if t.kind == "WORD")
        shorter = name or '"pay"'
        raise EnglishError(f'"Undo the step called" is now written shorter: Undo {shorter}.', line,
                           teach="undo_step", hint='Name the step straight after "Undo".',
                           fix=swap(line, line.tokens[1].col, line.tokens[3].end + 1, "") if name else None)
    reaction = getattr(c, "current_reaction_effects", None)
    if reaction is not None and not reaction.answers_outside:
        raise EnglishError('A step cannot be undone inside this "Whenever".', line, teach="capability",
                           hint="Undo it in the answer to something a person does, such as pressing a button.")
    if any(isinstance(entry, _StepEffectTracker) for entry in c.atomic_stack):
        raise EnglishError("A step cannot be undone while another step is running.", line, teach="capability")
    c.needs_block(s, False)
    s.next()
    try:
        name_expr = c.expr(s)
        c.need(s, name_expr)
        c.end(s)
    except EnglishError:
        if line.tokens[1].kind == "STRING":
            raise
        words = " ".join(t.text for t in line.tokens[1:] if t.kind == "WORD" and not t.is_word("step", "called"))
        meant = f'"{words or "pay"}"'
        raise EnglishError('"Undo" puts back a step that was given a name, not the last thing done.', line,
                           teach="undo_step", hint=f'Name what may be taken back: Do as a step called {meant}: with '
                                                   f'its sentences indented under it.\nThen write: Undo {meant}.'
                           ) from None
    if not c.fits(name_expr.type, "text"):
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', teach="types")
    c.check_public_name(s, name_expr, "a step")
    _policy_syntax.check_pc_mutation(c, s, False, "what the step did", span=name_expr.span)
    lit = name_expr.sym.value if isinstance(name_expr.sym, SConst) and isinstance(name_expr.sym.value, str) else None
    for block in c.counterfactual_stack:
        block.undoes.append((lit, frozenset(c._active_abilities()), line))
    if c.verb is not None:
        _bucket(c, "undo_verbs", dict).setdefault(id(c.verb), line)
        _bucket(c, "undo_verb_targets", dict).setdefault(id(c.verb), []).append((c.verb, line, lit))
        c.verb.__dict__.setdefault("direct_undoes", []).append(lit)

    name_fn = name_expr.fn
    guard = c.writer_guard
    unit, verb = c.unit, c.verb if reaction is None or c.verb.changes_only is not None else None

    def refuse(step_name, reason):
        raise EnglishError(f'I can\'t undo the step called "{step_name}", because {reason}', line, stage="run",
                           recoverable=True)

    def may_take_back(world, record):
        """Whoever is acting must be allowed every governed call the step made."""
        if not world.actor_stack:
            return
        for proc, args in record.governed:
            rules = c.authority_rules[proc.verb]
            if any(rule.has_private_dep for rule in rules):
                refuse(record.name, f'who may {proc.verb} depends on private information.')
            try:
                _policy_syntax.evaluate_authority_for_call(world, proc, args, rules, line, taking_back=True)
            except EnglishError as problem:
                refuse(record.name, problem.message)

    def put_back(world, record):
        changes = record.changes
        for change in changes.changes:
            reason = _refusal(c, guard, unit, verb, change)
            if reason is not None:
                refuse(record.name, reason[0].lower() + reason[1:].rstrip(".") + ".")
        _step_changes.put_back(world, changes, lambda *made: c.remove_thing(*made[:2], c.kinds, made[2]))
        record.reversed_log = _step_changes.describe(changes)
        if world.hold is not None:
            world.hold.undone.extend(changes.changes)

    def reverse_if_needed(env):
        world = env.world
        if world.reacting > 1 or world.settling:
            raise EnglishError(
                "A step cannot be undone while a reaction is running.",
                line, stage="run", recoverable=True,
            )
        if getattr(world, "undo_active", None) is not None:
            raise EnglishError(
                "A step cannot be undone while another step is still running.",
                line, stage="run", recoverable=True,
            )
        step_name = name_fn(env)
        record = _bucket(world, "undo_steps", dict).get(step_name)
        if record is None:
            raise EnglishError(f'No step called "{step_name}" has been recorded.', line, stage="run", recoverable=True)
        if record.forgotten:
            refuse(step_name, "something was forgotten in it or after it.")
        if _fully_undone(record):
            raise EnglishError(f'The step called "{step_name}" was already undone.', line, stage="run", recoverable=True)
        if world.model_tainted:
            refuse(step_name, "a model can't undo a step.")
        if record.reversed_done or not _step_changes.still_stands(world, record.changes):
            if not _step_changes.stands_undone(world, record.changes):
                refuse(step_name, _what_changed(c, world, record))
            may_take_back(world, record)
        else:
            restore = world.snapshot(env) if world.actor_stack else None
            put_back(world, record)
            try:
                may_take_back(world, record)
            except EnglishError:
                restore()
                raise
            if world.replay_log is not None:
                world.replay_log.undone(step_name)
        if not record.reversed_done:
            _give_back(world, record, stays=False)
        world.changed = True
        record.reversed_done = True
        return world, record

    def execute(env):
        world, record = reverse_if_needed(env)
        for next_count, proc, comp, frame, label in _pending_compensations(world, record):
            for inner in comp.body:
                result = inner(frame)
                if inspect.isawaitable(result):
                    raise EnglishError(
                        f'Compensation for "{proc.verb}" waited in synchronous mode.',
                        line, stage="run", recoverable=False,
                    )
            record.compensated_count = next_count
            record.compensated_log.append(label)
        compensated(world, record)

    def compensated(world, record):
        _give_back(world, record, stays=True)
        record.spent = {entry: amount for entry, amount in record.spent.items() if not entry[2]}
        if world.strands is not None:
            from ._obligations import mark_due
            now = world.strands.now()
            mark_due(world, Fraction.from_float(now) if isinstance(now, float) else now)

    async def waiting(env):
        world, record = reverse_if_needed(env)
        for next_count, _, comp, frame, label in _pending_compensations(world, record):
            await carry_out(comp.body, frame)
            record.compensated_count = next_count
            record.compensated_log.append(label)
        compensated(world, record)

    if any(may_wait(comp.body) for comp in _bucket(c, "undo_compensators", dict).values()):
        execute.waits = waiting
    execute.sym = SUndoStep(line)
    c.forget_after_verb()
    _record_effects(c)
    _bucket(c, "undo_lines", list).append(line)
    return execute


def compile_report_expr(c, s):
    from .compiler import Expr
    from .prover import SUnknown

    line = s.line
    _snapshot_syntax._reject_protected_world(c, s)
    if s.at_words("reversed", "changes", "of", "the", "step", "called"):
        slot_name = "reversed_log"
    elif s.at_words("compensated", "actions", "of", "the", "step", "called"):
        slot_name = "compensated_log"
    else:
        slot_name = "left_log"
    for _ in range(6):
        s.next()

    name_expr = c.primary(s)
    if not c.fits(name_expr.type, "text"):
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', teach="types")
    name_fn = name_expr.fn

    def read_report(env):
        step_name = name_fn(env)
        record = _bucket(env.world, "undo_steps", dict).get(step_name)
        if record is None:
            raise EnglishError(f'No step called "{step_name}" has been recorded.', line, stage="run", recoverable=True)
        if not record.reversed_done and record.compensated_count == 0 and slot_name != "left_log":
            raise EnglishError(f'The step called "{step_name}" has not been undone yet.', line, stage="run", recoverable=True)
        return tuple(getattr(record, slot_name))

    expr = Expr("list of text", read_report)
    expr.sym = SUnknown("list of text", "the step undo report is known only at run time")
    return expr
