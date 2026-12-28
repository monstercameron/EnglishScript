from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as _Date
from fractions import Fraction

from .lexer import EnglishError
from . import _marks, _outcomes
from ._marks import ByKind
from ._allowance import cannot_be_undone, record_charge
from ._order import ProgramOrder
from ._reasons import ByType
from .runtime import ProviderValue, TaggedValue, Thing, alive, fmt, parse_date


@dataclass
class LifecycleSpec:
    choice_set: str
    initial: str = None
    initial_line: object = None
    edges: dict = field(default_factory=dict)
    edge_lines: dict = field(default_factory=dict)
    kind_shorthand: str = None
    prop_name: str = None
    terminal: frozenset = frozenset()


@dataclass
class AuthorityRule:
    kind: str
    verb_key: str
    actor_kind: str = None
    actor_kinds: tuple = ()
    actor_name: str = None
    cond_fn: object = None
    cond_sym: object = None
    cond_text: str = ""
    has_private_dep: bool = False
    global_deps: frozenset = frozenset()
    call_deps: frozenset = frozenset()
    role_deps: frozenset = frozenset()
    effects: object = None
    line: object = None
    text: str = ""
    is_constitution: bool = False
    roles_read: tuple = ()
    usage: str = ""


@dataclass
class AssumptionDef:
    name: str
    line: object
    prose: str = None
    cond_fn: object = None
    cond_sym: object = None
    cond_text: str = ""
    has_private_dep: bool = False
    global_deps: frozenset = frozenset()
    call_deps: frozenset = frozenset()
    role_deps: frozenset = frozenset()
    effects: object = None
    deps: frozenset = frozenset()


def init_policy_state(c):
    c.pc_protected_stack = []
    c.pc_exit_protected = None
    c.pc_source_deps_stack = []
    c.pc_dep_stack = []
    c.pc_exit_deps = (frozenset(), frozenset(), frozenset())
    c.try_saw_protected_stack = []
    c.pc_protected_calls = []
    c.pc_protected_priv_mutations = []
    c.needed_ability_calls = []
    c.declassifications = []
    c.depends_only_rules = []
    c.lifecycles = {}
    c.kind_lifecycles = {}
    c.lifecycle_transitions = []
    c.lifecycle_narrow = {}
    c.handled_abilities = set()
    c.handled_providers = {}
    c.authority_rules = {}
    c.authority_checks = []
    c.in_actor_scope = 0
    c.assumptions = {}
    c.assumption_order = []
    c.active_assumptions = frozenset()
    c.rule_metadata = {}
    c.adaptations = []
    c.m9_assumptions = []
    c.empirical_notes = []
    c.pending_authority_rules = []
    c.pc_integrity_stack = []
    c.pc_exit_integrity = None
    c.pc_integrity_deps_stack = []
    c.pc_exit_integrity_deps = (frozenset(), frozenset(), frozenset(), frozenset())
    c.outcomes = {}
    c.handled_outcomes = []
    c.body_starts = 0, 0, 0
    c.tried_changes = []
    c.undone_calls = []
    c.try_saw_opinion_stack = []
    c.opinion_globals = {}
    c.opinion_fields = ByKind(lambda asked, stored: c.is_subkind(asked, stored) or c.is_subkind(stored, asked))
    c.self_reported_fields = c.opinion_fields.copy()
    c.no_opinion_establish_rules = ByKind(c.is_subkind)
    c.establish_checks = []
    c.unverified_establish_sources = {}
    c.field_write_deps = []
    c.field_set_opinion_checks = []
    c.opinion_actor_checks = []
    c.integrity_call_sites = []
    c.contract_integrity_checks = []
    c.in_verified_provider = False
    c.pc_opinion_calls = []
    c.pc_self_reported_calls = []
    c.contract_call_sites = []
    c.contract_workout_call_sites = []
    c.perform_call_sites = []
    c.try_opinion_calls = []
    c.try_called_procs_stack = []
    c.reaction_integrity_records = []
    c.opinion_mutated_kinds = {}
    c.chapter_verified_verbs = []
    c.global_write_role_deps = []
    c.field_write_role_deps = []


def current_pc_protected(c):
    if c.pc_protected_stack:
        return True, c.pc_protected_stack[-1][0], c.pc_protected_stack[-1][1]
    if c.pc_exit_protected is not None:
        return True, c.pc_exit_protected[0], c.pc_exit_protected[1]
    return False, None, None


def push_pc_protected(c, source_desc, line_num):
    c.pc_protected_stack.append((source_desc, line_num))


def pop_pc_protected(c):
    if c.pc_protected_stack:
        c.pc_protected_stack.pop()


def current_pc_source_deps(c):
    if not c.pc_source_deps_stack:
        return frozenset()
    out = set()
    for deps in c.pc_source_deps_stack:
        out.update(deps)
    return frozenset(out)


def current_pc_deps(c):
    eg, er, ec = getattr(c, "pc_exit_deps", (frozenset(), frozenset(), frozenset()))
    eg = eg | c.timing.deps
    if not c.pc_dep_stack:
        return eg, er, ec
    g, r, k = set(eg), set(er), set(ec)
    for gd, rd, cd in c.pc_dep_stack:
        g.update(gd)
        r.update(rd)
        k.update(cd)
    return frozenset(g), frozenset(r), frozenset(k)


def mark_try_protected(c, src, ln):
    if c.try_saw_protected_stack:
        c.try_saw_protected_stack[-1] = (src, ln)


def _indef_article(word):
    low = (word or "").strip().lower()
    if low and low[0] in "aeiou":
        return f"an {word}"
    return f"a {word}"


def _attach_condition_dependencies(effects, private, globals_, calls, roles):
    effects.has_private_dep = bool(private)
    effects.global_deps = frozenset(globals_)
    effects.call_deps = frozenset(calls)
    effects.role_deps = frozenset(roles)


RELEASE_HINT = ('If this one yes-or-no may be known, release it and check what was released: "Let allowed be whether '
                '...", then "Release allowed as public because \\"<reason>\\".", then "If allowed is yes:".')


def sent_to(sink_name):
    """What a sentence that tells others something does: some sinks are named by what is done, as "crossing to the bank"."""
    return sink_name if sink_name.startswith(("crossing to ", "performing ")) else f"sending to {sink_name}"


def check_pc_sink(c, s, sink_name, span=None):
    from . import _private_flow as private_flow
    private_flow.note_step(c, "send", sink_name)
    active, src, ln = current_pc_protected(c)
    if active:
        where = f" on line {ln}" if ln else ""
        failing = getattr(s.line, "fails_as", None)
        msg = (
            f"{failing}, and here whether it does depends on the private check ({src}){where}, "
            "which would reveal private information." if failing else
            f"{sent_to(sink_name)[0].upper()}{sent_to(sink_name)[1:]} runs only when the private check ({src}){where} holds, "
            "which would reveal private information."
        )
        if span is not None:
            s.fail_span(msg, span, hint=RELEASE_HINT, teach="privacy")
        s.fail(msg, s.toks[0], hint=RELEASE_HINT, teach="privacy")
    pc_g, pc_r, pc_c = current_pc_deps(c)
    pc_g = pc_g | c.timing.sending
    if pc_r:
        owner = c.workout or c.verb
        if owner is not None:
            for rname in pc_r:
                owner.disclosed_roles.add(rname)
                owner.disclosed_role_info.setdefault(rname, (sink_name, s.line))
    if pc_g or pc_c:
        err_span = span if span is not None else (s.toks[0].col, s.toks[-1].end)
        from . import _private_flow as private_flow
        private_flow.sending(c, s.line, len(c.privacy_global_sinks))
        c.privacy_global_sinks.append(("sink", s.line, err_span, sink_name, pc_g, pc_c))


def check_pc_mutation(c, s, is_private, target_desc, span=None, verb_word="Changing"):
    if is_private:
        return
    active, src, ln = current_pc_protected(c)
    if active:
        where = f" on line {ln}" if ln else ""
        prefix = "" if target_desc.lower().startswith(("creating ", "removing ")) else f"{verb_word} "
        lead = f"{prefix}{target_desc}"
        lead = lead[0].upper() + lead[1:] if lead else lead
        msg = (
            f"{lead} runs only when the private check ({src}){where} holds, "
            "which would reveal private information."
        )
        if span is not None:
            s.fail_span(msg, span, hint=RELEASE_HINT, teach="privacy")
        s.fail(msg, s.toks[0], hint=RELEASE_HINT, teach="privacy")
    pc_g, pc_r, pc_c = current_pc_deps(c)
    if pc_r:
        c.record_store_role_deps(target_desc, s.line, pc_r)
    if pc_g or pc_c:
        err_span = span if span is not None else (s.toks[0].col, s.toks[-1].end)
        c.privacy_global_sinks.append(("store", s.line, err_span, target_desc, pc_g, pc_c))


def mark_binding_from_pc(c, binding):
    if binding is None:
        return
    active, src, ln = current_pc_protected(c)
    if active:
        binding.protected = True
        if (not binding.protected_from or c.only_for_its_type(binding.protected_from, binding.type)
                or ln and isinstance(binding.protected_from, ByType)):
            where = f" checked on line {ln}" if ln else ""
            binding.protected_from = f"{src}{where}"
    pc_g, pc_r, pc_c = current_pc_deps(c)
    if pc_g:
        binding.global_deps = binding.global_deps | pc_g
    if pc_r:
        binding.role_deps = binding.role_deps | pc_r
    if pc_c:
        binding.call_deps = binding.call_deps | pc_c


def stmt_release(c, s):
    if "release" in c.procs:
        s.fail(
            '"Release" could mean your verb "release" or releasing a local value as public.',
            s.toks[0],
            hint='Rename your verb "release" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    s.next()
    c.needs_block(s, False)
    s.eat_word("the")
    toks = []
    while not s.at_end() and not s.at_words("as", "public"):
        toks.append(s.next())
    if not toks:
        s.fail('Write "Release <name> as public because \"<reason>\"."', s.peek(), teach="privacy")
    vname = " ".join(t.low for t in toks)
    binding = c.scope.find(vname)
    if binding is None:
        s.fail_span(f'I don\'t know a local value called "{vname}" to release.', (toks[0].col, toks[-1].end), teach="unknown_variable")
    if binding.slot in c.globals.names and c.scope is not c.globals:
        s.fail_span(
            f'"{vname}" is a top-level variable; release only a local variable or copy it first.',
            (toks[0].col, toks[-1].end),
            teach="privacy",
        )
    if c.counterfactual_stack:
        for cb in c.counterfactual_stack:
            if id(binding) in getattr(cb, "outer_binding_ids", ()):
                s.fail_span(
                    f'"{vname}" belongs outside "{cb.kind_label}" and cannot be released inside it.',
                    (toks[0].col, toks[-1].end),
                    teach="privacy",
                )
    if c.type_contains_protected(binding.type):
        s.fail_span(
            f'"{vname}" holds a type containing private or confidential fields and cannot be released as public. Copy only non-private fields first.',
            (toks[0].col, toks[-1].end),
            teach="privacy",
        )
    s.expect_word("as", teach="privacy")
    s.expect_word("public", teach="privacy")
    s.expect_word("because", hint='Write: Release <name> as public because "<reason>".', teach="privacy")
    rtok = s.peek()
    if rtok.kind != "STRING":
        s.fail('Give a plain-English reason in quotes after "because".', rtok, teach="privacy")
    s.next()
    reason = rtok.value.strip()
    if not reason:
        s.fail('Give a non-empty plain-English reason after "because".', rtok, teach="privacy")
    c.end(s)
    from . import _locations as locations_syntax
    locations_syntax.note_release(c, s, binding)
    binding.protected = False
    binding.protected_from = None
    binding.role_deps = frozenset()
    binding.global_deps = frozenset()
    binding.call_deps = frozenset()
    released = {
        "file": c.unit.file if c.unit else None,
        "line": s.line.number,
        "name": vname,
        "reason": reason,
    }
    if released not in c.declassifications:
        c.declassifications.append(released)

    def step(env):
        return None
    from .prover import SNoop
    step.sym = SNoop()
    return step


def release_ahead(s):
    if not s.at_word("release"):
        return False
    words = [t.low for t in s.toks[:-1]]
    for j in range(1, len(words) - 2):
        if words[j] == "as" and words[j + 1] == "public":
            return True
    return False


def depends_only_ahead(s):
    words = [t.low for t in s.toks[:-1]]
    for j in range(1, len(words) - 2):
        if words[j] == "depends" and words[j + 1] == "only" and words[j + 2] == "on":
            return True
    return False


def _allowed_inputs(s):
    found = set()
    while not s.at_end():
        s.eat_word("the") or s.eat_word("a") or s.eat_word("an")
        part_toks = []
        while not s.at_end() and not s.peek().is_punct(",") and not s.at_word("and"):
            part_toks.append(s.next())
        if not part_toks:
            s.fail('List the allowed inputs after "depends only on".', s.peek(), teach="privacy")
        found.add(" ".join(t.low for t in part_toks).replace(" 's ", "'s "))
        if s.eat_punct(","):
            s.eat_word("and")
            continue
        if not s.eat_word("and"):
            break
    return found


def parse_depends_only(c, s, owner, is_workout):
    target_kind = "answer"
    target_desc = "the answer"
    if s.at_words("the", "answer", "depends", "only", "on"):
        for _ in range(5):
            s.next()
    else:
        tgt_toks = []
        while not s.at_end() and not s.at_words("depends", "only", "on"):
            tgt_toks.append(s.next())
        target_kind = "target"
        target_desc = " ".join(t.text for t in tgt_toks).replace(" 's ", "'s ")
        for _ in range(3):
            s.next()
    block = s.at_end() and s.line.terminator == ":"
    c.needs_block(s, block)
    allowed = _allowed_inputs(s)
    if block:
        from .compiler import Sentence
        for child in s.line.children:
            item = Sentence(child)
            allowed |= _allowed_inputs(item)
            c.end(item)
    else:
        c.end(s)
    if not allowed:
        s.fail('List the allowed inputs after "depends only on".', s.toks[0], teach="privacy")
    if not hasattr(owner, "depends_only_on"):
        owner.depends_only_on = []
    owner.depends_only_on.append((target_kind, target_desc, frozenset(allowed), s.line))
    c.depends_only_rules.append((owner, is_workout, target_kind, target_desc, frozenset(allowed), s.line))


def lifecycle_decl_ahead(c, s):
    if not s.at_word("a", "an"):
        return False
    words = [t.low for t in s.toks[:-1]]
    for j in range(2, len(words) - 1):
        if words[j] == "begins" and words[j + 1] == "as":
            return True
        if j + 2 < len(words) and words[j] == "may" and words[j + 1] == "move" and words[j + 2] == "from":
            return True
    return False


def _ensure_kind_lifecycle_choice_set(c, s, K):
    from .compiler import ChoiceSet, Adj
    if K.name in c.kind_lifecycles:
        return c.kind_lifecycles[K.name]
    cs_name = f"\0life:{K.name}"
    cs = ChoiceSet(cs_name, f"{K.word} state", [], unit=K.unit, line=s.line, displays=[])
    c.choice_sets[cs_name] = cs
    prop_name = "\0state"
    K.fields[prop_name] = cs_name
    spec = LifecycleSpec(choice_set=cs_name, kind_shorthand=K.name, prop_name=prop_name)
    c.lifecycles[cs_name] = spec
    c.kind_lifecycles[K.name] = spec
    return spec


def _register_kind_lifecycle_state(c, s, K, spec, state_word):
    from .compiler import Adj
    cs = c.choice_sets[spec.choice_set]
    low = state_word.lower()
    if low not in cs.choices:
        cs.choices.append(low)
        cs.displays.append(state_word)
    if low not in K.adjectives:
        def make_test(st_val):
            return lambda world, thing, st_val=st_val: thing.fields.get(spec.prop_name) == st_val
        adj = Adj(low, make_test(low), f"{K.word} lifecycle state {state_word}", stored=True, local=True,
                  unit=K.unit, line=s.line, mark=f"\0lstate:{low}", owner_kind=K.name,
                  field_deps=frozenset(((K.name, spec.prop_name),)))
        K.adjectives[low] = adj
        c.adjective_names.add(low)


def define_lifecycle_decl(c, s):
    c.needs_block(s, False)
    s.next()
    subject_toks = []
    while not s.at_end() and not s.at_words("begins", "as") and not s.at_words("may", "move", "from"):
        subject_toks.append(s.next())
    if not subject_toks:
        s.fail('Name a choice set or kind before "begins as" or "may move from".', s.peek(), teach="sentence_form")
    subj_name = " ".join(t.low for t in subject_toks)
    cs = c.choice_names.get(subj_name)
    K = None
    if cs is None:
        entry = c.nouns.get(subj_name)
        if entry is not None and not entry[1]:
            K = c.kinds.get(entry[0])
    if cs is None and K is None:
        s.fail_span(
            f'I don\'t know a choice set or kind called "{subj_name}".',
            (subject_toks[0].col, subject_toks[-1].end),
            teach="unknown_kind",
        )
    if cs is not None:
        spec = c.lifecycles.setdefault(cs.name, LifecycleSpec(choice_set=cs.name))
    else:
        spec = _ensure_kind_lifecycle_choice_set(c, s, K)
        cs = c.choice_sets[spec.choice_set]

    if s.at_words("begins", "as"):
        s.next()
        s.next()
        vtoks = []
        while not s.at_end():
            vtoks.append(s.next())
        if not vtoks:
            s.fail('Name the starting state after "begins as".', s.peek(), teach="sentence_form")
        vword = " ".join(t.text for t in vtoks)
        vlow = vword.lower()
        if K is not None:
            _register_kind_lifecycle_state(c, s, K, spec, vword)
            K.starts[spec.prop_name] = vword
        elif vlow not in cs.choices:
            s.fail_span(f'"{vword}" is not one of the choices of {cs.word}.', (vtoks[0].col, vtoks[-1].end), teach="choice")
        if spec.initial is not None:
            s.fail(f'A {cs.word if K is None else K.word} already begins as {spec.initial}.', s.toks[0], teach="taken")
        spec.initial = vlow
        spec.initial_line = s.line
        cs.lifecycle = spec
        c.has_promises = True
        c.end(s)
        return None

    s.next()
    s.next()
    s.next()
    sources = []
    while not s.at_end() and not s.at_word("to"):
        ptoks = []
        while not s.at_end() and not s.at_word("to", "or") and not s.peek().is_punct(","):
            ptoks.append(s.next())
        if not ptoks:
            s.fail('Name the starting state after "from".', s.peek(), teach="sentence_form")
        sword = " ".join(t.text for t in ptoks)
        slow = sword.lower()
        if K is not None:
            _register_kind_lifecycle_state(c, s, K, spec, sword)
        elif slow not in cs.choices:
            s.fail_span(f'"{sword}" is not one of the choices of {cs.word}.', (ptoks[0].col, ptoks[-1].end), teach="choice")
        sources.append(slow)
        if s.eat_punct(","):
            s.eat_word("or")
            continue
        if s.eat_word("or"):
            continue
        break
    s.expect_word("to", hint='Write: A <kind> may move from <state> to <state>.', teach="sentence_form")
    dtoks = []
    while not s.at_end():
        dtoks.append(s.next())
    if not dtoks:
        s.fail('Name the target state after "to".', s.peek(), teach="sentence_form")
    dword = " ".join(t.text for t in dtoks)
    dlow = dword.lower()
    if K is not None:
        _register_kind_lifecycle_state(c, s, K, spec, dword)
    elif dlow not in cs.choices:
        s.fail_span(f'"{dword}" is not one of the choices of {cs.word}.', (dtoks[0].col, dtoks[-1].end), teach="choice")
    c.end(s)
    prev = spec.edges.get(dlow, frozenset())
    spec.edges[dlow] = prev | frozenset(sources)
    spec.edge_lines[dlow] = s.line
    cs.lifecycle = spec
    c.has_promises = True
    return None


def finalize_lifecycles(c, linting=False):
    errors = []
    for cs_name, spec in c.lifecycles.items():
        cs = c.choice_sets[cs_name]
        if spec.initial is None:
            continue
        adj = {ch: set() for ch in cs.choices}
        for dst, srcs in spec.edges.items():
            for src in srcs:
                adj.setdefault(src, set()).add(dst)
        seen = {spec.initial}
        queue = [spec.initial]
        while queue:
            cur = queue.pop(0)
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        spec.terminal = frozenset(ch for ch in cs.choices if not adj.get(ch))
        for ch in cs.choices:
            if ch not in seen:
                label = c.kinds[spec.kind_shorthand].word if spec.kind_shorthand else cs.word
                err = EnglishError(
                    f'In {label}, "{ch}" can never be reached from its starting state "{spec.initial}".',
                    spec.initial_line or cs.line,
                    teach="promise_broken",
                )
                errors.append(err)
    if errors:
        if linting and c.lint is not None:
            for e in errors:
                c.lint.add(e, "error")
        else:
            raise errors[0]


def verify_lifecycle_transition_runtime(spec, cs_word, old_val, new_val, line=None):
    old_tag = old_val.tag.lower() if isinstance(old_val, TaggedValue) else str(old_val).lower()
    new_tag = new_val.tag.lower() if isinstance(new_val, TaggedValue) else str(new_val).lower()
    allowed = spec.edges.get(new_tag, frozenset())
    if old_tag not in allowed:
        art = _indef_article(cs_word)
        lead = art[0].upper() + art[1:]
        if allowed:
            allowed_text = " or ".join(sorted(allowed))
            msg = f"{lead} may move to {new_tag} only from {allowed_text}, not from {old_tag}."
        else:
            msg = f"{lead} may not move from {old_tag} to {new_tag}."
        raise EnglishError(msg, line, stage="run", recoverable=True, teach="rule_broken")


def using_ahead(s):
    if not s.at_word("using") or s.line.terminator != ":":
        return False
    words = [t.low for t in s.toks[:-1]]
    for j in range(1, len(words) - 2):
        if words[j] == "as" and words[j + 1] == "the":
            return True
    return False


def stmt_using(c, s):
    c.needs_block(s, True)
    c.mocks_used = True
    s.next()
    if s.at_words("the", "fixed", "date"):
        for _ in range(3):
            s.next()
        dt_expr = c.expr(s)
        c.need(s, dt_expr)
        if not c.fits(dt_expr.type, "text"):
            s.fail_span('Write a quoted date after "Using the fixed date", such as "2026-06-15".', dt_expr.span, teach="fit")
        s.expect_word("as", teach="sentence_form")
        s.expect_word("the", teach="sentence_form")
        s.expect_word("clock", teach="sentence_form")
        c.end(s)
        c.record_oracle_dep(dt_expr)
        if not dt_expr.literal:
            c.clock_varies = True
        if dt_expr.literal:
            parsed = parse_date(dt_expr.fn(None))
            if parsed is None:
                s.fail_span('Write a calendar date as "YYYY-MM-DD" after "Using the fixed date".', dt_expr.span, teach="types")
        body = c.block(s.line.children)
        dt_fn = dt_expr.fn

        def step(env):
            raw = dt_fn(env)
            val = parse_date(raw)
            if val is None:
                raise EnglishError(f'"{raw}" is not a YYYY-MM-DD calendar date.', s.line, stage="run", recoverable=True, teach="types")
            env.world.push_handler("clock", val)
            try:
                c.run_block(body, env)
            finally:
                env.world.pop_handler("clock")
        from .compiler import may_wait, carry_out
        from .runtime import Env
        if may_wait(body):
            async def waiting(env):
                raw = dt_fn(env)
                val = parse_date(raw)
                if val is None:
                    raise EnglishError(f'"{raw}" is not a YYYY-MM-DD calendar date.', s.line, stage="run", recoverable=True, teach="types")
                env.world.push_handler("clock", val)
                try:
                    await carry_out(body, Env(env))
                finally:
                    env.world.pop_handler("clock")
            step.waits = waiting
        from .prover import SSeq
        step.sym = SSeq(tuple(getattr(st, "sym", None) for st in body))
        step.answers = c.answers(body)
        step.leaves = c.leaves(body)
        return step

    if s.at_words("the", "replay"):
        if c.property_test_stack:
            s.fail(
                'Select a replay transcript before "For ... generated cases" so every generated case uses the same fixed transcript.',
                s.toks[0], teach="capability",
            )
        s.next()
        s.next()
        path_expr = c.expr(s)
        c.need(s, path_expr)
        if not c.fits(path_expr.type, "text"):
            s.fail_span('Write a quoted replay file path after "Using the replay".', path_expr.span, teach="fit")
        s.expect_word("as", teach="sentence_form")
        s.expect_word("the", teach="sentence_form")
        ab_tok = s.next()
        if not ab_tok.is_word("judge", "model"):
            s.fail('A replay handler installs as "the judge" or "the model".', ab_tok, teach="sentence_form")
        ab_name = ab_tok.low
        c.end(s)
        c.record_read_external(s.line)
        c.record_effect("files", s.line)
        c.record_oracle_dep(path_expr)
        saved_abilities = set(c.handled_abilities)
        saved_providers = dict(getattr(c, "handled_providers", {}))
        c.handled_abilities.add(ab_name)
        c.handled_providers[ab_name] = ()
        try:
            body = c.block(s.line.children)
        finally:
            c.handled_abilities = saved_abilities
            c.handled_providers = saved_providers
        pfn = path_expr.fn

        def step(env):
            from . import models as _models
            path_text = pfn(env)
            pair = _models.connect(f"replay:{path_text}")
            handler_obj = pair[1] if ab_name == "judge" else pair[0]
            env.world.push_handler(ab_name, (f"replay:{path_text}", handler_obj, getattr(pair, "judges", None)))
            try:
                c.run_block(body, env)
            finally:
                env.world.pop_handler(ab_name)
        from .prover import SSeq, SJudgeScope
        step.sym = (SJudgeScope if ab_name == "judge" else SSeq)(tuple(getattr(st, "sym", None) for st in body))
        step.answers = c.answers(body)
        step.leaves = c.leaves(body)
        return step

    prov_expr = c.expr(s)
    c.need(s, prov_expr)
    s.expect_word("as", hint='Write: Using <provider> as the <contract>:', teach="sentence_form")
    s.expect_word("the", teach="sentence_form")
    ab_toks = []
    while not s.at_end():
        ab_toks.append(s.next())
    if not ab_toks:
        s.fail('Name the contract or ability after "as the".', s.peek(), teach="sentence_form")
    ab_word = " ".join(t.low for t in ab_toks)
    c.end(s)
    if ab_word in ("judge", "model", "web"):
        if prov_expr.type not in c.contracts:
            s.fail_span(
                f'"{prov_expr.text}" must be a contract provider to be installed as the {ab_word}.',
                prov_expr.span,
                teach="contract",
            )
        ab_key = ab_word
    else:
        entry = c.contract_names.get(ab_word)
        if entry is None:
            s.fail_span(f'I don\'t know a contract called "{ab_word}".', (ab_toks[0].col, ab_toks[-1].end), teach="unknown")
        ab_key = entry[0]
        if prov_expr.type != ab_key:
            s.fail_span(
                f"{prov_expr.text} does not fulfill {ab_word}.",
                prov_expr.span,
                teach="contract",
            )
    saved_abilities = set(c.handled_abilities)
    saved_providers = dict(getattr(c, "handled_providers", {}))
    c.handled_abilities.add(ab_key)
    prov_low = prov_expr.text.strip().casefold()
    exact_prov = c.providers.get((prov_low, prov_expr.type))
    if exact_prov is not None:
        installed_provs = (exact_prov,)
    else:
        installed_provs = tuple(
            pv for (_, ck), pv in c.providers.items() if ck == prov_expr.type
        )
    c.handled_providers[ab_key] = installed_provs
    if ab_key in ("model", "judge"):
        if c.verb is not None:
            for pv in installed_provs:
                c.verb.used_providers.append(pv)
        if c.workout is not None:
            for pv in installed_provs:
                c.workout.used_providers.append(pv)
        if c.current_reaction_effects is not None:
            for pv in installed_provs:
                c.current_reaction_effects.used_providers.append(pv)
        if getattr(c, "property_test_stack", ()):
            pt_ab = frozenset(c._active_abilities())
            for pt in c.property_test_stack:
                for pv in installed_provs:
                    pt.mocked_providers.append((pv, pt_ab, s.line))
    try:
        body = c.block(s.line.children)
    finally:
        c.handled_abilities = saved_abilities
        c.handled_providers = saved_providers
    pfn = prov_expr.fn

    def step(env):
        val = pfn(env)
        env.world.push_handler(ab_key, val)
        try:
            c.run_block(body, env)
        finally:
            env.world.pop_handler(ab_key)
    from .compiler import may_wait, carry_out
    from .runtime import Env
    if may_wait(body):
        async def waiting(env):
            val = pfn(env)
            env.world.push_handler(ab_key, val)
            try:
                await carry_out(body, Env(env))
            finally:
                env.world.pop_handler(ab_key)
        step.waits = waiting
    from .prover import SSeq, SJudgeScope
    step.sym = (SJudgeScope if ab_key == "judge" else SSeq)(tuple(getattr(st, "sym", None) for st in body))
    step.answers = c.answers(body)
    step.leaves = c.leaves(body)
    return step


def authority_rule_ahead(c, s):
    if s.line.terminator != ".":
        return False
    words = [t.low for t in s.toks[:-1]]
    if len(words) < 3:
        return False
    if words[0] == "nobody" and words[1] == "may":
        return True
    if words[0] == "no" and words[1] == "model" and words[2] == "may":
        return True
    if (
        len(words) >= 7
        and words[0] == "no"
        and words[1] == "model"
        and s.toks[2].kind == "POS"
        and words[3] == "opinion"
        and words[4] == "alone"
        and words[5] == "may"
        and words[6] == "establish"
    ):
        return True
    if words[0] == "only" and "may" in words[2:]:
        return True
    if "may" in words[1:]:
        idx = words.index("may")
        if idx + 1 < len(words) and words[idx + 1] in ("move", "never", "be"):
            return False
        if words[0] == "this" and words[1] in ("verb", "value"):
            return False
        if words[0] in ("a", "an"):
            sub_words = words[1:idx]
            if "whose" in sub_words:
                sub_words = sub_words[:sub_words.index("whose")]
            cand = " ".join(sub_words)
            if cand in c.nouns:
                return True
            if len(sub_words) > 1 and sub_words[0] in c.adjective_names and " ".join(sub_words[1:]) in c.nouns:
                return True
        else:
            cand = " ".join(words[:idx])
            if cand in c.names:
                return True
    return False


def _match_verb_in_authority(c, s):
    verbs = c.verbs_ahead(s)
    if not verbs:
        s.fail(f'I don\'t know a verb starting with "{s.peek().text}".', s.peek(), teach="unknown_verb")
    vkey, count = verbs[0]
    for _ in range(count):
        s.next()
    return c.procs[vkey]


def _actor_kind(c, s, opening):
    """The kind of actor named here. An adjective before it is refused with the condition that says it."""
    nm = c.match_noun(s, singular_only=True)
    if nm is None:
        adjective = s.peek()
        noun = adjective.low in c.adjective_names and c.match_noun(s, offset=1, singular_only=True)
        may = next((tok for tok in s.toks[s.i:] if tok.is_word("may")), None)
        if noun and may is not None:
            from .compiler import article
            word = c.kinds[noun[2]].word
            done = s.line.text[may.end:s.toks[-1].col].strip().rstrip(".")
            joined = "and" if " when " in f" {done} " else "when"
            written = f"Only {article(word)}" if opening == "Only a" else article(word).capitalize()
            s.fail(f'"{adjective.text}" says which {word}s, so it goes in the condition.', adjective,
                   hint=f"Write: {written} may {done} {joined} the {word} is {adjective.low}.", teach="authority")
    return nm


def define_authority_rule(c, s):
    c.needs_block(s, False)
    first = s.peek()
    rule_kind = "allow"
    actor_kind = None
    actor_kinds = []
    actor_name = None
    if s.at_words("no", "model") and s.peek(2).kind == "POS" and s.peek(3).is_word("opinion"):
        return define_no_opinion_establish_rule(c, s)
    if s.at_words("nobody", "may"):
        s.next()
        s.next()
        rule_kind = "deny_all"
    elif s.at_words("no", "model", "may"):
        s.next()
        s.next()
        s.next()
        rule_kind = "deny_model"
    elif s.at_word("only"):
        s.next()
        rule_kind = "only"
        while not s.at_end() and not s.at_word("may"):
            s.eat_word("a", "an")
            nm = _actor_kind(c, s, "Only a")
            if nm is None:
                s.fail('Expected an actor kind after "Only".', s.peek(), teach="unknown_kind")
            for _ in range(nm[1]):
                s.next()
            actor_kinds.append(nm[2])
            if s.eat_word("or"):
                continue
            break
        s.expect_word("may", teach="authority")
    elif s.at_word("a", "an"):
        s.next()
        nm = _actor_kind(c, s, "A")
        if nm is None:
            s.fail('Expected an actor kind before "may".', s.peek(), teach="unknown_kind")
        for _ in range(nm[1]):
            s.next()
        actor_kind = nm[2]
        whose_toks = []
        if s.eat_word("whose"):
            while not s.at_end() and not s.at_word("may"):
                whose_toks.append(s.next())
        s.expect_word("may", teach="authority")
    else:
        whose_toks = []
        m = c.match_words(s, c.names)
        if m is None:
            s.fail('Expected an actor name before "may".', s.peek(), teach="unknown")
        actor_name = m[0]
        for _ in range(m[1]):
            s.next()
        s.expect_word("may", teach="authority")

    if rule_kind in ("deny_all", "deny_model", "only"):
        whose_toks = []

    proc = _match_verb_in_authority(c, s)
    from .compiler import Scope, Binding, Sentence
    rscope = Scope(c.globals)
    actor_slot = "\0auth_actor"
    if actor_kind is not None:
        ab = Binding(c.kinds[actor_kind].word, actor_kind, slot=actor_slot)
        rscope.names[c.kinds[actor_kind].word] = ab
        rscope.names[actor_slot] = ab
    elif actor_kinds:
        ab = Binding(c.kinds[actor_kinds[0]].word, actor_kinds[0], slot=actor_slot)
        rscope.names[c.kinds[actor_kinds[0]].word] = ab
        rscope.names[actor_slot] = ab
    actor_scope = Scope(c.globals)
    actor_scope.names.update(rscope.names)

    for p in proc.params:
        binding = Binding(p.name, p.type, slot=p.name)
        binding.role_deps = frozenset((p.name,))
        binding.marks = _marks.Marks(deps=frozenset((("param", proc.summary, p.name),)))
        rscope.names[p.name] = binding

    while not s.at_end() and not s.at_word("when"):
        s.next()

    from .compiler import Effects
    cond_effects = Effects(rscope)
    cond_fn = None
    cond_sym = None
    cond_text = ""
    has_private_dep = False
    global_deps = set()
    call_deps = set()
    role_deps = set()
    if whose_toks and actor_kind is not None:
        from .lexer import Token
        aword = c.kinds[actor_kind].word
        prefix = [Token("WORD", "the", whose_toks[0].col)]
        for w in aword.split():
            prefix.append(Token("WORD", w, whose_toks[0].col))
        prefix.append(Token("POS", "'s", whose_toks[0].col))
        wsub = Sentence(s.line, prefix + whose_toks + [s.toks[-1]])
        saved_scope = c.scope
        c.scope = actor_scope
        try:
            with c.recording(cond_effects), c.flow.aside() as read:
                wcond = c.condition(wsub)
            c.dependencies.refused(proc.summary, read, s.line)
            cond_fn = wcond.fn
            cond_sym = wcond.sym
            cond_text = " ".join(t.text for t in whose_toks)
            has_private_dep = bool(wcond.protected)
            global_deps.update(wcond.global_deps)
            call_deps.update(wcond.call_deps)
            role_deps.update(wcond.role_deps)
        finally:
            c.scope = saved_scope
    roles_read = ()
    if s.eat_word("when"):
        cstart = s.peek().col
        saved_scope = c.scope
        c.scope = rscope
        try:
            with c.recording(cond_effects), c.flow.aside() as read:
                cond = c.condition(s)
            c.dependencies.refused(proc.summary, read, s.line)
            if cond_fn is not None:
                prev_fn = cond_fn
                cond_fn = lambda env, f1=prev_fn, f2=cond.fn: f1(env) and f2(env)
            else:
                cond_fn = cond.fn
            if cond_sym is not None and cond.sym is not None:
                from .prover import SBool
                cond_sym = SBool("and", (cond_sym, cond.sym))
            elif cond_sym is None:
                cond_sym = cond.sym
            wtxt = s.line.text[cstart:s.prev_end(cstart)].strip()
            cond_text = f"{cond_text} and {wtxt}" if cond_text else wtxt
            has_private_dep = has_private_dep or bool(cond.protected)
            global_deps.update(cond.global_deps)
            call_deps.update(cond.call_deps)
            role_deps.update(cond.role_deps)
            roles_read = tuple(p.name for p in proc.params if p.name in cond.role_deps)
        finally:
            c.scope = saved_scope
    c.end(s)
    if cond_effects.direct_reads_external is not None:
        s.fail("An authority rule cannot depend on the clock or an outside source.", teach="authority")
    _attach_condition_dependencies(cond_effects, has_private_dep, global_deps, call_deps, role_deps)
    if rule_kind == "deny_all":
        c.has_promises = True
    rule = AuthorityRule(
        kind=rule_kind,
        verb_key=proc.verb,
        actor_kind=actor_kind,
        actor_kinds=tuple(actor_kinds),
        actor_name=actor_name,
        cond_fn=cond_fn,
        cond_sym=cond_sym,
        cond_text=cond_text,
        has_private_dep=has_private_dep,
        global_deps=frozenset(global_deps),
        call_deps=frozenset(call_deps),
        role_deps=frozenset(role_deps),
        effects=cond_effects,
        line=s.line,
        text=s.line.text.strip(),
        is_constitution=bool(getattr(c.unit, "is_constitution", False)),
        roles_read=roles_read,
        usage=proc.summary,
    )
    c.dependencies.edge(("fails", proc.summary), ("runs", proc.summary), s.line)
    c.dependencies.edge(("fails", proc.summary), ("grants",), s.line)
    c.authority_rules.setdefault(proc.verb, []).append(rule)
    return None


def check_rule_roles(c, linting=False):
    """A rule about who may do something is refused where "the nurse" could be the one acting or a role of the verb.
    For `Nobody may`, the ones acting are the kinds the verb's other rules name."""
    errors = []
    for rules in c.authority_rules.values():
        named = [_actors(c, rule) for rule in rules]
        anyone = set().union(*named) if named else set()
        for rule, actors in zip(rules, named):
            acting = {c.kinds[kind].word for actor in actors or anyone for kind in c.ancestors(actor)
                      if kind in c.kinds}
            role = next((name for name in rule.roles_read if name in acting), None)
            if role is None:
                continue
            said = rule.line.text.lower().find(f"the {role}")
            col, width = (said, len(role) + 4) if said >= 0 else (rule.line.indent, len(rule.line.text.strip()))
            meant = "" if actors else ', and here say "the chosen {0}"'.format(role)
            errors.append(EnglishError(
                f'This rule can be read two ways: "the {role}" could be the one acting, or the {role} given to '
                f'"{rule.verb_key}".', rule.line, col, width,
                hint=f'Give the verb\'s role a name of its own, as in "a chosen {role} ({role})" in place of '
                     f'"a {role}" in its "To ...:" line{meant}. Then "the chosen {role}" is the one it is done for'
                     + (f', and "the {role}" the one acting.' if actors else "."),
                teach="authority"))
    if errors:
        if linting and c.lint is not None:
            for error in errors:
                c.lint.add(error, "error")
        else:
            raise errors[0]


def _actors(c, rule):
    """The kinds the rule names as acting."""
    if rule.actor_kind is not None:
        return {rule.actor_kind}
    if rule.actor_name is not None:
        named = c.names.get(rule.actor_name)
        return {named[1]} if named else set()
    return set(rule.actor_kinds)


def acting_as_ahead(s):
    return s.at_words("acting", "as") and s.line.terminator == ":"


def stmt_acting_as(c, s):
    c.needs_block(s, True)
    s.next()
    s.next()
    actor_expr = c.expr(s)
    c.need(s, actor_expr)
    if getattr(actor_expr, "imagined_before_block", getattr(actor_expr, "imagined", False)):
        s.fail_span("An imagined value cannot grant real authority.", actor_expr.span, teach="evidence",
                    hint="Act as a thing made with \"There is\".")
    if actor_expr.type not in c.kinds or c.kinds[actor_expr.type].is_record:
        s.fail_span('"Acting as" needs a thing representing an actor.', actor_expr.span, teach="authority")
    if getattr(actor_expr, "integrity", None) == "opinion":
        s.fail_span(
            f'"{actor_expr.text}" comes from {actor_expr.integrity_from or "a model or judge"} (an opinion) and cannot be used in "Acting as".',
            actor_expr.span,
            teach="evidence",
        )
    if (
        getattr(actor_expr, "global_deps", None)
        or getattr(actor_expr, "field_deps", None)
        or getattr(actor_expr, "role_deps", None)
        or getattr(actor_expr, "call_deps", None)
    ):
        c.opinion_actor_checks.append((
            c.workout or c.verb,
            actor_expr.text,
            actor_expr.global_deps,
            getattr(actor_expr, "field_deps", frozenset()),
            actor_expr.role_deps,
            actor_expr.call_deps,
            s.line,
            actor_expr.span,
        ))
    c.end(s)
    c.in_actor_scope += 1
    try:
        with c.flow.under(actor_expr.marks):
            body = c.block(s.line.children)
    finally:
        c.in_actor_scope -= 1
    afn = actor_expr.fn

    def step(env):
        actor = alive(afn(env))
        env.world.actor_stack.append(actor)
        try:
            c.run_block(body, env)
        finally:
            env.world.actor_stack.pop()
    from .compiler import may_wait, carry_out
    from .runtime import Env
    if may_wait(body):
        async def waiting(env):
            actor = alive(afn(env))
            env.world.actor_stack.append(actor)
            try:
                await carry_out(body, Env(env))
            finally:
                env.world.actor_stack.pop()
        step.waits = waiting
    from .prover import SSeq
    step.sym = SSeq(tuple(getattr(st, "sym", None) for st in body))
    step.answers = c.answers(body)
    step.leaves = c.leaves(body)
    return step


def authorize_ahead(s):
    return s.at_word("authorize") and "on" in [t.low for t in s.toks[1:-1]]


def stmt_authorize(c, s):
    if "authorize" in c.procs:
        s.fail(
            '"Authorize" could mean your verb "authorize" or an authority delegation.',
            s.toks[0],
            hint='Rename your verb "authorize" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    c.needs_block(s, False)
    from . import _counterfactual_syntax as counterfactual_syntax
    counterfactual_syntax.record_forbidden_effect(c, "authorize", s.line)
    s.next()
    grantee = c.expr(s)
    c.need(s, grantee)
    if grantee.type not in c.kinds or c.kinds[grantee.type].is_record:
        s.fail_span('"Authorize" needs a thing representing an actor as the grantee.', grantee.span, teach="authority")
    s.expect_word("on", teach="authority")
    s.expect_word("behalf", teach="authority")
    s.expect_word("of", teach="authority")
    grantor = c.expr(s)
    c.need(s, grantor)
    if grantor.type not in c.kinds or c.kinds[grantor.type].is_record:
        s.fail_span('"Authorize" needs a thing representing an actor as the grantor.', grantor.span, teach="authority")
    s.expect_word("to", teach="authority")
    proc = _match_verb_in_authority(c, s)
    limit_expr = None
    until_expr = None
    if s.at_words("up", "to"):
        s.next()
        s.next()
        limit_expr = c.expr(s)
        c.need(s, limit_expr)
        if not c.is_currency(limit_expr.type):
            s.fail_span('A spending limit after "up to" must be money.', limit_expr.span, teach="fit")
        if getattr(proc, "spends_expr", None) is None:
            s.fail(
                f'"{proc.verb}" has no "This verb spends ..." rule, so an authorization cannot place a money limit on it.',
                s.toks[0],
                teach="authority",
            )
        spend_cur = "USD" if proc.spends_type == "money" else proc.spends_type
        lim_cur = "USD" if limit_expr.type == "money" else limit_expr.type
        if spend_cur != lim_cur:
            s.fail_span(
                f'Authorization limit is in {lim_cur}, but "{proc.verb}" spends {spend_cur}.',
                limit_expr.span,
                teach="fit",
            )
        if limit_expr.protected:
            s.fail_span(
                "An authorization limit cannot depend on private information because a delegated denial could reveal it.",
                limit_expr.span,
                teach="privacy",
            )
    if s.eat_word("until"):
        until_expr = c.expr(s)
        c.need(s, until_expr)
        if not c.fits(until_expr.type, "date"):
            s.fail_span('Write a date after "until" (such as "until tomorrow").', until_expr.span, teach="fit")
        if until_expr.protected:
            s.fail_span(
                "An authorization expiry cannot depend on private information because a delegated denial could reveal it.",
                until_expr.span,
                teach="privacy",
            )
    c.end(s)
    g_fn, r_fn = grantor.fn, grantee.fn
    l_fn = limit_expr.fn if limit_expr is not None else None
    u_fn = until_expr.fn if until_expr is not None else None
    cur_code = ("USD" if limit_expr.type == "money" else limit_expr.type) if limit_expr is not None else None
    vname = proc.verb
    line = s.line

    def step(env):
        grantor_obj = alive(g_fn(env))
        grantee_obj = alive(r_fn(env))
        if env.world.model_tainted:
            raise EnglishError(
                f'A model-driven call cannot authorize {grantee_obj.name} on behalf of {grantor_obj.name}.',
                line, stage="run", recoverable=True, teach="unauthorized_action",
            )
        if env.world.actor_stack and grantor_obj not in env.world.actor_stack:
            raise EnglishError(
                f'{env.world.actor_stack[-1].name} cannot authorize {grantee_obj.name} on behalf of {grantor_obj.name}.',
                line, stage="run", recoverable=True, teach="unauthorized_action",
            )
        env.world.grant_authorization(
            grantor_obj,
            grantee_obj,
            vname,
            limit=l_fn(env) if l_fn is not None else None,
            currency=cur_code,
            until=u_fn(env) if u_fn is not None else None,
            line=line,
        )
    from .prover import SNoop
    step.sym = c.dependencies.grants(c, SNoop(), line, grantee, grantor, limit_expr, until_expr,
                                     limited=limit_expr is not None, dated=until_expr is not None)
    return c.changing(step)


def revoke_ahead(s):
    return s.at_word("revoke") and "authorization" in [t.low for t in s.toks[1:-1]]


def stmt_revoke(c, s):
    if "revoke" in c.procs:
        s.fail(
            '"Revoke" could mean your verb "revoke" or revoking an authorization.',
            s.toks[0],
            hint='Rename your verb "revoke" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    c.needs_block(s, False)
    from . import _counterfactual_syntax as counterfactual_syntax
    counterfactual_syntax.record_forbidden_effect(c, "authorize", s.line)
    s.next()
    grantee_toks = []
    while not s.at_end() and s.peek().kind != "POS":
        grantee_toks.append(s.next())
    if not grantee_toks or s.peek().kind != "POS":
        s.fail('Write: Revoke <grantee>\'s authorization from <grantor> to <verb>.', s.peek(), teach="authority")
    from .compiler import Sentence
    sub = Sentence(s.line, grantee_toks + [s.toks[-1]])
    grantee = c.expr(sub)
    if grantee.type not in c.kinds or c.kinds[grantee.type].is_record:
        s.fail_span('"Revoke" needs a thing representing an actor as the grantee.', grantee.span, teach="authority")
    s.next()
    s.expect_word("authorization", teach="authority")
    s.expect_word("from", teach="authority")
    grantor = c.expr(s)
    c.need(s, grantor)
    if grantor.type not in c.kinds or c.kinds[grantor.type].is_record:
        s.fail_span('"Revoke" needs a thing representing an actor as the grantor.', grantor.span, teach="authority")
    s.expect_word("to", teach="authority")
    proc = _match_verb_in_authority(c, s)
    c.end(s)
    g_fn, r_fn, vname, line = grantor.fn, grantee.fn, proc.verb, s.line

    def step(env):
        env.world.revoke_authorization(alive(g_fn(env)), alive(r_fn(env)), vname, line=line)
    from .prover import SNoop
    step.sym = c.dependencies.grants(c, SNoop(), line, grantee, grantor)
    return c.changing(step)


def evaluate_authority_for_call(world, proc, arg_map, rules, line, taking_back=False):
    """Refuse a call the actors in effect may not make. `taking_back` asks who may undo one, which spends nothing."""
    if not rules:
        return
    def deny(message):
        if world.model_tainted:
            message = "This call is not authorized."
        raise EnglishError(message, line, stage="run", recoverable=True, teach="unauthorized_action")

    if not world.actor_stack:
        deny(
            f'"{proc.verb}" is governed by authority rules, and no actor is in effect here.',
        )
    from .runtime import Env

    def rule_matches_cond(rule, actor):
        if rule.cond_fn is None:
            return True
        renv = Env(world.globals, world)
        renv.vars.update(arg_map)
        renv.vars["\0auth_actor"] = actor
        if rule.actor_kind is not None:
            for name in (actor.kind, *world.ancestors(actor.kind)):
                if name not in arg_map:
                    renv.vars[name] = actor
        if rule.actor_kinds:
            for name in world.ancestors(actor.kind):
                if name not in arg_map:
                    renv.vars[name] = actor
        return bool(rule.cond_fn(renv))

    def actor_has_direct(actor):
        only_rules = [r for r in rules if r.kind == "only"]
        allow_rules = [r for r in rules if r.kind == "allow"]
        if only_rules:
            ok_only = False
            for r in only_rules:
                if any(world.is_kind(actor, ak) for ak in r.actor_kinds) and rule_matches_cond(r, actor):
                    ok_only = True
                    break
            if not ok_only:
                return False
            if not allow_rules:
                return True
        for r in allow_rules:
            if r.actor_name is not None:
                target = world.named.get(r.actor_name)
                if actor is target and rule_matches_cond(r, actor):
                    return True
            elif r.actor_kind is not None:
                if world.is_kind(actor, r.actor_kind) and rule_matches_cond(r, actor):
                    return True
        return False

    spend_val = None
    if getattr(proc, "spends_expr", None) is not None and not taking_back:
        senv = Env(world.globals, world)
        senv.vars.update(arg_map)
        spend_val = proc.spends_expr.fn(senv)
        if spend_val < 0:
            deny(
                f"The spend amount ({fmt(spend_val, proc.spends_type)}) cannot be negative.",
            )

    grants_to_debit = []
    auth_date = world.current_auth_date()
    for frame_actor in world.actor_stack:
        aname = getattr(frame_actor, "name", str(frame_actor))
        for r in rules:
            if r.kind == "deny_all" and rule_matches_cond(r, frame_actor):
                deny(
                    f"{aname} is not allowed to {proc.verb}: {r.text}",
                )
            if r.kind == "deny_model" and world.model_tainted and rule_matches_cond(r, frame_actor):
                deny(
                    f"No model may {proc.verb}: {r.text}",
                )
        if actor_has_direct(frame_actor):
            continue
        matched_grant = None
        short_err = None
        for grant in world.authorizations:
            if grant["revoked"] or grant["grantee"] is not frame_actor or grant["verb"] != proc.verb:
                continue
            if grant["until"] is not None and auth_date > grant["until"]:
                short_err = f"{aname}'s authorization from {grant['grantor'].name} to {proc.verb} has expired."
                continue
            if not actor_has_direct(grant["grantor"]):
                continue
            if grant["limit"] is not None and spend_val is not None:
                if grant["remaining"] < spend_val:
                    short_err = (
                        f"{aname}'s authorization from {grant['grantor'].name} to {proc.verb} has only "
                        f"{fmt(grant['remaining'], grant['currency'] or 'USD')} remaining, which is less than "
                        f"{fmt(spend_val, proc.spends_type)}."
                    )
                    continue
            matched_grant = grant
            break
        if matched_grant is None:
            deny(short_err or f"{aname} is not allowed to {proc.verb}.")
        if matched_grant["limit"] is not None and spend_val is not None:
            grants_to_debit.append((matched_grant, spend_val))

    for grant, amount in grants_to_debit:
        grant["remaining"] -= amount
        record_charge(world, "grant", grant["number"], amount, cannot_be_undone(proc))

    step = getattr(world, "undo_active", None)
    if step is not None and not taking_back:
        step.governed.append((proc, dict(arg_map)))


def assumption_ahead(s):
    return s.at_words("an", "assumption", "called")


def define_assumption(c, s):
    c.needs_block(s, False)
    for _ in range(3):
        s.next()
    ntoks = []
    while not s.at_end() and not s.at_word("is"):
        ntoks.append(s.next())
    if not ntoks:
        s.fail('Give a name after "An assumption called".', s.peek(), teach="sentence_form")
    aname = " ".join(t.low for t in ntoks)
    if aname in c.assumptions:
        s.fail_span(f'An assumption called "{aname}" is already declared.', (ntoks[0].col, ntoks[-1].end), teach="taken")
    s.expect_word("is", teach="sentence_form")
    if s.peek().kind == "STRING":
        prose = s.next().value
        c.end(s)
        adef = AssumptionDef(name=aname, line=s.line, prose=prose)
        c.assumptions[aname] = adef
        c.assumption_order.append(aname)
        return None
    s.expect_word("that", hint='Write: An assumption called <name> is that <condition>.', teach="sentence_form")
    cstart = s.peek().col
    from .compiler import Effects
    cond_effects = Effects(c.scope)
    with c.recording(cond_effects), c.flow.value() as read:
        cond = c.condition(s)
    c.dependencies.assumes(read, s.line)
    c.flow.may_fail()
    ctext = s.line.text[cstart:s.prev_end(cstart)].strip()
    c.end(s)
    _attach_condition_dependencies(
        cond_effects, cond.protected, cond.global_deps, cond.call_deps, cond.role_deps,
    )
    adef = AssumptionDef(
        name=aname, line=s.line, cond_fn=cond.fn, cond_sym=cond.sym, cond_text=ctext,
        has_private_dep=bool(cond.protected), global_deps=cond.global_deps,
        call_deps=cond.call_deps, role_deps=cond.role_deps, effects=cond_effects,
    )
    _check_assumption_contradiction(c, s, adef)
    c.assumptions[aname] = adef
    c.assumption_order.append(aname)
    line = s.line

    def step(env):
        if not cond.fn(env):
            raise EnglishError(
                f'The formal assumption "{aname}" does not hold: {ctext}.',
                line, stage="run", recoverable=True, teach="broken_assumption",
            )
        env.world.assumptions[aname] = ctext
        env.world.formal_assumptions.append((aname, lambda w, fn=cond.fn: fn(w.globals), line))
    from .prover import SNoop
    step.sym = SNoop()
    return step


def _check_assumption_contradiction(c, s, new_adef):
    if new_adef.cond_sym is None:
        return
    formal = [c.assumptions[n] for n in c.assumption_order if c.assumptions[n].cond_sym is not None]
    if not formal:
        return
    from .prover import PathState, Verifier, _CantTell
    verifier = Verifier(c, check_rules=False)
    st = PathState()
    verifier._preload_world(st)
    states = [st]
    for a in formal + [new_adef]:
        nxt = []
        for cur in states:
            try:
                nxt.extend(verifier._split_cond(a.cond_sym, True, cur))
            except _CantTell:
                return
        states = nxt
    if not states:
        prior = formal[-1]
        s.fail(
            f'These assumptions contradict one another and can never all hold at once: "{prior.name}" (line {prior.line.number}) and "{new_adef.name}" (line {new_adef.line.number}).',
            s.toks[0],
            teach="promise_broken",
        )


def provided_ahead(s):
    return s.at_word("provided") and s.line.terminator == ":"


def stmt_provided(c, s):
    c.needs_block(s, True)
    s.next()
    names = []
    if s.at_words("these", "assumptions", "hold"):
        for _ in range(3):
            s.next()
        names = list(c.assumption_order)
    else:
        while not s.at_end():
            ptoks = []
            while not s.at_end() and not s.peek().is_punct(",") and not s.at_word("and"):
                ptoks.append(s.next())
            if not ptoks:
                s.fail('Name an assumption after "Provided".', s.peek(), teach="unknown")
            aname = " ".join(t.low for t in ptoks)
            if aname not in c.assumptions:
                s.fail_span(
                    f'I don\'t know an assumption called "{aname}". Declare it first with \'An assumption called {aname} is "...".\'',
                    (ptoks[0].col, ptoks[-1].end),
                    teach="unknown",
                )
            names.append(aname)
            if s.eat_punct(","):
                s.eat_word("and")
                continue
            if s.eat_word("and"):
                continue
            break
    c.end(s)
    prev = c.active_assumptions
    c.active_assumptions = prev | frozenset(names)
    try:
        body = c.block(s.line.children)
    finally:
        c.active_assumptions = prev

    def step(env):
        c.run_block(body, env)
    from .prover import SSeq
    step.sym = SSeq(tuple(getattr(st, "sym", None) for st in body))
    step.answers = c.answers(body)
    step.leaves = c.leaves(body)
    return step


INTEGRITY_RANK = {"opinion": 0, "unverified": 1, "self-reported": 2, "verified": 3}


def min_integrity(lvl1, src1, lvl2, src2=None):
    r1 = INTEGRITY_RANK.get(lvl1 or "verified", INTEGRITY_RANK["verified"])
    r2 = INTEGRITY_RANK.get(lvl2 or "verified", INTEGRITY_RANK["verified"])
    if r2 < r1:
        return lvl2, src2
    if r2 == r1 and src1 is None and src2 is not None:
        return lvl1, src2
    return lvl1, src1


def propagate_integrity(target, *sources):
    cur = getattr(target, "integrity", "verified") or "verified"
    cfrom = getattr(target, "integrity_from", None)
    fdeps = getattr(target, "field_deps", frozenset())
    for src in sources:
        if src is None:
            continue
        fdeps = fdeps | getattr(src, "field_deps", frozenset())
        s_int = getattr(src, "integrity", "verified") or "verified"
        if INTEGRITY_RANK.get(s_int, INTEGRITY_RANK["verified"]) < INTEGRITY_RANK.get(cur, INTEGRITY_RANK["verified"]):
            cur = s_int
            cfrom = getattr(src, "integrity_from", None) or getattr(src, "text", None)
        elif s_int == cur and cfrom is None and getattr(src, "integrity_from", None):
            cfrom = src.integrity_from
    target.integrity = cur
    target.integrity_from = cfrom
    target.field_deps = fdeps
    return target


def current_pc_integrity(c):
    if c.pc_integrity_stack:
        best = None
        for entry in c.pc_integrity_stack:
            if best is None or INTEGRITY_RANK.get(entry[0], INTEGRITY_RANK["verified"]) < INTEGRITY_RANK.get(best[0], INTEGRITY_RANK["verified"]):
                best = entry
        if best is not None:
            return best
    if c.pc_exit_integrity is not None:
        return c.pc_exit_integrity
    return ("verified", None, None)


def push_pc_integrity(c, level, source_desc, line_num):
    c.pc_integrity_stack.append((level, source_desc, line_num))


def pop_pc_integrity(c):
    if c.pc_integrity_stack:
        c.pc_integrity_stack.pop()


def current_pc_integrity_deps(c):
    eg, er, ec, ef = getattr(
        c, "pc_exit_integrity_deps", (frozenset(), frozenset(), frozenset(), frozenset())
    )
    eg = eg | _outcomes.outcomes_so_far(c)
    if not c.pc_integrity_deps_stack:
        return eg, er, ec, ef
    g, r, k, f = set(eg), set(er), set(ec), set(ef)
    for gd, rd, cd, fd in c.pc_integrity_deps_stack:
        g.update(gd)
        r.update(rd)
        k.update(cd)
        f.update(fd)
    return frozenset(g), frozenset(r), frozenset(k), frozenset(f)


def mark_try_opinion(c, src, ln):
    if c.try_saw_opinion_stack:
        c.try_saw_opinion_stack[-1] = (src, ln)


def mark_binding_integrity_from_pc(c, binding):
    if binding is None:
        return
    lvl, src, ln = current_pc_integrity(c)
    if lvl in ("opinion", "self-reported"):
        binding.integrity = lvl
        if not binding.integrity_from:
            where = f" on line {ln}" if ln else ""
            default = "a model" if lvl == "opinion" else "a self-report"
            binding.integrity_from = f"{src or default}{where}"
    if c.tried_changes:
        c.tried_changes[-1].append(binding)
    pc_g, pc_r, pc_c, pc_f = current_pc_integrity_deps(c)
    if pc_g:
        binding.global_deps = binding.global_deps | pc_g
    if pc_r:
        binding.role_deps = binding.role_deps | pc_r
    if pc_c:
        binding.call_deps = binding.call_deps | pc_c
    if pc_f:
        binding.field_deps = getattr(binding, "field_deps", frozenset()) | pc_f


def record_opinion_write(c, target_kind, key, expr, line_num=0):
    if target_kind == "field" and c.tried_changes:
        c.tried_changes[-1].append(key)
    if isinstance(expr, str):
        is_op = True
        src = expr
    else:
        lvl, pc_src, pc_ln = current_pc_integrity(c)
        is_op = (getattr(expr, "integrity", "verified") == "opinion") or (lvl == "opinion")
        src = (
            getattr(expr, "integrity_from", None)
            if getattr(expr, "integrity", "verified") == "opinion"
            else f"{pc_src or 'a model'} (line {pc_ln})"
        )
    if is_op:
        if target_kind == "global":
            c.opinion_globals.setdefault(key, (src or "a model", line_num))
        elif target_kind == "field":
            c.opinion_fields.setdefault(key, (src or "a model", line_num))
    elif target_kind == "field":
        if getattr(expr, "integrity", None) == "self-reported":
            c.self_reported_fields.setdefault(key, (expr.integrity_from or "a self-report", line_num))
        elif lvl == "self-reported":
            c.self_reported_fields.setdefault(key, (f"{pc_src or 'a self-report'} (line {pc_ln})", line_num))


def adjective_place(kind, mark):
    """Where a stored adjective is kept, as an opinion or a report about it is followed."""
    return kind, f"*is {mark}"


def record_membership_change(c, kind):
    """Which things of a kind there are is stored like a property of it, so that a count can carry an opinion."""
    record_state_change(c, (kind, "*things"))


def record_state_change(c, key, value=None):
    """Something that is stored for a kind, though it is no property of it, is changed here."""
    if not c.line:
        return
    record_opinion_write(c, "field", key, value, c.line.number)
    globals_, roles, calls, fields = current_pc_integrity_deps(c)
    if value is not None:
        globals_, roles = globals_ | value.global_deps, roles | value.role_deps
        calls, fields = calls | value.call_deps, fields | value.field_deps
    if globals_ or fields or calls:
        c.field_write_deps.append((key, globals_, fields, calls, c.line.number))
    owner = c.workout or c.verb
    if owner is not None:
        if roles:
            c.field_write_role_deps.append((owner, key, roles, c.line.number))
        if hasattr(owner, "written_fields_set"):
            owner.written_fields_set.add(key)
    if c.current_reaction_effects is not None:
        c.current_reaction_effects.written_fields_set.add(key)


def define_no_opinion_establish_rule(c, s):
    c.needs_block(s, False)
    for w in ("no", "model"):
        s.expect_word(w, teach="evidence")
    s.next()
    for w in ("opinion", "alone", "may", "establish"):
        s.expect_word(w, teach="evidence")
    s.eat_word("a", "an")
    K = c.read_kind(s)
    if s.peek().kind != "POS":
        s.fail(f'Write "{K.word}\'s <property>" after "establish".', s.peek(), teach="evidence")
    s.next()
    match = c.match_member(s, K.name)
    if match is None or match[0] not in K.fields:
        c.no_member(s, K.name)
    fname = match[0]
    for _ in range(match[1]):
        s.next()
    c.end(s)
    key = (K.name, fname)
    c.no_opinion_establish_rules[key] = (K.word, fname, s.line, s.line.text.strip())
    step = lambda env: None
    from .prover import SNoop
    step.sym = SNoop()
    return step


def stmt_establish(c, s):
    if "establish" in c.procs:
        s.fail(
            '"Establish" could mean your verb "establish" or establishing verified evidence.',
            s.toks[0],
            hint='Rename your verb "establish" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    c.needs_block(s, False)
    s.next()
    target = c.target(s)
    if target.target[0] not in ("var", "field"):
        s.fail_span(
            '"Establish" sets a property or variable directly, such as "Establish the customer\'s verified identity using the passport.".',
            target.span,
            teach="evidence",
        )
    if target.target[0] == "var":
        c.scope.find(target.target[1]).reads -= 1
    c.unread(target)
    s.expect_word(
        "using",
        hint='Write: Establish <target> using <evidence> [, confirmed by <actor>].',
        teach="evidence",
    )
    ev = c.expr(s)
    c.need(s, ev)
    confirmed_actor = None
    if s.eat_punct(","):
        s.expect_word("confirmed", hint='Write ", confirmed by <actor>".', teach="evidence")
        s.expect_word("by", hint='Write ", confirmed by <actor>".', teach="evidence")
        confirmed_actor = c.expr(s)
        c.need(s, confirmed_actor)
        if confirmed_actor.type not in c.kinds or c.kinds[confirmed_actor.type].is_record:
            s.fail_span(
                '"confirmed by" needs an actor thing, such as Alice.',
                confirmed_actor.span,
                teach="evidence",
            )
        if getattr(confirmed_actor, "integrity", None) == "opinion":
            s.fail_span(
                f'"{confirmed_actor.text}" comes from {confirmed_actor.integrity_from or "a model or judge"} (an opinion) and cannot confirm an establishment.',
                confirmed_actor.span,
                teach="evidence",
            )
        if (
            getattr(confirmed_actor, "global_deps", None)
            or getattr(confirmed_actor, "field_deps", None)
            or getattr(confirmed_actor, "role_deps", None)
            or getattr(confirmed_actor, "call_deps", None)
        ):
            c.opinion_actor_checks.append((
                c.workout or c.verb,
                confirmed_actor.text,
                confirmed_actor.global_deps,
                getattr(confirmed_actor, "field_deps", frozenset()),
                confirmed_actor.role_deps,
                confirmed_actor.call_deps,
                s.line,
                confirmed_actor.span,
            ))
    c.end(s)
    if confirmed_actor is not None:
        c.flow.confirm()

    from .compiler import (
        base, is_opt, is_verified_type, unwrap_verified, is_self_reported_type,
        unwrap_self_reported, cap, article,
    )
    want_raw = target.declared
    want_inner = unwrap_verified(want_raw)
    ev_inner = unwrap_self_reported(ev.type) if is_self_reported_type(ev.type) else unwrap_verified(ev.type)
    if not c.fits(ev_inner, want_inner):
        s.fail_span(
            f"{cap(target.text)} expects {c.describe(want_inner)}, but {ev.text} is {c.describe(ev.type)}.",
            ev.span,
            teach="fit",
        )
    if target.target[0] == "field":
        _, _, fname, K = target.target
        target_desc = f"{article(K.word)}'s {fname}"
    else:
        target_desc = target.text

    has_user_confirmed = bool(getattr(ev, "user_confirmed", False))
    if confirmed_actor is not None:
        in_actor = c.in_actor_scope > 0 or (c.verb is not None and getattr(c.verb, "needs_actor", False))
        if not in_actor and not has_user_confirmed:
            s.fail_span(
                '"confirmed by" requires an active actor ("Acting as ...:") or a confirmed user reply.',
                confirmed_actor.span,
                teach="evidence",
            )
        owner = c.workout or c.verb
        if owner is not None:
            owner.has_establish = True
        if c.current_reaction_effects is not None:
            c.current_reaction_effects.establishes.append((target_desc, s.line, False))
    else:
        pc_lvl, pc_src, pc_ln = current_pc_integrity(c)
        if pc_lvl in ("opinion", "self-reported"):
            where = f" (line {pc_ln})" if pc_ln else ""
            if pc_lvl == "opinion":
                message = (
                    f'This "Establish" runs inside a branch that depends on {pc_src or "a model"}\'s opinion{where}. '
                    'Add ", confirmed by <actor>" or verify outside the opinion branch.'
                )
            else:
                message = (
                    f'This "Establish" runs inside a branch that depends on {pc_src or "a self-report"}{where}. '
                    'A self-report alone cannot establish verified evidence; verify it or add ", confirmed by <actor>".'
                )
            s.fail_span(message, ev.span, teach="evidence")
        ev_int = getattr(ev, "integrity", "verified") or "verified"
        if ev_int == "opinion":
            src_desc = getattr(ev, "integrity_from", None) or "a model"
            s.fail_span(
                f'"{ev.text}" comes from {src_desc} (an opinion), not verified evidence. '
                f"A model's or judge's opinion alone cannot establish {target_desc}.",
                ev.span,
                teach="evidence",
            )
        if ev_int == "self-reported":
            src_desc = getattr(ev, "integrity_from", None) or "a person's report"
            s.fail_span(
                f'"{ev.text}" comes from {src_desc} (self-reported evidence), not verified evidence. '
                f'A self-report alone cannot establish {target_desc}; verify it or add ", confirmed by <actor>".',
                ev.span,
                teach="evidence",
            )
        if ev_int == "unverified" and not is_verified_type(ev.type):
            if is_verified_type(want_raw) and (ev.global_deps or ev.call_deps):
                c.unverified_establish_sources[len(c.establish_checks)] = ev.integrity_from or "an unchecked reply"
            else:
                s.fail_span(
                    f'"{ev.text}" is unverified input, not verified evidence. '
                    'Verify it through a contract that provides verified evidence, or add ", confirmed by <actor>".',
                    ev.span,
                    teach="evidence",
                )
        pc_g, pc_r, pc_c, pc_f = current_pc_integrity_deps(c)
        owner = c.workout or c.verb
        all_roles = ev.role_deps | pc_r
        if owner is not None:
            owner.has_establish = True
            owner.unconfirmed_establishes.append((target_desc, s.line))
            if all_roles:
                for rname in all_roles:
                    owner.opinion_roles.add(rname)
                    owner.opinion_role_info.setdefault(rname, (target_desc, s.line))
                    if is_verified_type(want_raw) and not is_verified_type(ev.type):
                        owner.unverified_roles.add(rname)
                        owner.unverified_role_info.setdefault(rname, (target_desc, s.line))
        if c.current_reaction_effects is not None:
            c.current_reaction_effects.establishes.append((target_desc, s.line, True))
        c.establish_checks.append((
            owner,
            target_desc,
            is_verified_type(want_raw) and not is_verified_type(ev.type),
            ev.text,
            ev.global_deps | pc_g,
            getattr(ev, "field_deps", frozenset()) | pc_f,
            all_roles,
            ev.call_deps | pc_c,
            s.line,
            ev.span,
        ))

    from .compiler import Expr
    ev, rc = c.wrap_for_refinement(s, ev, want_raw, s.line)
    wrapped = Expr(want_raw, ev.fn)
    wrapped.text = ev.text
    wrapped.span = ev.span
    wrapped.sym = ev.sym
    wrapped.bound = rc if rc is not None else ev.bound
    wrapped.literal = ev.literal
    wrapped.protected = ev.protected
    wrapped.protected_from = ev.protected_from
    wrapped.role_deps = ev.role_deps
    wrapped.global_deps = ev.global_deps
    wrapped.source_deps = ev.source_deps
    wrapped.call_deps = ev.call_deps
    wrapped.integrity = "verified"
    wrapped.integrity_from = None
    wrapped.field_deps = frozenset()
    wrapped.user_confirmed = has_user_confirmed
    assign_step = c.finish_assignment(s, target, wrapped, ev, allow_verified_establish=True)
    if confirmed_actor is None:
        def unconfirmed_step(env):
            if env.world.model_tainted:
                raise EnglishError(
                    'A model cannot establish verified evidence.',
                    s.line,
                    stage="run",
                    recoverable=True,
                    teach="evidence",
                )
            assign_step(env)

        unconfirmed_step.sym = getattr(assign_step, "sym", None)
        return unconfirmed_step
    afn = confirmed_actor.fn

    def checked_step(env):
        actor_val = alive(afn(env))
        if not has_user_confirmed:
            if env.world.model_tainted:
                raise EnglishError(
                    'A model cannot confirm "Establish ... confirmed by ...".',
                    s.line,
                    stage="run",
                    recoverable=True,
                    teach="evidence",
                )
            cur_actor = env.world.actor_stack[-1] if env.world.actor_stack else None
            if cur_actor is None or cur_actor is not actor_val:
                raise EnglishError(
                    f'{actor_val.name} is not the active actor confirming this establishment.',
                    s.line,
                    stage="run",
                    recoverable=True,
                    teach="evidence",
                )
        assign_step(env)

    checked_step.sym = getattr(assign_step, "sym", None)
    return checked_step


def _calls_by_caller(c):
    stamp = (len(getattr(c, "call_edges", ())), len(getattr(c, "integrity_call_sites", ())),
             len(getattr(c, "perform_call_sites", ())), len(getattr(c, "contract_call_sites", ())),
             sum(len(provider.verbs) + 1 for provider in c.providers.values()))
    kept = getattr(c, "_calls_by_caller", None)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    call_adj = {}
    for caller, callee, _, _ in getattr(c, "call_edges", ()):
        call_adj.setdefault(id(caller), []).append(callee)
    for caller, callee, _, _, _ in getattr(c, "integrity_call_sites", ()):
        if caller is not None:
            call_adj.setdefault(id(caller), []).append(callee)
    for caller, targets, _, _, _, _ in getattr(c, "perform_call_sites", ()):
        if caller is not None:
            for t in targets:
                call_adj.setdefault(id(caller), []).append(t)
    for caller, ckey, vname, _, _, _ in getattr(c, "contract_call_sites", ()):
        if caller is not None:
            for (_, pk), pval in c.providers.items():
                if pk == ckey and vname in pval.verbs:
                    call_adj.setdefault(id(caller), []).append(pval.verbs[vname])
    c._calls_by_caller = (stamp, call_adj)
    return call_adj


def _collect_reachable_procs(c, root_proc):
    seen = set()
    stack = [root_proc]
    out = []
    call_adj = _calls_by_caller(c)
    while stack:
        cur = stack.pop()
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        out.append(cur)
        for nxt in call_adj.get(id(cur), ()):
            if id(nxt) not in seen:
                stack.append(nxt)
    return out


def record_perform_call(c, targets, arguments, result, field, line):
    caller = c.workout or c.verb
    c.perform_call_sites.append((caller, targets, arguments, result, field, line))
    for target in targets:
        by_name = {param.name: argument for param, argument in zip(target.params, arguments)}
        c.integrity_call_sites.append((caller, target, by_name, line, result))


def check_integrity_graph(c, linting=False):
    from .compiler import Proc, is_verified_type
    in_order = c.program_order = ProgramOrder(c)
    opinion_globals = dict(c.opinion_globals)
    opinion_fields = c.opinion_fields.copy()
    unverified_globals = {}
    self_reported_globals = ByKind(c.opinion_fields.related, {
        ("field", key): found for key, found in c.self_reported_fields.items()})
    _outcomes.check_after_reactions(c, c.lint if linting else None)
    followed = _outcomes.follow_calls(c)
    outcomes, strict = _outcomes.settle_outcomes(c), _outcomes.guards_evidence(c)
    variables = {**c.globals.names, **outcomes}
    all_callables_by_id = c.callables_by_id()
    all_callables = list(all_callables_by_id.values())

    for entry in getattr(c, "field_set_opinion_checks", ()):
        fkey, target_desc, _, _, _, _, _, rdeps, _, line, _ = entry[:11]
        owner = entry[11] if len(entry) > 11 else None
        if fkey in c.no_opinion_establish_rules and owner is not None and rdeps:
            for rname in rdeps:
                owner.opinion_roles.add(rname)
                owner.opinion_role_info.setdefault(rname, (target_desc, line))

    for owner, actor_text, gdeps, fdeps, rdeps, cdeps, line, span in c.opinion_actor_checks:
        if owner is not None and rdeps:
            for rname in rdeps:
                owner.opinion_roles.add(rname)
                owner.opinion_role_info.setdefault(rname, ("an actor", line))

    for proc, pc_src, pc_ln, call_line, vtok in getattr(c, "pc_opinion_calls", ()):
        for rproc in _collect_reachable_procs(c, proc):
            for gslot in getattr(rproc, "written_globals_set", ()):
                opinion_globals.setdefault(gslot, (f"{pc_src or 'an opinion'} (line {pc_ln})", call_line.number))
            for fkey in getattr(rproc, "written_fields_set", ()):
                opinion_fields.setdefault(fkey, (f"{pc_src or 'an opinion'} (line {pc_ln})", call_line.number))

    for proc, pc_src, pc_ln, call_line, vtok in getattr(c, "pc_self_reported_calls", ()):
        for rproc in _collect_reachable_procs(c, proc):
            for gslot in getattr(rproc, "written_globals_set", ()):
                self_reported_globals.setdefault(gslot, (pc_src or "a self-report", call_line.number))
            for fkey in getattr(rproc, "written_fields_set", ()):
                self_reported_globals.setdefault(("field", fkey), (pc_src or "a self-report", call_line.number))

    def _callable_opinion(cid):
        if isinstance(cid, tuple) and len(cid) == 3 and cid[0] == "contract":
            return _provider_verb_opinion(cid[1], cid[2])
        if isinstance(cid, tuple) and len(cid) == 3 and cid[0] == "contract-workout":
            return _provider_workout_opinion(cid[1], cid[2])
        if isinstance(cid, tuple) and len(cid) == 2 and cid[0] == "explain":
            callee = all_callables_by_id.get(cid[1])
            if callee is None:
                return None
            if getattr(callee, "explain_integrity", "verified") == "opinion":
                return getattr(callee, "explain_integrity_from", None) or (
                    callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
                )
            if getattr(callee, "returns_integrity", "verified") == "opinion":
                return getattr(callee, "returns_integrity_from", None) or (
                    callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
                )
            for dep in in_order(getattr(callee, "explain_global_deps", set()) | getattr(callee, "result_global_deps", set())):
                if dep in opinion_globals:
                    return opinion_globals[dep][0]
            for fdep in in_order(getattr(callee, "explain_field_deps", set()) | getattr(callee, "result_field_deps", set())):
                if fdep in opinion_fields:
                    return opinion_fields[fdep][0]
            return None
        callee = all_callables_by_id.get(cid)
        if callee is None:
            return None
        if getattr(callee, "returns_integrity", "verified") == "opinion":
            return getattr(callee, "returns_integrity_from", None) or (
                callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
            )
        for dep in in_order(getattr(callee, "result_global_deps", ())):
            if dep in opinion_globals:
                return opinion_globals[dep][0]
        for fdep in in_order(getattr(callee, "result_field_deps", ())):
            if fdep in opinion_fields:
                return opinion_fields[fdep][0]
        return None

    def _callable_unverified(cid):
        callee = all_callables_by_id.get(cid)
        if callee is None:
            return None
        ret_t = getattr(callee, "return_type", None) if isinstance(callee, Proc) else getattr(callee, "type", None)
        if ret_t is not None and is_verified_type(ret_t):
            return None
        if getattr(callee, "returns_integrity", "verified") == "unverified":
            return getattr(callee, "returns_integrity_from", None) or (
                callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
            )
        for dep in in_order(getattr(callee, "result_global_deps", ())):
            if dep in unverified_globals:
                return unverified_globals[dep]
        return None

    def _callable_self_reported(cid):
        callee = all_callables_by_id.get(cid)
        if callee is None:
            return None
        if getattr(callee, "returns_integrity", "verified") == "self-reported":
            return getattr(callee, "returns_integrity_from", None) or (
                callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
            )
        for dep in in_order(getattr(callee, "result_global_deps", ())):
            if dep in self_reported_globals:
                return self_reported_globals[dep][0]
        for fdep in in_order(getattr(callee, "result_field_deps", ())):
            if ("field", fdep) in self_reported_globals:
                return self_reported_globals[("field", fdep)][0]
        return None

    for slot, b in variables.items():
        if getattr(b, "integrity", "verified") == "opinion":
            opinion_globals.setdefault(slot, (b.integrity_from or b.name, 0))
        elif getattr(b, "integrity", "verified") == "unverified":
            unverified_globals.setdefault(slot, b.integrity_from or b.name)
        elif getattr(b, "integrity", "verified") == "self-reported":
            self_reported_globals.setdefault(slot, (b.integrity_from or b.name, 0))

    def _provider_verb_opinion(ckey, vname):
        for (_, pk), pval in c.providers.items():
            if pk != ckey or vname not in pval.verbs:
                continue
            impl = pval.verbs[vname]
            op = _callable_opinion(id(impl))
            if op is not None:
                return op
        return None

    def _provider_workout_opinion(ckey, wname):
        for (_, pk), pval in c.providers.items():
            if pk != ckey or wname not in pval.workouts:
                continue
            impl = pval.workouts[wname]
            op = _callable_opinion(id(impl))
            if op is not None:
                return op
        return None

    def _find_opinion(gdeps, fdeps, cdeps):
        for dep in in_order(gdeps):
            if dep in opinion_globals:
                return opinion_globals[dep][0]
        for fd in in_order(fdeps):
            if fd in opinion_fields:
                return opinion_fields[fd][0]
        for cid in in_order(cdeps):
            found = _callable_opinion(cid)
            if found is not None:
                return found
        return None

    def _find_self_reported(gdeps, fdeps, cdeps):
        for dep in in_order(gdeps):
            if dep in self_reported_globals:
                return self_reported_globals[dep][0]
        for fd in in_order(fdeps):
            if ("field", fd) in self_reported_globals:
                return self_reported_globals[("field", fd)][0]
        for cid in in_order(cdeps):
            found = _callable_self_reported(cid)
            if found is not None:
                return found
        return None

    changed = True
    while changed:
        changed = False
        for place, told in followed.items():
            if place not in self_reported_globals:
                reported = next((found for deps in told if (found := _find_self_reported(*deps))), None)
                if reported is not None:
                    self_reported_globals[place] = (reported, 0)
                    changed = True
            known, key = (opinion_fields, place[1]) if place[0] == "field" else (opinion_globals, place)
            if strict and not (known.has(key) if known is opinion_fields else key in known):
                judged = next((found for deps in told if (found := _find_opinion(*deps))), None)
                if judged is not None:
                    known[key] = (judged, 0)
                    changed = True
        for slot, b in variables.items():
            if slot not in opinion_globals and (strict or slot not in outcomes):
                found = None
                for dep in in_order(b.global_deps):
                    if dep in opinion_globals:
                        found = opinion_globals[dep][0]
                        break
                if found is None:
                    for fdep in in_order(getattr(b, "field_deps", ())):
                        if fdep in opinion_fields:
                            found = opinion_fields[fdep][0]
                            break
                if found is None:
                    for cid in in_order(b.call_deps):
                        found = _callable_opinion(cid)
                        if found is not None:
                            break
                if found is not None:
                    opinion_globals[slot] = (_outcomes.said_of_outcome(slot, found), 0)
                    changed = True
            if slot not in unverified_globals and slot not in opinion_globals:
                ufound = None
                for dep in in_order(b.global_deps):
                    if dep in unverified_globals:
                        ufound = unverified_globals[dep]
                        break
                if ufound is None:
                    for cid in in_order(b.call_deps):
                        ufound = _callable_unverified(cid)
                        if ufound is not None:
                            break
                if ufound is not None:
                    unverified_globals[slot] = ufound
                    changed = True
            if slot not in self_reported_globals:
                reported = None
                for dep in in_order(b.global_deps):
                    if dep in self_reported_globals:
                        reported = self_reported_globals[dep][0]
                        break
                if reported is None:
                    for fdep in in_order(getattr(b, "field_deps", ())):
                        if ("field", fdep) in self_reported_globals:
                            reported = self_reported_globals[("field", fdep)][0]
                            break
                if reported is None:
                    for cid in in_order(b.call_deps):
                        reported = _callable_self_reported(cid)
                        if reported is not None:
                            break
                if reported is not None:
                    self_reported_globals[slot] = (_outcomes.said_of_outcome(slot, reported), 0)
                    changed = True
        for relation in (each for group in c.relations.values() for each in group):
            if relation.key not in opinion_globals:
                found = next((opinion_globals[dep][0] for dep in in_order(relation.global_deps) if dep in opinion_globals), None)
                found = found or next((opinion_fields[dep][0] for dep in in_order(relation.field_deps) if dep in opinion_fields), None)
                found = found or next((source for cid in in_order(relation.call_deps) if (source := _callable_opinion(cid))), None)
                if found:
                    opinion_globals[relation.key] = (found, 0)
                    changed = True
            if relation.key not in self_reported_globals:
                found = next((self_reported_globals[dep][0] for dep in in_order(relation.global_deps) if dep in self_reported_globals), None)
                found = found or next((self_reported_globals[("field", dep)][0] for dep in in_order(relation.field_deps)
                                       if ("field", dep) in self_reported_globals), None)
                found = found or next((source for cid in in_order(relation.call_deps) if (source := _callable_self_reported(cid))), None)
                if found:
                    self_reported_globals[relation.key] = (found, 0)
                    changed = True
        for caller in all_callables:
            if getattr(caller, "returns_integrity", "verified") != "opinion":
                found = None
                for dep in in_order(getattr(caller, "result_global_deps", ())):
                    if dep in opinion_globals:
                        found = opinion_globals[dep][0]
                        break
                if found is None:
                    for fdep in in_order(getattr(caller, "result_field_deps", ())):
                        if fdep in opinion_fields:
                            found = opinion_fields[fdep][0]
                            break
                if found is None:
                    for cid in in_order(getattr(caller, "result_call_deps", ())):
                        found = _callable_opinion(cid)
                        if found is not None:
                            break
                if found is not None:
                    caller.returns_integrity = "opinion"
                    caller.returns_integrity_from = caller.returns_integrity_from or found
                    changed = True
            if getattr(caller, "returns_integrity", "verified") == "verified":
                ufound = None
                for dep in in_order(getattr(caller, "result_global_deps", ())):
                    if dep in unverified_globals:
                        ufound = unverified_globals[dep]
                        break
                if ufound is None:
                    for cid in in_order(getattr(caller, "result_call_deps", ())):
                        ufound = _callable_unverified(cid)
                        if ufound is not None:
                            break
                if ufound is not None:
                    caller.returns_integrity = "unverified"
                    caller.returns_integrity_from = caller.returns_integrity_from or ufound
                    changed = True
            if getattr(caller, "returns_integrity", "verified") not in ("opinion", "unverified", "self-reported"):
                reported = None
                for dep in in_order(getattr(caller, "result_global_deps", ())):
                    if dep in self_reported_globals:
                        reported = self_reported_globals[dep][0]
                        break
                if reported is None:
                    for cid in in_order(getattr(caller, "result_call_deps", ())):
                        reported = _callable_self_reported(cid)
                        if reported is not None:
                            break
                if reported is not None:
                    caller.returns_integrity = "self-reported"
                    caller.returns_integrity_from = caller.returns_integrity_from or reported
                    changed = True
            for cid in list(getattr(caller, "result_call_deps", ())):
                callee = all_callables_by_id.get(cid)
                if callee is None:
                    continue
                cfdeps = getattr(callee, "result_field_deps", set())
                if cfdeps - getattr(caller, "result_field_deps", set()):
                    caller.result_field_deps.update(cfdeps)
                    changed = True
        for caller, callee, arg_info, call_line, ret_binding in c.integrity_call_sites:
            callee_op_roles = getattr(callee, "opinion_roles", ())
            callee_unv_roles = getattr(callee, "unverified_roles", ())
            callee_res_roles = getattr(callee, "result_depends_on_roles", ())
            returned_report = None
            returned_unverified = False
            for result_role, result_arg in arg_info.items():
                if result_role not in callee_res_roles:
                    continue
                result_integrity, result_source, _, _, result_globals, result_fields, result_calls = result_arg
                if result_integrity == "unverified":
                    returned_unverified = True
                elif result_integrity == "self-reported":
                    returned_report = result_source
                if returned_report is None:
                    returned_report = next((self_reported_globals[dep][0] for dep in in_order(result_globals) if dep in self_reported_globals), None)
                if returned_report is None:
                    returned_report = next((self_reported_globals[("field", dep)][0] for dep in in_order(result_fields) if ("field", dep) in self_reported_globals), None)
                if returned_report is None:
                    returned_report = next((source for cid in in_order(result_calls) if (source := _callable_self_reported(cid)) is not None), None)
            if getattr(callee, "may_fail_from_opinion", False) and caller is not None and not getattr(caller, "may_fail_from_opinion", False):
                caller.may_fail_from_opinion = True
                changed = True
            for pname, (aint, afrom, rdeps, _, gdeps, fdeps, cdeps) in arg_info.items():
                arg_op = afrom if aint == "opinion" else None
                if arg_op is None:
                    for dep in in_order(gdeps):
                        if dep in opinion_globals:
                            arg_op = opinion_globals[dep][0]
                            break
                if arg_op is None:
                    for fdep in in_order(fdeps):
                        if fdep in opinion_fields:
                            arg_op = opinion_fields[fdep][0]
                            break
                if arg_op is None:
                    for cid in in_order(cdeps):
                        arg_op = _callable_opinion(cid)
                        if arg_op is not None:
                            break
                if caller is not None and pname in callee_op_roles:
                    info = callee.opinion_role_info.get(pname, ("a verified target", call_line))
                    for r in rdeps:
                        if r not in caller.opinion_roles:
                            caller.opinion_roles.add(r)
                            caller.opinion_role_info[r] = info
                            changed = True
                if caller is not None and pname in callee_unv_roles:
                    uinfo = callee.unverified_role_info.get(pname, ("a verified target", call_line))
                    for r in rdeps:
                        if r not in caller.unverified_roles:
                            caller.unverified_roles.add(r)
                            caller.unverified_role_info[r] = uinfo
                            changed = True
                if pname in callee_res_roles:
                    if ret_binding is not None:
                        if arg_op is not None and getattr(ret_binding, "integrity", "verified") != "opinion":
                            ret_binding.integrity = "opinion"
                            ret_binding.integrity_from = ret_binding.integrity_from or arg_op
                            changed = True
                        elif returned_report is not None and not returned_unverified and getattr(ret_binding, "integrity", "verified") not in ("opinion", "self-reported"):
                            ret_binding.integrity = "self-reported"
                            ret_binding.integrity_from = returned_report
                            if ret_binding.slot in c.globals.names:
                                self_reported_globals[ret_binding.slot] = (returned_report, call_line.number)
                                unverified_globals.pop(ret_binding.slot, None)
                            changed = True
                        if fdeps - getattr(ret_binding, "field_deps", frozenset()):
                            ret_binding.field_deps = getattr(ret_binding, "field_deps", frozenset()) | fdeps
                            changed = True
                    if caller is not None and id(callee) in getattr(caller, "result_call_deps", ()):
                        if arg_op is not None and getattr(caller, "returns_integrity", "verified") != "opinion":
                            caller.returns_integrity = "opinion"
                            caller.returns_integrity_from = caller.returns_integrity_from or arg_op
                            changed = True
                        elif returned_report is not None and not returned_unverified and getattr(caller, "returns_integrity", "verified") not in ("opinion", "unverified", "self-reported"):
                            caller.returns_integrity = "self-reported"
                            caller.returns_integrity_from = caller.returns_integrity_from or returned_report
                            changed = True
                        if fdeps - getattr(caller, "result_field_deps", set()):
                            caller.result_field_deps.update(fdeps)
                            changed = True
        for caller, ckey, vname, ret_binding, set_fkey, call_line in getattr(c, "contract_call_sites", ()):
            op = _provider_verb_opinion(ckey, vname)
            if op is not None:
                if ret_binding is not None:
                    if getattr(ret_binding, "integrity", "verified") != "opinion":
                        ret_binding.integrity = "opinion"
                        ret_binding.integrity_from = ret_binding.integrity_from or op
                        changed = True
                    if ret_binding.slot in c.globals.names and ret_binding.slot not in opinion_globals:
                        opinion_globals[ret_binding.slot] = (op, call_line.number)
                        changed = True
                if set_fkey is not None and not opinion_fields.has(set_fkey):
                    opinion_fields[set_fkey] = (op, call_line.number)
                    changed = True
        for caller, ckey, wname, target_expr, call_line in getattr(c, "contract_workout_call_sites", ()):
            op = _provider_workout_opinion(ckey, wname)
            if op is not None:
                if target_expr is not None and getattr(target_expr, "integrity", "verified") != "opinion":
                    target_expr.integrity = "opinion"
                    target_expr.integrity_from = target_expr.integrity_from or op
                    changed = True
                if caller is not None and getattr(caller, "returns_integrity", "verified") != "opinion":
                    caller.returns_integrity = "opinion"
                    caller.returns_integrity_from = caller.returns_integrity_from or op
                    changed = True
        for caller, targets, arg_list, ret_binding, set_fkey, call_line in getattr(c, "perform_call_sites", ()):
            for tgt in targets:
                op = _callable_opinion(id(tgt))
                if op is not None:
                    if ret_binding is not None:
                        if getattr(ret_binding, "integrity", "verified") != "opinion":
                            ret_binding.integrity = "opinion"
                            ret_binding.integrity_from = ret_binding.integrity_from or op
                            changed = True
                        if ret_binding.slot in c.globals.names and ret_binding.slot not in opinion_globals:
                            opinion_globals[ret_binding.slot] = (op, call_line.number)
                            changed = True
                    if set_fkey is not None and not opinion_fields.has(set_fkey):
                        opinion_fields[set_fkey] = (op, call_line.number)
                        changed = True
                if caller is not None:
                    for idx_a, (aint, afrom, rdeps, _, gdeps, fdeps, cdeps) in enumerate(arg_list):
                        if idx_a < len(tgt.params) and tgt.params[idx_a].name in getattr(tgt, "opinion_roles", ()):
                            info = tgt.opinion_role_info.get(tgt.params[idx_a].name, ("a verified target", call_line))
                            for r in rdeps:
                                if r not in caller.opinion_roles:
                                    caller.opinion_roles.add(r)
                                    caller.opinion_role_info[r] = info
                                    changed = True
        for fkey, gdeps, fdeps, cdeps, ln in getattr(c, "field_write_deps", ()):
            if not self_reported_globals.has(("field", fkey)):
                report = _find_self_reported(gdeps, fdeps, cdeps)
                if report is not None:
                    self_reported_globals[("field", fkey)] = (report, ln)
                    changed = True
            if opinion_fields.has(fkey):
                continue
            found = None
            for dep in in_order(gdeps):
                if dep in opinion_globals:
                    found = opinion_globals[dep][0]
                    break
            if found is None:
                for fd in in_order(fdeps):
                    if fd in opinion_fields:
                        found = opinion_fields[fd][0]
                        break
            if found is None:
                for cid in in_order(cdeps):
                    found = _callable_opinion(cid)
                    if found is not None:
                        break
            if found is not None:
                opinion_fields[fkey] = (found, ln)
                c.opinion_mutated_kinds.setdefault(fkey[0], (found, ln))
                changed = True
        g_wroles = {}
        for ow, gslot, rdeps, ln in getattr(c, "global_write_role_deps", ()):
            for r in rdeps:
                g_wroles.setdefault((id(ow), r), []).append((gslot, ln))
        f_wroles = {}
        for ow, fkey, rdeps, ln in getattr(c, "field_write_role_deps", ()):
            for r in rdeps:
                f_wroles.setdefault((id(ow), r), []).append((fkey, ln))
        for caller, callee, arg_info, call_line, _ in c.integrity_call_sites:
            for pname, (aint, afrom, rdeps, _, gdeps, fdeps, cdeps) in arg_info.items():
                arg_op = afrom if aint == "opinion" else None
                if arg_op is None:
                    for dep in in_order(gdeps):
                        if dep in opinion_globals:
                            arg_op = opinion_globals[dep][0]
                            break
                if arg_op is None:
                    for fd in in_order(fdeps):
                        if fd in opinion_fields:
                            arg_op = opinion_fields[fd][0]
                            break
                if arg_op is None:
                    for cid in in_order(cdeps):
                        arg_op = _callable_opinion(cid)
                        if arg_op is not None:
                            break
                if arg_op is not None:
                    for gslot, ln in g_wroles.get((id(callee), pname), ()):
                        if gslot not in opinion_globals:
                            opinion_globals[gslot] = (arg_op, ln)
                            changed = True
                    for fkey, ln in f_wroles.get((id(callee), pname), ()):
                        if not opinion_fields.has(fkey):
                            opinion_fields[fkey] = (arg_op, ln)
                            c.opinion_mutated_kinds.setdefault(fkey[0], (arg_op, ln))
                            changed = True
                else:
                    arg_report = afrom if aint == "self-reported" else _find_self_reported(gdeps, fdeps, cdeps)
                    if arg_report is not None:
                        for gslot, ln in g_wroles.get((id(callee), pname), ()):
                            if gslot not in self_reported_globals:
                                self_reported_globals[gslot] = (arg_report, ln)
                                changed = True
                        for fkey, ln in f_wroles.get((id(callee), pname), ()):
                            if not self_reported_globals.has(("field", fkey)):
                                self_reported_globals[("field", fkey)] = (arg_report, ln)
                                changed = True
                    if caller is not None and rdeps:
                        for gslot, ln in g_wroles.get((id(callee), pname), ()):
                            if not any(x[0] is caller and x[1] == gslot and rdeps <= x[2] for x in c.global_write_role_deps):
                                c.global_write_role_deps.append((caller, gslot, rdeps, ln))
                                changed = True
                        for fkey, ln in f_wroles.get((id(callee), pname), ()):
                            if not any(x[0] is caller and x[1] == fkey and rdeps <= x[2] for x in c.field_write_role_deps):
                                c.field_write_role_deps.append((caller, fkey, rdeps, ln))
                                changed = True
        for fkey, (fsrc, fln) in opinion_fields.items():
            c.opinion_mutated_kinds.setdefault(fkey[0], (fsrc, fln))

    c.opinion_globals.update(opinion_globals)
    c.opinion_fields.update(opinion_fields)
    errors = []

    def _find_unverified(gdeps, cdeps):
        for dep in in_order(gdeps):
            if dep in unverified_globals:
                return unverified_globals[dep]
        for cid in in_order(cdeps):
            found = _callable_unverified(cid)
            if found is not None:
                return found
        return None

    for index, check in enumerate(c.establish_checks):
        owner, target_desc, is_ver_target, ev_text, gdeps, fdeps, rdeps, cdeps, line, span = check
        op_src = _find_opinion(gdeps, fdeps, cdeps)
        if op_src is not None:
            col = span[0] if span else (line.indent if line else 0)
            width = max(1, span[1] - span[0]) if span else 1
            errors.append(EnglishError(
                f'"{ev_text}" depends on {op_src} (an opinion), not verified evidence. '
                f"A model's or judge's opinion alone cannot establish {target_desc}.",
                line, col, width, teach="evidence",
            ))
            continue
        if is_ver_target:
            report_src = _find_self_reported(gdeps, fdeps, cdeps)
            unv_src = _find_unverified(gdeps, cdeps) or c.unverified_establish_sources.get(index)
            if report_src is not None:
                col = span[0] if span else (line.indent if line else 0)
                width = max(1, span[1] - span[0]) if span else 1
                errors.append(EnglishError(
                    f'This decision depends on {report_src} (self-reported evidence), not verified evidence. '
                    'Verify it or add ", confirmed by <actor>".',
                    line, col, width, teach="evidence",
                ))
            elif unv_src is not None:
                col = span[0] if span else (line.indent if line else 0)
                width = max(1, span[1] - span[0]) if span else 1
                errors.append(EnglishError(
                    f'"{ev_text}" comes from {unv_src} (unverified input), not verified evidence. '
                    'Verify it through a contract that provides verified evidence, or add ", confirmed by <actor>".',
                    line, col, width, teach="evidence",
                ))

    for entry in getattr(c, "field_set_opinion_checks", ()):
        fkey, target_desc, ev_text, direct_op, direct_src, gdeps, fdeps, rdeps, cdeps, line, span = entry[:11]
        if fkey not in c.no_opinion_establish_rules:
            continue
        op_src = direct_src if direct_op else _find_opinion(gdeps, fdeps, cdeps)
        if op_src is not None:
            col = span[0] if span else (line.indent if line else 0)
            width = max(1, span[1] - span[0]) if span else 1
            errors.append(EnglishError(
                f'"{ev_text}" comes from {op_src} (an opinion), and the program says '
                f'"{c.no_opinion_establish_rules[fkey][3]}"',
                line, col, width, teach="evidence", hint=_marks.NOT_AN_OPINION.format(target_desc),
            ))

    for caller, ckey, vname, ret_binding, set_fkey, call_line in getattr(c, "contract_call_sites", ()):
        if set_fkey is not None and set_fkey in c.no_opinion_establish_rules:
            op = _provider_verb_opinion(ckey, vname)
            if op is not None:
                errors.append(EnglishError(
                    f'"{vname}" gives {op} (an opinion), and the program says '
                    f'"{c.no_opinion_establish_rules[set_fkey][3]}"',
                    call_line, call_line.indent, max(1, len(call_line.text.strip())), teach="evidence",
                    hint=_marks.NOT_AN_OPINION.format("it"),
                ))

    for caller, targets, arg_list, ret_binding, set_fkey, call_line in getattr(c, "perform_call_sites", ()):
        for tgt in targets:
            if set_fkey is not None and set_fkey in c.no_opinion_establish_rules:
                op = _callable_opinion(id(tgt))
                if op is not None:
                    errors.append(EnglishError(
                        f'"{tgt.verb}" gives {op} (an opinion), and the program says '
                        f'"{c.no_opinion_establish_rules[set_fkey][3]}"',
                        call_line, call_line.indent, max(1, len(call_line.text.strip())), teach="evidence",
                        hint=_marks.NOT_AN_OPINION.format("it"),
                    ))

    for owner, actor_text, gdeps, fdeps, rdeps, cdeps, line, span in c.opinion_actor_checks:
        op_src = _find_opinion(gdeps, fdeps, cdeps)
        if op_src is not None:
            col = span[0] if span else (line.indent if line else 0)
            width = max(1, span[1] - span[0]) if span else 1
            errors.append(EnglishError(
                f'"{actor_text}" depends on {op_src} (an opinion) and cannot be used as an actor.',
                line, col, width, teach="evidence",
            ))

    for caller, callee, arg_info, call_line, _ in c.integrity_call_sites:
        cname = callee.verb if isinstance(callee, Proc) else f"the {callee.name}"
        for pname, (aint, afrom, rdeps, span, gdeps, fdeps, cdeps) in arg_info.items():
            if pname in getattr(callee, "opinion_roles", ()):
                op_src = afrom if aint == "opinion" else _find_opinion(gdeps, fdeps, cdeps)
                if op_src is not None:
                    target_desc, _ = callee.opinion_role_info.get(pname, ("a verified target", call_line))
                    col = span[0] if span else (call_line.indent if call_line else 0)
                    width = max(1, span[1] - span[0]) if span else 1
                    errors.append(EnglishError(
                        f'You cannot pass an opinion ({op_src}) to "{cname}", because it uses "{pname}" to establish {target_desc}.',
                        call_line, col, width, teach="evidence",
                    ))
                    continue
            if pname in getattr(callee, "unverified_roles", ()):
                unv_src = afrom if aint == "unverified" else _find_unverified(gdeps, cdeps)
                report_src = afrom if aint == "self-reported" else _find_self_reported(gdeps, fdeps, cdeps)
                target_desc, _ = callee.unverified_role_info.get(pname, ("a verified target", call_line))
                col = span[0] if span else (call_line.indent if call_line else 0)
                width = max(1, span[1] - span[0]) if span else 1
                if report_src is not None:
                    errors.append(EnglishError(
                        f'You cannot pass self-reported evidence ({report_src}) to "{cname}", because it uses "{pname}" to establish {target_desc}.',
                        call_line, col, width, teach="evidence",
                    ))
                elif unv_src is not None:
                    errors.append(EnglishError(
                        f'You cannot pass unverified input ({unv_src}) to "{cname}", because it uses "{pname}" to establish {target_desc}.',
                        call_line, col, width, teach="evidence",
                    ))

    for proc, pc_src, pc_ln, call_line, vtok in getattr(c, "pc_opinion_calls", ()):
        for rproc in _collect_reachable_procs(c, proc):
            for tdesc, est_ln in getattr(rproc, "unconfirmed_establishes", ()):
                errors.append(EnglishError(
                    f'Calling "{proc.verb}" inside a branch that depends on {pc_src or "an opinion"} (line {pc_ln}) '
                    f'cannot establish {tdesc} without ", confirmed by <actor>".',
                    call_line, vtok.col, max(1, len(vtok.text)), teach="evidence",
                ))
                break
            for fkey in getattr(rproc, "written_fields_set", ()):
                if fkey in c.no_opinion_establish_rules:
                    rule_txt = c.no_opinion_establish_rules[fkey][3]
                    errors.append(EnglishError(
                        f'Calling "{proc.verb}" inside a branch that depends on {pc_src or "an opinion"} (line {pc_ln}) '
                        f'violates "{rule_txt}".',
                        call_line, vtok.col, max(1, len(vtok.text)), teach="evidence",
                    ))
                    break

    for proc, pc_src, pc_ln, call_line, vtok in getattr(c, "pc_self_reported_calls", ()):
        for rproc in _collect_reachable_procs(c, proc):
            for target_desc, est_ln in getattr(rproc, "unconfirmed_establishes", ()):
                errors.append(EnglishError(
                    f'Calling "{proc.verb}" inside a branch that depends on {pc_src or "a self-report"} (line {pc_ln}) cannot establish {target_desc} without ", confirmed by <actor>".',
                    call_line, vtok.col, max(1, len(vtok.text)), teach="evidence",
                ))
                break

    ran = [(targets, deps, f'Calling "{getattr(targets[0], "verb", "this")}" here depends on', line)
           for _, targets, deps, _, _, _, line, _ in c.e5_pc_call_sites if targets]
    ran += [((body,), deps, "This reaction runs because of", line) for body, deps, line in _outcomes.reactions_set_off(c)]
    for targets, (globals_, _, called, fields), why, line in ran:
        report = _find_self_reported(globals_, fields, called)
        found = report and next((each for target in targets for proc in _collect_reachable_procs(c, target)
                                 for each in getattr(proc, "unconfirmed_establishes", ())), None)
        if found:
            errors.append(EnglishError(
                f'{why} {report} (self-reported evidence), so it cannot establish {found[0]} without '
                '", confirmed by <actor>".', line, line.indent, max(1, len(line.text.strip())), teach="evidence",
            ))

    for called_procs, fails_establishes, fails_policy_writes in getattr(c, "try_opinion_calls", ()):
        op_fail_proc = None
        for cp in called_procs:
            for rproc in _collect_reachable_procs(c, cp):
                if getattr(rproc, "may_fail_from_opinion", False):
                    op_fail_proc = cp
                    break
            if op_fail_proc is not None:
                break
        if op_fail_proc is not None:
            for tdesc, est_line in fails_establishes:
                errors.append(EnglishError(
                    f'This "Establish" runs in "If that fails:" after "{op_fail_proc.verb}" may fail based on an opinion. '
                    'Add ", confirmed by <actor>" or verify outside the failure handler.',
                    est_line, est_line.indent, max(1, len(est_line.text.strip())), teach="evidence",
                ))
            for fkey, tdesc, wline in fails_policy_writes:
                if fkey in c.no_opinion_establish_rules:
                    errors.append(EnglishError(
                        f'This change to {tdesc} runs in "If that fails:" after "{op_fail_proc.verb}" may fail based on an opinion, '
                        f'which violates "{c.no_opinion_establish_rules[fkey][3]}".',
                        wline, wline.indent, max(1, len(wline.text.strip())), teach="evidence",
                    ))

    for kind_key, rx_eff, trig_adjs in getattr(c, "reaction_integrity_records", ()):
        op_trigger_src = c.opinion_mutated_kinds.get(kind_key) or next(
            (source for kind, source in c.opinion_mutated_kinds.items()
             if c.is_subkind(kind, kind_key) or c.is_subkind(kind_key, kind)), None)
        if op_trigger_src is None:
            for adj in trig_adjs:
                if getattr(adj, "integrity", "verified") == "opinion":
                    op_trigger_src = (getattr(adj, "integrity_from", None) or adj.name, 0)
                    break
                found = _find_opinion(
                    getattr(adj, "global_deps", ()),
                    getattr(adj, "field_deps", ()),
                    getattr(adj, "call_deps", ()),
                )
                if found is not None:
                    op_trigger_src = (found, 0)
                    break
        if op_trigger_src is None:
            continue
        rx_est = list(getattr(rx_eff, "establishes", ()))
        rx_written = set(getattr(rx_eff, "written_fields_set", ()))
        for cp, _ in getattr(rx_eff, "called_procs", ()):
            for rp in _collect_reachable_procs(c, cp):
                for td, eln in getattr(rp, "unconfirmed_establishes", ()):
                    rx_est.append((td, eln, True))
                rx_written.update(getattr(rp, "written_fields_set", ()))
        for td, eln, unconf in rx_est:
            if unconf:
                errors.append(EnglishError(
                    f'A reaction triggered by {op_trigger_src[0]} (an opinion) cannot establish {td} without ", confirmed by <actor>".',
                    eln, eln.indent, max(1, len(eln.text.strip())), teach="evidence",
                ))
        for fkey in in_order(rx_written):
            if fkey in c.no_opinion_establish_rules:
                rline = rx_eff.line
                errors.append(EnglishError(
                    f'A reaction triggered by {op_trigger_src[0]} (an opinion) violates "{c.no_opinion_establish_rules[fkey][3]}".',
                    rline, rline.indent, max(1, len(rline.text.strip())), teach="evidence",
                ))

    for prov_name, cword, member, impl, tok, decl_line in c.contract_integrity_checks:
        op_src = None
        if getattr(impl, "returns_integrity", "verified") == "opinion":
            op_src = getattr(impl, "returns_integrity_from", None) or "a model or judge"
        else:
            op_src = _find_opinion(
                getattr(impl, "result_global_deps", ()),
                getattr(impl, "result_field_deps", ()),
                getattr(impl, "result_call_deps", ()),
            )
        if op_src is not None:
            err_line = impl.line or decl_line
            errors.append(EnglishError(
                f'{prov_name} does not fulfill {cword}: "{member.name}" promises verified evidence, '
                f'but it returns an opinion ({op_src}).',
                err_line, err_line.indent, max(1, len(err_line.text.strip())), teach="evidence",
            ))

    for proc in getattr(c, "chapter_verified_verbs", ()):
        op_src = None
        if getattr(proc, "returns_integrity", "verified") == "opinion":
            op_src = getattr(proc, "returns_integrity_from", None) or "a model or judge"
        else:
            op_src = _find_opinion(
                getattr(proc, "result_global_deps", ()),
                getattr(proc, "result_field_deps", ()),
                getattr(proc, "result_call_deps", ()),
            )
        if op_src is not None:
            err_line = proc.line
            errors.append(EnglishError(
                f'"{proc.verb}" promises verified evidence, but it returns an opinion ({op_src}).',
                err_line, err_line.indent, max(1, len(err_line.text.strip())), teach="evidence",
            ))

    if errors:
        if linting and c.lint is not None:
            for err in errors:
                c.lint.add(err, "error")
        else:
            raise errors[0]
