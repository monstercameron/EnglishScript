import unittest

from englishscript import EnglishError, compile_source, prove_source


class FindStaticFeasibilityTests(unittest.TestCase):
    def test_literal_equalities_prove_a_singleton_find_without_a_none_branch(self):
        source = '''EnglishScript 1.31.
Find x, y ∈ ℕ₀ where:
  x is 1.
  y is 1.
  x + y is 2.
Maximize x + y.
Say "{x}, {y}".
'''
        program = compile_source(source)
        bindings = [program.compiler.globals.names[name] for name in ("x", "y")]
        self.assertEqual([binding.type for binding in bindings], ["number", "number"])
        lines = []
        program.run(out=lines.append)
        self.assertEqual(lines, ["1, 1"])

    def test_conflicting_fixed_values_do_not_prove_feasibility(self):
        source = '''EnglishScript 1.31.
Find x, y ∈ ℕ₀ where:
  x is 1.
  x is 2.
  y is 0.
Maximize x + y.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('needs an "If none exists:" block', caught.exception.message)

    def test_equalities_cannot_bypass_a_refined_domain(self):
        source = '''EnglishScript 1.31.
A quantity is a whole number between 1 and 5.
Find an x (quantity) and a y (quantity) where:
  x is 8.
  y is 2.
Maximize x + y.
'''
        with self.assertRaisesRegex(EnglishError, 'needs an "If none exists:" block'):
            compile_source(source)

    def test_dynamic_requirements_do_not_qualify_as_static_proofs(self):
        source = '''EnglishScript 1.31.
Let target be 1.
Find x, y ∈ ℕ₀ where:
  x is target.
  y is 1.
Maximize x + y.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('needs an "If none exists:" block', caught.exception.message)

    def test_dynamic_objectives_do_not_qualify_as_static_attainment_proofs(self):
        source = '''EnglishScript 1.31.
Let weight be 1.
Find x, y ∈ ℕ₀ where:
  x is 1.
  y is 1.
Maximize x + weight * y.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('needs an "If none exists:" block', caught.exception.message)

    def test_a_search_with_written_numbers_is_solved_before_running(self):
        source = '''EnglishScript 1.31.
Find x, y ∈ ℕ₀ where:
  x + y is at most 3.
Maximize x + 2 * y.
Say "{x}, {y}".
In every case, x + y is at most 3.
'''
        lines = []
        compile_source(source).run(lines.append)
        self.assertEqual(lines, ["0, 3"])
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds"])

    def test_a_search_without_a_best_or_any_value_needs_a_none_branch(self):
        for rules in ("  x is at least y.\n", "  x + y is at least 10.\n  x + y is at most 9.\n",
                      "  2 * x is 7.\n  y is 1.\n"):
            with self.subTest(rules=rules), self.assertRaisesRegex(EnglishError, 'needs an "If none exists:" block'):
                compile_source("EnglishScript 1.31.\nFind x, y ∈ ℕ₀ where:\n" + rules + "Maximize x + y.\n")


if __name__ == "__main__":
    unittest.main()
