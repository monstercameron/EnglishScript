import importlib.util
import math
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._tensor_syntax import TensorSyntax, check_statement
from englishscript.libraries import tensors
from englishscript.native.compute import DeviceCapabilities


class _FakeGpuBackend:
    available = True

    def dispatch_elementwise(self, _wgsl, left, right, elements, operation):
        if operation == 0:
            return tuple(a + b for a, b in zip(left, right))
        if operation == 1:
            return tuple(a * b for a, b in zip(left, right))
        return tuple(max(a, 0.0) for a in left)

    def dispatch_matmul(self, _wgsl, left, right, rows, inner, columns):
        return tuple(
            sum(left[r * inner + k] * right[k * columns + c] for k in range(inner))
            for r in range(rows) for c in range(columns)
        )

    def dispatch_transpose(self, _wgsl, values, rows, columns):
        return tuple(values[r * columns + c] for c in range(columns) for r in range(rows))


def _caps():
    return DeviceCapabilities(
        available=True,
        unified_memory=True,
        cpu_f32_flops_per_second=1_000,
        gpu_f32_flops_per_second=1_000_000,
        dispatch_overhead_seconds=0.000001,
        transfer_bytes_per_second=1_000_000_000,
        max_storage_buffer_bytes=1_000_000,
        max_workgroups_per_dimension=1000,
    )


def _close(left, right, tol=1e-5):
    if isinstance(left, list) and left and isinstance(left[0], list):
        return len(left) == len(right) and all(_close(a, b, tol) for a, b in zip(left, right))
    return len(left) == len(right) and all(math.isclose(a, b, rel_tol=tol, abs_tol=tol) for a, b in zip(left, right))


class TensorNeuralOpsTests(unittest.TestCase):
    def test_plain_english_shape_assertion_proves_and_rejects_false_shape(self):
        good = """Use the tensors library.
Let X be a matrix of size 4 by 6 filled with 1.
Let W be a matrix of size 6 by 3 filled with 2.
Let b be a vector of size 3 filled with -1.
Let Y be ReLU of (X multiplied by W + b).
In every case, the shape of Y is 4 by 3.
Say Y.
"""
        results, _, _ = prove_source(good)
        self.assertEqual([item.status for item in results], ["holds"])
        out = []
        world = compile_source(good).run(out.append)
        self.assertEqual(world.globals.vars["y"].to_list(), [[11.0, 11.0, 11.0]] * 4)

        bad = """Use the tensors library.
Let X be a matrix of size 4 by 6 filled with 1.
In every case, the shape of X is 4 by 5.
"""
        bad_results, _, _ = prove_source(bad)
        self.assertEqual([item.status for item in bad_results], ["fails"])

    def test_symbolic_attention_with_sqrt_dk_and_no_false_holds(self):
        state = TensorSyntax()
        check_statement(state, "Let Q be a matrix of size n × d_k.")
        check_statement(state, "Let K be a matrix of size m × d_k.")
        check_statement(state, "Let V be a matrix of size m × d_v.")
        check_statement(state, "Let A be softmax((Q @ Kᵀ) / √d_k).")
        check_statement(state, "Let Y be A @ V.")
        self.assertTrue(check_statement(state, "In every case, shape(Y) = n × d_v."))
        self.assertTrue(check_statement(state, "In every case, the shape of Y is n by d_v."))
        self.assertFalse(check_statement(state, "In every case, shape(Y) = 128 × 256."))
        self.assertFalse(check_statement(state, "In every case, shape(Y) = d_v × n."))
        self.assertFalse(check_statement(state, "In every case, shape(Y) = n × d_k."))
        with self.assertRaisesRegex(tensors.ShapeError, "dimensions do not match"):
            check_statement(state, "Let mismatch be Q @ V.")

    def test_neural_operations_run_end_to_end_through_public_compiler(self):
        source = """EnglishScript 1.25.
Use the tensors library.
Let X be a matrix of size 2 by 3 with values -2, 0, 2, 1, -1, 3.
Let W be a matrix of size 3 by 2 with values 1, -1, 0, 2, 1, 1.
Let b be a vector of size 2 with values 0.5, -0.5.
Let Z be X @ W + b.
Let N be layer norm of Z.
Let H be gelu(N).
Let G be sigmoid(N).
Let T be tanh(N).
Let S be silu(N).
Let L be leaky relu of Z.
Let gated be elementwise product of H and G.
Let summed be row sum of gated.
Let averaged be row mean of T.
Let peaked be row max of S.
Let transposed be (Z)ᵀ.
In every case, the shape of N is 2 by 2.
In every case, the shape of gated is 2 by 2.
In every case, the shape of summed is 2.
In every case, the shape of averaged is 2.
In every case, the shape of peaked is 2.
In every case, the shape of transposed is 2 by 2.
Say summed.
"""
        results, _, _ = prove_source(source)
        self.assertEqual([item.status for item in results], ["holds"] * 6)
        out = []
        world = compile_source(source).run(out.append)
        normed = world.globals.vars["n"].to_list()
        for row in normed:
            self.assertAlmostEqual(sum(row) / len(row), 0.0, places=6)
        sig = world.globals.vars["g"].to_list()
        for row in sig:
            self.assertTrue(all(0.0 < value < 1.0 for value in row))
        th = world.globals.vars["t"].to_list()
        for row in th:
            self.assertTrue(all(-1.0 < value < 1.0 for value in row))
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("Tensor[2]:"))

    def test_compile_time_rejections_for_shapes_values_and_exactness_firewall(self):
        wrong_value_count = """Use the tensors library.
Let X be a matrix of size 2 by 2 with values 1, 2, 3.
"""
        with self.assertRaisesRegex(EnglishError, "Expected 4 values"):
            compile_source(wrong_value_count)

        vector_reduction = """Use the tensors library.
Let v be a vector of size 3 with values 1, 2, 3.
Let s be row sum of v.
"""
        with self.assertRaisesRegex(EnglishError, "rank-zero"):
            compile_source(vector_reduction)

        hadamard_mismatch = """Use the tensors library.
Let M be a matrix of size 2 by 3 filled with 1.
Let B be a matrix of size 2 by 4 filled with 1.
Let C be elementwise product of M and B.
"""
        with self.assertRaisesRegex(EnglishError, "dimensions do not match"):
            compile_source(hadamard_mismatch)

        divide_zero = """Use the tensors library.
Let M be a vector of size 3 filled with 2.
Let B be M / 0.
"""
        with self.assertRaisesRegex(EnglishError, "divide a tensor by zero"):
            compile_source(divide_zero)

        money_firewall = """Use the tensors library.
Let X be a vector of size 2 filled with 1.
Let price be $5.
Let Z be X + price.
"""
        with self.assertRaisesRegex(EnglishError, "not a tensor"):
            compile_source(money_firewall)

        tensor_into_money = """Use the tensors library.
Let X be a vector of size 2 filled with 1.
Let total be $5 + X.
"""
        with self.assertRaises(EnglishError):
            compile_source(tensor_into_money)

    def test_gradients_match_finite_differences(self):
        x = [[-1.5, 0.25, 2.0], [0.0, -0.5, 1.25]]
        upstream = [[0.4, -0.6, 0.8], [1.0, -0.2, 0.5]]
        eps = 1e-6

        for fn, grad_fn in ((tensors.sigmoid, tensors.sigmoid_gradient), (tensors.tanh, tensors.tanh_gradient)):
            analytic = grad_fn(x, upstream, backend="python").to_list()
            for r in range(2):
                for c in range(3):
                    plus = [list(row) for row in x]
                    minus = [list(row) for row in x]
                    plus[r][c] += eps
                    minus[r][c] -= eps
                    fp = fn(plus, backend="python").to_list()[r][c]
                    fm = fn(minus, backend="python").to_list()[r][c]
                    numeric = ((fp - fm) / (2 * eps)) * upstream[r][c]
                    self.assertAlmostEqual(analytic[r][c], numeric, places=5)

        with self.assertRaisesRegex(tensors.ShapeError, "shapes must match"):
            tensors.sigmoid_gradient([1.0, 2.0], [1.0, 2.0, 3.0])
        with self.assertRaisesRegex(tensors.ShapeError, "shapes must match"):
            tensors.tanh_gradient([1.0, 2.0], [[1.0, 2.0]])

    def test_consistent_backend_coverage_and_honest_refusals(self):
        mat = [[1.0, -2.0, 3.0], [-4.0, 5.0, -6.0]]
        vec = [0.5, -1.5, 2.0]
        up = [[0.2, -0.3, 0.4], [0.5, 0.6, -0.7]]
        caps = _caps()
        fake = _FakeGpuBackend()
        has_numpy = importlib.util.find_spec("numpy") is not None
        has_xdsl = importlib.util.find_spec("xdsl") is not None

        cases = [
            ("matmul", tensors.matmul, (mat, [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])),
            ("matmul", tensors.matmul, (mat, vec)),
            ("matmul", tensors.matmul, ([1.0, 2.0], mat)),
            ("add", tensors.add, (mat, vec)),
            ("subtract", tensors.subtract, (mat, vec)),
            ("multiply", tensors.multiply, (mat, vec)),
            ("scale", tensors.scale, (mat, 2.5)),
            ("scale", tensors.scale, (vec, -1.5)),
            ("transpose", tensors.transpose, (mat,)),
            ("relu", tensors.relu, (mat,)),
            ("leaky_relu", tensors.leaky_relu, (mat, 0.1)),
            ("row_sum", tensors.row_sum, (mat,)),
            ("row_mean", tensors.row_mean, (mat,)),
            ("row_max", tensors.row_max, (mat,)),
            ("softmax", tensors.softmax, (mat,)),
            ("sigmoid", tensors.sigmoid, (mat,)),
            ("tanh", tensors.tanh, (mat,)),
            ("gelu", tensors.gelu, (mat,)),
            ("silu", tensors.silu, (mat,)),
            ("layer_norm", tensors.layer_norm, (mat,)),
            ("relu_gradient", tensors.relu_gradient, (mat, up)),
            ("sigmoid_gradient", tensors.sigmoid_gradient, (mat, up)),
            ("tanh_gradient", tensors.tanh_gradient, (mat, up)),
        ]

        all_backends = ("python", "numpy", "compute", "webgpu", "wgpu", "xdsl")
        for op_name, fn, args in cases:
            supported = set(tensors.BACKEND_SUPPORT[op_name])
            ref = fn(*args, backend="python").to_list()
            for backend in all_backends:
                if backend == "numpy" and not has_numpy:
                    continue
                if backend == "xdsl" and not has_xdsl:
                    continue
                kwargs = {"backend": backend}
                if backend in ("webgpu", "wgpu"):
                    kwargs["capabilities"] = caps
                    kwargs["compute_backend"] = fake
                if backend in supported:
                    actual = fn(*args, **kwargs).to_list()
                    self.assertTrue(_close(ref, actual), f"{op_name} mismatch on {backend}: {ref} vs {actual}")
                else:
                    with self.assertRaises(tensors.ShapeError):
                        fn(*args, **kwargs)


if __name__ == "__main__":
    unittest.main()
