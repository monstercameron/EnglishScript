"""A run that falls behind the clock still goes on in the order in which things came due."""
import time
import unittest
from unittest import mock

from englishscript import compile_source


def run_late(source):
    said = []
    sleep = time.sleep
    with mock.patch("englishscript.runtime.time.sleep", lambda seconds: sleep(seconds + 0.05)):
        compile_source(source).run(said.append)
    return said


class LateStrandTests(unittest.TestCase):
    def test_waits_end_in_the_order_in_which_they_came_due(self):
        self.assertEqual(["1", "2"], run_late(
            "Let delays be a list of 2 and 1.\n"
            "For each delay in delays at the same time:\n"
            "  Wait for the delay * 10 milliseconds.\n"
            "  Say the delay.\n"))

    def test_a_wait_that_ends_before_the_limit_is_in_time(self):
        self.assertEqual(["in time"], run_late(
            "Try within 30 milliseconds:\n"
            "  Wait for 10 milliseconds.\n"
            '  Say "in time".\n'
            "If that fails:\n"
            '  Say "too late".\n'))

    def test_a_wait_that_ends_after_the_limit_is_too_late(self):
        self.assertEqual(["too late"], run_late(
            "Try within 10 milliseconds:\n"
            "  Wait for 30 milliseconds.\n"
            '  Say "in time".\n'
            "If that fails:\n"
            '  Say "too late".\n'))


if __name__ == "__main__":
    unittest.main()
