from __future__ import annotations

from array import array
from dataclasses import dataclass, field
import math
import re
import time

from .compute import ComputeError
from .mlir_kernels import KernelError, compile_kernel
from .tensor_mlir import LOWEST, buffer_type, every_element, kernel_source, matrix_product, places_within

DEVICES = ("processor", "graphics card", "automatic")
TIMED_ROUNDS = 2
ACTIVATIONS = {
    "relu": ["%zero = arith.constant 0.0 : f64", "%y = arith.maximumf %x0, %zero : f64"],
    "sigmoid": ["%one = arith.constant 1.0 : f64", "%back = arith.negf %x0 : f64", "%power = math.exp %back : f64",
                "%below = arith.addf %one, %power : f64", "%y = arith.divf %one, %below : f64"],
    "tanh": ["%y = math.tanh %x0 : f64"],
    "exp": ["%y = math.exp %x0 : f64"],
}
SLOPES = {
    "relu": ["%zero = arith.constant 0.0 : f64", "%on = arith.cmpf ogt, %x0, %zero : f64",
             "%y = arith.select %on, %x2, %zero : f64"],
    "sigmoid": ["%one = arith.constant 1.0 : f64", "%rest = arith.subf %one, %x1 : f64",
                "%slope = arith.mulf %x1, %rest : f64", "%y = arith.mulf %slope, %x2 : f64"],
    "tanh": ["%one = arith.constant 1.0 : f64", "%square = arith.mulf %x1, %x1 : f64",
             "%slope = arith.subf %one, %square : f64", "%y = arith.mulf %slope, %x2 : f64"],
    "exp": ["%y = arith.mulf %x1, %x2 : f64"],
}


@dataclass(frozen=True)
class Node:
    index: int
    shape: tuple[int, int]


@dataclass
class Graph:
    """Matrices worked out from other matrices, and how a change in each one changes the last."""

    shapes: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    _backward: dict = field(default_factory=dict)

    def matrix(self, rows, columns):
        self.shapes.append((rows, columns))
        return Node(len(self.shapes) - 1, (rows, columns))

    def matmul(self, left, right):
        result = self._product(left, right, (left.shape[0], right.shape[1]))
        self._backward[result] = [
            (left, lambda slope: self._product(slope, right, left.shape, right_places="j, k")),
            (right, lambda slope: self._product(left, slope, right.shape, left_places="k, i")),
        ]
        return result

    def _product(self, left, right, shape, left_places="i, k", right_places="k, j"):
        inner = {"i, k": left.shape[1], "k, i": left.shape[0]}[left_places]
        if inner != {"k, j": right.shape[0], "j, k": right.shape[1]}[right_places]:
            raise KernelError(f"cannot multiply matrices shaped {left.shape} and {right.shape}")
        result = self.matrix(*shape)
        self._clear(result)
        self._write(matrix_product(self.shapes, left.index, right.index, result.index, left_places, right_places))
        return result

    def add(self, left, right):
        result = self._pair("addf", left, right)
        self._backward[result] = [
            (left, lambda slope: self._sum_to(slope, left.shape)),
            (right, lambda slope: self._sum_to(slope, right.shape)),
        ]
        return result

    def subtract(self, left, right):
        result = self._pair("subf", left, right)
        self._backward[result] = [
            (left, lambda slope: self._sum_to(slope, left.shape)),
            (right, lambda slope: self._sum_to(self.scale(slope, -1.0), right.shape)),
        ]
        return result

    def multiply(self, left, right):
        result = self._pair("mulf", left, right)
        self._backward[result] = [
            (left, lambda slope: self._sum_to(self._pair("mulf", slope, right), left.shape)),
            (right, lambda slope: self._sum_to(self._pair("mulf", slope, left), right.shape)),
        ]
        return result

    def scale(self, value, factor):
        result = self.map([value], [f"%factor = arith.constant {factor:.17e} : f64",
                                     "%y = arith.mulf %x0, %factor : f64"])
        self._backward[result] = [(value, lambda slope: self.scale(slope, factor))]
        return result

    def activate(self, name, value):
        if name not in ACTIVATIONS:
            raise KernelError(f"no activation is called {name!r}; choose one of {', '.join(ACTIVATIONS)}")
        result = self.map([value], ACTIVATIONS[name])
        self._backward[result] = [(value, lambda slope: self.map([value, result, slope], SLOPES[name]))]
        return result

    def log_softmax(self, value):
        rows = (value.shape[0], 1)
        shifted = self._pair("subf", value, self._highest(value, rows))
        result = self._pair("subf", shifted, self.map([self._sum_to(self.map([shifted], ACTIVATIONS["exp"]), rows)],
                                                       ["%y = math.log %x0 : f64"]))

        def backward(slope):
            shares = self.map([result], ACTIVATIONS["exp"])
            totals = self._sum_to(slope, (value.shape[0], 1))
            return self._pair("subf", slope, self._pair("mulf", shares, totals))

        self._backward[result] = [(value, backward)]
        return result

    def total(self, value):
        if value.shape == (1, 1):
            return value
        result = self._sum_to(value, (1, 1))
        self._backward[result] = [(value, lambda slope: self._spread(slope, value.shape))]
        return result

    def squared_error(self, answer, target):
        miss = self.subtract(answer, target)
        return self.scale(self.total(self.multiply(miss, miss)), 1 / math.prod(answer.shape))

    def cross_entropy(self, scores, target):
        return self.scale(self.total(self.multiply(self.log_softmax(scores), target)), -1 / scores.shape[0])

    def gradients(self, result, wanted):
        """Reverse-mode differentiation: walk back from the result, adding up what each matrix contributed."""
        if result.shape != (1, 1):
            raise KernelError("only a single number can be differentiated")
        start = self.matrix(1, 1)
        self._write(every_element(self.shapes, [], (start.index, "i, j"),
                                  ["%y = arith.constant 1.0 : f64", "linalg.yield %y : f64"]))
        slopes, moving = {result: start}, set(wanted)
        for node, sources in self._backward.items():
            if any(source in moving for source, _ in sources):
                moving.add(node)
        for node, sources in reversed(tuple(self._backward.items())):
            for source, contribution in sources if node in slopes else ():
                if source in moving:
                    slope = contribution(slopes[node])
                    slopes[source] = self._pair("addf", slopes[source], slope) if source in slopes else slope
        unused = [node.index for node in wanted if node not in slopes]
        if unused:
            raise KernelError(f"the result does not depend on matrix {unused[0]}")
        return [slopes[node] for node in wanted]

    def step_down(self, parameter, slope):
        self._write(every_element(self.shapes, [(slope.index, "i, j")], (parameter.index, "i, j"), [
            "%step = arith.mulf %x0, %rate : f64",
            "%new = arith.subf %old, %step : f64",
            "linalg.yield %new : f64",
        ]))

    def _pair(self, arithmetic, left, right):
        shape = tuple(max(pair) for pair in zip(left.shape, right.shape))
        if any(size not in (1, whole) for node in (left, right) for size, whole in zip(node.shape, shape)):
            raise KernelError(f"cannot combine matrices shaped {left.shape} and {right.shape}")
        result = self.matrix(*shape)
        self._write(every_element(
            self.shapes, [(node.index, places_within(node.shape, shape)) for node in (left, right)],
            (result.index, "i, j"),
            [f"%y = arith.{arithmetic} %x0, %x1 : f64", "linalg.yield %y : f64"]))
        return result

    def map(self, values, body):
        """Work out %y for each element from %x0, %x1 and so on, one for each matrix given."""
        result = self.matrix(*values[0].shape)
        self._write(every_element(self.shapes, [(value.index, "i, j") for value in values], (result.index, "i, j"),
                                  [*body, "linalg.yield %y : f64"]))
        return result

    def _spread(self, value, shape):
        result = self.matrix(*shape)
        self._write(every_element(self.shapes, [(value.index, places_within(value.shape, shape))],
                                  (result.index, "i, j"), ["linalg.yield %x0 : f64"]))
        return result

    def _sum_to(self, value, shape):
        if shape == value.shape:
            return value
        result = self.matrix(*shape)
        self._clear(result)
        self._write(every_element(self.shapes, [(value.index, "i, j")],
                                  (result.index, places_within(shape, value.shape)),
                                  ["%y = arith.addf %old, %x0 : f64", "linalg.yield %y : f64"]))
        return result

    def _highest(self, value, shape):
        result = self.matrix(*shape)
        self._clear(result, LOWEST)
        self._write(every_element(self.shapes, [(value.index, "i, j")],
                                  (result.index, places_within(shape, value.shape)),
                                  ["%y = arith.maximumf %old, %x0 : f64", "linalg.yield %y : f64"]))
        return result

    def _clear(self, node, value="0.0"):
        self._write(every_element(self.shapes, [], (node.index, "i, j"),
                                  [f"%y = arith.constant {value} : f64", "linalg.yield %y : f64"]))

    def _write(self, lines):
        tag = len(self.lines)
        self.lines += [re.sub(r"%(?!b\d|rate\b)(\w+)", rf"%\1_{tag}", line) for line in lines]


class ProcessorProgram:
    """A graph compiled into one function that works on matrices kept in this process."""

    def __init__(self, graph):
        self._graph = graph
        self._buffers = [array("d", bytes(8 * math.prod(shape))) for shape in graph.shapes]

    def write(self, node, values):
        self._buffers[node.index][:] = array("d", values)

    def read(self, node):
        values = self._buffers[node.index].tolist()
        if not all(map(math.isfinite, values)):
            raise KernelError("the calculation left the finite numbers")
        return values

    def run(self, rounds=1, rate=0.0, watch=None):
        history = array("d", bytes(8 * rounds))
        kernel = compile_kernel(_rounds_source(self._graph, watch), "rounds")
        kernel(*self._buffers, history, rounds, float(rate))
        return [] if watch is None else history.tolist()


def _rounds_source(graph, watch):
    lines = [
        "%zero = arith.constant 0 : index",
        "%one = arith.constant 1 : index",
        "scf.for %round = %zero to %rounds step %one {",
        *(f"  {line}" for line in graph.lines),
        *([] if watch is None else [
            f"  %watched = memref.load %b{watch.index}[%zero, %zero] : {buffer_type(watch.shape)}",
            "  memref.store %watched, %history[%round] : memref<?xf64>",
        ]),
        "}",
    ]
    return kernel_source("rounds", graph.shapes, lines, ["%history: memref<?xf64>", "%rounds: index", "%rate: f64"])


def program_for(graph, device="processor"):
    """Prepare a graph for a device; "automatic" times one round on each and keeps the faster."""
    if device not in DEVICES:
        raise KernelError(f"no device is called {device!r}; choose one of {', '.join(DEVICES)}")
    if device == "processor":
        return ProcessorProgram(graph)
    from .gpu_kernels import GpuProgram, graphics_card_available
    if device == "graphics card":
        return GpuProgram(graph)
    if not graphics_card_available():
        return ProcessorProgram(graph)
    try:
        choices = [ProcessorProgram(graph), GpuProgram(graph)]
        return min(choices, key=lambda program: _timed(program, Node(0, graph.shapes[0])))
    except ComputeError:
        return ProcessorProgram(graph)


def _timed(program, watch):
    program.run(TIMED_ROUNDS, watch=watch)
    start = time.perf_counter()
    program.run(TIMED_ROUNDS, watch=watch)
    return time.perf_counter() - start


def evaluate(graph, inputs, wanted, device="processor"):
    """Work out some matrices of a graph from the values of others, each given as rows."""
    program = program_for(graph, device)
    for node, rows in inputs.items():
        program.write(node, _flat(_rows(rows, "values")))
    program.run()
    return [_unflatten(program.read(node), node.shape) for node in wanted]


@dataclass(frozen=True)
class Layer:
    weights: tuple
    biases: tuple
    activation: str | None = None


@dataclass(frozen=True)
class Training:
    layers: tuple[Layer, ...]
    losses: tuple[float, ...]


def train(layers, inputs, targets, *, loss="squared error", rate=0.01, rounds=1, batch=None,
          device="processor"):
    """Fit a layered network by gradient descent, all on one device."""
    examples, answers = _rows(inputs, "inputs"), _rows(targets, "targets")
    batch = len(examples) if batch is None else batch
    if rounds < 1:
        raise KernelError("training needs at least one round")
    if len(examples) != len(answers):
        raise KernelError("there must be one target row for each input row")
    if batch < 1 or len(examples) % batch:
        raise KernelError(f"{len(examples)} examples cannot be split into equal batches of {batch}")
    graph = Graph()
    data = graph.matrix(batch, len(examples[0]))
    wanted = graph.matrix(batch, len(answers[0]))
    parameters, starts, value = [], [], data
    for layer in layers:
        weights, biases = _rows(layer.weights, "weights"), _rows([layer.biases], "biases")
        nodes = [graph.matrix(len(rows), len(rows[0])) for rows in (weights, biases)]
        parameters += nodes
        starts += [_flat(weights), _flat(biases)]
        value = graph.add(graph.matmul(value, nodes[0]), nodes[1])
        if layer.activation is not None:
            value = graph.activate(layer.activation, value)
    if value.shape != wanted.shape:
        raise KernelError(f"the last layer gives {value.shape[1]} numbers but each target has {wanted.shape[1]}")
    losses = {"squared error": graph.squared_error, "cross entropy": graph.cross_entropy}
    if loss not in losses:
        raise KernelError(f"no loss is called {loss!r}; choose one of {', '.join(losses)}")
    cost = losses[loss](value, wanted)
    for parameter, slope in zip(parameters, graph.gradients(cost, parameters)):
        graph.step_down(parameter, slope)

    program = program_for(graph, device)
    for node, values in zip(parameters, starts):
        program.write(node, values)
    history = []
    whole = batch == len(examples)
    for turn in range(1 if whole else rounds):
        for start in range(0, len(examples), batch):
            program.write(data, _flat(examples[start:start + batch]))
            program.write(wanted, _flat(answers[start:start + batch]))
            history += program.run(rounds if whole else 1, rate, cost)
    if not all(map(math.isfinite, history)):
        raise KernelError("the training left the finite numbers; use a smaller rate")
    trained = [_unflatten(program.read(node), node.shape) for node in parameters]
    return Training(
        tuple(Layer(weights, biases[0], layer.activation)
              for layer, weights, biases in zip(layers, trained[::2], trained[1::2])),
        tuple(history))


def _rows(value, what):
    rows = value.to_list() if hasattr(value, "to_list") else [list(row) for row in value]
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise KernelError(f"the {what} must be rows of equal length")
    return rows


def _flat(rows):
    return array("d", [item for row in rows for item in row])


def _unflatten(values, shape):
    return tuple(tuple(values[start:start + shape[1]]) for start in range(0, len(values), shape[1]))


__all__ = ["ACTIVATIONS", "Graph", "Layer", "Node", "ProcessorProgram", "Training",
           "evaluate", "program_for", "train"]
