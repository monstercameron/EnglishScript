from __future__ import annotations

from dataclasses import dataclass, field
import inspect

from . import _retention, _snapshot_syntax, _step_changes
from .lexer import EnglishError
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


@dataclass
class _StepEffectTracker:
    line: object
    direct_effects: dict = field(default_factory=dict)
    direct_waits: object = None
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


def compensator_line_ahead(line):
    return _line_starts(line, ":", "to", "compensate", "for")


def compensator_ahead(s):
    return s.at_words("compensate", "for")


def step_line_ahead(line):
    return _line_starts(line, ":", "do", "as", "a", "step", "called")


def undo_line_ahead(line):
    return _line_starts(line, ".", "undo", "the", "step", "called")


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
    from .compiler import Effects, VERB_LINKS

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
    with c.recording(Effects(scope)):
        body = tuple(c.block(s.line.children, scope))
    comp = Compensator(target_proc, tuple(params), body, s.line)
    table[id(target_proc)] = comp
    target_proc.undo_compensator = comp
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
    if active.compensated_depth > 0:
        return None
    active.compensated_depth = 1
    active.in_flight = (proc, dict(frame_vars))
    return (active, proc, dict(frame_vars))


def finish_verb(world, token):
    if token is None:
        return
    active, proc, saved_args = token
    if active.in_flight is not None and active.in_flight[0] is proc:
        active.in_flight = None
        active.calls.append((proc, saved_args))


def exit_verb(world, token):
    if token is None:
        return
    active, proc, saved_args = token
    if active.in_flight is not None and active.in_flight[0] is proc:
        active.in_flight = None
        arg_summary = _format_args(proc, saved_args)
        label = f"unfinished {proc.verb} ({arg_summary})" if arg_summary else f"unfinished {proc.verb}"
        if label not in active.uncompensated_effects:
            active.uncompensated_effects.append(label)
    active.compensated_depth = 0


def compile_step(c, s):
    from .compiler import Effects, may_wait
    from .prover import SConst, SSeq

    line = s.line
    c.needs_block(s, True)
    for _ in range(5):
        s.next()
    name_expr = c.expr(s)
    c.need(s, name_expr)
    c.end(s)
    if not c.fits(name_expr.type, "text"):
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', line, teach="types")
    if isinstance(name_expr.sym, SConst) and isinstance(name_expr.sym.value, str):
        literal_name = name_expr.sym.value
        seen_names = getattr(c, "undo_step_names", None)
        if seen_names is None:
            seen_names = c.undo_step_names = {}
        if literal_name in seen_names:
            raise EnglishError(
                f'A step called "{literal_name}" is already defined in this program; give each step its own name.',
                line,
                teach="taken",
            )
        seen_names[literal_name] = line

    tracker = _StepEffectTracker(line)
    step_effects = Effects()
    c.atomic_stack.append(tracker)
    try:
        with c.recording(step_effects):
            body = tuple(c.block(line.children, c.scope))
    finally:
        c.atomic_stack.pop()

    if tracker.direct_waits is not None or may_wait(body):
        raise EnglishError(
            "A reversible step cannot wait or pause while running, because concurrent strands could change the world in between.",
            tracker.direct_waits or line,
            teach="strands",
        )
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
        active = _ActiveStep(step_name)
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
        try:
            for inner in body:
                inner(env)
        finally:
            world.undo_active = None
            world.out = saved_out
            changes = _step_changes.between(world, before, _step_changes.picture(world))
            if _step_changes.ledger_change(world, changes) is not None:
                restore()
                raise EnglishError("This step records an event or makes an obligation, and that can't be undone.", line,
                                   stage="run", recoverable=True, hint="Write that sentence after the step.")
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
            )
            if _retention.epoch(world) != epoch:
                _forget(steps[step_name])

    execute.sym = SSeq(tuple(getattr(st, "sym", None) for st in body))
    return execute


def _proc_call_graph(c):
    graph = {}
    for caller, callee, _, _ in getattr(c, "call_edges", ()):
        graph.setdefault(id(caller), []).append(callee)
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


def check_steps(c):
    """Verify at compile time that steps and any reactions they set off can be undone safely."""
    from .compiler import EFFECT_LABELS

    compensators = _bucket(c, "undo_compensators", dict)
    undo_verbs = _bucket(c, "undo_verbs", dict)
    call_graph = _proc_call_graph(c)
    nonlocal_ids = {id(e) for e in getattr(c, "nonlocal_reactions", ())}
    rx_map = getattr(c, "_rx_transitive", {})
    rx_extra = getattr(c, "_rx_extra", {})

    if undo_verbs:
        seen_check = set()
        for eff in [e for _, e in getattr(c, "reaction_effects", ())] + list(getattr(c, "settled_effects", ())):
            if id(eff) in seen_check or getattr(eff, "answers_outside", False):
                continue
            seen_check.add(id(eff))
            for proc in _reachable_procs([p for p, _ in getattr(eff, "called_procs", ())], call_graph):
                if id(proc) in undo_verbs:
                    rline = eff.line.number if getattr(eff, "line", None) is not None else undo_verbs[id(proc)].number
                    raise EnglishError(
                        f'The reaction on line {rline} cannot call "{proc.verb}", because it undoes a step.',
                        eff.line or undo_verbs[id(proc)],
                        teach="capability",
                    )

    for step_line, tracker, step_effects in _bucket(c, "undo_step_checks", list):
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
                for proc in _reachable_procs([p for p, _ in getattr(eff, "called_procs", ())], call_graph):
                    if _collect_effect_mutations(c, getattr(proc, "effects", None), kinds, written_targets):
                        touches_global = True

        for eff in triggered_rx:
            rline = eff.line.number if getattr(eff, "line", None) is not None else step_line.number
            if getattr(eff, "debounced", False):
                raise EnglishError(
                    f'This step can set off a delayed reaction on line {rline}, which runs after the step ends and cannot be undone.',
                    step_line,
                    teach="capability",
                )
            entry = rx_map.get(id(eff))
            extra = rx_extra.get(id(eff))
            if entry is not None:
                r_cats, r_waits, r_ends, _, _ = entry
                _, r_asks = extra if extra is not None else ({}, None)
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
                if r_asks is not None:
                    raise EnglishError(
                        f'This step can set off the reaction on line {rline}, which asks a person for input on line {r_asks[0].number} and has no compensation.',
                        step_line,
                        teach="capability",
                    )
                if r_cats:
                    cat, (oln, _) = next(iter(r_cats.items()))
                    label = EFFECT_LABELS.get(cat, cat)
                    raise EnglishError(
                        f'This step can set off the reaction on line {rline}, which {label} on line {oln.number} and has no compensation.',
                        step_line,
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
                for proc in _reachable_procs([p for p, _ in getattr(seff, "called_procs", ())], call_graph):
                    _collect_effect_mutations(c, getattr(proc, "effects", None), settled_kinds, settled_targets)
                if _targets_overlap(c, written_targets, settled_targets):
                    sline = seff.line.number if getattr(seff, "line", None) is not None else step_line.number
                    raise EnglishError(
                        f'The "Whenever everything has settled" block on line {sline} changes values that this step also changes; because settled blocks run after a step is recorded, undoing the step would conflict or leave the wrong value.',
                        step_line,
                        teach="capability",
                    )

        for callee, call_line in tracker.called_procs:
            if getattr(callee, "actual_waits", None) is not None:
                raise EnglishError(
                    f'Verb "{callee.verb}" waits while running and cannot be used inside a reversible step.',
                    call_line or step_line,
                    teach="strands",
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
            if outside and id(callee) not in compensators:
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


def _fully_undone(record):
    return record.reversed_done and record.compensated_count >= len(record.calls)


def _forget(record):
    record.changes = _step_changes.StepChanges()
    record.calls = ()
    record.reversed_log = ()
    record.left_log = ()
    record.compensated_log = []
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

    line = s.line
    reaction = getattr(c, "current_reaction_effects", None)
    if reaction is not None and not reaction.answers_outside:
        raise EnglishError('A step cannot be undone inside this "Whenever".', line, teach="capability",
                           hint="Undo it in the answer to something a person does, such as pressing a button.")
    if any(isinstance(entry, _StepEffectTracker) for entry in c.atomic_stack):
        raise EnglishError("A step cannot be undone while another step is running.", line, teach="capability")
    c.needs_block(s, False)
    for _ in range(4):
        s.next()
    name_expr = c.expr(s)
    c.need(s, name_expr)
    c.end(s)
    if not c.fits(name_expr.type, "text"):
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', line, teach="types")
    if c.verb is not None:
        _bucket(c, "undo_verbs", dict).setdefault(id(c.verb), line)

    name_fn = name_expr.fn
    guard = getattr(c.structured, "writer_guard", None)
    unit, verb = c.unit, c.verb if reaction is None or c.verb.changes_only is not None else None

    def refuse(step_name, reason):
        raise EnglishError(f'I can\'t undo the step called "{step_name}", because {reason}', line, stage="run",
                           recoverable=True)

    def put_back(world, record):
        changes = record.changes
        if world.model_tainted or world.actor_stack:
            refuse(record.name, "someone else is acting now.")
        for change in changes.changes:
            reason = _refusal(c, guard, unit, verb, change)
            if reason is not None:
                refuse(record.name, reason[0].lower() + reason[1:].rstrip(".") + ".")
        _step_changes.put_back(world, changes, lambda *made: c.remove_thing(*made[:2], c.kinds, made[2]))
        record.reversed_log = _step_changes.describe(changes)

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
        if record.reversed_done or not _step_changes.still_stands(world, record.changes):
            if not _step_changes.stands_undone(world, record.changes):
                refuse(step_name, "something it changed has changed again since.")
        else:
            put_back(world, record)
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

    async def waiting(env):
        world, record = reverse_if_needed(env)
        for next_count, _, comp, frame, label in _pending_compensations(world, record):
            await carry_out(comp.body, frame)
            record.compensated_count = next_count
            record.compensated_log.append(label)

    if any(may_wait(comp.body) for comp in _bucket(c, "undo_compensators", dict).values()):
        execute.waits = waiting
    execute.sym = SUndoStep(line)
    c.forget_after_verb()
    _record_effects(c)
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
        s.fail(f'A step name must be text, not {c.describe(name_expr.type)}.', line, teach="types")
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
