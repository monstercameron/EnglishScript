from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

from ._reasons import fullest
from .lexer import EnglishError
from .runtime import Env, RecordValue, Thing, fmt
from . import solver as es_solver


EXPLANATION_KIND = "\0explanation"
EXTERNAL_FORBIDDEN_CATS = frozenset(("web", "files", "model", "judge", "user"))


def make_explanation(summary, factors=()):
    return RecordValue(
        EXPLANATION_KIND,
        (("summary", str(summary)), ("factors", tuple(str(f) for f in factors))),
    )


def init_explain_compiler(c):
    from .compiler import Kind, LIST, View

    expl_kind = Kind(
        EXPLANATION_KIND,
        "explanations",
        None,
        word="explanation",
        has_own=False,
        is_record=True,
    )
    expl_kind.adjectives = View(lambda word, adj: False)
    expl_kind.props = View(lambda word, prop: False)
    expl_kind.fields["summary"] = "text"
    expl_kind.fields["factors"] = LIST + "text"
    c.kinds[EXPLANATION_KIND] = expl_kind
    c.explain_checks = []
    c.explain_callables = []
    c.explain_indirect_calls = []


def record_indirect_call(c, caller, targets):
    if caller is None:
        return
    for target in targets:
        c.explain_indirect_calls.append((caller, target))


def _resolve_owner_env(env, slot):
    cur = env
    while cur is not None:
        if slot in cur.vars:
            return cur
        cur = cur.parent
    return env


def store_provenance(world, env, slot, frame):
    if frame is None:
        return
    owner = _resolve_owner_env(env, slot)
    owner.provenance[slot] = frame


def clear_provenance(world, env, slot):
    known = _resolve_owner_env(env, slot).provenance
    if known:
        known.pop(slot, None)


def lookup_provenance(world, env, slot):
    owner = _resolve_owner_env(env, slot)
    return owner.provenance.get(slot)


@dataclass
class TraceFrame:
    callable_kind: str
    callable_obj: object
    args: dict
    arg_displays: dict
    arg_origins: dict
    entry_restore: object
    entry_states: dict
    entry_globals: dict
    invoke_fn: object
    compiler_ref: object
    events: list = field(default_factory=list)
    reason: object = None
    result_value: object = None
    result_type: str = ""
    disallowed_for_recourse: bool = False


def _callable_has_external_effects(obj):
    if obj is None:
        return True
    if getattr(obj, "direct_waits", None) is not None or getattr(obj, "actual_waits", None) is not None:
        return True
    if getattr(obj, "direct_ends", None) is not None or getattr(obj, "actual_ends", None) is not None:
        return True
    if (getattr(obj, "direct_asks_user", None) is not None
            or getattr(obj, "actual_asks_user", None) is not None
            or getattr(obj, "explain_actual_asks_user", False)):
        return True
    if getattr(obj, "direct_counterfactual_forbidden", ()) or getattr(obj, "actual_counterfactual_forbidden", False):
        return True
    for eff_attr in ("direct_effects", "actual_effects"):
        effs = getattr(obj, eff_attr, None)
        if effs:
            for cat in effs:
                if cat in EXTERNAL_FORBIDDEN_CATS:
                    return True
    return False


def _has_opaque_effectful_call(obj):
    def visit(steps):
        for step in steps or ():
            cls = type(step).__name__
            if cls == "SIndirectCall" and not getattr(step, "pure", False):
                return True
            if cls in ("SSeq", "SPaired") and visit(getattr(step, "steps", ())):
                return True
            if cls == "SAtomic" and visit(getattr(step, "body", ())):
                return True
            if cls == "SLoop" and visit(getattr(step, "body", ())):
                return True
            if cls == "STry":
                if visit(getattr(step, "body", ())) or visit(getattr(step, "always_steps", ())):
                    return True
                if any(visit(body) for _, body in getattr(step, "handlers", ())):
                    return True
            if cls == "SIf":
                if any(visit(branch) for _, branch in getattr(step, "branches", ())):
                    return True
                if visit(getattr(step, "else_steps", ())):
                    return True
        return False

    return visit(getattr(obj, "sym_body", ()))


def begin_trace(world, callable_kind, callable_obj, frame_vars, arg_displays, arg_origins, invoke_fn, compiler_ref):
    entry_restore, raw_states = world._snapshot(world.globals)
    state_map = {}
    for thing, fields, marks, removed in raw_states:
        state_map[id(thing)] = (thing, dict(fields), set(marks), removed)
    entry_globals = dict(world.globals.vars)
    tf = TraceFrame(
        callable_kind=callable_kind,
        callable_obj=callable_obj,
        args=dict(frame_vars),
        arg_displays=dict(arg_displays),
        arg_origins=dict(arg_origins),
        entry_restore=entry_restore,
        entry_states=state_map,
        entry_globals=entry_globals,
        invoke_fn=invoke_fn,
        compiler_ref=compiler_ref,
        result_type=getattr(callable_obj, "type", None) or getattr(callable_obj, "return_type", "") or "",
        disallowed_for_recourse=_callable_has_external_effects(callable_obj),
    )
    world.trace_stack.append(tf)
    return tf


def end_trace(world, tf, result_value, reason=None):
    if world.trace_stack and world.trace_stack[-1] is tf:
        world.trace_stack.pop()
    elif tf in world.trace_stack:
        world.trace_stack.remove(tf)
    tf.result_value = result_value
    if reason is not None:
        tf.reason = str(reason)
    return tf


def begin_indirect_trace(world, callable_obj, frame_vars, arg_displays, invoke_fn, compiler_ref):
    if not world.trace_stack:
        return None
    return begin_trace(world, "verb", callable_obj, frame_vars, arg_displays, {}, invoke_fn, compiler_ref)


def end_indirect_trace(world, tf, callable_obj, result_value, reason=None, include_events=True):
    if tf is None:
        return
    parent = world.trace_stack[-2] if len(world.trace_stack) > 1 and world.trace_stack[-1] is tf else None
    end_trace(world, tf, result_value, reason)
    if include_events and parent is not None and not getattr(callable_obj, "explain_protected", False):
        parent.events.extend(tf.events)


def _collect_sym_reads(node, env, out, seen, kinds_map):
    if node is None:
        return
    cls = type(node).__name__
    if cls == "SField":
        target_node = getattr(node, "target", None)
        prop = getattr(node, "prop", None)
        if type(target_node).__name__ == "SVar" and prop is not None:
            role_slot = target_node.slot
            role_name = getattr(target_node, "name", None) or str(role_slot)
            label = f"{role_name}'s {prop}"
            if label not in seen:
                try:
                    obj = env.get(role_slot)
                except KeyError:
                    obj = None
                if isinstance(obj, Thing) and prop in obj.fields:
                    seen.add(label)
                    ftype = getattr(node, "type_", "") or ""
                    if not ftype and kinds_map:
                        K = kinds_map.get(obj.kind)
                        if K is not None:
                            ftype = K.fields.get(prop, "")
                    out.append((label, fmt(obj.fields[prop], ftype)))
                elif isinstance(obj, RecordValue) and prop in obj._map:
                    seen.add(label)
                    out.append((label, fmt(obj._map[prop], getattr(node, "type_", "") or "")))
        elif type(target_node).__name__ == "SConst" and prop is not None:
            tname = str(target_node.value)
            obj = env.world.named.get(tname)
            if isinstance(obj, Thing) and prop in obj.fields:
                label = f"{obj.name}'s {prop}"
                if label not in seen:
                    seen.add(label)
                    ftype = getattr(node, "type_", "") or ""
                    out.append((label, fmt(obj.fields[prop], ftype)))
        return
    if cls == "SVar":
        slot = node.slot
        vname = getattr(node, "name", None) or str(slot)
        if vname not in seen:
            try:
                val = env.get(slot)
            except KeyError:
                return
            if not isinstance(val, (Thing, RecordValue)):
                seen.add(vname)
                out.append((vname, fmt(val, getattr(node, "type_", "") or "")))
        return
    if cls in ("SCmp", "STextTest", "SBin", "SMinMax"):
        _collect_sym_reads(getattr(node, "left", None), env, out, seen, kinds_map)
        _collect_sym_reads(getattr(node, "right", None), env, out, seen, kinds_map)
        return
    if cls == "SBetween":
        _collect_sym_reads(getattr(node, "val", None), env, out, seen, kinds_map)
        _collect_sym_reads(getattr(node, "lo", None), env, out, seen, kinds_map)
        _collect_sym_reads(getattr(node, "hi", None), env, out, seen, kinds_map)
        return
    if cls == "SIn":
        _collect_sym_reads(getattr(node, "val", None), env, out, seen, kinds_map)
        return
    if cls == "SBool":
        for sub in getattr(node, "parts", ()):
            _collect_sym_reads(sub, env, out, seen, kinds_map)
        return
    if cls in ("SNot", "SNeg", "SAbs"):
        _collect_sym_reads(getattr(node, "inner", None), env, out, seen, kinds_map)
        return
    if cls == "SAdj":
        target_node = getattr(node, "target", None)
        adj = getattr(node, "adj", None)
        if type(target_node).__name__ == "SVar" and adj is not None:
            role_slot = target_node.slot
            role_name = getattr(target_node, "name", None) or str(role_slot)
            label = f"{role_name} is {adj}"
            if label not in seen:
                try:
                    obj = env.get(role_slot)
                except KeyError:
                    obj = None
                if isinstance(obj, Thing):
                    seen.add(label)
                    out.append((label, "yes" if adj in obj.marks else "no"))


def record_branch_event(world, env, cond_text, cond_sym, taken, line_no, kinds_map=None):
    if not world.trace_stack:
        return
    tf = world.trace_stack[-1]
    facts = []
    seen = set()
    _collect_sym_reads(cond_sym, env, facts, seen, kinds_map)
    tf.events.append(("branch", cond_text, bool(taken), line_no, tuple(facts)))


def record_case_event(world, env, subj_text, subj_val, subj_type, arm_text, line_no):
    if not world.trace_stack:
        return
    tf = world.trace_stack[-1]
    facts = ((subj_text, fmt(subj_val, subj_type)),) if subj_text else ()
    tf.events.append(("case", arm_text, True, line_no, facts))


def record_owner_explain_expr(c, expr):
    if expr is None:
        return
    owner = c.workout or c.verb
    if owner is None:
        return
    if c.is_value_protected(expr) or getattr(expr, "protected", False):
        owner.explain_protected = True
        if owner.explain_protected_from is None:
            owner.explain_protected_from = getattr(expr, "protected_from", None) or getattr(expr, "text", "private data")
    if getattr(expr, "role_deps", None):
        owner.explain_role_deps.update(expr.role_deps)
    if getattr(expr, "global_deps", None):
        owner.explain_global_deps.update(expr.global_deps)
    if getattr(expr, "call_deps", None):
        owner.explain_call_deps.update(expr.call_deps)
    if getattr(expr, "field_deps", None):
        owner.explain_field_deps.update(expr.field_deps)
    if getattr(expr, "integrity", None) == "opinion":
        owner.explain_integrity = "opinion"
        if owner.explain_integrity_from is None:
            owner.explain_integrity_from = getattr(expr, "integrity_from", None) or getattr(expr, "text", "a model")
    elif getattr(expr, "integrity", None) == "unverified" and owner.explain_integrity == "verified":
        owner.explain_integrity = "unverified"
        if owner.explain_integrity_from is None:
            owner.explain_integrity_from = getattr(expr, "integrity_from", None) or getattr(expr, "text", "an unverified value")


def parse_answer_because(c, s, owner):
    if not s.eat_word("because"):
        return None
    reason_expr = c.whole_value(s, "text")
    if not c.fits(reason_expr.type, "text"):
        s.fail_span(
            f'After "because" comes text explaining the answer, not {c.describe(reason_expr.type)}.',
            reason_expr.span,
            teach="fit",
        )
    if owner is not None and hasattr(owner, "explain_protected"):
        record_owner_explain_expr(c, reason_expr)
    return reason_expr


def _format_trace_explanation(binding_disp, binding_val, binding_type, tf, expected_val=None, has_expected=False):
    if has_expected and binding_val != expected_val:
        return make_explanation(
            f"{binding_disp} is {fmt(binding_val, binding_type)}, not {fmt(expected_val, binding_type)}.",
            (),
        )
    if tf is None or tf.result_value != binding_val:
        return make_explanation(f"No decision trace is recorded for {binding_disp}.", ())

    input_facts = []
    seen_facts = set()
    branch_notes = []
    policy_events = []
    for ev in tf.events:
        kind, text, taken, line_number, facts = ev
        for lbl, fval in facts:
            fact_s = f"{lbl} was {fval}"
            if fact_s not in seen_facts:
                seen_facts.add(fact_s)
                input_facts.append(fact_s)
        if kind == "branch" and text:
            if taken:
                branch_notes.append(f"{text} held")
            else:
                branch_notes.append(f"{text} did not hold")
        elif kind == "case" and text:
            branch_notes.append(text)
        elif kind == "policy" and text:
            policy_events.append((text, bool(taken), line_number))

    if tf.reason:
        if input_facts:
            summary = f"{tf.reason} ({'; '.join(input_facts)})"
        else:
            summary = tf.reason
        return make_explanation(summary, input_facts)

    val_s = fmt(binding_val, binding_type)
    if policy_events:
        applied = [(tier, line) for tier, selected, line in policy_events if selected]
        missed = [(tier, line) for tier, selected, line in policy_events if not selected]
        sentences = [f"{binding_disp} is {val_s}."]
        for tier, line in applied:
            sentences.append(f"The {tier.lower()} on line {line} applied.")
        if missed:
            labels = [f"the {tier.lower()} on line {line}" for tier, line in missed]
            if len(labels) == 1:
                group = labels[0]
            elif len(labels) == 2:
                group = f"{labels[0]} and {labels[1]}"
            else:
                group = ", ".join(labels[:-1]) + f", and {labels[-1]}"
            sentences.append(f"{group[0].upper() + group[1:]} did not apply.")
        sentences.extend(f"{note}." for note in branch_notes)
        sentences.extend(f"{fact}." for fact in input_facts)
        factors = tuple(f"{tier.lower()} on line {line}" for tier, _, line in policy_events)
        return make_explanation(" ".join(sentences), factors)
    if branch_notes and input_facts:
        summary = f"{binding_disp} is {val_s} because {'; '.join(branch_notes)} ({'; '.join(input_facts)})."
    elif branch_notes:
        summary = f"{binding_disp} is {val_s} because {'; '.join(branch_notes)}."
    elif input_facts:
        summary = f"{binding_disp} is {val_s} ({'; '.join(input_facts)})."
    else:
        cname = getattr(tf.callable_obj, "verb", None) or f"the {getattr(tf.callable_obj, 'name', 'value')}"
        summary = f"{binding_disp} is {val_s} (returned directly by {cname})."
    return make_explanation(summary, input_facts)


def _to_fraction(val):
    if isinstance(val, bool):
        return None
    if isinstance(val, Fraction):
        return val
    if isinstance(val, int):
        return Fraction(val)
    if isinstance(val, Decimal):
        return Fraction(val)
    return None


def _from_fraction(val, typ, exemplar=None):
    b = typ[1:] if typ and typ.startswith("?") else (typ or "")
    if b == "money" or b.startswith("money:"):
        if isinstance(exemplar, Decimal):
            num, den = val.numerator, val.denominator
            if den == 1:
                return Decimal(num)
            return Decimal(num) / Decimal(den)
    return val


def _is_whole_number_key(extractor, key):
    typ = extractor.key_meta[key][3]
    btyp = typ[1:] if typ and typ.startswith("?") else (typ or "")
    refinement = extractor.c.refinements.get(btyp)
    return bool(refinement is not None and refinement.whole)


def _recourse_step(extractor, key):
    if _is_whole_number_key(extractor, key):
        return Fraction(1)
    typ = extractor.key_types[key]
    if typ == "money":
        return Fraction(1, 100)
    from .runtime import active_currencies
    currency = active_currencies().get(typ)
    if currency is not None:
        return Fraction(1, 10 ** currency[1])
    return None


def _recourse_nudge(extractor, key):
    step = _recourse_step(extractor, key)
    if step is not None:
        return step
    return Fraction(1, 10000) if extractor.key_types[key] == "percent" else Fraction(1, 100)


@dataclass
class _SymLin:
    const: Fraction
    coeffs: dict

    def is_const(self):
        return not self.coeffs

    def add(self, other):
        c = dict(self.coeffs)
        for k, v in other.coeffs.items():
            nv = c.get(k, Fraction(0)) + v
            if nv == 0:
                c.pop(k, None)
            else:
                c[k] = nv
        return _SymLin(self.const + other.const, c)

    def scale(self, k):
        if k == 0:
            return _SymLin(Fraction(0), {})
        return _SymLin(self.const * k, {var: coeff * k for var, coeff in self.coeffs.items()})

    def sub(self, other):
        return self.add(other.scale(Fraction(-1)))


@dataclass
class _SymConst:
    value: object


class _NonlinearError(Exception):
    pass


class _SymRecourseExtractor:
    def __init__(self, tf, compiler_ref):
        self.tf = tf
        self.c = compiler_ref
        self.key_values = {}
        self.key_types = {}
        self.key_displays = {}
        self.key_meta = {}
        self.key_restricted = set()
        self.param_names = {p.name: p.type for p in tf.callable_obj.params}
        self._register_initial_state()

    def _is_field_restricted(self, kind_name, prop):
        K = self.c.kinds.get(kind_name)
        if K is None:
            return True
        if prop in getattr(K, "permanent_fields", ()):
            return True
        if prop in getattr(K, "private_fields", ()):
            return True
        ftype = K.fields.get(prop, "")
        if self.c.type_contains_protected(ftype):
            return True
        return False

    def _register_field_key(self, thing, prop):
        key = f"field:{id(thing)}:{prop}"
        if key in self.key_values:
            return key
        st = self.tf.entry_states.get(id(thing))
        fields = st[1] if st is not None else thing.fields
        if prop not in fields:
            return None
        val = fields[prop]
        frac = _to_fraction(val)
        if frac is None:
            return None
        K = self.c.kinds.get(thing.kind)
        ftype = K.fields.get(prop, "") if K is not None else ""
        self.key_values[key] = frac
        self.key_types[key] = self.c.runtime_type(ftype) if ftype else ""
        self.key_displays[key] = f"{thing.name}'s {prop}"
        self.key_meta[key] = ("field", thing, prop, ftype)
        if self._is_field_restricted(thing.kind, prop):
            self.key_restricted.add(key)
        return key

    def _register_param_key(self, pname, val, typ):
        key = f"param:{pname}"
        if key in self.key_values:
            return key
        frac = _to_fraction(val)
        if frac is None:
            return None
        self.key_values[key] = frac
        self.key_types[key] = self.c.runtime_type(typ) if typ else ""
        disp = self.tf.arg_displays.get(pname) or pname
        self.key_displays[key] = disp
        self.key_meta[key] = ("param", pname, None, typ)
        if self.c.type_contains_protected(typ):
            self.key_restricted.add(key)
        return key

    def _register_global_key(self, slot, val):
        key = f"global:{slot}"
        if key in self.key_values:
            return key
        frac = _to_fraction(val)
        if frac is None:
            return None
        b = self.c.globals.names.get(slot)
        gtype = b.type if b is not None else ""
        self.key_values[key] = frac
        self.key_types[key] = self.c.runtime_type(gtype) if gtype else ""
        self.key_displays[key] = b.name if b is not None else slot
        self.key_meta[key] = ("global", slot, None, gtype)
        if b is not None and (b.fixed or b.protected or self.c.type_contains_protected(gtype)):
            self.key_restricted.add(key)
        return key

    def _register_initial_state(self):
        for pname, pval in self.tf.args.items():
            ptyp = self.param_names.get(pname, "")
            if isinstance(pval, Thing):
                st = self.tf.entry_states.get(id(pval))
                fields = st[1] if st is not None else pval.fields
                for prop in fields:
                    self._register_field_key(pval, prop)
            else:
                self._register_param_key(pname, pval, ptyp)

    def _find_thing_by_name(self, name):
        for _, (t, _, _, _) in self.tf.entry_states.items():
            if t.name == name:
                return t
        return None

    def _eval_expr(self, node, local_env, field_env):
        if node is None:
            raise _NonlinearError()
        cls = type(node).__name__
        if cls == "SConst":
            val = node.value
            typ = getattr(node, "type_", "") or ""
            if typ in self.c.kinds:
                thing = self._find_thing_by_name(str(val))
                if thing is not None:
                    return _SymConst(thing)
            fr = _to_fraction(val)
            if fr is not None and typ not in ("text", "truth", "yes or no") and typ not in self.c.choice_sets:
                return _SymLin(fr, {})
            return _SymConst(val)
        if cls == "SVar":
            slot = node.slot
            if slot in local_env:
                return local_env[slot]
            if slot in self.tf.args:
                aval = self.tf.args[slot]
                if isinstance(aval, Thing):
                    return _SymConst(aval)
                key = self._register_param_key(slot, aval, self.param_names.get(slot, ""))
                if key is not None:
                    return _SymLin(Fraction(0), {key: Fraction(1)})
                return _SymConst(aval)
            if slot in self.tf.entry_globals:
                gval = self.tf.entry_globals[slot]
                if isinstance(gval, Thing):
                    return _SymConst(gval)
                key = self._register_global_key(slot, gval)
                if key is not None:
                    return _SymLin(Fraction(0), {key: Fraction(1)})
                return _SymConst(gval)
            raise _NonlinearError()
        if cls == "SField":
            base_val = self._eval_expr(node.target, local_env, field_env)
            if isinstance(base_val, _SymConst) and isinstance(base_val.value, Thing):
                thing = base_val.value
                fkey = (id(thing), node.prop)
                if fkey in field_env:
                    return field_env[fkey]
                skey = self._register_field_key(thing, node.prop)
                if skey is not None:
                    return _SymLin(Fraction(0), {skey: Fraction(1)})
                st = self.tf.entry_states.get(id(thing))
                fields = st[1] if st is not None else thing.fields
                if node.prop in fields:
                    return _SymConst(fields[node.prop])
            if isinstance(base_val, _SymConst) and isinstance(base_val.value, RecordValue):
                if node.prop in base_val.value._map:
                    rv = base_val.value._map[node.prop]
                    fr = _to_fraction(rv)
                    return _SymLin(fr, {}) if fr is not None else _SymConst(rv)
            raise _NonlinearError()
        if cls == "SNeg":
            inner = self._eval_expr(node.inner, local_env, field_env)
            if isinstance(inner, _SymLin):
                return inner.scale(Fraction(-1))
            raise _NonlinearError()
        if cls == "SBin":
            lv = self._eval_expr(node.left, local_env, field_env)
            rv = self._eval_expr(node.right, local_env, field_env)
            if not isinstance(lv, _SymLin) or not isinstance(rv, _SymLin):
                raise _NonlinearError()
            op = node.op
            if op == "+":
                return lv.add(rv)
            if op == "-":
                return lv.sub(rv)
            if op == "*":
                if lv.is_const():
                    return rv.scale(lv.const)
                if rv.is_const():
                    return lv.scale(rv.const)
                raise _NonlinearError()
            if op == "/":
                if rv.is_const() and rv.const != 0:
                    return lv.scale(Fraction(1) / rv.const)
                raise _NonlinearError()
            raise _NonlinearError()
        raise _NonlinearError()

    def _negate_op(self, op):
        return {
            "==": "!=",
            "!=": "==",
            "<": ">=",
            "<=": ">",
            ">": "<=",
            ">=": "<",
        }[op]

    def _eval_cond_dnf(self, node, local_env, field_env, negate=False):
        if node is None:
            raise _NonlinearError()
        cls = type(node).__name__
        if cls == "SConst" and isinstance(node.value, bool):
            val = (not node.value) if negate else bool(node.value)
            return [[]] if val else []
        if cls == "SNot":
            return self._eval_cond_dnf(node.inner, local_env, field_env, negate=not negate)
        if cls == "SBool":
            eff_and = (node.op == "and" and not negate) or (node.op == "or" and negate)
            if eff_and:
                combos = [[]]
                for p in node.parts:
                    p_dnf = self._eval_cond_dnf(p, local_env, field_env, negate=negate)
                    next_combos = []
                    for c1 in combos:
                        for c2 in p_dnf:
                            next_combos.append(c1 + c2)
                    combos = next_combos
                    if len(combos) > 64:
                        raise _NonlinearError()
                    if not combos:
                        break
                return combos
            res = []
            for p in node.parts:
                res.extend(self._eval_cond_dnf(p, local_env, field_env, negate=negate))
            if len(res) > 64:
                raise _NonlinearError()
            return res
        if cls == "SAdj":
            base_val = self._eval_expr(node.target, local_env, field_env)
            if isinstance(base_val, _SymConst) and isinstance(base_val.value, Thing):
                st = self.tf.entry_states.get(id(base_val.value))
                marks = st[2] if st is not None else base_val.value.marks
                holds = node.adj in marks
                if negate:
                    holds = not holds
                return [[]] if holds else []
            raise _NonlinearError()
        if cls == "SBetween":
            vv = self._eval_expr(node.val, local_env, field_env)
            lv = self._eval_expr(node.lo, local_env, field_env)
            hv = self._eval_expr(node.hi, local_env, field_env)
            if not (isinstance(vv, _SymLin) and isinstance(lv, _SymLin) and isinstance(hv, _SymLin)):
                raise _NonlinearError()
            d_lo = vv.sub(lv)
            d_hi = vv.sub(hv)
            if not negate:
                c_list = []
                if d_lo.is_const():
                    if d_lo.const < 0:
                        return []
                else:
                    c_list.append(es_solver.LinearConstraint(dict(d_lo.coeffs), ">=", -d_lo.const))
                if d_hi.is_const():
                    if d_hi.const > 0:
                        return []
                else:
                    c_list.append(es_solver.LinearConstraint(dict(d_hi.coeffs), "<=", -d_hi.const))
                return [c_list]
            out = []
            if d_lo.is_const():
                if d_lo.const < 0:
                    out.append([])
            else:
                out.append([es_solver.LinearConstraint(dict(d_lo.coeffs), "<", -d_lo.const)])
            if d_hi.is_const():
                if d_hi.const > 0:
                    out.append([])
            else:
                out.append([es_solver.LinearConstraint(dict(d_hi.coeffs), ">", -d_hi.const)])
            return out
        if cls == "SIn":
            vv = self._eval_expr(node.val, local_env, field_env)
            opts = [self._eval_expr(o, local_env, field_env) for o in node.options]
            if isinstance(vv, _SymConst) and all(isinstance(o, _SymConst) for o in opts):
                ok = any(vv.value == o.value for o in opts)
                if negate:
                    ok = not ok
                return [[]] if ok else []
            raise _NonlinearError()
        if cls == "SCmp":
            op = self._negate_op(node.op) if negate else node.op
            lv = self._eval_expr(node.left, local_env, field_env)
            rv = self._eval_expr(node.right, local_env, field_env)
            if isinstance(lv, _SymLin) and isinstance(rv, _SymLin):
                diff = lv.sub(rv)
                if diff.is_const():
                    val = diff.const
                    ok = {
                        "==": val == 0,
                        "!=": val != 0,
                        "<": val < 0,
                        "<=": val <= 0,
                        ">": val > 0,
                        ">=": val >= 0,
                    }[op]
                    return [[]] if ok else []
                return [[es_solver.LinearConstraint(dict(diff.coeffs), op, -diff.const)]]
            if isinstance(lv, _SymConst) and isinstance(rv, _SymConst) and op in ("==", "!="):
                eq = lv.value == rv.value
                ok = eq if op == "==" else not eq
                return [[]] if ok else []
            raise _NonlinearError()
        raise _NonlinearError()

    def extract_paths(self, steps):
        finished = []
        max_paths = 128

        def run_steps(seq, idx, constraints, local_env, field_env):
            if len(finished) >= max_paths:
                raise _NonlinearError()
            while idx < len(seq):
                st = seq[idx]
                idx += 1
                if st is None:
                    continue
                cls = type(st).__name__
                if cls in ("SNoop", "SRefinementCheck", "SPromise"):
                    continue
                if cls in ("SSeq", "SPaired"):
                    inner = list(st.steps)
                    seq = inner + list(seq[idx:])
                    idx = 0
                    continue
                if cls == "SAtomic":
                    inner = list(st.body)
                    seq = inner + list(seq[idx:])
                    idx = 0
                    continue
                if cls == "SSuppose":
                    continue
                if cls == "SAssign":
                    val = self._eval_expr(st.expr, local_env, field_env)
                    if st.target_kind == "var":
                        local_env = dict(local_env)
                        local_env[st.target] = val
                    elif st.target_kind == "field":
                        bv = self._eval_expr(st.target, local_env, field_env)
                        if isinstance(bv, _SymConst) and isinstance(bv.value, Thing):
                            field_env = dict(field_env)
                            field_env[(id(bv.value), st.prop)] = val
                        else:
                            raise _NonlinearError()
                    else:
                        raise _NonlinearError()
                    continue
                if cls == "SAugAssign":
                    if st.target_kind == "var":
                        from .prover import SVar
                        cur = self._eval_expr(SVar(st.target, str(st.target), ""), local_env, field_env)
                    elif st.target_kind == "field":
                        from .prover import SField
                        cur = self._eval_expr(SField(st.target, st.prop, ""), local_env, field_env)
                    else:
                        raise _NonlinearError()
                    delta = self._eval_expr(st.expr, local_env, field_env)
                    if not isinstance(cur, _SymLin) or not isinstance(delta, _SymLin):
                        raise _NonlinearError()
                    nv = cur.add(delta) if st.op == "+" else cur.sub(delta)
                    if st.target_kind == "var":
                        local_env = dict(local_env)
                        local_env[st.target] = nv
                    elif st.target_kind == "field":
                        bv = self._eval_expr(st.target, local_env, field_env)
                        if isinstance(bv, _SymConst) and isinstance(bv.value, Thing):
                            field_env = dict(field_env)
                            field_env[(id(bv.value), st.prop)] = nv
                        else:
                            raise _NonlinearError()
                    continue
                if cls == "SReturn":
                    ret = self._eval_expr(st.expr, local_env, field_env) if st.expr is not None else _SymConst(None)
                    finished.append((list(constraints), ret))
                    return
                if cls == "SIf":
                    rest = list(seq[idx:])
                    neg_prefix = [list(constraints)]
                    for cond_sym, bsteps in st.branches:
                        pos_dnf = self._eval_cond_dnf(cond_sym, local_env, field_env, negate=False)
                        for base_c in neg_prefix:
                            for add_c in pos_dnf:
                                run_steps(list(bsteps) + rest, 0, base_c + add_c, dict(local_env), dict(field_env))
                        neg_dnf = self._eval_cond_dnf(cond_sym, local_env, field_env, negate=True)
                        next_neg = []
                        for base_c in neg_prefix:
                            for add_c in neg_dnf:
                                next_neg.append(base_c + add_c)
                        neg_prefix = next_neg
                        if len(neg_prefix) > 64:
                            raise _NonlinearError()
                    else_steps = list(getattr(st, "else_steps", ()) or ())
                    for base_c in neg_prefix:
                        run_steps(else_steps + rest, 0, base_c, dict(local_env), dict(field_env))
                    return
                raise _NonlinearError()

        run_steps(list(steps or ()), 0, [], {}, {})
        return finished


def _verify_candidate_in_snapshot(world, env, tf, extractor, deltas, desired_val):
    outer_restore = world.imagined(env)
    saved_out = world.out
    saved_err = world.err
    saved_trace = list(world.trace_stack)
    try:
        world.out = lambda _: None
        world.err = lambda _: None
        world.trace_stack = []
        tf.entry_restore()
        test_args = dict(tf.args)
        for key, delta in deltas.items():
            kind_tag, obj, prop, typ = extractor.key_meta[key]
            new_frac = extractor.key_values[key] + delta
            if kind_tag == "field":
                exemplar = obj.fields.get(prop)
            elif kind_tag == "global":
                exemplar = world.globals.vars.get(obj)
            else:
                exemplar = test_args.get(obj)
            new_val = _from_fraction(new_frac, typ, exemplar)
            btyp = typ[1:] if typ and typ.startswith("?") else (typ or "")
            R = extractor.c.refinements.get(btyp)
            if R is not None and not R.check(new_val):
                return False
            if kind_tag == "field":
                old_val = obj.fields.get(prop)
                obj.fields[prop] = new_val
                for rule in world.rules_for(obj.kind):
                    if not rule.fn(world, obj):
                        return False
                if world.indexes:
                    world.changed_field(obj, prop, old_val)
            elif kind_tag == "global":
                world.globals.vars[obj] = new_val
            elif kind_tag == "param":
                test_args[obj] = new_val
        actual = tf.invoke_fn(world, test_args)
        return actual == desired_val
    except Exception:
        return False
    finally:
        outer_restore()
        world.out = saved_out
        world.err = saved_err
        world.trace_stack = saved_trace


def _format_delta_sentence(disp, cur_frac, delta, typ, boundary_delta, strict_open, is_exact_eq):
    if is_exact_eq:
        target_val = _from_fraction(cur_frac + delta, typ)
        return f"Change {disp} to {fmt(target_val, typ)}."
    if strict_open:
        b_abs = abs(boundary_delta)
        verb = "Increase" if delta > 0 else "Decrease"
        target_val = _from_fraction(cur_frac + delta, typ)
        return f"{verb} {disp} by more than {fmt(_from_fraction(b_abs, typ), typ)} (for example, to {fmt(target_val, typ)})."
    verb = "Increase" if delta > 0 else "Decrease"
    return f"{verb} {disp} by at least {fmt(_from_fraction(abs(delta), typ), typ)}."


def _compute_recourse_explanation(world, env, binding_disp, binding_val, binding_type, desired_val, tf, explicit_targets):
    if binding_val == desired_val:
        return make_explanation(f"{binding_disp} is already {fmt(desired_val, binding_type)}.", ())
    if tf is None or tf.result_value != binding_val or tf.disallowed_for_recourse:
        return make_explanation("I can't work out exact changes for this decision.", ())
    sym_body = getattr(tf.callable_obj, "sym_body", None)
    if not sym_body:
        return make_explanation("I can't work out exact changes for this decision.", ())

    extractor = _SymRecourseExtractor(tf, tf.compiler_ref)
    try:
        raw_paths = extractor.extract_paths(sym_body)
    except _NonlinearError:
        return make_explanation("I can't work out exact changes for this decision.", ())

    desired_frac = _to_fraction(desired_val)
    matching_paths = []
    for path_constraints, ret_node in raw_paths:
        if isinstance(ret_node, _SymConst):
            if ret_node.value == desired_val:
                matching_paths.append(list(path_constraints))
        elif isinstance(ret_node, _SymLin) and desired_frac is not None:
            if ret_node.is_const():
                if ret_node.const == desired_frac:
                    matching_paths.append(list(path_constraints))
            else:
                matching_paths.append(
                    list(path_constraints)
                    + [es_solver.LinearConstraint(dict(ret_node.coeffs), "==", desired_frac - ret_node.const)]
                )

    if not matching_paths:
        return make_explanation("I can't work out exact changes for this decision.", ())

    actionable = set()
    if explicit_targets:
        for tkind, info in explicit_targets:
            if tkind == "field":
                base_fn, prop = info
                try:
                    thing_obj = base_fn(env)
                except Exception:
                    continue
                if isinstance(thing_obj, Thing):
                    skey = extractor._register_field_key(thing_obj, prop)
                    if skey is not None:
                        actionable.add(skey)
            elif tkind == "var":
                slot = info
                if slot in tf.entry_globals:
                    skey = extractor._register_global_key(slot, tf.entry_globals[slot])
                    if skey is not None:
                        actionable.add(skey)
                for pname, orig_slot in tf.arg_origins.items():
                    if orig_slot == slot and f"param:{pname}" in extractor.key_values:
                        actionable.add(f"param:{pname}")
    else:
        for key in extractor.key_values:
            if key not in extractor.key_restricted:
                actionable.add(key)

    if not actionable:
        return make_explanation("I can't work out exact changes for this decision.", ())

    bounded_paths = []
    for path in matching_paths:
        bounded = list(path)
        for key in sorted(actionable):
            meta = extractor.key_meta.get(key)
            if meta is None:
                continue
            raw_type = meta[3]
            base_type = raw_type[1:] if raw_type and raw_type.startswith("?") else (raw_type or "")
            refinement = tf.compiler_ref.refinements.get(base_type)
            bounds = getattr(refinement, "bounds", None) if refinement is not None else None
            if bounds is None:
                continue
            lo, lo_inclusive, hi, hi_inclusive = bounds
            if lo is not None:
                lo_frac = _to_fraction(lo)
                if lo_frac is not None:
                    bounded.append(es_solver.LinearConstraint({key: Fraction(1)}, ">=" if lo_inclusive else ">", lo_frac))
            if hi is not None:
                hi_frac = _to_fraction(hi)
                if hi_frac is not None:
                    bounded.append(es_solver.LinearConstraint({key: Fraction(1)}, "<=" if hi_inclusive else "<", hi_frac))
        bounded_paths.append(bounded)
    matching_paths = bounded_paths

    integer_vars = {key for key in actionable if _is_whole_number_key(extractor, key)}
    integer_steps = {key: step for key in actionable if (step := _recourse_step(extractor, key)) is not None}
    candidates = es_solver.solve_min_l1_recourse(
        extractor.key_values, actionable, matching_paths, integer_vars, integer_steps
    )
    if not candidates:
        return make_explanation("I can't work out exact changes for this decision.", ())

    expanded_paths = es_solver._expand_neq_paths(matching_paths)

    for deltas in candidates:
        if not deltas:
            continue
        if not _verify_candidate_in_snapshot(world, env, tf, extractor, deltas, desired_val):
            continue

        factors = []
        for key in sorted(deltas.keys()):
            delta = deltas[key]
            cur_frac = extractor.key_values[key]
            typ = extractor.key_types[key]
            disp = extractor.key_displays[key]

            strict_open = False
            boundary_delta = delta
            for path in expanded_paths:
                if es_solver._recourse_satisfies_path(extractor.key_values, deltas, path):
                    has_strict = any(es_solver._normalize_op(c.op) in ("<", ">") for c in path)
                    if has_strict and key not in integer_vars:
                        b_sol = es_solver._solve_single_recourse_path(
                            extractor.key_values, sorted(actionable), path, Fraction(0), integer_vars, integer_steps
                        )
                        if b_sol is not None and not es_solver._recourse_satisfies_path(extractor.key_values, b_sol, path):
                            strict_open = True
                            boundary_delta = b_sol.get(key, Fraction(0))
                    break

            is_exact_eq = False
            if not strict_open:
                nudge = _recourse_nudge(extractor, key)
                if delta < 0:
                    nudge = -nudge
                nudged = dict(deltas)
                nudged[key] = delta + nudge
                if not _verify_candidate_in_snapshot(world, env, tf, extractor, nudged, desired_val):
                    is_exact_eq = True

            factors.append(_format_delta_sentence(disp, cur_frac, delta, typ, boundary_delta, strict_open, is_exact_eq))

        summary = " ".join(factors)
        return make_explanation(summary, factors)

    return make_explanation("I can't work out exact changes for this decision.", ())


def explain_ahead(s):
    return s.peek().is_word("explain") and s.line.terminator == "."


def _parse_explain_binding(c, s, stop_words):
    s.eat_word("the")
    toks = []
    while not s.at_end() and s.peek().kind == "WORD" and s.peek().low not in stop_words:
        toks.append(s.next())
    if not toks:
        s.fail('Expected the name of a result to explain after "Explain".', s.peek(), teach="explain")
    name = " ".join(t.low for t in toks)
    b = c.scope.find(name)
    if b is None:
        s.fail_span(
            f'I don\'t know a value called "{name}" to explain.',
            (toks[0].col, toks[-1].end),
            teach="unknown",
        )
    c.read_binding(b)
    return b, " ".join(t.text for t in toks), (toks[0].col, toks[-1].end)


def _parse_change_target(c, s):
    start_col = s.peek().col
    saved_i = s.i
    raw = c.primary(s, keep=True)
    end_col = s.toks[max(saved_i, s.i - 1)].end
    span = (start_col, end_col)
    if raw.target and raw.target[0] == "field":
        base_expr, fname, K = raw.target[1], raw.target[2], raw.target[3]
        if fname in getattr(K, "permanent_fields", ()):
            s.fail_span(
                f"{raw.text} is permanent and cannot be changed, so it cannot be listed as a change target.",
                span,
                teach="permanent",
            )
    tgt = c.check_target(s, raw)
    if tgt.target[0] == "field":
        base_expr, fname, K = tgt.target[1], tgt.target[2], tgt.target[3]
        is_prot = (
            fname in getattr(K, "private_fields", ())
            or c.type_contains_protected(tgt.declared)
            or base_expr.protected
        )
        prot_from = tgt.text if is_prot else None
        return (
            "field",
            (base_expr.fn, fname),
            is_prot,
            prot_from,
            base_expr.role_deps,
            base_expr.global_deps,
            base_expr.call_deps,
            base_expr.field_deps | frozenset(((K.name, fname),)),
            tgt.text,
            span,
            getattr(base_expr, "integrity", "verified"),
            getattr(base_expr, "integrity_from", None),
        )
    if tgt.target[0] == "var":
        slot = tgt.target[1]
        b = c.scope.find(slot)
        is_prot = bool(b and (b.protected or c.type_contains_protected(b.type)))
        prot_from = (b.protected_from or tgt.text) if is_prot else None
        return (
            "var",
            slot,
            is_prot,
            prot_from,
            b.role_deps if b else frozenset(),
            (b.global_deps | (frozenset((b.slot,)) if b and b.slot in c.globals.names else frozenset())) if b else frozenset(),
            b.call_deps if b else frozenset(),
            b.field_deps if b else frozenset(),
            tgt.text,
            span,
            b.integrity if b else "verified",
            (b.integrity_from or tgt.text) if b and b.integrity != "verified" else None,
        )
    s.fail_span(
        f'"{tgt.text}" cannot be listed as a change target: name a property or variable instead.',
        span,
        teach="explain",
    )


def _parse_explanation_output_clause(c, s):
    if s.at_end():
        return "print", None, None, None, None
    s.expect_word("and", hint='Add "and let <name> be the explanation." or end the sentence with a period.', teach="sentence_form")
    if s.eat_word("let"):
        s.eat_word("the")
        ltoks = []
        while not s.at_end() and s.peek().kind == "WORD" and not s.at_word("be"):
            ltoks.append(s.next())
        if not ltoks:
            s.fail('After "and let" comes a name for the explanation.', s.peek(), teach="sentence_form")
        c.check_new_name(s, ltoks, "a variable")
        lname = " ".join(t.low for t in ltoks)
        for w in ("be", "the", "explanation"):
            s.expect_word(w, teach="sentence_form")
        c.end(s)
        slot = c.bind_reply(s, lname, ltoks, EXPLANATION_KIND, "the explanation")
        b = c.scope.names[slot]
        b.let = True
        return "let", slot, b, None, None
    if s.eat_word("set"):
        rtgt = c.target(s)
        if not c.fits(EXPLANATION_KIND, rtgt.declared):
            s.fail_span(
                f"{rtgt.text} holds {c.describe(rtgt.declared)}, not an explanation.",
                rtgt.span,
                teach="fit",
            )
        for w in ("to", "the", "explanation"):
            s.expect_word(w, teach="sentence_form")
        c.end(s)
        b = c.scope.find(rtgt.target[1]) if rtgt.target[0] == "var" else None
        return "set", rtgt.target[1] if rtgt.target[0] == "var" else None, b, rtgt, c.store(rtgt)
    s.fail('After "and", write "let <name> be the explanation" or "set <target> to the explanation".', s.peek(), teach="sentence_form")


def stmt_explain(c, s):
    from . import _policy_syntax as policy_syntax
    from .prover import SAssign, SNoop, SUnknown

    if "explain" in c.procs:
        s.fail(
            '"Explain" could mean your verb "explain" or explaining how a result was reached.',
            s.toks[0],
            hint='Rename your verb "explain" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    s.next()
    c.needs_block(s, False)

    mode = "trace"
    expected_expr = None
    desired_expr = None
    explicit_targets = []
    target_meta = []

    if s.at_words("what", "would", "have", "to", "change"):
        mode = "recourse"
        for _ in range(5):
            s.next()
        if s.eat_word("in"):
            while True:
                tinfo = _parse_change_target(c, s)
                explicit_targets.append((tinfo[0], tinfo[1]))
                target_meta.append(tinfo)
                if s.eat_punct(","):
                    s.eat_word("and")
                    continue
                if s.eat_word("and"):
                    continue
                break
        s.expect_word("for", hint='Write "for <result> to be <desired value>".', teach="sentence_form")
        binding, bdisp, bspan = _parse_explain_binding(c, s, {"to"})
        s.expect_word("to", teach="sentence_form")
        s.expect_word("be", teach="sentence_form")
        desired_expr = c.whole_value(s, binding.type)
        if not c.fits(desired_expr.type, binding.type):
            s.fail_span(
                f"{bdisp} is {c.describe(binding.type)}, not {c.describe(desired_expr.type)}.",
                desired_expr.span,
                teach="fit",
            )
    elif s.eat_word("why"):
        mode = "why"
        binding, bdisp, bspan = _parse_explain_binding(c, s, {"is"})
        s.expect_word("is", hint='Write "Explain why <result> is <value>".', teach="sentence_form")
        expected_expr = c.whole_value(s, binding.type)
        if not c.fits(expected_expr.type, binding.type):
            s.fail_span(
                f"{bdisp} is {c.describe(binding.type)}, not {c.describe(expected_expr.type)}.",
                expected_expr.span,
                teach="fit",
            )
    else:
        binding, bdisp, bspan = _parse_explain_binding(c, s, {"and"})

    origins = getattr(binding, "provenance_origins", ())
    if not origins:
        s.fail_span(
            '"Explain" works on a result returned by a verb, worked-out value, or policy.',
            bspan,
            teach="explain",
        )

    for orig_obj, _ in origins:
        orig_obj.traced_for_explain = True
        c.explain_callables.append(orig_obj)

    out_mode, out_slot, out_binding, out_target, out_put = _parse_explanation_output_clause(c, s)
    if out_mode == "print":
        if c.workout is not None:
            s.fail(
                "Working something out can't print an explanation directly.",
                s.toks[0],
                hint='Add "and let why be the explanation." to keep the explanation as a value.',
                teach="working_out",
            )
        c.record_effect("user", s.line)

    prot = binding.protected or c.type_contains_protected(binding.type)
    prot_from = binding.protected_from or (bdisp if prot else None)
    rdeps = set(binding.role_deps)
    gdeps = set(binding.global_deps)
    if binding.slot in c.globals.names:
        gdeps.add(binding.slot)
    cdeps = set(binding.call_deps)
    fdeps = set(binding.field_deps)
    integ = binding.integrity
    integ_from = binding.integrity_from

    for orig_obj, arg_prot_info in origins:
        cdeps.add(id(orig_obj))
        cdeps.add(("explain", id(orig_obj)))
        if getattr(orig_obj, "returns_protected", False) or getattr(orig_obj, "explain_protected", False):
            prot = True
            prot_from = fullest((prot_from, getattr(orig_obj, "explain_protected_from", None) or getattr(orig_obj, "returns_protected_from", None))) or bdisp
        gdeps.update(getattr(orig_obj, "result_global_deps", ()))
        gdeps.update(getattr(orig_obj, "explain_global_deps", ()))
        cdeps.update(getattr(orig_obj, "result_call_deps", ()))
        cdeps.update(getattr(orig_obj, "explain_call_deps", ()))
        fdeps.update(getattr(orig_obj, "result_field_deps", ()))
        fdeps.update(getattr(orig_obj, "explain_field_deps", ()))
        for p_prot, p_pfrom, p_rdeps, p_gdeps, p_cdeps, p_int, p_ifrom, p_fdeps in arg_prot_info.values():
            if p_prot:
                prot = True
                prot_from = fullest((prot_from, p_pfrom))
            rdeps.update(p_rdeps)
            gdeps.update(p_gdeps)
            cdeps.update(p_cdeps)
            fdeps.update(p_fdeps)
            integ, integ_from = policy_syntax.min_integrity(integ, integ_from, p_int, p_ifrom)
        o_int = getattr(orig_obj, "returns_integrity", "verified")
        o_ifrom = getattr(orig_obj, "returns_integrity_from", None)
        integ, integ_from = policy_syntax.min_integrity(integ, integ_from, o_int, o_ifrom)
        e_int = getattr(orig_obj, "explain_integrity", "verified")
        e_ifrom = getattr(orig_obj, "explain_integrity_from", None)
        integ, integ_from = policy_syntax.min_integrity(integ, integ_from, e_int, e_ifrom)

    for extra_expr in (expected_expr, desired_expr):
        if extra_expr is not None:
            if c.is_value_protected(extra_expr) or extra_expr.protected:
                prot = True
                prot_from = fullest((prot_from, extra_expr.protected_from or extra_expr.text))
            rdeps.update(extra_expr.role_deps)
            gdeps.update(extra_expr.global_deps)
            cdeps.update(extra_expr.call_deps)
            fdeps.update(extra_expr.field_deps)
            integ, integ_from = policy_syntax.min_integrity(integ, integ_from, extra_expr.integrity, extra_expr.integrity_from)

    for tinfo in target_meta:
        if tinfo[2]:
            prot = True
            prot_from = fullest((prot_from, tinfo[3]))
        rdeps.update(tinfo[4])
        gdeps.update(tinfo[5])
        cdeps.update(tinfo[6])
        fdeps.update(tinfo[7])
        integ, integ_from = policy_syntax.min_integrity(integ, integ_from, tinfo[10], tinfo[11])

    pc_act, pc_src, pc_ln = policy_syntax.current_pc_protected(c)
    if pc_act:
        prot = True
        prot_from = prot_from or f"{pc_src} on line {pc_ln}"
    pc_g, pc_r, pc_c = policy_syntax.current_pc_deps(c)
    gdeps.update(pc_g)
    rdeps.update(pc_r)
    cdeps.update(pc_c)
    pc_ilvl, pc_isrc, pc_iln = policy_syntax.current_pc_integrity(c)
    if pc_ilvl == "opinion":
        integ = "opinion"
        integ_from = integ_from or f"{pc_isrc or 'a model'} (line {pc_iln})"
    pc_ig, pc_ir, pc_ic, pc_if = policy_syntax.current_pc_integrity_deps(c)
    gdeps.update(pc_ig)
    rdeps.update(pc_ir)
    cdeps.update(pc_ic)
    fdeps.update(pc_if)

    if out_mode == "print" and prot:
        s.fail(
            f"You cannot print this explanation because it contains private data ({prot_from or bdisp}). Keep it as a value, filter it to public facts, or explicitly release the explanation as public first.",
            s.toks[0],
            teach="privacy",
        )

    owner_cur = c.workout or c.verb
    if out_mode == "print":
        if gdeps or cdeps:
            c.privacy_global_sinks.append((
                "sink", s.line, (s.toks[0].col, s.toks[0].end),
                "the user-facing explanation", frozenset(gdeps), frozenset(cdeps),
            ))
        if owner_cur is not None:
            for role_name in rdeps:
                owner_cur.disclosed_roles.add(role_name)
                owner_cur.disclosed_role_info.setdefault(
                    role_name, ("the user-facing explanation", s.line)
                )
    if out_binding is not None:
        if out_mode == "set" and out_binding.slot in c.globals.names:
            is_priv_g = out_binding.protected or c.type_contains_protected(out_binding.type)
            policy_syntax.check_pc_mutation(c, s, is_priv_g, f'"{out_binding.slot}"', span=out_target.span if out_target is not None else None)
            if c.verb is not None:
                c.verb.written_globals_set.add(out_binding.slot)
                if rdeps:
                    c.global_write_role_deps.append((c.verb, out_binding.slot, frozenset(rdeps), s.line.number))
            c.record_atomic_mutation(is_global=True)
        if prot:
            out_binding.protected = True
            out_binding.protected_from = fullest((out_binding.protected_from, prot_from)) or bdisp
        out_binding.role_deps = out_binding.role_deps | frozenset(rdeps)
        out_binding.global_deps = out_binding.global_deps | frozenset(gdeps)
        out_binding.call_deps = out_binding.call_deps | frozenset(cdeps)
        out_binding.field_deps = out_binding.field_deps | frozenset(fdeps)
        out_binding.integrity, out_binding.integrity_from = policy_syntax.min_integrity(
            out_binding.integrity, out_binding.integrity_from, integ, integ_from
        )
        if out_binding.slot in c.globals.names and out_binding.integrity == "opinion":
            policy_syntax.record_opinion_write(c, "global", out_binding.slot, out_binding.integrity_from or bdisp, s.line.number)
    elif out_target is not None and out_target.target[0] == "field":
        _, fname, K = out_target.target[1], out_target.target[2], out_target.target[3]
        writer_kinds = tuple(c.kinds[k] for k in c.ancestors(K.name) if k in c.kinds)
        c.writer_guard.authorize(
            writer_kinds, fname, c.unit, c.verb, out_target.text, out_target.span, s.fail_span
        )
        fkey = (K.name, fname)
        is_priv_f = fname in K.private_fields or c.type_contains_protected(out_target.declared)
        policy_syntax.check_pc_mutation(c, s, is_priv_f, out_target.text, span=out_target.span)
        if owner_cur is not None:
            owner_cur.written_fields_set.add(fkey)
        if c.current_reaction_effects is not None:
            c.current_reaction_effects.written_fields_set.add(fkey)
        if not is_priv_f:
            if prot:
                s.fail_span(
                    f"You cannot store private data ({prot_from or bdisp}) in {out_target.text}, because it is not marked private or confidential.",
                    out_target.span,
                    teach="privacy",
                )
            if rdeps and owner_cur is not None:
                for rn in rdeps:
                    owner_cur.disclosed_roles.add(rn)
                    owner_cur.disclosed_role_info.setdefault(rn, (out_target.text, s.line))
            if gdeps or cdeps:
                c.privacy_global_sinks.append(("store", s.line, out_target.span, out_target.text, frozenset(gdeps), frozenset(cdeps)))
        dir_op = (integ == "opinion") or (pc_ilvl == "opinion")
        dir_src = (integ_from or bdisp) if integ == "opinion" else f"{pc_isrc or 'a model'} (line {pc_iln})"
        if dir_op:
            policy_syntax.record_opinion_write(c, "field", fkey, dir_src, s.line.number)
            c.opinion_mutated_kinds.setdefault(K.name, (dir_src, s.line.number))
        elif gdeps or fdeps or cdeps:
            c.field_write_deps.append((fkey, frozenset(gdeps), frozenset(fdeps), frozenset(cdeps), s.line.number))
        if owner_cur is not None and rdeps:
            c.field_write_role_deps.append((owner_cur, fkey, frozenset(rdeps), s.line.number))
            if fkey in c.no_opinion_establish_rules:
                for rn in rdeps:
                    owner_cur.opinion_roles.add(rn)
                    owner_cur.opinion_role_info.setdefault(rn, (out_target.text, s.line))
        c.field_set_opinion_checks.append((
            fkey, out_target.text, bdisp,
            dir_op, dir_src, frozenset(gdeps), frozenset(fdeps), frozenset(rdeps), frozenset(cdeps),
            s.line, out_target.span, owner_cur,
        ))
        c.record_atomic_mutation(kind=K.name)

    c.explain_checks.append((
        tuple(orig_obj for orig_obj, _ in origins),
        out_binding,
        out_target,
        s.line,
        bdisp,
    ))

    b_slot = binding.slot
    b_rtype = c.runtime_type(binding.type)
    exp_fn = expected_expr.fn if expected_expr is not None else None
    des_fn = desired_expr.fn if desired_expr is not None else None
    exp_targets = tuple(explicit_targets)

    def step(env):
        world = env.world
        bval = env.get(b_slot)
        tf = lookup_provenance(world, env, b_slot)
        if mode == "recourse":
            dval = des_fn(env)
            expl = _compute_recourse_explanation(world, env, bdisp, bval, b_rtype, dval, tf, exp_targets)
        elif mode == "why":
            eval_v = exp_fn(env)
            expl = _format_trace_explanation(bdisp, bval, b_rtype, tf, expected_val=eval_v, has_expected=True)
        else:
            expl = _format_trace_explanation(bdisp, bval, b_rtype, tf, has_expected=False)
        if out_mode == "let":
            env.vars[out_slot] = expl
        elif out_mode == "set":
            out_put(env, expl)
            if out_slot is not None:
                clear_provenance(world, env, out_slot)
        else:
            world.out(expl.field("summary"))

    if out_mode == "let" and out_slot is not None:
        step.sym = SAssign("var", out_slot, None, SUnknown(EXPLANATION_KIND, "explanation"), s.line, name=out_binding.name if out_binding else "", val_type=EXPLANATION_KIND)
    else:
        step.sym = SNoop()
    if out_mode == "set" and out_target is not None:
        c.changed_by(out_target, False)
        if out_target.target[0] != "var" or out_slot in c.globals.names:
            c.changing(step)
    return step


def propagate_explain_flags(c):
    call_adj = {}
    for caller, callee, _, _ in getattr(c, "call_edges", ()):
        call_adj.setdefault(id(caller), []).append(callee)
    for caller, callee in getattr(c, "explain_indirect_calls", ()):
        call_adj.setdefault(id(caller), []).append(callee)

    queue = list(getattr(c, "explain_callables", ()))
    seen = set()
    while queue:
        cur = queue.pop()
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        cur.traced_for_explain = True
        for callee in call_adj.get(id(cur), ()):
            queue.append(callee)
        for cw, _ in getattr(cur, "called_workouts", ()):
            queue.append(cw)

    all_objs = []
    seen_objs = set()
    for _, proc in c.procs.every():
        for sh in getattr(proc, "shapes", (proc,)):
            if id(sh) not in seen_objs:
                seen_objs.add(id(sh))
                all_objs.append(sh)
    for _, w in c.workouts.every():
        if id(w) not in seen_objs:
            seen_objs.add(id(w))
            all_objs.append(w)

    for obj in all_objs:
        obj.actual_counterfactual_forbidden = bool(getattr(obj, "direct_counterfactual_forbidden", ())) or _has_opaque_effectful_call(obj)
        obj.explain_actual_asks_user = getattr(obj, "direct_asks_user", None) is not None or getattr(obj, "actual_asks_user", None) is not None

    changed = True
    while changed:
        changed = False
        for obj in all_objs:
            callees = list(call_adj.get(id(obj), ())) + [cw for cw, _ in getattr(obj, "called_workouts", ())]
            for sub in callees:
                if getattr(sub, "actual_counterfactual_forbidden", False) and not obj.actual_counterfactual_forbidden:
                    obj.actual_counterfactual_forbidden = True
                    changed = True
                if getattr(sub, "explain_actual_asks_user", False) and not obj.explain_actual_asks_user:
                    obj.explain_actual_asks_user = True
                    changed = True

    changed = True
    while changed:
        changed = False
        for obj in all_objs:
            callees = list(call_adj.get(id(obj), ())) + [cw for cw, _ in getattr(obj, "called_workouts", ())]
            for sub in callees:
                if (getattr(sub, "explain_protected", False) or getattr(sub, "returns_protected", False)) and not getattr(obj, "explain_protected", False):
                    obj.explain_protected = True
                    obj.explain_protected_from = (
                        getattr(obj, "explain_protected_from", None)
                        or getattr(sub, "explain_protected_from", None)
                        or getattr(sub, "returns_protected_from", None)
                    )
                    changed = True
                if getattr(sub, "explain_global_deps", None) and not sub.explain_global_deps.issubset(obj.explain_global_deps):
                    obj.explain_global_deps.update(sub.explain_global_deps)
                    changed = True
                if getattr(sub, "explain_call_deps", None) and not sub.explain_call_deps.issubset(obj.explain_call_deps):
                    obj.explain_call_deps.update(sub.explain_call_deps)
                    changed = True
                if getattr(sub, "explain_field_deps", None) and not sub.explain_field_deps.issubset(obj.explain_field_deps):
                    obj.explain_field_deps.update(sub.explain_field_deps)
                    changed = True
                if (getattr(sub, "explain_integrity", "verified") == "opinion" or getattr(sub, "returns_integrity", "verified") == "opinion") and getattr(obj, "explain_integrity", "verified") != "opinion":
                    obj.explain_integrity = "opinion"
                    obj.explain_integrity_from = (
                        getattr(obj, "explain_integrity_from", None)
                        or getattr(sub, "explain_integrity_from", None)
                        or getattr(sub, "returns_integrity_from", None)
                    )
                    changed = True

    for origins, out_b, _, _, bdisp in getattr(c, "explain_checks", ()):
        if out_b is None:
            continue
        for orig in origins:
            if getattr(orig, "explain_protected", False) or getattr(orig, "returns_protected", False):
                out_b.protected = True
                out_b.protected_from = fullest((out_b.protected_from, getattr(orig, "explain_protected_from", None) or getattr(orig, "returns_protected_from", None))) or bdisp
            if getattr(orig, "explain_global_deps", None):
                out_b.global_deps = out_b.global_deps | frozenset(orig.explain_global_deps)
            if getattr(orig, "explain_call_deps", None):
                out_b.call_deps = out_b.call_deps | frozenset(orig.explain_call_deps)
            if getattr(orig, "explain_field_deps", None):
                out_b.field_deps = out_b.field_deps | frozenset(orig.explain_field_deps)
            if getattr(orig, "explain_integrity", "verified") == "opinion" or getattr(orig, "returns_integrity", "verified") == "opinion":
                out_b.integrity = "opinion"
                out_b.integrity_from = out_b.integrity_from or getattr(orig, "explain_integrity_from", None) or getattr(orig, "returns_integrity_from", None) or bdisp


def protected_explanation_source(c, expr):
    if not (c.is_value_protected(expr) or getattr(expr, "protected", False)):
        return None
    explained = {id(obj): obj for obj in getattr(c, "explain_callables", ()) if obj is not None}
    for dep in getattr(expr, "call_deps", ()):
        if isinstance(dep, tuple) and len(dep) == 2 and dep[0] == "explain":
            origin = explained.get(dep[1])
            if origin is not None and getattr(origin, "explain_protected", False):
                return getattr(origin, "explain_protected_from", None) or "private information"
    return None
