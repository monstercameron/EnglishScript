import unittest

from englishscript import EnglishError, compile_source, prove_source


class RealProofSoundnessTests(unittest.TestCase):
    def test_large_exact_integer_comparison_remains_exact_and_provable(self):
        source = '''EnglishScript 1.24.
Let amount be 100000000000000000.
In every case, amount is less than 100000000000000001.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        self.assertFalse(results[0].uses_real)

    def test_real_to_real_bounds_can_use_a_sound_path_assumption(self):
        source = '''EnglishScript 1.24.
To compare a value (real) with a limit (real):
  This verb works only when the value is at least the limit.
  In every case, the value is at least the limit.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        self.assertTrue(results[0].uses_real)

    def test_a_real_that_holds_a_whole_number_is_compared_with_an_exact_number_as_it_runs(self):
        source = '''EnglishScript 1.24.
Let amount (real) be 100000000000000000.
In every case, amount is less than 100000000000000001.
If amount is less than 100000000000000001:
  Say "yes".
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        self.assertTrue(results[0].uses_real)
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["yes"])

    def test_real_arithmetic_is_not_simplified_as_exact_rational_math(self):
        source = '''EnglishScript 1.24.
Let amount (real) be 100000000000000000.
Let limit (real) be 100000000000000016.
In every case, amount plus 1 is less than limit.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"])
        self.assertTrue(results[0].uses_real)
        self.assertIn("real arithmetic rounds at runtime", results[0].message)

    def test_large_mixed_comparison_uses_runtime_behavior(self):
        source = '''EnglishScript 1.24.
Let amount (real) be 100000000000000000.
If amount is less than 100000000000000001:
  Say "less".
Otherwise:
  Say "not less".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["less"])


if __name__ == "__main__":
    unittest.main()
