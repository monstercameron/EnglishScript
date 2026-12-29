"""A declared charge comes back when the work it paid for is thrown away, however it is thrown away."""

import unittest

from englishscript import compile_source

VERBS = '''A jar has a total (money) and a cap (money).
A jar's total is never more than the jar's cap.
There is a jar called Main whose total is $0 and whose cap is $10.
There is a jar called Log whose total is $0 and whose cap is $10.
To buy slowly a total (money):
  This verb spends the total.
  Wait for 5 seconds.
To buy badly a total (money):
  This verb spends the total.
  Wait for 1 second.
  Fail because "The card was declined.".
To fill slowly a total (money):
  This verb spends $10.
  Add the total to Main's total.
  Wait for 2 seconds.
To pay a total (money):
  This verb spends the total.
To rest:
  Wait for 1 second.
To rest long:
  Wait for 9 seconds.
To shrink:
  Wait for 1 second.
  Set Main's cap to $5.
To tally:
  Wait for 1 second.
  Add $2 to Log's total.
'''


def ran(body):
    out = []
    compile_source("Use structured English.\n" + VERBS + "Within an allowance of $50:\n" + indented(body)).run(
        out=out.append, simulated=True)
    return out


def indented(body):
    return "".join(f"  {line}\n" for line in body.splitlines())


def what_is_left(amount):
    return f'''Try:
  Pay ${amount}.
  Say "exactly".
If that fails:
  Say the problem.
Try:
  Pay $1.
  Say "more".
If that fails:
  Say "no more".
'''


class ThrownAwayWorkGivesItsChargeBack(unittest.TestCase):
    def whole(self, body, *said, left=50):
        self.assertEqual(ran(body + what_is_left(left)), [*said, "exactly", "no more"])

    def test_a_strand_that_loses_a_race(self):
        self.whole('''Whichever succeeds first:
  Buy slowly $40.
  Rest.
''')

    def test_a_strand_that_fails_in_a_race_another_wins(self):
        self.whole('''Whichever succeeds first:
  Buy badly $40.
  Rest long.
''')

    def test_a_race_every_strand_of_which_fails(self):
        self.whole('''Try:
  Whichever succeeds first:
    Buy badly $20.
    Buy badly $30.
If that fails:
  Say the problem.
''', "The card was declined.")

    def test_a_winner_whose_changes_break_a_rule(self):
        self.whole('''At the same time:
  Whichever succeeds first:
    Fill slowly $6.
    Rest long.
  Shrink.
Say Main's total.
''', "$0")

    def test_work_beside_a_failure_inside_a_try(self):
        self.whole('''Try:
  At the same time:
    Buy slowly $20.
    Buy badly $30.
If that fails:
  Say the problem.
''', "The card was declined.")

    def test_work_that_ran_out_of_time(self):
        self.whole('''Try within 1 second:
  Buy slowly $40.
If that fails:
  Say "late".
''', "late")

    def test_a_worker_given_up_because_another_failed(self):
        self.whole('''Try:
  Let the prices be a list of $20 and $30.
  For each price in the prices, at most 2 at a time:
    Buy badly the price.
If that fails:
  Say the problem.
''', "The card was declined.")

    def test_a_loser_given_up_inside_its_own_try_leaves_the_winner_alone(self):
        self.whole('''Whichever succeeds first:
  Try:
    Buy slowly $20.
  If that fails:
    Say "never".
  Tally.
Say Log's total.
''', "$2")

    def test_a_possibility_that_is_only_looked_at(self):
        self.whole('''Suppose:
  Pay $40.
''')

    def test_the_winner_keeps_its_charge(self):
        self.whole('''Whichever succeeds first:
  Pay $15.
  Buy slowly $20.
''', left=35)


if __name__ == "__main__":
    unittest.main()
