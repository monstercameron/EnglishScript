from contextlib import contextmanager
from dataclasses import dataclass, field

from . import _marks
from . import _other_words
from . import _policy_syntax as policy_syntax
from . import _private_flow as private_flow
from ._reasons import fullest
from .lexer import EnglishError
from .runtime import Env, _Signal


SAFE_COUNTERFACTUAL_LIBRARIES = frozenset({"random", "time", "math"})
_MARKS = ("protected", "protected_from", "role_deps", "global_deps", "source_deps", "call_deps", "field_deps",
          "integrity", "integrity_from", "user_confirmed", "provenance_origins", "marks")


class _SupposeAnswer(_Signal):
    def __init__(self, value):
        self.value = value


@dataclass
class SupposeReturnOwner:
    return_type: str
    returns_protected: bool = False
    returns_protected_from: str = None
    returns_integrity: str = "verified"
    returns_integrity_from: str = None
    result_depends_on_roles: set = field(default_factory=set)
    result_global_deps: set = field(default_factory=set)
    result_call_deps: set = field(default_factory=set)
    result_field_deps: set = field(default_factory=set)
    read_sources: set = field(default_factory=set)


ASKED = ("model", "judge")
LOOK_AHEAD = "Look ahead:"


@dataclass
class CounterfactualBlock:
    kind_label: str
    line: object
    is_consider: bool = False
    has_say: bool = False
    has_any_sink: bool = False
    has_nonprivate_change: bool = False
    outer_binding_ids: set = field(default_factory=set)
    direct_forbidden: list = field(default_factory=list)
    called_procs: list = field(default_factory=list)
    called_workouts: list = field(default_factory=list)
    undoes: list = field(default_factory=list)
    mocked_providers: list = field(default_factory=list)
    mutated_kinds: set = field(default_factory=set)
    touches_global: bool = False
    direct_waits: object = None
    direct_ends: object = None
    is_imagined: bool = False
    rests_on: _marks.Marks = _marks.CLEAN


def only_names_a_value(line):
    """Does this sentence do nothing but give a value a name inside its block?"""
    words = line.tokens
    if len(words) > 4 and words[-4].is_word("over") and words[0].is_word("imagine", "compare"):
        return True
    return bool(words) and words[0].is_word("let") and not any(word.is_word("new") for word in words)


def init_counterfactual_state(c):
    c.counterfactual_stack = []
    c.counterfactual_blocks = []
    c.counterfactual_return = None
    c.imagined_call_sites = []
    c.flow = _marks.MarkFlow()
    c.pc_imagined_stack = []
    c.pc_exit_imagined = False
    c._last_block_pc_exit_imagined = False


def _sentence(line):
    from .compiler import Sentence
    return Sentence(line)


def is_inert_value_type(c, type_, _seen=None):
    from .compiler import base, is_list, is_map, is_set, is_verb_type, item_type, map_types, set_item_type, unwrap_verified
    if not type_:
        return False
    seen = set() if _seen is None else set(_seen)
    cur = unwrap_verified(type_)
    if cur.endswith("?"):
        cur = cur[:-1]
    cur = unwrap_verified(cur)
    if cur in seen:
        return True
    seen.add(cur)
    if is_verb_type(cur):
        return False
    if cur == "\0thing":
        return False
    if cur in c.contracts:
        return False
    if is_list(cur):
        return is_inert_value_type(c, item_type(cur), seen)
    if is_set(cur):
        return is_inert_value_type(c, set_item_type(cur), seen)
    if is_map(cur):
        kt, vt = map_types(cur)
        return is_inert_value_type(c, kt, seen) and is_inert_value_type(c, vt, seen)
    if cur in c.refinements:
        return is_inert_value_type(c, c.refinements[cur].base_type, seen)
    if cur in c.match_kinds:
        return True
    if cur in c.choice_sets:
        cset = c.choice_sets[cur]
        payloads = getattr(cset, "payloads", None) or {}
        for fields in payloads.values():
            for ftype in fields.values():
                if not is_inert_value_type(c, ftype, seen):
                    return False
        return True
    if cur in c.kinds:
        kobj = c.kinds[cur]
        if not getattr(kobj, "is_record", False):
            return False
        for ftype in kobj.fields.values():
            if not is_inert_value_type(c, ftype, seen):
                return False
        return True
    prim = base(cur)
    if prim in ("number", "money", "percent", "time", "date", "text", "yes or no") or prim in c.currencies:
        return True
    return False


def is_orderable_score_type(c, type_):
    from .compiler import base, unwrap_verified
    if not type_:
        return False
    cur = unwrap_verified(type_)
    if cur.endswith("?"):
        return False
    prim = c.base_prim(cur)
    if prim in ("number", "money", "percent", "time", "date") or prim in c.currencies:
        return True
    if base(cur) in c.currencies:
        return True
    return False


def counterfactual_error_message(kind_label, line_num):
    return (
        f'Inside "{kind_label}", a program may not contact the web, ask a model or a judge, write files, wait, '
        f"create obligations, forget data or change page elements (found on line {line_num}). "
        'Install a mock handler with "Using ... as ..." if you want to simulate it.'
    )


def record_forbidden_effect(c, category, line=None):
    ln = line or c.line
    if c.verb is not None:
        if not hasattr(c.verb, "direct_counterfactual_forbidden"):
            c.verb.direct_counterfactual_forbidden = []
        c.verb.direct_counterfactual_forbidden.append((category, ln))
    if c.workout is not None:
        if not hasattr(c.workout, "direct_counterfactual_forbidden"):
            c.workout.direct_counterfactual_forbidden = []
        c.workout.direct_counterfactual_forbidden.append((category, ln))
    if c.current_reaction_effects is not None:
        if not hasattr(c.current_reaction_effects, "direct_counterfactual_forbidden"):
            c.current_reaction_effects.direct_counterfactual_forbidden = []
        c.current_reaction_effects.direct_counterfactual_forbidden.append((category, ln))
    if c.counterfactual_stack:
        active = frozenset(c._active_abilities())
        if category == "web" and "web" in active:
            record_counterfactual_mock_providers(c, "web", ln)
            return
        _refuse_here(c.counterfactual_stack[-1], category, ln)


def _refuse_here(cb, category, ln):
    cb.direct_forbidden.append((category, ln))
    raise EnglishError(
        counterfactual_error_message(cb.kind_label, ln.number if ln is not None else 1),
        ln,
        ln.indent if ln is not None else 0,
        max(1, len(ln.text.strip())) if ln is not None else 1,
        teach="counterfactual",
    )


def record_unmocked_question(c, category, line):
    """A question to a model or a judge with no mock in place. "Look ahead" refuses it with a message of its own."""
    cb = next((cb for cb in reversed(c.counterfactual_stack) if cb.kind_label != LOOK_AHEAD), None)
    if cb is not None:
        _refuse_here(cb, category, line)


def _is_mocked(category, active):
    return category.removeprefix("library:") in active and category in ("web", "library:web", *ASKED)


def _allowed(cb, category, active):
    return _is_mocked(category, active) or category in ASKED and cb.kind_label == LOOK_AHEAD


def _asked_directly(shape):
    return [(cat, ln) for cat, ln in getattr(shape, "direct_unmocked_effects", {}).items() if cat in ASKED]


def _record_owner_providers(c, provs, active, line):
    if not provs:
        return
    for target in (c.verb, c.workout, c.current_reaction_effects):
        if target is not None:
            if not hasattr(target, "direct_counterfactual_providers"):
                target.direct_counterfactual_providers = []
            for pv in provs:
                target.direct_counterfactual_providers.append((pv, active, line))
    for cb in c.counterfactual_stack:
        for pv in provs:
            cb.mocked_providers.append((pv, active, line))


def record_counterfactual_mock_providers(c, ab_key, line):
    active = frozenset(c._active_abilities()) - {ab_key}
    provs = getattr(c, "handled_providers", {}).get(ab_key, ())
    _record_owner_providers(c, provs, active, line)


def record_counterfactual_contract_call(c, contract, prov_expr, line):
    active = frozenset(c._active_abilities()) - {contract.name}
    provs = getattr(c, "handled_providers", {}).get(contract.name, ())
    if not provs:
        prov_low = (getattr(prov_expr, "text", "") or "").strip().casefold()
        exact = c.providers.get((prov_low, contract.name))
        if exact is not None:
            provs = (exact,)
        else:
            provs = tuple(pv for (_, ck), pv in c.providers.items() if ck == contract.name)
    _record_owner_providers(c, provs, active, line)


def record_counterfactual_call(c, proc, line):
    if not c.counterfactual_stack:
        return
    active = frozenset(c._active_abilities())
    lib = getattr(getattr(proc, "unit", None), "name", None) if getattr(getattr(proc, "unit", None), "kind", None) == "library" else None
    if lib is not None and lib not in SAFE_COUNTERFACTUAL_LIBRARIES:
        if lib == "web" and "web" in active:
            record_counterfactual_mock_providers(c, "web", line)
            return
        record_forbidden_effect(c, f"library:{lib}", line)
        return
    for cb in c.counterfactual_stack:
        cb.called_procs.append((proc, active, line))


def record_counterfactual_workout(c, w, line):
    if not c.counterfactual_stack:
        return
    active = frozenset(c._active_abilities())
    lib = getattr(getattr(w, "unit", None), "name", None) if getattr(getattr(w, "unit", None), "kind", None) == "library" else None
    if lib is not None and lib not in SAFE_COUNTERFACTUAL_LIBRARIES:
        if lib == "web" and "web" in active:
            record_counterfactual_mock_providers(c, "web", line)
            return
        record_forbidden_effect(c, f"library:{lib}", line)
        return
    for cb in c.counterfactual_stack:
        cb.called_workouts.append((w, active, line))


def record_counterfactual_mutation(c, kind=None, is_global=False, is_private=False):
    for cb in c.counterfactual_stack:
        if kind is not None:
            cb.mutated_kinds.add(kind)
        if is_global:
            cb.touches_global = True
        if not is_private:
            cb.has_nonprivate_change = True


def record_counterfactual_say(c):
    for cb in c.counterfactual_stack:
        cb.has_say = True


def record_counterfactual_sink(c):
    for cb in c.counterfactual_stack:
        cb.has_any_sink = True


def record_counterfactual_wait(c, line):
    ln = line or c.line
    if c.counterfactual_stack:
        cb = c.counterfactual_stack[-1]
        if cb.direct_waits is None:
            cb.direct_waits = ln
        raise EnglishError(
            f'Inside "{cb.kind_label}", no time passes, so a program may not wait (found on line '
            f"{ln.number if ln is not None else 1}). Leave the wait out, and write only what is different after it.",
            ln,
            ln.indent if ln is not None else 0,
            max(1, len(ln.text.strip())) if ln is not None else 1,
            teach="counterfactual",
        )


def record_counterfactual_end(c, line):
    ln = line or c.line
    if c.counterfactual_stack:
        cb = c.counterfactual_stack[-1]
        if cb.direct_ends is None:
            cb.direct_ends = ln
        raise EnglishError(
            counterfactual_error_message(cb.kind_label, ln.number if ln is not None else 1),
            ln,
            ln.indent if ln is not None else 0,
            max(1, len(ln.text.strip())) if ln is not None else 1,
            teach="counterfactual",
        )


def suppose_ahead(c, s):
    toks = s.line.tokens
    if not toks:
        return False
    starts_suppose = toks[0].is_word("suppose")
    starts_imagine = toks[0].is_word("imagine")
    starts_long = len(toks) >= 4 and toks[0].is_word("in") and toks[1].is_word("an") and toks[2].is_word("imaginary") and toks[3].is_word("world")
    if not (starts_suppose or starts_imagine or starts_long):
        return False
    if s.line.terminator != ":":
        return False
    proc_name = "suppose" if starts_suppose else ("imagine" if starts_imagine else None)
    if proc_name is not None and proc_name in c.procs:
        block_name = "Suppose:" if starts_suppose else "Imagine:"
        s.fail(
            f'This could be your verb "{proc_name}" or an "{block_name}" dry-run block.',
            s.toks[0],
            hint=f'Rename your verb "{proc_name}" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    return True


def consider_chain_ahead(c, line):
    toks = line.tokens
    if len(toks) < 4:
        return False
    if not (toks[0].is_word("consider") and toks[1].is_word("these") and toks[2].is_word("possibilities")):
        return False
    if "consider" in c.procs:
        _sentence(line).fail(
            'This could be your verb "consider" or a "Consider these possibilities:" block.',
            toks[0],
            hint='Rename your verb "consider" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    return True


def is_possibility_line(line):
    toks = line.tokens
    return bool(toks) and toks[0].is_word("possibility") and line.terminator == ":"


def is_carry_out_line(line, c=None):
    toks = line.tokens
    if c is not None and ("carry" in c.procs or "carry out" in c.procs):
        return False
    return (
        len(toks) >= 5
        and toks[0].is_word("carry")
        and toks[1].is_word("out")
        and toks[2].is_word("the")
        and toks[3].is_word("possibility")
    )


def is_if_none_fits_line(line):
    toks = line.tokens
    return (
        len(toks) == 4
        and toks[0].is_word("if")
        and toks[1].is_word("none")
        and toks[2].is_word("fits")
        and line.terminator == ":"
    )


def _waits_on_value(c, proc, seen):
    """Whether this verb, or one it calls, waits for a time or condition that isn't written out."""
    if id(proc) in seen:
        return False
    seen.add(id(proc))
    return getattr(proc, "waits_on_value", False) or any(
        _waits_on_value(c, callee, seen) for caller, callee, *_ in c.call_edges if caller is proc)


def check_imagined_effect_calls(c, linting=False):
    """Reject imagined arguments at calls whose resolved effect graph changes reality."""
    from ._timing import waits
    errors = []
    known = {}
    sites = getattr(c, "imagined_call_sites", ())
    every = frozenset().union(*(marks.via for _, marked_args, _ in sites for _, _, marks in marked_args))
    _marks.comes_from_imagined(_marks.Marks(via=every), known)
    for proc, marked_args, line in sites:
        imagined_args = [(text, span, marks) for text, span, marks in marked_args
                         if _marks.comes_from_imagined(marks, known)]
        if not imagined_args:
            continue
        effects = getattr(proc, "effects", None)
        if effects is None:
            continue
        locals_ = set(effects.boundary.names.values()) if effects.boundary is not None else set()
        changes_world = bool({*getattr(effects, "direct_effects", ()), *getattr(proc, "actual_effects", ())} - {"user"})
        for key, _, _ in getattr(effects, "changes", ()):
            if key[0] == "var" and (key[1] in locals_ or key[1].slot not in c.globals.names):
                continue
            changes_world = True
            break
        text, span, marks = imagined_args[0]
        does = "changes real state"
        if not changes_world:
            conditional = text == "an imagined condition"
            if not (waits(proc) if conditional else _waits_on_value(c, proc, set())):
                continue
            does = "decides a real wait"
        cause = _marks.imagined_cause(marks) if text == "an imagined condition" else None
        errors.append(EnglishError(
            f'An imagined value ({text}) cannot be passed to "{proc.verb}" because it {does}. Adapt it to reality first.'
            if cause is None else
            f'"{proc.verb}" {does} here because of an imagined value: {cause}. Adapt it to reality first.',
            line, span[0], max(1, span[1] - span[0]), teach="evidence", hint=_marks.TO_REALITY,
        ))
    if errors:
        if linting and c.lint is not None:
            for error in errors:
                c.lint.add(error, "error")
        else:
            raise errors[0]


@contextmanager
def dry_run(world, env, extra_things=()):
    """Show nothing, ask nobody, and put every change back afterwards."""
    restore = world.imagined(env, extra_things=extra_things)
    hosts = ("out", "err", "web", "ask", "model", "judge", "judges", "model_tainted")
    kept = {name: getattr(world, name) for name in hosts}
    names = [(thing, thing.name) for things in (*world.things.values(), extra_things) for thing in things]
    answers, traces, actors = world.answers.copy(), list(world.tool_traces), list(world.actor_stack)
    handlers = {effect: list(stack) for effect, stack in world.handler_stacks.items()}
    world.out = world.err = lambda _: None
    world.web = world.ask = world.model = world.judge = world.judges = None
    world.handler_stacks = {effect: list(stack) for effect, stack in handlers.items()
                            if effect not in ("model", "judge", "web", "ask", "files")}
    try:
        yield
    finally:
        restore()
        for thing, name in names:
            thing.name = name
        for name, value in kept.items():
            setattr(world, name, value)
        world.answers, world.tool_traces, world.actor_stack = answers, traces, actors
        world.handler_stacks = handlers


@contextmanager
def marks_put_back(scope):
    """What a block learns about the names outside it goes when its changes are undone."""
    kept = []
    while scope is not None:
        kept.extend((binding, {mark: getattr(binding, mark) for mark in _MARKS}) for binding in scope.names.values())
        scope = scope.parent
    try:
        yield
    finally:
        for binding, marks in kept:
            for mark, value in marks.items():
                setattr(binding, mark, value)


@contextmanager
def imagined_block(c, label, line):
    """Compile the sentences inside as imagined ones: their effects are checked apart from the program's."""
    block = CounterfactualBlock(label, line, outer_binding_ids=_visible_binding_ids(c.scope))
    c.counterfactual_blocks.append(block)
    names = ("present", "effects", "recorders", "counterfactual_return", "loops", "current_find_effects")
    kept = {name: getattr(c, name) for name in names}
    block.effects = c._make_find_effects(c.scope)
    c.counterfactual_stack.append(block)
    c.counterfactual_return, c.loops, c.current_find_effects = None, [], block.effects
    try:
        with marks_put_back(c.scope):
            yield block
    finally:
        c.flow.undone()
        c.counterfactual_stack.pop()
        for name, value in kept.items():
            setattr(c, name, value)


def asks_a_model(block):
    """Whether a verb or worked-out value the block uses asks a model or a judge, however deep.
    What a verb it is given may do is judged once every block is read."""
    seen, waiting = set(), [block]
    while waiting:
        used = waiting.pop()
        if id(used) in seen:
            continue
        seen.add(id(used))
        only_assumed = set(getattr(used, "assumed_effects", ())) - set(getattr(used, "sure_effects", ()))
        if {"model", "judge"} & set(getattr(used, "direct_effects", ())) - only_assumed:
            return True
        waiting.extend(entry[0] for name in ("called_procs", "called_workouts") for entry in getattr(used, name, ()))
    return False


def _visible_binding_ids(scope):
    ids = set()
    cur = scope
    while cur is not None:
        for b in cur.names.values():
            ids.add(id(b))
        cur = cur.parent
    return ids


def _visible_bindings_by_slot(scope):
    out = {}
    cur = scope
    while cur is not None:
        for b in cur.names.values():
            if b.slot not in out:
                out[b.slot] = b
        cur = cur.parent
    return out


def _collect_written_var_slots(steps):
    from .prover import SAssign, SAtomic, SAugAssign, SConsider, SFind, SIf, SLoop, SSeq, STry
    slots = set()
    for st in steps or ():
        if st is None:
            continue
        if isinstance(st, (SAssign, SAugAssign)) and st.target_kind == "var":
            slots.add(st.target)
        elif isinstance(st, SSeq):
            slots.update(_collect_written_var_slots(st.steps))
        elif isinstance(st, SAtomic):
            slots.update(_collect_written_var_slots(st.body))
        elif isinstance(st, SIf):
            for _, b in st.branches:
                slots.update(_collect_written_var_slots(b))
            slots.update(_collect_written_var_slots(st.else_steps))
        elif isinstance(st, STry):
            slots.update(_collect_written_var_slots(st.body))
            for _, hb in st.handlers:
                slots.update(_collect_written_var_slots(hb))
            slots.update(_collect_written_var_slots(st.always_steps))
        elif isinstance(st, SLoop):
            slots.update(_collect_written_var_slots(st.body))
        elif isinstance(st, SFind):
            for v in st.vars:
                slots.add(v[0])
            slots.update(_collect_written_var_slots(st.none_body))
        elif isinstance(st, SConsider):
            for bs in st.branches:
                slots.update(_collect_written_var_slots(bs))
            slots.update(_collect_written_var_slots(st.none_body))
    return slots


def stmt_suppose(c, s):
    from .compiler import Effects, is_verified_type
    from .prover import SSuppose

    imagine = s.at_word("imagine") or s.at_words("in", "an", "imaginary", "world")
    bind_toks = None
    bind_name = None
    want_type = None
    if s.at_word("imagine"):
        s.next()
        s.eat_word("a", "an", "the")
        bind_toks = []
        while s.peek().kind == "WORD" and not s.peek().is_punct("("):
            bind_toks.append(s.next())
        if not bind_toks:
            s.fail('After "Imagine" comes a name and an inert value type, as in "Imagine ideal (plan):".',
                   s.peek(), teach="counterfactual")
        c.check_new_name(s, bind_toks, "a variable")
        bind_name = " ".join(t.low for t in bind_toks)
        type_start = s.peek().col
        s.expect_punct("(")
        want_type = c.bracket_type(s)
        type_end = s.prev_end(type_start)
        if not is_inert_value_type(c, want_type):
            s.fail_span(
                'Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave an imaginary world.',
                (type_start, type_end), teach="counterfactual",
            )
    else:
        if s.at_words("in", "an", "imaginary", "world"):
            for _ in range(4):
                s.next()
            s.eat_punct(",")
        else:
            s.next()
        if s.at_word("giving") or s.eat_punct(","):
            s.expect_word("giving", hint='Write: Suppose, giving (<type>) and let <name> be the result:', teach="sentence_form")
            type_start = s.peek().col
            s.expect_punct("(")
            want_type = c.bracket_type(s)
            type_end = s.prev_end(type_start)
            if not is_inert_value_type(c, want_type):
                s.fail_span(
                    'Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave a "Suppose:" block.',
                    (type_start, type_end), teach="counterfactual",
                )
            s.expect_word("and", teach="sentence_form")
            s.expect_word("let", teach="sentence_form")
            s.eat_word("the")
            bind_toks = []
            while s.peek().kind == "WORD" and not s.at_word("be"):
                bind_toks.append(s.next())
            if not bind_toks:
                s.fail('After "and let" comes a name for the result.', teach="sentence_form")
            c.check_new_name(s, bind_toks, "a variable")
            bind_name = " ".join(t.low for t in bind_toks)
            s.expect_word("be", teach="sentence_form")
            s.expect_word("the", teach="sentence_form")
            s.expect_word("result", teach="sentence_form")
        elif s.toks[0].is_word("suppose") and s.peek().kind == "WORD":
            _other_words.imagined_first(s)
    c.needs_block(s, True)
    c.end(s)

    cb = CounterfactualBlock("Imagine:" if imagine else "Suppose:", s.line,
                             outer_binding_ids=_visible_binding_ids(c.scope), is_imagined=imagine)
    c.counterfactual_blocks.append(cb)
    saved_present = c.present
    saved_effects = c.effects
    saved_recorders = c.recorders
    saved_ret = c.counterfactual_return
    saved_loops = c.loops
    ret_owner = SupposeReturnOwner(want_type) if want_type is not None else None

    c.counterfactual_stack.append(cb)
    scratch_eff = Effects()
    c.effects = scratch_eff
    c.recorders = [scratch_eff]
    c.loops = []
    if ret_owner is not None:
        c.counterfactual_return = ret_owner
    try:
        with marks_put_back(c.scope), private_flow.discarded(c):
            body = c.block(s.line.children)
    finally:
        c.flow.undone()
        c.counterfactual_stack.pop()
        c.effects = saved_effects
        c.recorders = saved_recorders
        c.present = saved_present
        c.counterfactual_return = saved_ret
        c.loops = saved_loops

    if ret_owner is None:
        if c._last_block_pc_exit is not None and c.pc_exit_protected is None:
            c.pc_exit_protected = c._last_block_pc_exit
        if c._last_block_pc_exit_deps != (frozenset(), frozenset(), frozenset()):
            eg, er, ec = c.pc_exit_deps
            lg, lr, lc = c._last_block_pc_exit_deps
            c.pc_exit_deps = (eg | lg, er | lr, ec | lc)
        if c._last_block_pc_exit_integrity is not None and c.pc_exit_integrity is None:
            c.pc_exit_integrity = c._last_block_pc_exit_integrity
        if c._last_block_pc_exit_integrity_deps != (frozenset(), frozenset(), frozenset(), frozenset()):
            ig, ir, ic, ifd = c.pc_exit_integrity_deps
            jg, jr, jc, jfd = c._last_block_pc_exit_integrity_deps
            c.pc_exit_integrity_deps = (ig | jg, ir | jr, ic | jc, ifd | jfd)

    if ret_owner is not None and not c.answers(body):
        s.fail(
            f'Every path through "{cb.kind_label}" must end with "The answer is ...".',
            s.toks[0],
            hint='End each branch with "The answer is <value>.".',
            teach="answer_place",
        )

    bind_slot = None
    if want_type is not None:
        pc_prot, pc_psrc, pc_pln = policy_syntax.current_pc_protected(c)
        pc_ilvl, pc_isrc, pc_iln = policy_syntax.current_pc_integrity(c)
        is_prot = ret_owner.returns_protected or pc_prot
        prot_from = ret_owner.returns_protected_from or (f"{pc_psrc} on line {pc_pln}" if pc_prot else None)
        is_op = (ret_owner.returns_integrity == "opinion") or (pc_ilvl == "opinion")
        op_from = ret_owner.returns_integrity_from or (f"{pc_isrc or 'a model'} (line {pc_iln})" if pc_ilvl == "opinion" else None)
        bind_slot = c.bind_reply(
            s,
            bind_name,
            bind_toks,
            want_type,
            "the result",
            integrity="opinion" if is_op else ("verified" if (is_verified_type(want_type) or ret_owner.returns_integrity == "verified") else "unverified"),
            integrity_from=op_from,
        )
        binding = c.scope.names.get(bind_slot)
        if binding is not None:
            binding.let = True
            binding.protected = is_prot
            binding.protected_from = prot_from
            binding.role_deps = frozenset(ret_owner.result_depends_on_roles)
            binding.global_deps = frozenset(ret_owner.result_global_deps)
            binding.call_deps = frozenset(ret_owner.result_call_deps)
            binding.field_deps = frozenset(ret_owner.result_field_deps)
            binding.source_deps = frozenset(ret_owner.read_sources)
            binding.imagined = True

    run_block = c.run_block
    has_return = want_type is not None

    def step(env):
        from .runtime import _NeedAnswer
        world = env.world
        restore = world.imagined(env)
        saved_answers = world.answers.copy()
        saved_traces = list(world.tool_traces)
        saved_handlers = {k: list(v) for k, v in world.handler_stacks.items()}
        saved_actors = list(world.actor_stack)
        saved_tainted = world.model_tainted
        saved_out = world.out
        saved_err = world.err
        out_buf = []
        err_buf = []
        world.out = out_buf.append
        world.err = err_buf.append
        got = False
        result_val = None
        suspended = False
        try:
            run_block(body, env)
        except _SupposeAnswer as ans:
            got = True
            result_val = ans.value
        except _NeedAnswer:
            suspended = True
            raise
        finally:
            world.out = saved_out
            world.err = saved_err
            restore()
            world.answers = saved_answers
            world.tool_traces = saved_traces
            world.handler_stacks = saved_handlers
            world.actor_stack = saved_actors
            world.model_tainted = saved_tainted or world.model_tainted
            if not suspended:
                for msg in out_buf:
                    world.out(msg)
                for msg in err_buf:
                    world.err(msg)
        if has_return:
            if not got:
                raise EnglishError(
                    f'A "{cb.kind_label}" block finished without "The answer is ...".',
                    s.line,
                    stage="run",
                    recoverable=False,
                    teach="answer_place",
                )
            env.vars[bind_slot] = result_val

    body_syms = tuple(getattr(st, "sym", None) for st in body)
    step.sym = SSuppose(body_syms, bind_slot, bind_name or "", want_type, s.line)
    step.answers = False if has_return else c.answers(body)
    step.leaves = False if has_return else c.leaves(body)
    return step


def adapt_ahead(c, s):
    toks = s.line.tokens
    if not toks or not toks[0].is_word("adapt"):
        return False
    is_using = (
        s.line.terminator == "."
        and any(
            toks[i].is_word("to") and toks[i + 1].is_word("reality") and toks[i + 2].is_word("using")
            for i in range(1, len(toks) - 2)
        )
    )
    is_where = (
        s.line.terminator == ":"
        and any(
            toks[i].is_word("to") and toks[i + 1].is_word("reality")
            for i in range(1, len(toks) - 1)
        )
        and len(toks) >= 2
        and (toks[-1].is_word("where") or (toks[-1].kind == "END" and toks[-2].is_word("where")))
    )
    if not (is_using or is_where):
        return False
    if "adapt" in c.procs:
        s.fail(
            'This could be your verb "adapt" or the built-in "Adapt ... to reality" boundary.',
            s.toks[0], hint='Rename your verb "adapt" so each sentence reads one way.', teach="ambiguous_name",
        )
    return True


def _numeric_domain(c, type_):
    from fractions import Fraction
    import math
    from .compiler import base, is_opt

    if is_opt(type_):
        return None
    plain = base(type_)
    ref = c.refinements.get(plain)
    inner = ref.base_type if ref is not None else plain
    prim = c.base_prim(inner)
    if prim not in ("number", "money", "percent", "time") and inner not in c.currencies:
        return None
    whole = bool(ref.whole) if ref is not None else False
    low = None
    high = None
    if ref is not None and ref.bounds is not None:
        lo, lo_closed, hi, hi_closed = ref.bounds
        if lo is not None:
            if not lo_closed:
                if whole:
                    low = Fraction(math.floor(lo) + 1)
                else:
                    return ("open_continuous", inner, ref)
            else:
                low = Fraction(lo)
        if hi is not None:
            if not hi_closed:
                if whole:
                    high = Fraction(math.ceil(hi) - 1)
                else:
                    return ("open_continuous", inner, ref)
            else:
                high = Fraction(hi)
    return (whole, low, high, inner, ref)


def _rewrite_adapt_sym(node, result_slot, field_slots, field_types):
    from dataclasses import replace
    from .prover import SBetween, SBin, SBool, SCmp, SField, SNeg, SNot, SVar

    if node is None:
        return None
    if isinstance(node, SField) and isinstance(node.target, SVar) and node.target.slot == result_slot:
        if node.prop in field_slots:
            return SVar(field_slots[node.prop], node.prop, field_types[node.prop])
        return node
    if isinstance(node, (SNeg, SNot)):
        return replace(node, inner=_rewrite_adapt_sym(node.inner, result_slot, field_slots, field_types))
    if isinstance(node, (SBin, SCmp)):
        return replace(
            node,
            left=_rewrite_adapt_sym(node.left, result_slot, field_slots, field_types),
            right=_rewrite_adapt_sym(node.right, result_slot, field_slots, field_types),
        )
    if isinstance(node, SBetween):
        return replace(
            node,
            val=_rewrite_adapt_sym(node.val, result_slot, field_slots, field_types),
            lo=_rewrite_adapt_sym(node.lo, result_slot, field_slots, field_types),
            hi=_rewrite_adapt_sym(node.hi, result_slot, field_slots, field_types),
        )
    if isinstance(node, SBool):
        return replace(
            node,
            parts=tuple(_rewrite_adapt_sym(part, result_slot, field_slots, field_types) for part in node.parts),
        )
    return node


def _adapt_affine(node):
    from ._fixed_counts import count_of
    from .prover import SBin, SConst, SField, SNeg, SVar

    if isinstance(node, (SVar, SConst, SField)) or count_of(node) is not None:
        return True
    if isinstance(node, SNeg):
        return _adapt_affine(node.inner)
    if isinstance(node, SBin):
        return node.op in ("+", "-", "*", "/") and _adapt_affine(node.left) and _adapt_affine(node.right)
    return False


def _adapt_condition_allowed(node):
    from .prover import SBetween, SBool, SCmp

    if isinstance(node, SCmp):
        return node.op in ("==", "=", "<=", ">=") and _adapt_affine(node.left) and _adapt_affine(node.right)
    if isinstance(node, SBetween):
        return _adapt_affine(node.val) and _adapt_affine(node.lo) and _adapt_affine(node.hi)
    if isinstance(node, SBool) and node.op == "and":
        return all(_adapt_condition_allowed(part) for part in node.parts)
    return False


def _project_numeric(knobs, constraints):
    from fractions import Fraction
    from .solver import LinearConstraint, Objective, VarSpec, solve_lp_mip

    specs, rules, cost = [], [], {}
    for index, (slot, target_val, whole, low, high) in enumerate(knobs):
        plus = f"\0adapt:{index}:plus"
        minus = f"\0adapt:{index}:minus"
        specs.extend((
            VarSpec(slot, "int" if whole else "rat", lo=low, hi=high),
            VarSpec(plus, "rat", lo=Fraction(0)),
            VarSpec(minus, "rat", lo=Fraction(0)),
        ))
        rules.append(LinearConstraint({slot: Fraction(1), plus: Fraction(-1), minus: Fraction(1)}, "=", target_val))
        cost[plus] = cost[minus] = Fraction(1)
    rules.extend(constraints)
    result = solve_lp_mip(specs, rules, Objective("min", cost), max_bb_nodes=10000, max_pivots=50000)
    if result.status != "optimal":
        return None, result.status
    return {slot: result.assignment[slot] for slot, *_ in knobs}, "optimal"


def _adapt_value_for_type(value, whole):
    if whole and value.denominator == 1:
        return int(value)
    return value


def _compile_adapt_where(c, s, imagined):
    from fractions import Fraction
    from . import _find_syntax, _fixed_counts
    from .compiler import Binding, Expr, Scope, Sentence, base, fmt
    from .prover import SAssign, SConst, SFind, SMayFail, SSeq, SUnknown
    from .runtime import RecordValue

    explicit_type = None
    if s.eat_word("as"):
        type_start = s.peek().col
        s.expect_punct("(")
        explicit_type = c.bracket_type(s)
        type_end = s.prev_end(type_start)
        if not is_inert_value_type(c, explicit_type):
            s.fail_span(
                'Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave an imaginary world.',
                (type_start, type_end), teach="counterfactual",
            )
    target_type = explicit_type or imagined.type
    if not is_inert_value_type(c, target_type):
        s.fail_span(
            'Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave an imaginary world.',
            imagined.span, teach="counterfactual",
        )
    s.expect_word("and", teach="sentence_form")
    s.expect_word("let", teach="sentence_form")
    s.eat_word("the")
    out_toks = []
    while s.peek().kind == "WORD" and not s.at_word("be"):
        out_toks.append(s.next())
    if not out_toks:
        s.fail('After "and let" comes a name for the adapted result.', teach="let_form")
    c.check_new_name(s, out_toks, "a variable")
    out_name = " ".join(tok.low for tok in out_toks)
    c.name_is_new(s, out_name, out_toks[0], local=c.scope is not c.globals)
    s.expect_word("be", teach="sentence_form")
    s.expect_word("the", teach="sentence_form")
    s.expect_word("result", teach="sentence_form")
    s.expect_word("where", teach="sentence_form")
    c.needs_block(s, True)
    c.end(s)
    if not s.line.children:
        s.fail('List at least one real numeric constraint indented under "where:".', teach="sentence_form")

    plain_target = base(target_type)
    is_record = plain_target in c.kinds and c.kinds[plain_target].is_record
    knob_specs = []
    field_slots = {}
    field_types = {}
    all_fields = ()
    result_slot = c.slot(out_name, c.unit) if c.scope is c.globals else out_name
    if is_record:
        if base(imagined.type) != plain_target:
            s.fail_span(
                f'Cannot project {c.describe(imagined.type)} onto {c.describe(target_type)}.',
                imagined.span, teach="fit",
            )
        kind = c.kinds[plain_target]
        all_fields = tuple(kind.fields.items())
        for fname, ftype in all_fields:
            dom = _numeric_domain(c, ftype)
            if dom is None:
                if base(ftype) != "text":
                    s.fail_span(f'"{fname}" can\'t be checked by numeric constraints, so it would stay imagined.',
                                imagined.span, teach="evidence",
                                hint='Say how to make it real with "Adapt ... to reality using ...".')
                continue
            if dom[0] == "open_continuous":
                s.fail_span(f'"{fname}" uses open continuous bounds that cannot be projected exactly.',
                            imagined.span, teach="arith")
            fslot = f"\0adapt:{c.uid()}:{fname}"
            field_slots[fname] = fslot
            field_types[fname] = ftype
            knob_specs.append((fname, fslot, ftype, dom))
        if not knob_specs:
            s.fail_span('Adapt projection needs at least one numeric field on the record.',
                        imagined.span, teach="fit")
    else:
        dom = _numeric_domain(c, target_type)
        if dom is None:
            s.fail_span(
                f'Automatic adaptation needs an exact number, money, percent, time or numeric record, not {c.describe(target_type)}.',
                imagined.span, teach="fit",
            )
        if dom[0] == "open_continuous":
            s.fail_span('Automatic adaptation needs closed bounds for continuous numeric refinements.',
                        imagined.span, teach="arith")
        src_dom = _numeric_domain(c, imagined.type)
        if src_dom is None or src_dom[3] != dom[3]:
            s.fail_span(
                f'Cannot project {c.describe(imagined.type)} onto {c.describe(target_type)}.',
                imagined.span, teach="fit",
            )
        knob_specs.append((None, result_slot, target_type, dom))

    saved_scope = c.scope
    saved_line = c.line
    cond_scope = Scope(saved_scope)
    temp_binding = Binding(out_name, target_type, let=True, slot=result_slot)
    temp_binding.imagined = False
    cond_scope.names[out_name] = temp_binding
    conditions = []
    rewritten_syms = []
    raw_syms = []
    rule_lines = []
    knob_slot_set = {entry[1] for entry in knob_specs}
    try:
        c.scope = cond_scope
        for child in s.line.children:
            c.line = child
            if c.linting(child):
                c.lint.capital(child)
            cs = Sentence(child)
            c.needs_block(cs, False)
            with _fixed_counts.in_a_limit(c):
                cond = c.condition(cs)
            c.end(cs)
            _fixed_counts.refuse_moving(cs, cond, {result_slot}, "an adaptation needs a count that stays the same")
            if getattr(cond, "imagined", False):
                cs.fail_span("An adaptation constraint cannot depend on an imagined value.", cond.span, teach="evidence")
            if cond.sym is None:
                cs.fail_span("An adaptation constraint must be an exact condition.", cond.span, teach="arith")
            rewritten = _rewrite_adapt_sym(cond.sym, result_slot, field_slots, field_types)
            if not _adapt_condition_allowed(rewritten):
                cs.fail_span("Automatic adaptation needs closed linear numeric constraints.", cond.span, teach="arith")
            _find_syntax._check_nonlinear_sym(rewritten, knob_slot_set, cs, cond.span)
            conditions.append(cond)
            rewritten_syms.append(rewritten)
            raw_syms.append(cond.sym)
            rule_lines.append(child)
    finally:
        c.scope = saved_scope
        c.line = saved_line

    meta = Expr(target_type, lambda env: None)
    c.propagate_privacy(meta, imagined, *conditions)
    c.record_oracle_dep(imagined, *conditions)
    out_slot = c.bind_reply(
        s, out_name, out_toks, target_type, "the adapted result",
        integrity=meta.integrity, integrity_from=meta.integrity_from,
    )
    binding = c.scope.names[out_slot]
    binding.imagined = False
    binding.protected = meta.protected
    binding.protected_from = meta.protected_from
    binding.role_deps = meta.role_deps
    binding.global_deps = meta.global_deps
    binding.field_deps = meta.field_deps
    binding.call_deps = meta.call_deps
    binding.source_deps = meta.source_deps
    policy_syntax.mark_binding_from_pc(c, binding)
    policy_syntax.mark_binding_integrity_from_pc(c, binding)

    c.adaptations.append({
        "file": c.unit.file if c.unit else None,
        "line": s.line.number,
        "source": imagined.text,
        "projection": "numeric projection (" + "; ".join(rl.text.strip() for rl in rule_lines) + ")",
        "result": out_name,
    })

    imagined_fn = imagined.fn
    scalar_slots = {entry[1]: entry[1] for entry in knob_specs}
    line = s.line

    def step(env):
        source_val = imagined_fn(env)
        knobs = []
        for fname, slot, ftype, dom in knob_specs:
            whole, low, high, _, _ = dom
            raw = source_val.field(fname) if is_record else source_val
            if isinstance(raw, bool) or not isinstance(raw, (int, Fraction)):
                raise EnglishError("Automatic adaptation needs exact numeric values.", line,
                                   stage="run", recoverable=True, teach="fit")
            knobs.append((slot, Fraction(raw), whole, low, high))
        constraints = []
        for rewritten, rline in zip(rewritten_syms, rule_lines):
            label = f"line {rline.number}: {rline.text.strip()}"
            extracted = _find_syntax._extract_linear_constraints(rewritten, scalar_slots, env, label=label, c=c)
            if extracted is None:
                raise EnglishError("An adaptation constraint could not be evaluated as a linear rule.", rline,
                                   stage="run", recoverable=True, teach="arith")
            constraints.extend(extracted)
        assignment, status = _project_numeric(knobs, constraints)
        if assignment is None:
            raise EnglishError(
                f"No real value satisfies the adaptation constraints ({status}).",
                line, stage="run", recoverable=True, teach="missing_solution",
            )
        if is_record:
            new_fields = []
            knob_by_field = {fname: (slot, ftype, dom) for fname, slot, ftype, dom in knob_specs}
            for fname, ftype in all_fields:
                if fname in knob_by_field:
                    slot, _, dom = knob_by_field[fname]
                    val = _adapt_value_for_type(assignment[slot], dom[0])
                    ref = dom[4]
                    if ref is not None and ref.check is not None and not ref.check(val):
                        raise EnglishError(
                            f"{fmt(val, dom[3])} does not fit {c.describe(ftype)}: {ref.rule_text}.",
                            line, stage="run", recoverable=True, teach="rule_broken",
                        )
                    new_fields.append((fname, val))
                else:
                    new_fields.append((fname, source_val.field(fname)))
            adapted = RecordValue(plain_target, tuple(new_fields))
        else:
            _, slot, ftype, dom = knob_specs[0]
            adapted = _adapt_value_for_type(assignment[slot], dom[0])
            ref = dom[4]
            if ref is not None and ref.check is not None and not ref.check(adapted):
                raise EnglishError(
                    f"{fmt(adapted, dom[3])} does not fit {c.describe(ftype)}: {ref.rule_text}.",
                    line, stage="run", recoverable=True, teach="rule_broken",
                )
        check_env = Env(env)
        check_env.vars[result_slot] = adapted
        for cond, rline in zip(conditions, rule_lines):
            if not cond.fn(check_env):
                raise EnglishError(
                    f'The adapted value failed "{rline.text.strip()}".',
                    rline, stage="run", recoverable=True, teach="rule_broken",
                )
        env.vars[out_slot] = adapted

    if not is_record:
        _, _, _, dom = knob_specs[0]
        lo_sym = SConst(dom[1], dom[3]) if dom[1] is not None else None
        hi_sym = SConst(dom[2], dom[3]) if dom[2] is not None else None
        step.sym = SFind(
            vars=((out_slot, out_name, target_type, dom[0], lo_sym, hi_sym, "int" if dom[0] else "rat"),),
            constraints=tuple(raw_syms),
            none_body=(),
            has_none=False,
            line=line,
            certain=False,
        )
    else:
        step.sym = SSeq((
            SMayFail("adaptation constraints may have no real solution", line),
            SAssign("var", out_slot, None, SUnknown(target_type, "adapted real record"), line,
                    name=out_name, val_type=target_type, expr_text=out_name),
        ))
    return step


def stmt_adapt(c, s):
    """"Adapt" is the one way an imagined value crosses into reality."""
    if c.under_imagined:
        s.fail("Cannot adapt an imagined value under an imagined condition.", s.toks[0], teach="evidence")
    with c.flow.release("imagined"):
        return _adapt(c, s)


def _adapt(c, s):
    from .prover import SAssign

    if any(getattr(cb, "is_imagined", False) for cb in c.counterfactual_stack):
        s.fail("Cannot adapt an imagined value to reality inside an imaginary world.", s.toks[0],
               teach="counterfactual")
    s.next()
    imagined = c.expr(s)
    c.need(s, imagined)
    if not _marks.settled(imagined.marks).imagined:
        s.fail_span('"Adapt" needs an imagined value. Adapt an imagined plan to reality first.', imagined.span,
                    teach="evidence")
    s.expect_word("to", teach="sentence_form")
    s.expect_word("reality", teach="sentence_form")
    if not s.eat_word("using"):
        return _compile_adapt_where(c, s, imagined)
    projection = c.expr(s)
    c.need(s, projection)
    if not is_inert_value_type(c, projection.type):
        s.fail_span(
            'Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave an imaginary world.',
            projection.span, teach="counterfactual",
        )
    c.propagate_privacy(projection, imagined)
    mode, slot, name, result_type, _, _ = c._parse_result_clause(s, projection.type, '"Adapt"', src_expr=imagined)
    if mode != "let":
        s.fail('"Adapt" returns a fresh real value; use "and let <name> be the result".', s.peek(), teach="verb_roles")
    c.end(s)
    c.adaptations.append({
        "file": c.unit.file if c.unit else None,
        "line": s.line.number,
        "source": imagined.text,
        "projection": projection.text,
        "result": name,
    })
    binding = c.scope.names[slot]
    binding.imagined = False
    binding.protected = projection.protected
    binding.protected_from = projection.protected_from
    binding.integrity = projection.integrity
    binding.integrity_from = projection.integrity_from
    binding.role_deps = projection.role_deps
    binding.global_deps = projection.global_deps
    binding.field_deps = projection.field_deps
    binding.call_deps = projection.call_deps
    binding.source_deps = projection.source_deps
    pf = projection.fn

    def step(env):
        env.vars[slot] = pf(env)

    step.sym = SAssign("var", slot, None, projection.sym, s.line, val_type=result_type, expr_text=projection.text)
    return step


def _eval_branch_common_scope(c, outer_scope, branch_scopes):
    from .compiler import Binding, Scope, base, is_opt, opt
    if not branch_scopes:
        return outer_scope, ()
    common_names = set(branch_scopes[0].names.keys())
    for bsc in branch_scopes[1:]:
        common_names &= set(bsc.names.keys())
    common_names -= set(outer_scope.names.keys())
    eval_scope = Scope(outer_scope)
    common_defs = []
    for name in sorted(common_names):
        b0 = branch_scopes[0].names[name]
        if all(base(bsc.names[name].type) == base(b0.type) for bsc in branch_scopes[1:]):
            any_opt = any(is_opt(bsc.names[name].type) for bsc in branch_scopes)
            merged_type = opt(base(b0.type)) if any_opt else b0.type
            any_prot = any(bsc.names[name].protected for bsc in branch_scopes)
            any_op = any(bsc.names[name].integrity == "opinion" for bsc in branch_scopes)
            prot_from = fullest(bsc.names[name].protected_from for bsc in branch_scopes if bsc.names[name].protected)
            op_from = next((bsc.names[name].integrity_from for bsc in branch_scopes if bsc.names[name].integrity == "opinion"), None)
            merged = Binding(
                b0.name,
                merged_type,
                slot=b0.slot,
                integrity="opinion" if any_op else b0.integrity,
                integrity_from=op_from,
            )
            merged.protected = any_prot
            merged.protected_from = prot_from
            rdeps, gdeps, cdeps, fdeps, sdeps = set(), set(), set(), set(), set()
            for bsc in branch_scopes:
                bb = bsc.names[name]
                rdeps.update(bb.role_deps)
                gdeps.update(bb.global_deps)
                cdeps.update(bb.call_deps)
                fdeps.update(bb.field_deps)
                sdeps.update(bb.source_deps)
            merged.role_deps = frozenset(rdeps)
            merged.global_deps = frozenset(gdeps)
            merged.call_deps = frozenset(cdeps)
            merged.field_deps = frozenset(fdeps)
            merged.source_deps = frozenset(sdeps)
            eval_scope.names[name] = merged
            common_defs.append((name, b0.slot))
    return eval_scope, tuple(common_defs)


def consider_chain(c, lines, i):
    from .compiler import Scope
    from .prover import SConsider

    header_line = lines[i]
    c.line = header_line
    s = _sentence(header_line)
    s.next()
    s.next()
    s.next()
    c.needs_block(s, True)
    c.end(s)

    if i + 1 >= len(lines) or not is_carry_out_line(lines[i + 1], c):
        s.fail(
            '"Consider these possibilities:" must be followed by "Carry out the possibility with the smallest|largest ...".',
            s.toks[0],
            hint='Write "Carry out the possibility with the smallest <value>." at the same indent straight after it.',
            teach="sentence_form",
        )

    if not header_line.children:
        s.fail(
            '"Consider these possibilities:" needs at least one "Possibility "<name>":" inside it.',
            s.toks[0],
            teach="sentence_form",
        )

    cb = CounterfactualBlock("Consider these possibilities:", header_line, is_consider=True, outer_binding_ids=_visible_binding_ids(c.scope))
    c.counterfactual_blocks.append(cb)
    saved_present = c.present
    saved_loops = c.loops
    saved_ret = c.counterfactual_return
    branches = []
    branch_scopes = []
    seen_labels = {}
    est_mark = len(c.establish_checks)
    fset_mark = len(c.field_set_opinion_checks)
    branch_prot = None
    branch_op = None

    c.counterfactual_stack.append(cb)
    c.loops = []
    c.counterfactual_return = None
    try:
        for child in header_line.children:
            c.line = child
            if c.linting(child):
                c.lint.capital(child)
            cs = _sentence(child)
            if not is_possibility_line(child):
                cs.fail(
                    'Inside "Consider these possibilities:", every entry must start with \'Possibility "<name>":\'.',
                    cs.toks[0],
                    teach="sentence_form",
                )
            cs.next()
            ltok = cs.next()
            if ltok.kind != "STRING":
                cs.fail(
                    'Name each possibility in quotes, such as: Possibility "Plan A":',
                    ltok,
                    teach="sentence_form",
                )
            label = c.literal_text(cs, ltok, "A possibility's name")
            if not label.strip():
                cs.fail("Give this possibility a non-empty name in quotes.", ltok, teach="sentence_form")
            key = label.casefold()
            if key in seen_labels:
                cs.fail(
                    f'Two possibilities in "Consider these possibilities:" are both called "{label}". Give each one its own name.',
                    ltok,
                    teach="ambiguous_name",
                )
            seen_labels[key] = child
            c.needs_block(cs, True)
            c.end(cs)
            c.present = saved_present
            bscope = Scope(c.scope)
            c.trying += 1
            c.try_saw_protected_stack.append(None)
            c.try_saw_opinion_stack.append(None)
            try:
                with marks_put_back(c.scope):
                    bsteps = c.block(child.children, bscope)
            finally:
                c.trying -= 1
                bp = c.try_saw_protected_stack.pop()
                bo = c.try_saw_opinion_stack.pop()
            if bp is not None and branch_prot is None:
                branch_prot = bp
            if bo is not None and branch_op is None:
                branch_op = bo
            branches.append((label, bsteps, bscope))
            branch_scopes.append(bscope)
    finally:
        c.counterfactual_stack.pop()
        c.loops = saved_loops
        c.counterfactual_return = saved_ret
        c.present = saved_present

    carry_line = lines[i + 1]
    c.line = carry_line
    if c.linting(carry_line):
        c.lint.capital(carry_line)
    ks = _sentence(carry_line)
    ks.i = 4
    ks.expect_word("with", hint='Write "Carry out the possibility with the smallest|largest <value>.".', teach="sentence_form")
    ks.expect_word("the", teach="sentence_form")
    dir_tok = ks.next()
    if not dir_tok.is_word("smallest", "largest"):
        ks.fail(
            'Write "smallest" or "largest" after "Carry out the possibility with the".',
            dir_tok,
            teach="sentence_form",
        )
    is_smallest = dir_tok.is_word("smallest")
    c.needs_block(ks, False)

    eval_scope, common_defs = _eval_branch_common_scope(c, c.scope, branch_scopes)
    saved_scope = c.scope
    c.scope = eval_scope
    try:
        score_expr = c.expr(ks)
        c.need(ks, score_expr)
        if not is_orderable_score_type(c, score_expr.type):
            ks.fail_span(
                f'"Carry out the possibility with the {dir_tok.low}" needs a number, money, percent, time or date, not {c.describe(score_expr.type)}.',
                score_expr.span,
                teach="fit",
            )
        provided_cond = None
        if ks.eat_punct(","):
            ks.expect_word("provided", hint='Write ", provided <condition>.".', teach="sentence_form")
            provided_cond = c.condition(ks)
        c.end(ks)
    finally:
        c.scope = saved_scope

    sel_prot = c.is_value_protected(score_expr) or score_expr.protected
    sel_prot_src = score_expr.protected_from or score_expr.text if sel_prot else None
    if not sel_prot and provided_cond is not None and getattr(provided_cond, "protected", False):
        sel_prot = True
        sel_prot_src = getattr(provided_cond, "protected_from", None) or "the provided condition"
    if not sel_prot and branch_prot is not None:
        sel_prot = True
        sel_prot_src = f"{branch_prot[0]} on line {branch_prot[1]}"

    sel_op = score_expr.integrity == "opinion"
    sel_op_src = score_expr.integrity_from or score_expr.text if sel_op else None
    if not sel_op and provided_cond is not None and getattr(provided_cond, "integrity", None) == "opinion":
        sel_op = True
        sel_op_src = getattr(provided_cond, "integrity_from", None) or "the provided condition"
    if not sel_op and branch_op is not None:
        sel_op = True
        sel_op_src = f"{branch_op[0]} (line {branch_op[1]})"

    outer_by_slot = _visible_bindings_by_slot(c.scope)
    mutated_outer_slots = set()
    for _, bsteps, _ in branches:
        b_syms_tmp = tuple(getattr(st, "sym", None) for st in bsteps)
        mutated_outer_slots.update(_collect_written_var_slots(b_syms_tmp) & set(outer_by_slot.keys()))
    mutated_outer_bindings = [outer_by_slot[sl] for sl in mutated_outer_slots]
    mutated_nonprivate_outer = any(not b.protected for b in mutated_outer_bindings)

    sel_roles = set(score_expr.role_deps)
    sel_globals = set(score_expr.global_deps)
    sel_calls = set(score_expr.call_deps)
    sel_fields = set(getattr(score_expr, "field_deps", ()))
    if provided_cond is not None:
        sel_roles.update(getattr(provided_cond, "role_deps", ()))
        sel_globals.update(getattr(provided_cond, "global_deps", ()))
        sel_calls.update(getattr(provided_cond, "call_deps", ()))
        sel_fields.update(getattr(provided_cond, "field_deps", ()))
    sel_roles_fs = frozenset(sel_roles)
    sel_globals_fs = frozenset(sel_globals)
    sel_calls_fs = frozenset(sel_calls)
    sel_fields_fs = frozenset(sel_fields)

    branch_has_visible = (
        cb.has_say
        or cb.has_any_sink
        or cb.has_nonprivate_change
        or mutated_nonprivate_outer
        or bool(cb.called_procs)
        or any(getattr(st, "changes", False) for _, bsteps, _ in branches for st in bsteps)
    )
    if sel_prot and branch_has_visible:
        ks.fail(
            f'Choosing a possibility using private information ({sel_prot_src}) cannot carry out visible output or non-private changes.',
            dir_tok,
            teach="privacy",
        )
    for mb in mutated_outer_bindings:
        if sel_prot:
            mb.protected = True
            mb.protected_from = fullest((mb.protected_from, sel_prot_src))
        if sel_roles_fs:
            mb.role_deps = mb.role_deps | sel_roles_fs
        if sel_globals_fs:
            mb.global_deps = mb.global_deps | sel_globals_fs
        if sel_calls_fs:
            mb.call_deps = mb.call_deps | sel_calls_fs
        if sel_fields_fs:
            mb.field_deps = mb.field_deps | sel_fields_fs
    if branch_has_visible:
        if c.verb is not None and sel_roles_fs:
            for rname in sel_roles_fs:
                c.verb.disclosed_roles.add(rname)
                c.verb.disclosed_role_info.setdefault(rname, ('choosing a possibility in "Consider these possibilities:"', carry_line))
        if sel_globals_fs or sel_calls_fs:
            c.privacy_global_sinks.append((
                "sink", carry_line, score_expr.span, 'choosing a possibility in "Consider these possibilities:"',
                sel_globals_fs, sel_calls_fs,
            ))

    if sel_op:
        for mb in mutated_outer_bindings:
            mb.integrity = "opinion"
            mb.integrity_from = mb.integrity_from or sel_op_src
            if mb.slot in c.globals.names:
                policy_syntax.record_opinion_write(c, "global", mb.slot, sel_op_src, carry_line.number)
        for proc, _, cln in cb.called_procs:
            c.pc_opinion_calls.append((proc, sel_op_src, carry_line.number, cln or carry_line, dir_tok))
        for est in c.establish_checks[est_mark:]:
            est_target = est[1]
            est_line = est[8]
            raise EnglishError(
                f'Establishing {est_target} inside "Consider these possibilities:" depends on an unconfirmed opinion ({sel_op_src}).',
                est_line,
                est_line.indent if est_line is not None else 0,
                max(1, len(est_line.text.strip())) if est_line is not None else 1,
                hint='Confirm the opinion with an actor before establishing verified evidence.',
                teach="evidence",
            )
        for fset in c.field_set_opinion_checks[fset_mark:]:
            fkey = fset[0]
            f_line = fset[9] if len(fset) > 9 else carry_line
            policy_syntax.record_opinion_write(c, "field", fkey, sel_op_src, f_line.number if f_line is not None else carry_line.number)
    elif sel_globals_fs or sel_fields_fs or sel_roles_fs or sel_calls_fs:
        for idx_e in range(est_mark, len(c.establish_checks)):
            ow, tdesc, ivt, evtxt, gd, fd, rd, cd, ln, sp = c.establish_checks[idx_e]
            c.establish_checks[idx_e] = (
                ow, tdesc, ivt, evtxt,
                gd | sel_globals_fs, fd | sel_fields_fs, rd | sel_roles_fs, cd | sel_calls_fs,
                ln, sp,
            )
            if ow is not None and sel_roles_fs:
                for rn in sel_roles_fs:
                    ow.opinion_roles.add(rn)
                    ow.opinion_role_info.setdefault(rn, (tdesc, ln))
        for idx_f in range(fset_mark, len(c.field_set_opinion_checks)):
            entry = c.field_set_opinion_checks[idx_f]
            fkey, tdesc, evtxt, dop, dsrc, gd, fd, rd, cd, ln, sp = entry[:11]
            c.field_set_opinion_checks[idx_f] = (
                fkey, tdesc, evtxt, dop, dsrc,
                gd | sel_globals_fs, fd | sel_fields_fs, rd | sel_roles_fs, cd | sel_calls_fs,
                ln, sp,
            ) + entry[11:]

    k = i + 2
    none_steps = None
    if k < len(lines) and is_if_none_fits_line(lines[k]):
        none_line = lines[k]
        c.line = none_line
        if c.linting(none_line):
            c.lint.capital(none_line)
        ns = _sentence(none_line)
        ns.i = 3
        c.needs_block(ns, True)
        c.end(ns)
        c.present = saved_present
        pushed_pdeps = bool(sel_globals_fs or sel_roles_fs or sel_calls_fs)
        pushed_ideps = bool(sel_globals_fs or sel_roles_fs or sel_calls_fs or sel_fields_fs)
        if sel_prot:
            policy_syntax.push_pc_protected(c, sel_prot_src, carry_line.number)
        if pushed_pdeps:
            c.pc_dep_stack.append((sel_globals_fs, sel_roles_fs, sel_calls_fs))
        if sel_op:
            policy_syntax.push_pc_integrity(c, "opinion", sel_op_src, carry_line.number)
        if pushed_ideps:
            c.pc_integrity_deps_stack.append((sel_globals_fs, sel_roles_fs, sel_calls_fs, sel_fields_fs))
        try:
            none_steps = c.block(none_line.children)
        finally:
            if pushed_ideps:
                c.pc_integrity_deps_stack.pop()
            if sel_op:
                policy_syntax.pop_pc_integrity(c)
            if pushed_pdeps:
                c.pc_dep_stack.pop()
            if sel_prot:
                policy_syntax.pop_pc_protected(c)
        k += 1

    c.present = saved_present
    run_block = c.run_block
    score_fn = score_expr.fn
    prov_fn = provided_cond.fn if provided_cond is not None else None
    compiled_branches = []
    for label, bsteps, bscope in branches:
        slot_remap = tuple(
            (bscope.names[name].slot, target_slot)
            for name, target_slot in common_defs
            if bscope.names[name].slot != target_slot
        )
        compiled_branches.append((label, bsteps, slot_remap))

    def step(env):
        world = env.world
        restore_initial = world.imagined(env)
        initial_things = tuple(thing for things in world.things.values() for thing in things)
        saved_answers = world.answers.copy()
        saved_traces = list(world.tool_traces)
        saved_handlers = {hk: list(hv) for hk, hv in world.handler_stacks.items()}
        saved_actors = list(world.actor_stack)
        saved_tainted = world.model_tainted
        saved_examples = world.examples
        saved_testing = list(world.testing) if world.testing is not None else None
        saved_out = world.out
        saved_err = world.err
        best = None
        any_tainted = saved_tainted
        try:
            for idx, (label, bsteps, slot_remap) in enumerate(compiled_branches):
                if idx > 0:
                    restore_initial()
                    world.answers = saved_answers.copy()
                    world.tool_traces = list(saved_traces)
                    world.handler_stacks = {hk: list(hv) for hk, hv in saved_handlers.items()}
                    world.actor_stack = list(saved_actors)
                    world.model_tainted = any_tainted
                    world.examples = saved_examples
                    if saved_testing is not None:
                        world.testing = list(saved_testing)
                out_buf = []
                err_buf = []
                world.out = out_buf.append
                world.err = err_buf.append
                branch_env = Env(env)
                try:
                    for bstep in bsteps:
                        bstep(branch_env)
                    for src_slot, dst_slot in slot_remap:
                        if src_slot in branch_env.vars:
                            branch_env.vars[dst_slot] = branch_env.vars[src_slot]
                    if prov_fn is not None and not prov_fn(branch_env):
                        any_tainted = any_tainted or world.model_tainted
                        continue
                    score_val = score_fn(branch_env)
                    if score_val is None:
                        any_tainted = any_tainted or world.model_tainted
                        continue
                except EnglishError as err:
                    any_tainted = any_tainted or world.model_tainted
                    if not err.recoverable:
                        world.out = saved_out
                        world.err = saved_err
                        restore_initial()
                        world.answers = saved_answers
                        world.tool_traces = saved_traces
                        world.handler_stacks = saved_handlers
                        world.actor_stack = saved_actors
                        world.model_tainted = any_tainted
                        world.examples = saved_examples
                        if saved_testing is not None:
                            world.testing = list(saved_testing)
                        raise
                    continue
                except BaseException:
                    world.out = saved_out
                    world.err = saved_err
                    restore_initial()
                    world.answers = saved_answers
                    world.tool_traces = saved_traces
                    world.handler_stacks = saved_handlers
                    world.actor_stack = saved_actors
                    world.model_tainted = any_tainted or world.model_tainted
                    world.examples = saved_examples
                    if saved_testing is not None:
                        world.testing = list(saved_testing)
                    raise
                any_tainted = any_tainted or world.model_tainted
                if best is None or (is_smallest and score_val < best[0]) or (not is_smallest and score_val > best[0]):
                    apply_winner = world.imagined(env, extra_things=initial_things)
                    best = (
                        score_val,
                        idx,
                        apply_winner,
                        world.answers.copy(),
                        list(out_buf),
                        list(err_buf),
                        list(world.tool_traces),
                        {hk: list(hv) for hk, hv in world.handler_stacks.items()},
                        list(world.actor_stack),
                        world.examples,
                        list(world.testing) if world.testing is not None else None,
                    )
        finally:
            world.out = saved_out
            world.err = saved_err

        if best is not None:
            best[2]()
            world.answers = best[3]
            world.tool_traces = best[6]
            world.handler_stacks = best[7]
            world.actor_stack = best[8]
            world.model_tainted = any_tainted
            world.examples = best[9]
            if best[10] is not None:
                world.testing = best[10]
            for msg in best[4]:
                world.out(msg)
            for msg in best[5]:
                world.err(msg)
            return

        restore_initial()
        world.answers = saved_answers
        world.tool_traces = saved_traces
        world.handler_stacks = saved_handlers
        world.actor_stack = saved_actors
        world.model_tainted = any_tainted
        world.examples = saved_examples
        if saved_testing is not None:
            world.testing = list(saved_testing)
        if none_steps is not None:
            run_block(none_steps, env)
            return
        raise EnglishError(
            'No possibility in "Consider these possibilities:" satisfied the requirement.',
            carry_line,
            stage="run",
            recoverable=True,
            teach="missing_solution",
        )

    sym_branches = []
    for _, bsteps, bscope in branches:
        b_syms = tuple(getattr(st, "sym", None) for st in bsteps)
        slot_remap = {
            bscope.names[name].slot: target_slot
            for name, target_slot in common_defs
            if bscope.names[name].slot != target_slot
        }
        if slot_remap:
            from .prover import rename_sym_roles
            b_syms = tuple(rename_sym_roles(st, slot_remap) for st in b_syms)
        sym_branches.append(b_syms)
    none_syms = tuple(getattr(st, "sym", None) for st in none_steps) if none_steps is not None else ()
    step.sym = SConsider(
        tuple(sym_branches),
        score_expr.sym,
        provided_cond.sym if provided_cond is not None else None,
        none_syms,
        none_steps is not None,
        carry_line,
    )
    step.changes = True
    return k, step


def _iter_provider_impls(pv):
    for p in getattr(pv, "verbs", {}).values():
        for sh in getattr(p, "shapes", (p,)):
            yield sh
    for w in getattr(pv, "workouts", {}).values():
        yield w


def _forbidden_directly(shape):
    """What this verb does that imagining may not, leaving out what was assumed of a verb that is now known."""
    found = getattr(shape, "direct_counterfactual_forbidden", ())
    if not getattr(shape, "all_performs_known", False):
        return list(found)
    performs = {id(perform.line) for perform in shape.unknown_performs}
    return [(category, line) for category, line in found
            if id(line) not in performs or category not in ("perform", "web", "files", "wait")]


def check_counterfactual_blocks(c, linting=False):
    from . import _undo_syntax as undo_syntax

    errors = []
    nonlocal_ids = {id(e) for e in c.nonlocal_reactions}
    rx_map = getattr(c, "_rx_transitive", {})
    passed = c.passed_verbs
    passed.settle(c)
    calls_of = {id(cb): [(passed.version(proc, line), active, line) for proc, active, line in cb.called_procs]
                for cb in c.counterfactual_blocks}

    all_workouts = [w for _, w in c.workouts.every()]
    all_shapes = []
    seen_shapes = set()
    for _, proc in c.procs.every():
        for sh in getattr(proc, "shapes", (proc,)):
            if id(sh) not in seen_shapes:
                seen_shapes.add(id(sh))
                all_shapes.append(sh)
    all_shapes.extend(passed.versions())
    all_shapes.extend(undo_syntax.compensation_procs(c))
    for pv in c.providers.values():
        for impl in _iter_provider_impls(pv):
            if hasattr(impl, "verb"):
                if id(impl) not in seen_shapes:
                    seen_shapes.add(id(impl))
                    all_shapes.append(impl)
            elif impl not in all_workouts:
                all_workouts.append(impl)

    workout_forbidden = {}
    for w in all_workouts:
        forb = list(getattr(w, "direct_counterfactual_forbidden", ()))
        lib = getattr(getattr(w, "unit", None), "name", None) if getattr(getattr(w, "unit", None), "kind", None) == "library" else None
        if lib is not None and lib not in SAFE_COUNTERFACTUAL_LIBRARIES:
            forb.append((f"library:{lib}", w.line))
        for cat, ln in getattr(w, "direct_effects", {}).items():
            if cat in ("web", "files"):
                forb.append((cat, ln))
        forb.extend(_asked_directly(w))
        workout_forbidden[id(w)] = forb

    changed = True
    while changed:
        changed = False
        for w in all_workouts:
            cur = workout_forbidden[id(w)]
            have = {(cat, id(ln)) for cat, ln in cur}
            for cw, _ in getattr(w, "called_workouts", ()):
                for cat, ln in workout_forbidden.get(id(cw), ()):
                    if (cat, id(ln)) not in have:
                        have.add((cat, id(ln)))
                        cur.append((cat, ln))
                        changed = True

    proc_forbidden = {}
    for sh in all_shapes:
        forb = _forbidden_directly(sh)
        lib = getattr(getattr(sh, "unit", None), "name", None) if getattr(getattr(sh, "unit", None), "kind", None) == "library" else None
        if lib is not None and lib not in SAFE_COUNTERFACTUAL_LIBRARIES:
            forb.append((f"library:{lib}", sh.line))
        for cat, ln in getattr(sh, "direct_effects", {}).items():
            if cat in ("web", "files"):
                forb.append((cat, ln))
        forb.extend(_asked_directly(sh))
        if getattr(sh, "direct_asks_user", None) is not None:
            forb.append(("ask_user", sh.direct_asks_user))
        if getattr(sh, "direct_waits", None) is not None:
            forb.append(("wait", sh.direct_waits))
        if getattr(sh, "direct_ends", None) is not None:
            forb.append(("end", sh.direct_ends))
        for cw, _ in getattr(sh, "called_workouts", ()):
            forb.extend(workout_forbidden.get(id(cw), ()))
        proc_forbidden[id(sh)] = forb

    call_adj = {}
    for caller, callee, _, cln in passed.settle(c):
        call_adj.setdefault(id(caller), []).append((callee, cln))

    changed = True
    while changed:
        changed = False
        for sh in all_shapes:
            cur = proc_forbidden[id(sh)]
            have = {(cat, id(ln)) for cat, ln in cur}
            for callee, _ in call_adj.get(id(sh), ()):
                for cat, ln in proc_forbidden.get(id(callee), ()):
                    if (cat, id(ln)) not in have:
                        have.add((cat, id(ln)))
                        cur.append((cat, ln))
                        changed = True

    def _collect_changes(eff, kinds):
        touched = False
        if eff is None:
            return False
        for k, _, _ in getattr(eff, "changes", ()):
            if k[0] in ("field", "mark", "things"):
                kinds.add(k[1])
            elif k[0] in ("var", "file", "library"):
                touched = True
        return touched

    def _report_forb(cb, err_line, oln):
        target_ln = oln or err_line or cb.line
        errors.append(EnglishError(
            counterfactual_error_message(cb.kind_label, target_ln.number),
            err_line or cb.line,
            (err_line or cb.line).indent,
            max(1, len((err_line or cb.line).text.strip())),
            teach="counterfactual",
        ))

    def _check_eff_block(cb, eff, active):
        rforb = [*getattr(eff, "direct_counterfactual_forbidden", ()), *_asked_directly(eff)]
        entry = rx_map.get(id(eff))
        if entry is not None:
            r_cats, r_waits, r_ends, _, _ = entry
            for cat, (oln, _) in r_cats.items():
                if cat in ("web", "files"):
                    rforb.append((cat, oln))
            if r_waits is not None:
                rforb.append(("wait", r_waits[0]))
            if r_ends is not None:
                rforb.append(("end", r_ends[0]))
        if getattr(eff, "direct_asks_user", None) is not None:
            rforb.append(("ask_user", eff.direct_asks_user))
        for callee in passed.called_by(eff):
            rforb.extend(proc_forbidden.get(id(callee), ()))
        for cw, _ in getattr(eff, "called_workouts", ()):
            rforb.extend(workout_forbidden.get(id(cw), ()))
        for cat, oln in rforb:
            if _allowed(cb, cat, active):
                continue
            _report_forb(cb, cb.line, oln or getattr(eff, "line", None))
            return True
        return False

    for cb in c.counterfactual_blocks:
        for _, oln in cb.direct_forbidden:
            _report_forb(cb, oln or cb.line, oln or cb.line)
        kinds = set(cb.mutated_kinds)
        touches_global = cb.touches_global
        provider_queue = list(cb.mocked_providers)
        visited_procs = set()
        visited_workouts = set()

        def _enqueue_callable_providers(obj, fallback_line):
            for pv in getattr(obj, "used_providers", ()):
                provider_queue.append((pv, frozenset(), fallback_line))
            for pv, pv_ab, pln in getattr(obj, "direct_counterfactual_providers", ()):
                provider_queue.append((pv, pv_ab, pln or fallback_line))

        def _check_reads(used, name, cln):
            read = getattr(used, "direct_reads_beyond_calendar", None)
            if cb.kind_label == LOOK_AHEAD and read is not None:
                errors.append(EnglishError(
                    f'Inside "Look ahead:", nothing is read from outside the program, and {name} does that on line {read.number}.',
                    cln, cln.indent, max(1, len(cln.text.strip())), teach="counterfactual",
                    hint='Read it before "Look ahead:", and use what was read inside.'))

        undo_queue = list(cb.undoes)

        def _walk_proc_transitive(sh, cln):
            if id(sh) in visited_procs:
                return
            visited_procs.add(id(sh))
            undo_queue.extend((name, frozenset(), cln) for name in getattr(sh, "direct_undoes", ()))
            _check_reads(sh, f'"{sh.verb}"', cln)
            _enqueue_callable_providers(sh, cln)
            for callee, sub_ln in call_adj.get(id(sh), ()):
                _walk_proc_transitive(callee, sub_ln or cln)
            for cw, sub_ln in getattr(sh, "called_workouts", ()):
                _walk_workout_transitive(cw, sub_ln or cln)

        def _walk_workout_transitive(w, cln):
            if id(w) in visited_workouts:
                return
            visited_workouts.add(id(w))
            _check_reads(w, f'"the {w.name}"', cln)
            _enqueue_callable_providers(w, cln)
            for cw, sub_ln in getattr(w, "called_workouts", ()):
                _walk_workout_transitive(cw, sub_ln or cln)

        for proc, active, cln in calls_of[id(cb)]:
            for cat, oln in proc_forbidden.get(id(proc), ()):
                if _allowed(cb, cat, active):
                    continue
                _report_forb(cb, cln or cb.line, oln)
                break
            _walk_proc_transitive(proc, cln or cb.line)
            for used in (proc, *passed.performed_under(proc)):
                if _collect_changes(getattr(used, "effects", None), kinds):
                    touches_global = True
        for cw, active, cln in cb.called_workouts:
            for cat, oln in workout_forbidden.get(id(cw), ()):
                if _allowed(cb, cat, active):
                    continue
                _report_forb(cb, cln or cb.line, oln)
                break
            _walk_workout_transitive(cw, cln or cb.line)
        checked_providers = set()
        triggered_rx = set()
        rx_changed = True
        def _check_and_walk_eff(eff):
            _check_eff_block(cb, eff, frozenset())
            _check_reads(eff, "a reaction it can set off", getattr(eff, "line", None) or cb.line)
            _enqueue_callable_providers(eff, getattr(eff, "line", None) or cb.line)
            for callee, cln in getattr(eff, "called_procs", ()):
                _walk_proc_transitive(passed.version(callee, cln), cln or cb.line)
            for cw, cln in getattr(eff, "called_workouts", ()):
                _walk_workout_transitive(cw, cln or cb.line)

        while rx_changed:
            rx_changed = False
            while undo_queue:
                name, undo_ab, cln = undo_queue.pop()
                for comp in undo_syntax.compensations_of(c, name):
                    for cat, oln in proc_forbidden.get(id(comp), ()):
                        if cat in ("web", "library:web") and "web" in undo_ab:
                            continue
                        errors.append(EnglishError(
                            f'Inside "{cb.kind_label}", this "Undo" would run a compensation that reaches outside the '
                            f'program: line {oln.number}, {oln.text.strip()}', cln, cln.indent,
                            max(1, len(cln.text.strip())), teach="counterfactual",
                            hint="Undo the step outside the block."))
                        break
                    if id(comp) not in visited_procs:
                        rx_changed = True
                        _walk_proc_transitive(comp, cln)
                        if _collect_changes(getattr(comp, "effects", None), kinds):
                            touches_global = True
            while provider_queue:
                pv, pv_ab, cln = provider_queue.pop()
                if id(pv) in checked_providers:
                    continue
                checked_providers.add(id(pv))
                rx_changed = True
                for impl in _iter_provider_impls(pv):
                    forb_list = proc_forbidden.get(id(impl), ()) if hasattr(impl, "verb") else workout_forbidden.get(id(impl), ())
                    for cat, oln in forb_list:
                        if _allowed(cb, cat, pv_ab):
                            continue
                        _report_forb(cb, cln or cb.line, oln)
                        break
                    if hasattr(impl, "verb"):
                        _walk_proc_transitive(impl, cln or cb.line)
                    else:
                        _walk_workout_transitive(impl, cln or cb.line)
                    if _collect_changes(getattr(impl, "effects", None), kinds):
                        touches_global = True
            for reacting, eff in c.reaction_effects:
                if id(eff) in triggered_rx or eff.answers_outside:
                    continue
                triggers = (touches_global and id(eff) in nonlocal_ids) or any(
                    reacting == k or c.is_subkind(k, reacting) or c.is_subkind(reacting, k)
                    for k in kinds
                )
                if not triggers:
                    continue
                triggered_rx.add(id(eff))
                rx_changed = True
                _check_and_walk_eff(eff)
                if _collect_changes(eff, kinds):
                    touches_global = True

    if errors:
        if linting and c.lint is not None:
            for err in errors:
                c.lint.add(err, "error")
        else:
            raise errors[0]
