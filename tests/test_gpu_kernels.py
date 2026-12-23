import importlib.util
import math
import random
import unittest
from unittest.mock import patch

from englishscript.libraries import tensors
from englishscript.native.mlir_kernels import KernelError
from englishscript.native.ode_kernels import solve_many, step_source
from englishscript.native.tensor_training import Graph, Layer, evaluate, program_for, train

INSTALLED = all(importlib.util.find_spec(name) for name in ("xdsl", "llvmlite", "wgpu"))
if INSTALLED:
    from englishscript.native import gpu_kernels
CARD = INSTALLED and gpu_kernels.graphics_card_available()
installed = unittest.skipUnless(INSTALLED, "xdsl, llvmlite and wgpu are optional dependencies")
on_card = unittest.skipUnless(CARD, "this machine has no graphics card")


def grid(rows, columns, spread=1.0):
    return [[random.gauss(0, spread) for _ in range(columns)] for _ in range(rows)]


def flat(value):
    return [item for row in value for item in (row if isinstance(row, (list, tuple)) else [row])]


@installed
class ShaderTests(unittest.TestCase):
    def test_a_product_adds_up_over_the_shared_size(self):
        graph = Graph()
        graph.matmul(graph.matrix(2, 3), graph.matrix(3, 4))
        clear, product = gpu_kernels.shader_steps(graph)
        self.assertEqual((clear.elements, product.elements), (8, 8))
        self.assertEqual(product.matrices, {0: 0, 1: 1, 2: 2})
        self.assertIn("d1 < 3u", product.shader)

    def test_an_unknown_instruction_is_named(self):
        graph = Graph()
        value = graph.matrix(1, 1)
        graph.map([value], ["%y = math.log1p %x0 : f64"])
        with self.assertRaisesRegex(KernelError, "math.log1p"):
            gpu_kernels.shader_steps(graph)

    def test_automatic_uses_the_processor_without_a_graphics_card(self):
        graph = Graph()
        value = graph.matrix(1, 2)
        double = graph.scale(value, 2.0)
        with patch("englishscript.native.gpu_kernels.graphics_card_available", return_value=False):
            self.assertEqual(evaluate(graph, {value: [[1.0, 2.0]]}, [double], device="automatic"), [((2.0, 4.0),)])
            ends = solve_many({"x": "0-x"}, [{"x": 1}], duration=1.0, steps=50, device="automatic")
        self.assertAlmostEqual(ends[0]["x"], math.exp(-1), places=6)

    def test_an_unknown_device_is_named(self):
        with self.assertRaisesRegex(KernelError, "no device is called 'abacus'"):
            program_for(Graph(), "abacus")
        with self.assertRaisesRegex(KernelError, "no device is called 'abacus'"):
            solve_many({"x": "x"}, [{"x": 1}], duration=1.0, steps=1, device="abacus")

    def test_the_step_function_is_checked_before_it_is_translated(self):
        from englishscript.libraries.calculus import parse_expression
        from englishscript.native.mlir_kernels import parse_kernel
        equations = {"x": parse_expression("sin(x) ^ 2 / (1 + t)", {}).expression}
        _, module = parse_kernel(step_source(equations, (), "t"))
        self.assertEqual(next(iter(module.ops)).sym_name.data, "step")


@installed
class ManySimulationsTests(unittest.TestCase):
    def test_a_start_that_leaves_the_finite_numbers_ends_as_none(self):
        for device in ("processor", *(["graphics card"] if CARD else [])):
            with self.subTest(device=device):
                grown = solve_many({"x": "x^2"}, [{"x": 1}, {"x": -1}], duration=2.0, steps=50, device=device)
                self.assertIsNone(grown[0])
                self.assertAlmostEqual(grown[1]["x"], -1 / 3, places=6)
                self.assertEqual(solve_many({"x": "x^0.5"}, [{"x": -1}], duration=1.0, steps=5, device=device), [None])

    def test_mistakes_are_named(self):
        for change, message in [({"starts": []}, "each start"), ({"starts": [{"y": 1}]}, "each start"),
                                ({"steps": 0}, "at least one step"), ({"duration": math.inf}, "positive duration"),
                                ({"equations": {"x": "x + k"}}, "'k'")]:
            options = {"equations": {"x": "x"}, "starts": [{"x": 1}], "duration": 1.0, "steps": 1, **change}
            with self.subTest(message=message), self.assertRaisesRegex(KernelError, message):
                solve_many(options.pop("equations"), options.pop("starts"), **options)


@on_card
class GraphicsCardTests(unittest.TestCase):
    def test_training_agrees_with_the_processor(self):
        random.seed(2)
        for loss, activation in [("squared error", "sigmoid"), ("cross entropy", "relu"), ("cross entropy", "tanh"),
                                 ("squared error", "exp")]:
            layers = [Layer(grid(5, 7, 0.3), grid(1, 7, 0.3)[0], activation), Layer(grid(7, 3, 0.3), [0.0] * 3)]
            inputs, targets = grid(12, 5), [[abs(item) for item in row] for row in grid(12, 3)]
            for batch in (None, 4):
                results = [train(layers, inputs, targets, loss=loss, rate=0.1, rounds=70, batch=batch, device=device)
                           for device in ("processor", "graphics card")]
                with self.subTest(loss=loss, activation=activation, batch=batch):
                    for slow, fast in zip(results[0].losses, results[1].losses, strict=True):
                        self.assertAlmostEqual(slow, fast, places=4)
                    for slow, fast in zip(results[0].layers, results[1].layers, strict=True):
                        for wanted, got in zip(flat(slow.weights), flat(fast.weights), strict=True):
                            self.assertAlmostEqual(wanted, got, places=4)

    def test_many_simulations_agree_with_the_processor(self):
        random.seed(3)
        starts = [{"x": random.uniform(-1, 1), "y": random.uniform(-1, 1)} for _ in range(300)]
        equations = {"x": "y", "y": "0 - sin(x) - k * y + x ^ 3 / (2 + cos(t)) + exp(0 - x ^ 2) * sqrt(t + 1)"}
        slow, fast = (solve_many(equations, starts, duration=2.0, steps=1500, parameters={"k": 0.3}, device=device)
                      for device in ("processor", "graphics card"))
        for wanted, got in zip(slow, fast, strict=True):
            for name, value in wanted.items():
                self.assertTrue(math.isclose(value, got[name], rel_tol=1e-3, abs_tol=1e-3), (wanted, got))

    def test_tensor_operations_agree_with_python(self):
        random.seed(5)
        value, slope = grid(4, 5, 3), grid(4, 5, 3)
        for operation in (tensors.softmax, tensors.sigmoid, tensors.tanh, tensors.relu):
            for given in (value, value[0], [500.0, -500.0]):
                with self.subTest(operation=operation.__name__):
                    self.agree(operation(given, backend="webgpu"), operation(given, backend="python"))
        for operation in (tensors.relu_gradient, tensors.sigmoid_gradient, tensors.tanh_gradient):
            with self.subTest(operation=operation.__name__):
                self.agree(operation(value, slope, backend="webgpu"), operation(value, slope, backend="python"))

    def agree(self, fast, slow):
        self.assertEqual(fast.type, slow.type)
        for wanted, got in zip(flat(slow.to_list()), flat(fast.to_list()), strict=True):
            self.assertAlmostEqual(wanted, got, places=5)

    def test_numbers_too_large_for_the_card_are_refused(self):
        with self.assertRaisesRegex(tensors.ShapeError, "finite f32"):
            tensors.softmax([1e300, 0.0], backend="webgpu")

    def test_the_device_is_measured_once(self):
        first = gpu_kernels.measure_device()
        self.assertGreater(first.gpu_f32_flops_per_second, first.cpu_f32_flops_per_second)
        self.assertIs(gpu_kernels.measure_device(), first)


if __name__ == "__main__":
    unittest.main()
