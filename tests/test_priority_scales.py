import unittest
from fractions import Fraction as F

from englishscript._objectives import solve_priorities
from englishscript.solver import ConstraintModel, LinearConstraint, Objective, VarSpec


class ExplicitObjectiveScaleTests(unittest.TestCase):
    def test_explicit_scales_make_mixed_unit_tradeoffs_comparable(self):
        model = ConstraintModel(
            vars=[VarSpec("meters", "int", F(0), F(10_000)), VarSpec("liters", "int", F(0), F(10))],
            linear=[
                LinearConstraint({"meters": F(1, 1000), "liters": F(1)}, "<=", F(10)),
                LinearConstraint({"meters": F(1, 1000), "liters": F(-1)}, "=", F(0)),
            ],
        )
        result = solve_priorities(model, [[
            (Objective("max", {"meters": F(1)}), 1, F(10_000)),
            (Objective("max", {"liters": F(1)}), 1, F(10)),
        ]])
        self.assertEqual(result.status, "optimal")
        self.assertEqual(result.assignment, {"meters": F(5_000), "liters": F(5)})
        self.assertEqual(result.objective_values, (F(1, 2),))

    def test_explicit_scale_preserves_priority_direction_and_exact_fraction(self):
        model = ConstraintModel(
            vars=[VarSpec("cost", "int", F(0), F(10)), VarSpec("quality", "int", F(0), F(10))],
            linear=[LinearConstraint({"cost": F(1), "quality": F(1)}, "<=", F(10))],
        )
        result = solve_priorities(model, [[
            (Objective("min", {"cost": F(1)}), F(1), F(5)),
            (Objective("max", {"quality": F(1)}), F(1), F(5)),
        ]])
        self.assertEqual(result.status, "optimal")
        self.assertEqual(result.assignment, {"cost": F(0), "quality": F(10)})
        self.assertEqual(result.objective_values, (F(2),))

    def test_invalid_normalization_scales_are_rejected(self):
        for scale in (0, -1, 0.5, True):
            with self.subTest(scale=scale):
                with self.assertRaises(ValueError):
                    solve_priorities(
                        ConstraintModel(vars=[VarSpec("x", "int", F(0), F(2))]),
                        [[(Objective("max", {"x": F(1)}), 1, scale)]],
                    )


if __name__ == "__main__":
    unittest.main()
