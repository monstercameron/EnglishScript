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
    WGSL_ELEMENTWISE,
    WgpuBackend,
    add,
    multiply,
    relu,
)


def tensor(rows):
    if rows and isinstance(rows[0], (list, tuple)):
        return tuple(tuple(RealValue(value) for value in row) for row in rows)
    return tuple(RealValue(value) for value in rows)


def capabilities(**overrides):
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
        self.calls = []

    def dispatch_elementwise(self, wgsl, left, right, elements, operation):
        self.calls.append((wgsl, elements, operation))
        a = struct.unpack(f"<{elements}f", struct.pack(f"<{elements}f", *left))
        b = struct.unpack(f"<{elements}f", struct.pack(f"<{elements}f", *right))
        if operation == 0:
            return tuple(struct.unpack("<f", struct.pack("<f", x + y))[0] for x, y in zip(a, b))
        if operation == 1:
            return tuple(struct.unpack("<f", struct.pack("<f", x * y))[0] for x, y in zip(a, b))
        return tuple(max(x, 0.0) for x in a)


class ElementwiseComputeTests(unittest.TestCase):
    def test_cpu_add_broadcasts_matrix_and_row_vector(self):
        result = add(tensor([[1, 2, 3], [4, 5, 6]]), tensor([10, 20, 30]))
        self.assertEqual(result.backend, "cpu")
        self.assertEqual(result.shape, (2, 3))
        self.assertEqual([[item.value for item in row] for row in result.values], [[11, 22, 33], [14, 25, 36]])

    def test_cpu_multiply_broadcasts_scalar_shaped_tensor(self):
        result = multiply(tensor([[1, 2], [3, 4]]), tensor([[2]]))
        self.assertEqual(result.shape, (2, 2))
        self.assertEqual([[item.value for item in row] for row in result.values], [[2, 4], [6, 8]])

    def test_relu_preserves_vector_shape_and_clamps_negatives(self):
        result = relu(tensor([-2, 0, 1.5]))
        self.assertEqual(result.shape, (3,))
        self.assertEqual([item.value for item in result.values], [0, 0, 1.5])

    def test_incompatible_shapes_and_exact_values_are_rejected(self):
        with self.assertRaisesRegex(ComputeError, "do not broadcast"):
            add(tensor([[1, 2], [3, 4]]), tensor([1, 2, 3]))
        with self.assertRaisesRegex(ComputeError, "approximate real values only"):
            relu([RealValue(1), 2])

    def test_f32_overflow_is_rejected_before_backend_dispatch(self):
        with self.assertRaisesRegex(ComputeError, "finite f32"):
            add(tensor([1e300]), tensor([1]), capabilities(), FakeBackend())

    def test_backend_dispatch_receives_broadcast_inputs_and_operation(self):
        backend = FakeBackend()
        result = add(tensor([[1, 2], [3, 4]]), tensor([10, 20]), capabilities(), backend)
        self.assertEqual(result.backend, "wgpu")
        self.assertEqual(backend.calls[0][0], WGSL_ELEMENTWISE)
        self.assertEqual(backend.calls[0][1:], (4, 0))
        self.assertTrue(math.isclose(result.values[1][1].value, 24, rel_tol=1e-6))

    def test_backend_unavailable_falls_back_to_cpu(self):
        with patch("englishscript.native.compute._wgpu_backend", return_value=None):
            result = add(tensor([1, 2]), tensor([3, 4]), capabilities())
        self.assertEqual(result.backend, "cpu")
        self.assertEqual([value.value for value in result.values], [4, 6])

    def test_webgpu_executes_add_multiply_and_relu_when_adapter_is_available(self):
        if importlib.util.find_spec("wgpu") is None:
            self.skipTest("optional wgpu package is not installed")
        try:
            backend = WgpuBackend()
        except BackendUnavailable as error:
            self.skipTest(str(error))
        left = tensor([[1.25, -2], [3, 4.5]])
        right = tensor([2, 0.5])
        for actual, expected in (
            (add(left, right, capabilities(), backend), [[3.25, -1.5], [5, 5]]),
            (multiply(left, right, capabilities(), backend), [[2.5, -1], [6, 2.25]]),
            (relu(left, capabilities(), backend), [[1.25, 0], [3, 4.5]]),
        ):
            self.assertEqual(actual.backend, "wgpu")
            for row, wanted in zip(actual.values, expected):
                for value, expected_value in zip(row, wanted):
                    self.assertTrue(math.isclose(value.value, expected_value, rel_tol=1e-5, abs_tol=1e-5))


if __name__ == "__main__":
    unittest.main()
