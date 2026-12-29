from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import re

from ._information import InformationError, _exact
from .lexer import EnglishError, Token


MAX_ACTIONS = 8
MAX_HORIZON = 10
MAX_NODES = 2000
MAX_STATES = 256
CONDITIONAL_ON = "the declared deterministic transition and safety model"


class HorizonError(ValueError):
    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


@dataclass(frozen=True)
class StateSpec:
    safe: bool
    terminal: bool = False


@dataclass(frozen=True)
class Transition:
    next_state: str
    reward: object
    evidence: str


@dataclass(frozen=True)
class MacroAction:
    transitions: object


@dataclass(frozen=True)
class HorizonStep:
    action: str
    from_state: str
    to_state: str
    reward: Fraction
    evidence: str


@dataclass(frozen=True)
class HorizonPlan:
    status: str
    stopping_condition: str | None
    first_action: str | None
    total_reward: Fraction | None
    evidence: tuple[HorizonStep, ...]
    ending_state: str | None
    ending_value: Fraction | None
    nodes_expanded: int
    pruned_unsafe: int
    horizon: int
    conditional_on: str = CONDITIONAL_ON


@dataclass(frozen=True)
class _Prepared:
    initial_state: str
    safe: object
    terminal: object
    action_names: tuple[str, ...]
    transitions: object
    terminal_values: object
    action_limits: tuple[int, ...]
    initial_uses: tuple[int, ...]
    horizon: int
    max_nodes: int


def _line_for(origins, key):
    return None if origins is None else origins.get(key)


def _fail(message, origins=None, key="header"):
    raise HorizonError(message, _line_for(origins, key))


def _prepare_model(states, initial_state, actions, horizon, *, terminal_rewards=None,
                   action_limits=None, already_used=None, max_nodes=MAX_NODES, origins=None):
    state_rows = _mapping(states, "states", 1, MAX_STATES, origins)
    safe = {}
    terminal = {}
    for name, specification in state_rows:
        origin = ("state", name)
        if not isinstance(name, str) or not name.strip():
            _fail("Every state needs a nonempty text name.", origins, origin)
        if not isinstance(specification, StateSpec):
            _fail(f"State {name!r} needs an explicit StateSpec.", origins, origin)
        if not isinstance(specification.safe, bool) or not isinstance(specification.terminal, bool):
            _fail(f"Safety and terminal status for state {name!r} must be yes or no.", origins, origin)
        if specification.terminal and not specification.safe:
            _fail(f"Terminal state {name!r} cannot also be unsafe.", origins, origin)
        safe[name] = specification.safe
        terminal[name] = specification.terminal
    if not isinstance(initial_state, str) or not initial_state.strip():
        _fail("The initial state needs a nonempty text name.", origins)
    if initial_state not in safe:
        _fail("The initial state must be declared.", origins)
    if isinstance(horizon, bool) or not isinstance(horizon, int) or not 1 <= horizon <= MAX_HORIZON:
        _fail(f"The horizon must be from 1 to {MAX_HORIZON} steps.", origins)
    if isinstance(max_nodes, bool) or not isinstance(max_nodes, int) or not 1 <= max_nodes <= MAX_NODES:
        _fail(f"The search node limit must be from 1 to {MAX_NODES}.", origins, ("search_limit",))
    action_rows = _mapping(actions, "macro-actions", 1, MAX_ACTIONS, origins)
    for name, _ in action_rows:
        if not isinstance(name, str) or not name.strip():
            _fail("Every macro-action needs a nonempty text name.", origins, ("action", name))
    action_names = tuple(sorted((name for name, _ in action_rows), key=lambda item: (item.casefold(), item)))
    action_limits = {} if action_limits is None else action_limits
    limit_rows = _mapping(action_limits, "action-use limits", 0, MAX_ACTIONS, origins)
    limits = {}
    for name, limit in limit_rows:
        origin = ("action_limit", name)
        if name not in action_names:
            _fail(f"Action-use limit names undeclared action {name!r}.", origins, origin)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= horizon:
            _fail(f"Action-use limits must be from 0 to the horizon ({horizon}).", origins, origin)
        limits[name] = limit
    already_used = {} if already_used is None else already_used
    used_rows = _mapping(already_used, "already-used action counts", 0, MAX_ACTIONS, origins)
    initial_uses = {}
    for name, count in used_rows:
        origin = ("already_used", name)
        if name not in limits:
            _fail(f"Already-used count for {name!r} needs an action-use limit.", origins, origin)
        if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= limits[name]:
            _fail(f"Already-used count for {name!r} must be from 0 to its action-use limit.", origins, origin)
        initial_uses[name] = count
    limit_vector = tuple(limits.get(name, horizon) for name in action_names)
    use_vector = tuple(initial_uses.get(name, 0) for name in action_names)
    normalized = {}
    for name, action in action_rows:
        action_origin = ("action", name)
        if not isinstance(action, MacroAction):
            _fail(f"Macro-action {name!r} must use an explicit transition table.", origins, action_origin)
        transition_rows = _mapping(action.transitions, f"transitions for {name!r}", 1, MAX_STATES,
                                   origins, action_origin)
        table = {}
        for from_state, transition in transition_rows:
            origin = ("transition", name, from_state)
            if not isinstance(from_state, str) or not from_state.strip() or from_state not in safe:
                _fail(f"Macro-action {name!r} starts from undeclared state {from_state!r}.", origins, origin)
            if terminal[from_state]:
                _fail(f"Macro-action {name!r} cannot leave terminal state {from_state!r}.", origins, origin)
            if not isinstance(transition, Transition):
                _fail(f"Macro-action {name!r} needs explicit Transition records.", origins, origin)
            if not isinstance(transition.next_state, str) or not transition.next_state.strip():
                _fail(f"Macro-action {name!r} needs a nonempty text target state.", origins, origin)
            if transition.next_state not in safe:
                _fail(f"Macro-action {name!r} reaches undeclared state {transition.next_state!r}.", origins, origin)
            if not isinstance(transition.evidence, str) or not transition.evidence.strip():
                _fail(f"Every transition in {name!r} needs written evidence.", origins, origin)
            table[from_state] = Transition(
                transition.next_state,
                _number(transition.reward, f"Reward for {name!r} from {from_state!r}", origins, origin),
                transition.evidence.strip(),
            )
        normalized[name] = table

    terminal_rewards = {} if terminal_rewards is None else terminal_rewards
    terminal_rows = _mapping(terminal_rewards, "terminal rewards", 0, MAX_STATES, origins)
    terminal_values = {}
    for state, value in terminal_rows:
        origin = ("terminal_reward", state)
        if not isinstance(state, str) or state not in safe or not terminal[state]:
            _fail("Every terminal reward must name a declared terminal state.", origins, origin)
        terminal_values[state] = _number(value, f"Terminal reward for {state!r}", origins, origin)
    for state in safe:
        terminal_values.setdefault(state, Fraction(0))
    return _Prepared(initial_state, safe, terminal, action_names, normalized, terminal_values,
                     limit_vector, use_vector, horizon, max_nodes)


def explore_horizon(states, initial_state, actions, horizon, *, terminal_rewards=None,
                    action_limits=None, already_used=None, max_nodes=MAX_NODES):
    prepared = _prepare_model(states, initial_state, actions, horizon,
                              terminal_rewards=terminal_rewards, action_limits=action_limits,
                              already_used=already_used, max_nodes=max_nodes)
    return _explore_prepared(prepared)


def _explore_prepared(prepared):
    initial_state = prepared.initial_state
    safe = prepared.safe
    terminal = prepared.terminal
    action_names = prepared.action_names
    transitions = prepared.transitions
    terminal_values = prepared.terminal_values
    action_limits = prepared.action_limits
    horizon = prepared.horizon
    max_nodes = prepared.max_nodes
    if not safe[initial_state]:
        return HorizonPlan("unsafe initial state", None, None, None, (), initial_state, None, 0, 0, horizon)

    @dataclass(frozen=True)
    class _Choice:
        value: Fraction
        path: tuple[HorizonStep, ...]
        ending_state: str
        stopping_condition: str

    memo = {}
    expanded = 0
    pruned_unsafe = 0

    class _Limit(Exception):
        pass

    def solve(state, remaining, uses):
        nonlocal expanded, pruned_unsafe
        key = (state, remaining, uses)
        if key in memo:
            return memo[key]
        if expanded >= max_nodes:
            raise _Limit
        expanded += 1
        if terminal[state]:
            best = _Choice(terminal_values[state], (), state, "terminal")
            memo[key] = best
            return best
        if remaining == 0:
            best = _Choice(terminal_values[state], (), state, "horizon")
            memo[key] = best
            return best
        best = None
        for index, name in enumerate(action_names):
            if uses[index] >= action_limits[index]:
                continue
            transition = transitions[name].get(state)
            if transition is None:
                continue
            if not safe[transition.next_state]:
                pruned_unsafe += 1
                continue
            next_uses = uses[:index] + (uses[index] + 1,) + uses[index + 1:]
            future = solve(transition.next_state, remaining - 1, next_uses)
            if future is None:
                continue
            candidate = _Choice(
                transition.reward + future.value,
                (HorizonStep(name, state, transition.next_state, transition.reward,
                             transition.evidence),) + future.path,
                future.ending_state,
                future.stopping_condition,
            )
            if best is None or candidate.value > best.value or (
                candidate.value == best.value and _path_key(candidate.path) < _path_key(best.path)
            ):
                best = candidate
        memo[key] = best
        return best

    try:
        choice = solve(initial_state, horizon, prepared.initial_uses)
    except _Limit:
        return HorizonPlan("unknown", None, None, None, (), None, None, expanded, pruned_unsafe, horizon)
    if choice is None:
        return HorizonPlan("blocked", None, None, None, (), None, None, expanded, pruned_unsafe, horizon)
    if not choice.path:
        return HorizonPlan("complete", choice.stopping_condition, None, choice.value, (), choice.ending_state,
                           terminal_values[choice.ending_state], expanded, pruned_unsafe, horizon)
    return HorizonPlan("complete", choice.stopping_condition, choice.path[0].action, choice.value, choice.path,
                       choice.ending_state, terminal_values[choice.ending_state],
                       expanded, pruned_unsafe, horizon)


def _mapping(value, label, minimum, maximum, origins=None, origin="header"):
    if not isinstance(value, Mapping):
        _fail(f"{label.capitalize()} must be finite named tables.", origins, origin)
    rows = tuple(value.items())
    if not minimum <= len(rows) <= maximum:
        _fail(f"{label.capitalize()} must contain from {minimum} to {maximum} entries.", origins, origin)
    try:
        unique = len({name for name, _ in rows}) == len(rows)
    except TypeError:
        _fail(f"{label.capitalize()} need hashable names.", origins, origin)
    if not unique:
        _fail(f"{label.capitalize()} names must be unique.", origins, origin)
    return rows


def _number(value, label, origins=None, origin="header"):
    try:
        return _exact(value, label)
    except InformationError as error:
        _fail(str(error), origins, origin)


def _path_key(path):
    return tuple((step.action.casefold(), step.action) for step in path)


_PLAN_HEADER = re.compile(
    r'^Look ([0-9]+) steps? ahead from "([^"\n]+)", giving the ([\w ]+?) \(text, if any\) and the ([\w ]+?) \(number, if any\):$', re.I
)
_STATEFUL_PLAN_HEADER = re.compile(
    r'^Look ([0-9]+) steps? ahead, giving the ([\w ]+?) \(text, if any\) and the ([\w ]+?) \(([^()\n]+?), if any\):$', re.I
)
_STATE_ROW = re.compile(r'^State "([^"\n]+)" is (safe|unsafe)(?: and (terminal))?\.$', re.I)
_TERMINAL_REWARD = re.compile(r'^State "([^"\n]+)" has terminal reward (-?[0-9]+(?:\.[0-9]+)?)\.$', re.I)
_ACTION_ROW = re.compile(
    r'^"([^"\n]+)" takes "([^"\n]+)" to "([^"\n]+)" and earns (-?[0-9]+(?:\.[0-9]+)?) because "([^"\n]+)"\.$', re.I
)
_NODE_LIMIT = re.compile(r'^Search at most ([0-9]+) states?\.$', re.I)
_ACTION_LIMIT = re.compile(r'^Use "([^"\n]+)" at most ([0-9]+) times?\.$', re.I)
_ALREADY_USED = re.compile(r'^Already used "([^"\n]+)" ([0-9]+) times?\.$', re.I)
_OPTION_BLOCK = re.compile(r'^Option "([^"\n]+)":$', re.I)
_OPTION_NOOP = re.compile(r'^Option "([^"\n]+)" does nothing\.$', re.I)
_EACH_STEP = re.compile(r'^Each step:$', re.I)
_STAY_SAFE = re.compile(r'^Stay safe when (.+)\.$', re.I)
_STOP_WHEN = re.compile(r'^Stop when (.+)\.$', re.I)
_SCORE_BY = re.compile(r'^Score by (.+)\.$', re.I)
_REWARD_BY = re.compile(r'^Reward by (.+)\.$', re.I)


def plan_ahead(s):
    text = s.line.text.strip()
    return _PLAN_HEADER.fullmatch(text) is not None or _STATEFUL_PLAN_HEADER.fullmatch(text) is not None


def _freeze_state_value(value, depth=0):
    from .runtime import ESMap, ESSet, RecordValue, TaggedValue, Thing
    if depth > 12:
        return None
    if value is None or type(value) in (bool, int, str, bytes, Fraction, Decimal, date, datetime, timedelta):
        return (type(value).__name__, value)
    if isinstance(value, Thing):
        return ("thing", value.serial)
    if isinstance(value, RecordValue):
        parts = []
        for name, item in value.fields:
            frozen = _freeze_state_value(item, depth + 1)
            if frozen is None:
                return None
            parts.append((name, frozen))
        return ("record", value.kind, tuple(parts))
    if isinstance(value, TaggedValue):
        parts = []
        for name, item in value.fields:
            frozen = _freeze_state_value(item, depth + 1)
            if frozen is None:
                return None
            parts.append((name, frozen))
        return ("tagged", value.tag, tuple(parts))
    if isinstance(value, (list, tuple, ESSet)):
        items = value.items if isinstance(value, ESSet) else value
        parts = []
        for item in items:
            frozen = _freeze_state_value(item, depth + 1)
            if frozen is None:
                return None
            parts.append(frozen)
        return (type(value).__name__, tuple(parts))
    if isinstance(value, (set, frozenset)):
        parts = []
        for item in value:
            frozen = _freeze_state_value(item, depth + 1)
            if frozen is None:
                return None
            parts.append(frozen)
        return ("set", tuple(sorted(parts, key=repr)))
    if isinstance(value, (dict, ESMap)):
        pairs = value.pairs if isinstance(value, ESMap) else sorted(value.items(), key=lambda pair: repr(pair[0]))
        parts = []
        for key, item in pairs:
            fk = _freeze_state_value(key, depth + 1)
            fv = _freeze_state_value(item, depth + 1)
            if fk is None or fv is None:
                return None
            parts.append((fk, fv))
        return ("map", tuple(parts))
    return None


_MISSING = object()


def _starting_values(world, env):
    """The values a search starts from, so that a state can be named by what differs."""
    things = {thing.serial: (dict(thing.fields), set(thing.marks), bool(thing.removed))
              for items in world.things.values() for thing in items}
    frames = []
    while env is not None:
        frames.append(dict(env.vars))
        env = env.parent
    return things, frames


def _differences(values, before):
    """The frozen values that are not what they were, or None when one can't be compared."""
    rows = []
    for name, value in values.items():
        old = before.get(name, _MISSING)
        if value is old:
            continue
        frozen = _freeze_state_value(value)
        if frozen is None:
            return None
        if old is _MISSING or frozen != _freeze_state_value(old):
            rows.append((name, frozen))
    rows.extend((name, "gone") for name in before if name not in values)
    return tuple(sorted(rows, key=lambda row: str(row[0])))


def _world_state_key(world, env, start):
    from ._snapshots import WorldSnapshot
    things, frames = start
    thing_rows, seen = [], set()
    for items in world.things.values():
        for thing in items:
            if thing.serial in seen:
                continue
            seen.add(thing.serial)
            fields, marks, removed = things.get(thing.serial, ({}, None, False))
            changed = _differences(thing.fields, fields)
            if changed is None:
                return None
            if changed or thing.marks != marks or bool(thing.removed) != removed:
                thing_rows.append((thing.serial, thing.kind, thing.name, changed,
                                   tuple(sorted(thing.marks)), bool(thing.removed)))
    thing_rows.sort(key=lambda row: row[0])
    gone = tuple(sorted(serial for serial in things if serial not in seen))
    var_frames = []
    for frame in frames:
        values = {slot: value for slot, value in env.vars.items()
                  if not (isinstance(slot, str) and slot.startswith("\0")) and not isinstance(value, WorldSnapshot)}
        changed = _differences(values, {slot: value for slot, value in frame.items() if slot in values})
        if changed is None:
            return None
        var_frames.append(changed)
        env = env.parent
    return (tuple(thing_rows), gone, tuple(var_frames))


def _remembered(world):
    """What a path leaves behind besides fields and names, such as what a rule remembers."""
    return tuple(dict(getattr(world, name)) for name in
                 ("past", "made", "beliefs", "thing_parts", "component_slots", "kept_order", "assumptions"))


def _exact_score_type(c, line, type_text):
    from .compiler import Sentence
    from .lexer import read_source
    probe = read_source(f"Let x ({type_text}, if any) be nothing.")[0]
    ps = Sentence(probe)
    ps.next()
    ps.next()
    ps.expect_punct("(")
    try:
        full_type = c.bracket_type(ps)
    except EnglishError:
        raise EnglishError(f'Unsupported horizon value type "{type_text}".', line, teach="fit") from None
    base_type = full_type[:-1] if full_type.endswith("?") else full_type
    if base_type not in ("number", "money", "percent", "time") and base_type not in c.currencies:
        raise EnglishError(
            f'A horizon value must be an exact number, money, percent, or time, not "{type_text}".',
            line, teach="fit",
        )
    return base_type, full_type


def _sub_sentence(line, prefix_words):
    from .compiler import Sentence
    toks = line.tokens
    trimmed = toks[prefix_words:]
    return Sentence(line, list(trimmed))


def _reject_external_effects(eff, line):
    for cat in ("model", "judge", "web", "files"):
        if cat in getattr(eff, "direct_effects", {}):
            raise EnglishError(
                'Inside "Look ahead:", options and rules must be pure deterministic state transitions without model, judge, web, or file calls.',
                line, teach="counterfactual",
            )
    if getattr(eff, "direct_asks_user", None) is not None:
        raise EnglishError('Inside "Look ahead:", a program cannot ask the user.', line, teach="counterfactual")
    if eff.direct_reads_beyond_calendar is not None:
        raise EnglishError('Inside "Look ahead:", nothing is read from outside the program.', line, teach="counterfactual",
                           hint='Read it before "Look ahead:", and use what was read inside.')


def _tried_steps(each_steps, option_bodies, horizon, line, initial_checks=(), step_checks=()):
    """What the prover checks of a look ahead: each option before Each step, and nothing is kept."""
    from .prover import SConst, SLoop, SNoop, SSuppose, detailed

    def repeated(steps):
        return SLoop("repeat", None, SConst(True, "yes or no"), None, steps, line, loop_id=object(),
                     count_expr=SConst(Fraction(horizon), "number"))

    def syms(steps):
        return tuple(getattr(step, "sym", None) for step in steps)

    def checked(exprs):
        return tuple(detailed(SNoop((expr,), expr_line), sentence="tried condition") for expr, expr_line in exprs
                     if expr is not None)

    options = tuple(repeated(syms(body)) for body in option_bodies if body)
    return SSuppose(checked(initial_checks) + (repeated(options + syms(each_steps) + checked(step_checks)),), line=line)


def _found_later(bindings, line, noted=lambda node: node):
    """A look ahead changes only its two answers, and it can reach its search limit."""
    from .prover import SAssign, SMayFail, SUnknown

    return (noted(SMayFail("a look ahead can fail", line)), *(
        SAssign("var", binding.slot, None, noted(SUnknown(binding.type, "the answer of a look ahead")), line,
                name=binding.name, val_type=binding.type) for binding in bindings))


def _plan_stateful(c, s, header):
    from . import _private_flow as private_flow
    from ._counterfactual_syntax import asks_a_model, dry_run, imagined_block
    from ._dependencies import recorded
    from ._information import bind_result_outputs
    from .compiler import Effects, Scope
    from .prover import SSeq
    from .runtime import Env

    line = s.line
    horizon = int(header[1])
    if not 1 <= horizon <= MAX_HORIZON:
        raise EnglishError(f"The horizon must be from 1 to {MAX_HORIZON} steps.", line, teach="fit")
    score_base, score_opt_type = _exact_score_type(c, line, header[4].strip())
    c.needs_block(s, True)
    while not s.at_end():
        s.next()
    c.end(s)

    saved_present = c.present
    options = {}
    each_step_body = None
    safety_conds = []
    stop_conds = []
    safety_syms = []
    stop_syms = []
    score_expr = None
    reward_expr = None
    score_sym = None
    reward_sym = None
    action_limits = {}
    already_used = {}
    max_nodes = None
    saw_protected = None
    saw_opinion = None
    search = private_flow.search(c, line, 'an option of "Look ahead"')

    with imagined_block(c, "Look ahead:", line) as cb:
        for child in line.children:
            c.line = child
            raw = child.text.strip()
            opt_block = _OPTION_BLOCK.fullmatch(raw)
            opt_noop = _OPTION_NOOP.fullmatch(raw)
            each_row = _EACH_STEP.fullmatch(raw)
            safe_row = _STAY_SAFE.fullmatch(raw)
            stop_row = _STOP_WHEN.fullmatch(raw)
            score_row = _SCORE_BY.fullmatch(raw)
            reward_row = _REWARD_BY.fullmatch(raw)
            node_row = _NODE_LIMIT.fullmatch(raw)
            limit_row = _ACTION_LIMIT.fullmatch(raw)
            used_row = _ALREADY_USED.fullmatch(raw)

            if opt_block or opt_noop:
                name = (opt_block or opt_noop).group(1)
                if not name.strip():
                    raise EnglishError("Every option needs a nonempty text name.", child, teach="sentence_form")
                if name in options:
                    raise EnglishError(f'Option "{name}" is declared more than once.', child, teach="taken")
                if len(options) >= MAX_ACTIONS:
                    raise EnglishError(f"Horizon planning supports at most {MAX_ACTIONS} options.", child, teach="fit")
                if opt_noop:
                    if child.children:
                        raise EnglishError("A no-op option cannot contain nested steps.", child, teach="sentence_form")
                    options[name] = ()
                else:
                    if not child.children:
                        raise EnglishError(f'Option "{name}" needs at least one step, or write Option "{name}" does nothing.', child, teach="sentence_form")
                    scratch = Effects()
                    c.effects = scratch
                    c.recorders = [scratch]
                    c.present = saved_present
                    c.trying += 1
                    c.try_saw_protected_stack.append(None)
                    c.try_saw_opinion_stack.append(None)
                    try:
                        with private_flow.trying(c, search):
                            body = c.block(child.children, Scope(c.scope))
                    finally:
                        c.trying -= 1
                        bp = c.try_saw_protected_stack.pop()
                        bo = c.try_saw_opinion_stack.pop()
                    _reject_external_effects(scratch, child)
                    if bp is not None and saw_protected is None:
                        saw_protected = bp[0]
                    if bo is not None and saw_opinion is None:
                        saw_opinion = bo[0]
                    options[name] = tuple(body)
            elif each_row:
                if each_step_body is not None:
                    raise EnglishError('Write "Each step:" only once in a horizon block.', child, teach="taken")
                if not child.children:
                    raise EnglishError('"Each step:" needs at least one indented step.', child, teach="sentence_form")
                scratch = Effects()
                c.effects = scratch
                c.recorders = [scratch]
                c.present = saved_present
                c.trying += 1
                c.try_saw_protected_stack.append(None)
                c.try_saw_opinion_stack.append(None)
                try:
                    with private_flow.trying(c, search):
                        each_step_body = tuple(c.block(child.children, Scope(c.scope)))
                finally:
                    c.trying -= 1
                    bp = c.try_saw_protected_stack.pop()
                    bo = c.try_saw_opinion_stack.pop()
                _reject_external_effects(scratch, child)
                if bp is not None and saw_protected is None:
                    saw_protected = bp[0]
                if bo is not None and saw_opinion is None:
                    saw_opinion = bo[0]
            elif safe_row or stop_row:
                if child.children:
                    raise EnglishError("Horizon condition rows cannot contain nested steps.", child, teach="sentence_form")
                prefix_len = 3 if safe_row else 2
                scratch = Effects()
                c.effects = scratch
                c.recorders = [scratch]
                c.present = saved_present
                cs = _sub_sentence(child, prefix_len)
                with c.flow.value() as read:
                    cond = c.condition(cs)
                c.end(cs)
                cb.rests_on |= read.marks
                _reject_external_effects(scratch, child)
                if getattr(cond, "protected", False) and saw_protected is None:
                    saw_protected = getattr(cond, "protected_from", None) or "a horizon condition"
                if getattr(cond, "integrity", None) == "opinion" and saw_opinion is None:
                    saw_opinion = getattr(cond, "integrity_from", None) or "a model opinion"
                if safe_row:
                    safety_conds.append(cond.fn)
                    safety_syms.append((cond.sym, child))
                else:
                    stop_conds.append(cond.fn)
                    stop_syms.append((cond.sym, child))
            elif score_row or reward_row:
                if child.children:
                    raise EnglishError("Horizon score rows cannot contain nested steps.", child, teach="sentence_form")
                if score_row and score_expr is not None:
                    raise EnglishError('Write "Score by" only once.', child, teach="taken")
                if reward_row and reward_expr is not None:
                    raise EnglishError('Write "Reward by" only once.', child, teach="taken")
                scratch = Effects()
                c.effects = scratch
                c.recorders = [scratch]
                c.present = saved_present
                es = _sub_sentence(child, 2)
                expr = c.expr(es)
                c.need(es, expr)
                c.end(es)
                cb.rests_on |= expr.marks
                _reject_external_effects(scratch, child)
                if not c.fits(expr.type, score_base):
                    raise EnglishError(
                        f'Horizon {"score" if score_row else "reward"} must be {c.describe(score_base)}, not {c.describe(expr.type)}.',
                        child, teach="fit",
                    )
                if getattr(expr, "protected", False) and saw_protected is None:
                    saw_protected = getattr(expr, "protected_from", None) or "a horizon score"
                if getattr(expr, "integrity", None) == "opinion" and saw_opinion is None:
                    saw_opinion = getattr(expr, "integrity_from", None) or "a model opinion"
                if score_row:
                    score_expr = expr.fn
                    score_sym = (expr.sym, child)
                else:
                    reward_expr = expr.fn
                    reward_sym = (expr.sym, child)
            elif node_row:
                if child.children:
                    raise EnglishError("Horizon rows cannot contain nested steps.", child, teach="sentence_form")
                if max_nodes is not None:
                    raise EnglishError("State the search limit only once.", child, teach="taken")
                max_nodes = int(node_row[1])
                if not 1 <= max_nodes <= MAX_NODES:
                    raise EnglishError(f"The search node limit must be from 1 to {MAX_NODES}.", child, teach="fit")
            elif limit_row:
                if child.children:
                    raise EnglishError("Horizon rows cannot contain nested steps.", child, teach="sentence_form")
                name, limit = limit_row.groups()
                if name in action_limits:
                    raise EnglishError(f'Action "{name}" repeats its use limit.', child, teach="taken")
                action_limits[name] = (int(limit), child)
            elif used_row:
                if child.children:
                    raise EnglishError("Horizon rows cannot contain nested steps.", child, teach="sentence_form")
                name, count = used_row.groups()
                if name in already_used:
                    raise EnglishError(f'Action "{name}" repeats its already-used count.', child, teach="taken")
                already_used[name] = (int(count), child)
            else:
                raise EnglishError(
                    'Use Option, Each step, Stay safe when, Stop when, Score by, Reward by, action-use, or Search at most clauses.',
                    child, teach="sentence_form",
                )
        cb.rests_on |= c.flow.here_left()
    c.flow.rests_only_on(cb.rests_on)

    _reject_external_effects(cb.effects, line)
    if asks_a_model(cb):
        raise EnglishError(
            'Inside "Look ahead:", options and rules cannot call a verb or workout that asks a model or judge.',
            line, teach="counterfactual",
        )

    if not options:
        raise EnglishError('A stateful horizon needs at least one Option "<name>": block.', line, teach="fit")
    if score_expr is None and reward_expr is None:
        raise EnglishError('A stateful horizon needs "Score by <value>." or "Reward by <value>.".', line, teach="fit")
    if max_nodes is None:
        raise EnglishError("State the finite search limit with: Search at most <number> states.", line, teach="fit")

    action_names = tuple(sorted(options.keys(), key=lambda item: (item.casefold(), item)))
    limits_map = {}
    for name, (limit, origin_line) in action_limits.items():
        if name not in options:
            raise EnglishError(f"Action-use limit names undeclared option {name!r}.", origin_line, teach="fit")
        if not 0 <= limit <= horizon:
            raise EnglishError(f"Action-use limits must be from 0 to the horizon ({horizon}).", origin_line, teach="fit")
        limits_map[name] = limit
    uses_map = {}
    for name, (count, origin_line) in already_used.items():
        if name not in limits_map:
            raise EnglishError(f"Already-used count for {name!r} needs an action-use limit.", origin_line, teach="fit")
        if not 0 <= count <= limits_map[name]:
            raise EnglishError(f"Already-used count for {name!r} must be from 0 to its action-use limit.", origin_line, teach="fit")
        uses_map[name] = count

    limit_vector = tuple(limits_map.get(name, horizon) for name in action_names)
    constrained_indices = tuple(i for i, name in enumerate(action_names) if name in limits_map)
    constrained_index_map = {action_idx: pos for pos, action_idx in enumerate(constrained_indices)}
    use_vector = tuple(uses_map.get(action_names[i], 0) for i in constrained_indices)
    option_bodies = tuple(options[name] for name in action_names)
    each_steps = each_step_body or ()
    safe_fns = tuple(safety_conds)
    stop_fns = tuple(stop_conds)
    run_block = c.run_block

    names = (" ".join(header[2].casefold().split()), " ".join(header[3].casefold().split()))
    leading = len(line.text) - len(line.text.lstrip())
    bindings = bind_result_outputs(
        c, s, line,
        tuple((name, type_, leading + header.start(index + 2), leading + header.end(index + 2))
              for index, (name, type_) in enumerate(((names[0], "text?"), (names[1], score_opt_type))))
    )
    private_flow.choice(search, bindings)
    for binding in bindings:
        if saw_protected is not None:
            binding.protected = True
            binding.protected_from = saw_protected
        if saw_opinion is not None:
            binding.integrity = "opinion"
            binding.integrity_from = saw_opinion

    def _eval_exact_val(fn, env):
        try:
            return _exact(fn(env), "Horizon score")
        except InformationError as error:
            raise EnglishError(str(error), line, stage="run", recoverable=True, teach="fit") from None

    def _is_safe(env):
        for cond in safe_fns:
            if not bool(cond(env)):
                return False
        return True

    def _is_terminal(env):
        return any(bool(cond(env)) for cond in stop_fns)

    def execute(env):
        world = env.world
        expanded = 0
        memo = {}
        remembered = _remembered(world)
        start = _starting_values(world, env)

        class _Limit(Exception):
            pass

        def solve(remaining, uses):
            nonlocal expanded
            state_key = _world_state_key(world, env, start) if _remembered(world) == remembered else None
            memo_key = (state_key, remaining, uses) if state_key is not None else None
            if memo_key is not None and memo_key in memo:
                return memo[memo_key]
            if expanded >= max_nodes:
                raise _Limit
            expanded += 1
            if _is_terminal(env) or remaining == 0:
                val = _eval_exact_val(score_expr, env) if score_expr is not None else Fraction(0)
                result = (val, ())
                if memo_key is not None:
                    memo[memo_key] = result
                return result
            best = None
            for index, name in enumerate(action_names):
                cpos = constrained_index_map.get(index)
                if cpos is not None and uses[cpos] >= limit_vector[index]:
                    continue
                restore_step = world.imagined(env)
                try:
                    try:
                        if option_bodies[index]:
                            run_block(option_bodies[index], Env(env))
                        if each_steps:
                            run_block(each_steps, Env(env))
                    except EnglishError as error:
                        if error.key == "no_model":
                            raise EnglishError(
                                'Inside "Look ahead:", options and rules cannot call a model or judge.',
                                line, stage="run", recoverable=False, teach="counterfactual",
                            ) from None
                        if error.recoverable:
                            continue
                        raise
                    if not _is_safe(env):
                        continue
                    step_reward = _eval_exact_val(reward_expr, env) if reward_expr is not None else Fraction(0)
                    if cpos is not None:
                        next_uses = uses[:cpos] + (uses[cpos] + 1,) + uses[cpos + 1:]
                    else:
                        next_uses = uses
                    future = solve(remaining - 1, next_uses)
                    if future is None:
                        continue
                    total = step_reward + future[0]
                    path = (name,) + future[1]
                    key_pair = tuple((item.casefold(), item) for item in path)
                    if best is None or total > best[0] or (total == best[0] and key_pair < best[2]):
                        best = (total, path, key_pair)
                finally:
                    restore_step()
            result = None if best is None else (best[0], best[1])
            if memo_key is not None:
                memo[memo_key] = result
            return result

        with dry_run(world, env):
            if not _is_safe(env):
                choice = None
            else:
                try:
                    choice = solve(horizon, use_vector)
                except _Limit:
                    raise EnglishError(
                        "The horizon search reached its state limit; optimality is not proved and no result was stored.",
                        line, stage="run", recoverable=True, problem="bounded search", teach="search_limit",
                    ) from None

        if choice is None or not choice[1]:
            env.vars[bindings[0].slot] = None
            env.vars[bindings[1].slot] = choice[0] if choice is not None else None
        else:
            env.vars[bindings[0].slot] = choice[1][0]
            env.vars[bindings[1].slot] = choice[0]

    initial_checks = tuple(safety_syms) + tuple(stop_syms) + ((score_sym,) if stop_syms and score_sym is not None else ())
    step_checks = tuple(safety_syms) + tuple(stop_syms) + tuple(item for item in (reward_sym, score_sym) if item is not None)
    c.flow.rests_on_all_seen()
    execute.sym = SSeq((_tried_steps(each_steps, option_bodies, horizon, line, initial_checks, step_checks),
                        *_found_later(bindings, line, recorded)))
    return execute


def plan(c, s):
    stateful_header = _STATEFUL_PLAN_HEADER.fullmatch(s.line.text.strip())
    if stateful_header is not None:
        return _plan_stateful(c, s, stateful_header)
    from ._information import bind_result_outputs
    from .prover import SSeq

    line = s.line
    header = _PLAN_HEADER.fullmatch(line.text.strip())
    if header is None:
        s.fail('Write: Look <number> steps ahead from "<state>", giving the <action> (text, if any) and the <reward> (number, if any):',
               s.peek(), teach="sentence_form")
    horizon = int(header[1])
    initial_state = header[2]
    c.needs_block(s, True)
    while not s.at_end():
        s.next()
    c.end(s)
    states = {}
    terminal_rewards = {}
    action_rows = {}
    action_limits = {}
    already_used = {}
    origins = {"header": line}
    max_nodes = None
    for child in line.children:
        if child.children:
            raise EnglishError("Horizon rows cannot contain nested steps.", child, teach="sentence_form")
        raw = child.text.strip()
        state_row = _STATE_ROW.fullmatch(raw)
        terminal_row = _TERMINAL_REWARD.fullmatch(raw)
        action_row = _ACTION_ROW.fullmatch(raw)
        node_row = _NODE_LIMIT.fullmatch(raw)
        limit_row = _ACTION_LIMIT.fullmatch(raw)
        used_row = _ALREADY_USED.fullmatch(raw)
        if state_row:
            name, safety, terminal_word = state_row.groups()
            specification = StateSpec(safety.casefold() == "safe", terminal_word is not None)
            if name in states:
                if states[name] != specification:
                    raise EnglishError(f'State "{name}" has contradictory safety declarations.', child, teach="fit")
                raise EnglishError(f'State "{name}" is declared more than once.', child, teach="taken")
            states[name] = specification
            origins[("state", name)] = child
        elif terminal_row:
            name, value = terminal_row.groups()
            if name in terminal_rewards:
                raise EnglishError(f'State "{name}" repeats its terminal reward.', child, teach="taken")
            terminal_rewards[name] = Fraction(value)
            origins[("terminal_reward", name)] = child
        elif action_row:
            name, source, target, reward, evidence = action_row.groups()
            transitions = action_rows.setdefault(name, {})
            if source in transitions:
                raise EnglishError(f'Action "{name}" has two transitions from "{source}".', child, teach="taken")
            transitions[source] = Transition(target, Fraction(reward), evidence)
            origins[("transition", name, source)] = child
            origins[("action", name)] = child
        elif node_row:
            if max_nodes is not None:
                raise EnglishError("State the search limit only once.", child, teach="taken")
            max_nodes = int(node_row[1])
            origins[("search_limit",)] = child
        elif limit_row:
            name, limit = limit_row.groups()
            if name in action_limits:
                raise EnglishError(f'Action "{name}" repeats its use limit.', child, teach="taken")
            action_limits[name] = int(limit)
            origins[("action_limit", name)] = child
        elif used_row:
            name, count = used_row.groups()
            if name in already_used:
                raise EnglishError(f'Action "{name}" repeats its already-used count.', child, teach="taken")
            already_used[name] = int(count)
            origins[("already_used", name)] = child
        else:
            if raw.startswith('"') and " takes " in raw:
                raise EnglishError('Every transition row needs written evidence after "because".', child, teach="evidence")
            raise EnglishError('Use State, transition, terminal reward, action-use, or Search at most clauses.',
                               child, teach="sentence_form")
    if max_nodes is None:
        raise EnglishError("State the finite search limit with: Search at most <number> states.", line, teach="fit")
    try:
        actions = {name: MacroAction(transitions) for name, transitions in action_rows.items()}
        prepared = _prepare_model(states, initial_state, actions, horizon,
                                  terminal_rewards=terminal_rewards, action_limits=action_limits,
                                  already_used=already_used, max_nodes=max_nodes, origins=origins)
    except HorizonError as error:
        raise EnglishError(str(error), error.line or line, teach="fit") from None
    names = (" ".join(header[3].casefold().split()), " ".join(header[4].casefold().split()))
    leading = len(line.text) - len(line.text.lstrip())
    bindings = bind_result_outputs(
        c, s, line,
        tuple((name, type_, leading + header.start(index + 3), leading + header.end(index + 3))
              for index, (name, type_) in enumerate(((names[0], "text?"), (names[1], "number?"))))
    )

    def execute(env):
        plan_value = _explore_prepared(prepared)
        if plan_value.status == "unknown":
            raise EnglishError("The horizon search reached its state limit; no result was stored.", line,
                               stage="run", recoverable=True, problem="bounded search", teach="search_limit")
        if plan_value.status == "complete":
            first = plan_value.first_action
            total = plan_value.total_reward
        else:
            first = total = None
        env.vars[bindings[0].slot] = first
        env.vars[bindings[1].slot] = total

    execute.sym = SSeq(_found_later(bindings, line))
    return execute
