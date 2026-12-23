from __future__ import annotations

from array import array
from itertools import count

from .mlir_kernels import compile_kernel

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


def rk4_source(equations, parameters, time_variable):
    """A loop of Runge-Kutta steps that does the same sums in the same order as the Python one."""
    names = tuple(equations)
    out = _Lines()
    history = f"memref<?x{len(names) + 1}xf64>"
    given = f"memref<{max(1, len(parameters))}xf64>"
    known = {}
    for position, name in enumerate(parameters):
        place = out.add(f"arith.constant {position} : index")
        known[name] = out.add(f"memref.load %given[{place}] : {given}")
    places = [out.add(f"arith.constant {position} : index") for position in range(len(names) + 1)]
    two, six = out.number(2), out.number(6)
    before = out.lines
    out.lines = []

    state = {name: out.add(f"memref.load %history[%step, {place}] : {history}")
             for name, place in zip(names, places[1:])}
    now = out.add(f"memref.load %history[%step, {places[0]}] : {history}")
    left = out.combine("subf", "%end", now)
    shorter = out.add(f"arith.cmpf olt, {left}, %nominal : f64")
    size = out.add(f"arith.select {shorter}, {left}, %nominal : f64")
    half = out.combine("divf", size, two)
    middle, after = out.combine("addf", now, half), out.combine("addf", now, size)
    moves = out.add(f"arith.cmpf ogt, {after}, {now} : f64")

    def rates(time, values):
        environment = {**known, **values, time_variable: time}
        return {name: out.finite(out.expression(node, environment)) for name, node in equations.items()}

    def advance(rate, scale):
        return {name: out.finite(out.combine("addf", state[name], out.combine("mulf", scale, rate[name])))
                for name in names}

    first = rates(now, state)
    second = rates(middle, advance(first, half))
    third = rates(middle, advance(second, half))
    fourth = rates(after, advance(third, size))
    moved = {}
    for name in names:
        total = out.combine("addf", first[name], out.combine("mulf", two, second[name]))
        total = out.combine("addf", total, out.combine("mulf", two, third[name]))
        total = out.combine("addf", total, fourth[name])
        change = out.combine("divf", out.combine("mulf", size, total), six)
        moved[name] = out.finite(out.combine("addf", state[name], change))
    last = out.add(f"arith.cmpf oeq, {size}, {left} : f64")
    reached = out.add(f"arith.select {last}, %end, {after} : f64")
    following = out.add("arith.addi %step, %one : index")
    for value, place in zip([reached, *moved.values()], places):
        out.lines.append(f"memref.store {value}, %history[{following}, {place}] : {history}")
    good = out.all_finite(out.add(f"arith.andi %good, {moves} : i1"))

    return "\n".join([
        "builtin.module {",
        f"func.func @rk4(%history: {history}, %given: {given}, %steps: index, %nominal: f64, %end: f64) -> i64 {{",
        "%zero = arith.constant 0 : index",
        "%one = arith.constant 1 : index",
        "%yes = arith.constant 1 : i1",
        f"%largest = arith.constant {LARGEST} : f64",
        *before,
        "%whole = scf.for %step = %zero to %steps step %one iter_args(%good = %yes) -> (i1) {",
        *(f"  {line}" for line in out.lines),
        f"  scf.yield {good} : i1",
        "}",
        "%done = arith.constant 1 : i64",
        "%failed = arith.constant 0 : i64",
        "%result = arith.select %whole, %done, %failed : i64",
        "func.return %result : i64",
        "}",
        "}",
    ])


def rk4_history(equations, initial, parameters, time_variable, steps, nominal, end):
    """Every time and state, or None if a step left the finite numbers and Python has to say why."""
    import ctypes

    kernel = compile_kernel(rk4_source(equations, tuple(parameters), time_variable), "rk4")
    width = len(equations) + 1
    history = array("d", bytes(8 * width * (steps + 1)))
    history[1:width] = array("d", [initial[name] for name in equations])
    given = array("d", parameters.values() or [0.0])
    if not kernel(history, given, steps, nominal, end, returns=ctypes.c_int64):
        return None
    return [history[start:start + width] for start in range(width, len(history), width)]


__all__ = ["rk4_history", "rk4_source"]
