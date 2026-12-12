import math
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._real import RealValue
from englishscript.libraries import calculus, dynamics


LENGTH = calculus.QuantityType((("length", 1),))
SPEED = calculus.QuantityType((("length", 1), ("time", -1)))
DIMENSIONLESS = calculus.DIMENSIONLESS
TIME = dynamics.TIME


class DynamicsODETests(unittest.TestCase):
    def test_rk4_solves_a_typed_exponential_state(self):
        solution = dynamics.solve_ode(
            {"population": "population / period", "period": "0"},
            {"population": 1, "period": 1},
            {"population": DIMENSIONLESS, "period": TIME},
            1, Fraction(1, 20),
        )
        self.assertAlmostEqual(solution.states[-1]["population"].value, math.e, places=6)
        self.assertEqual(solution.states[-1]["period"].value, 1)
        self.assertIsInstance(solution.states[-1]["population"], RealValue)
        self.assertEqual(solution.method, "RK4")
        self.assertEqual(len(solution.times), 21)

    def test_coupled_oscillator_preserves_dimensions_and_converges(self):
        equations = {"position": "velocity", "velocity": "-position / (period ^ 2)", "period": "0"}
        initial = {"position": 1, "velocity": 0, "period": 1}
        dimensions = {"position": LENGTH, "velocity": SPEED, "period": TIME}
        coarse = dynamics.solve_ode(equations, initial, dimensions, 1, Fraction(1, 10))
        fine = dynamics.solve_ode(equations, initial, dimensions, 1, Fraction(1, 20))
        expected = math.cos(1)
        self.assertLess(abs(fine.states[-1]["position"].value - expected),
                        abs(coarse.states[-1]["position"].value - expected))
        self.assertAlmostEqual(fine.states[-1]["position"].value, expected, places=6)
        self.assertAlmostEqual(fine.states[-1]["velocity"].value, -math.sin(1), places=6)

    def test_dimension_mismatch_is_refused_before_integration(self):
        with self.assertRaisesRegex(ValueError, r"derivative of .position. needs dimensions length time\^-1"):
            dynamics.solve_ode({"position": "position"}, {"position": 1}, {"position": LENGTH}, 1, 0.1)

    def test_rk4_reports_a_sampled_crossing_as_an_estimate(self):
        solution = dynamics.solve_ode(
            {"position": "velocity", "velocity": "0"},
            {"position": 0, "velocity": 1},
            {"position": DIMENSIONLESS, "velocity": DIMENSIONLESS},
            1, Fraction(1, 5), time_dimension=DIMENSIONLESS,
            crossings={"position": Fraction(1, 4)},
        )
        self.assertEqual(len(solution.crossings), 1)
        crossing = solution.crossings[0]
        self.assertEqual((crossing.before.value, crossing.after.value), (0.2, 0.4))
        self.assertAlmostEqual(crossing.estimated_time.value, 0.25)

    def test_crossing_search_reports_only_sampled_brackets(self):
        solution = dynamics.solve_ode(
            {"x": "1"}, {"x": 0}, {"x": DIMENSIONLESS}, 1, Fraction(1, 4),
            time_dimension=DIMENSIONLESS, crossings={"x": Fraction(2)},
        )
        self.assertEqual(solution.crossings, ())

    def test_solver_bounds_duration_step_count_and_finite_values(self):
        with self.assertRaisesRegex(EnglishError, "cannot exceed 24 hours"):
            dynamics.solve_ode({"x": "0"}, {"x": 0}, {"x": TIME}, 86401, 1)
        with self.assertRaisesRegex(EnglishError, "step must be greater than zero"):
            dynamics.solve_ode({"x": "0"}, {"x": 0}, {"x": TIME}, 1, 0)
        with self.assertRaisesRegex(EnglishError, "at most 100000 steps"):
            dynamics.solve_ode({"x": "0"}, {"x": 0}, {"x": TIME}, 1, Fraction(1, 100001))

    def test_nonfinite_rate_is_a_recoverable_run_problem(self):
        with self.assertRaisesRegex(EnglishError, "could not be evaluated"):
            dynamics.solve_ode(
                {"x": "exp(x)"}, {"x": 100}, {"x": DIMENSIONLESS}, 1, 1,
                time_dimension=DIMENSIONLESS,
            )

    def test_invalid_state_maps_and_unknown_method_are_refused(self):
        with self.assertRaisesRegex(ValueError, "same states"):
            dynamics.solve_ode({"x": "0"}, {"y": 0}, {"x": DIMENSIONLESS}, 1, 0.1)
        with self.assertRaisesRegex(ValueError, "only .RK4."):
            dynamics.solve_ode({"x": "0"}, {"x": 0}, {"x": DIMENSIONLESS}, 1, 0.1, method="Euler")

    def test_equation_text_produces_reusable_real_results_in_englishscript(self):
        program = compile_source('''EnglishScript 1.24.
Use the dynamics library.
Use the calculus library.
Let growth be the simulated value of "state / duration" for "state" from 1 over 1 second at 0.1 seconds.
Let decay be the simulated value of "-state / duration" for "state" from 1 over 1 second at 0.1 seconds.
Let combined be growth + decay.
Say "{the growth}; {the decay}; {the combined}".
''')
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["2.718279744135166; 0.3678797744124984; 3.0861595185476642"])

    def test_scalar_ode_wrapper_checks_input_units(self):
        with self.assertRaisesRegex(EnglishError, "wants a starting value"):
            compile_source('''EnglishScript 1.24.
Use the dynamics library.
Use the calculus library.
Let path be the simulated value of "state / duration" for "state" from 1 metre over 1 second at 0.1 seconds.
''')

    def test_scalar_ode_rejects_a_rate_with_wrong_units(self):
        program = compile_source('''EnglishScript 1.24.
Use the calculus library.
Let final value be the simulated value of "state" for "state" from 1 over 1 second at 0.1 seconds.
''')
        with self.assertRaisesRegex(EnglishError, r"needs dimensions time\^-1"):
            program.run(out=lambda _: None)


if __name__ == "__main__":
    unittest.main()
