import importlib.util
import math
import random
import unittest
from array import array
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError
from englishscript.libraries import calculus, dynamics, tensors
from englishscript.native import mlir_kernels
from englishscript.native.mlir_kernels import KernelError
from englishscript.native.tensor_mlir import kernel_source
from englishscript.native.tensor_training import Graph, Layer, train

NUMBER = calculus.DIMENSIONLESS
SQUASH = {"relu": lambda item: max(item, 0.0), "sigmoid": lambda item: 1 / (1 + math.exp(-item)),
          "tanh": math.tanh, "exp": math.exp, None: lambda item: item}
compiled = unittest.skipUnless(importlib.util.find_spec("xdsl") and importlib.util.find_spec("llvmlite"),
                               "xdsl and llvmlite are optional dependencies")


def grid(rows, columns):
    return [[random.gauss(0, 1) for _ in range(columns)] for _ in range(rows)]


def expected_loss(layers, inputs, targets, loss):
    rows = inputs
    for layer in layers:
        rows = [[SQUASH[layer.activation](sum(item * line[column] for item, line in zip(row, layer.weights)) + bias)
                 for column, bias in enumerate(layer.biases)] for row in rows]
    if loss == "squared error":
        misses = [(got - want) ** 2 for row, wanted in zip(rows, targets) for got, want in zip(row, wanted)]
        return sum(misses) / len(misses)
    total = 0
    for row, wanted in zip(rows, targets):
        size = math.log(sum(math.exp(item) for item in row))
        total -= sum(want * (item - size) for item, want in zip(row, wanted))
    return total / len(rows)


def nudged(layers, position, row, column, amount):
    layer = layers[position]
    weights, biases = [list(line) for line in layer.weights], list(layer.biases)
    if row < len(weights):
        weights[row][column] += amount
    else:
        biases[column] += amount
    return [*layers[:position], Layer(weights, biases, layer.activation), *layers[position + 1:]]


@compiled
class CompiledTensorTests(unittest.TestCase):
    def test_large_matrix_product_matches_python(self):
        random.seed(3)
        left, right = grid(70, 40), grid(40, 60)
        fast = tensors.matmul(left, right, backend="xdsl").to_list()
        slow = tensors.matmul(left, right, backend="python").to_list()
        for row, wanted in zip(fast, slow, strict=True):
            for got, want in zip(row, wanted, strict=True):
                self.assertAlmostEqual(got, want, places=12)

    def test_kernel_is_kept_for_the_next_call_of_the_same_shape(self):
        mlir_kernels.compile_kernel.cache_clear()
        tensors.relu([1, -2, 3], backend="xdsl")
        tensors.relu([4, 5, -6], backend="xdsl")
        self.assertEqual(mlir_kernels.compile_kernel.cache_info().misses, 1)


@compiled
class TrainingTests(unittest.TestCase):
    def test_every_gradient_agrees_with_a_measured_slope(self):
        random.seed(11)
        cases = [("squared error", "relu", None), ("squared error", "sigmoid", "tanh"),
                 ("cross entropy", "tanh", None), ("cross entropy", "exp", "sigmoid")]
        for loss, first, second in cases:
            layers = [Layer(grid(3, 4), grid(1, 4)[0], first), Layer(grid(4, 2), grid(1, 2)[0], second)]
            inputs, targets = grid(5, 3), [[abs(item) for item in row] for row in grid(5, 2)]
            result = train(layers, inputs, targets, loss=loss, rate=1.0)
            self.assertAlmostEqual(result.losses[0], expected_loss(layers, inputs, targets, loss), places=10)
            for position, layer in enumerate(layers):
                before = [*layer.weights, layer.biases]
                after = [*result.layers[position].weights, result.layers[position].biases]
                for row, line in enumerate(before):
                    for column, value in enumerate(line):
                        with self.subTest(loss=loss, layer=position, row=row, column=column):
                            above, below = (expected_loss(nudged(layers, position, row, column, amount),
                                                          inputs, targets, loss) for amount in (1e-6, -1e-6))
                            self.assertAlmostEqual(value - after[row][column], (above - below) / 2e-6, places=6)

    def test_one_example_with_one_answer_can_be_learned(self):
        result = train([Layer([[1.0]], [0.0])], [[1.0]], [[2.0]], rate=0.25)
        self.assertEqual(result.losses, (1.0,))
        self.assertEqual(result.layers, (Layer(((1.5,),), (0.5,)),))

    def test_a_small_network_learns_exclusive_or(self):
        random.seed(1)
        layers = [Layer(grid(2, 8), [0] * 8, "tanh"), Layer(grid(8, 1), [0], "sigmoid")]
        inputs, targets = [[0, 0], [0, 1], [1, 0], [1, 1]], [[0], [1], [1], [0]]
        for batch in (None, 2):
            result = train(layers, inputs, targets, rate=1.0, rounds=3000, batch=batch)
            self.assertGreater(result.losses[0], 0.1)
            self.assertLess(expected_loss(result.layers, inputs, targets, "squared error"), 0.001)

    def test_a_matrix_used_twice_collects_both_slopes(self):
        graph = Graph()
        value = graph.matrix(1, 1)
        square = graph.multiply(value, value)
        slope, = graph.gradients(graph.total(graph.add(square, value)), [value])
        source = kernel_source("slopes", graph.shapes, graph.lines)
        buffers = [array("d", bytes(8 * math.prod(shape))) for shape in graph.shapes]
        buffers[value.index][0] = 3.0
        mlir_kernels.compile_kernel(source, "slopes")(*buffers)
        self.assertEqual(buffers[slope.index][0], 7.0)

    def test_mistakes_are_named(self):
        layer = Layer([[1.0], [1.0]], [0.0])
        for change, message in [
            ({"targets": [[1.0]]}, "one target row"), ({"batch": 3}, "equal batches"),
            ({"loss": "guess"}, "no loss is called"), ({"rounds": 0}, "at least one round"),
            ({"targets": [[1.0, 2.0]] * 4}, "last layer gives 1"), ({"rate": 1e200, "rounds": 5}, "smaller rate"),
            ({"layers": [Layer([[1.0], [1.0]], [0.0], "guess")]}, "no activation is called"),
            ({"layers": [Layer([[1.0]], [0.0])]}, "cannot multiply"),
        ]:
            options = {"layers": [layer], "inputs": [[1.0, 2.0]] * 4, "targets": [[1.0]] * 4, **change}
            with self.subTest(message=message), self.assertRaisesRegex(KernelError, message):
                train(options.pop("layers"), options.pop("inputs"), options.pop("targets"), **options)


@compiled
class CompiledEquationTests(unittest.TestCase):
    def solve(self, equations, initial, backend, **options):
        try:
            solution = dynamics.solve_ode(
                equations, initial, {name: NUMBER for name in equations}, 2, Fraction(1, 25), time_dimension=NUMBER,
                parameters={"k": 0.7}, parameter_dimensions={"k": NUMBER}, backend=backend, **options)
        except (ValueError, EnglishError) as error:
            return str(error)
        return ([time.value for time in solution.times],
                [{name: value.value for name, value in state.items()} for state in solution.states],
                [(item.state, item.estimated_time.value) for item in solution.crossings])

    def test_random_equations_give_exactly_the_same_numbers_or_the_same_error(self):
        random.seed(4)
        solved = 0
        for _ in range(40):
            equations = {"x": self.expression(random.randint(1, 3)), "y": self.expression(random.randint(1, 3))}
            initial = {"x": random.choice([1, 0, 0.5, -1]), "y": random.uniform(-1, 2)}
            wanted = self.solve(equations, initial, "python")
            with self.subTest(equations=equations):
                self.assertEqual(self.solve(equations, initial, "xdsl"), wanted)
            solved += not isinstance(wanted, str)
        self.assertGreater(solved, 10)

    def expression(self, depth):
        if depth == 0:
            return random.choice(["x", "y", "t", "k", "2", "3", "0.3"])
        if random.random() < 0.35:
            return f"{random.choice(['sin', 'cos', 'exp', 'log', 'sqrt'])}({self.expression(depth - 1)})"
        return f"({self.expression(depth - 1)}) {random.choice('+-*/^')} ({self.expression(depth - 1)})"

    def test_crossings_are_still_found(self):
        equations, initial = {"x": "y", "y": "0 - x"}, {"x": 1, "y": 0}
        wanted = self.solve(equations, initial, "python", crossings={"x": 0})
        self.assertEqual(len(wanted[2]), 1)
        self.assertEqual(self.solve(equations, initial, "xdsl", crossings={"x": 0}), wanted)

    def test_long_simulations_are_compiled_without_being_asked(self):
        with patch("englishscript.libraries.dynamics.COMPILED_ODE_STEPS", 10), \
                patch("englishscript.libraries.dynamics._rk4_step", side_effect=AssertionError("not compiled")):
            result = calculus.value_simulated_value(None, "(0 - x) / duration", "x", 1, 1, Fraction(1, 100))
        self.assertAlmostEqual(result.value, math.exp(-1), places=8)


class WithoutCompilerTests(unittest.TestCase):
    def test_long_simulations_fall_back_to_python(self):
        with patch("englishscript.libraries.dynamics.COMPILED_ODE_STEPS", 10), \
                patch("englishscript.native.mlir_kernels.compiler_available", return_value=False):
            result = calculus.value_simulated_value(None, "(0 - x) / duration", "x", 1, 1, Fraction(1, 100))
        self.assertAlmostEqual(result.value, math.exp(-1), places=8)

    def test_training_says_what_to_install(self):
        mlir_kernels.compile_kernel.cache_clear()
        with patch("englishscript.native.mlir_kernels.compiler_available", return_value=False), \
                self.assertRaisesRegex(KernelError, "install the optional xdsl and llvmlite"):
            train([Layer([[1.5]], [0.25])], [[1.0]], [[2.0]])


if __name__ == "__main__":
    unittest.main()
