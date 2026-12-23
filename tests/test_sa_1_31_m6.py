import unittest

from englishscript import EnglishError, prove_source, run_source


def _run(source, **kwargs):
    out = []
    run_source(source, out=out.append, **kwargs)
    return out


class TestM6OptimizationAsMathematicalProgramming(unittest.TestCase):
    def test_spec_integer_program_in_math_and_plain_english(self):
        math_source = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ where:",
            "  3x + 2y ≤ 120.",
            "  2x + 4y ≤ 160.",
            "Maximize 50x + 40y.",
            "If none exists:",
            '  Fail because "No feasible production plan.".',
            'Say "x = {x}, y = {y}.".',
        ])
        plain_source = "\n".join([
            "EnglishScript 1.31.",
            "Find whole numbers x and y at least 0 where:",
            "  3 * x + 2 * y is at most 120.",
            "  2 * x + 4 * y is at most 160.",
            "Maximize 50 * x + 40 * y.",
            "If none exists:",
            '  Fail because "No feasible production plan.".',
            'Say "x = {x}, y = {y}.".',
        ])
        self.assertEqual(_run(math_source), ["x = 20, y = 30."])
        self.assertEqual(_run(plain_source), ["x = 20, y = 30."])

    def test_ascii_domains_and_individually_declared_integer_domains(self):
        src_nat = "\n".join([
            "EnglishScript 1.31.",
            "Find x in Nat where:",
            "  x is at most 4.",
            "Minimize x.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        self.assertEqual(_run(src_nat), ["1"])

        src_mixed = "\n".join([
            "EnglishScript 1.31.",
            "Find x ∈ Nat0 and y ∈ Int where:",
            "  x is 1.",
            "  y is -2.",
            "Maximize x + y.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
            "Say y.",
        ])
        self.assertEqual(_run(src_mixed), ["1", "-2"])

    def test_rational_linear_program_uses_exact_optimum(self):
        src = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℚ where:",
            "  x + y is at most 3.",
            "  x is at most 2.",
            "  y is at most 2.",
            "Maximize x + y.",
            "If none exists:",
            '  Fail because "none".',
            "Say x + y.",
        ])
        self.assertEqual(_run(src), ["3"])

        minimize = "\n".join([
            "EnglishScript 1.31.",
            "Find q ∈ ℚ where:",
            "  q is at least -2.",
            "  q is at most 4.",
            "Minimize q.",
            "If none exists:",
            '  Fail because "none".',
            "Say q.",
        ])
        self.assertEqual(_run(minimize), ["-2"])

    def test_m6_constraints_are_available_to_system_three(self):
        src = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ where:",
            "  3x + 2y is at most 120.",
            "  2x + 4y is at most 160.",
            "Maximize 50x + 40y.",
            "If none exists:",
            '  Fail because "No feasible plan.".',
            "In every case, 3 * x + 2 * y is at most 120.",
            "In every case, 2 * x + 4 * y is at most 160.",
        ])
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(result.status == "holds" for result in results),
                        [(result.status, result.message) for result in results])

    def test_infeasible_find_uses_none_branch(self):
        src = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ where:",
            "  x is at least 2.",
            "  x is at most 1.",
            "  y is 0.",
            "Maximize x + y.",
            "If none exists:",
            '  Say "No plan.".',
        ])
        self.assertEqual(_run(src), ["No plan."])

    def test_refuses_nonlinear_constraints_objectives_and_open_rat_optimum(self):
        nonlinear_constraint = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ where:",
            "  x * y is at most 10.",
            "Maximize x + y.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as constraint_error:
            _run(nonlinear_constraint)
        self.assertIn("multiplying two unknown decision values", constraint_error.exception.message)

        nonlinear_objective = "\n".join([
            "EnglishScript 1.31.",
            "Find x ∈ ℕ₀ where:",
            "  x is at most 10.",
            "Maximize x * x.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as objective_error:
            _run(nonlinear_objective)
        self.assertIn("multiplying two unknown decision values", objective_error.exception.message)

        open_rat = "\n".join([
            "EnglishScript 1.31.",
            "Find x ∈ ℚ where:",
            "  x is less than 5.",
            "Maximize x.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as open_error:
            _run(open_rat)
        self.assertIn("continuous range cannot use strict", open_error.exception.message)

    def test_unbounded_objective_and_deterministic_budget_are_recoverable(self):
        unbounded = "\n".join([
            "EnglishScript 1.31.",
            "Find x in Nat0 where:",
            "  x is at least 0.",
            "Maximize x.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as unbounded_error:
            _run(unbounded)
        self.assertIn("no finite best value", unbounded_error.exception.message)
        self.assertTrue(unbounded_error.exception.recoverable)

        budget = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ within 1 step where:",
            "  3x + 2y is at most 120.",
            "  2x + 4y is at most 160.",
            "Maximize 50x + 40y.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as budget_error:
            _run(budget)
        self.assertIn("reached its limit of 1 step", budget_error.exception.message)
        self.assertTrue(budget_error.exception.recoverable)

        aggregate_budget = "\n".join([
            "EnglishScript 1.31.",
            "Find x, y ∈ ℕ₀ within 1 step where:",
            "  x + y is at most 1.",
            "Maximize x + y.",
            "If none exists:",
            '  Fail because "none".',
        ])
        with self.assertRaises(EnglishError) as aggregate_error:
            _run(aggregate_budget)
        self.assertIn("reached its limit of 1 step", aggregate_error.exception.message)
        self.assertTrue(aggregate_error.exception.recoverable)

    def test_multi_variable_search_requires_an_exhaustive_none_branch(self):
        src = "\n".join([
            "EnglishScript 1.31.",
            "Let goal be 3.",
            "Find x, y ∈ ℕ₀ where:",
            "  x + y is goal.",
            "Maximize x + y.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(src)
        self.assertIn('needs an "If none exists:" block', ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
