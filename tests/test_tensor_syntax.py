import unittest
from types import SimpleNamespace

from englishscript import compile_source, prove_source
from englishscript._tensor_syntax import TensorSyntax, check_statement, statement_ahead
from englishscript.libraries import tensors


class TensorSyntaxTests(unittest.TestCase):
    def test_tensor_sentences_need_opt_in_in_the_current_file(self):
        line = SimpleNamespace(text="Let X be a matrix of size 2 by 2.")
        sentence = SimpleNamespace(line=line)
        compiler = SimpleNamespace(libraries={"tensors": object()}, unit=SimpleNamespace(used={}))
        self.assertFalse(statement_ahead(compiler, sentence))
        compiler.unit.used["library", "tensors"] = object()
        self.assertTrue(statement_ahead(compiler, sentence))

    def test_compiler_checks_opt_in_tensor_source(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let X be a matrix of size 2 by 3 filled with 2.
Let W be a matrix of size 3 by 2 filled with 3.
Let b be a vector of size 2 filled with 1.
Let Y be ReLU(X @ W + b).
For example, shape(Y) is 2 by 2.
Say Y.
'''
        said = []
        world = compile_source(source).run(said.append)
        value = world.globals.vars["y"]
        self.assertEqual(value.shape.dimensions, (tensors.Dimension(2), tensors.Dimension(2)))
        self.assertEqual(value.to_list(), [[19.0, 19.0], [19.0, 19.0]])
        self.assertEqual(said, ["Tensor[2 × 2]: [[19.0, 19.0], [19.0, 19.0]]"])
        self.assertEqual(world.examples, 1)

    def test_compiler_refuses_incompatible_inner_dimensions(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let X be a matrix of size 128 by 512.
Let W be a matrix of size 768 by 256.
Let Y be X @ W.
'''
        with self.assertRaisesRegex(Exception, "dimensions do not match"):
            compile_source(source)

    def test_tensor_binding_is_fixed_against_shape_changing_set(self):
        source = '''Use the tensors library.
Let X be a vector of size 3.
Let Y be a vector of size 2.
Set X to Y.
'''
        with self.assertRaisesRegex(Exception, "always"):
            compile_source(source)

    def test_tensor_addition_binds_and_runs(self):
        source = '''Use the tensors library.
Let X be a vector of size 3 filled with 2.
Let Z be X + X.
'''
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["z"].to_list(), [4.0, 4.0, 4.0])

    def test_tensor_expression_refuses_ordinary_number_operand(self):
        source = '''Use the tensors library.
Let X be a vector of size 3.
Let amount be 2.
Let Z be X + amount.
'''
        with self.assertRaisesRegex(Exception, "not a tensor"):
            compile_source(source)

    def test_ordinary_text_and_number_lets_are_not_tensor_syntax(self):
        source = '''Use the tensors library.
Let title be "softmax".
Let amount be 3.
Let doubled be amount + amount.
Say title.
Say doubled.
'''
        said = []
        compile_source(source).run(said.append)
        self.assertEqual(said, ["softmax", "6"])

    def test_shape_universal_is_a_real_proof_obligation(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let X be a vector of size 3.
In every case, shape(X) is 3.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])

    def test_false_shape_universal_is_not_silently_accepted(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let X be a vector of size 3.
In every case, shape(X) is 4.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"])

    def test_concrete_attention_runs_the_same_shape_checked_expression(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let Q be a matrix of size 2 by 2 filled with 1.
Let K be a matrix of size 3 by 2 filled with 2.
Let V be a matrix of size 3 by 1 filled with 1.
Let weights be softmax((Q @ Kᵀ) / √2).
Let Y be weights @ V.
For example, shape(Y) is 2 by 1.
'''
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["y"].to_list(), [[1.0], [1.0]])

    def test_false_static_shape_example_fails_and_has_false_proof(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
Let X be a vector of size 3 filled with 1.
For example, shape(X) is 4.
'''
        with self.assertRaisesRegex(Exception, "doesn't hold"):
            compile_source(source).run(lambda _: None)

    def test_unresolved_runtime_dimensions_are_refused(self):
        source = '''Use the tensors library.
Let X be a vector of size batch.
'''
        with self.assertRaisesRegex(Exception, "has no runtime value"):
            compile_source(source)

    def test_tensor_names_follow_compiler_duplicate_name_rules(self):
        source = '''Use the tensors library.
Let X be a vector of size 3.
Let X be a vector of size 3.
'''
        with self.assertRaisesRegex(Exception, "already means something"):
            compile_source(source)

    def test_plain_english_dense_layer_has_checked_output_shape(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 128 by 768.")
        check_statement(state, "Let W be a matrix of size 768 by 256.")
        check_statement(state, "Let b be a vector of size 256.")
        check_statement(state, "Let Y be ReLU of (X @ W + b).")
        self.assertEqual(tuple(map(str, state.shape("Y"))), ("128", "256"))
        check_statement(state, "In every case, shape(Y) = 128 by 256.")

    def test_attention_keeps_symbolic_dimensions(self):
        state = TensorSyntax()
        check_statement(state, "Let Q be a matrix of size n × d_k.")
        check_statement(state, "Let K be a matrix of size m × d_k.")
        check_statement(state, "Let V be a matrix of size m × d_v.")
        check_statement(state, "Let A be softmax(Q @ K^T).")
        check_statement(state, "Let Y be A @ V.")
        self.assertEqual(tuple(map(str, state.shape("Y"))), ("n", "d_v"))
        check_statement(state, "shape(Y) = n × d_v.")

    def test_english_multiplication_phrase_is_explicit_matmul(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 4 by 7.")
        check_statement(state, "Let W be a matrix of size 7 by 3.")
        check_statement(state, "Let Y be X multiplied by W.")
        self.assertEqual(tuple(map(str, state.shape("Y"))), ("4", "3"))

    def test_static_mismatch_is_rejected(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 128 by 512.")
        check_statement(state, "Let W be a matrix of size 768 by 256.")
        with self.assertRaisesRegex(tensors.ShapeError, "dimensions do not match"):
            check_statement(state, "Let Y be X @ W.")

    def test_broadcast_mismatch_is_rejected(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 8 by 6.")
        check_statement(state, "Let b be a vector of size 5.")
        with self.assertRaisesRegex(tensors.ShapeError, "dimensions do not match"):
            check_statement(state, "Let Y be X + b.")

    def test_symbolic_shape_assertion_detects_contradiction(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 4 by 5.")
        self.assertFalse(check_statement(state, "shape(X) = 4 × 9."))

    def test_tensor_types_are_real_and_do_not_enter_exact_arithmetic(self):
        state = TensorSyntax()
        check_statement(state, "Let X be a matrix of size 2 by 2.")
        self.assertEqual(state.values["x"].dtype, "real")
        self.assertFalse(hasattr(state.values["x"], "exact_value"))


if __name__ == "__main__":
    unittest.main()
