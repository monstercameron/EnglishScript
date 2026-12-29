"""Work that is given up or left early: its cleanup runs, a timeout stays a problem, and leaving tells nothing private (823-826, 850)."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native.c_program import emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from tests.test_blender_review_time import RACE, WORLD, Told

TOGETHER = "At the same time:\n"
HUM = 'To hum:\n  Try:\n    Wait for 9 seconds.\n  Either way:\n    Say "cleaned".\n'
SHUT = 'Try:\n  Try within 1 second:\n    Wait for 9 seconds.\n  Either way:\n    Say "shut".\nIf that fails:\n  Say "caught".\n'
PRIVATE = WORLD.replace("a nap (time).", "a nap (time) and a private pin (number).").replace(
    "whose nap is", "whose pin is 1 and whose nap is")


class LeavingARace(Told):
    def test_a_strand_that_leaves_wins_and_takes_the_program_with_it(self):
        going = "To go:\n  " + RACE + "    If 1 is 1:\n      Wait for 1 second.\n      Set Nib's loot to 4.\n      Stop.\n"
        self.check({
            "stop": (going + '    Wait for 3 seconds.\n  Say "after".\nGo.\nSay Nib\'s loot.\n', "4"),
            "stop repeating": (
                "Repeat 3 times:\n  " + RACE + "    Stop repeating.\n    Wait for 1 second.\n  Say \"after\".\nSay \"end\".\n", "end"),
            "end the program": (RACE + '  End the program.\n  Wait for 1 second.\nSay "after".\n', ""),
            "a loser never gets to leave": (
                "To go:\n  " + RACE + "    If 1 is 1:\n      Wait for 3 seconds.\n      Stop.\n    Wait for 1 second.\n"
                "  Say \"after\".\nGo.\n", "after"),
        })


class GivenUpWork(Told):
    def test_either_way_runs_up_to_its_first_wait(self):
        self.check({
            "a loser": (HUM + RACE + '  Hum.\n  Wait for 1 second.\nSay "end".\n', "cleaned / end"),
            "inner first": (
                'To hum:\n  Try:\n    Try:\n      Wait for 9 seconds.\n    Either way:\n      Say "inner".\n'
                '  Either way:\n    Say "outer".\n' + RACE + '  Hum.\n  Wait for 1 second.\nSay "end".\n', "inner / outer / end"),
            "work whose neighbour failed": (
                HUM + "Try:\n  " + TOGETHER + '    Hum.\n    Fail because "slipped".\nIf that fails, say the problem.\n',
                "cleaned / slipped"),
            "a wait in the cleanup ends it": (
                HUM + '    Wait for 1 second.\n    Say "never".\n' + RACE + '  Hum.\n  Wait for 1 second.\nWait for 20 seconds.\nSay "end".\n',
                "cleaned / end"),
            "a cleanup that fails is reported": (
                HUM.replace('Say "cleaned"', 'Fail because "stuck lid"') + RACE + '  Hum.\n  Wait for 1 second.\nSay "end".\n',
                "That could not be done: stuck lid / end"),
            "a cleanup that ends the program": (
                HUM.replace('Say "cleaned"', "End the program") + RACE + '  Hum.\n  Wait for 1 second.\nSay "end".\n', ""),
            "what a loser's cleanup changes is not kept": (
                HUM.replace('Say "cleaned"', "Add 1 to Nib's loot") + RACE + "  Hum.\n  Wait for 1 second.\nSay Nib's loot.\n", "0"),
        })

    def test_a_timeout_that_leaves_its_try_is_an_ordinary_problem(self):
        self.check({
            "caught outside": (SHUT, "shut / caught"),
            "by its name": (SHUT.replace("If that fails:", "If that fails because of a timeout:"), "shut / caught"),
            "not by a Try inside": (
                "Try within 1 second:\n  Try:\n    Wait for 9 seconds.\n  If that fails, say \"inside\".\n"
                "If that fails because of a timeout, say \"outside\".\n", "outside"),
        })

    def test_a_race_that_every_one_loses_fails_with_the_last_failure(self):
        trip = "To trip as a goblin:\n  Wait for the goblin's nap.\n  Fail because \"{the goblin} tripped\".\n"
        self.check({"last to fail, not last written": (
            trip + "Try:\n  " + RACE + "    Trip as Nib.\n    Trip as Pock.\nIf that fails, say the problem.\n", "Nib tripped")})


class LeavingForAPrivateReason(unittest.TestCase):
    def test_what_follows_may_not_change_public_things(self):
        blocks = {
            "try": 'Try:\n  {}\nIf that fails, say "f".\n',
            "either way": 'Try:\n  {}\nEither way:\n  Say "e".\n',
            "race": RACE + "  {}\n  Wait for 3 seconds.\n",
            "together": TOGETHER + "  {}\n  Wait for 3 seconds.\n",
        }
        for block, words in blocks.items():
            for leaving, around in (("stop", "To go:\n"), ("stop repeating", "Repeat 2 times:\n"), ("end the program", "")):
                body = words.format(f"If Nib's pin is 1, {leaving}.") + "Add 1 to Grub's loot.\n"
                if around:
                    body = around + "".join(f"  {line}\n" for line in body.splitlines())
                source = PRIVATE + body + ("Go.\n" if leaving == "stop" else "")
                with self.subTest(f"{leaving} in {block}"), self.assertRaises(EnglishError) as caught:
                    compile_source(source)
                self.assertIn("reveal private", caught.exception.message)

    def test_a_public_reason_is_accepted(self):
        for block in ("Try:\n  {}\nEither way:\n  Say \"e\".\n", RACE + "  {}\n  Wait for 3 seconds.\n"):
            compile_source(PRIVATE + block.format("If Nib's loot is 1, end the program.") + "Add 1 to Grub's loot.\n")


SEND = 'Write "x" to the file "x.txt".\n'
CHECK = "To check:\n  If Nib's pin is 1:\n    End the program.\n"
FLEE = "To flee:\n  End the program.\n"
TRIP = 'To trip:\n  Fail because "slipped".\n'
DIVIDE = "Let q be 1 / (Nib's pin - 7).\n"
LATER = "Meanwhile:\n  Wait for 5 seconds.\n  " + SEND
PRIVATELY = "If Nib's pin is 1:\n  "


class WaysOutOfTheProgram(unittest.TestCase):
    def test_a_send_that_private_data_can_keep_from_happening_is_refused(self):
        ends, stalls, fails = "can make it end the program", "can keep it waiting for ever", "it can fail because of"
        cases = {
            "a verb ends it": (CHECK + "Check.\n" + SEND, ends),
            "no Try catches an end": (CHECK + 'Try:\n  Check.\nIf that fails, say "x".\n' + SEND, ends),
            "a reaction ends it": (
                "Whenever Grub's loot changes:\n  If Nib's pin is 1:\n    End the program.\nAdd 1 to Grub's loot.\n" + SEND, ends),
            "a settled block ends it": (
                "Whenever everything has settled:\n  If Nib's pin is 1:\n    End the program.\n"
                "Add 1 to Grub's loot.\nWait for 1 second.\n" + SEND, ends),
            "a private call ends it": (FLEE + PRIVATELY + "Flee.\n" + SEND, ends),
            "a private call fails": (TRIP + PRIVATELY + "Trip.\n" + SEND, fails),
            "through two verbs": (TRIP + "To go:\n  Trip.\n" + PRIVATELY + "Go.\n" + SEND, fails),
            "background work fails": ("Meanwhile:\n  " + DIVIDE + "Wait for 2 seconds.\n" + SEND, fails),
            "before background work sends": (LATER + DIVIDE, fails),
            "before a verb's background work sends": ("To hum:\n  " + LATER.replace("\n  ", "\n    ") + "Hum.\n" + DIVIDE, fails),
            "a neighbour fails first": (
                TOGETHER + "  If 1 is 1:\n    Wait for 5 seconds.\n    " + SEND + "  If 1 is 1:\n    " + DIVIDE, fails),
            "a wait that may never end": ("Wait until Nib's pin is 8.\n" + SEND, stalls),
            "a private wait": (PRIVATELY + "Wait until Grub's loot is 3.\n" + SEND, stalls),
            "the round before": (CHECK + "Repeat 2 times:\n  " + SEND + "  Check.\n", ends),
        }
        for name, (body, words) in cases.items():
            with self.subTest(name), self.assertRaises(EnglishError) as caught:
                compile_source(PRIVATE + body)
            self.assertIn(words, caught.exception.message)

    def test_a_send_that_always_happens_is_accepted(self):
        cases = {
            "sent before": SEND + CHECK + "Check.\n",
            "a public end": FLEE + "If Grub's loot is 1:\n  Flee.\n" + SEND,
            "a private call that can't fail": "To nap:\n  Wait for 1 second.\n" + PRIVATELY + "Nap.\n" + SEND,
            "a limited wait": "Try within 5 seconds:\n  Wait until Nib's pin is 8.\nIf that fails, say \"x\".\n" + SEND,
            "a wait that a race gives up": RACE + "  Wait until Nib's pin is 8.\n  Wait for 3 seconds.\n" + SEND,
            "background work that catches its failure": (
                "Meanwhile:\n  Try:\n    " + DIVIDE + '  If that fails, say "x".\n' + SEND),
            "background work that only stalls": "Meanwhile:\n  Wait until Nib's pin is 8.\n" + SEND,
            "nothing sent": CHECK + "Check.\nAdd 1 to Grub's loot.\n",
        }
        for name, body in cases.items():
            with self.subTest(name):
                compile_source(PRIVATE + body)


class NativeBuilds(unittest.TestCase):
    def test_what_c_would_do_differently_is_refused(self):
        cases = {
            "end": (RACE + "  End the program.\n  Wait for 1 second.\n", '"End the program." in a sentence done at the same time'),
            "stop": ("To go:\n  " + TOGETHER + "    Stop.\n    Wait for 1 second.\nGo.\n", '"Stop." in a sentence done at the same time'),
            "stop repeating": (
                "Repeat 2 times:\n  " + RACE + "    Stop repeating.\n    Wait for 1 second.\n", "leaving a loop from a sentence"),
            "either way": (HUM + RACE + "  Hum.\n  Wait for 1 second.\n", '"Either way:" in a sentence done at the same time'),
            "a timeout nobody catches there": (SHUT, "does not catch its limit"),
        }
        for name, (body, words) in cases.items():
            with self.subTest(name), self.assertRaises(UnsupportedSemanticsError) as caught:
                emit_c_program(compile_source(WORLD + body, name="program.english"), "program.english")
            self.assertIn(words, str(caught.exception))

    def test_what_c_does_alike_still_builds(self):
        cases = {
            "leaving a loop inside the strand": (
                "To look:\n  Repeat 3 times:\n    Wait for 1 second.\n    Stop repeating.\n" + RACE + "  Look.\n  Wait for 3 seconds.\n"),
            "stopping a verb of the strand": (
                "To look:\n  Wait for 1 second.\n  If 1 is 1, stop.\n  Say \"no\".\n" + RACE + "  Look.\n  Wait for 3 seconds.\n"),
            "a caught timeout": 'Try within 1 second:\n  Wait for 9 seconds.\nIf that fails because of a timeout, say "late".\n',
            "a timeout at the top": 'Try within 1 second:\n  Wait for 9 seconds.\nEither way:\n  Say "shut".\n',
        }
        for name, body in cases.items():
            with self.subTest(name):
                emit_c_program(compile_source(WORLD + body, name="program.english"), "program.english")


if __name__ == "__main__":
    unittest.main()
