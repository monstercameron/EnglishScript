import unittest

from englishscript._temporal import check_bounded_eventually


class TemporalCounterexampleTests(unittest.TestCase):
    def test_shortest_counterexample_prefers_a_nearby_deadlock_to_a_long_cycle(self):
        edges = {
            "start": ("short_deadlock", "toward_cycle"),
            "short_deadlock": (),
            "toward_cycle": ("cycle_a",),
            "cycle_a": ("cycle_b",),
            "cycle_b": ("cycle_a",),
        }
        result = check_bounded_eventually(("start",), edges.__getitem__, lambda state: state == "goal")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("start", "short_deadlock"))
        self.assertEqual(result.cycle, ())
        self.assertIn("stop before", result.reason)

    def test_stuttering_counterexample_is_a_one_step_fairness_free_lasso(self):
        edges = {"waiting": ("waiting",)}
        result = check_bounded_eventually(("waiting",), edges.__getitem__, lambda state: state == "done")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("waiting",))
        self.assertEqual(result.cycle, ("waiting", "waiting"))
        self.assertIn("no fairness assumptions", result.reason)

    def test_finite_bound_cutoff_remains_unknown_not_a_fairness_claim(self):
        edges = {"one": ("two",), "two": ("three",), "three": ()}
        result = check_bounded_eventually(("one",), edges.__getitem__, lambda state: state == "goal", max_steps=1)
        self.assertEqual(result.status, "unknown")
        self.assertIn("step limit", result.reason)
        self.assertNotIn("fairness", result.reason)

    def test_cycle_witness_beyond_the_bound_remains_unknown(self):
        edges = {"start": ("a", "b"), "a": ("b",), "b": ("a",)}
        result = check_bounded_eventually(("start",), edges.__getitem__, lambda state: state == "done", max_steps=2)
        self.assertEqual(result.status, "unknown")
        self.assertIn("step limit", result.reason)

    def test_shortest_non_stuttering_cycle_is_reported_as_a_closed_lasso(self):
        edges = {"start": ("a",), "a": ("b",), "b": ("a",)}
        result = check_bounded_eventually(("start",), edges.__getitem__, lambda state: state == "done")
        self.assertEqual(result.status, "disproved")
        self.assertEqual(result.trace, ("start", "a"))
        self.assertEqual(result.cycle, ("a", "b", "a"))


if __name__ == "__main__":
    unittest.main()
