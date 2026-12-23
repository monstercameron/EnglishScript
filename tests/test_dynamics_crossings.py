import math
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript.libraries import calculus, dynamics


class SoundODECrossingTests(unittest.TestCase):
    def test_same_side_double_crossing_within_one_step_is_detected(self):
        solution = dynamics.solve_ode(
            {"x": "v", "v": "-2"},
            {"x": 0, "v": 2},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            2, 2, time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": Fraction(1, 2)},
        )
        self.assertEqual(len(solution.crossings), 2)
        self.assertEqual(solution.unresolved_crossings, ())
        times = [item.estimated_time.value for item in solution.crossings]
        self.assertAlmostEqual(times[0], 1.0 - math.sqrt(0.5), places=6)
        self.assertAlmostEqual(times[1], 1.0 + math.sqrt(0.5), places=6)

    def test_a_boundary_just_above_the_peak_is_not_crossed(self):
        solution = dynamics.solve_ode(
            {"x": "v", "v": "-2"},
            {"x": 0, "v": 2},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            2, 2, time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": Fraction(1001, 1000)},
        )
        self.assertEqual(solution.crossings, ())
        self.assertEqual(solution.unresolved_crossings, ())

    def test_exact_quadratic_tangent_is_detected_not_silently_missed(self):
        solution = dynamics.solve_ode(
            {"x": "v", "v": "-2"},
            {"x": 0, "v": 2},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            2, 2, time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": 1},
        )
        self.assertTrue(solution.crossings)
        self.assertAlmostEqual(solution.crossings[0].estimated_time.value, 1.0, places=6)

    def test_oscillator_same_side_crossings_and_miss(self):
        hit = dynamics.solve_ode(
            {"x": "v", "v": "-x"},
            {"x": 0, "v": 1},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            3.14, Fraction(1, 5), time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": Fraction(1, 2)},
        )
        self.assertEqual(len(hit.crossings), 2)
        self.assertEqual(hit.unresolved_crossings, ())
        self.assertAlmostEqual(hit.crossings[0].estimated_time.value, math.pi / 6, places=4)
        self.assertAlmostEqual(hit.crossings[1].estimated_time.value, 5 * math.pi / 6, places=4)

        miss = dynamics.solve_ode(
            {"x": "v", "v": "-x"},
            {"x": 0, "v": 1},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            3.14, Fraction(1, 5), time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": Fraction(3, 2)},
        )
        self.assertEqual(miss.crossings, ())
        self.assertEqual(miss.unresolved_crossings, ())

    def test_a_grazing_touch_is_reported_rather_than_missed(self):
        solution = dynamics.solve_ode(
            {"x": "v", "v": "-x"},
            {"x": 0, "v": 1},
            {"x": calculus.DIMENSIONLESS, "v": calculus.DIMENSIONLESS},
            3.14, Fraction(1, 5), time_dimension=calculus.DIMENSIONLESS,
            crossings={"x": 1},
        )
        self.assertTrue(solution.crossings or solution.unresolved_crossings)
        if solution.unresolved_crossings:
            self.assertTrue(any(
                item.before.value <= math.pi / 2 <= item.after.value
                for item in solution.unresolved_crossings
            ))

    def test_the_question_checks_dimensions_and_refuses_an_unclear_answer(self):
        source = '''Use the dynamics library.
If the simulated boundary crossing of 0.5 metres from 0 metres with 2 metres per second under "-2 * metre / second ^ 2" over 2 seconds at 2 seconds is yes:
  Say "quadratic crossed".
If the simulated boundary crossing of 1.001 metres from 0 metres with 2 metres per second under "-2 * metre / second ^ 2" over 2 seconds at 2 seconds is no:
  Say "near-miss ruled out".
If the simulated boundary crossing of 0.5 metres from 0 metres with 1 metre per second under "-position / second ^ 2" over 3.14 seconds at 0.2 seconds is yes:
  Say "oscillator crossed".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["quadratic crossed", "near-miss ruled out", "oscillator crossed"])

        with self.assertRaisesRegex(EnglishError, r"needs dimensions length time\^-2"):
            compile_source('''Use the dynamics library.
Let hit be the simulated boundary crossing of 0.5 metres from 0 metres with 1 metre per second under "-position" over 1 second at 0.2 seconds.
''').run(out=lambda _: None)

        with self.assertRaisesRegex(EnglishError, "could not be ruled out"):
            compile_source('''Use the dynamics library.
Let hit be the simulated boundary crossing of 1 metre from 0 metres with 1 metre per second under "-position / second ^ 2" over 3.14 seconds at 0.2 seconds.
''').run(out=lambda _: None)


if __name__ == "__main__":
    unittest.main()
