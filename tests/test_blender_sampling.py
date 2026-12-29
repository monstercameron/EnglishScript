import unittest

from englishscript.describe import semantic_diff


COUNT_DOWN = """To work out the descent (number) of a start (number):
  Let n be the start.
  Let the steps be 0.
  While n is not 0:
    Subtract 1 from n.
    Add 1 to the steps.
  The answer is the steps.
Say the descent of 3.
"""

SQUARING = """To work out the tower (number) of a start (number):
  Let n be the start.
  Repeat 100 times:
    Set n to n * n + 2.
  The answer is n.
Say "ready".
"""

GUARDED = """To work out the descent (number) of a start (number):
  This value works only when the start is 0.
  Let n be the start.
  While n is not 0:
    Subtract 1 from n.
  The answer is n.
Say the descent of 0.
"""


def compared(old, new=None):
    report = semantic_diff(old, old if new is None else new)
    return report, report["compared"][0]


class SamplingLimitTests(unittest.TestCase):
    def test_a_loop_that_never_ends_is_left_out_of_the_comparison(self):
        _, item = compared(COUNT_DOWN)
        self.assertEqual(item["status"], "no_difference_found")
        self.assertGreater(item["stopped_runs"], 0)
        self.assertIn("not compared (stopped after 10,000 steps when start is", item["note"])
        self.assertLess(item["comparable_runs"], item["samples_run"])

    def test_the_same_cases_stop_every_time(self):
        self.assertEqual(compared(COUNT_DOWN)[1]["note"], compared(COUNT_DOWN)[1]["note"])

    def test_a_number_that_doubles_in_length_is_stopped(self):
        _, item = compared(SQUARING)
        self.assertEqual(item["status"], "inconclusive")
        self.assertIn("a number passed 10,000 bits", item["note"])

    def test_a_version_that_stops_is_never_called_equivalent(self):
        report, item = compared(COUNT_DOWN, COUNT_DOWN.replace("Add 1 to the steps.", "Add 2 to the steps."))
        self.assertNotEqual(item["status"], "equivalent")
        self.assertNotEqual(report["verdict"], "equivalent")
        report, _ = compared(COUNT_DOWN, COUNT_DOWN.replace("While n is not 0:", "While n is not 0.5:"))
        self.assertNotEqual(report["verdict"], "equivalent")

    def test_inputs_outside_a_precondition_are_not_run(self):
        _, item = compared(GUARDED)
        self.assertEqual(item.get("stopped_runs", 0), 0)


if __name__ == "__main__":
    unittest.main()
