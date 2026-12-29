from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from collections.abc import Mapping
import re

from .lexer import EnglishError


MAX_STATES = 64
MAX_ACTIONS = 64
MAX_TESTS = 64
MAX_OUTCOMES = 64
MAX_DEPTH = 4
MAX_SEARCH_NODES = 10000
CONDITIONAL_ON = "the declared likelihood model"


class InformationError(ValueError):
    pass


def _exact(value, label):
    from ._distributions import EmpiricalChance
    if isinstance(value, EmpiricalChance):
        raise InformationError(f"{label} cannot use an empirical Judge chance as a likelihood or prior.")
    if isinstance(value, bool) or isinstance(value, float):
        raise InformationError(f"{label} must be an exact integer, fraction, or decimal string.")
    try:
        return Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError):
        raise InformationError(f"{label} must be an exact rational number.") from None


def _name_map(value, label, minimum=1, maximum=MAX_STATES):
    if not isinstance(value, Mapping):
        raise InformationError(f"{label} must be a finite named table.")
    pairs = tuple(value.items())
    if not minimum <= len(pairs) <= maximum:
        raise InformationError(f"{label} must contain from {minimum} to {maximum} entries.")
    if any(not isinstance(name, str) or not name for name, _ in pairs):
        raise InformationError(f"Every {label} entry needs a nonempty text name.")
    if len({name for name, _ in pairs}) != len(pairs):
        raise InformationError(f"{label} names must be unique.")
    return pairs


@dataclass(frozen=True)
class DiagnosticTest:
    cost: object
    likelihoods: object


@dataclass(frozen=True)
class ObservationValue:
    observation: str
    probability: Fraction
    best_action: str
    expected_utility: Fraction


@dataclass(frozen=True)
class TestValue:
    name: str
    cost: Fraction
    expected_value: Fraction
    net_value: Fraction
    decision_invariant: bool
    observations: tuple[ObservationValue, ...]
    conditional_on: str = CONDITIONAL_ON
    affordable: bool = True


@dataclass(frozen=True)
class PolicyBranch:
    observation: str
    probability: Fraction
    next_step: "PolicyNode"


@dataclass(frozen=True)
class PolicyNode:
    test: str | None
    action: str | None
    expected_utility: Fraction
    branches: tuple[PolicyBranch, ...] = ()


@dataclass(frozen=True)
class InformationPlan:
    baseline_action: str
    baseline_utility: Fraction
    best_test: TestValue | None
    tests: tuple[TestValue, ...]
    stop_reason: str
    conditional_on: str = CONDITIONAL_ON
    complete: bool = True
    nodes_expanded: int = 0
    depth: int = 1
    best_policy: PolicyNode | None = None
    expected_net_value: Fraction = Fraction(0)


def assess_information(priors, utilities, tests, allowance=None, *, depth=1,
                       conditional_independence=False, max_nodes=MAX_SEARCH_NODES):
    hypotheses = _name_map(priors, "hypotheses")
    actions = _name_map(utilities, "actions", maximum=MAX_ACTIONS)
    test_rows = _name_map(tests, "investigations", minimum=0, maximum=MAX_TESTS)
    hyp_names = tuple(name for name, _ in hypotheses)
    prior = {name: _exact(prob, f"Prior for {name!r}") for name, prob in hypotheses}
    if any(prob < 0 for prob in prior.values()) or sum(prior.values(), Fraction(0)) != 1:
        raise InformationError("Hypothesis priors must be nonnegative and sum exactly to 1.")
    utility = {}
    for action, table in actions:
        rows = _name_map(table, f"utilities for action {action!r}", maximum=MAX_STATES)
        if {name for name, _ in rows} != set(hyp_names):
            raise InformationError(f"Action {action!r} needs one utility for every hypothesis and no others.")
        utility[action] = {name: _exact(value, f"Utility for action {action!r} under {name!r}")
                           for name, value in rows}
    allowance_value = None if allowance is None else _exact(allowance, "Information allowance")
    if allowance_value is not None and allowance_value < 0:
        raise InformationError("Information allowance cannot be negative.")
    if isinstance(depth, bool) or not isinstance(depth, int) or not 1 <= depth <= MAX_DEPTH:
        raise InformationError(f"Search depth must be an integer from 1 to {MAX_DEPTH}.")
    if depth > 1 and conditional_independence is not True:
        raise InformationError("Depth greater than 1 requires an explicit conditional independence assumption.")
    if isinstance(max_nodes, bool) or not isinstance(max_nodes, int) or not 1 <= max_nodes <= 1000000:
        raise InformationError("Search node budget must be an integer from 1 to 1000000.")

    def best_action(distribution):
        winner, value = None, None
        for action, _ in actions:
            current = sum((distribution[h] * utility[action][h] for h in hyp_names), Fraction(0))
            if value is None or current > value:
                winner, value = action, current
        return winner, value

    baseline_action, baseline_value = best_action(prior)
    assessed = []
    parsed_likelihoods = {}
    parsed_costs = {}
    for test_name, specification in test_rows:
        if not isinstance(specification, DiagnosticTest):
            raise InformationError(f"Investigation {test_name!r} needs a DiagnosticTest.")
        cost = _exact(specification.cost, f"Cost for investigation {test_name!r}")
        if cost < 0:
            raise InformationError(f"Cost for investigation {test_name!r} cannot be negative.")
        outcomes = _name_map(specification.likelihoods, f"observations for investigation {test_name!r}", maximum=MAX_OUTCOMES)
        likelihood = {}
        for outcome, table in outcomes:
            rows = _name_map(table, f"likelihoods for observation {outcome!r}", maximum=MAX_STATES)
            if {name for name, _ in rows} != set(hyp_names):
                raise InformationError(f"Observation {outcome!r} needs one likelihood for every hypothesis and no others.")
            likelihood[outcome] = {hyp: _exact(value, f"Likelihood of {outcome!r} under {hyp!r}")
                                   for hyp, value in rows}
            if any(value < 0 or value > 1 for value in likelihood[outcome].values()):
                raise InformationError(f"Likelihoods for observation {outcome!r} must be between 0 and 1.")
        for hyp in hyp_names:
            total = sum((likelihood[outcome][hyp] for outcome, _ in outcomes), Fraction(0))
            if total != 1:
                raise InformationError(f"Likelihoods for investigation {test_name!r} under {hyp!r} must sum exactly to 1.")
        parsed_likelihoods[test_name] = likelihood
        parsed_costs[test_name] = cost
        observation_values = []
        actions_seen = []
        gross = Fraction(0)
        for outcome, _ in outcomes:
            mass = sum((prior[hyp] * likelihood[outcome][hyp] for hyp in hyp_names), Fraction(0))
            if mass == 0:
                continue
            posterior = {hyp: prior[hyp] * likelihood[outcome][hyp] / mass for hyp in hyp_names}
            chosen, after_value = best_action(posterior)
            actions_seen.append(chosen)
            gross += mass * after_value
            observation_values.append(ObservationValue(outcome, mass, chosen, after_value))
        invariant = all(action == baseline_action for action in actions_seen)
        value = Fraction(0) if invariant else gross - baseline_value
        if value < 0:
            raise InformationError("The exact expected value of information cannot be negative.")
        affordable = allowance_value is None or cost <= allowance_value
        assessed.append(TestValue(test_name, cost, value, value - cost, invariant,
                                 tuple(observation_values), affordable=affordable))

    def search(distribution, remaining_tests, remaining_depth, remaining_allowance):
        nonlocal expanded
        key = (tuple(distribution[hyp] for hyp in hyp_names), remaining_tests,
               remaining_depth, remaining_allowance)
        if key in memo:
            return memo[key]
        if expanded >= max_nodes:
            raise _SearchLimit
        expanded += 1
        action, stop_value = best_action(distribution)
        best = PolicyNode(None, action, stop_value)
        if remaining_depth == 0:
            memo[key] = best
            return best
        for test_index in remaining_tests:
            test_name = test_rows[test_index][0]
            cost = parsed_costs[test_name]
            if remaining_allowance is not None and cost > remaining_allowance:
                continue
            future_allowance = (None if remaining_allowance is None
                                else remaining_allowance - cost)
            branches = []
            expected = Fraction(0)
            likelihood = parsed_likelihoods[test_name]
            outcomes = tuple(likelihood)
            for outcome in outcomes:
                mass = sum((distribution[hyp] * likelihood[outcome][hyp]
                            for hyp in hyp_names), Fraction(0))
                if mass == 0:
                    continue
                posterior = {hyp: distribution[hyp] * likelihood[outcome][hyp] / mass
                             for hyp in hyp_names}
                next_tests = tuple(index for index in remaining_tests if index != test_index)
                child = search(posterior, next_tests, remaining_depth - 1, future_allowance)
                branches.append(PolicyBranch(outcome, mass, child))
                expected += mass * child.expected_utility
            candidate = PolicyNode(test_name, None, expected - cost, tuple(branches))
            if candidate.expected_utility > best.expected_utility:
                best = candidate
        memo[key] = best
        return best

    memo = {}
    expanded = 0
    try:
        root = search(prior, tuple(range(len(test_rows))), depth, allowance_value)
    except _SearchLimit:
        return InformationPlan(baseline_action, baseline_value, None, tuple(assessed),
                               "search node budget exhausted; no recommendation is certified",
                               complete=False, nodes_expanded=expanded, depth=depth)
    selected = None
    if root.test is not None:
        selected = next(result for result in assessed if result.name == root.test)
    net_value = root.expected_utility - baseline_value
    if selected is not None:
        reason = "a bounded adaptive investigation policy has positive expected value after cost"
    elif not assessed:
        reason = "there are no investigations to consider"
    elif allowance_value is not None and all(result.cost > allowance_value for result in assessed):
        reason = "no investigation fits the declared allowance"
    elif all(result.decision_invariant for result in assessed) and depth == 1:
        reason = "every investigation is decision-invariant and can be skipped"
    else:
        reason = "no bounded investigation policy has positive expected value after cost"
    conditional_on = (CONDITIONAL_ON if depth == 1 else
                      "the declared likelihood model and conditional independence across investigations")
    return InformationPlan(baseline_action, baseline_value, selected, tuple(assessed), reason,
                           conditional_on=conditional_on, complete=True, nodes_expanded=expanded,
                           depth=depth, best_policy=root if root.test is not None else None,
                           expected_net_value=net_value)


class _SearchLimit(Exception):
    pass


def reserve_information_cost(world, cost, line=None):
    from ._allowance import record_charge, reserve_cost
    cost = _exact(cost, "Investigation cost")
    if cost < 0:
        raise InformationError("Investigation cost cannot be negative.")
    try:
        for key in reserve_cost(world, cost, line=line, require_active=True,
                                message=lambda _cost, _left: "The investigation exceeds the remaining allowance.",
                                missing_message="Carrying out an investigation needs an active allowance."):
            record_charge(world, "allowance", key, cost, True)
    except ValueError as error:
        raise InformationError(str(error)) from None
    return cost


_PLAN_HEADER = re.compile(
    r"^Plan investigations, giving the ([\w ]+?) \(text, if any\) and the ([\w ]+?) \(money\):$", re.I
)
_MONEY = r"\$(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?"
_PRIOR = re.compile(r'^The prior for "([^"\n]+)" is ([0-9]+(?:\.[0-9]+)?)%\.$', re.I)
_UTILITY = re.compile(r'^"([^"\n]+)" earns (-?' + _MONEY + r') under "([^"\n]+)"\.$', re.I)
_COST = re.compile(r'^"([^"\n]+)" costs (' + _MONEY + r')\.$', re.I)
_LIKELIHOOD = re.compile(r'^"([^"\n]+)" has a ([0-9]+(?:\.[0-9]+)?)% chance under "([^"\n]+)" when "([^"\n]+)"\.$', re.I)
_DEPTH = re.compile(r"^Consider up to ([0-9]+) questions?\.$", re.I)
_NODES = re.compile(r"^Search at most ([0-9]+) states?\.$", re.I)
_INDEPENDENCE = "assume results are conditionally independent given the cause."


def plan_ahead(s):
    return _PLAN_HEADER.fullmatch(s.line.text.strip()) is not None


def bind_result_outputs(c, s, line, outputs):
    from .compiler import Binding
    from .lexer import tokenize

    bindings = []
    for name, type_, start, end in outputs:
        tokens = tokenize(line.text, line, start, end)
        c.check_new_name(s, tokens, "a variable name")
        c.name_is_new(s, name, tokens[0], local=c.scope is not c.globals,
                      hint="Choose a new result name.")
        c.not_an_adjective(s, tokens, "the name of a variable")
        binding = Binding(name, type_, let=True)
        if c.scope is c.globals:
            binding.unit = c.unit
            binding.slot = c.slot(name, c.unit)
        c.kind_named(s, name, type_, (start, end), "variable")
        c.scope.names[binding.slot] = binding
        c.made(name, "a variable", line)
        c.declare("variable", name, line, (start, end - start), lambda b=binding: b.reads > 0, type_=type_)
        bindings.append(binding)
    return tuple(bindings)


def plan(c, s):
    from ._horizon import _found_later
    from .prover import SSeq
    line = s.line
    match = _PLAN_HEADER.fullmatch(line.text.strip())
    if match is None:
        s.fail('Write: Plan investigations, giving the <question> (text, if any) and the <gain> (money):',
               s.peek(), teach="sentence_form")
    names = (" ".join(match[1].casefold().split()), " ".join(match[2].casefold().split()))
    if names[0] == names[1]:
        s.fail("Give the question and gain different variable names.", s.peek(), teach="taken")
    c.needs_block(s, True)
    while not s.at_end():
        s.next()
    c.end(s)
    priors = {}
    utilities = {}
    test_costs = {}
    likelihood_rows = {}
    depth = 1
    max_nodes = MAX_SEARCH_NODES
    independence = False
    depth_seen = False
    nodes_seen = False
    for child in line.children:
        if child.children:
            raise EnglishError("Investigation clauses cannot contain nested steps.", child, teach="sentence_form")
        raw = child.text.strip()
        prior = _PRIOR.fullmatch(raw)
        utility = _UTILITY.fullmatch(raw)
        cost = _COST.fullmatch(raw)
        likelihood = _LIKELIHOOD.fullmatch(raw)
        depth_row = _DEPTH.fullmatch(raw)
        nodes_row = _NODES.fullmatch(raw)
        if raw.casefold() == _INDEPENDENCE:
            if independence:
                raise EnglishError("State the conditional independence assumption only once.", child, teach="taken")
            independence = True
        elif prior:
            name = prior[1]
            if name in priors:
                raise EnglishError(f'The prior for "{name}" is stated more than once.', child, teach="taken")
            priors[name] = Fraction(prior[2]) / 100
        elif utility:
            action, amount, hypothesis = utility.groups()
            table = utilities.setdefault(action, {})
            if hypothesis in table:
                raise EnglishError(f'"{action}" repeats its utility under "{hypothesis}".', child, teach="taken")
            value = _money_fraction(amount)
            if (value * 100).denominator != 1:
                raise EnglishError("Action utilities in money must use whole cents.", child, teach="fit")
            table[hypothesis] = value
        elif cost:
            name, amount = cost.groups()
            if name in test_costs:
                raise EnglishError(f'The cost for "{name}" is stated more than once.', child, teach="taken")
            value = _money_fraction(amount)
            if (value * 100).denominator != 1:
                raise EnglishError("Question costs in money must use whole cents.", child, teach="fit")
            test_costs[name] = value
        elif likelihood:
            observation, probability, hypothesis, test_name = likelihood.groups()
            table = likelihood_rows.setdefault(test_name, {}).setdefault(observation, {})
            if hypothesis in table:
                raise EnglishError(f'"{observation}" repeats its likelihood under "{hypothesis}" for "{test_name}".', child, teach="taken")
            table[hypothesis] = Fraction(probability) / 100
        elif depth_row:
            if depth_seen:
                raise EnglishError("State the search depth only once.", child, teach="taken")
            depth_seen = True
            depth = int(depth_row[1])
        elif nodes_row:
            if nodes_seen:
                raise EnglishError("State the search node limit only once.", child, teach="taken")
            nodes_seen = True
            max_nodes = int(nodes_row[1])
        else:
            raise EnglishError('Use prior, utility, cost, likelihood, independence, depth, or search-limit clauses.',
                               child, teach="sentence_form")
    if not priors:
        raise EnglishError("An investigation plan needs at least one prior cause.", line, teach="fit")
    if len(priors) > MAX_STATES:
        raise EnglishError(f"An investigation plan supports at most {MAX_STATES} causes.", line, teach="fit")
    if not utilities:
        raise EnglishError("An investigation plan needs at least one action and utility table.", line, teach="fit")
    if len(utilities) > MAX_ACTIONS:
        raise EnglishError(f"An investigation plan supports at most {MAX_ACTIONS} actions.", line, teach="fit")
    if not test_costs:
        raise EnglishError("An investigation plan needs at least one named question and cost.", line, teach="fit")
    if len(test_costs) > MAX_TESTS:
        raise EnglishError(f"An investigation plan supports at most {MAX_TESTS} questions.", line, teach="fit")
    if set(likelihood_rows) != set(test_costs):
        raise EnglishError("Every question needs likelihoods, and every likelihood must name a declared question.",
                           line, teach="fit")
    hypothesis_names = set(priors)
    if sum(priors.values(), Fraction(0)) != 1:
        raise EnglishError("The declared cause priors must add to exactly 100%.", line, teach="fit")
    tests = {}
    for test_name, cost in test_costs.items():
        outcomes = likelihood_rows[test_name]
        if not outcomes:
            raise EnglishError(f'Question "{test_name}" needs at least one possible answer.', line, teach="fit")
        if not 1 <= len(outcomes) <= MAX_OUTCOMES:
            raise EnglishError(f'Question "{test_name}" needs at most {MAX_OUTCOMES} possible answers.', line, teach="fit")
        if any(set(table) != hypothesis_names for table in outcomes.values()):
            raise EnglishError(f'Each answer for "{test_name}" needs a likelihood under every declared cause.',
                               line, teach="fit")
        for hypothesis in hypothesis_names:
            probabilities = tuple(table[hypothesis] for table in outcomes.values())
            if any(not 0 <= probability <= 1 for probability in probabilities):
                raise EnglishError(f'Likelihoods for "{test_name}" must stay between 0% and 100%.',
                                   line, teach="fit")
            if sum(probabilities, Fraction(0)) != 1:
                raise EnglishError(f'Likelihoods for "{test_name}" under each cause must add to exactly 100%.',
                                   line, teach="fit")
        tests[test_name] = DiagnosticTest(cost, outcomes)
    if any(set(table) != hypothesis_names for table in utilities.values()):
        raise EnglishError("Every action needs a utility under every declared cause.", line, teach="fit")
    if depth > 1 and not independence:
        raise EnglishError("Search beyond one question needs the explicit conditional independence assumption.",
                           line, teach="evidence")
    if not nodes_seen:
        raise EnglishError("State the finite search limit with: Search at most <number> states.", line, teach="fit")
    if not 1 <= max_nodes <= 1000000:
        raise EnglishError("The search state limit must be from 1 to 1,000,000.", line, teach="fit")

    leading = len(line.text) - len(line.text.lstrip())
    output_bindings = bind_result_outputs(
        c, s, line,
        tuple((name, type_, leading + match.start(index + 1), leading + match.end(index + 1))
              for index, (name, type_) in enumerate(((names[0], "text?"), (names[1], "money"))))
    )

    def allowance_left(world):
        if not world.allowance_stack:
            return None
        caps = {}
        for frame in world.allowance_stack:
            caps[frame.key] = min(caps.get(frame.key, frame.limit), frame.limit)
        return min((max(Fraction(0), limit - world.external_spend.get(key, Fraction(0)))
                    for key, limit in caps.items()), default=None)

    def step(env):
        allowance = allowance_left(env.world)
        plan_value = assess_information(priors, utilities, tests, allowance=allowance, depth=depth,
                                        conditional_independence=independence, max_nodes=max_nodes)
        if not plan_value.complete:
            raise EnglishError("The investigation search reached its state limit; no result was stored.", line,
                               stage="run", recoverable=True, problem="bounded search", teach="search_limit")
        gain = plan_value.expected_net_value
        if (gain * 100).denominator != 1:
            raise EnglishError("The expected gain includes a fraction of a cent. Use a model whose expected money is cent-exact.",
                               line, stage="run", recoverable=True, problem="inexact money", teach="fit")
        question = plan_value.best_test.name if plan_value.best_test is not None else None
        env.vars[output_bindings[0].slot] = question
        env.vars[output_bindings[1].slot] = gain

    step.sym = SSeq(_found_later(output_bindings, line))
    return step


def _money_fraction(value):
    negative = value.startswith("-")
    raw = value[1:] if negative else value
    cents = raw[1:].replace(",", "")
    amount = Fraction(cents)
    return -amount if negative else amount
