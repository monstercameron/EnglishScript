import unittest
from fractions import Fraction as F

from englishscript._objectives import solve_priorities
from englishscript.solver import ConstraintModel, LinearConstraint, Objective, VarSpec


class ObjectiveSolverTests(unittest.TestCase):
    def model(self):
        return ConstraintModel(
            vars=[VarSpec("x", "int", F(0), F(10)), VarSpec("y", "int", F(0), F(10))],
            linear=[LinearConstraint({"x": F(1), "y": F(1)}, "<=", F(10))],
        )

    def test_weighted_scores_respect_hard_constraints(self):
        result = solve_priorities(self.model(), [[
            (Objective("max", {"x": F(1)}), F(2)),
            (Objective("max", {"y": F(1)}), F(1)),
        ]])
        self.assertEqual(result.status, "optimal")
        self.assertEqual(result.assignment, {"x": F(10), "y": F(0)})
        self.assertEqual(result.objective_values, (F(2, 3),))

    def test_lexicographic_tiers_use_previous_feasible_optima(self):
        result = solve_priorities(self.model(), [
            [(Objective("max", {"x": F(1)}), F(1))],
            [(Objective("max", {"y": F(1)}), F(1))],
        ])
        self.assertEqual(result.assignment, {"x": F(10), "y": F(0)})
        self.assertEqual(result.objective_values, (F(1), F(0)))

    def test_tie_break_and_constant_metric(self):
        result = solve_priorities(self.model(), [[
            (Objective("max", {"x": F(1), "y": F(1)}), F(1)),
            (Objective("min", {}, F(5)), F(1)),
        ]])
        self.assertEqual(result.assignment, {"x": F(0), "y": F(10)})
        self.assertEqual(result.objective_values, (F(1, 2),))

    def test_infeasible_and_budget_are_not_reported_as_optimal(self):
        model = self.model()
        model.linear.append(LinearConstraint({"x": F(1)}, ">=", F(20)))
        self.assertEqual(solve_priorities(model, [[(Objective("max", {"x": F(1)}), 1)]]).status, "infeasible")
        self.assertEqual(solve_priorities(self.model(), [[(Objective("max", {"x": F(1)}), 1)]], max_steps=1).status, "limit")

    def test_unsupported_values_are_rejected(self):
        for objective, weight in [(Objective("max", {"x": F(1)}, eval_fn=lambda _: 1), 1),
                                  (Objective("max", {"z": F(1)}), 1),
                                  (Objective("max", {"x": F(1)}), 0),
                                  (Objective("max", {"x": F(1)}), 0.5)]:
            with self.subTest(objective=objective, weight=weight):
                with self.assertRaises(ValueError):
                    solve_priorities(self.model(), [[(objective, weight)]])


if __name__ == "__main__":
    unittest.main()
