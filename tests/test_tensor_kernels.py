import math
import unittest

from englishscript.libraries.tensors import (
    MAX_TENSOR_ELEMENTS,
    Dimension,
    ShapeContext,
    ShapeError,
    SymbolicShape,
    Tensor,
    TensorType,
    add,
    broadcast_type,
    infer,
    matmul,
    matmul_type,
    relu,
    softmax,
    transpose,
    transpose_type,
)


class TensorShapeTests(unittest.TestCase):
    def test_matrix_multiplication_unifies_inner_dimensions(self):
        context = ShapeContext()
        result = matmul_type(TensorType(("n", "k")), TensorType(("k", "d")), context)
        self.assertEqual(tuple(map(str, result.shape)), ("n", "d"))
        self.assertEqual(context.resolve("k"), Dimension("k"))

    def test_matrix_multiplication_binds_a_symbol_to_a_literal(self):
        context = ShapeContext()
        result = infer("@", TensorType(("n", 7)), TensorType((7, 5)), context=context)
        self.assertEqual(tuple(map(str, result.shape)), ("n", "5"))
        self.assertEqual(context.resolve("n"), Dimension("n"))

    def test_static_inner_dimension_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ShapeError, "dimensions do not match"):
            matmul_type(TensorType((128, 512)), TensorType((768, 256)))

    def test_inconsistent_symbol_constraints_are_rejected(self):
        context = ShapeContext()
        context.unify("width", 5)
        with self.assertRaises(ShapeError):
            context.unify("width", 6)

    def test_broadcasting_aligns_from_the_right(self):
        result = broadcast_type(TensorType((128, 256)), TensorType((256,)))
        self.assertEqual(tuple(map(str, result.shape)), ("128", "256"))
        with self.assertRaises(ShapeError):
            broadcast_type(TensorType((128, 256)), TensorType((128,)))

    def test_symbolic_broadcast_records_equal_dimensions(self):
        context = ShapeContext()
        result = broadcast_type(TensorType(("n", "d")), TensorType(("d",)), context)
        self.assertEqual(tuple(map(str, result.shape)), ("n", "d"))

    def test_transpose_reverses_matrix_shape_and_preserves_vector(self):
        self.assertEqual(transpose_type(TensorType(("m", "n"))).shape, SymbolicShape(("n", "m")))
        self.assertEqual(transpose_type(TensorType(("n",))), TensorType(("n",)))

    def test_only_positive_rank_one_and_rank_two_shapes_are_supported(self):
        for shape in [(), (0,), (-2,), (2, 3, 4)]:
            with self.subTest(shape=shape), self.assertRaises(ShapeError):
                TensorType(shape)

    def test_tensor_storage_is_bounded_before_output_allocation(self):
        with self.assertRaisesRegex(ShapeError, "limit"):
            TensorType((MAX_TENSOR_ELEMENTS + 1, 1))

    def test_real_values_must_be_finite_and_not_boolean(self):
        for value in [True, float("nan"), float("inf"), float("-inf")]:
            with self.subTest(value=value), self.assertRaises(ShapeError):
                Tensor([value])


class TensorKernelTests(unittest.TestCase):
    def test_matrix_matmul_plus_vector_broadcast_and_relu(self):
        x = Tensor([[1, 2], [3, 4], [-2, 1]])
        w = Tensor([[2, -1], [1, 3]])
        bias = Tensor([-1, 2])
        product = matmul(x, w, backend="python")
        output = relu(add(product, bias, backend="python"), backend="python")
        self.assertEqual(output.shape, SymbolicShape((3, 2)))
        self.assertEqual(output.to_list(), [[3.0, 7.0], [9.0, 11.0], [0.0, 7.0]])

    def test_vector_matrix_and_matrix_vector_matmul(self):
        self.assertEqual(matmul([1, 2], [[3, 4], [5, 6]], "python").to_list(), [13.0, 16.0])
        self.assertEqual(matmul([[3, 4], [5, 6]], [1, 2], "python").to_list(), [11.0, 17.0])
        with self.assertRaisesRegex(ShapeError, "rank-zero"):
            matmul([1, 2], [3, 4], "python")

    def test_add_supports_column_and_singleton_broadcasts(self):
        self.assertEqual(add([[1, 2], [3, 4]], [[10], [20]], "python").to_list(), [[11.0, 12.0], [23.0, 24.0]])
        self.assertEqual(add([[1, 2]], [[10, 20]], "python").to_list(), [[11.0, 22.0]])

    def test_transpose_returns_expected_values(self):
        self.assertEqual(transpose([[1, 2, 3], [4, 5, 6]], "python").to_list(), [[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]])
        self.assertEqual(transpose([1, 2], "python").to_list(), [1.0, 2.0])

    def test_softmax_is_stable_and_normalizes_the_last_axis(self):
        values = softmax([[1000, 1001, 999], [0, 0, 0]], "python").to_list()
        for row in values:
            self.assertTrue(all(0.0 < item < 1.0 for item in row))
            self.assertAlmostEqual(sum(row), 1.0, places=14)
        self.assertGreater(values[0][1], values[0][0])
        self.assertEqual(values[1], [1 / 3, 1 / 3, 1 / 3])

    def test_softmax_of_a_vector_and_relu(self):
        values = softmax([1, 2], "python").to_list()
        self.assertAlmostEqual(sum(values), 1.0)
        self.assertEqual(relu([-2, 0, 3], "python").to_list(), [0.0, 0.0, 3.0])

    def test_expected_shape_rejects_mismatched_runtime_data(self):
        with self.assertRaisesRegex(ShapeError, "dimensions do not match"):
            Tensor([[1, 2]], TensorType((1, 3)))


if __name__ == "__main__":
    unittest.main()
