"""Sentence syntax for continuous dynamics, threshold triggers, and ODE simulation.

Kind rules are checked at every ODE solver step and at every localized crossing
(not continuously between solver steps).
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
import math
import re

from . import _dimensions
from ._locations import never_leave_place
from ._real import RealValue, as_real
from ._real_proof import SRealCall, approximate_amount
from .lexer import EnglishError
from .libraries import calculus, dynamics

MAX_RESETS = 1000
STEPS_AHEAD = 8
_IDENTIFIER = re.compile(r"[a-z_]\w*")
_SIMULTANEOUS_TOL = 1e-12

_COMPARISON_WORDS = (
    (("more", "than"), ">"),
    (("greater", "than"), ">"),
    (("at", "least"), ">="),
    (("at", "most"), "<="),
    (("less", "than"), "<"),
    (("above",), ">"),
    (("over",), ">"),
    (("below",), "<"),
    (("under",), "<"),
)

_COMPARISON_PUNCT = (">=", "<=", ">", "<")

_REAL_FUNCTIONS = {
    "sine": "sin",
    "cosine": "cos",
    "exponential": "exp",
    "natural logarithm": "log",
    "square root": "sqrt",
}


@dataclass(frozen=True)
class ThresholdSpec:
    """Metadata attached to a threshold reaction created by "Whenever <x>'s <f> becomes <cmp> <v>"."""
    kind: str
    field: str
    op: str
    bound_fn: object
    text: str


@dataclass(frozen=True)
class ContinuousModel:
    """Compiled continuous ODE system declared with "Continuously for each <kind>:"."""
    kind_name: str
    kind_word: str
    state_fields: tuple[str, ...]
    state_idents: dict[str, str]
    ident_to_field: dict[str, str]
    equations: dict[str, str]
    state_dimensions: dict[str, calculus.QuantityType]
    field_params: tuple[tuple[str, str, calculus.QuantityType], ...]
    var_params: tuple[tuple[str, object, calculus.QuantityType], ...]
    const_params: tuple[tuple[str, object, calculus.QuantityType], ...]
    line: object


def _models(compiler):
    return compiler.__dict__.setdefault("continuous_dynamics", {})


def _simulations(compiler):
    return compiler.__dict__.setdefault("dynamics_simulations", [])


def _model_for_kind(compiler, kind_name):
    models = _models(compiler)
    for ancestor in compiler.ancestors(kind_name):
        if ancestor in models:
            return models[ancestor]
    return None


def _dynamics_loaded(compiler):
    return "dynamics" in compiler.libraries


def statement_ahead(compiler, s):
    if s.at_word("continuously"):
        return True
    if s.at_word("simulate") and not compiler.verbs_ahead(s):
        return True
    return False


def statement(compiler, s):
    if not _dynamics_loaded(compiler):
        s.fail(
            'Write "Use the dynamics library." before using continuous dynamics or Simulate.',
            s.peek(),
            hint='Add "Use the dynamics library." at the top of the program.',
            teach="sentence_form",
        )
    if s.at_word("continuously"):
        return _define_continuous(compiler, s)
    return _compile_simulate(compiler, s)


def certificate_entries(compiler, file):
    """What a certificate says about each simulation: it is a calculation about a model, not a proof."""
    return [{
        "category": "simulation", "file": file, "line": line.number, "claim": line.text.strip(),
        "detail": "Calculated in small steps with rounded numbers, for the declared rates only. "
                  "Physical safety needs tests with the real equipment.",
    } for _, _, line in _simulations(compiler)]


def _match_comparison(s, offset=0):
    for words, op in _COMPARISON_WORDS:
        if all(s.peek(offset + idx).is_word(word) for idx, word in enumerate(words)):
            return op, len(words)
    tok = s.peek(offset)
    if tok.kind == "PUNCT" and tok.text in _COMPARISON_PUNCT:
        return tok.text, 1
    return None


def threshold_trigger_ahead(compiler, s, kind, fname):
    from .compiler import base

    ftype = base(kind.fields[fname])
    if ftype in compiler.choice_sets:
        return False
    return s.at_word("becomes") and _match_comparison(s, 1) is not None


def _effective_ordered_type(compiler, type_):
    prim = compiler.base_prim(type_)
    inner = approximate_amount(prim)
    return inner if inner is not None else prim


def _is_ordered_type(compiler, type_):
    eff = _effective_ordered_type(compiler, type_)
    return (
        eff in ("number", "money", "percent", "time", "date", "real")
        or eff in compiler.currencies
        or compiler.is_measure_type(eff)
    )


def parse_threshold_trigger(compiler, s, kind, thing_key, fname, is_part, usage):
    from .compiler import Adj, base

    s.expect_word("becomes", hint=usage, teach="reaction_form")
    op_tok = s.peek()
    matched = _match_comparison(s, 0)
    if matched is None:
        s.fail(
            'After "becomes", write a comparison such as "more than 20 metres" or "less than 0 metres".',
            op_tok,
            hint=usage,
            teach="reaction_form",
        )
    op, op_count = matched
    for _ in range(op_count):
        s.next()
    bound_expr = compiler.sum(s)
    compiler.need(s, bound_expr)
    ftype = base(kind.fields[fname])
    btype = base(bound_expr.type)
    feff = _effective_ordered_type(compiler, ftype)
    beff = _effective_ordered_type(compiler, btype)
    compatible = (
        (feff == beff and _is_ordered_type(compiler, ftype))
        or ({feff, beff} <= {"number", "real"})
    )
    if not compatible:
        s.fail_span(
            f'Cannot compare {kind.word}\'s {fname} ({compiler.describe(ftype)}) with {bound_expr.text} '
            f'({compiler.describe(btype)}).',
            bound_expr.span,
            teach="compare_kinds",
        )
    bound_fn = bound_expr.fn
    op_words = s.line.text[op_tok.col:bound_expr.span[1]].strip()
    spec = ThresholdSpec(kind.name, fname, op, bound_fn, f"{kind.word}'s {fname} becomes {op_words}")

    def prop_test(world, thing, fname=fname, op=op, bound_fn=bound_fn):
        firing = getattr(world, "_dynamics_firing", None)
        if firing and (id(prop_test), id(thing)) in firing:
            return True
        cur = thing.fields.get(fname)
        if cur is None:
            return False
        limit = bound_fn(world.globals)
        return _compare_values(cur, op, limit)

    prop_test.threshold_spec = spec
    private = fname in kind.private_fields or bound_expr.protected
    source = f"{kind.word}'s private {fname}" if fname in kind.private_fields else bound_expr.protected_from
    held = never_leave_place(compiler, kind.name)
    if held is not None and not private:
        private, source = True, f"{kind.word}'s {fname} (may never leave the {held})"
    adj = Adj(
        f"{fname}:{op}",
        prop_test,
        spec.text,
        stored=False,
        local=True,
        unit=kind.unit,
        line=s.line,
        mark=f"\0threshold:{fname}:{op}:{compiler.uid()}",
        owner_kind=kind.name,
        protected=private,
        protected_from=source if private else None,
        global_deps=bound_expr.global_deps,
        call_deps=bound_expr.call_deps,
        field_deps=frozenset({(kind.name, fname)}),
    )
    return kind, thing_key, adj, False, op_tok, is_part


def _compare_values(left, op, right):
    if op == ">":
        return left > right
    if op == "<":
        return left < right
    if op == ">=":
        return left >= right
    return left <= right


def _dimensions_of(type_):
    inner = approximate_amount(type_)
    if inner is not None:
        type_ = inner
    if type_ == "real":
        return ()
    return _dimensions.dimensions_for_type(type_)


def _dimension_name(compiler, dimensions):
    if dimensions is None:
        return "non-dimensional value"
    if not dimensions:
        return "number"
    if dimensions == (("time", 1),):
        return "time"
    measure_type = _dimensions.type_for(dimensions)
    label = compiler.measure_label(measure_type)
    raw = str(calculus.QuantityType(dimensions))
    if label and label != "measured value" and label != raw:
        return f"{label} ({raw})"
    return raw


def _suggested_approximate_field(compiler, fname, ftype):
    from .compiler import article

    if ftype == "number":
        return f"{article(fname)} (real)"
    if ftype == "time":
        return f"{article(fname)} (approximate time)"
    if compiler.is_measure_type(ftype):
        return f"{article(fname)} (approximate {compiler.measure_label(ftype)})"
    return None


def _define_continuous(compiler, s):
    from .compiler import Effects, Sentence, article, base, is_opt

    start = s.next()
    if compiler.scope is not compiler.globals:
        s.fail('"Continuously for each ..." belongs at the top level of the program.', start, teach="top_level")
    compiler.needs_block(s, True)
    s.expect_word("for", hint='Write: "Continuously for each <kind>:".', teach="sentence_form")
    s.expect_word("each", hint='Write: "Continuously for each <kind>:".', teach="sentence_form")
    kind_tok = s.peek()
    kind = compiler.read_kind(s)
    compiler.end(s)
    if kind.is_record:
        s.fail(f'"{kind.word}" is a record, and records never change continuously.', kind_tok, teach="kind_form")
    models = _models(compiler)
    if kind.name in models:
        s.fail(f'Continuous dynamics for {article(kind.word)} are already declared.', kind_tok, teach="taken")
    if not s.line.children:
        s.fail('A "Continuously for each ...:" block needs at least one rate equation.', start, teach="sentence_form")

    entries = []
    seen_fields = set()
    subject_scope = compiler.subject_scope(kind.name)
    for child in s.line.children:
        cs = Sentence(child)
        compiler.needs_block(cs, False)
        ftok = cs.peek()
        if cs.eat_word("its"):
            pass
        elif cs.eat_word("the"):
            ck = compiler.read_kind(cs)
            if ck.name != kind.name:
                cs.fail(
                    f'Inside "Continuously for each {kind.word}:", describe rates of {article(kind.word)}.',
                    ftok,
                    teach="sentence_form",
                )
            if cs.peek().kind != "POS":
                cs.fail(f'Write "the {kind.word}\'s <property>" or "Its <property>".', cs.peek(), teach="sentence_form")
            cs.next()
        else:
            cs.fail(
                f'Start each continuous equation with "Its <property> changes at ..." or "The {kind.word}\'s <property> changes at ...".',
                ftok,
                teach="sentence_form",
            )
        pm = compiler.match_member(cs, kind.name)
        if pm is None or pm[0] not in kind.fields:
            compiler.no_member(cs, kind.name)
        fname, fcount = pm
        field_tok = cs.peek()
        for _ in range(fcount):
            cs.next()
        if fname in seen_fields:
            cs.fail(f'The rate of change of "{fname}" is given twice.', field_tok, teach="taken")
        seen_fields.add(fname)
        if fname in kind.permanent_fields:
            cs.fail(f'"{fname}" is permanent and cannot change continuously.', field_tok, teach="permanent")
        if f"{kind.word} {fname} history entry" in compiler.kinds:
            cs.fail(f'"{fname}" is historical, and a continuous change has no single day to record.', field_tok,
                    hint=f'Leave out "historical", or copy "{fname}" into a historical property when the simulation ends.',
                    teach="types")
        raw_ftype = kind.fields[fname]
        if is_opt(raw_ftype):
            cs.fail(f'"{fname}" may be nothing, so it cannot change continuously.', field_tok, teach="maybe_nothing")
        ftype = base(raw_ftype)
        approx_inner = approximate_amount(ftype)
        if approx_inner is None and ftype != "real":
            suggestion = _suggested_approximate_field(compiler, fname, ftype)
            if suggestion is not None:
                cs.fail(
                    f'Simulated values are approximate, so "{fname}" cannot be exact {compiler.type_text(ftype)}.',
                    field_tok,
                    hint=f'Declare it as "{suggestion}".',
                    teach="rounding",
                )
            cs.fail(
                f'"{fname}" is {compiler.describe(ftype)}, which cannot change continuously.',
                field_tok,
                teach="types",
            )
        lhs_dim = _dimensions_of(ftype)
        if lhs_dim is None or _dimensions.has_origin(lhs_dim):
            cs.fail(f'"{fname}" must be a linear measured or real quantity to change continuously.', field_tok, teach="arith")
        cs.expect_word("changes", hint=f'Write: "Its {fname} changes at ...".', teach="sentence_form")
        cs.expect_word("at", hint=f'Write: "Its {fname} changes at ...".', teach="sentence_form")
        saved_scope = compiler.scope
        effects = Effects(subject_scope)
        compiler.scope = subject_scope
        saved_reaction, compiler.current_reaction_effects = compiler.current_reaction_effects, effects
        try:
            with compiler.recording(effects):
                rhs = compiler.expr(cs)
        finally:
            compiler.scope, compiler.current_reaction_effects = saved_scope, saved_reaction
        compiler.__dict__.setdefault("dynamics_rates", {}).setdefault(kind.name, []).append(effects)
        compiler.end(cs)
        compiler.need(cs, rhs)
        if (effects.direct_effects or effects.direct_waits is not None
                or effects.direct_reads_external is not None or effects.direct_asks_user is not None):
            cs.fail_span(
                "A rate of change can't wait, ask, or do anything outside the program.",
                rhs.span,
                teach="working_out",
            )
        rhs_prim = compiler.base_prim(rhs.type)
        rhs_dim = _dimensions_of(rhs_prim)
        if rhs_dim is None or _dimensions.has_origin(rhs_dim):
            cs.fail_span(
                f'The rate of change of "{fname}" must be a linear measured or real quantity, not {compiler.describe(rhs.type)}.',
                rhs.span,
                teach="arith",
            )
        expected_dim = _dimensions.combine_dimensions(lhs_dim, (("time", 1),), -1)
        if rhs_dim != expected_dim:
            cs.fail_span(
                f'The rate of change of "{fname}" ({_dimension_name(compiler, lhs_dim)}) must have dimension '
                f'{_dimension_name(compiler, expected_dim)}, not {_dimension_name(compiler, rhs_dim)}.',
                rhs.span,
                teach="arith",
            )
        compiler.check_store_privacy(
            cs, rhs, fname in kind.private_fields, raw_ftype, f"{article(kind.word)}'s {fname}", span=rhs.span)
        entries.append((fname, lhs_dim, rhs, child, cs))

    state_fields = tuple(item[0] for item in entries)
    state_idents = {fname: f"s_{idx}" for idx, fname in enumerate(state_fields)}
    ident_to_field = {ident: fname for fname, ident in state_idents.items()}
    state_dimensions = {state_idents[fname]: calculus.QuantityType(lhs_dim) for fname, lhs_dim, _, _, _ in entries}
    field_param_map = {}
    var_param_map = {}
    const_param_list = []
    param_counter = [0]
    equations = {}

    for fname, _, rhs, _, cs in entries:
        if rhs.sym is None:
            cs.fail_span(
                "I can't follow this rate of change. Use the kind's properties, numbers and arithmetic.",
                rhs.span,
                teach="arith",
            )
        eq_str = _lower_rate_sym(
            compiler, rhs.sym, kind, state_idents, field_param_map, var_param_map, const_param_list, param_counter, cs, rhs.span
        )
        equations[state_idents[fname]] = eq_str

    field_params = tuple((ident, field_name, qty) for field_name, (ident, qty) in field_param_map.items())
    var_params = tuple((ident, slot, qty) for slot, (ident, qty) in var_param_map.items())
    const_params = tuple(const_param_list)
    variables = dict(state_dimensions)
    for ident, _, qty in (*field_params, *var_params, *const_params):
        variables[ident] = qty
    variables["t"] = dynamics.TIME
    for fname, _, rhs, _, cs in entries:
        ident = state_idents[fname]
        try:
            parsed = calculus.parse_expression(equations[ident], variables)
        except ValueError as error:
            cs.fail_span(str(error), rhs.span, teach="arith")
        expected_qty = state_dimensions[ident].divided_by(dynamics.TIME)
        if parsed.quantity_type != expected_qty:
            cs.fail_span(
                f'The rate of change of "{fname}" must have dimension {expected_qty}, not {parsed.quantity_type}.',
                rhs.span,
                teach="arith",
            )

    models[kind.name] = ContinuousModel(
        kind_name=kind.name,
        kind_word=kind.word,
        state_fields=state_fields,
        state_idents=state_idents,
        ident_to_field=ident_to_field,
        equations=equations,
        state_dimensions=state_dimensions,
        field_params=field_params,
        var_params=var_params,
        const_params=const_params,
        line=s.line,
    )
    return None


def _alloc_param(counter):
    ident = f"p_{counter[0]}"
    counter[0] += 1
    return ident


def _rational_literal(value):
    if isinstance(value, RealValue):
        value = Fraction.from_float(value.value)
    else:
        value = Fraction(value)
    if value.denominator == 1:
        return f"({value.numerator})"
    return f"({value.numerator}/{value.denominator})"


def _lower_rate_sym(compiler, sym, kind, state_idents, field_param_map, var_param_map,
                    const_param_list, param_counter, s, span):
    from .compiler import article
    from .prover import SBin, SConst, SField, SNeg, SVar

    if isinstance(sym, SConst):
        dim = _dimensions_of(sym.type_)
        if dim is None:
            s.fail_span("A rate of change can use only numbers and measures.", span, teach="arith")
        if not dim:
            return _rational_literal(sym.value)
        ident = _alloc_param(param_counter)
        const_param_list.append((ident, sym.value, calculus.QuantityType(dim)))
        return ident

    if isinstance(sym, SField):
        if isinstance(sym.target, SVar) and sym.target.slot == kind.name:
            if sym.prop in state_idents:
                return state_idents[sym.prop]
            if sym.prop in kind.fields:
                entry = field_param_map.get(sym.prop)
                if entry is None:
                    dim = _dimensions_of(compiler.base_prim(kind.fields[sym.prop]))
                    if dim is None or _dimensions.has_origin(dim):
                        s.fail_span(
                            f'"{sym.prop}" is not a linear measured or numeric property.',
                            span,
                            teach="arith",
                        )
                    ident = _alloc_param(param_counter)
                    entry = (ident, calculus.QuantityType(dim))
                    field_param_map[sym.prop] = entry
                return entry[0]
        s.fail_span(
            f"A rate of change for {article(kind.word)} can read only that {kind.word}'s own properties.",
            span,
            teach="arith",
        )

    if isinstance(sym, SVar):
        dim = _dimensions_of(compiler.base_prim(sym.type_))
        if dim is None or _dimensions.has_origin(dim):
            s.fail_span("A rate of change can use only names that hold numbers or measures.", span, teach="arith")
        entry = var_param_map.get(sym.slot)
        if entry is None:
            ident = _alloc_param(param_counter)
            entry = (ident, calculus.QuantityType(dim))
            var_param_map[sym.slot] = entry
        return entry[0]

    if isinstance(sym, SNeg):
        inner = _lower_rate_sym(
            compiler, sym.inner, kind, state_idents, field_param_map, var_param_map, const_param_list, param_counter, s, span
        )
        return f"(-({inner}))"

    if isinstance(sym, SBin):
        if sym.op not in ("+", "-", "*", "/", "^", "**"):
            s.fail_span(f"A rate of change can't use \"{sym.op}\".", span, teach="arith")
        left_str = _lower_rate_sym(
            compiler, sym.left, kind, state_idents, field_param_map, var_param_map, const_param_list, param_counter, s, span
        )
        if (sym.op == "/" and isinstance(sym.right, SConst)
                and _dimensions_of(sym.right.type_) == ()
                and _dimensions_of(sym.type_) == ()
                and _dimensions_of(sym.left.type_)):
            left_dim = _dimensions_of(sym.left.type_)
            ident = _alloc_param(param_counter)
            const_param_list.append((ident, sym.right.value, calculus.QuantityType(left_dim)))
            right_str = ident
        else:
            right_str = _lower_rate_sym(
                compiler, sym.right, kind, state_idents, field_param_map, var_param_map, const_param_list, param_counter, s, span
            )
        op = "^" if sym.op == "**" else sym.op
        return f"({left_str} {op} {right_str})"

    if isinstance(sym, SRealCall):
        fn_name = _REAL_FUNCTIONS.get(sym.name)
        if fn_name is None:
            s.fail_span(
                f"A rate of change can't use \"{sym.name}\".",
                span,
                teach="arith",
            )
        inner = _lower_rate_sym(
            compiler, sym.inner, kind, state_idents, field_param_map, var_param_map, const_param_list, param_counter, s, span
        )
        return f"{fn_name}({inner})"

    s.fail_span(
        "A rate of change can use the kind's properties, numbers, arithmetic, sine, cosine, exponential, "
        "natural logarithm and square root.",
        span,
        teach="arith",
    )


def _reaction_waits(effects, seen=None):
    if getattr(effects, "debounced", False) or getattr(effects, "direct_waits", None) is not None:
        return True
    if seen is None:
        seen = set()
    ident = id(effects)
    if ident in seen:
        return False
    seen.add(ident)
    for callee, _ in getattr(effects, "called_procs", ()):
        callee_eff = getattr(callee, "effects", None)
        if callee_eff is not None and _reaction_waits(callee_eff, seen):
            return True
    return False


def _kinds_related(compiler, a, b):
    return a == b or compiler.is_subkind(a, b) or compiler.is_subkind(b, a)


def _matching_continuous_field(compiler, field_deps, models):
    for dep_kind, dep_field in field_deps:
        for model_kind, model in models.items():
            if dep_field in model.state_fields and _kinds_related(compiler, dep_kind, model_kind):
                return model, dep_field
    return None


def _sym_field_deps(sym, seen=None):
    from dataclasses import fields as dc_fields, is_dataclass
    from .prover import SField, SVar

    deps = set()
    if seen is None:
        seen = set()
    if sym is None or isinstance(sym, (str, bytes, int, float, bool, Fraction)):
        return deps
    ident = id(sym)
    if ident in seen:
        return deps
    seen.add(ident)
    if isinstance(sym, SField):
        if isinstance(sym.target, SVar) and isinstance(sym.target.type_, str):
            deps.add((sym.target.type_.rstrip("?"), sym.prop))
        deps.update(_sym_field_deps(sym.target, seen))
        return deps
    if isinstance(sym, (tuple, list, set, frozenset)):
        for item in sym:
            deps.update(_sym_field_deps(item, seen))
        return deps
    if is_dataclass(sym):
        for field in dc_fields(sym):
            deps.update(_sym_field_deps(getattr(sym, field.name), seen))
    return deps


def _history_rule_deps(rule):
    from .compiler import Adj

    deps = set()
    if rule.prop and rule.owner_kind:
        deps.add((rule.owner_kind, rule.prop))
    for fn in (rule.remember, rule.fn):
        for cell in getattr(fn, "__closure__", None) or ():
            val = cell.cell_contents
            if isinstance(val, Adj) and val.field_deps:
                deps.update(val.field_deps)
    return deps


def _report_post_error(compiler, message, line, hint, teach, linting):
    error = EnglishError(message, line, hint=hint, teach=teach)
    if linting and compiler.lint is not None:
        compiler.lint.add(error, "error")
    else:
        raise error


def check_post(compiler, linting=False):
    """Validate all reactions, keeps, and history rules once every sentence has been compiled."""
    from .compiler import article

    models = _models(compiler)
    if not models:
        return

    for reacting, effects in compiler.reaction_effects:
        for model_kind in models:
            if _kinds_related(compiler, reacting, model_kind) and _reaction_waits(effects):
                _report_post_error(
                    compiler,
                    "A continuous simulation cannot run with a waiting or delayed Whenever reaction on the same kind.",
                    getattr(effects, "line", None),
                    None,
                    "strand_place",
                    linting,
                )

    for _, effects, adjs in getattr(compiler, "reaction_integrity_records", ()):
        for adj in adjs:
            spec = getattr(adj.fn, "threshold_spec", None)
            if spec is not None:
                continue
            hit = _matching_continuous_field(compiler, getattr(adj, "field_deps", frozenset()), models)
            if hit is not None:
                model, fname = hit
                _report_post_error(
                    compiler,
                    f'Continuous simulation cannot track "Whenever {adj.source}" because it depends on continuously changing "{fname}".',
                    getattr(effects, "line", None) or adj.line,
                    f'Use a threshold trigger instead, such as "Whenever {article(model.kind_word)}\'s {fname} becomes more than ...:".',
                    "reaction_form",
                    linting,
                )

    for keep_eff in getattr(compiler, "keeper_effects", ()):
        kline = getattr(keep_eff, "line", None)
        for key, _, line in getattr(keep_eff, "changes", ()):
            if key[0] == "field":
                hit = _matching_continuous_field(compiler, ((key[1], key[2]),), models)
                if hit is not None:
                    _, fname = hit
                    _report_post_error(
                        compiler,
                        f'"{fname}" changes continuously, so it cannot also be maintained by Keep.',
                        kline or line,
                        None,
                        "keep_form",
                        linting,
                    )
        hit = _matching_continuous_field(compiler, getattr(keep_eff, "field_deps", frozenset()), models)
        if hit is not None:
            _, fname = hit
            _report_post_error(
                compiler,
                f'A Keep sentence cannot depend on continuously changing "{fname}" because Keep only runs between turns, not during simulation.',
                kline,
                None,
                "keep_form",
                linting,
            )

    for kname, fname, _, sym, _, _, kline in getattr(compiler, "keepers_sym", ()):
        hit = _matching_continuous_field(compiler, _sym_field_deps(sym), models)
        if hit is not None:
            _, dep_field = hit
            _report_post_error(
                compiler,
                f'A Keep sentence for "{fname}" cannot depend on continuously changing "{dep_field}" because Keep only runs between turns.',
                kline,
                None,
                "keep_form",
                linting,
            )

    for kind in compiler.kinds.values():
        for hrule in getattr(kind, "history_rules", ()):
            hit = _matching_continuous_field(compiler, _history_rule_deps(hrule), models)
            if hit is not None:
                _, fname = hit
                _report_post_error(
                    compiler,
                    f'A history rule ("{hrule.text}") cannot depend on continuously changing "{fname}" because history is only recorded between turns.',
                    hrule.line,
                    None,
                    "history_rule",
                    linting,
                )


def _compile_simulate(compiler, s):
    from .compiler import article, base
    from .prover import SMutate, SSeq
    from .runtime import alive

    start = s.next()
    compiler.needs_block(s, False)
    if compiler.workout is not None:
        s.fail("Working something out cannot run a simulation.", start, teach="working_out")
    target_expr = None
    is_collection = False
    if s.eat_word("every", "each"):
        kind = compiler.read_kind(s)
        is_collection = True
        targets_fn = lambda env, k=kind.name: tuple(t for t in env.world.things.get(k, ()) if not t.removed)
    elif s.eat_word("all"):
        nm = compiler.match_noun(s, plural_only=True)
        if nm is None:
            s.fail('After "Simulate all", name a plural kind such as "vehicles".', s.peek(), teach="sentence_form")
        for _ in range(nm[1]):
            s.next()
        kind = compiler.kinds[nm[0]]
        is_collection = True
        targets_fn = lambda env, k=kind.name: tuple(t for t in env.world.things.get(k, ()) if not t.removed)
    else:
        target_expr = compiler.primary(s)
        compiler.need(s, target_expr)
        tkey = base(target_expr.type)
        if tkey not in compiler.kinds:
            s.fail_span(
                f'Cannot simulate {target_expr.text}: it is {compiler.describe(target_expr.type)}, not a thing.',
                target_expr.span,
                teach="types",
            )
        kind = compiler.kinds[tkey]
        tfn = target_expr.fn
        targets_fn = lambda env, tfn=tfn: (alive(tfn(env)),)

    model = _model_for_kind(compiler, kind.name)
    if model is None:
        s.fail(
            f'No continuous dynamics have been declared for {article(kind.word)}.',
            start,
            hint=f'Write "Continuously for each {kind.word}:" before simulating.',
            teach="sentence_form",
        )
    s.expect_word("for", hint='Write: "Simulate every <kind> for <time> with a step of <time>."', teach="sentence_form")
    dur_expr = compiler.sum(s)
    compiler.need(s, dur_expr)
    if compiler.base_prim(dur_expr.type) != "time":
        s.fail_span(
            f'A simulation duration must be a length of time, not {compiler.describe(dur_expr.type)}.',
            dur_expr.span,
            teach="time",
        )
    if dur_expr.literal and dur_expr.fn(None) < 0:
        s.fail_span("A simulation duration cannot be negative.", dur_expr.span, teach="time")
    s.expect_word("with", hint='Write: "with a step of 0.01 seconds."', teach="sentence_form")
    s.eat_word("a")
    s.expect_word("step", hint='Write: "with a step of 0.01 seconds."', teach="sentence_form")
    s.eat_word("of")
    step_expr = compiler.expr(s)
    compiler.need(s, step_expr)
    if compiler.base_prim(step_expr.type) != "time":
        s.fail_span(
            f'A simulation step must be a length of time, not {compiler.describe(step_expr.type)}.',
            step_expr.span,
            teach="time",
        )
    if step_expr.literal and step_expr.fn(None) <= 0:
        s.fail_span("A simulation step must be greater than zero.", step_expr.span, teach="time")
    compiler.end(s)

    _simulations(compiler).append((kind.name, model, s.line))
    for rate in compiler.__dict__.get("dynamics_rates", {}).get(model.kind_name, ()):
        compiler.note_use(rate)
    writer_kinds = tuple(compiler.kinds[name] for name in compiler.ancestors(kind.name) if name in compiler.kinds)
    for fname in model.state_fields:
        compiler.writer_guard.authorize(
            writer_kinds, fname, compiler.unit, compiler.verb, f"{article(kind.word)}'s {fname}",
            (start.col, start.end), s.fail_span)
        if fname not in kind.private_fields:
            described = f"{article(kind.word)}'s {fname}"
            for length in (dur_expr, step_expr):
                compiler.check_store_privacy(s, length, False, kind.fields[fname], described, span=length.span)
            if not is_collection:
                compiler.check_picked_change(s, target_expr, described, target_expr.span)
        compiler.affects("set", ("field", kind.name, fname, None))
    compiler.record_atomic_mutation(kind=kind.name)

    dur_fn = dur_expr.fn
    step_fn = step_expr.fn
    line = s.line
    collection_kind = kind.name if is_collection else None

    def step(env, model=model, targets_fn=targets_fn, collection_kind=collection_kind,
             dur_fn=dur_fn, step_fn=step_fn, line=line):
        _run_simulation(env.world, env, model, targets_fn(env), collection_kind, dur_fn(env), step_fn(env), line)

    expr_syms = tuple(
        item.sym for item in (target_expr, dur_expr, step_expr)
        if item is not None and item.sym is not None
    )
    muts = tuple(
        SMutate("field", prop=fname, thing_kind=kind.name, exprs=expr_syms if idx == 0 else (), line=line)
        for idx, fname in enumerate(model.state_fields)
    ) + (SMutate("simulate", thing_kind=kind.name, line=line),)
    step.sym = SSeq(muts)
    step.line = line
    return step


def _as_float(value, line):
    if isinstance(value, RealValue):
        val = value.value
    else:
        try:
            val = float(value)
        except (TypeError, ValueError, OverflowError):
            raise EnglishError("A continuous state value must be a finite number.", line, stage="run", recoverable=True) from None
    if not math.isfinite(val):
        raise EnglishError("A continuous state value must be finite.", line, stage="run", recoverable=True)
    return val


def _watched_reactions(world, model, thing):
    ancestors = set(world._thing_ancestors(thing.kind))
    state_set = set(model.state_fields)
    watched = []
    for order, reaction in enumerate(world.reactions):
        spec = getattr(reaction.test, "threshold_spec", None)
        if spec is None or spec.field not in state_set:
            continue
        if reaction.kind not in ancestors:
            continue
        if reaction.thing is not None:
            target = reaction.thing if not isinstance(reaction.thing, str) else world.named.get(reaction.thing)
            if target is not thing:
                continue
        watched.append((order, reaction, spec))
    return watched


def _rewrite_equation(equation, mapping):
    if not mapping:
        return equation
    pattern = re.compile(r"\b(" + "|".join(re.escape(key) for key in mapping) + r")\b")
    return pattern.sub(lambda match: mapping[match.group(1)], equation)


def _build_combined_system(world, env, model, active_things, line):
    equations = {}
    state = {}
    state_dims = {}
    params = {}
    param_dims = {}
    ident_info = {}
    thing_idents = {}
    crossing_map = {}
    crossing_pairs = []

    shared_sub = {}
    for idx, (ident, slot, qty) in enumerate(model.var_params):
        c_ident = f"vp_{idx}"
        shared_sub[ident] = c_ident
        params[c_ident] = _as_float(env.get(slot), line)
        param_dims[c_ident] = qty
    for idx, (ident, value, qty) in enumerate(model.const_params):
        c_ident = f"cp_{idx}"
        shared_sub[ident] = c_ident
        params[c_ident] = _as_float(value, line)
        param_dims[c_ident] = qty

    for t_idx, thing in enumerate(active_things):
        sub = dict(shared_sub)
        per_field = {}
        for s_idx, fname in enumerate(model.state_fields):
            old_ident = model.state_idents[fname]
            c_ident = f"x_{t_idx}_{s_idx}"
            sub[old_ident] = c_ident
            per_field[fname] = c_ident
            state[c_ident] = _as_float(thing.fields[fname], line)
            state_dims[c_ident] = model.state_dimensions[old_ident]
            ident_info[c_ident] = (thing, fname)
        thing_idents[id(thing)] = per_field
        for p_idx, (old_ident, fname, qty) in enumerate(model.field_params):
            c_ident = f"fp_{t_idx}_{p_idx}"
            sub[old_ident] = c_ident
            params[c_ident] = _as_float(thing.fields[fname], line)
            param_dims[c_ident] = qty
        for fname in model.state_fields:
            old_ident = model.state_idents[fname]
            equations[per_field[fname]] = _rewrite_equation(model.equations[old_ident], sub)
        for rx_order, reaction, spec in _watched_reactions(world, model, thing):
            boundary = _as_float(spec.bound_fn(world.globals), line)
            c_ident = per_field[spec.field]
            key = (c_ident, boundary)
            if key not in crossing_map:
                crossing_map[key] = []
                crossing_pairs.append(key)
            crossing_map[key].append((thing.serial, rx_order, reaction, spec, boundary, thing))

    return equations, state, state_dims, params, param_dims, ident_info, thing_idents, crossing_map, crossing_pairs


def _eval_combined_rates(equations, state, state_dims, params, param_dims):
    dimensions = {**state_dims, **param_dims, "t": dynamics.TIME}
    values = {**state, **params, "t": 0.0}
    rates = {}
    for ident, source in equations.items():
        used = {name for name in _IDENTIFIER.findall(source) if name in dimensions}
        variables = {name: dimensions[name] for name in used}
        parsed = calculus.parse_expression(source, variables)
        rates[ident] = float(calculus.evaluate_expression(parsed, {name: values[name] for name in used}, variables))
    return rates


def _solve_segment(equations, state, state_dims, params, param_dims, duration, step_size, crossing_pairs, line):
    try:
        return dynamics.solve_ode(
            equations,
            state,
            state_dims,
            duration,
            step_size,
            time_dimension=dynamics.TIME,
            time_variable="t",
            crossings=crossing_pairs,
            parameters=params,
            parameter_dimensions=param_dims,
        )
    except EnglishError as error:
        if error.line is None:
            error.line = line
        error.recoverable = True
        raise
    except ValueError as error:
        raise EnglishError(str(error), line, stage="run", recoverable=True) from None


def _state_at_time(equations, state_dims, solution, time_values, params, param_dims, target_t, line):
    idx = bisect_right(time_values, target_t) - 1
    if idx < 0:
        idx = 0
    base_t = time_values[idx]
    base_state = {ident: solution.states[idx][ident].value for ident in equations}
    dt = target_t - base_t
    if dt <= 1e-15 * max(1.0, abs(target_t)):
        return base_state
    sub = _solve_segment(equations, base_state, state_dims, params, param_dims, dt, dt, (), line)
    return {ident: sub.states[-1][ident].value for ident in equations}


def _crossing_action(spec, was_active, val_b, val_e, val_a, rate_e, boundary, c, rem):
    at_start = c.before.value == 0.0 and c.after.value == 0.0
    at_end = rem - c.estimated_time.value <= 1e-15 * max(1.0, rem)
    op = spec.op
    if was_active:
        if at_start:
            if op in (">", ">=") and rate_e < 0.0:
                return "deactivate"
            if op in ("<", "<=") and rate_e > 0.0:
                return "deactivate"
            return "ignore"
        if op == ">" and (val_a <= boundary and rate_e <= 0.0):
            return "deactivate"
        if op == "<" and (val_a >= boundary and rate_e >= 0.0):
            return "deactivate"
        if op == ">=" and (val_a < boundary or (val_a == boundary and rate_e < 0.0)):
            return "deactivate"
        if op == "<=" and (val_a > boundary or (val_a == boundary and rate_e > 0.0)):
            return "deactivate"
        return "ignore"

    if at_start:
        if op == ">" and rate_e > 0.0 and not at_end:
            return "fire"
        if op == "<" and rate_e < 0.0 and not at_end:
            return "fire"
        if op == ">=" and rate_e >= 0.0:
            return "fire"
        if op == "<=" and rate_e <= 0.0:
            return "fire"
        return "ignore"

    if op == ">":
        if val_a > boundary or (not at_end and rate_e > 0.0):
            return "fire"
        return "ignore"
    if op == "<":
        if val_a < boundary or (not at_end and rate_e < 0.0):
            return "fire"
        return "ignore"
    if op == ">=":
        if val_b < boundary and (val_a >= boundary or val_e >= boundary or rate_e >= 0.0):
            return "fire"
        return "ignore"
    if val_b > boundary and (val_a <= boundary or val_e <= boundary or rate_e <= 0.0):
        return "fire"
    return "ignore"


def _post_reset_active(spec, value, boundary, rate):
    tol = 1e-12 * max(1.0, abs(boundary))
    op = spec.op
    if op in (">", ">="):
        if value > boundary + tol:
            return True
        if value < boundary - tol:
            return False
        return rate >= 0.0
    if value < boundary - tol:
        return True
    if value > boundary + tol:
        return False
    return rate <= 0.0


def _write_combined_state(ident_info, state_values, snap=None):
    for c_ident, (thing, fname) in ident_info.items():
        val = state_values[c_ident]
        if isinstance(val, RealValue):
            val = val.value
        if snap is not None and snap[0] is thing and snap[1] == fname:
            boundary = snap[2]
            if abs(val - boundary) <= 1e-9 * max(1.0, abs(boundary)):
                val = boundary
        thing.fields[fname] = RealValue(val)


def _check_step_rules(world, things, at_time, line):
    if not world.rules:
        return
    for thing in sorted(things, key=lambda item: item.serial):
        if thing.removed:
            continue
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise EnglishError(
                    f'That would break a rule during simulation at {at_time} seconds: "{rule.text}"',
                    line,
                    stage="run",
                    recoverable=True,
                    hint=f"(It was {thing.name} that changed; rules are checked at solver steps and crossings, not continuously between steps.)",
                    teach="rule_broken",
                )


def _check_all_rules(world, line):
    if not world.rules:
        return
    seen = set()
    alive_things = []
    for items in world.things.values():
        for thing in items:
            if id(thing) not in seen and not thing.removed:
                seen.add(id(thing))
                alive_things.append(thing)
    for thing in sorted(alive_things, key=lambda item: item.serial):
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise EnglishError(
                    f'That would break a rule: "{rule.text}"',
                    line,
                    stage="run",
                    recoverable=True,
                    hint=f"(It was {thing.name} that changed; rules are checked at solver steps and crossings, not continuously between steps.)",
                    teach="rule_broken",
                )


def _sync_active_things(world, model, active_things, collection_kind, was_active):
    alive_list = [thing for thing in active_things if not thing.removed]
    known_ids = {id(thing) for thing in alive_list}
    if collection_kind is not None:
        for candidate in world.things.get(collection_kind, ()):
            if not candidate.removed and id(candidate) not in known_ids:
                alive_list.append(candidate)
                known_ids.add(id(candidate))
                for _, reaction, _ in _watched_reactions(world, model, candidate):
                    was_active[(id(reaction), id(candidate))] = bool(reaction.test(world, candidate))
    alive_list.sort(key=lambda item: item.serial)
    return alive_list


def _simulate_system(world, env, model, initial_targets, collection_kind, total_duration, step_size, line):
    """Advance every targeted thing together on one shared clock with sound crossing detection."""
    t_end = float(total_duration)
    t_cur = 0.0
    step_float = float(step_size)
    resets = 0
    was_active = {}
    active_things = sorted((t for t in initial_targets if not t.removed), key=lambda item: item.serial)
    for thing in active_things:
        for _, reaction, _ in _watched_reactions(world, model, thing):
            was_active[(id(reaction), id(thing))] = bool(reaction.test(world, thing))

    while t_end - t_cur > 1e-15 * max(1.0, t_end):
        active_things = _sync_active_things(world, model, active_things, collection_kind, was_active)
        if not active_things:
            return
        (equations, cur_state, state_dims, params, param_dims,
         ident_info, _, crossing_map, crossing_pairs) = _build_combined_system(
            world, env, model, active_things, line
        )
        if world.hold is not None:
            world.hold.derived.update(ident_info.values())
        rem = t_end - t_cur
        chunk = min(rem, STEPS_AHEAD * step_float)
        while True:
            try:
                solution = _solve_segment(
                    equations, cur_state, state_dims, params, param_dims, chunk, step_size, crossing_pairs, line
                )
                break
            except EnglishError:
                if not crossing_pairs or chunk <= step_float * 1.0000001:
                    raise
                chunk = max(step_float, chunk / 4.0)

        time_values = [item.value for item in solution.times]
        tol = _SIMULTANEOUS_TOL * max(1.0, t_end)
        earliest_unc = None
        for unc in solution.unresolved_crossings:
            if earliest_unc is None or unc.before.value < earliest_unc.before.value:
                earliest_unc = unc

        crossings_sorted = sorted(
            solution.crossings,
            key=lambda est: (est.estimated_time.value, ident_info[est.state][0].serial),
        )

        trigger_candidates = []
        first_trigger_time = None
        pending_deactivations = []
        state_cache = {}

        def cached_state(target_t):
            state_val = state_cache.get(target_t)
            if state_val is None:
                state_val = _state_at_time(
                    equations, state_dims, solution, time_values, params, param_dims, target_t, line
                )
                state_cache[target_t] = state_val
            return state_val

        for est in crossings_sorted:
            if first_trigger_time is not None and est.estimated_time.value > first_trigger_time + tol:
                break
            key = (est.state, est.boundary.value)
            matches = crossing_map.get(key, ())
            if not matches:
                continue
            state_b = cached_state(est.before.value)
            state_e = cached_state(est.estimated_time.value)
            state_a = cached_state(est.after.value)
            rates_e = _eval_combined_rates(equations, state_e, state_dims, params, param_dims)
            if rates_e[est.state] == 0.0 and est.after.value == 0.0:
                soon = cached_state(solution.times[1].value / 1024)
                rates_e[est.state] = soon[est.state] - est.boundary.value
            for serial, rx_order, reaction, spec, boundary, thing in matches:
                akey = (id(reaction), id(thing))
                action = _crossing_action(
                    spec,
                    was_active.get(akey, False),
                    state_b[est.state],
                    state_e[est.state],
                    state_a[est.state],
                    rates_e[est.state],
                    boundary,
                    est,
                    rem,
                )
                if action == "deactivate":
                    pending_deactivations.append((est.estimated_time.value, akey))
                elif action == "fire":
                    if first_trigger_time is None:
                        first_trigger_time = est.estimated_time.value
                    trigger_candidates.append((serial, rx_order, est, state_e, reaction, spec, boundary, thing))

        if not trigger_candidates:
            if earliest_unc is not None:
                thing_u, fname_u = ident_info[earliest_unc.state]
                raise EnglishError(
                    f'A boundary crossing of "{fname_u}" on {thing_u.name} at {earliest_unc.boundary.value} '
                    f'could not be ruled out between {t_cur + earliest_unc.before.value} and '
                    f'{t_cur + earliest_unc.after.value} seconds; use a smaller step.',
                    line,
                    stage="run",
                    recoverable=True,
                )
            for _, akey in pending_deactivations:
                was_active[akey] = False
            for step_idx in range(1, len(solution.states)):
                _write_combined_state(ident_info, solution.states[step_idx])
                _check_step_rules(world, active_things, t_cur + solution.times[step_idx].value, line)
            t_cur += chunk
            continue

        if earliest_unc is not None and earliest_unc.before.value <= first_trigger_time + tol:
            thing_u, fname_u = ident_info[earliest_unc.state]
            raise EnglishError(
                f'A boundary crossing of "{fname_u}" on {thing_u.name} at {earliest_unc.boundary.value} '
                f'could not be ruled out between {t_cur + earliest_unc.before.value} and '
                f'{t_cur + earliest_unc.after.value} seconds; use a smaller step.',
                line,
                stage="run",
                recoverable=True,
            )

        trigger_candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, est, state_e, reaction, spec, boundary, triggered_thing = trigger_candidates[0]
        t_cross = est.estimated_time.value

        for deact_t, akey in pending_deactivations:
            if deact_t <= t_cross + tol:
                was_active[akey] = False

        for step_idx in range(1, len(solution.states)):
            step_t = solution.times[step_idx].value
            if step_t >= t_cross - 1e-15 * max(1.0, t_end):
                break
            _write_combined_state(ident_info, solution.states[step_idx])
            _check_step_rules(world, active_things, t_cur + step_t, line)

        resets += 1
        if resets > MAX_RESETS:
            raise EnglishError(
                f"Simulation stopped after {MAX_RESETS} resets (possible Zeno behaviour).",
                line,
                stage="run",
                recoverable=True,
            )

        _write_combined_state(ident_info, state_e, snap=(triggered_thing, spec.field, boundary))
        _check_step_rules(world, active_things, t_cur + t_cross, line)
        t_cur += t_cross

        firing = getattr(world, "_dynamics_firing", None)
        if firing is None:
            firing = set()
            world._dynamics_firing = firing
        token = (id(reaction.test), id(triggered_thing))
        firing.add(token)
        try:
            reaction.run(world, triggered_thing)
        finally:
            firing.discard(token)

        active_things = _sync_active_things(world, model, active_things, collection_kind, was_active)
        _check_all_rules(world, line)
        if not active_things:
            return

        (new_eqs, new_state, new_dims, new_params, new_pdims,
         _, new_thing_idents, _, _) = _build_combined_system(
            world, env, model, active_things, line
        )
        new_rates = _eval_combined_rates(new_eqs, new_state, new_dims, new_params, new_pdims)
        for thing in active_things:
            per_field = new_thing_idents[id(thing)]
            for _, other_reaction, other_spec in _watched_reactions(world, model, thing):
                akey = (id(other_reaction), id(thing))
                c_ident = per_field[other_spec.field]
                other_boundary = _as_float(other_spec.bound_fn(world.globals), line)
                val = new_state[c_ident]
                if other_reaction is reaction and thing is triggered_thing:
                    was_active[akey] = _post_reset_active(other_spec, val, other_boundary, new_rates[c_ident])
                else:
                    btol = 1e-12 * max(1.0, abs(other_boundary))
                    if other_spec.op in (">", ">="):
                        if val > other_boundary + btol:
                            was_active[akey] = True
                        elif val < other_boundary - btol:
                            was_active[akey] = False
                    else:
                        if val < other_boundary - btol:
                            was_active[akey] = True
                        elif val > other_boundary + btol:
                            was_active[akey] = False


def _run_simulation(world, env, model, targets, collection_kind, duration, step_size, line):
    from .compiler import _EndProgram

    try:
        span = Fraction(repr(duration.value)) if isinstance(duration, RealValue) else Fraction(duration)
        step = Fraction(repr(step_size.value)) if isinstance(step_size, RealValue) else Fraction(step_size)
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        raise EnglishError("A simulation duration and step must be finite times.", line, stage="run", recoverable=True) from None
    if span < 0:
        raise EnglishError("A simulation duration cannot be negative.", line, stage="run", recoverable=True)
    if span > dynamics.MAX_DURATION_SECONDS:
        raise EnglishError("One dynamics calculation cannot exceed 24 hours.", line, stage="run", recoverable=True)
    if step <= 0:
        raise EnglishError("A simulation step must be greater than zero.", line, stage="run", recoverable=True)

    restore = world.snapshot(env)
    try:
        if span > 0:
            _simulate_system(world, env, model, targets, collection_kind, span, step, line)
        world.indexes = {}
        world.changed = True
        _check_all_rules(world, line)
    except _EndProgram:
        raise
    except BaseException:
        restore()
        raise
