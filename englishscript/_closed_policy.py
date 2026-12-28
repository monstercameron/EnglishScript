from __future__ import annotations

from dataclasses import dataclass, field

from . import _policy_syntax as policy_syntax
from ._reasons import fullest
from .lexer import EnglishError
from .prover import SBool, SFail, SIf, SNot, SReturn, Verifier, _CantTell


REFUSAL = 1
OVERRIDE = 2
CONDITION = 3
DEFAULT = 4


@dataclass
class PolicyRule:
    tier: int
    line: object
    cond_fn: object = None
    cond_sym: object = None
    answer_fn: object = None
    answer_sym: object = None
    reason: str = ""
    effects: object = None


@dataclass
class ClosedPolicy:
    name: str
    return_type: str
    params: tuple = ()
    rules: list = field(default_factory=list)
    line: object = None
    effects: object = None
    unit: object = None
    pre_sym: object = None
    pre_line: object = None
    pre_clauses: tuple = ()
    post_sym: object = None
    post_line: object = None
    post_clauses: tuple = ()
    fail_line: object = None
    never_fails_line: object = None
    decreases_line: object = None

    @property
    def sym_body(self):
        defaults = [rule for rule in self.rules if rule.tier == DEFAULT]
        steps = (SReturn(defaults[0].answer_sym, defaults[0].line),) if len(defaults) == 1 else ()
        ordered = sorted((rule for rule in self.rules if rule.tier != DEFAULT),
                         key=lambda rule: (rule.tier, _line_number(rule.line)))
        for rule in reversed(ordered):
            body = ((SFail("forbidden policy action", rule.line),) if rule.tier == REFUSAL
                    else (SReturn(rule.answer_sym, rule.line),))
            steps = (SIf(((rule.cond_sym, body),), steps, rule.line),)
        return steps


def _line_number(line):
    return getattr(line, "number", line) or 0


def _fail(message, line=None, *, hint=None, stage="compile", recoverable=False, as_written=False):
    error = EnglishError(message, line if hasattr(line, "text") else None, hint=hint, stage=stage,
                         recoverable=recoverable, teach="forbidden_policy" if stage == "run" else "policy",
                         problem="forbidden policy action" if stage == "run" else None)
    error.as_written = as_written
    raise error


def _check_pure_effects(effects, params, line):
    if effects is None:
        return
    tracked = getattr(effects, "effects", None) or effects
    role_names = {getattr(p, "name", "") for p in params}
    role_slots = role_names | {getattr(p, "slot", lambda: "")() for p in params}
    if (getattr(effects, "changes", ()) or getattr(effects, "direct_effects", {})
            or getattr(effects, "direct_asks_user", None) is not None
            or getattr(effects, "direct_reads_external", None) is not None
            or getattr(effects, "direct_waits", None) is not None
            or getattr(effects, "direct_ends", None) is not None
            or getattr(effects, "called_procs", ()) or getattr(effects, "called_workouts", ())
            or getattr(effects, "uses_opaque_verb", False)
            or getattr(effects, "uses_contract_dispatch", False)
            or getattr(effects, "used_providers", ())):
        _fail("A Policy is closed and pure: its rules cannot change anything, call another verb or worked-out value, ask for input, contact an outside source, or use AI.", line)
    if (getattr(tracked, "changes", ()) or getattr(tracked, "direct_effects", {})
            or getattr(tracked, "direct_asks_user", None) is not None
            or getattr(tracked, "direct_reads_external", None) is not None
            or getattr(tracked, "direct_waits", None) is not None
            or getattr(tracked, "direct_ends", None) is not None
            or getattr(tracked, "called_procs", ()) or getattr(tracked, "called_workouts", ())
            or getattr(tracked, "uses_opaque_verb", False)
            or getattr(tracked, "uses_contract_dispatch", False)
            or getattr(tracked, "used_providers", ())):
        _fail("A Policy is closed and pure: its rules cannot change anything, call another verb or worked-out value, ask for input, contact an outside source, or use AI.", line)
    for key, read_line in getattr(tracked, "reads", ()):
        if not key:
            _fail("A Policy can read only its stated roles and their stored properties.", read_line or line)
        if key[0] == "var":
            binding = key[1]
            if getattr(binding, "slot", None) not in role_slots:
                _fail("A Policy can read only its stated roles and their stored properties.", read_line or line)
        elif key[0] == "field":
            owner = key[3]
            if not (isinstance(owner, tuple) and len(owner) > 1 and owner[0] == "role" and owner[1] in role_names):
                _fail("A Policy can read only its stated roles and their stored properties.", read_line or line)
        else:
            _fail("A Policy can read only its stated roles and their stored properties.", read_line or line)


def _track_policy_expression(c, expr):
    if expr is None or c.workout is None:
        return
    from . import _explain_syntax

    workout = c.workout
    _explain_syntax.record_owner_explain_expr(c, expr)
    protected = c.is_value_protected(expr) or (
        getattr(expr, "protected", False) and not c.type_contains_protected(workout.type)
    )
    if protected:
        workout.returns_protected = True
        workout.returns_protected_from = fullest((
            workout.returns_protected_from,
            getattr(expr, "protected_from", None) or getattr(expr, "text", "private policy input"),
        ))
    workout.result_depends_on_roles.update(getattr(expr, "role_deps", ()) or ())
    workout.result_global_deps.update(getattr(expr, "global_deps", ()) or ())
    workout.result_call_deps.update(getattr(expr, "call_deps", ()) or ())
    workout.result_field_deps.update(getattr(expr, "field_deps", ()) or ())
    workout.read_sources.update(getattr(expr, "source_deps", ()) or ())
    integrity, source = policy_syntax.min_integrity(
        workout.returns_integrity, workout.returns_integrity_from,
        getattr(expr, "integrity", "verified"), getattr(expr, "integrity_from", None),
    )
    workout.returns_integrity = integrity
    workout.returns_integrity_from = source


def inherit_marks(workout, base):
    """A Policy that follows another reads all that the other reads, so it carries the same marks."""
    for name in ("returns_protected", "returns_protected_from", "returns_integrity", "returns_integrity_from",
                 "explain_protected", "explain_protected_from", "protected_oracle", "may_fail_from_opinion",
                 "fails_on_private"):
        if hasattr(base, name):
            setattr(workout, name, getattr(base, name))
    for name in ("disclosed_roles", "disclosed_role_info", "stored_roles", "stored_role_info", "kept_roles", "opinion_roles",
                 "opinion_role_info", "unverified_roles", "unverified_role_info", "result_field_deps",
                 "result_depends_on_roles", "result_global_deps", "result_call_deps", "explain_global_deps",
                 "explain_call_deps", "oracle_global_deps", "oracle_role_deps", "oracle_call_deps", "read_sources"):
        if hasattr(base, name):
            setattr(workout, name, getattr(base, name).copy())
    workout.called_workouts = list(base.called_workouts)


def _refuses_openly(c, s, line, cond):
    """Being refused says that the condition held, as "Fail because" under it would."""
    counts = c._push_case_guard(cond, line.number)
    try:
        policy_syntax.check_pc_sink(c, s, "a failure")
    finally:
        c._pop_case_guard(counts)


def _record_policy_event(context, policy, rule, outcome):
    world = getattr(context, "world", None)
    if world is None or not world.trace_stack:
        return
    frame = world.trace_stack[-1]
    if getattr(frame.callable_obj, "closed_policy", None) is not policy:
        return
    tier = {
        REFUSAL: "Refusal",
        OVERRIDE: "Mandatory exception",
        CONDITION: "Ordinary exception",
        DEFAULT: "Default",
    }[rule.tier]
    line_number = _line_number(rule.line)
    frame.events.append(("policy", tier, outcome == "supplied the answer", line_number, ()))


def _validate_shape(policy):
    by_tier = {tier: [] for tier in (REFUSAL, OVERRIDE, CONDITION, DEFAULT)}
    for rule in policy.rules:
        if rule.tier not in by_tier:
            _fail("A Policy rule must belong to one of its four priority tiers.", rule.line or policy.line)
        by_tier[rule.tier].append(rule)
        if rule.tier == DEFAULT and (rule.cond_fn is not None or rule.cond_sym is not None):
            _fail('The "Normally" rule is the unconditional default.', rule.line or policy.line)
        if rule.tier != DEFAULT and rule.cond_fn is None and rule.cond_sym is None:
            _fail("Every Policy rule above the default needs a condition.", rule.line or policy.line)
        if rule.tier == REFUSAL and (rule.answer_fn is not None or rule.answer_sym is not None):
            _fail('A "Refuse when" rule refuses the action; it does not give an answer.', rule.line or policy.line)
        if rule.tier != REFUSAL and rule.answer_fn is None and rule.answer_sym is None:
            _fail("Every answering rule in a Policy needs an answer.", rule.line or policy.line)
        _check_pure_effects(rule.effects, policy.params, rule.line or policy.line)
    if len(by_tier[DEFAULT]) != 1:
        _fail('A Policy block needs exactly one "Normally, the answer is ..." rule so every case has one default answer.', policy.line)
    _check_pure_effects(policy.effects, policy.params, policy.line)
    return by_tier


def _unreachable(rule, policy, verifier, initial_states, higher_rules=()):
    reachable = []
    try:
        for base in initial_states:
            reachable.extend(verifier._split_cond(rule.cond_sym, True, base.copy()))
        if not reachable:
            _fail(
                "A rule in this policy can never fire because its own condition cannot hold. "
                "Change the condition so at least one case can reach this rule.",
                rule.line or policy.line,
            )
        for higher in higher_rules:
            remaining = []
            for state in reachable:
                remaining.extend(verifier._split_cond(higher.cond_sym, False, state.copy()))
            reachable = remaining
            if not reachable:
                line_numbers = [_line_number(item.line) for item in higher_rules]
                higher_lines = ("line " + str(line_numbers[0]) if len(line_numbers) == 1 else
                                "lines " + " and ".join(str(number) for number in line_numbers))
                _fail(
                    f"A rule in this policy can never fire because higher-priority rules on {higher_lines} "
                    "cover every case its condition allows. Narrow this condition or revise a higher-priority "
                    "rule so this rule has a case it can decide.",
                    rule.line or policy.line,
                )
    except _CantTell:
        _fail(
            "I can't tell whether this Policy rule can fire. Make its condition and higher-priority conditions "
            "clear enough to prove that at least one case can reach it.",
            rule.line or policy.line,
        )


def _describe_witness(verifier, state, condition):
    sat, model = state.check_sat()
    if not sat:
        return ""
    return verifier._describe_failure(state, model, condition, header="", filter_inputs=True).strip()


def validate_policy(policy, verifier, initial_states=None):
    by_tier = _validate_shape(policy)
    if initial_states is None:
        initial_states = verifier._init_role_states(policy.params, None, None)
    for tier in (REFUSAL, OVERRIDE, CONDITION):
        higher_rules = (
            by_tier[REFUSAL] if tier == OVERRIDE else
            by_tier[REFUSAL] + by_tier[OVERRIDE] if tier == CONDITION else
            ()
        )
        for rule in by_tier[tier]:
            _unreachable(rule, policy, verifier, initial_states, higher_rules)
    for tier in (OVERRIDE, CONDITION):
        rules = by_tier[tier]
        for i, left in enumerate(rules):
            for right in rules[i + 1:]:
                if left.answer_sym is None or right.answer_sym is None:
                    _fail("I can't tell whether two same-priority Policy rules agree. Make their conditions disjoint or give them the same checked answer.", right.line or policy.line)
                for base in initial_states:
                    try:
                        left_states = verifier._split_cond(left.cond_sym, True, base.copy())
                        for left_state in left_states:
                            for overlap in verifier._split_cond(right.cond_sym, True, left_state.copy()):
                                left_values = verifier._eval_expr_branches(left.answer_sym, overlap.copy())
                                for left_out, left_value in left_values:
                                    right_values = verifier._eval_expr_branches(right.answer_sym, left_out.copy())
                                    for right_out, right_value in right_values:
                                        different = verifier._split_val_cmp(right_out.copy(), "!=", left_value, right_value, None)
                                        if different:
                                            witness = _describe_witness(
                                                verifier, different[0], SBool("and", (left.cond_sym, right.cond_sym))
                                            )
                                            when = f" when {witness.removeprefix('This fails when ').rstrip('.')}" if witness else " in a case both conditions allow"
                                            _fail(
                                                f"Two rules in this policy disagree{when}: line {_line_number(left.line)} gives one answer, while line {_line_number(right.line)} gives another. Promote one with \"However,\" or narrow their conditions so they cannot both hold.",
                                                right.line or policy.line,
                                            )
                    except _CantTell:
                        _fail(
                            "I can't tell whether two same-priority Policy rules overlap and agree. Promote one with \"However,\" or narrow their conditions so they cannot both hold.",
                            right.line or policy.line,
                        )
    return policy


def _evaluate(rule, context):
    if rule.cond_fn is None:
        return True
    result = rule.cond_fn(context)
    if type(result) is not bool:
        _fail("I can't determine whether this Policy condition holds, so I must refuse the action.", rule.line,
              stage="run", recoverable=True)
    return result


def run_policy(policy, context):
    by_tier = _validate_shape(policy)
    for rule in by_tier[REFUSAL]:
        matched = _evaluate(rule, context)
        _record_policy_event(context, policy, rule,
                             "refused the action" if matched else "did not match")
        if matched:
            refused = f'The policy "{policy.name}" refuses this.'
            if not rule.reason:
                _fail(refused, rule.line, stage="run", recoverable=True)
            _fail(rule.reason if rule.reason[-1] in ".!?" else f"{rule.reason}.", rule.line, hint=refused,
                  stage="run", recoverable=True, as_written=True)
    for tier in (OVERRIDE, CONDITION, DEFAULT):
        for rule in by_tier[tier]:
            if _evaluate(rule, context):
                _record_policy_event(context, policy, rule, "supplied the answer")
                return rule.answer_fn(context)
            _record_policy_event(context, policy, rule, "did not match")
    _fail("This policy has no answer for this case, so I must refuse the action.", policy.line,
          stage="run", recoverable=True)


def verify_with_system3(verifier, policy):
    verifier.verify_workout(policy)
    return verifier.results


def policy_ahead(s):
    return s.line.terminator == ":" and s.at_words("policy", "for")


def _condition(c, line, tokens, negate=False):
    from .compiler import Sentence, Token

    end_col = tokens[-1].end if tokens else line.text.rfind(":")
    stream = Sentence(line, list(tokens) + [Token("END", "", end_col)])
    cond = c.condition(stream)
    if not stream.at_end():
        stream.fail("This part of the Policy condition could not be read.", stream.peek(), teach="policy")
    if negate:
        cond = _negate_condition(c, cond)
    return cond


def _negate_condition(c, condition):
    from .compiler import Expr

    def evaluate(env):
        result = condition.fn(env)
        return not result if type(result) is bool else result

    negated = Expr("truth", evaluate)
    if condition.sym is not None:
        negated.sym = SNot(condition.sym)
    c.propagate_privacy(negated, condition)
    policy_syntax.propagate_integrity(negated, condition)
    return negated


def _answer(c, line, tokens, want, workout):
    from .compiler import Sentence, Token

    end_col = tokens[-1].end if tokens else len(line.text.rstrip("."))
    stream = Sentence(line, list(tokens) + [Token("END", "", end_col)])
    value = c.whole_value(stream, want)
    c.end(stream)
    if not c.fits(value.type, want):
        c.need(stream, value)
    return value


def _parse_rule(c, line, workout):
    from .compiler import Sentence, Token

    s = Sentence(line)
    tokens = s.toks[:-1]
    if not tokens:
        return None
    lows = [token.low for token in tokens]
    answer_idx = next((i for i in range(len(lows) - 2) if lows[i:i + 3] == ["the", "answer", "is"]), None)
    if lows[:2] == ["refuse", "when"]:
        because_idx = next((i for i in range(2, len(lows)) if lows[i] == "because"), len(lows))
        condition_tokens = tokens[2:because_idx]
        cond = _condition(c, line, condition_tokens)
        _track_policy_expression(c, cond)
        _refuses_openly(c, s, line, cond)
        reason = ""
        if because_idx < len(tokens):
            reason_tokens = tokens[because_idx + 1:]
            if len(reason_tokens) != 1 or reason_tokens[0].kind != "STRING" or not reason_tokens[0].value.strip():
                s.fail('Give a non-empty reason in quotes after "because".', reason_tokens[0] if reason_tokens else tokens[because_idx], teach="policy")
            reason = reason_tokens[0].value.strip()
        return PolicyRule(REFUSAL, line, cond.fn, cond.sym, reason=reason)
    if lows[:2] == ["normally", ","]:
        if answer_idx != 2:
            s.fail('Write: Normally, the answer is <value>.', tokens[0], teach="policy")
        value = _answer(c, line, tokens[answer_idx + 3:], workout.type, workout)
        _track_policy_expression(c, value)
        return PolicyRule(DEFAULT, line, answer_fn=value.fn, answer_sym=value.sym)
    tier = None
    condition_start = None
    negate = False
    if lows[:3] == ["however", ",", "if"]:
        tier, condition_start = OVERRIDE, 3
    elif lows[0] == "if":
        tier, condition_start = CONDITION, 1
    elif lows[0] == "unless":
        tier, condition_start, negate = CONDITION, 1, True
    if tier is None or answer_idx is None or answer_idx <= condition_start:
        s.fail("Write a Policy rule as Refuse when ..., However, if ..., If ..., Unless ..., or Normally, the answer is ... .", tokens[0], teach="policy")
    separator = next((i for i in range(answer_idx - 1, condition_start - 1, -1) if tokens[i].is_punct(",")), None)
    if separator is None:
        s.fail('Put a comma before "the answer is".', tokens[answer_idx], teach="policy")
    cond = _condition(c, line, tokens[condition_start:separator], negate=negate)
    value = _answer(c, line, tokens[answer_idx + 3:], workout.type, workout)
    _track_policy_expression(c, cond)
    _track_policy_expression(c, value)
    return PolicyRule(tier, line, cond.fn, cond.sym, value.fn, value.sym)


def policy_header(c, s):
    from .compiler import ROLE_WORDS

    s.expect_word("policy", teach="policy")
    s.expect_word("for", teach="policy")
    name_toks = []
    predicate = s.eat_word("whether") is not None
    if predicate:
        while not s.at_end() and not (s.peek().kind == "WORD" and s.peek().low in ROLE_WORDS):
            name_toks.append(s.next())
        type_ = "yes or no"
    else:
        s.expect_word("the", teach="policy")
        while not s.at_end() and not s.peek().is_punct("("):
            name_toks.append(s.next())
    if not name_toks:
        s.fail("Name the value worked out by this Policy.", s.peek(), teach="policy")
    name = " ".join(token.low for token in name_toks)
    if not predicate:
        s.expect_punct("(")
        type_ = c.bracket_type(s)
    params = []
    while not s.at_end():
        prep = s.next()
        if prep.kind != "WORD" or prep.low not in ROLE_WORDS:
            s.fail("Give each Policy role a distinct linking word such as of, for, or by.", prep, teach="policy")
        if any(param.prep == prep.low for param in params):
            s.fail(f'"{prep.text}" is used twice, so the Policy roles cannot be told apart.', prep, teach="policy")
        params.append(c.param(s, prep.low, ROLE_WORDS))
    c.end(s)
    return name, type_, tuple(params), name_toks, predicate


def stmt_policy(c, s):
    from .compiler import Effects, Workout, _Answer

    first = s.peek()
    if "policy" in c.procs:
        s.fail('This could be your verb "policy" or a closed Policy block. Rename the verb so the sentence reads one way.',
               first, teach="ambiguous_name")
    name, type_, params, name_toks, predicate = policy_header(c, s)
    c.check_new_name(s, name_toks, "a name")
    c.name_is_new(s, name, name_toks[0])
    scope = c.role_scope(s, params, name_toks[0])
    workout = Workout(name, type_, params, s.line, unit=c.unit)
    workout.effects = Effects(scope)
    c.workouts[name] = workout
    c.declare("value", name, s.line, (name_toks[0].col, name_toks[-1].end - name_toks[0].col),
              lambda: workout.used, type_=type_, roles=[(param.prep, param.name, param.type) for param in params])
    policy = ClosedPolicy(name, type_, tuple(params), line=s.line, effects=workout)
    summary, records = workout.summary, c.dependencies
    records.takes(summary, name, params, scope)
    saved_scope = c.scope
    c.scope = scope
    try:
        with c.fresh(workout=workout), c.recording(workout.effects):
            for child in s.line.children:
                c.line = child
                with c.flow.aside() as read:
                    rule = _parse_rule(c, child, workout)
                if rule is not None:
                    policy.rules.append(rule)
                    records.rests_on(("answer", summary), read.marks.deps, child)
                    if rule.tier == REFUSAL or read.may_fail:
                        records.refused(summary, read, child)
    finally:
        c.scope = saved_scope
    validate_policy(policy, Verifier(c))
    workout.closed_policy = policy
    workout.sym_body = policy.sym_body

    def step(env):
        raise _Answer(run_policy(policy, env))

    step.answers = step.leaves = True
    step.sym = policy.sym_body
    workout.body = [step]
    return None
