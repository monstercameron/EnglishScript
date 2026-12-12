import importlib.util
import math
import struct
import unittest
from unittest.mock import patch

from englishscript._real import RealValue
from englishscript.native.compute import (
    BackendUnavailable,
    ComputeError,
    DeviceCapabilities,
    WGSL_MATMUL,
    WgpuBackend,
    cpu_matmul,
    estimate_cost,
    matmul,
    should_offload,
)


def approximate(rows):
    return tuple(tuple(RealValue(value) for value in row) for row in rows)


def fast_capabilities(**overrides):
    values = dict(
        available=True,
        unified_memory=True,
        cpu_f32_flops_per_second=1_000,
        gpu_f32_flops_per_second=1_000_000,
        dispatch_overhead_seconds=0.000001,
        transfer_bytes_per_second=1_000_000_000,
        max_storage_buffer_bytes=1_000_000,
        max_workgroups_per_dimension=1000,
    )
    values.update(overrides)
    return DeviceCapabilities(**values)


class FakeBackend:
    available = True

    def __init__(self):
        self.source = None

    def dispatch_matmul(self, wgsl, left, right, rows, inner, columns):
        self.source = wgsl
        a = struct.unpack(f"<{len(left)}f", struct.pack(f"<{len(left)}f", *left))
        b = struct.unpack(f"<{len(right)}f", struct.pack(f"<{len(right)}f", *right))
        result = []
        for row in range(rows):
            for column in range(columns):
                value = 0.0
                for index in range(inner):
                    value = struct.unpack("<f", struct.pack("<f", value + a[row * inner + index] * b[index * columns + column]))[0]
                result.append(value)
        return tuple(result)


class CostModelTests(unittest.TestCase):
    def test_cost_estimate_includes_dispatch_and_discrete_transfer(self):
        discrete = fast_capabilities(unified_memory=False, dispatch_overhead_seconds=0.01)
        estimate = estimate_cost(2, 3, 4, discrete)
        self.assertEqual(estimate.operations, 48)
        self.assertEqual(estimate.transfer_bytes, 4 * (6 + 12 + 8))
        self.assertGreater(estimate.gpu_seconds, discrete.dispatch_overhead_seconds)

    def test_cost_model_gates_offload_on_device_and_buffer_limits(self):
        tiny = fast_capabilities(dispatch_overhead_seconds=1)
        self.assertFalse(should_offload(2, 3, 4, tiny))
        self.assertFalse(should_offload(2, 3, 4, fast_capabilities(available=False)))
        self.assertFalse(should_offload(100, 100, 100, fast_capabilities(max_storage_buffer_bytes=100)))
        self.assertFalse(should_offload(8000, 2, 1, fast_capabilities(max_workgroups_per_dimension=2)))
        self.assertTrue(should_offload(64, 64, 64, fast_capabilities()))

    def test_invalid_measured_capabilities_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite positive measured rate"):
            fast_capabilities(gpu_f32_flops_per_second=float("inf"))

    def test_public_cost_functions_require_positive_bounded_dimensions(self):
        with self.assertRaisesRegex(ComputeError, "positive whole number"):
            estimate_cost(0, 2, 2, fast_capabilities())
        with self.assertRaisesRegex(ComputeError, "positive whole number"):
            should_offload(2, -1, 2, fast_capabilities())
        with self.assertRaisesRegex(ComputeError, "tensor element limit"):
            estimate_cost(4_000_001, 1, 1, fast_capabilities())


class ApproximateMatmulTests(unittest.TestCase):
    def test_cpu_matmul_returns_real_values_and_expected_shape(self):
        result = cpu_matmul(approximate([[1, 2], [3, 4]]), approximate([[5], [6]]))
        self.assertEqual(tuple(map(len, result)), (1, 1))
        self.assertEqual(tuple(row[0].value for row in result), (17, 39))
        self.assertTrue(all(type(value) is RealValue for row in result for value in row))

    def test_exact_numbers_and_bare_floats_cannot_enter_approximate_kernel(self):
        with self.assertRaisesRegex(ComputeError, "approximate real values only"):
            cpu_matmul([[RealValue(1), 2]], [[RealValue(3)], [RealValue(4)]])
        with self.assertRaisesRegex(ComputeError, "approximate real values only"):
            cpu_matmul([[1.0]], [[RealValue(2)]])

    def test_bad_shapes_are_rejected_before_dispatch(self):
        with self.assertRaisesRegex(ComputeError, "element limit"):
            cpu_matmul(approximate([[1]] * 2001), approximate([[1] * 2001]))
        with self.assertRaisesRegex(ComputeError, "rectangular"):
            cpu_matmul(approximate([[1, 2], [3]]), approximate([[1], [2]]))
        with self.assertRaisesRegex(ComputeError, "column count"):
            cpu_matmul(approximate([[1, 2]]), approximate([[1]]))

    def test_f32_overflow_is_rejected_before_backend_dispatch(self):
        with self.assertRaisesRegex(ComputeError, "represented as a finite f32"):
            matmul(approximate([[1e300]]), approximate([[1]]), fast_capabilities(), FakeBackend())

    def test_absent_accelerator_uses_cpu_and_marks_result(self):
        result = matmul(approximate([[2, 3]]), approximate([[4], [5]]))
        self.assertEqual(result.backend, "cpu")
        self.assertIsNone(result.estimate)
        self.assertEqual(result.values[0][0].value, 23)

    def test_backend_unavailable_falls_back_even_when_cost_favors_gpu(self):
        with patch("englishscript.native.compute._wgpu_backend", return_value=None):
            result = matmul(approximate([[2, 3]]), approximate([[4], [5]]), fast_capabilities())
        self.assertEqual(result.backend, "cpu")
        self.assertEqual(result.values[0][0].value, 23)
        self.assertIsNotNone(result.estimate)

    def test_cost_rejection_happens_before_adapter_creation(self):
        with patch("englishscript.native.compute._wgpu_backend") as create_backend:
            result = matmul(approximate([[2, 3]]), approximate([[4], [5]]),
                            fast_capabilities(dispatch_overhead_seconds=1))
        create_backend.assert_not_called()
        self.assertEqual(result.backend, "cpu")

    def test_wgsl_backend_matches_cpu_reference_within_f32_tolerance(self):
        backend = FakeBackend()
        a = approximate([[1.25, -2], [3, 4.5]])
        b = approximate([[2, 1], [-1, 0.5]])
        result = matmul(a, b, fast_capabilities(), backend)
        reference = cpu_matmul(a, b)
        self.assertEqual(result.backend, "wgpu")
        self.assertEqual(backend.source, WGSL_MATMUL)
        for gpu_row, cpu_row in zip(result.values, reference):
            for gpu_value, cpu_value in zip(gpu_row, cpu_row):
                self.assertTrue(math.isclose(gpu_value.value, cpu_value.value, rel_tol=1e-6, abs_tol=1e-6))

    def test_wgpu_backend_executes_when_an_adapter_is_available(self):
        if importlib.util.find_spec("wgpu") is None:
            self.skipTest("optional wgpu package is not installed")
        try:
            backend = WgpuBackend()
        except BackendUnavailable as error:
            self.skipTest(str(error))
        a = approximate([[1, 2], [3, 4]])
        b = approximate([[5], [6]])
        result = matmul(a, b, fast_capabilities(), backend)
        reference = cpu_matmul(a, b)
        self.assertEqual(result.backend, "wgpu")
        for gpu_row, cpu_row in zip(result.values, reference):
            for gpu_value, cpu_value in zip(gpu_row, cpu_row):
                self.assertTrue(math.isclose(gpu_value.value, cpu_value.value, rel_tol=1e-5, abs_tol=1e-5))


if __name__ == "__main__":
    unittest.main()
