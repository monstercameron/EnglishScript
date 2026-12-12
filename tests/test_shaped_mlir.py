import importlib.util
import unittest
from unittest.mock import patch

from englishscript.libraries import tensors
from englishscript.native.tensor_mlir import (
    TensorMLIRError,
    execute_add,
    execute_matmul,
    execute_relu,
    execute_relu_gradient,
    execute_transpose,
    lower_relu,
)
from englishscript.native.compute import BackendUnavailable, DeviceCapabilities, WgpuBackend


@unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
class ShapedMLIRTests(unittest.TestCase):
    def test_rank_two_relu_lowers_verified_tensor_extract_and_insert(self):
        lowered = lower_relu(tensors.Tensor([[-2, 0], [3, -4]]))
        self.assertEqual(lowered.size, 4)
        self.assertEqual(lowered.type, tensors.TensorType((2, 2)))
        self.assertIn("tensor<2x2xf64>", lowered.ir)
        self.assertIn("tensor.extract", lowered.ir)
        self.assertIn("tensor.insert", lowered.ir)
        self.assertEqual(execute_relu([[-2, 0], [3, -4]]).to_list(), [[0.0, 0.0], [3.0, 0.0]])

    def test_elementwise_add_supports_trailing_axis_broadcast(self):
        matrix = [[1, 2, 3], [4, 5, 6]]
        actual = execute_add(matrix, [10, 20, 30])
        expected = tensors.add(matrix, [10, 20, 30], backend="python")
        self.assertEqual(actual.type, tensors.TensorType((2, 3)))
        self.assertEqual(actual.to_list(), expected.to_list())

    def test_tensor_facade_routes_add_multiply_matmul_transpose_and_relu_to_xdsl(self):
        left = [[1, -2], [3, 4]]
        right = [10, 20]
        self.assertEqual(tensors.add(left, right, backend="xdsl").to_list(), [[11.0, 18.0], [13.0, 24.0]])
        self.assertEqual(tensors.multiply(left, right, backend="xdsl").to_list(), [[10.0, -40.0], [30.0, 80.0]])
        self.assertEqual(tensors.matmul([[1, 2], [3, 4]], [[2, 0], [0, 3]], backend="xdsl").to_list(), [[2.0, 6.0], [6.0, 12.0]])
        self.assertEqual(tensors.transpose([[1, 2, 3], [4, 5, 6]], backend="xdsl").to_list(), [[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]])
        self.assertEqual(tensors.relu(left, backend="xdsl").to_list(), [[1.0, 0.0], [3.0, 4.0]])
        self.assertEqual(tensors.relu_gradient([[-1, 0], [2, 3]], [[4, 5], [6, 7]], backend="xdsl").to_list(), [[0.0, 0.0], [6.0, 7.0]])

    def test_matmul_supports_matrix_matrix_and_vector_matrix(self):
        cases = [
            ([[1, 2, 3], [4, 5, 6]], [[2, 0], [0, 3], [1, 1]]),
            ([1, 2, 3], [[2, 0], [0, 3], [1, 1]]),
            ([[1, 2, 3], [4, 5, 6]], [2, 3, 1]),
        ]
        for left, right in cases:
            with self.subTest(left=left, right=right):
                actual = execute_matmul(left, right)
                expected = tensors.matmul(left, right, backend="python")
                self.assertEqual(actual.type, expected.type)
                self.assertEqual(actual.to_list(), expected.to_list())

    def test_transpose_matches_python_matrix_kernel(self):
        source = [[1, 2, 3], [4, 5, 6]]
        actual = execute_transpose(source)
        expected = tensors.transpose(source, backend="python")
        self.assertEqual(actual.type, expected.type)
        self.assertEqual(actual.to_list(), expected.to_list())

    def test_relu_gradient_uses_zero_derivative_at_zero(self):
        source = [[-1, 0], [2, 3]]
        upstream = [[4, 5], [6, 7]]
        result = execute_relu_gradient(source, upstream)
        self.assertEqual(result.type, tensors.TensorType((2, 2)))
        self.assertEqual(result.to_list(), [[0.0, 0.0], [6.0, 7.0]])

    def test_malformed_shapes_reject_before_loading_xdsl(self):
        with patch("englishscript.native.tensor_mlir._xdsl", side_effect=AssertionError("must reject from shape checking")):
            with self.assertRaises(tensors.ShapeError):
                execute_add([[1, 2]], [1, 2, 3])
            with self.assertRaises(tensors.ShapeError):
                execute_matmul([[1, 2]], [[1, 2]])
            with self.assertRaisesRegex(TensorMLIRError, "shapes must match"):
                execute_relu_gradient([[1, 2]], [1, 2, 3])

    def test_lowered_module_size_limit_applies_to_matrix_shape(self):
        value = [[1.0] * 4097]
        with patch("englishscript.native.tensor_mlir._xdsl", side_effect=AssertionError("must reject before xdsl")):
            with self.assertRaisesRegex(TensorMLIRError, "limited"):
                lower_relu(value)

    def test_matmul_instruction_limit_rejects_large_static_kernel(self):
        left = [[1.0] * 64 for _ in range(64)]
        right = [[1.0] * 64 for _ in range(64)]
        with patch("englishscript.native.tensor_mlir._xdsl", side_effect=AssertionError("must reject before xdsl")):
            with self.assertRaisesRegex(TensorMLIRError, "scalar operations"):
                execute_matmul(left, right)


class TensorMultiplyTests(unittest.TestCase):
    def test_python_multiply_broadcasts_and_reports_the_inferred_shape(self):
        result = tensors.multiply([[1, 2], [3, 4]], [10, 20], backend="python")
        self.assertEqual(result.type, tensors.infer("multiply", tensors.TensorType((2, 2)), tensors.TensorType((2,))))
        self.assertEqual(result.to_list(), [[10.0, 40.0], [30.0, 80.0]])

    def test_python_multiply_rejects_incompatible_broadcast_shapes(self):
        with self.assertRaises(tensors.ShapeError):
            tensors.multiply([[1, 2]], [1, 2, 3], backend="python")

    def test_python_relu_gradient_uses_zero_derivative_at_zero(self):
        result = tensors.relu_gradient([[-1, 0], [2, 3]], [[4, 5], [6, 7]], backend="python")
        self.assertEqual(result.to_list(), [[0.0, 0.0], [6.0, 7.0]])
        with self.assertRaisesRegex(tensors.ShapeError, "shapes must match"):
            tensors.relu_gradient([1, 2], [[1, 2]], backend="python")


class ComputeFacadeTests(unittest.TestCase):
    class FakeBackend:
        available = True

        def dispatch_elementwise(self, _wgsl, left, right, elements, operation):
            if operation == 0:
                return tuple(a + b for a, b in zip(left, right))
            if operation == 1:
                return tuple(a * b for a, b in zip(left, right))
            return tuple(max(a, 0.0) for a in left)

        def dispatch_matmul(self, _wgsl, left, right, rows, inner, columns):
            return tuple(sum(left[r * inner + k] * right[k * columns + c] for k in range(inner))
                         for r in range(rows) for c in range(columns))

    def test_compute_facade_reaches_native_compute_backend_and_returns_tensor(self):
        capabilities = DeviceCapabilities(
            available=True, unified_memory=True, cpu_f32_flops_per_second=1_000,
            gpu_f32_flops_per_second=1_000_000, dispatch_overhead_seconds=0.000001,
            transfer_bytes_per_second=1_000_000_000, max_storage_buffer_bytes=1_000_000,
            max_workgroups_per_dimension=1000,
        )
        backend = self.FakeBackend()
        options = {"backend": "webgpu", "capabilities": capabilities, "compute_backend": backend}
        self.assertEqual(tensors.add([[1, 2], [3, 4]], [10, 20], **options).to_list(), [[11.0, 22.0], [13.0, 24.0]])
        self.assertEqual(tensors.multiply([[1, 2], [3, 4]], [2, 3], **options).to_list(), [[2.0, 6.0], [6.0, 12.0]])
        self.assertEqual(tensors.relu([[-1, 2], [3, -4]], **options).to_list(), [[0.0, 2.0], [3.0, 0.0]])
        self.assertEqual(tensors.matmul([[1, 2], [3, 4]], [[2, 0], [0, 3]], **options).to_list(), [[2.0, 6.0], [6.0, 12.0]])

    def test_compute_facade_cpu_selection_keeps_float_tensor_contract(self):
        result = tensors.add([[1, 2], [3, 4]], [10, 20], backend="compute")
        self.assertIsInstance(result, tensors.Tensor)
        self.assertEqual(result.to_list(), [[11.0, 22.0], [13.0, 24.0]])

    def test_compute_facade_dispatches_to_webgpu_when_adapter_is_available(self):
        if importlib.util.find_spec("wgpu") is None:
            self.skipTest("optional wgpu package is not installed")
        try:
            backend = WgpuBackend()
        except BackendUnavailable as error:
            self.skipTest(str(error))
        capabilities = DeviceCapabilities(
            available=True, unified_memory=True, cpu_f32_flops_per_second=1_000,
            gpu_f32_flops_per_second=1_000_000, dispatch_overhead_seconds=0.000001,
            transfer_bytes_per_second=1_000_000_000, max_storage_buffer_bytes=1_000_000,
            max_workgroups_per_dimension=1000,
        )
        options = {"backend": "webgpu", "capabilities": capabilities, "compute_backend": backend}
        self.assertEqual(tensors.add([[1, 2], [3, 4]], [10, 20], **options).to_list(), [[11.0, 22.0], [13.0, 24.0]])
        self.assertEqual(tensors.multiply([[1, 2], [3, 4]], [2, 3], **options).to_list(), [[2.0, 6.0], [6.0, 12.0]])
        self.assertEqual(tensors.relu([[-1, 2], [3, -4]], **options).to_list(), [[0.0, 2.0], [3.0, 0.0]])
        self.assertEqual(tensors.matmul([[1, 2], [3, 4]], [[2, 0], [0, 3]], **options).to_list(), [[2.0, 6.0], [6.0, 12.0]])


if __name__ == "__main__":
    unittest.main()
