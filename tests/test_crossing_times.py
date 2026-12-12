import math
import unittest

from englishscript.libraries import calculus, dynamics


DIMENSIONLESS = calculus.DIMENSIONLESS
TIME = dynamics.TIME


class DynamicsCrossingLocalizationTests(unittest.TestCase):
    def test_descending_dimensional_crossing_is_refined_within_accepted_step(self):
        solution = dynamics.solve_ode(
            {"position": "-position / period", "period": "0"},
            {"position": 1, "period": 1},
            {"position": DIMENSIONLESS, "period": TIME},
            1, 1,
            crossings={"position": 0.5},
        )

        self.assertEqual(len(solution.crossings), 1)
        crossing = solution.crossings[0]
        self.assertLess(abs(crossing.estimated_time.value - math.log(2)), 0.01)
        chord_time = (0.5 - 1.0) / (solution.states[-1]["position"].value - 1.0)
        self.assertLess(abs(crossing.estimated_time.value - math.log(2)), abs(chord_time - math.log(2)))
        self.assertLess(crossing.before.value, crossing.estimated_time.value)
        self.assertGreater(crossing.after.value, crossing.estimated_time.value)
        self.assertLess(solution.states[-1]["position"].value, 0.5)

    def test_ascending_dimensional_crossing_is_refined_within_accepted_step(self):
        solution = dynamics.solve_ode(
            {"position": "position / period", "period": "0"},
            {"position": 0.25, "period": 1},
            {"position": DIMENSIONLESS, "period": TIME},
            1, 1,
            crossings={"position": 0.5},
        )

        self.assertEqual(len(solution.crossings), 1)
        crossing = solution.crossings[0]
        self.assertLess(abs(crossing.estimated_time.value - math.log(2)), 0.01)
        chord_time = (0.5 - 0.25) / (solution.states[-1]["position"].value - 0.25)
        self.assertLess(abs(crossing.estimated_time.value - math.log(2)), abs(chord_time - math.log(2)))
        self.assertLess(crossing.before.value, crossing.estimated_time.value)
        self.assertGreater(crossing.after.value, crossing.estimated_time.value)
        self.assertGreater(solution.states[-1]["position"].value, 0.5)


if __name__ == "__main__":
    unittest.main()
