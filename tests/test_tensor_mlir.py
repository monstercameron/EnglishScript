import importlib.util
import math
import unittest
from unittest.mock import patch

from englishscript.libraries import tensors
from englishscript.native.tensor_mlir import (
    MAX_INTERPRETED_OPERATIONS,
    TensorMLIRError,
    execute_relu,
    lower_relu,
)


class TensorMLIRTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_rank_one_relu_lowers_to_verified_xdsl_ir(self):
        lowered = lower_relu(tensors.Tensor([-2, 0, 3]))
        self.assertEqual(lowered.size, 3)
        self.assertEqual(lowered.type, tensors.TensorType((3,)))
        self.assertIn("func.func @relu", lowered.ir)
        self.assertIn("arith.maximumf", lowered.ir)
        self.assertIn("linalg.generic", lowered.ir)

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_xdsl_interpreter_matches_existing_relu_kernel(self):
        source = tensors.Tensor([-1000, -0.25, 0, 0.5, 1e100])
        expected = tensors.relu(source, backend="python")
        actual = tensors.relu(source, backend="xdsl")
        self.assertEqual(actual.shape, source.shape)
        self.assertEqual(actual.to_list(), expected.to_list())

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_xdsl_backend_preserves_symbolic_type_tiny_values_and_positive_zero(self):
        tiny = float.fromhex("0x0.0000000000001p-1022")
        source = tensors.Tensor([-0.0, -tiny, tiny, -1.0], tensors.TensorType(("batch",)))
        actual = tensors.relu(source, backend="xdsl")
        self.assertEqual(actual.type, source.type)
        self.assertEqual(actual.shape, tensors.SymbolicShape((4,)))
        values = actual.to_list()
        self.assertEqual(values[0], 0.0)
        self.assertEqual(math.copysign(1.0, values[0]), 1.0)
        self.assertEqual(values[1], 0.0)
        self.assertEqual(values[2], tiny)
        self.assertEqual(values[3], 0.0)

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_rank_two_relu_lowers_and_executes(self):
        lowered = lower_relu([[1, -2], [-3, 4]])
        self.assertEqual(lowered.type, tensors.TensorType((2, 2)))
        self.assertIn("memref<2x2xf64>", lowered.ir)
        self.assertEqual(tensors.relu([[1, -2], [-3, 4]], backend="xdsl").to_list(), [[1.0, 0.0], [0.0, 4.0]])

    def test_vector_dot_product_is_rejected_before_loading_xdsl(self):
        with patch("englishscript.native.tensor_mlir.run_kernel", side_effect=AssertionError("must not run")):
            with self.assertRaisesRegex(tensors.ShapeError, "rank-zero"):
                from englishscript.native.tensor_mlir import execute_matmul
                execute_matmul([1, 2], [3, 4])

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_a_large_vector_needs_no_more_code_than_a_small_one(self):
        self.assertLess(len(lower_relu([1.0] * 100_000).ir), len(lower_relu([1.0]).ir) + 40)

    def test_running_without_a_compiler_is_bounded(self):
        with patch("englishscript.native.mlir_kernels.compiler_available", return_value=False), \
                patch("englishscript.native.mlir_kernels._interpret", side_effect=AssertionError("must not run")):
            with self.assertRaisesRegex(TensorMLIRError, "limited"):
                execute_relu([1.0] * (MAX_INTERPRETED_OPERATIONS + 1))


if __name__ == "__main__":
    unittest.main()
