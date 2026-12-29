"""Work with a name: Meanwhile, as "the lullaby": ... , Wait for "the lullaby" to finish. and Stop "the lullaby"."""

import unittest

from tests.test_blender_review_time import Told, told

LULLABY = 'Meanwhile, as "the lullaby":\n  Wait for 2 seconds.\n  Say "la".\n'
FINISH = 'Wait for "the lullaby" to finish.\n'
STOP = 'Stop "the lullaby".\n'
SING = "To sing:\n" + "".join(f"  {line}\n" for line in LULLABY.splitlines())
HUSH = "To hush:\n  " + STOP
PRIVATE = ("A person has a private pin (number).\nThere is a person called Ada whose pin is 3.\n")


def caught(body):
    return "Try:\n" + "".join(f"  {line}\n" for line in body.splitlines()) + "If that fails, say the problem.\n"


class NamedWork(Told):
    def test_waiting_for_it(self):
        self.check({
            "until it finishes": (LULLABY + 'Say "a".\n' + FINISH + 'Say "b".\n', "a / la / b"),
            "after it has finished": (LULLABY + "Wait for 3 seconds.\n" + FINISH + 'Say "b".\n', "la / b"),
            "one sentence": ('Meanwhile, as "x", say "la".\nWait for "x" to finish.\nSay "b".\n', "la / b"),
            "a name worked out": (
                'For each goblin:\n  Meanwhile, as "nap of {the goblin}":\n    Wait for the goblin\'s nap.\n    Say "{the goblin} wakes".\n'
                'Wait for "nap of Pock" to finish.\nStop "nap of Nib".\nWait for 5 seconds.\n', "Pock wakes / Grub wakes"),
            "with a time limit": (
                LULLABY + "Try within 1 second:\n  " + FINISH + 'If that fails because of a timeout, say "late".\n', "late / la"),
        })

    def test_stopping_it(self):
        steal = ('Meanwhile, as "the theft":\n  Set Nib\'s loot to 1.\n  Wait for 1 second.\n  Set Nib\'s loot to 2.\n'
                 "  Wait for 5 seconds.\n  Set Nib's loot to 3.\nWait for 2 seconds.\n")
        self.check({
            "at its wait": (LULLABY + "Wait for 1 second.\n" + STOP + 'Say "b".\nWait for 5 seconds.\n', "b"),
            "what it did stays": (steal + 'Stop "the theft".\nSay Nib\'s loot.\n', "2"),
            "it cleans up": (
                'Meanwhile, as "x":\n  Try, wait for 5 seconds.\n  Either way, say "tidy".\nWait for 1 second.\nStop "x".\nSay "b".\n', "tidy / b"),
            "after it has finished": (LULLABY + "Wait for 3 seconds.\n" + STOP + 'Say "b".\n', "la / b"),
            "twice": (LULLABY + STOP + STOP + 'Say "b".\n', "b"),
        })

    def test_starting_it_again(self):
        self.check({
            "while it goes on": (
                SING + "Sing.\n" + caught("Sing.") + FINISH,
                'The work called "the lullaby" is still going on, so it can\'t be started again yet. / la'),
            "after it has finished": (SING + "Sing.\n" + FINISH + "Sing.\n" + FINISH + 'Say "b".\n', "la / la / b"),
            "after it was stopped": (LULLABY + STOP + LULLABY + FINISH + 'Say "b".\n', "la / b"),
        })

    def test_work_that_never_finishes(self):
        stopped = 'The work called "the lullaby" was stopped before it finished.'
        self.check({
            "never started": (
                "If Smaug is awake:\n" + "".join(f"  {line}\n" for line in LULLABY.splitlines()) + caught(FINISH),
                'The work called "the lullaby" has not been started.'),
            "stopped before": (LULLABY + STOP + caught(FINISH), stopped),
            "stopped meanwhile": (LULLABY + "Meanwhile:\n  Wait for 1 second.\n  " + STOP + caught(FINISH), stopped),
            "failed": ('Meanwhile, as "x":\n  Wait for 1 second.\n  Fail because "hoarse".\n' + caught('Wait for "x" to finish.'),
                       "ended: hoarse"),
        })

    def test_waiting_in_a_circle_is_a_problem(self):
        self.check({
            "for itself, through a verb": (
                'To hum:\n  Wait for "x" to finish.\nMeanwhile, as "x":\n  ' + "\n  ".join(caught("Hum.").splitlines()) + "\n",
                'The work called "x" can\'t finish while this waits for it: each would wait for the other.'),
            "for each other, while other work goes on": (
                'Meanwhile, as "x":\n  Wait for "y" to finish.\n  Say "x".\nMeanwhile, as "y":\n  Wait for 1 second.\n'
                '  Try, wait for "x" to finish.\n  If that fails, say "y gives up".\nMeanwhile:\n  Repeat 2 times:\n'
                '    Wait for 2 seconds.\n    Say "bat".\n', "y gives up / x / bat / bat"),
            "but not when one has a time limit": (
                'Meanwhile, as "x":\n  Wait for 1 second.\n  Try within 3 seconds, wait for "y" to finish.\n'
                '  If that fails because of a timeout, say "x gives up".\nMeanwhile, as "y":\n  Wait for 2 seconds.\n'
                '  Wait for "x" to finish.\n  Say "y".\n', "x gives up / y"),
        })

    def test_work_started_in_what_is_put_back_was_never_started(self):
        fails = caught('Sing.\nFail because "no".')
        self.check({
            "the first time": (SING + fails + caught(FINISH), 'no / The work called "the lullaby" has not been started.'),
            "after an earlier run": (SING + "Sing.\n" + FINISH + fails + FINISH + 'Say "b".\n', "la / no / b"),
        })
        self.refused({
            "in a race": (SING + "Whichever succeeds first:\n  Sing.\n  Wait for 1 second.\n", "are given up"),
            "in a Try that waits": (SING + caught("Sing.\nWait for 1 second."), 'This "Try" waits'),
        })

    def test_refusals(self):
        self.refused({
            "an unknown name": (LULLABY + 'Stop "the lulaby".\n', 'No work is called "the lulaby"'),
            "waiting for itself": ('Meanwhile, as "x":\n  Wait for "x" to finish.\n', "can't wait for itself"),
            "stopping itself": ('Meanwhile, as "x":\n  Stop "x".\n', 'It ends itself with "Stop."'),
            "stopped in a Try": (LULLABY + caught(STOP), "can't be put back"),
            "stopped in a Try, by a verb": (HUSH + LULLABY + caught("Hush."), "stops other work"),
            "stopped in a race": (LULLABY + "Whichever succeeds first:\n  " + STOP + "  Wait for 1 second.\n", "can't be put back"),
            "stopped in Suppose": (LULLABY + "Suppose:\n  " + STOP, "nothing really happens"),
            "waited for in Suppose": (LULLABY + "Suppose:\n  " + FINISH, "no time passes"),
        })
        self.assertEqual(told('To hush:\n  Stop "x".\nMeanwhile, as "x", hush.\n'),
                         'ended: The work called "x" ends itself with "Stop.", not by its name.')

    def test_work_is_waited_for_where_it_goes_on(self):
        shop = ('A tally has a count (number).\nA tally lives on the server.\nThere is a tally called Main whose count is 0.\n'
                'To hum:\n  Wait for "x" to finish.\nTo go:\n  On the customer device:\n    Meanwhile, as "x":\n      Wait for 1 second.\n'
                '      Say "la".\n    Try:\n{}    If that fails, say "over".\n    Say "b".\nGo.\n')
        there = "      On the server:\n        {}\n        Add 1 to Main's count.\n"
        for sentence in ('Wait for "x" to finish.', "Hum."):
            self.assertIn("so the server can't tell when it ends", told(shop.format(there.format(sentence))))
        self.assertEqual(told(shop.format("      Hum.\n      On the server:\n        Add 1 to Main's count.\n")), "la / b")

    def test_private_data_does_not_decide_it(self):
        doze = 'Meanwhile, as "x":\n  Wait for Ada\'s pin * 1 second.\n'
        steal = 'Meanwhile, as "x":\n  Repeat 9 times:\n    Wait for 1 second.\n    Add 1 to Nib\'s loot.\n'
        ended = "whether the work has ended"
        self.refused({
            "when it ends": (PRIVATE + doze + 'Wait for "x" to finish.\n', ended),
            "when it can start again": (PRIVATE + doze + "Wait for 2 seconds.\n" + doze, ended),
            "whether it waits": (
                PRIVATE + 'Meanwhile, as "x":\n  If Ada\'s pin is 3, wait for 3 seconds.\nWait for "x" to finish.\n', ended),
            "whether it is stopped": (PRIVATE + steal + 'If Ada\'s pin is 3, stop "x".\n', "would reveal private"),
            "when it is stopped": (PRIVATE + steal + "Wait for Ada's pin * 1 second.\nStop \"x\".\n", "would reveal private"),
            "whether it is started": (PRIVATE + 'If Ada\'s pin is 3:\n  Meanwhile, as "x", say 1.\n', "would reveal private"),
            "its name": (PRIVATE + 'Meanwhile, as "{Ada\'s pin}", say 1.\n', "can't hold private data"),
        })


if __name__ == "__main__":
    unittest.main()
