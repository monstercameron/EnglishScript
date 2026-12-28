from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class TemporalResult:
    status: str
    explored: int
    trace: tuple = ()
    cycle: tuple = ()
    reason: str = ""


@dataclass(frozen=True)
class STemporalOnce:
    kind: str
    choice_set: str
    trigger: str
    forbidden: str
    line: object


@dataclass(frozen=True)
class STemporalCheck:
    kind: str
    choice_set: str
    start: str
    goals: tuple
    max_steps: int
    line: object


def once_ahead(s):
    words = [token.low for token in s.toks[:-1] if token.kind == "WORD"]
    has_article = len(words) >= 4 and words[0] == "once" and words[1] in ("a", "an")
    return (
        has_article
        and "is" in words[3:]
        and s.at_word("once")
        and s.line.terminator == "."
        and any(token.is_punct(",") for token in s.toks)
        and any(tuple(words[index:index + 4]) == ("it", "may", "never", "become")
                for index in range(len(words) - 3))
    )


def check_ahead(s):
    words = [token.low for token in s.toks[:-1] if token.kind == "WORD"]
    return (
        len(words) >= 8
        and words[:2] == ["check", "the"]
        and words[3:6] == ["lifecycle", "for", "up"]
        and words[6] == "to"
        and words[-2:] in (["state", "change"], ["state", "changes"])
        and s.line.terminator == ":"
    )


def _state_phrase(tokens):
    return " ".join(token.low for token in tokens).strip().rstrip(".")


def _lifecycle(c, s, kind):
    spec = c.kind_lifecycles.get(kind.name)
    if spec is None:
        candidates = {}
        for field_type in kind.fields.values():
            candidate = c.lifecycles.get(field_type)
            if candidate is not None and candidate.initial is not None:
                candidates[candidate.choice_set] = candidate
        if len(candidates) == 1:
            spec = next(iter(candidates.values()))
        elif len(candidates) > 1:
            s.fail(f'The lifecycle for {kind.word} is ambiguous; use a kind with one lifecycle field.', teach="promise_unknown")
    if spec is None:
        s.fail(f'A {kind.word} has no lifecycle to check.', teach="promise_unknown")
    choice_set = c.choice_sets.get(spec.choice_set)
    if choice_set is None or spec.initial is None:
        s.fail(f'The lifecycle for {kind.word} has no finite starting state.', teach="promise_unknown")
    states = tuple(choice_set.choices)
    if not spec.edges:
        s.fail(f'The lifecycle for {kind.word} has no allowed state changes.', teach="promise_unknown")
    return spec, states


def second_reading(c, kind, choice_set, trigger, forbidden):
    state_word = c.choice_sets[choice_set].word
    for word in (trigger, forbidden):
        adjective = kind.adjectives.get(word)
        if adjective is not None and not str(adjective.mark or "").startswith("\0lstate:"):
            return (f'"{word}" can be read two ways here: the {state_word} {word}, and the adjective {word}.',
                    f"Give the adjective or the {state_word} another word.")
    for name, field_type in kind.fields.items():
        other = c.choice_sets.get(field_type.rstrip("?"))
        if other is not None and other.name != choice_set and {trigger, forbidden} <= set(other.choices):
            return (f'"{trigger}" and "{forbidden}" can be read two ways here: '
                    f"as choices of {state_word}, and as choices of {other.word}.",
                    f"Give {state_word} or {other.word} other words for its choices.")
    return None


def parse_once(c, s):
    s.next()
    if not s.eat_word("a"):
        s.expect_word("an", teach="promise_form")
    kind = c.read_kind(s)
    s.expect_word("is", teach="promise_form")
    trigger_tokens = []
    while not s.at_end() and not s.peek().is_punct(","):
        trigger_tokens.append(s.next())
    if not trigger_tokens:
        s.fail('Name the state that starts the rule after "Once".', teach="promise_form")
    s.expect_punct(",")
    s.expect_word("it", teach="promise_form")
    s.expect_word("may", teach="promise_form")
    s.expect_word("never", teach="promise_form")
    s.expect_word("become", teach="promise_form")
    forbidden_tokens = []
    while not s.at_end():
        forbidden_tokens.append(s.next())
    if not forbidden_tokens:
        s.fail('Name the state that may never follow the trigger.', teach="promise_form")
    c.end(s)
    spec, states = _lifecycle(c, s, kind)
    trigger = _state_phrase(trigger_tokens)
    forbidden = _state_phrase(forbidden_tokens)
    if trigger not in states:
        s.fail(f'"{trigger}" is not a state in the {kind.word} lifecycle.', teach="choice")
    if forbidden not in states:
        s.fail(f'"{forbidden}" is not a state in the {kind.word} lifecycle.', teach="choice")
    if trigger == forbidden:
        s.fail('The state that starts a "Once" rule must differ from the forbidden state.', teach="promise_form")
    second = second_reading(c, kind, spec.choice_set, trigger, forbidden)
    if second is not None:
        s.fail(second[0], s.toks[0], hint=second[1], teach="ambiguous_name")
    c.has_promises = True

    def step(_env):
        return None

    step.sym = STemporalOnce(kind.name, spec.choice_set, trigger, forbidden, s.line)
    return step


def parse_check(c, s):
    from .compiler import Sentence

    s.next()
    s.expect_word("the", teach="list")
    kind = c.read_kind(s)
    s.expect_word("lifecycle", teach="list")
    s.expect_word("for", teach="count")
    s.expect_word("up", teach="count")
    s.expect_word("to", teach="count")
    count = s.peek()
    if count.kind != "NUMBER" or count.value.denominator != 1 or not 1 <= count.value <= 1000:
        s.fail('Choose a whole-number limit from 1 to 1000 state changes.', count, teach="count")
    max_steps = int(s.next().value)
    s.expect_word("state", teach="list")
    if not (s.eat_word("change") or s.eat_word("changes")):
        s.fail('Write "state change" or "state changes".', teach="list")
    c.needs_block(s, True)
    c.end(s)
    children = s.line.children
    if len(children) != 2:
        s.fail('Write exactly two lines: "Start from <state>." and "Reach <state> or <state>.".', teach="empty_block")
    start_line, goal_line = (Sentence(child) for child in children)
    start_line.expect_word("start", teach="promise_form")
    start_line.expect_word("from", teach="promise_form")
    start_tokens = []
    while not start_line.at_end():
        start_tokens.append(start_line.next())
    if not start_line.at_end():
        start_line.fail('Only one starting state is allowed here.', teach="promise_form")
    goal_line.expect_word("reach", teach="promise_form")
    goal_tokens = [[]]
    while not goal_line.at_end():
        if goal_line.eat_word("or"):
            goal_tokens.append([])
        else:
            goal_tokens[-1].append(goal_line.next())
    if not goal_line.at_end():
        goal_line.fail('Write goal states with "or" between them.', teach="promise_form")
    start = _state_phrase(start_tokens)
    goals = tuple(_state_phrase(group) for group in goal_tokens)
    if not goals or any(not goal for goal in goals):
        goal_line.fail('Name at least one state after "Reach".', teach="promise_form")
    spec, states = _lifecycle(c, s, kind)
    if start not in states:
        start_line.fail(f'"{start}" is not a state in the {kind.word} lifecycle.', teach="choice")
    for goal in goals:
        if goal not in states:
            goal_line.fail(f'"{goal}" is not a state in the {kind.word} lifecycle.', teach="choice")
    c.has_promises = True

    def step(_env):
        return None

    step.sym = STemporalCheck(kind.name, spec.choice_set, start, goals, max_steps, s.line)
    return step


def remember_triggered(seen, trigger_now):
    return bool(seen or trigger_now)


def violates_once_never(seen, trigger_before, forbidden_now):
    return bool(seen or trigger_before) and bool(forbidden_now)


def violates_monotonic_change(before, after, direction="not decrease"):
    if direction == "not decrease":
        return after < before
    if direction == "not increase":
        return after > before
    raise ValueError('direction must be "not decrease" or "not increase"')


def lifecycle_successors(states, edges, state):
    return tuple(target for target in states if state in edges.get(target, ()))


def check_once_never(states, edges, trigger, forbidden, *, max_states=50000):
    if not isinstance(max_states, int) or isinstance(max_states, bool) or max_states < 1:
        raise ValueError("max_states must be a positive whole number")
    states = tuple(states)
    if trigger not in states or forbidden not in states:
        return TemporalResult("unknown", 0, reason="a named state is missing from the lifecycle")
    parents = {trigger: None}
    queue = deque([trigger])
    explored = 0
    while queue:
        current = queue.popleft()
        explored += 1
        for target in lifecycle_successors(states, edges, current):
            if target == forbidden:
                return TemporalResult("disproved", explored, _path_to(current, parents) + (target,), reason="the forbidden state is reachable after the trigger")
            if target in parents:
                continue
            if len(parents) >= max_states:
                return TemporalResult("unknown", explored, reason=f"the state limit of {max_states} was reached")
            parents[target] = current
            queue.append(target)
    return TemporalResult("holds", explored)


def check_lifecycle_eventually(states, edges, start, goals, *, max_steps=1000, max_states=50000):
    states = tuple(states)
    goals = frozenset(goals)
    if start not in states or not goals or not goals.issubset(states):
        return TemporalResult("unknown", 0, reason="a named state is missing from the lifecycle")
    return check_bounded_eventually(
        (start,), lambda state: lifecycle_successors(states, edges, state),
        lambda state: state in goals, max_steps=max_steps, max_states=max_states,
    )


def _check_limits(max_steps, max_states):
    if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 0:
        raise ValueError("max_steps must be a non-negative whole number")
    if not isinstance(max_states, int) or isinstance(max_states, bool) or max_states < 1:
        raise ValueError("max_states must be a positive whole number")


def _initial(initial_states):
    states = tuple(initial_states)
    if not states:
        return (), "the model has no initial states"
    try:
        unique = []
        seen = set()
        for state in states:
            if state not in seen:
                seen.add(state)
                unique.append(state)
    except TypeError:
        return (), "a model state cannot be compared reliably"
    return tuple(unique), ""


def _path_to(state, parents):
    path = [state]
    while parents[path[-1]] is not None:
        path.append(parents[path[-1]])
    path.reverse()
    return tuple(path)


def check_two_state_safety(initial_states, successors, violates, *, max_steps=1000, max_states=50000):
    _check_limits(max_steps, max_states)
    starts, reason = _initial(initial_states)
    if reason:
        return TemporalResult("unknown", 0, reason=reason)
    if len(starts) > max_states:
        return TemporalResult("unknown", 0, reason=f"the state limit of {max_states} was reached")
    depth = {state: 0 for state in starts}
    parents = {state: None for state in starts}
    queue = deque(starts)
    explored = 0
    frontier = False
    while queue:
        current = queue.popleft()
        explored += 1
        try:
            following = tuple(successors(current))
        except Exception as error:
            return TemporalResult("unknown", explored, _path_to(current, parents), reason=str(error))
        if depth[current] >= max_steps:
            if following:
                frontier = True
            continue
        for target in following:
            try:
                bad = bool(violates(current, target))
                hash(target)
            except Exception as error:
                return TemporalResult("unknown", explored, _path_to(current, parents), reason=str(error))
            if bad:
                return TemporalResult("disproved", explored, _path_to(current, parents) + (target,), reason="a transition violates the safety rule")
            if target not in depth:
                if len(depth) >= max_states:
                    return TemporalResult("unknown", explored, reason=f"the state limit of {max_states} was reached")
                depth[target] = depth[current] + 1
                parents[target] = current
                queue.append(target)
    if frontier:
        return TemporalResult("unknown", explored, reason=f"the step limit of {max_steps} was reached")
    return TemporalResult("holds", explored)


def _shortest_path(graph, starts, goal):
    parents = {}
    queue = deque()
    for state in starts:
        if state not in parents:
            parents[state] = None
            queue.append(state)
    while queue:
        current = queue.popleft()
        if goal(current):
            return _path_to(current, parents)
        for target in graph.get(current, ()):
            if target not in parents:
                parents[target] = current
                queue.append(target)
    return ()


def _shortest_cycle(graph, state):
    candidates = []
    for target in graph.get(state, ()):
        if target == state:
            candidates.append((state, state))
            continue
        tail = _shortest_path(graph, (target,), lambda current: state in graph.get(current, ()))
        if tail:
            candidates.append((state,) + tail + (state,))
    if not candidates:
        return ()
    return min(candidates, key=lambda cycle: len(cycle) - 1)


def _shortest_lasso(graph, starts, order, max_steps):
    candidates = []
    ranks = {state: index for index, state in enumerate(order)}
    for state in order:
        cycle = _shortest_cycle(graph, state)
        if not cycle:
            continue
        prefix = _shortest_path(graph, starts, lambda current: current == state)
        if prefix:
            transitions = len(prefix) + len(cycle) - 2
            if transitions <= max_steps:
                candidates.append((transitions, prefix, cycle))
    if not candidates:
        return (), ()
    _, prefix, cycle = min(
        candidates,
        key=lambda candidate: (
            candidate[0], len(candidate[1]),
            tuple(ranks[state] for state in candidate[1]),
            tuple(ranks[state] for state in candidate[2]),
        ),
    )
    return prefix, cycle


def check_bounded_eventually(initial_states, successors, goal, *, max_steps=1000, max_states=50000):
    _check_limits(max_steps, max_states)
    starts, reason = _initial(initial_states)
    if reason:
        return TemporalResult("unknown", 0, reason=reason)
    if len(starts) > max_states:
        return TemporalResult("unknown", 0, reason=f"the state limit of {max_states} was reached")
    for state in starts:
        try:
            if goal(state):
                return TemporalResult("holds", 1, (state,))
        except Exception as error:
            return TemporalResult("unknown", 0, reason=str(error))
    starts_at_depth = tuple((state, 0) for state in starts)
    parents = {layered: None for layered in starts_at_depth}
    visited = set(starts_at_depth)
    queue = deque(starts_at_depth)
    order = list(starts)
    ordered = set(starts)
    graph = {state: [] for state in starts}
    deadlock = None
    frontier = False
    while queue:
        current, depth = queue.popleft()
        current_layer = (current, depth)
        try:
            following = tuple(successors(current))
        except Exception as error:
            path = tuple(state for state, _ in _path_to(current_layer, parents))
            return TemporalResult("unknown", len(visited), path, reason=str(error))
        if depth >= max_steps:
            if following:
                frontier = True
            elif deadlock is None:
                deadlock = current_layer
            continue
        if not following and deadlock is None:
            deadlock = current_layer
        for target in following:
            try:
                target_is_goal = bool(goal(target))
                hash(target)
            except Exception as error:
                path = tuple(state for state, _ in _path_to(current_layer, parents))
                return TemporalResult("unknown", len(visited), path, reason=str(error))
            if target_is_goal:
                continue
            graph.setdefault(current, [])
            if target not in graph[current]:
                graph[current].append(target)
            if target not in ordered:
                ordered.add(target)
                order.append(target)
                graph.setdefault(target, [])
            target_layer = (target, depth + 1)
            if target_layer in visited:
                continue
            if len(visited) >= max_states:
                return TemporalResult("unknown", len(visited), reason=f"the state limit of {max_states} was reached")
            visited.add(target_layer)
            parents[target_layer] = current_layer
            queue.append(target_layer)
    prefix, cycle = _shortest_lasso(graph, starts, order, max_steps)
    deadlock_path = tuple(state for state, _ in _path_to(deadlock, parents)) if deadlock is not None else ()
    if cycle and (not deadlock_path or len(prefix) + len(cycle) - 2 <= len(deadlock_path) - 1):
        return TemporalResult(
            "disproved", len(visited), prefix, cycle,
            "an execution can repeat without reaching the goal; no fairness assumptions were applied",
        )
    if deadlock_path:
        return TemporalResult("disproved", len(visited), deadlock_path, reason="an execution can stop before reaching the goal")
    if frontier:
        return TemporalResult("unknown", len(visited), reason=f"the step limit of {max_steps} was reached")
    return TemporalResult("holds", len(visited))
