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
MAX_CROSSING_REFINEMENTS = 64
MIN_CROSSING_INTERVAL = 1e-12
TIME = calculus.QuantityType((("time", 1),))

SOURCE = """
A metre is a unit of length.
A speed is length per time.
An acceleration is speed per time.
To work out the resulting position (length) from a starting position (length) with a velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
To work out the resulting velocity (speed) from a starting velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
To work out the boundary crossing (yes or no) of a boundary (length) from a starting position (length) with a velocity (speed) under an acceleration (acceleration) for a duration (time) is done by the library.
"""


@dataclass(frozen=True, slots=True)
class CrossingEstimate:
    state: str
    boundary: RealValue
    before: RealValue
    after: RealValue
    estimated_time: RealValue


@dataclass(frozen=True, slots=True)
class ODESolution:
    times: tuple[RealValue, ...]
    states: tuple[object, ...]
    crossings: tuple[CrossingEstimate, ...]
    method: str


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


def solve_ode(equations, initial, state_dimensions, duration, step, *, time_dimension=TIME,
              time_variable="t", crossings=(), method="RK4", parameters=None,
              parameter_dimensions=None):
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
    span = _duration(duration)
    step_size = _fraction(step)
    if step_size <= 0:
        raise EnglishError("An ODE step must be greater than zero.", stage="run")
    count = math.ceil(span / step_size)
    if count > MAX_ODE_STEPS:
        raise EnglishError(f"An ODE calculation may use at most {MAX_ODE_STEPS} steps.", stage="run")
    boundaries = _normalize_crossings(crossings, set(names))
    state = {name: _finite(value) for name, value in normalized_initial.items()}
    times = [RealValue(0)]
    states = [_frozen_state(state)]
    estimates = []
    for name, boundary in boundaries:
        if state[name] == boundary:
            estimates.append(CrossingEstimate(name, as_real(boundary), RealValue(0), RealValue(0), RealValue(0)))
    if span == 0:
        return ODESolution(tuple(times), tuple(states), tuple(estimates), method)

    def rate(at, values):
        environment = dict(values)
        environment.update(normalized_parameters)
        environment[time_variable] = at
        return {name: _finite(calculus.evaluate_expression(node, environment, variables))
                for name, node in parsed.items()}

    time = 0.0
    end = float(span)
    nominal = float(step_size)
    for _ in range(count):
        h = min(nominal, end - time)
        if h <= 0 or time + h == time:
            raise EnglishError("The ODE step is too small to advance finite time.", stage="run")
        try:
            next_state = _rk4_step(rate, state, time, h, names)
        except EnglishError:
            raise
        except (ArithmeticError, OverflowError, TypeError, ValueError) as error:
            raise EnglishError(f"The ODE could not be evaluated: {error}", stage="run", recoverable=True) from None
        previous_time = time
        time = end if h == end - time else time + h
        for name, boundary in boundaries:
            before, after = state[name] - boundary, next_state[name] - boundary
            if before != 0 and (after == 0 or (before < 0 < after) or (after < 0 < before)):
                estimate_time = _localize_crossing(
                    rate, state, previous_time, time - previous_time, names, name, boundary, before, after
                )
                estimates.append(CrossingEstimate(
                    name, as_real(boundary), RealValue(previous_time), RealValue(time), RealValue(estimate_time)
                ))
        state = next_state
        times.append(RealValue(time))
        states.append(_frozen_state(state))
    return ODESolution(tuple(times), tuple(states), tuple(estimates), method)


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
    "MAX_DURATION_SECONDS", "MAX_ODE_STEPS", "TIME", "CrossingEstimate", "ODESolution",
    "solve_ode", "value_resulting_position", "value_resulting_velocity", "value_boundary_crossing",
]
