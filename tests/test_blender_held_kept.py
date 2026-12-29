"""A "Try:" or a race that waits still works out kept values after the wait, and applies approximate values."""

import unittest

from englishscript import compile_source

BOXES = '''Use structured English.
A box has a size (number) and a tier (number).
Keep each box's tier as its size * 2.
There is a box called B whose size is 1 and whose tier is 2.
There is a box called C whose size is 1 and whose tier is 2.
Meanwhile:
  Wait for 9 seconds.
'''
CAR = '''Use the dynamics library.
A vehicle has a position (approximate length).
There is a vehicle called Car whose position is 0 metres.
An order has a total (number).
An order's total may never increase.
Meanwhile:
  Wait for 9 seconds.
'''


def ran(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


class HeldKept(unittest.TestCase):
    def test_a_kept_value_is_worked_out_again_after_a_wait_in_a_try(self):
        said = ran(BOXES + '''Try:
  Set B's size to 5.
  Wait for 1 second.
  Say B's tier.
  Set C's size to B's tier.
If that fails:
  Say "failed".
Say C's size.
Say C's tier.
''')
        self.assertEqual(said, ["10", "10", "20"])

    def test_a_try_that_waits_until_a_kept_value_goes_on(self):
        said = ran(BOXES + '''Try:
  Set B's size to 5.
  Wait until B's tier is 10.
  Say "seen".
If that fails:
  Say "failed".
''')
        self.assertEqual(said, ["seen"])

    def test_a_dropped_try_leaves_the_kept_value_as_it_was(self):
        said = ran(BOXES + '''Try:
  Set B's size to 5.
  Wait for 1 second.
  Fail because "no".
If that fails:
  Say "failed".
Say B's tier.
''')
        self.assertEqual(said, ["failed", "2"])

    def test_approximate_values_are_applied(self):
        said = ran(CAR + '''Try:
  Set Car's position to 25 metres.
  Wait for 1 second.
If that fails:
  Say "failed".
Say "end".
If Car's position is at least 24 metres:
  Say "moved".
''')
        self.assertEqual(said, ["end", "moved"])


class HeldSettled(unittest.TestCase):
    COUNTED = '''Use structured English.
A box has a size (number) and a count (number).
There is a box called B whose size is 1 and whose count is 0.
Whenever everything has settled:
  Add 1 to B's count.
Meanwhile:
  Wait for 9 seconds.
Try:
  Add 1 to B's size.
  Wait for 1 second.
'''
    AFTER = '''If that fails:
  Say "failed".
Say "{B's size} {B's count}".
'''

    def test_a_dropped_try_settles_nothing(self):
        said = ran(self.COUNTED + '  Fail because "no".\n' + self.AFTER)
        self.assertEqual(said, ["failed", "1 0"])

    def test_an_applied_try_settles_once(self):
        said = ran(self.COUNTED + '  Add 1 to B\'s size.\n  Wait for 1 second.\n' + self.AFTER)
        self.assertEqual(said, ["3 1"])

    def test_a_try_that_changes_nothing_settles_nothing(self):
        said = ran('''Use structured English.
Whenever everything has settled:
  Say "settled".
Meanwhile:
  Wait for 9 seconds.
Try:
  Say "x".
  Wait for 1 second.
If that fails:
  Say "failed".
Say "end".
''')
        self.assertEqual(said, ["x", "end"])


class HeldDeadlines(unittest.TestCase):
    OWED = '''Use structured English.
A party has a title (text) and a late (number).
There is a party called Store whose title is "Shop" and whose late is 0.
There is a party called Alice whose title is "Alice" and whose late is 0.
Whenever an obligation becomes overdue:
  Add 1 to Store's late.
Meanwhile:
  Wait for 9 days.
Try:
  Store owes Alice a delivery for Alice within 5 days.
  Wait for 6 days.
'''
    AFTER = '''If that fails:
  Say "failed".
Say Store's late.
'''

    def test_one_made_and_due_inside_a_try_is_noticed_once(self):
        self.assertEqual(ran(self.OWED + '  Say Store\'s late.\n' + self.AFTER), ["1", "1"])
        self.assertEqual(ran(self.OWED + self.AFTER), ["1"])

    def test_one_in_a_dropped_try_is_forgotten(self):
        self.assertEqual(ran(self.OWED + '  Fail because "no".\n' + self.AFTER + "Wait for 9 days.\nSay Store's late.\n"),
                         ["failed", "0", "0"])


if __name__ == "__main__":
    unittest.main()
