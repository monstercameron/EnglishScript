from __future__ import annotations

import ctypes
import math
import time
from array import array
from itertools import count

from ..libraries import calculus
from .mlir_kernels import KernelError, compile_kernel

LARGEST = "1.7976931348623157e+308"
ARITHMETIC = {"+": "addf", "-": "subf", "*": "mulf", "/": "divf"}


class _Lines:
    """Writes one instruction at a time and remembers which results have to be finite."""

    def __init__(self):
        self.lines = []
        self._numbers = count()
        self._finite = []

    def add(self, instruction):
        name = f"%v{next(self._numbers)}"
        self.lines.append(f"{name} = {instruction}")
        return name

    def number(self, value):
        return self.add(f"arith.constant {float(value):.17e} : f64")

    def combine(self, operation, left, right):
        return self.add(f"arith.{operation} {left}, {right} : f64")

    def finite(self, value):
        size = self.add(f"math.absf {value} : f64")
        self._finite.append(self.add(f"arith.cmpf ole, {size}, %largest : f64"))
        return value

    def all_finite(self, so_far):
        for check in self._finite:
            so_far = self.add(f"arith.andi {so_far}, {check} : i1")
        return so_far

    def expression(self, node, values):
        if node.op == "constant":
            return self.number(node.value)
        if node.op == "variable":
            return values[node.value]
        if node.op == "neg":
            return self.add(f"arith.negf {self.expression(node.left, values)} : f64")
        if node.op == "call":
            argument = self.expression(node.args[0], values)
            return self.finite(self.add(f"math.{node.value} {argument} : f64"))
        left, right = self.expression(node.left, values), self.expression(node.right, values)
        if node.op == "^":
            return self.finite(self.add(f"math.powf {left}, {right} : f64"))
        result = self.combine(ARITHMETIC[node.op], left, right)
        return self.finite(result) if node.op == "/" else result


def _rk4_step(out, equations, known, time_variable, state, now, size):
    """One Runge-Kutta step that does the same sums in the same order as the Python one."""
    two, six = out.number(2), out.number(6)
    half = out.combine("divf", size, two)
    middle, after = out.combine("addf", now, half), out.combine("addf", now, size)

    def rates(time, values):
        environment = {**known, **values, time_variable: time}
        return {name: out.finite(out.expression(node, environment)) for name, node in equations.items()}

    def advance(rate, scale):
        return {name: out.finite(out.combine("addf", state[name], out.combine("mulf", scale, rate[name])))
                for name in equations}

    first = rates(now, state)
    second = rates(middle, advance(first, half))
    third = rates(middle, advance(second, half))
    fourth = rates(after, advance(third, size))
    moved = {}
    for name in equations:
        total = out.combine("addf", first[name], out.combine("mulf", two, second[name]))
        total = out.combine("addf", total, out.combine("mulf", two, third[name]))
        total = out.combine("addf", total, fourth[name])
        change = out.combine("divf", out.combine("mulf", size, total), six)
        moved[name] = out.finite(out.combine("addf", state[name], change))
    return moved, after


def _load_all(out, names, buffer, kind, row=()):
    """Read one named number after another from a row of a buffer."""
    values = {}
    for position, name in enumerate(names):
        place = out.add(f"arith.constant {position} : index")
        values[name] = out.add(f"memref.load {buffer}[{', '.join([*row, place])}] : {kind}")
    return values


def _function(heading, before, loop, inside, results):
    return "\n".join([
        "builtin.module {",
        heading,
        "%zero = arith.constant 0 : index",
        "%one = arith.constant 1 : index",
        "%yes = arith.constant 1 : i1",
        f"%largest = arith.constant {LARGEST} : f64",
        *before, loop, *(f"  {line}" for line in inside), "}", *results,
        "}",
        "}",
    ])


def rk4_source(equations, parameters, time_variable):
    """One simulation that keeps every step."""
    names = tuple(equations)
    out = _Lines()
    history = f"memref<?x{len(names) + 1}xf64>"
    given = f"memref<{max(1, len(parameters))}xf64>"
    known = _load_all(out, parameters, "%given", given)
    before, out.lines = out.lines, []

    now, *values = _load_all(out, (None, *names), "%history", history, ["%step"]).values()
    left = out.combine("subf", "%end", now)
    shorter = out.add(f"arith.cmpf olt, {left}, %nominal : f64")
    size = out.add(f"arith.select {shorter}, {left}, %nominal : f64")
    moved, after = _rk4_step(out, equations, known, time_variable, dict(zip(names, values)), now, size)
    moves = out.add(f"arith.cmpf ogt, {after}, {now} : f64")
    last = out.add(f"arith.cmpf oeq, {size}, {left} : f64")
    reached = out.add(f"arith.select {last}, %end, {after} : f64")
    following = out.add("arith.addi %step, %one : index")
    for position, value in enumerate([reached, *moved.values()]):
        place = out.add(f"arith.constant {position} : index")
        out.lines.append(f"memref.store {value}, %history[{following}, {place}] : {history}")
    good = out.all_finite(out.add(f"arith.andi %good, {moves} : i1"))
    return _function(
        f"func.func @rk4(%history: {history}, %given: {given}, %steps: index, %nominal: f64, %end: f64) -> i64 {{",
        before, "%whole = scf.for %step = %zero to %steps step %one iter_args(%good = %yes) -> (i1) {",
        [*out.lines, f"scf.yield {good} : i1"],
        ["%done = arith.constant 1 : i64", "%failed = arith.constant 0 : i64",
         "%result = arith.select %whole, %done, %failed : i64", "func.return %result : i64"])


def many_source(equations, parameters, time_variable):
    """Many simulations of the same equations from different starts, keeping only where each one ends."""
    names = tuple(equations)
    states = f"memref<?x{len(names)}xf64>"
    given = f"memref<{max(1, len(parameters))}xf64>"
    out = _Lines()
    known = _load_all(out, parameters, "%given", given)
    before, out.lines = out.lines, []
    starts = _load_all(out, names, "%states", states, ["%which"])
    opening, out.lines = out.lines, []
    whole = out.add("arith.index_cast %step : index to i64")
    now = out.combine("mulf", out.add(f"arith.sitofp {whole} : i64 to f64"), "%size")
    state = {name: f"%s{position}" for position, name in enumerate(names)}
    moved, _ = _rk4_step(out, equations, known, time_variable, state, now, "%size")
    good = out.all_finite("%good")
    kinds = ", ".join(["f64"] * len(names) + ["i1"])
    carried = ", ".join([*(f"{state[name]} = {starts[name]}" for name in names), "%good = %yes"])
    closing = []
    for position in range(len(names)):
        closing += [f"%p{position} = arith.constant {position} : index",
                    f"memref.store %ends#{position}, %states[%which, %p{position}] : {states}"]
    return _function(
        f"func.func @many(%states: {states}, %given: {given}, %passed: memref<?xf64>, %count: index, "
        "%steps: index, %size: f64) {",
        before, "scf.for %which = %zero to %count step %one {",
        [*opening,
         f"%ends:{len(names) + 1} = scf.for %step = %zero to %steps step %one iter_args({carried}) -> ({kinds}) {{",
         *(f"  {line}" for line in out.lines),
         f"  scf.yield {', '.join([*moved.values(), good])} : {kinds}",
         "}", *closing,
         "%pass = arith.constant 1.0 : f64", "%fail = arith.constant 0.0 : f64",
         f"%mark = arith.select %ends#{len(names)}, %pass, %fail : f64",
         "memref.store %mark, %passed[%which] : memref<?xf64>"],
        ["func.return"])


def step_source(equations, parameters, time_variable):
    """A single step as a function of numbers alone, to be written out in another language."""
    names = tuple(equations)
    out = _Lines()
    state = {name: f"%s{position}" for position, name in enumerate(names)}
    known = {name: f"%p{position}" for position, name in enumerate(parameters)}
    moved, _ = _rk4_step(out, equations, known, time_variable, state, "%now", "%size")
    good = out.all_finite("%good")
    arguments = ", ".join(f"{name}: f64" for name in ["%now", "%size", *state.values(), *known.values()])
    kinds = ", ".join(["f64"] * len(names) + ["i1"])
    return "\n".join([
        "builtin.module {",
        f"func.func @step({arguments}, %good: i1) -> ({kinds}) {{",
        f"%largest = arith.constant {LARGEST} : f64",
        *out.lines,
        f"func.return {', '.join([*moved.values(), good])} : {kinds}",
        "}",
        "}",
    ])


def rk4_history(equations, initial, parameters, time_variable, steps, nominal, end):
    """Every time and state, or None if a step left the finite numbers and Python has to say why."""
    kernel = compile_kernel(rk4_source(equations, tuple(parameters), time_variable), "rk4")
    width = len(equations) + 1
    history = array("d", bytes(8 * width * (steps + 1)))
    history[1:width] = array("d", [initial[name] for name in equations])
    given = array("d", parameters.values() or [0.0])
    if not kernel(history, given, steps, nominal, end, returns=ctypes.c_int64):
        return None
    return [history[start:start + width] for start in range(width, len(history), width)]


def solve_many(equations, starts, *, duration, steps, parameters=None, time_variable="t", device="processor"):
    """Simulate the same equations from many starts. A start that leaves the finite numbers ends as None."""
    parameters = {name.casefold(): float(value) for name, value in (parameters or {}).items()}
    names = tuple(name.casefold() for name in equations)
    starts = [{name.casefold(): float(value) for name, value in start.items()} for start in starts]
    if not starts or any(set(start) != set(names) for start in starts):
        raise KernelError("each start must give a value for every equation")
    if steps < 1 or not (math.isfinite(duration) and duration > 0):
        raise KernelError("a simulation needs a positive duration and at least one step")
    known = dict.fromkeys((*names, *parameters, time_variable), calculus.DIMENSIONLESS)
    parsed = {name.casefold(): calculus.parse_expression(source, known).expression
              for name, source in equations.items()}
    unknown = set().union(*map(_variables, parsed.values())) - set(known)
    if unknown:
        raise KernelError(f"no value was supplied for {min(unknown)!r}")
    run = _solver(device, parsed, parameters, time_variable, len(starts), steps)
    states = array("d", [start[name] for start in starts for name in names])
    ends, passed = run(states, steps, duration / steps)
    width = len(names)
    return [dict(zip(names, ends[position * width:(position + 1) * width])) if good else None
            for position, good in enumerate(passed)]


def _variables(node):
    if node.op == "variable":
        return {node.value}
    return set().union(*(_variables(part) for part in (node.left, node.right, *node.args) if part is not None))


def _solver(device, equations, parameters, time_variable, count, steps):
    from .tensor_training import DEVICES

    if device not in DEVICES:
        raise KernelError(f"no device is called {device!r}; choose one of {', '.join(DEVICES)}")

    def processor(states, steps, size):
        kernel = compile_kernel(many_source(equations, tuple(parameters), time_variable), "many")
        passed = array("d", bytes(8 * count))
        kernel(states, array("d", parameters.values() or [0.0]), passed, count, steps, size)
        return states.tolist(), passed.tolist()

    if device == "processor":
        return processor
    from .gpu_kernels import GpuSolver, graphics_card_available
    if device == "automatic" and not graphics_card_available():
        return processor
    graphics_card = GpuSolver(step_source(equations, tuple(parameters), time_variable), len(equations),
                              parameters.values(), count).run
    if device == "graphics card":
        return graphics_card
    return min((processor, graphics_card), key=lambda run: _timed(run, count * len(equations), min(steps, 50)))


def _timed(run, numbers, steps):
    run(array("d", bytes(8 * numbers)), 1, 0.0)
    start = time.perf_counter()
    run(array("d", bytes(8 * numbers)), steps, 0.0)
    return time.perf_counter() - start


__all__ = ["many_source", "rk4_history", "rk4_source", "solve_many", "step_source"]
