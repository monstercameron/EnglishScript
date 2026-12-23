import math
import struct
import unittest
from unittest.mock import patch

from englishscript._real import RealValue
from englishscript.libraries import tensors
from englishscript.native.compute import (
    BackendUnavailable,
    ComputeError,
    DeviceCapabilities,
    WGSL_TRANSPOSE,
    cpu_transpose,
    transpose,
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
        self.calls = []

    def dispatch_transpose(self, wgsl, values, rows, columns):
        self.calls.append((wgsl, rows, columns))
        source = struct.unpack(f"<{len(values)}f", struct.pack(f"<{len(values)}f", *values))
        return tuple(source[row * columns + column]
                     for column in range(columns) for row in range(rows))


class WebGpuTransposeTests(unittest.TestCase):
    def test_cpu_transpose_returns_transposed_shape_and_real_values(self):
        result = cpu_transpose(approximate([[1, 2, 3], [4, 5, 6]]))
        self.assertEqual([[item.value for item in row] for row in result], [[1, 4], [2, 5], [3, 6]])
        self.assertTrue(all(type(item) is RealValue for row in result for item in row))

    def test_backend_transpose_matches_cpu_and_dispatches_dimensions(self):
        backend = FakeBackend()
        source = approximate([[1.25, -2, 3], [4, 5.5, 6]])
        result = transpose(source, fast_capabilities(), backend)
        expected = cpu_transpose(source)
        self.assertEqual(result.backend, "wgpu")
        self.assertEqual(result.shape, (3, 2))
        self.assertEqual(backend.calls, [(WGSL_TRANSPOSE, 2, 3)])
        for actual_row, expected_row in zip(result.values, expected):
            for actual, wanted in zip(actual_row, expected_row):
                self.assertTrue(math.isclose(actual.value, wanted.value, rel_tol=1e-6, abs_tol=1e-6))

    def test_shape_limits_prevent_dispatch(self):
        backend = FakeBackend()
        caps = fast_capabilities(max_workgroups_per_dimension=1)
        result = transpose(approximate([[1] * 9 for _ in range(2)]), caps, backend)
        self.assertEqual(result.backend, "cpu")
        self.assertEqual(backend.calls, [])
        self.assertEqual(result.shape, (9, 2))

    def test_non_rectangular_and_non_approximate_inputs_are_rejected(self):
        with self.assertRaisesRegex(ComputeError, "rectangular"):
            transpose(approximate([[1, 2], [3]]))
        with self.assertRaisesRegex(ComputeError, "approximate real values only"):
            transpose([[RealValue(1), 2]])

    def test_capability_buffer_limit_prevents_dispatch(self):
        backend = FakeBackend()
        caps = fast_capabilities(max_storage_buffer_bytes=8)
        result = transpose(approximate([[1, 2], [3, 4]]), caps, backend)
        self.assertEqual(result.backend, "cpu")
        self.assertEqual(backend.calls, [])

    def test_tensor_facade_routes_transpose_to_webgpu(self):
        backend = FakeBackend()
        result = tensors.transpose([[1, 2], [3, 4], [5, 6]], "webgpu", fast_capabilities(), backend)
        self.assertEqual(result.type, tensors.TensorType((2, 3)))
        self.assertEqual(result.to_list(), [[1.0, 3.0, 5.0], [2.0, 4.0, 6.0]])
        self.assertEqual(backend.calls, [(WGSL_TRANSPOSE, 3, 2)])

    def test_tensor_facade_says_when_there_is_no_graphics_card(self):
        with patch("englishscript.native.gpu_kernels.measure_device", side_effect=BackendUnavailable("no card")):
            with self.assertRaisesRegex(tensors.ShapeError, "no card"):
                tensors.transpose([[1, 2], [3, 4]], "webgpu")

    def test_backend_wrong_output_shape_is_rejected(self):
        class WrongShapeBackend:
            available = True

            def dispatch_transpose(self, wgsl, values, rows, columns):
                return ()

        with self.assertRaisesRegex(ComputeError, "wrong output size"):
            transpose(approximate([[1, 2], [3, 4]]), fast_capabilities(), WrongShapeBackend())


if __name__ == "__main__":
    unittest.main()
