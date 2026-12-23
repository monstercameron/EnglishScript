import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, prove_source


def _plain_attention(q, k, v):
    d_k = len(q[0])
    scale = math.sqrt(float(d_k))
    weights = []
    for q_row in q:
        scores = [sum(a * b for a, b in zip(q_row, k_row)) / scale for k_row in k]
        peak = max(scores)
        exps = [math.exp(s - peak) for s in scores]
        total = sum(exps)
        weights.append([e / total for e in exps])
    out_cols = len(v[0])
    result = []
    for w_row in weights:
        row = []
        for col in range(out_cols):
            row.append(sum(w_row[j] * v[j][col] for j in range(len(v))))
        result.append(row)
    return result


class TensorAnySizeTests(unittest.TestCase):
    def assertMatrixClose(self, actual, expected, places=9):
        self.assertEqual(len(actual), len(expected))
        for actual_row, expected_row in zip(actual, expected):
            self.assertEqual(len(actual_row), len(expected_row))
            for a, b in zip(actual_row, expected_row):
                self.assertAlmostEqual(a, b, places=places)

    def test_attention_checked_once_and_matches_independent_calculation_for_multiple_sizes(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v),
  giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q1 be a matrix of size 2 by 4 with values 1, 0, 2, -1, 0, 2, -1, 1.
Let K1 be a matrix of size 3 by 4 with values 1, 1, 0, 0, 0, 1, 2, -1, -1, 0, 1, 2.
Let V1 be a matrix of size 3 by 2 with values 2, -1, 0, 3, 4, 1.
Let Y1 be attention from Q1, K1, and V1.
In every case, shape(Y1) = 2 × 2.
Let Q2 be a matrix of size 1 by 2 with values 2, -1.
Let K2 be a matrix of size 4 by 2 with values 1, 0, 0, 1, -1, 1, 2, 2.
Let V2 be a matrix of size 4 by 3 with values 1, 0, 2, 0, 3, -1, 2, 1, 0, -1, 2, 4.
Let Y2 be attention from Q2, K2, and V2.
In every case, the shape of Y2 is 1 by 3.
Say attention from Q1, K1, and V1.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([item.status for item in results], ["holds", "holds"])
        output = []
        world = compile_source(source).run(output.append)
        expected1 = _plain_attention(
            [[1, 0, 2, -1], [0, 2, -1, 1]],
            [[1, 1, 0, 0], [0, 1, 2, -1], [-1, 0, 1, 2]],
            [[2, -1], [0, 3], [4, 1]],
        )
        expected2 = _plain_attention(
            [[2, -1]],
            [[1, 0], [0, 1], [-1, 1], [2, 2]],
            [[1, 0, 2], [0, 3, -1], [2, 1, 0], [-1, 2, 4]],
        )
        self.assertMatrixClose(world.globals.vars["y1"].to_list(), expected1)
        self.assertMatrixClose(world.globals.vars["y2"].to_list(), expected2)
        self.assertEqual(len(output), 1)
        self.assertTrue(output[0].startswith("Tensor[2 × 2]:"))

    def test_body_checked_once_refuses_implicit_equality_and_wrong_answer_shape(self):
        equates_n_and_m = '''EnglishScript 1.25.
Use the tensors library.
To work out bad sum from Q (matrix of n × d_k) and K (matrix of m × d_k), giving (matrix of n × d_k):
  The answer is Q + K.
'''
        with self.assertRaisesRegex(EnglishError, r"dimensions do not match: n and m"):
            compile_source(equates_n_and_m)

        missing_transpose = '''EnglishScript 1.25.
Use the tensors library.
To work out bad scores from Q (matrix of n × d_k) and K (matrix of m × d_k), giving (matrix of n × m):
  The answer is Q @ K.
'''
        with self.assertRaisesRegex(EnglishError, r"dimensions do not match: d_k and m"):
            compile_source(missing_transpose)

        lying_return = '''EnglishScript 1.25.
Use the tensors library.
To work out lying attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_k):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
'''
        with self.assertRaisesRegex(EnglishError, r"Declared answer shape.*n × d_k.*body gives n × d_v"):
            compile_source(lying_return)

        unbound_return = '''EnglishScript 1.25.
Use the tensors library.
To work out phantom from Q (matrix of n × d_k), giving (matrix of n × z):
  The answer is Q.
'''
        with self.assertRaisesRegex(EnglishError, r'Return size "z".*not bound'):
            compile_source(unbound_return)

        scalar_answer = '''EnglishScript 1.25.
Use the tensors library.
To work out bad scalar from Q (matrix of n × d_k), giving (matrix of n × d_k):
  The answer is d_k.
'''
        with self.assertRaisesRegex(EnglishError, "must be a tensor"):
            compile_source(scalar_answer)

    def test_call_refuses_conflicting_sizes_before_running_with_both_sizes_and_origins(self):
        bad_dk = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q1 be a matrix of size 2 by 4 filled with 1.
Let K1 be a matrix of size 3 by 5 filled with 1.
Let V1 be a matrix of size 3 by 2 filled with 1.
Let Y be attention from Q1, K1, and V1.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(bad_dk)
        msg = caught.exception.message
        self.assertIn("d_k", msg)
        self.assertIn("4", msg)
        self.assertIn("5", msg)
        self.assertIn("Q's columns", msg)
        self.assertIn("K's columns", msg)

        bad_m = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q1 be a matrix of size 2 by 4 filled with 1.
Let K1 be a matrix of size 3 by 4 filled with 1.
Let V1 be a matrix of size 2 by 2 filled with 1.
Let Y be attention from Q1, K1, and V1.
'''
        with self.assertRaises(EnglishError) as caught_m:
            compile_source(bad_m)
        msg_m = caught_m.exception.message
        self.assertIn("m", msg_m)
        self.assertIn("3", msg_m)
        self.assertIn("2", msg_m)
        self.assertIn("K's rows", msg_m)
        self.assertIn("V's rows", msg_m)

        wrong_rank = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q1 be a vector of size 4 filled with 1.
Let K1 be a matrix of size 3 by 4 filled with 1.
Let V1 be a matrix of size 3 by 2 filled with 1.
Let Y be attention from Q1, K1, and V1.
'''
        with self.assertRaisesRegex(EnglishError, "expects a matrix"):
            compile_source(wrong_rank)

    def test_a_name_is_defined_once_and_may_not_use_itself(self):
        flip = 'To work out flip from Q (matrix of n × m), giving (matrix of m × n):\n  The answer is Qᵀ.\n'
        heading = 'EnglishScript 1.25.\nUse the tensors library.\n'
        with self.assertRaisesRegex(EnglishError, 'already defined'):
            compile_source(heading + flip + flip)
        with self.assertRaisesRegex(EnglishError, 'has not been declared'):
            compile_source(heading + flip.replace('is Qᵀ', 'is flip from Q'))

    def test_plain_english_parity_and_nested_workout_calls(self):
        source = '''Use the tensors library.
To work out attention from Q (a matrix of n by d_k), K (a matrix of m by d_k), and V (a matrix of m by d_v), giving a matrix of n by d_v:
  Let weights be softmax of ((Q multiplied by transpose of K) / square root of d_k).
  The answer is weights multiplied by V.
To work out projected attention from Q (a matrix of a by d), K (a matrix of b by d), V (a matrix of b by e), and W (a matrix of e by h), giving a matrix of a by h:
  Let attended be attention from Q, K, and V.
  The answer is attended multiplied by W.
Let Q1 be a matrix of size 2 by 2 with values 1, 2, -1, 0.
Let K1 be a matrix of size 2 by 2 with values 1, 0, 0, 1.
Let V1 be a matrix of size 2 by 2 with values 2, 1, 0, 3.
Let W1 be a matrix of size 2 by 1 with values 1, 2.
Let Y be projected attention from Q1, K1, V1, and W1.
In every case, the shape of Y is 2 by 1.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([item.status for item in results], ["holds"])
        world = compile_source(source).run(lambda _text: None)
        att = _plain_attention([[1, 2], [-1, 0]], [[1, 0], [0, 1]], [[2, 1], [0, 3]])
        expected = [[row[0] * 1.0 + row[1] * 2.0] for row in att]
        self.assertMatrixClose(world.globals.vars["y"].to_list(), expected)

        bad_nested = '''Use the tensors library.
To work out attention from Q (a matrix of n by d_k), K (a matrix of m by d_k), and V (a matrix of m by d_v), giving (a matrix of n by d_v):
  Let weights be softmax of ((Q multiplied by transpose of K) / square root of d_k).
  The answer is weights multiplied by V.
To work out broken caller from Q (a matrix of a by d_1), K (a matrix of b by d_2), and V (a matrix of b by e), giving (a matrix of a by e):
  The answer is attention from Q, K, and V.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(bad_nested)
        self.assertIn("d_1", caught.exception.message)
        self.assertIn("d_2", caught.exception.message)

    def test_size_names_as_whole_numbers_and_isolation_from_variables_units_and_words(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
A m (plural metres) is a unit of length.
Let n be 99.
Let span be 5 m.
Let note be "normalized from X".
To work out normalized from X (a matrix of a by m), giving a matrix of a by m:
  The answer is X / (a + m).
To work out row scaled from X (a matrix of n by m), giving a matrix of n by m:
  The answer is X / n.
Let X be a matrix of size 2 by 3 with values 5, 10, 15, 20, 25, 30.
Let scaled be normalized from X.
Let halved be row scaled from X.
Say n.
Say span + 2 m.
Say note.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["99", "7", "normalized from X"])
        self.assertMatrixClose(world.globals.vars["scaled"].to_list(), [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        self.assertMatrixClose(world.globals.vars["halved"].to_list(), [[2.5, 5.0, 7.5], [10.0, 12.5, 15.0]])

        reserved_word_size = '''Use the tensors library.
To work out bad from X (a matrix of by by m), giving (a matrix of by by m):
  The answer is X.
'''
        with self.assertRaises(EnglishError):
            compile_source(reserved_word_size)

        unit_name_size = '''Use the tensors library.
To work out bad from X (a matrix of seconds by m), giving (a matrix of seconds by m):
  The answer is X.
'''
        with self.assertRaisesRegex(EnglishError, "cannot be used as a tensor size name"):
            compile_source(unit_name_size)

    def test_runtime_known_sizes_checked_statically_and_validated_at_runtime(self):
        source = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
To run batch for a count (number):
  Let Q be a matrix of size count by 2 filled with 1.
  Let K be a matrix of size 3 by 2 filled with 1.
  Let V be a matrix of size 3 by 1 filled with 2.
  Let Y be attention from Q, K, and V.
  In every case, the shape of Y is count by 1.
  Say Y.
Run batch for 2.
Run batch for 3.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([item.status for item in results], ["holds"])
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["Tensor[2 × 1]: [[2.0], [2.0]]", "Tensor[3 × 1]: [[2.0], [2.0], [2.0]]"])

        false_concrete_claim = '''Use the tensors library.
To run batch for a count (number):
  Let Q be a matrix of size count by 2 filled with 1.
  In every case, the shape of Q is 2 by 2.
'''
        bad_results, _, _ = prove_source(false_concrete_claim)
        self.assertEqual([item.status for item in bad_results], ["fails"])

        runtime_invalid_zero = '''Use the tensors library.
To run batch for a count (number):
  Let Q be a matrix of size count by 2 filled with 1.
  Say Q.
Try:
  Run batch for 0.
If that fails:
  Say "bad size refused".
'''
        zero_out = []
        compile_source(runtime_invalid_zero).run(zero_out.append)
        self.assertEqual(zero_out, ["bad size refused"])

        mutated_dim_refused = '''Use the tensors library.
Let rows be 2.
Let X be a matrix of size rows by 3 filled with 1.
Set rows to 4.
Let Z be a matrix of size rows by 3 filled with 1.
Let bad be X + Z.
'''
        with self.assertRaisesRegex(EnglishError, "dimensions do not match"):
            compile_source(mutated_dim_refused)

        mutated_dim_promise_fails = '''Use the tensors library.
Let rows be 2.
Let X be a matrix of size rows by 3 filled with 1.
Set rows to 4.
In every case, the shape of X is rows by 3.
'''
        mutated_results, _, _ = prove_source(mutated_dim_promise_fails)
        self.assertEqual([item.status for item in mutated_results], ["fails"])

        mismatched_runtime_vars = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
To check for a rows (number) against a cols (number):
  Let Q be a matrix of size rows by 4 filled with 1.
  Let K be a matrix of size cols by 4 filled with 1.
  Let V be a matrix of size rows by 2 filled with 1.
  Let Y be attention from Q, K, and V.
'''
        with self.assertRaises(EnglishError) as caught_sym:
            compile_source(mismatched_runtime_vars)
        self.assertIn("cols", caught_sym.exception.message)
        self.assertIn("rows", caught_sym.exception.message)
        self.assertIn("K's rows", caught_sym.exception.message)
        self.assertIn("V's rows", caught_sym.exception.message)

        wrong_dim_type = '''Use the tensors library.
Let span be 5 seconds.
Let X be a matrix of size span by 2 filled with 1.
'''
        with self.assertRaisesRegex(EnglishError, "must be a whole number"):
            compile_source(wrong_dim_type)

    def test_exactness_firewall_blocks_tensor_workout_result_in_exact_arithmetic(self):
        into_money = '''EnglishScript 1.25.
Use the tensors library.
To work out id from X (matrix of n × m), giving (matrix of n × m):
  The answer is X.
Let M be a matrix of size 2 by 2 filled with 1.
Let total be $5 + id from M.
'''
        with self.assertRaises(EnglishError):
            compile_source(into_money)

        into_number = '''EnglishScript 1.25.
Use the tensors library.
To work out id from X (matrix of n × m), giving (matrix of n × m):
  The answer is X.
Let M be a matrix of size 2 by 2 filled with 1.
Let total be 1 + id from M.
'''
        with self.assertRaises(EnglishError):
            compile_source(into_number)

        assign_to_money = '''EnglishScript 1.25.
Use the tensors library.
To work out id from X (matrix of n × m), giving (matrix of n × m):
  The answer is X.
Let price be $5.
Let M be a matrix of size 2 by 2 filled with 1.
Set price to id from M.
'''
        with self.assertRaises(EnglishError):
            compile_source(assign_to_money)

        assign_to_number = '''EnglishScript 1.25.
Use the tensors library.
To work out id from X (matrix of n × m), giving (matrix of n × m):
  The answer is X.
Let count be 5.
Let M be a matrix of size 2 by 2 filled with 1.
Set count to id from M.
'''
        with self.assertRaises(EnglishError):
            compile_source(assign_to_number)

    def test_cli_entry_point_runs_generic_attention_and_refuses_mismatches(self):
        good = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v),
  giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q be a matrix of size 2 by 4 with values 1, 0, 2, -1, 0, 2, -1, 1.
Let K be a matrix of size 3 by 4 with values 1, 1, 0, 0, 0, 1, 2, -1, -1, 0, 1, 2.
Let V be a matrix of size 3 by 2 with values 2, -1, 0, 3, 4, 1.
Let Y be attention from Q, K, and V.
In every case, shape(Y) = 2 × 2.
Say Y.
'''
        bad = '''EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let Q be a matrix of size 2 by 4 filled with 1.
Let K be a matrix of size 3 by 5 filled with 1.
Let V be a matrix of size 3 by 2 filled with 1.
Let Y be attention from Q, K, and V.
'''
        with tempfile.TemporaryDirectory() as folder:
            good_path = Path(folder) / "attention.english"
            good_path.write_text(good, encoding="utf-8")
            ok = subprocess.run(
                [sys.executable, "-m", "englishscript", str(good_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(ok.stdout.strip().startswith("Tensor[2 × 2]:"))

            bad_path = Path(folder) / "bad_attention.english"
            bad_path.write_text(bad, encoding="utf-8")
            refused = subprocess.run(
                [sys.executable, "-m", "englishscript", str(bad_path)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(refused.returncode, 0)
            combined = refused.stdout + refused.stderr
            self.assertIn("d_k", combined)
            self.assertIn("4", combined)
            self.assertIn("5", combined)


if __name__ == "__main__":
    unittest.main()
