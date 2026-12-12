import unittest

from englishscript import EnglishError, compile_source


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

    def test_a_feasible_non_singleton_still_needs_a_none_branch(self):
        source = '''EnglishScript 1.31.
Find x, y ∈ ℕ₀ where:
  x + y is 3.
Maximize x + y.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('needs an "If none exists:" block', caught.exception.message)


if __name__ == "__main__":
    unittest.main()
