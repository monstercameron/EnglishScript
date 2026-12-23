from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from types import MappingProxyType

from .._real import RealValue, as_real
from ..lexer import EnglishError
from . import calculus

NAME = "dynamics"
MAX_DURATION_SECONDS = Fraction(86400)
MAX_ODE_STEPS = 100000
COMPILED_ODE_STEPS = 50000
MAX_CROSSING_REFINEMENTS = 64
MAX_CROSSING_SUBDIVISIONS = 256
MAX_CROSSING_DEPTH = 28
MIN_CROSSING_INTERVAL = 1e-12
TIME = calculus.QuantityType((("time", 1),))
LENGTH = calculus.QuantityType((("length", 1),))
SPEED = calculus.QuantityType((("length", 1), ("time", -1)))

SOURCE = """
A metre is a unit of length.
A speed is length per time.
An acceleration is speed per time.
To work out the resulting position (length) from a starting position (length) with a velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
To work out the resulting velocity (speed) from a starting velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
To work out the boundary crossing (yes or no) of a boundary (length) from a starting position (length) with a velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
To work out the simulated boundary crossing (yes or no) of a boundary (length) from a starting position (length) with a velocity (speed) under an acceleration expression (text) over a duration (time) at a step (time) is done by the library.
"""


@dataclass(frozen=True, slots=True)
class CrossingEstimate:
    state: str
    boundary: RealValue
    before: RealValue
    after: RealValue
    estimated_time: RealValue


@dataclass(frozen=True, slots=True)
class CrossingUncertainty:
    state: str
    boundary: RealValue
    before: RealValue
    after: RealValue
    reason: str


@dataclass(frozen=True, slots=True)
class ODESolution:
    times: tuple[RealValue, ...]
    states: tuple[object, ...]
    crossings: tuple[CrossingEstimate, ...]
    method: str
    unresolved_crossings: tuple[CrossingUncertainty, ...] = ()


def _duration(value):
    duration = _fraction(value)
    if duration < 0:
        raise EnglishError("A dynamics duration cannot be negative.", stage="run")
    if duration > MAX_DURATION_SECONDS:
        raise EnglishError("One dynamics calculation cannot exceed 24 hours.", stage="run")
    return duration


def _fraction(value):
    if isinstance(value, RealValue):
        value = value.value
    try:
        return Fraction(repr(value)) if isinstance(value, float) else Fraction(value)
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        raise EnglishError("A dynamics duration and step must be finite numbers.", stage="run") from None


def value_resulting_position(world, starting_position, velocity, acceleration, duration):
    time = _duration(duration)
    return Fraction(starting_position) + Fraction(velocity) * time + Fraction(acceleration) * time * time / 2


def value_resulting_velocity(world, starting_velocity, acceleration, duration):
    time = _duration(duration)
    return Fraction(starting_velocity) + Fraction(acceleration) * time


def value_boundary_crossing(world, boundary, starting_position, velocity, acceleration, duration):
    time = _duration(duration)
    offset = Fraction(starting_position) - Fraction(boundary)
    velocity = Fraction(velocity)
    acceleration = Fraction(acceleration)

    def signed_distance(at):
        return offset + velocity * at + acceleration * at * at / 2

    points = [Fraction(0), time]
    if acceleration:
        turning = -velocity / acceleration
        if 0 < turning < time:
            points.insert(1, turning)
    values = [signed_distance(point) for point in points]
    return any(value == 0 for value in values) or any(
        left < 0 < right or right < 0 < left for left, right in zip(values, values[1:])
    )


def value_simulated_boundary_crossing(world, boundary, starting_position, velocity,
                                      acceleration_expression, duration, step):
    try:
        solution = solve_ode(
            {"position": "velocity", "velocity": acceleration_expression},
            {"position": starting_position, "velocity": velocity},
            {"position": LENGTH, "velocity": SPEED},
            duration, step,
            time_dimension=TIME,
            time_variable="t",
            crossings={"position": boundary},
            parameters={"duration": duration, "metre": 1, "second": 1},
            parameter_dimensions={"duration": TIME, "metre": LENGTH, "second": TIME},
        )
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True) from None
    if solution.crossings:
        return True
    if solution.unresolved_crossings:
        first = solution.unresolved_crossings[0]
        raise EnglishError(
            f'A boundary crossing of "{first.state}" at {first.boundary.value} could not be ruled out '
            f'between {first.before.value} and {first.after.value}; use a smaller step.',
            stage="run", recoverable=True,
        )
    return False


def solve_ode(equations, initial, state_dimensions, duration, step, *, time_dimension=TIME,
              time_variable="t", crossings=(), method="RK4", parameters=None,
              parameter_dimensions=None, backend="auto"):
    if backend not in {"auto", "python", "xdsl"}:
        raise ValueError("backend must be 'auto', 'python' or 'xdsl'")
    if method != "RK4":
        raise ValueError('The dynamics library currently supports only "RK4".')
    if not isinstance(equations, dict) or not equations:
        raise ValueError("An ODE needs at least one state equation.")
    names = tuple(name.casefold() for name in equations)
    if any(not name.isidentifier() for name in names) or len(set(names)) != len(names):
        raise ValueError("ODE state names must be distinct identifiers.")
    normalized_equations = {name.casefold(): source for name, source in equations.items()}
    normalized_initial = _normalize_mapping(initial, "initial state")
    normalized_dimensions = _normalize_mapping(state_dimensions, "state dimensions")
    if set(names) != set(normalized_initial) or set(names) != set(normalized_dimensions):
        raise ValueError("Equations, initial values and state dimensions must name the same states.")
    time_variable = time_variable.casefold()
    if not time_variable.isidentifier() or time_variable in names:
        raise ValueError("The time variable must be an identifier distinct from every state.")
    normalized_parameters = _normalize_mapping(parameters or {}, "parameters")
    normalized_parameter_dimensions = _normalize_mapping(parameter_dimensions or {}, "parameter dimensions")
    if set(normalized_parameters) != set(normalized_parameter_dimensions):
        raise ValueError("Parameters and parameter dimensions must name the same values.")
    if set(normalized_parameters) & (set(names) | {time_variable}):
        raise ValueError("ODE parameters must have names distinct from states and time.")
    time_type = _as_quantity(time_dimension)
    dimensions = {name: _as_quantity(value) for name, value in normalized_dimensions.items()}
    variables = dict(dimensions)
    variables.update({name: _as_quantity(value) for name, value in normalized_parameter_dimensions.items()})
    variables[time_variable] = time_type
    parsed = {}
    for name, source in normalized_equations.items():
        if not isinstance(source, str):
            raise ValueError(f'The equation for "{name}" must be expression text.')
        expression = calculus.parse_expression(source, variables)
        unknown = _expression_variables(expression.expression) - set(variables)
        if unknown:
            raise ValueError(f'The equation for "{name}" uses undeclared variable "{min(unknown)}".')
        expected = dimensions[name].divided_by(time_type)
        if expression.quantity_type != expected:
            raise ValueError(f'The derivative of "{name}" needs dimensions {expected}, not {expression.quantity_type}.')
        parsed[name] = expression
    second_parsed = _second_derivatives(parsed, names, time_variable)
    span = _duration(duration)
    step_size = _fraction(step)
    if step_size <= 0:
        raise EnglishError("An ODE step must be greater than zero.", stage="run")
    count = math.ceil(span / step_size)
    if count > MAX_ODE_STEPS:
        raise EnglishError(f"An ODE calculation may use at most {MAX_ODE_STEPS} steps.", stage="run")
    boundaries = _normalize_crossings(crossings, set(names))
    state = {name: _finite(value) for name, value in normalized_initial.items()}
    param_floats = {name: _finite(value) for name, value in normalized_parameters.items()}
    times = [RealValue(0)]
    states = [_frozen_state(state)]
    estimates = []
    unresolved = []
    for name, boundary in boundaries:
        if state[name] == boundary:
            estimates.append(CrossingEstimate(name, as_real(boundary), RealValue(0), RealValue(0), RealValue(0)))
    if span == 0:
        return ODESolution(tuple(times), tuple(states), tuple(estimates), method, ())

    groups = _independent_groups(parsed, second_parsed, names, variables, normalized_parameters, time_variable)
    group_of = {name: group for group in groups for name in group.names}
    time = 0.0
    end = float(span)
    nominal = float(step_size)
    compiled = _compiled_history(backend, parsed, state, param_floats, time_variable, count, nominal, end)
    for step_number in range(count):
        h = min(nominal, end - time)
        if h <= 0 or time + h == time:
            raise EnglishError("The ODE step is too small to advance finite time.", stage="run")
        try:
            if compiled is not None:
                next_state = dict(zip(names, compiled[step_number][1:]))
            else:
                moved = {}
                for group in groups:
                    moved.update(_rk4_step(group.rate, {name: state[name] for name in group.names}, time, h, group.names))
                next_state = {name: moved[name] for name in names}
        except EnglishError:
            raise
        except (ArithmeticError, OverflowError, TypeError, ValueError) as error:
            raise EnglishError(f"The ODE could not be evaluated: {error}", stage="run", recoverable=True) from None
        previous_time = time
        time = end if h == end - time else time + h
        for name, boundary in boundaries:
            group = group_of[name]
            before = {item: state[item] for item in group.names}
            if name in _resting(group.rate(previous_time, before), group.depends_on):
                continue
            found, uncertain = _detect_step_crossings(
                group.rate, group.parsed, group.second_parsed, before,
                {item: next_state[item] for item in group.names}, previous_time, time,
                group.names, name, boundary, param_floats, time_variable,
            )
            estimates.extend(found)
            unresolved.extend(uncertain)
        state = next_state
        times.append(RealValue(time))
        states.append(_frozen_state(state))
    return ODESolution(tuple(times), tuple(states), tuple(estimates), method, tuple(unresolved))


@dataclass(frozen=True)
class _Group:
    """States whose equations depend on each other and on no other state."""
    names: tuple[str, ...]
    parsed: dict
    second_parsed: dict | None
    depends_on: dict
    rate: object


def _independent_groups(parsed, second_parsed, names, variables, parameters, time_variable):
    used = {name: _expression_variables(node.expression) for name, node in parsed.items()}
    depends_on = {name: used[name] & {*names, time_variable} for name in names}
    members = {name: {name} for name in names}
    for name in names:
        for other in depends_on[name] - {time_variable}:
            if members[other] is not members[name]:
                members[name] |= members[other]
                for item in members[other]:
                    members[item] = members[name]

    def group(of):
        inside = tuple(name for name in names if members[name] is of)
        equations = {name: parsed[name] for name in inside}
        needed = {*inside, time_variable}.union(*(used[name] for name in inside))
        known = {name: value for name, value in variables.items() if name in needed}
        fixed = {name: value for name, value in parameters.items() if name in needed}

        def rate(at, values):
            environment = {**values, **fixed, time_variable: at}
            return {name: _finite(calculus.evaluate_expression(node, environment, known))
                    for name, node in equations.items()}

        second = None if second_parsed is None else {name: second_parsed[name] for name in inside}
        return _Group(inside, equations, second, {name: depends_on[name] for name in inside}, rate)

    return tuple(group(of) for of in {id(item): item for item in members.values()}.values())


def _resting(rates, depends_on):
    """The states that cannot move, because their rates are zero and depend only on each other."""
    resting = {name for name, value in rates.items() if value == 0}
    while moving := {name for name in resting if not depends_on[name] <= resting}:
        resting -= moving
    return resting


def _down(value):
    return math.nextafter(value, -math.inf) if math.isfinite(value) else value


def _up(value):
    return math.nextafter(value, math.inf) if math.isfinite(value) else value


def _iv_valid(interval):
    return (interval is not None and len(interval) == 2
            and math.isfinite(interval[0]) and math.isfinite(interval[1])
            and interval[0] <= interval[1])


def _iv_add(a, b):
    result = (_down(a[0] + b[0]), _up(a[1] + b[1]))
    return result if _iv_valid(result) else None


def _iv_sub(a, b):
    result = (_down(a[0] - b[1]), _up(a[1] - b[0]))
    return result if _iv_valid(result) else None


def _iv_mul(a, b):
    products = (a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1])
    if not all(math.isfinite(item) for item in products):
        return None
    result = (_down(min(products)), _up(max(products)))
    return result if _iv_valid(result) else None


def _iv_div(a, b):
    if b[0] <= 0.0 <= b[1]:
        return None
    inv = (_down(1.0 / b[1]), _up(1.0 / b[0]))
    return _iv_mul(a, inv) if _iv_valid(inv) else None


def _iv_sin(a):
    lo, hi = a
    if hi - lo >= 2.0 * math.pi:
        return (-1.0, 1.0)
    values = [math.sin(lo), math.sin(hi)]
    two_pi = 2.0 * math.pi
    half_pi = math.pi / 2.0
    if math.ceil((lo - half_pi) / two_pi) <= math.floor((hi - half_pi) / two_pi):
        values.append(1.0)
    if math.ceil((lo + half_pi) / two_pi) <= math.floor((hi + half_pi) / two_pi):
        values.append(-1.0)
    return (max(-1.0, _down(min(values))), min(1.0, _up(max(values))))


def _iv_cos(a):
    shifted = _iv_add(a, (math.pi / 2.0, math.pi / 2.0))
    return _iv_sin(shifted) if shifted is not None else (-1.0, 1.0)


def _iv_pow(a, b, right_node):
    exponent = calculus._constant(right_node)
    if exponent is not None and exponent.denominator == 1:
        power = exponent.numerator
        if power == 0:
            return (1.0, 1.0)
        if power < 0:
            positive = _iv_pow(a, None, calculus.Expr("constant", Fraction(-power)))
            return None if positive is None else _iv_div((1.0, 1.0), positive)
        try:
            if power % 2 == 1:
                result = (_down(a[0] ** power), _up(a[1] ** power))
            elif a[0] <= 0.0 <= a[1]:
                bound = max(abs(a[0]), abs(a[1])) ** power
                result = (0.0, _up(bound))
            else:
                p0, p1 = a[0] ** power, a[1] ** power
                result = (_down(min(p0, p1)), _up(max(p0, p1)))
        except (OverflowError, ArithmeticError):
            return None
        return result if _iv_valid(result) else None
    if b is None or a[0] <= 0.0:
        return None
    try:
        log_a = (_down(math.log(a[0])), _up(math.log(a[1])))
        prod = _iv_mul(b, log_a)
        if prod is None:
            return None
        result = (_down(math.exp(prod[0])), _up(math.exp(prod[1])))
        return result if _iv_valid(result) else None
    except (OverflowError, ValueError):
        return None


def _interval_eval(node, env):
    if node.op == "constant":
        value = float(node.value)
        if not math.isfinite(value):
            return None
        if Fraction(value) == node.value:
            return (value, value)
        return (_down(value), _up(value))
    if node.op == "variable":
        return env.get(node.value)
    if node.op == "neg":
        inner = _interval_eval(node.left, env)
        return None if inner is None else (-inner[1], -inner[0])
    if node.op in {"+", "-", "*", "/", "^"}:
        left = _interval_eval(node.left, env)
        if left is None:
            return None
        if node.op == "^":
            right = _interval_eval(node.right, env)
            return _iv_pow(left, right, node.right)
        right = _interval_eval(node.right, env)
        if right is None:
            return None
        if node.op == "+":
            return _iv_add(left, right)
        if node.op == "-":
            return _iv_sub(left, right)
        if node.op == "*":
            return _iv_mul(left, right)
        return _iv_div(left, right)
    if node.op == "call":
        arg = _interval_eval(node.args[0], env)
        if arg is None:
            return None
        try:
            if node.value == "sin":
                return _iv_sin(arg)
            if node.value == "cos":
                return _iv_cos(arg)
            if node.value == "exp":
                result = (_down(math.exp(arg[0])), _up(math.exp(arg[1])))
                return result if _iv_valid(result) else None
            if node.value == "log":
                if arg[0] <= 0.0:
                    return None
                result = (_down(math.log(arg[0])), _up(math.log(arg[1])))
                return result if _iv_valid(result) else None
            if node.value == "sqrt":
                if arg[0] < 0.0:
                    return None
                result = (0.0 if arg[0] == 0.0 else _down(math.sqrt(arg[0])), _up(math.sqrt(arg[1])))
                return result if _iv_valid(result) else None
        except (OverflowError, ValueError):
            return None
    return None


def _interval_rates(parsed, box, t_lo, t_hi, param_floats, time_variable):
    env = {name: (val, val) for name, val in param_floats.items()}
    env.update(box)
    env[time_variable] = (t_lo, t_hi)
    rates = {}
    for name, typed in parsed.items():
        rate_iv = _interval_eval(typed.expression, env)
        if rate_iv is None:
            return None
        rates[name] = rate_iv
    return rates


def _compiled_history(backend, parsed, state, parameters, time_variable, count, nominal, end):
    """The same steps worked out by a compiled kernel, or None to work them out here."""
    if backend == "python" or (backend == "auto" and count < COMPILED_ODE_STEPS):
        return None
    from ..native import mlir_kernels
    if backend == "auto" and not mlir_kernels.compiler_available():
        return None
    from ..native.ode_kernels import rk4_history
    equations = {name: node.expression for name, node in parsed.items()}
    return rk4_history(equations, state, parameters, time_variable, count, nominal, end)


def _second_derivatives(parsed, names, time_variable):
    """Build symbolic second time derivatives y'' = df/dt + sum_j (df/dy_j) * f_j when within bounds."""
    result = {}
    for name in names:
        node = parsed[name].expression
        try:
            total = calculus._differentiate(node, time_variable)
            for other in names:
                partial = calculus._differentiate(node, other)
                if not calculus._is_const(partial, 0):
                    total = calculus._add(total, calculus._mul(partial, parsed[other].expression))
            calculus._check_expression_bounds(total)
            result[name] = calculus.TypedExpression(total, calculus.DIMENSIONLESS, "")
        except ValueError:
            return None
    return result


def _iv_intersect(a, b):
    if a is None or b is None:
        return None
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    if lo > hi:
        return None
    return (lo, hi)


def _quad_range(slope_iv, accel_iv, dt):
    """Bounds of p*s + 0.5*q*s^2 for p in slope_iv, q in accel_iv, s in [0, dt]."""
    p_lo, p_hi = slope_iv
    q_lo, q_hi = accel_iv
    hi_candidates = [0.0, _up(p_hi * dt + 0.5 * q_hi * dt * dt)]
    if q_hi < 0.0 and p_hi > 0.0:
        s_star = -p_hi / q_hi
        if 0.0 < s_star < dt:
            hi_candidates.append(_up(0.5 * p_hi * s_star))
    lo_candidates = [0.0, _down(p_lo * dt + 0.5 * q_lo * dt * dt)]
    if q_lo > 0.0 and p_lo < 0.0:
        s_star = -p_lo / q_lo
        if 0.0 < s_star < dt:
            lo_candidates.append(_down(0.5 * p_lo * s_star))
    result = (min(lo_candidates), max(hi_candidates))
    return result if _iv_valid(result) else None


def _coalesce_uncertainties(items):
    if len(items) <= 1:
        return tuple(items)
    merged = [items[0]]
    for item in items[1:]:
        prev = merged[-1]
        if (prev.state == item.state and prev.boundary.value == item.boundary.value
                and prev.reason == item.reason and prev.after.value >= item.before.value):
            merged[-1] = CrossingUncertainty(
                prev.state, prev.boundary, prev.before,
                RealValue(max(prev.after.value, item.after.value)), prev.reason,
            )
        else:
            merged.append(item)
    return tuple(merged)


def _picard_enclosure(parsed, second_parsed, box_a, state_b, t_a, t_b, names, param_floats, time_variable):
    """Bound the states, rates and accelerations on [t_a, t_b] for every path that starts inside box_a."""
    dt = t_b - t_a
    if dt <= 0:
        return None
    dt_iv = (0.0, _up(dt))
    dt_pt = (_down(dt), _up(dt))
    half_dt2 = _up(0.5 * dt * dt)
    half_dt2_iv = (0.0, half_dt2)
    half_dt2_pt = (_down(0.5 * dt * dt), half_dt2)
    initial_rates = _interval_rates(parsed, box_a, t_a, t_b, param_floats, time_variable)
    box = {}
    for name in names:
        lo = min(box_a[name][0], state_b[name])
        hi = max(box_a[name][1], state_b[name])
        slope_mag = 0.0 if initial_rates is None else max(abs(initial_rates[name][0]), abs(initial_rates[name][1]))
        pad = max(hi - lo, dt * slope_mag, 1e-6) * 2.0
        box[name] = (_down(lo - pad), _up(hi + pad))
    for _ in range(6):
        rates = _interval_rates(parsed, box, t_a, t_b, param_floats, time_variable)
        if rates is None:
            return None
        enclosure = {}
        contained = True
        for name in names:
            delta = _iv_mul(dt_iv, rates[name])
            if delta is None:
                return None
            bound = _iv_add(box_a[name], delta)
            if bound is None:
                return None
            enclosure[name] = bound
            if bound[0] < box[name][0] or bound[1] > box[name][1]:
                contained = False
        if contained:
            tight_rates = _interval_rates(parsed, enclosure, t_a, t_b, param_floats, time_variable)
            if tight_rates is not None:
                tight_enclosure = {}
                ok = True
                for name in names:
                    delta = _iv_mul(dt_iv, tight_rates[name])
                    bound = None if delta is None else _iv_add(box_a[name], delta)
                    merged = _iv_intersect(enclosure[name], bound)
                    if merged is None:
                        ok = False
                        break
                    tight_enclosure[name] = merged
                if ok:
                    enclosure, rates = tight_enclosure, tight_rates
            box_end = {}
            for name in names:
                delta_end = _iv_mul(dt_pt, rates[name])
                end_bound = None if delta_end is None else _iv_add(box_a[name], delta_end)
                merged_end = _iv_intersect(enclosure[name], end_bound)
                box_end[name] = merged_end if merged_end is not None else enclosure[name]
            accelerations = None
            if second_parsed is not None:
                rates_a = _interval_rates(parsed, box_a, t_a, t_a, param_floats, time_variable)
                rates2 = _interval_rates(second_parsed, enclosure, t_a, t_b, param_floats, time_variable)
                accelerations = rates2
                if rates_a is not None and rates2 is not None:
                    for name in names:
                        lin_end = _iv_mul(dt_pt, rates_a[name])
                        quad_end = _iv_mul(half_dt2_pt, rates2[name])
                        if lin_end is not None and quad_end is not None:
                            t2_end = _iv_add(_iv_add(box_a[name], lin_end), quad_end)
                            merged = _iv_intersect(box_end[name], t2_end)
                            if merged is not None:
                                box_end[name] = merged
                        quad_delta = _quad_range(rates_a[name], rates2[name], dt)
                        if quad_delta is not None:
                            t2_all = _iv_add(box_a[name], quad_delta)
                            merged_all = _iv_intersect(enclosure[name], t2_all)
                            if merged_all is not None:
                                enclosure[name] = merged_all
                        dr = _iv_mul(dt_iv, rates2[name])
                        if dr is not None:
                            r_t2 = _iv_add(rates_a[name], dr)
                            merged_r = _iv_intersect(rates[name], r_t2)
                            if merged_r is not None:
                                rates[name] = merged_r
            return enclosure, rates, box_end, accelerations
        next_box = {}
        for name in names:
            lo = min(box[name][0], enclosure[name][0])
            hi = max(box[name][1], enclosure[name][1])
            margin = max(hi - lo, 1e-6) * 1.5
            next_box[name] = (_down(lo - margin), _up(hi + margin))
        box = next_box
    return None


def _detect_step_crossings(rate, parsed, second_parsed, state_a, state_b, t_a, t_b, names, name, boundary,
                           param_floats, time_variable):
    budget = [MAX_CROSSING_SUBDIVISIONS]
    box_a = {item: (state_a[item], state_a[item]) for item in names}
    found, uncertain, _ = _search_crossings(
        rate, parsed, second_parsed, state_a, state_b, box_a, t_a, t_b,
        names, name, boundary, param_floats, time_variable, 0, budget,
    )
    return found, _coalesce_uncertainties(uncertain)


def _search_crossings(rate, parsed, second_parsed, state_a, state_b, box_a, t_a, t_b, names, name, boundary,
                      param_floats, time_variable, depth, budget):
    before = state_a[name] - boundary
    after = state_b[name] - boundary
    bracketed = before != 0 and (after == 0 or (before < 0 < after) or (after < 0 < before))
    enclosure_pair = _picard_enclosure(
        parsed, second_parsed, box_a, state_b, t_a, t_b, names, param_floats, time_variable
    )
    box_end = None

    if enclosure_pair is not None:
        enclosure, rates, box_end, accelerations = enclosure_pair
        e_lo, e_hi = enclosure[name]
        r_lo, r_hi = rates[name]
        lo_all = min(e_lo, state_a[name], state_b[name])
        hi_all = max(e_hi, state_a[name], state_b[name])
        if boundary < lo_all or boundary > hi_all:
            return (), (), box_end
        if r_lo > 0.0 or r_hi < 0.0:
            if before == 0:
                return (), (), box_end
            if bracketed:
                estimate = _localize_crossing(rate, state_a, t_a, t_b - t_a, names, name, boundary, before, after)
                return (CrossingEstimate(name, as_real(boundary), RealValue(t_a), RealValue(t_b), RealValue(estimate)),), (), box_end
            return (), (), box_end
        if before == 0 and ((r_hi <= 0.0 and box_end[name][1] < boundary) or (r_lo >= 0.0 and box_end[name][0] > boundary)):
            return (), (), box_end
        if before == 0 and accelerations is not None and box_a[name][0] == box_a[name][1]:
            first_rate = rate(t_a, state_a)[name]
            if first_rate >= 0.0 and accelerations[name][0] > 0.0 or first_rate <= 0.0 and accelerations[name][1] < 0.0:
                return (), (), box_end
        if after == 0 and before != 0 and ((r_lo >= 0.0 and before < 0) or (r_hi <= 0.0 and before > 0)):
            return (CrossingEstimate(name, as_real(boundary), RealValue(t_a), RealValue(t_b), RealValue(t_b)),), (), box_end
        if before == 0 and after == 0 and e_lo == boundary and e_hi == boundary:
            return (), (), box_end

    width = t_b - t_a
    min_width = MIN_CROSSING_INTERVAL * max(1.0, abs(t_b))
    if depth < MAX_CROSSING_DEPTH and width > min_width and budget[0] > 0:
        budget[0] -= 1
        t_mid = t_a + width / 2.0
        if t_a < t_mid < t_b:
            try:
                state_mid = _rk4_step(rate, state_a, t_a, t_mid - t_a, names)
            except (ArithmeticError, OverflowError, TypeError, ValueError):
                state_mid = None
            if state_mid is not None:
                left_found, left_unc, box_mid = _search_crossings(
                    rate, parsed, second_parsed, state_a, state_mid, box_a, t_a, t_mid,
                    names, name, boundary, param_floats, time_variable, depth + 1, budget,
                )
                next_box_a = box_mid if box_mid is not None else {item: (state_mid[item], state_mid[item]) for item in names}
                right_found, right_unc, box_right = _search_crossings(
                    rate, parsed, second_parsed, state_mid, state_b, next_box_a, t_mid, t_b,
                    names, name, boundary, param_floats, time_variable, depth + 1, budget,
                )
                return left_found + right_found, left_unc + right_unc, box_right

    if bracketed:
        estimate = _localize_crossing(rate, state_a, t_a, t_b - t_a, names, name, boundary, before, after)
        return (CrossingEstimate(name, as_real(boundary), RealValue(t_a), RealValue(t_b), RealValue(estimate)),), (), box_end
    reason = ("The step enclosure could not rule out an interior crossing or tangent."
              if enclosure_pair is not None else
              "The ODE enclosure could not be bounded on this step; use a smaller step.")
    return (), (CrossingUncertainty(name, as_real(boundary), RealValue(t_a), RealValue(t_b), reason),), box_end


def _normalize_mapping(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"The {label} must be a mapping.")
    result = {}
    for name, item in value.items():
        key = str(name).casefold()
        if not key.isidentifier() or key in result:
            raise ValueError(f"Names in the {label} must be distinct identifiers.")
        result[key] = item
    return result


def _normalize_crossings(crossings, state_names):
    if isinstance(crossings, dict):
        crossings = crossings.items()
    result = []
    for name, boundary in crossings:
        name = str(name).casefold()
        if name not in state_names:
            raise ValueError(f'No ODE state is named "{name}".')
        result.append((name, _finite(boundary)))
    return tuple(result)


def _as_quantity(value):
    if isinstance(value, calculus.QuantityType):
        return value
    return calculus.QuantityType.from_englishscript_type(value) if isinstance(value, str) else calculus.QuantityType(tuple(value))


def _finite(value):
    if isinstance(value, RealValue):
        value = value.value
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("A dynamics value must be a finite real number.") from None
    if not math.isfinite(result):
        raise ValueError("A dynamics value must be a finite real number.")
    return result


def _frozen_state(state):
    return MappingProxyType({name: RealValue(value) for name, value in state.items()})


def _advance(state, rate, scale):
    return {name: _finite(state[name] + scale * rate[name]) for name in state}


def _rk4_step(rate, state, time, step, names):
    k1 = rate(time, state)
    k2 = rate(time + step / 2, _advance(state, k1, step / 2))
    k3 = rate(time + step / 2, _advance(state, k2, step / 2))
    k4 = rate(time + step, _advance(state, k3, step))
    return {
        name: _finite(state[name] + step * (k1[name] + 2 * k2[name] + 2 * k3[name] + k4[name]) / 6)
        for name in names
    }


def _localize_crossing(rate, state, start_time, step, names, name, boundary, before, after):
    if after == 0:
        return start_time + step
    low, high = 0.0, step
    low_value = before
    for _ in range(MAX_CROSSING_REFINEMENTS):
        if high - low <= MIN_CROSSING_INTERVAL * max(1.0, abs(start_time + high)):
            break
        middle = low + (high - low) / 2
        middle_state = _rk4_step(rate, state, start_time, middle, names)
        middle_value = middle_state[name] - boundary
        if middle_value == 0:
            return start_time + middle
        if (low_value < 0 < middle_value) or (middle_value < 0 < low_value):
            high = middle
        else:
            low, low_value = middle, middle_value
    return start_time + low + (high - low) / 2


def _expression_variables(node):
    if node.op == "variable":
        return {node.value}
    result = set()
    if node.left is not None:
        result.update(_expression_variables(node.left))
    if node.right is not None:
        result.update(_expression_variables(node.right))
    for argument in node.args:
        result.update(_expression_variables(argument))
    return result


__all__ = [
    "MAX_DURATION_SECONDS", "MAX_ODE_STEPS", "TIME", "CrossingEstimate", "CrossingUncertainty",
    "ODESolution", "solve_ode", "value_resulting_position", "value_resulting_velocity",
    "value_boundary_crossing", "value_simulated_boundary_crossing",
]
