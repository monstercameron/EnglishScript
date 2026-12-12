from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
import re

from ._information import InformationError, _exact
from .lexer import EnglishError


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
_STATE_ROW = re.compile(r'^State "([^"\n]+)" is (safe|unsafe)(?: and (terminal))?\.$', re.I)
_TERMINAL_REWARD = re.compile(r'^State "([^"\n]+)" has terminal reward (-?[0-9]+(?:\.[0-9]+)?)\.$', re.I)
_ACTION_ROW = re.compile(
    r'^"([^"\n]+)" takes "([^"\n]+)" to "([^"\n]+)" and earns (-?[0-9]+(?:\.[0-9]+)?) because "([^"\n]+)"\.$', re.I
)
_NODE_LIMIT = re.compile(r'^Search at most ([0-9]+) states?\.$', re.I)
_ACTION_LIMIT = re.compile(r'^Use "([^"\n]+)" at most ([0-9]+) times?\.$', re.I)
_ALREADY_USED = re.compile(r'^Already used "([^"\n]+)" ([0-9]+) times?\.$', re.I)

def plan_ahead(s):
    return _PLAN_HEADER.fullmatch(s.line.text.strip()) is not None


def plan(c, s):
    from ._information import bind_result_outputs
    from .prover import SOpaque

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

    execute.sym = SOpaque("the bounded horizon plan is not expanded into prover decisions", line)
    return execute
