"""What the manual promises about races, background work, retries and time, asked in the heist's world (#189, #190, #193)."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

WORLD = """A dragon has a hoard (number) and a temper (number).
A dragon is awake when its temper is at least 3.
A dragon is asleep when it is not awake.
A dragon's hoard is never less than 0.
A goblin has a loot (number) and a nap (time).
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
There is a goblin called Nib whose loot is 0 and whose nap is 3 seconds.
There is a goblin called Pock whose loot is 0 and whose nap is 1 second.
There is a goblin called Grub whose loot is 0 and whose nap is 2 seconds.
A watchful dragon is a kind of problem.
An empty hoard is a kind of problem.
"""
RACE = "Whichever succeeds first:\n"
TICKS = "Meanwhile:\n  Repeat 6 times:\n    Wait for 1 second.\n    Say \"tick\".\n"


def told(body, **listeners):
    out = []
    try:
        compile_source(WORLD + body).run(out=out.append, simulated=True, **listeners)
    except EnglishError as error:
        out.append("ended: " + error.message)
    return " / ".join(line.strip() for line in out)


def sneaking(*goblins, does):
    return ("To sneak as a goblin:\n" + "".join(f"  {line}\n" for line in does) + RACE
            + "".join(f"  Sneak as {goblin}.\n" for goblin in goblins))


class Told(unittest.TestCase):
    def check(self, cases):
        for name, (body, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(told(body), expected)

    def refused(self, cases):
        for name, (body, words) in cases.items():
            with self.subTest(name), self.assertRaises(EnglishError) as caught:
                compile_source(WORLD + body)
            self.assertIn(words, caught.exception.message)


class Races(Told):
    def test_winners_and_losers(self):
        nap = "Wait for the goblin's nap."
        self.check({
            "91 a tie goes to the one written first": (
                "Set Nib's nap to 1 second.\n" + sneaking("Nib", "Pock", does=[nap, "Say the goblin."]), "Nib"),
            "91 the one that has waited longest goes first": (
                "To hop:\n  Wait for 1 second.\n  Wait for 1 second.\n  Say \"hop\".\nTo skid:\n  Wait for 2 seconds.\n  Say \"skid\".\n"
                + RACE + "  Hop.\n  Skid.\n", "skid"),
            "92 losers stop at their wait": (
                sneaking("Nib", "Pock", does=[nap, "Say the goblin.", nap, "Say the goblin."]) + "Wait for 9 seconds.\n",
                "Pock / Pock"),
            "93 what a loser changed is put back": (
                sneaking("Nib", "Pock", does=["Add 5 to the goblin's loot.", nap]) + 'Say "{Nib\'s loot} {Pock\'s loot}".\n',
                "0 5"),
            "94 what a loser said stays": (
                sneaking("Nib", "Pock", does=['Say "{the goblin} creeps".', nap]), "Nib creeps / Pock creeps"),
            "96 only the winner's change of the hoard counts": (
                sneaking("Nib", "Pock", does=[nap, "Subtract 3 from Smaug's hoard."]) + "Say Smaug's hoard.\n", "17"),
            "97 the fastest one that succeeds wins": (
                sneaking("Nib", "Pock", "Grub", does=[nap, 'If the goblin is Pock, fail because "slipped".',
                                                      "Say the goblin."]), "Grub"),
            "97 a broken rule is a failure too": (
                sneaking("Nib", "Pock", does=["Wait for 1 second.", "Subtract the goblin's nap / 1 second * 7 from Smaug's hoard."])
                + "Say Smaug's hoard.\n", "13"),
            "98 every one fails": (
                "Try:\n  " + RACE + '    Fail because "one".\n    Fail because "two".\nIf that fails, say the problem.\n', "two"),
            "99 one that never finishes loses": (RACE + "  Wait until Smaug is awake.\n  Wait for 1 second.\nSay \"end\".\n", "end"),
            "99 a time limit around the race": (
                "Try within 5 seconds:\n  " + RACE + "    Wait for 20 seconds.\n    Wait for 30 seconds.\n"
                "If that fails because of a timeout, say \"too slow\".\n", "too slow"),
            "100 the winner in a variable": (
                "Let the winner (goblin, if any) be nothing.\n" + sneaking("Nib", "Pock", does=[nap, "Set the winner to the goblin."])
                + 'If the winner is not nothing, say "{the winner} won".\n', "Pock won"),
        })

    def test_the_first_result_even_if_it_is_a_failure(self):
        caught = "".join(f"  Try, sneak as {goblin}.\n  If that fails, set the news to the problem.\n" for goblin in ("Nib", "Pock"))
        self.check({"a Try in each sentence": (
            'Let the news be "".\n' + sneaking(does=[
                "Wait for the goblin's nap.", 'If the goblin is Pock, fail because "Pock slipped".', 'Set the news to "in".'])
            + caught + "Say the news.\n", "Pock slipped")})

    def test_the_old_words_of_a_race_are_refused_with_the_new_ones(self):
        for words in ("Whichever finishes first", "Whichever comes first", "Whoever finishes first", "Race"):
            with self.subTest(words), self.assertRaises(EnglishError) as caught:
                compile_source(WORLD + words + ":\n  Wait for 1 second.\n  Wait for 2 seconds.\n")
            self.assertIn("The first sentence to succeed wins", caught.exception.message)
            self.assertIn("even if it is a failure", caught.exception.hint)
            self.assertEqual(caught.exception.fix["text"], "Whichever succeeds first:")

    def test_two_strands_may_put_their_result_in_one_place(self):
        fetch = ("To fetch as a goblin, giving (text):\n  Wait for the goblin's nap.\n  The answer is \"{the goblin} did it\".\n"
                 "Let the news be \"\".\n")
        fetches = "  Fetch as Nib and set the news to the result.\n  Fetch as Pock and set the news to the result.\n"
        self.check({"in a race": (fetch + RACE + fetches + "Say the news.\n", "Pock did it")})
        self.refused({
            "not at the same time": (fetch + "At the same time:\n" + fetches, "could clash"),
            "not if one reads it": (fetch + RACE + fetches.splitlines(True)[0] + "  Say the news.\n", "could clash"),
        })

    def test_strands_that_could_clash_are_refused(self):
        self.refused({
            "a variable made in a race": (RACE + "  Let q be 1.\n  Wait for 1 second.\n", "belong to a strand"),
            "95 at the same time": ("At the same time:\n  Set Nib's loot to 1.\n  Set Nib's loot to 2.\n", "could clash"),
            "95 in a race": (RACE + "  Set Nib's loot to Pock's loot.\n  Set Pock's loot to 2.\n", "could clash"),
            "96 one dragon, every goblin": ("For each goblin at the same time:\n  Set Smaug's hoard to 3.\n", "could clash"),
            "104 background work in a race": (RACE + "  Meanwhile:\n    Say 1.\n  Wait for 1 second.\n", "can't be used inside"),
        })

    def test_order_deadlock_nesting_and_failure(self):
        stuck = "ended: Nothing is left that could change anything, and every strand is waiting."
        self.check({
            "101 in the order written": ("At the same time:\n  Say 1.\n  Say 2.\n", "1 / 2"),
            "102 a deadlock ends the program": (
                "At the same time:\n  Wait until Nib's loot is 1.\n  Wait until Pock's loot is 1.\n", stuck),
            "103 the one that waited longest goes first": (
                "Meanwhile:\n  Wait for 1 second.\n  Say \"bat\".\nRepeat 2 times:\n  Wait for 0 seconds.\n  Say \"g\".\n", "g / g / bat"),
            "104 races side by side": (
                "At the same time:\n  Whichever succeeds first:\n    Wait for 1 second.\n    Wait for 9 seconds.\n"
                "  Whichever succeeds first:\n    Wait for 2 seconds.\n    Wait for 9 seconds.\nSay \"end\".\n", "end"),
            "105 one failure stops the others": (
                "To dig:\n  Wait for 5 seconds.\n  Say \"dug\".\nTry:\n  At the same time:\n    Dig.\n    Fail because \"noise\".\n"
                "If that fails, say the problem.\nWait for 9 seconds.\n", "noise"),
        })


class BackgroundWork(Told):
    def test_background_work(self):
        lullaby = "To lull:\n  Meanwhile:\n    Wait for 2 seconds.\n    Say \"la\".\n  Say \"started\".\nLull.\nSay \"back\".\n"
        failing = "To lull:\n  Meanwhile:\n    Wait for 1 second.\n    Fail because \"the bat fell\".\n"
        self.check({
            "107 to 109 it outlives the verb, which doesn't wait": (lullaby, "started / back / la"),
            "110 a failure ends the program": (failing + "Lull.\nWait for 3 seconds.\nSay \"end\".\n", "ended: the bat fell"),
            "110 a Try around the start doesn't catch it": (
                failing + "Try, lull.\nIf that fails, say \"caught\".\nWait for 3 seconds.\n", "ended: the bat fell"),
            "111 work watched by a condition is given up": (
                "Let the singing be yes.\nMeanwhile:\n  Try while the singing is yes:\n    Repeat 9 times:\n      Wait for 1 second.\n"
                "      Say \"la\".\n  If that fails because of an interruption, say \"hush\".\nWait for 2.5 seconds.\n"
                "Set the singing to no.\n", "la / la / hush"),
            "112 the program waits for it": (lullaby + "Say \"last\".\n", "started / back / last / la"),
            "112 End the program doesn't": (lullaby + "End the program.\n", "started / back"),
        })


class Retries(Told):
    def test_which_problems_are_tried_again(self):
        attempt = "Try up to 3 times:\n  Say \"try\".\n  {}\n"
        empty = attempt.format("Fail because of an empty hoard.")
        self.check({
            "113 only a kind that a clause names": (
                "Try:\n" + "".join(f"  {line}\n" for line in empty.splitlines())
                + "  If that fails because of a watchful dragon, say \"watched\".\nIf that fails because of an empty hoard, say \"gone\".\n",
                "try / gone"),
            "113 a kind that is named": (
                attempt.format("Fail because of a watchful dragon.") + "If that fails because of a watchful dragon, say the problem.\n",
                "try / try / try / A watchful dragon."),
            "114 a broken rule, when only failures are named": (
                attempt.format("Subtract 21 from Smaug's hoard.") + "If that fails because of a failure, say 1.\n",
                'try / ended: That would break a rule: "A dragon\'s hoard is never less than 0."'),
            "115 a kind and its words": (
                "Try, fail because of a watchful dragon, saying \"{Smaug} stirs\".\nIf that fails:\n"
                "  If the problem is a watchful dragon, say the problem.\n", "Smaug stirs"),
        })

    def test_limits_waits_and_cleaning_up(self):
        failing = '    Say "try".\n    Fail because "x".\n'
        self.check({
            "119 a delay from a value": (
                TICKS + "Try up to 3 times, waiting Grub's nap between attempts:\n" + failing.replace("    ", "  ")
                + "If that fails, say \"over\".\nEnd the program.\n", "try / tick / try / tick / tick / try / over"),
            "120 a limit on all attempts": (
                "Try within 3 seconds:\n  Try up to 9 times, waiting 2 seconds between attempts:\n" + failing
                + "  If that fails, say \"inner\".\nIf that fails because of a timeout, say \"late\".\n", "try / try / late"),
            "121 a limit on each attempt": (
                "Try up to 2 times:\n  Try within 2 seconds:\n    Say \"try\".\n    Wait for 5 seconds.\n  If that fails, fail again.\n"
                "If that fails because of a timeout, say \"late\".\n", "try / try / late"),
            "122 a race is won during the delay": (
                RACE + "  Try up to 9 times, waiting 5 seconds between attempts:\n" + failing
                + "  If that fails, say \"inner\".\n  Wait for 2 seconds.\nSay \"end\".\n", "try / end"),
            "123 a failed attempt leaves nothing": (
                "Try up to 2 times:\n  Add 6 to Grub's loot.\n  Say Grub's loot.\n  Fail because \"x\".\nIf that fails, say Grub's loot.\n",
                "6 / 6 / 0"),
            "125 a handler may fail and may try": (
                "Try:\n  Try, fail because \"x\".\n  If that fails:\n    Try, fail because \"y\".\n    If that fails, say the problem.\n"
                "    Fail because \"z\".\nIf that fails, say the problem.\n", "y / z"),
            "126 cleaning up happens once": (
                "Try up to 2 times:\n  Say \"try\".\n  Fail because \"x\".\nIf that fails, say \"over\".\nEither way:\n  Say \"shut\".\n",
                "try / try / over / shut"),
            "127 a program that is stuck can't be caught": (
                "Try, wait until Smaug is awake.\nIf that fails, say \"caught\".\n",
                "ended: Nothing is left that could change anything, and every strand is waiting."),
        })


class Time(Told):
    def test_lengths_limits_and_waiting(self):
        wakes = "Meanwhile:\n  Wait for 2 seconds.\n  Set Smaug's temper to {}.\n"
        self.check({
            "159 a length of time is a type": (
                "Wait for Nib's nap.\nSay Nib's nap / 2.\nIf Nib's nap is more than Pock's nap, say \"longer\".\n", "1.5 seconds / longer"),
            "161 a time limit on a wait for something": (
                "Try within 5 seconds:\n  Wait until Smaug is awake.\nIf that fails because of a timeout, say \"asleep\".\n", "asleep"),
            "162 every so often": (
                "Meanwhile:\n  Wait for 12 seconds.\n  Set Smaug's temper to 3.\nEvery 5 seconds until Smaug is awake:\n  Say \"steal\".\n",
                "steal / steal"),
            "163 after a quiet moment": (
                "Whenever Grub's loot changes, after 2 seconds of stillness:\n  Say Grub's loot.\n"
                "Repeat 3 times:\n  Add 1 to Grub's loot.\n  Wait for 1 second.\n", "3"),
            "165 given up once it no longer matters": (
                wakes.format(3) + "Try while Smaug is asleep:\n  Repeat 9 times:\n    Wait for 1 second.\n    Say \"dig\".\n"
                "If that fails because of an interruption, say \"run\".\n", "dig / run"),
            "168 the bat and Grub at the same instant": (
                "Set Smaug's temper to 3.\n" + wakes.format(0) + "Try up to 5 times, waiting 1 second between attempts:\n"
                "  Say \"reach\".\n  If Smaug is awake, fail because \"watched\".\nIf that fails, say \"no\".\n", "reach / reach / reach"),
            "170 waiting for something to happen": (
                "Set Smaug's temper to 3.\n" + wakes.format(0) + "Wait until Smaug is asleep.\nSay \"now\".\n", "now"),
        })

    def test_every_needs_time_to_pass(self):
        self.check({"worked out": (
            "Let the gap (time) be 1 second.\nSubtract 1 second from the gap.\n"
            "Try:\n  Every the gap until Smaug is awake:\n    Say \"steal\".\nIf that fails, say the problem.\n",
            '"Every" needs a time longer than 0 seconds, not 0 seconds.')})
        self.refused({"written": ("Every 0 seconds until Smaug is awake:\n  Say \"steal\".\n", "longer than 0 seconds")})

    def test_other_words_are_answered_with_the_sentence_to_write(self):
        block = '\n  Say "a".\n'
        cases = {
            "Do these together:" + block: "At the same time:",
            "In parallel:" + block: "At the same time:",
            "In the background:" + block: "Meanwhile:",
            'Try:\n  Say "a".\nIn any case:' + block: 'Write "Either way:" instead of "In any case:".',
            'Try:\n  Say "a".\nIf that fails, say "b".\nFinally:' + block: "Either way:",
            "Try 3 times:" + block: "Try up to 3 times:",
            "Try for 5 seconds:" + block: "Try within 5 seconds:",
            "In 5 seconds:" + block: "Wait for 1 second.",
            "Wait up to 5 seconds until Smaug is awake.\n": "Try within 5 seconds:",
            "Wait for Smaug to wake.\n": "Wait until Smaug is awake.",
            "Wait until all are finished.\n": "needs no wait",
            "Every 2 seconds while Smaug is awake:" + block: "until",
            "If Smaug is awake, fail because Smaug is awake.\n": 'Put the reason in quotes: "Smaug is awake".',
        }
        for body, words in cases.items():
            with self.subTest(body), self.assertRaises(EnglishError) as caught:
                compile_source(WORLD + body)
            self.assertIn(words, caught.exception.hint)

    def test_a_kind_of_problem_and_a_kind_of_thing_have_different_names(self):
        problem = "A sleepy cat is a kind of problem.\n"
        self.refused({
            "problem first": (problem + "A sleepy cat has a rage (number).\n", "is a kind of thing in this program"),
            "thing first": ("A sleepy cat has a rage (number).\n" + problem, "is a kind of thing in this program"),
            "a kind of another kind": (problem + "A sleepy cat is a kind of dragon.\n", "is a kind of thing in this program"),
        })

    def test_imagined_time_and_plain_numbers_are_refused(self):
        self.refused({
            "159 a number is not a time": ("Wait for Nib's loot.\n", "comes a length of time"),
            "167 waiting in Suppose": ("Suppose:\n  Wait for 5 seconds.\n", 'Inside "Suppose:"'),
        })


if __name__ == "__main__":
    unittest.main()
