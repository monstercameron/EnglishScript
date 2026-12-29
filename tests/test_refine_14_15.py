import asyncio
import unittest

from englishscript import EnglishError, compile_source


def run(source, **listeners):
    output = []
    compile_source(source).run(output.append, testing=True, **listeners)
    return output


class Waiting(unittest.TestCase):
    def test_wait_and_meanwhile_order(self):
        self.assertEqual(run('''Meanwhile:
  Wait for 2 seconds.
  Say "later".
Say "now".
Wait for 1 second.
Say "one".
'''), ["now", "one", "later"])

    def test_wait_until(self):
        self.assertEqual(run('''Let the ready be no.
Meanwhile:
  Wait for 1 second.
  Set the ready to yes.
Wait until the ready is yes.
Say "ready".
'''), ["ready"])

    def test_meanwhile_stop_and_end(self):
        self.assertEqual(run('''Meanwhile:
  Stop.
  Say "never".
Say "main".
'''), ["main"])
        self.assertEqual(run('''Meanwhile:
  Wait for 1 second.
  Say "never".
End the program.
'''), [])

    def test_timeout(self):
        self.assertEqual(run('''Try within 1 second:
  Wait for 2 seconds.
  Say "late".
If that fails because of a timeout:
  Say "timeout".
Either way:
  Say "done".
'''), ["timeout", "done"])

    def test_interruption(self):
        self.assertEqual(run('''Let the ready be yes.
Meanwhile:
  Wait for 1 second.
  Set the ready to no.
Try within 3 seconds while the ready is yes:
  Wait for 2 seconds.
  Say "late".
If that fails because of an interruption:
  Say "interrupted".
'''), ["interrupted"])

    def test_winner_discards_loser_changes(self):
        self.assertEqual(run('''Let the count be 0.
To take the long way:
  Set the count to 1.
  Wait for 2 seconds.
To take the short way:
  Set the count to 2.
  Wait for 1 second.
Whichever succeeds first:
  Take the long way.
  Take the short way.
Say the count.
'''), ["2"])

    def test_meanwhile_refused_in_try(self):
        with self.assertRaises(EnglishError):
            compile_source('''Try:
  Meanwhile:
    Say "no".
If that fails:
  Say "failed".
''')

    def test_model_in_strand_async(self):
        async def model(*args):
            return "answer"
        output = []
        source = '''Meanwhile:
  Ask the model "Q" and let the line (text) be the reply.
  Say the line.
Say "main".
'''
        asyncio.run(compile_source(source).run_async(out=output.append, model=model))
        self.assertEqual(output, ["main", "answer"])

    def test_at_the_same_time_and_every(self):
        self.assertEqual(run('''Let the total be 0.
To count one:
  Wait for 1 second.
  Add 1 to the total.
To count two:
  Wait for 2 seconds.
  Add 2 to the total.
At the same time:
  Count one.
  Count two.
Say the total.
'''), ["3"])
        self.assertEqual(run('''Let the ticks be 0.
Every 1 second until the ticks is 3:
  Add 1 to the ticks.
  Say the ticks.
'''), ["1", "2", "3"])
        self.assertEqual(run('''A knight has a purse (money).
A dragon has a hoard (money).
There is a knight called Gawain whose purse is $0.
There is a knight called Robin whose purse is $0.
There is a dragon called Smaug whose hoard is $100.
There is a dragon called Norbert whose hoard is $200.
To dispatch a knight against a dragon:
  Wait for 1 second.
  Add 10% of the dragon's hoard to the knight's purse.
At the same time:
  Dispatch Gawain against Smaug.
  Dispatch Robin against Norbert.
Say "{Gawain's purse} and {Robin's purse}".
'''), ["$10 and $20"])

    def test_an_add_held_by_a_waiting_try_keeps_the_other_adds(self):
        self.assertEqual(run('''A jar has a coins (number).
There is a jar called Big whose coins is 0.
To save slowly:
  Try:
    Add 1 to Big's coins.
    Wait for 2 seconds.
  If that fails:
    Say "failed".
To save fast:
  Wait for 1 second.
  Add 5 to Big's coins.
At the same time:
  Save slowly.
  Save fast.
Say Big's coins.
'''), ["6"])

    def test_for_each_at_the_same_time(self):
        self.assertEqual(run('''A runner has a pace (number) and a finish (text).
There is a runner called Slow whose pace is 2 and whose finish is "".
There is a runner called Fast whose pace is 1 and whose finish is "".
To finish a runner:
  Wait for 1 second.
  Set the runner's finish to "{the runner}".
For each runner at the same time:
  Finish the runner.
For each runner:
  Say the runner's finish.
'''), ["Slow", "Fast"])

    def test_whichever_refuses_read_of_other_strands_change(self):
        with self.assertRaises(EnglishError):
            compile_source('''Let the count be 0.
To set count:
  Set the count to 1.
To read count:
  Say the count.
Whichever succeeds first:
  Set count.
  Read count.
''')

    def test_held_add_preserves_other_strands_change(self):
        self.assertEqual(run('''Let the count be 0.
Meanwhile:
  Wait for 1 second.
  Add 10 to the count.
Try within 5 seconds:
  Add 1 to the count.
  Wait for 2 seconds.
If that fails:
  Say "failed".
Say the count.
'''), ["11"])


class ReadingAndStopping(unittest.TestCase):
    def test_reading_values(self):
        source = '''A mood is one of calm or wary.
Say "12" as a number or else 0.
Say "$5" as money or else $0.
Say "5%" as a percent or else 0%.
Say "YES" as yes or no or else no.
Say "WARY" as a mood or else calm.
Say 5 as money.
Say $5 as a number.
Say wary as a number.
Say 1 as a mood or else wary.
Say 7 as text.
'''
        self.assertEqual(run(source), ["12", "$5", "5%", "yes", "wary", "$5", "5", "2", "calm", "7"])

    def test_readability(self):
        self.assertEqual(run('''If "12" can be read as a number:
  Say "yes".
If "oops" cannot be read as money:
  Say "no".
'''), ["yes", "no"])

    def test_invalid_conversions(self):
        for expression in ('5 as a percent', 'a list of 1 and 2 as text', 'yes as a number'):
            with self.subTest(expression=expression), self.assertRaises(EnglishError):
                compile_source('Say ' + expression + '.\n')

    def test_stop_named_outer_loop(self):
        self.assertEqual(run('''A knight has a rank (number).
There is a knight called First whose rank is 1.
There is a knight called Second whose rank is 2.
For each knight:
  Repeat 2 times:
    Say the knight's rank.
    Stop at this knight.
Say "done".
'''), ["1", "done"])

    def test_wrong_loop_name_refused(self):
        with self.assertRaises(EnglishError):
            compile_source('''A knight has a rank (number).
For each rival in knights:
  Stop at this knight.
''')

    def test_stop_at_runs_try_either_way_and_refuses_same_time(self):
        self.assertEqual(run('''A knight has a rank (number).
There is a knight called First whose rank is 1.
There is a knight called Second whose rank is 2.
For each knight:
  Try:
    Stop at this knight.
  If that fails:
    Say "failed".
  Either way:
    Say "cleaned".
Say "done".
'''), ["cleaned", "done"])
        with self.assertRaises(EnglishError):
            compile_source('''A knight has a rank (number).
For each knight at the same time:
  Stop at this knight.
''')


if __name__ == "__main__":
    unittest.main()
