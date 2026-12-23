from __future__ import annotations

from array import array
from dataclasses import dataclass, field
import ctypes
import math
import re

from .mlir_kernels import KernelError, compile_kernel
from .tensor_mlir import buffer_type, every_element, kernel_source, matrix_product, places_within, row_softmax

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
        result = self._map([value], [f"%factor = arith.constant {factor:.17e} : f64",
                                     "%y = arith.mulf %x0, %factor : f64"])
        self._backward[result] = [(value, lambda slope: self.scale(slope, factor))]
        return result

    def activate(self, name, value):
        if name not in ACTIVATIONS:
            raise KernelError(f"no activation is called {name!r}; choose one of {', '.join(ACTIVATIONS)}")
        result = self._map([value], ACTIVATIONS[name])
        self._backward[result] = [(value, lambda slope: self._map([value, result, slope], SLOPES[name]))]
        return result

    def log_softmax(self, value):
        result = self.matrix(*value.shape)
        self._write(row_softmax(self.shapes, value.index, result.index, logarithm=True))

        def backward(slope):
            shares = self._map([result], ACTIVATIONS["exp"])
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

    def _map(self, values, body):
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

    def _clear(self, node):
        self._write(every_element(self.shapes, [], (node.index, "i, j"),
                                  ["%y = arith.constant 0.0 : f64", "linalg.yield %y : f64"]))

    def _write(self, lines):
        tag = len(self.lines)
        self.lines += [re.sub(r"%(?!b\d|rate\b)(\w+)", rf"%\1_{tag}", line) for line in lines]


def training_source(graph, loss):
    kind = buffer_type((1, 1))
    lines = [
        "%zero = arith.constant 0 : index",
        "%one = arith.constant 1 : index",
        "scf.for %round = %zero to %rounds step %one {",
        *(f"  {line}" for line in graph.lines),
        f"  %loss = memref.load %b{loss.index}[%zero, %zero] : {kind}",
        "  memref.store %loss, %losses[%round] : memref<?xf64>",
        "}",
    ]
    return kernel_source("train", graph.shapes, lines,
                         ["%losses: memref<?xf64>", "%rounds: index", "%rate: f64"])


@dataclass(frozen=True)
class Layer:
    weights: tuple
    biases: tuple
    activation: str | None = None


@dataclass(frozen=True)
class Training:
    layers: tuple[Layer, ...]
    losses: tuple[float, ...]


def train(layers, inputs, targets, *, loss="squared error", rate=0.01, rounds=1, batch=None):
    """Fit a layered network by gradient descent, all in one compiled kernel."""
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

    history = _run_training(graph, cost, parameters, starts, (_flat(examples), _flat(answers)), batch,
                            len(examples) // batch, rounds, rate)
    trained = [_unflatten(values, node.shape) for values, node in zip(starts, parameters)]
    return Training(
        tuple(Layer(weights, biases[0], layer.activation)
              for layer, weights, biases in zip(layers, trained[::2], trained[1::2])),
        history)


def _run_training(graph, cost, parameters, starts, data, batch, batches, rounds, rate):
    kernel = compile_kernel(training_source(graph, cost), "train")
    buffers = [array("d", bytes(8 * math.prod(shape))) for shape in graph.shapes]
    for node, values in zip(parameters, starts):
        buffers[node.index] = values
    calls = 1 if batches == 1 else rounds
    history = array("d", bytes(8 * rounds * batches))
    for turn in range(calls):
        for part in range(batches):
            for index, values in enumerate(data):
                buffers[index] = (values, part * batch * graph.shapes[index][1])
            kernel(*buffers, (history, turn * batches + part), rounds // calls, float(rate))
    if not all(math.isfinite(item) for values in (history, *starts) for item in values):
        raise KernelError("the training left the finite numbers; use a smaller rate")
    return tuple(history)


def _rows(value, what):
    rows = value.to_list() if hasattr(value, "to_list") else [list(row) for row in value]
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise KernelError(f"the {what} must be rows of equal length")
    return rows


def _flat(rows):
    return array("d", [item for row in rows for item in row])


def _unflatten(values, shape):
    return tuple(tuple(values[start:start + shape[1]]) for start in range(0, len(values), shape[1]))


__all__ = ["ACTIVATIONS", "Graph", "Layer", "Node", "Training", "train", "training_source"]
