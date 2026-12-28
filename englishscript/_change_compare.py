"""Relates what two versions of a value give for the same inputs."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from fractions import Fraction
import re
from types import SimpleNamespace

from .compiler import base, compile_source, join_words, no_digit_limit, prove_source, using_currencies
from .describe import (
    SAMPLE_STOPS, SHARED_SOURCES, _SplitMixRng, _Stopped, _alias_role_values, _eval_sym_val_in_model,
    _eval_workout_concrete, _has_loop_or_opaque, _merge_path_states, _only_answers, _params_signature,
    _remap_sym_val, _sample_value,
)
from ._unasked import MOST_SENTENCES, Limit
from .lexer import EnglishError
from .prover import SUnknown, Verifier, _CantTell, _format_val
from .runtime import RecordValue, Thing, World

PLAIN_VALUES = {"rat", "lit", "sym"}


@dataclass(frozen=True)
class Claim:
    text: str
    sym: object
    holds: object
    when: Claim | None = None
    then: Claim | None = None


@dataclass
class Finding:
    status: str
    evidence: str
    detail: str = ""
    witness: dict | None = None


@dataclass
class Version:
    """One side of a comparison: its proofs, and the world its own sentences leave behind."""
    source: str
    folder: object
    compiler: object
    results: list
    proved_rules: tuple
    world: object = None
    examples: list = field(default_factory=list)
    run_problem: str | None = None
    constants: tuple = ()
    name: str | None = None
    unfinished: bool = False
    named_examples: dict = field(default_factory=dict)

    @property
    def all_proved(self):
        return all(result.status == "holds" for result in self.results)


def read_version(source, folder, name=None):
    from ._memory import replay_safety_reason

    results, proved_rules, compiler = prove_source(source, folder=folder, name=name)
    version = Version(source, folder, compiler, list(results), tuple(proved_rules or ()), name=name)
    program = compile_source(source, folder=folder, name=name, prove=False)
    problem = replay_safety_reason(program)
    if problem is None:
        limit = Limit(MOST_SENTENCES)
        try:
            version.world = program.run(out=lambda _text: None, err=lambda _text: None, ask=lambda _question: None,
                                        testing=True, simulated=True, seed=0, trace=limit)
            version.examples = list(version.world.testing)
        except EnglishError as error:
            problem = error.message
        if limit.said is None:
            _run_named_examples(version, program, limit)
        if limit.said is not None:
            problem, version.world, version.examples, version.unfinished = limit.said, None, [], True
            version.named_examples = {}
    version.run_problem = problem
    if version.world is None:
        version.world = World(out=lambda _text: None, ask=lambda _question: None, testing=True)
        version.world.currencies = compiler.currencies.copy()
        version.world.superkinds = {name: kind.parent for name, kind in compiler.kinds.items() if kind.parent}
    version.constants = _constants(compiler)
    return version


def _run_named_examples(version, program, limit):
    from ._examples import example_findings
    from ._sections import place

    def watching(world):
        world.trace = limit

    outside = {(one.file, one.line, one.sentence) for one in version.examples}
    for block in program.compiler.examples:
        found = example_findings(program, block, 0, watching, outside)
        version.named_examples[block.file, place(block.line)] = found
        version.examples += found


def _constants(compiler):
    from ._memory import read_with_reasons

    found = set()

    def collect(lines):
        for line in lines:
            found.update(token.value for token in line.tokens
                         if token.kind in ("NUMBER", "MONEY", "PERCENT") and isinstance(token.value, Fraction))
            collect(line.children)

    for unit in (compiler.main, *compiler.chapters.values()):
        if isinstance(getattr(unit, "source", None), str):
            try:
                collect(read_with_reasons(unit.source)[0])
            except EnglishError:
                continue
    return tuple(sorted(found))


def answering(item):
    """The item as a worked-out value, or None when it does more than answer."""
    if hasattr(item, "verb"):
        if not _only_answers(item):
            return None
        return SimpleNamespace(**vars(item), name=item.verb, type=item.return_type, asks=False)
    if (item.asks or item.actual_effects or item.actual_unmocked_effects or item.actual_reads_external):
        return None
    return item


class _Following(Verifier):
    """A verifier that works out the values a calculation uses, in place of relying on their promises."""

    def __init__(self, version):
        super().__init__(version.compiler, check_rules=False)
        self.calls_are_accepted = version.all_proved
        self.followed = {}

    def _work_out_formula(self, workout, arg_vals, state, line):
        if not getattr(workout, "formula", False) and self._can_follow(workout):
            if id(workout) not in self.followed:
                self.followed[id(workout)] = copy.copy(workout)
                self.followed[id(workout)].formula = True
            workout = self.followed[id(workout)]
        return super()._work_out_formula(workout, arg_vals, state, line)

    def _can_follow(self, workout):
        return (bool(workout.sym_body) and answering(workout) is not None
                and (workout.pre_line is None or self.calls_are_accepted)
                and not _has_loop_or_opaque(workout.sym_body))


class _Candidate(Exception):
    def __init__(self, state, model, claim):
        super().__init__()
        self.state, self.model, self.claim = state, model, claim


def _clauses(item):
    return item.pre_clauses or (((item.pre_sym, item.pre_line),) if item.pre_line is not None else ())


def _starts(verifier, item):
    states = verifier._init_role_states(item.params, item.pre_sym, item.pre_line, pre_clauses=item.pre_clauses)
    return [state for state in states if state.can_hold()]


def _refused_by(verifier, item, state):
    """States of `state` that a `works only when` of the item turns away."""
    for condition, _ in _clauses(item):
        if condition is None or isinstance(condition, SUnknown):
            raise _CantTell("a condition on the inputs can't be followed")
        for refused in verifier._split_cond(condition, False, state.copy()):
            found, model = refused.check_sat()
            if found:
                return refused, model
    return None


def _fail_alike(old, new):
    """Whether both can only stop with one and the same written problem."""
    from ._walk import walk

    said = []
    for item in (old, new):
        found, other = set(), []

        def visit(node):
            name = type(node).__name__
            if name == "SFail":
                found.add(node.line.text.strip())
            elif name in ("SWorkout", "SCall") or name in ("SBin", "SAugAssign") and node.op == "/":
                other.append(node)

        walk(item.sym_body, visit)
        if other or len(found) != 1:
            return False
        said.append(found)
    return said[0] == said[1]


def _paths(verifier, item, state):
    returns, fails = [], []
    live = verifier._exec_steps(item.sym_body, [state], return_bucket=returns, fail_bucket=fails)
    if any(left.can_hold() for left in live):
        raise _CantTell("a path ends without an answer")
    kept = []
    for left, answer in returns:
        if not left.can_hold():
            continue
        if left.approx_used or not (isinstance(answer, tuple) and answer[0] in PLAIN_VALUES):
            raise _CantTell("an answer can't be followed exactly")
        kept.append((left, answer))
    return kept, [left for left in fails if left.can_hold()]


def _together(start, old, new, old_side, new_side):
    """One world in which both versions have worked out their answers."""
    shared = len(start.metas)
    old_state, old_answer = old_side
    new_state, new_answer = new_side
    merged, before, after = _merge_path_states(shared, old_state, old_answer, new_state, new_answer)
    offset = len(old_state.metas) - shared
    for key, value in new_state.fields.items():
        if key not in merged.fields and isinstance(value, tuple) and value[0] in PLAIN_VALUES:
            merged.fields[key] = _remap_sym_val(value, shared, offset)
    merged.env = {**start.env, "old answer": before, "answer": after}
    merged.var_types = {**start.var_types, "old answer": old.type, "answer": new.type}
    return merged


def _unshared(state, count):
    return any(meta.source not in SHARED_SOURCES for meta in state.metas[count:])


def _follow(old_version, new_version, old, new, claims):
    """Raise _Candidate for a case that differs and _CantTell for one that can't be followed."""
    if not old.sym_body or not new.sym_body:
        raise _CantTell("the steps can't be followed")
    for item in (old, new):
        if _has_loop_or_opaque(item.sym_body):
            raise _CantTell("a loop or a step that can't be followed")
    old_verifier, new_verifier = _Following(old_version), _Following(new_version)
    starts = _starts(old_verifier, old)
    if not starts:
        raise _CantTell("no input reaches the earlier version")
    for start in () if claims else _starts(new_verifier, new):
        refused = _refused_by(old_verifier, old, _alias_role_values(start, new.params, old.params))
        if refused:
            raise _Candidate(*refused, None)
    for start in starts:
        begun = _alias_role_values(start, old.params, new.params)
        refused = None if claims else _refused_by(new_verifier, new, begun)
        if refused:
            raise _Candidate(*refused, None)
        old_returns, old_fails = _paths(old_verifier, old, start.copy())
        new_returns, new_fails = _paths(new_verifier, new, begun)
        if claims:
            old_fails, new_fails = [], []
        nothing = ("lit", None)
        alike = _fail_alike(old, new)
        for stopped, others in ((old_fails, [state for state, _ in new_returns] + ([] if alike else new_fails)),
                                (new_fails, [state for state, _ in old_returns])):
            for one in stopped:
                for other in others:
                    sides = (one, other) if stopped is old_fails else (other, one)
                    met, _, _ = _merge_path_states(len(start.metas), sides[0], nothing, sides[1], nothing)
                    found, model = met.check_sat()
                    if found:
                        met.env = dict(start.env)
                        raise _Candidate(met, model, None)
        for old_side in old_returns:
            for new_side in new_returns:
                merged = _together(start, old, new, old_side, new_side)
                if not merged.can_hold():
                    continue
                for claim in claims:
                    if claim.sym is None or isinstance(claim.sym, SUnknown):
                        raise _CantTell("the condition can't be followed")
                    for against in old_verifier._split_cond(claim.sym, False, merged.copy()):
                        found, model = against.check_sat()
                        if not found:
                            continue
                        if against.approx_used or _unshared(against, len(start.metas)):
                            raise _CantTell("a value used on the way can't be followed")
                        raise _Candidate(against, model, claim)


def _build(version, state, model, params, rng):
    """The inputs a proof's counterexample describes, as values a program can be run on."""
    def value_of(symbolic, type_, depth):
        if isinstance(symbolic, tuple) and symbolic:
            if symbolic[0] == "thing" and base(type_) in version.compiler.kinds:
                return thing(symbolic[1], base(type_), depth)
            if symbolic[0] in PLAIN_VALUES:
                found = _eval_sym_val_in_model(symbolic, model)
                if found is not None or symbolic[0] == "lit":
                    return found
        return _sample_value(version.compiler, type_, rng, depth)

    def thing(tid, kind, depth):
        kind = state.thing_kinds.get(tid, kind)
        described = version.compiler.kinds[kind]
        fields = {name: value_of(state.fields.get((tid, name)), type_, depth + 1)
                  for name, type_ in described.fields.items()}
        if described.is_record:
            return RecordValue(kind, tuple(fields.items()))
        return Thing(kind, state.thing_labels.get(tid, kind), fields, serial=rng.randint(1, 100000))

    return {param.name: value_of(state.env.get(param.name), param.type, 0) for param in params}


def _nudge(version, value, type_, constants, rng):
    """Now and then a number the programs mention, or one beside it."""
    plain = base(type_)
    numeric = plain in ("number", "money") or plain in version.compiler.currencies
    if isinstance(value, Fraction) and numeric and constants and rng.randint(0, 2) == 0:
        return rng.choice(constants) + rng.choice((-1, 0, 1))
    if isinstance(value, Thing):
        for name, inner in version.compiler.kinds[value.kind].fields.items():
            value.fields[name] = _nudge(version, value.fields.get(name), inner, constants, rng)
    return value


def _possible(version, value):
    """Whether the rules of the earlier version let this thing exist."""
    if not isinstance(value, Thing):
        return True
    kind = value.kind
    while kind in version.compiler.kinds:
        described = version.compiler.kinds[kind]
        for rule in described.rules:
            try:
                if not rule.fn(version.world, value):
                    return False
            except EnglishError:
                return False
        kind = described.parent
    return all(_possible(version, inner) for inner in value.fields.values())


def _show(version, value, type_):
    if isinstance(value, Thing):
        return value.name
    shown = str(_format_val(value, type_))
    amount = isinstance(value, Fraction) and (base(type_) == "money" or base(type_) in version.compiler.currencies)
    return re.sub(r"(\.\d)(?!\d)", r"\g<1>0", shown) if amount else shown


def _shown_inputs(version, name, value, type_):
    if not isinstance(value, Thing):
        return {name: _show(version, value, type_)}
    shown = {}
    for inner, inner_type in version.compiler.kinds[value.kind].fields.items():
        shown.update(_shown_inputs(version, f"{name}'s {inner}", value.fields.get(inner), inner_type))
    return shown


class _Trial:
    def __init__(self, old_version, new_version, old, new):
        self.versions = old_version, new_version
        self.old, self.new = old, new
        self.stopped = 0

    def _run(self, version, item, args):
        with no_digit_limit(), using_currencies(version.world.currencies):
            try:
                return _eval_workout_concrete(version.world, item, args)
            except EnglishError as error:
                return False, error.message
            except Exception as error:
                return False, f"{type(error).__name__}: {error}"

    def __call__(self, args, claims):
        """(comparable, the claim that fails or None for a different domain, witness)."""
        old_version, new_version = self.versions
        if not all(_possible(old_version, value) for value in args.values()):
            return False, None, None
        renamed = {new.name: args[old.name] for old, new in zip(self.old.params, self.new.params)}
        answered, before = self._run(old_version, self.old, args)
        answers, after = self._run(new_version, self.new, renamed)
        if isinstance(before, _Stopped) or isinstance(after, _Stopped):
            self.stopped += 1
            return False, None, None
        refused = "outside precondition"
        inputs = {}
        for param in self.old.params:
            inputs.update(_shown_inputs(old_version, param.name, args[param.name], param.type))
        witness = {
            "inputs": inputs,
            "old_value": _show(old_version, before, self.old.type) if answered else self._stop(before),
            "new_value": _show(new_version, after, self.new.type) if answers else self._stop(after),
        }
        if not answered and not answers:
            return before != refused, None, witness if before != after else None
        if answered != answers:
            return True, None, witness
        from .runtime import Env
        frame = Env(old_version.world.globals)
        frame.vars.update(args)
        frame.vars.update({"old answer": before, "answer": after})
        for claim in claims:
            with no_digit_limit(), using_currencies(old_version.world.currencies):
                try:
                    if not claim.holds(frame):
                        return True, claim, witness
                except EnglishError:
                    return False, None, None
        return True, None, None

    @staticmethod
    def _stop(message):
        return "refuses" if message == "outside precondition" else f"stops: {message}"


def describe_witness(witness):
    inputs = [f"the {name} {value}" for name, value in witness["inputs"].items()]
    given = f"With {join_words(inputs)}, the" if inputs else "The"
    does = [value.rstrip(".") if value == "refuses" or value.startswith("stops: ") else f"gives {value}"
            for value in (witness["old_value"], witness["new_value"])]
    return f"{given} old version {does[0]} and the new one {does[1]}."


def _true_with(version, claim, args, **answers):
    from .runtime import Env

    frame = Env(version.world.globals)
    frame.vars.update(args)
    frame.vars.update({name.replace("_", " "): value for name, value in answers.items()})
    with no_digit_limit(), using_currencies(version.world.currencies):
        return bool(claim.holds(frame))


def _accepted(version, old, args):
    from .runtime import Env

    frame = Env(version.world.globals)
    frame.vars.update(args)
    try:
        return all(_possible(version, value) for value in args.values()) and all(
            predicate(frame) for predicate, _ in getattr(old, "pre_fns", ()))
    except EnglishError:
        return False


def case_for(version, old, when, *, samples=500, seed=0):
    """Whether some input of the earlier version fits a condition: True, False when that is proved, or None."""
    rng = _SplitMixRng(seed)

    def fits(args):
        try:
            return _accepted(version, old, args) and _true_with(version, when, args)
        except EnglishError:
            return False

    settled = False
    try:
        with no_digit_limit(), using_currencies(version.compiler.currencies):
            verifier, settled = _Following(version), True
            if when.sym is None or isinstance(when.sym, SUnknown):
                raise _CantTell("the condition can't be followed")
            for start in _starts(verifier, old):
                for state in verifier._split_cond(when.sym, True, start.copy()):
                    found, model = state.check_sat()
                    if found:
                        settled = False
                        if fits(_build(version, state, model, old.params, rng)):
                            return True
    except (_CantTell, EnglishError, RecursionError):
        settled = False
    if settled:
        return False
    for _ in range(samples):
        if fits({param.name: _nudge(version, _sample_value(version.compiler, param.type, rng), param.type,
                                    version.constants, rng) for param in old.params}):
            return True
    return None


def _names_the_answer(claim):
    sym = claim.then.sym
    return type(sym).__name__ == "SCmp" and sym.op in ("=", "==") and getattr(sym.left, "name", None) == "answer"


def clash(version, old, first, second):
    """A case where the answer that `first` asks for is one that `second` doesn't allow, or None."""
    if not _names_the_answer(first):
        return None
    rng = _SplitMixRng(0)
    try:
        with no_digit_limit(), using_currencies(version.compiler.currencies):
            verifier = _Following(version)
            for start in _starts(verifier, old):
                for state, answer in _paths(verifier, old, start.copy())[0]:
                    state = state.copy()
                    asked = verifier._make_unknown_for_type(state, old.type, "the answer", source="var")
                    state.env = {**start.env, "old answer": answer, "answer": asked}
                    state.var_types = {**start.var_types, "old answer": old.type, "answer": old.type}
                    states = [state]
                    for claim, wanted in ((first.when, True), (first.then, True), (second.when, True), (second.then, False)):
                        if claim is not None:
                            states = [after for each in states for after in verifier._split_cond(claim.sym, wanted, each)
                                      if after.can_hold()]
                    for each in states:
                        found = _clash_shown(version, old, first, second, each, answer, asked, rng)
                        if found:
                            return found
    except (_CantTell, EnglishError, RecursionError):
        return None
    return None


def _clash_shown(version, old, first, second, state, answer, asked, rng):
    _, model = state.check_sat()
    args = _build(version, state, model, old.params, rng)
    before, wanted = (_eval_sym_val_in_model(each, model) for each in (answer, asked))
    if before is None or wanted is None or not _accepted(version, old, args):
        return None
    if not _true_with(version, first, args, old_answer=before, answer=wanted) or _true_with(
            version, second, args, old_answer=before, answer=wanted):
        return None
    inputs = {}
    for param in old.params:
        inputs.update(_shown_inputs(version, param.name, args[param.name], param.type))
    given = join_words([f"the {name} {value}" for name, value in inputs.items()])
    return f"{f'With {given}, it' if given else 'It'} asks for {_show(version, wanted, old.type)}"


def relate(old_version, new_version, old, new, claims, *, samples=500, seed=0, domain=True):
    """What is known of each claim, and of the inputs both versions answer: ({claim text or None: Finding})."""
    if _params_signature(old.params) != _params_signature(new.params) or old.type != new.type:
        changed = Finding("broken", "checked statically", "It asks for other inputs or gives another type of answer.")
        return {None: changed, **{claim.text: Finding("undecided", "unestablished", "The versions can't be compared.")
                                  for claim in claims}}
    trial = _Trial(old_version, new_version, old, new)
    found = {}
    for claim in ((None, *claims) if domain else claims):
        found[None if claim is None else claim.text] = _settle(
            trial, claim, [] if claim is None else [claim], samples, seed)
    return found


def _settle(trial, claim, claims, samples, seed):
    old_version, new_version = trial.versions
    rng = _SplitMixRng(seed)
    try:
        with no_digit_limit(), using_currencies(old_version.compiler.currencies):
            _follow(old_version, new_version, trial.old, trial.new, claims)
        return Finding("met", "proved", "For every input." if claim is None else "For every input both versions answer.")
    except _Candidate as candidate:
        args = _build(old_version, candidate.state, candidate.model, trial.old.params, rng)
        _, failed, witness = trial(args, claims)
        if witness is not None and failed is claim:
            return Finding("broken", "counterexample", describe_witness(witness), witness)
        reason = "a case could not be ruled out"
    except _CantTell as error:
        reason = error.reason
    except EnglishError as error:
        reason = error.message
    except RecursionError:
        reason = "the steps nest too deeply"
    constants = tuple(sorted({*old_version.constants, *new_version.constants}))
    compared = 0
    stopped_before = trial.stopped
    for _ in range(samples):
        if trial.stopped - stopped_before >= SAMPLE_STOPS:
            break
        args = {param.name: _nudge(old_version, _sample_value(old_version.compiler, param.type, rng), param.type,
                                   constants, rng) for param in trial.old.params}
        comparable, failed, witness = trial(args, claims)
        compared += comparable
        if witness is not None and failed is claim:
            return Finding("broken", "counterexample", describe_witness(witness), witness)
    evidence = f"tested on {compared} samples" if compared else "unestablished"
    return Finding("undecided", evidence, f"No case against it was found, but it isn't proved: {reason}.")
