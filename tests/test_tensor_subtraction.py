import unittest

from englishscript import compile_source
from englishscript._tensor_syntax import TensorSyntax, check_statement
from englishscript.libraries import tensors


class TensorSubtractionTests(unittest.TestCase):
    def test_language_subtracts_broadcast_vector_from_matrix(self):
        source = """EnglishScript 1.25.
Use the tensors library.
Let scores be a matrix of size 2 by 3 filled with 5.
Let offset be a vector of size 3 filled with 2.
Let centered be scores - offset.
For example, shape(centered) is 2 by 3.
"""
        world = compile_source(source).run(lambda _text: None)
        self.assertEqual(world.globals.vars["centered"].to_list(), [[3.0, 3.0, 3.0], [3.0, 3.0, 3.0]])
        self.assertEqual(world.examples, 1)

    def test_language_rejects_incompatible_subtraction_shapes(self):
        source = """Use the tensors library.
Let scores be a matrix of size 2 by 3.
Let offset be a vector of size 4.
Let centered be scores - offset.
"""
        with self.assertRaisesRegex(Exception, "dimensions do not match: 3 and 4"):
            compile_source(source)

    def test_shape_inference_refuses_incompatible_shapes(self):
        state = TensorSyntax()
        check_statement(state, "Let scores be a matrix of size 2 by 3.")
        check_statement(state, "Let offset be a vector of size 4.")
        with self.assertRaisesRegex(tensors.ShapeError, "dimensions do not match: 3 and 4"):
            check_statement(state, "Let centered be scores - offset.")

    def test_cpu_backend_applies_broadcast_subtraction(self):
        result = tensors.subtract(
            tensors.Tensor([[7, 8], [9, 10]]),
            tensors.Tensor([1, 2]),
            backend="python",
        )
        self.assertEqual(result.to_list(), [[6.0, 6.0], [8.0, 8.0]])


if __name__ == "__main__":
    unittest.main()
