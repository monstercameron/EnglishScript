"""Strands started inside a "Try:" that holds its changes keep theirs with it, and lose them with it."""

import unittest

from englishscript import compile_source

WORLD = '''A jar has a total (money) and a cap (money).
A jar's total is never more than the jar's cap.
There is a jar called Main whose total is $0 and whose cap is $100.
There is a jar called Side whose total is $0 and whose cap is $100.
To refill:
  This verb spends $10.
  Add $6 to Main's total.
To trickle:
  Add $2 to Side's total.
To rest:
  Wait for 1 second.
To rest long:
  Wait for 9 seconds.
To pay a total (money):
  This verb spends the total.
To fill late:
  Wait for 1 second.
  Add $3 to Main's total.
'''

SHAPES = {
    "together": '''At the same time:
  Say "a line".
  Refill.
  Trickle.
''',
    "as one change": '''Together as one change:
  Refill.
  Trickle.
''',
    "each": '''For each jar at the same time:
  Add $3 to the jar's total.
  Rest.
''',
    "first": '''Whichever succeeds first:
  Refill.
  Rest long.
''',
}

CHECK = '''Say "{Main's total} {Side's total}".
Try:
  Pay $50.
  Say "whole".
If that fails:
  Say "charged".
'''


def ran(body, world=WORLD):
    out = []
    compile_source("Use structured English.\n" + world + "Within an allowance of $50:\n" + indented(body)).run(
        out=out.append, simulated=True)
    return out


def indented(body):
    return "".join(f"  {line}\n" for line in body.splitlines())


def inside_try(body, then=""):
    return "Try:\n" + indented(body + then) + 'If that fails:\n  Say "dropped".\n'


FAILING = 'Fail because "no".\n'


class AFailedTryTakesItsStrandsWorkWithIt(unittest.TestCase):
    def test_every_way_of_starting_strands(self):
        for name, said in (("together", ["a line"]), ("as one change", []), ("each", []), ("first", [])):
            with self.subTest(name):
                self.assertEqual(ran(inside_try(SHAPES[name], FAILING) + CHECK), [*said, "dropped", "$0 $0", "whole"])

    def test_a_try_that_ends_well_applies_it_all_once(self):
        for name, shown in (("together", "$6 $2"), ("each", "$3 $3"), ("first", "$6 $0")):
            with self.subTest(name):
                out = ran(inside_try(SHAPES[name]) + CHECK)
                self.assertIn(shown, out)
                self.assertEqual(out[-1], "whole" if name == "each" else "charged")

    def test_a_race_sees_what_its_try_has_already_changed(self):
        body = '''Try:
  Add $1 to Main's total.
  Whichever succeeds first:
    Say "seen {Main's total}".
    Rest long.
  Say "after {Main's total}".
  Fail because "no".
If that fails:
  Say "dropped".
'''
        self.assertEqual(ran(body + CHECK), ["seen $1", "after $1", "dropped", "$0 $0", "whole"])

    def test_a_try_inside_a_strand_inside_a_try(self):
        body = inside_try('''Whichever succeeds first:
  Try:
    Fill late.
    Trickle.
  If that fails:
    Say "never".
  Rest long.
Say "{Main's total} {Side's total}".
''', FAILING)
        self.assertEqual(ran(body + CHECK), ["$3 $2", "dropped", "$0 $0", "whole"])

    def test_the_strands_own_failing_try_drops_only_its_own(self):
        body = inside_try('''Whichever succeeds first:
  Try:
    Refill.
    Rest.
    Fail because "no".
  If that fails:
    Trickle.
  Rest long.
''')
        self.assertEqual(ran(body + CHECK), ["$0 $2", "whole"])

    def test_a_race_inside_a_race_inside_a_try(self):
        body = inside_try('''Whichever succeeds first:
  Try:
    Rest.
    Whichever succeeds first:
      Refill.
      Rest long.
    Trickle.
  If that fails:
    Say "never".
  Rest long.
''', FAILING)
        self.assertEqual(ran(body + CHECK), ["dropped", "$0 $0", "whole"])

    def test_a_rule_broken_by_the_whole_is_refused_when_the_try_ends(self):
        body = '''At the same time:
  Lower the cap.
  Try:
    Whichever succeeds first:
      Refill.
      Rest long.
    Rest.
    Rest.
  If that fails because of a broken rule:
    Say "broken".
Say "{Main's total} {Main's cap}".
Try:
  Pay $50.
  Say "whole".
If that fails:
  Say "charged".
'''
        lower = WORLD + "To lower the cap:\n  Wait for 1 second.\n  Set Main's cap to $5.\n"
        self.assertEqual(ran(body, lower), ["broken", "$0 $5", "whole"])

    def test_what_a_reaction_changes_is_kept_or_dropped_with_the_work(self):
        watched = WORLD + ('A tally has a count (number).\nThere is a tally called Seen whose count is 0.\n'
                           'Whenever a jar\'s total changes:\n  Add 1 to Seen\'s count.\n')
        show = 'Say Seen\'s count.\n'
        for name in ("together", "first"):
            with self.subTest(name):
                self.assertEqual(ran(inside_try(SHAPES[name], FAILING) + show, watched)[-1], "0")
                self.assertNotEqual(ran(inside_try(SHAPES[name]) + show, watched)[-1], "0")


if __name__ == "__main__":
    unittest.main()
