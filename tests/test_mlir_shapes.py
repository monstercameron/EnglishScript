import importlib.util
import unittest
from unittest.mock import patch

from englishscript.libraries import tensors
from englishscript.native.tensor_mlir import MAX_INTERPRETED_OPERATIONS, TensorMLIRError, execute_softmax, lower_softmax


class TensorMlirSoftmaxTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_rank_one_softmax_lowers_to_verified_xdsl_ir(self):
        lowered = lower_softmax([-1000, -0.25, 0, 0.5, 1000])
        self.assertEqual(lowered.size, 5)
        self.assertEqual(lowered.type, tensors.TensorType((5,)))
        self.assertIn("func.func @softmax", lowered.ir)
        self.assertIn("arith.maximumf", lowered.ir)
        self.assertIn("math.exp", lowered.ir)
        self.assertIn("arith.divf", lowered.ir)

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_rank_one_softmax_interpreter_matches_python_for_extreme_inputs(self):
        source = tensors.Tensor([-1000, -0.25, 0, 0.5, 1000])
        expected = tensors.softmax(source, backend="python")
        actual = tensors.softmax(source, backend="xdsl")
        self.assertEqual(actual.type, source.type)
        self.assertEqual(actual.to_list(), expected.to_list())
        self.assertAlmostEqual(sum(actual.to_list()), 1.0)

    @unittest.skipUnless(importlib.util.find_spec("xdsl"), "xdsl is an optional dependency")
    def test_rank_two_softmax_normalizes_each_row_and_preserves_symbolic_type(self):
        source = tensors.Tensor([[2, 1, 0], [-1000, 0, 1000]], tensors.TensorType(("batch", 3)))
        expected = tensors.softmax(source, backend="python")
        actual = tensors.softmax(source, backend="xdsl")
        self.assertEqual(actual.type, source.type)
        self.assertEqual(actual.to_list(), expected.to_list())
        for row in actual.to_list():
            self.assertAlmostEqual(sum(row), 1.0)

    def test_oversized_softmax_is_refused_without_a_compiler(self):
        with patch("englishscript.native.mlir_kernels.compiler_available", return_value=False), \
                patch("englishscript.native.mlir_kernels._interpret", side_effect=AssertionError("must not run")):
            with self.assertRaisesRegex(TensorMLIRError, "limited"):
                execute_softmax([1] * (MAX_INTERPRETED_OPERATIONS + 1))


if __name__ == "__main__":
    unittest.main()
