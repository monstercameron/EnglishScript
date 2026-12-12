import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from englishscript import _priority_syntax as priorities
from englishscript import EnglishError, compile_source
from englishscript.lexer import read_source


class PrioritySyntax(unittest.TestCase):
    def line(self, source):
        return read_source(source)[0]

    def test_named_hard_and_weighted_tier_headers(self):
        hard = self.line("Priority legal capacity (must hold):\n  Let x be 1.")
        weighted = self.line("Priority customer service (weighted):\n  Minimize x (weight 2).")

        self.assertTrue(priorities.is_priority_header(hard))
        self.assertEqual(priorities.parse_priority_header(hard), ("legal capacity", "hard"))
        self.assertTrue(priorities.is_priority_header(weighted))
        self.assertEqual(priorities.parse_priority_header(weighted), ("customer service", "weighted"))

    def test_weighted_objective_extracts_direction_exact_weight_and_expression(self):
        line = self.line("Minimize total delivery time (weight 2,500).")

        direction, weight, expression_tokens = priorities.parse_weighted_objective(line)

        self.assertEqual(direction, "min")
        self.assertEqual(weight, Fraction(2500))
        self.assertEqual([token.text for token in expression_tokens], ["total", "delivery", "time", ""])

    def test_weighted_objective_requires_a_positive_weight(self):
        line = self.line("Maximize service score (weight 0).")

        with self.assertRaisesRegex(ValueError, "greater than zero"):
            priorities.parse_weighted_objective(line)

    def test_unweighted_objective_is_not_misclassified(self):
        line = self.line("Minimize total delivery time.")

        self.assertFalse(priorities.is_weighted_objective_line(line))

    def run_source(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def test_hard_priority_cannot_be_traded_for_a_weighted_objective(self):
        output = self.run_source('''Find a quantity (whole number between 0 and 10) where:
  Priority policy limit (must hold):
    The quantity is at most 4.
  Priority service (weighted):
    Maximize the quantity (weight 2).
Say the quantity.''')

        self.assertEqual(output, ["4"])

    def test_weighted_priority_tiers_are_lexicographic(self):
        output = self.run_source('''Find an x (whole number between 0 and 10) and a y (whole number between 0 and 10) where:
  x + y is 10.
  Priority first (weighted):
    Maximize x (weight 1).
  Priority second (weighted):
    Maximize y (weight 1).
If none exists:
  Say "none".
Say x.
Say y.''')

        self.assertEqual(output, ["10", "0"])

    def test_duplicate_priority_names_are_rejected(self):
        with self.assertRaisesRegex(EnglishError, "named more than once"):
            compile_source('''Find an x (whole number between 0 and 10) where:
  Priority service (weighted):
    Maximize x (weight 1).
  Priority SERVICE (weighted):
    Maximize x (weight 1).''')

    def test_strict_inequality_on_continuous_weighted_find_is_rejected(self):
        with self.assertRaisesRegex(EnglishError, "continuous range"):
            compile_source('''EnglishScript 1.10.
Find an x (number between 0 and 10) where:
  x is less than 5.
  Priority service (weighted):
    Maximize x (weight 1).''')

    def test_guidance_cannot_be_silently_ignored_with_weighted_priorities(self):
        source = '''EnglishScript 1.25.
Find x, y ∈ ℕ₀ where:
  x + y ≤ 6.
  Priority service (weighted):
    Maximize 3x + 2y (weight 1).
Guided by a judge estimating "which next value has more promise",
  using at most 2 judge calls.
If none exists:
  Fail because "No solution.".
Say "{x}, {y}.".'''

        with self.assertRaisesRegex(EnglishError, "cannot be combined with weighted priorities"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
