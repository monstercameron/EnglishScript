import asyncio
import unittest

from englishscript import compile_source
from englishscript._examples import run_all
from englishscript.lexer import EnglishError

SEEDED = "Use the random library.\nSeed randomness with 4.\n"
DRAW = "Draw a whole number from 1 to 1000 and let {} be the result.\n"
GUEST = SEEDED + """A guest has a private pin (number), a log (number) and a private hand (list of numbers).
There is a guest called Ada whose pin is 3 and whose log is 0.
A guest's pin is never more than 700.
"""
LATER = DRAW.format("after") + "Set Ada's log to after.\n"
CAUGHT = 'If that fails:\n  Say "no".\n'


def said(source, **listeners):
    out = []
    compile_source(source).run(out=out.append, **listeners)
    return [line.strip() for line in out]


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    return None


class AttemptsDrawAnew(unittest.TestCase):
    def test_each_attempt_draws_other_numbers_and_a_run_repeats(self):
        source = (SEEDED + "Try up to 4 times:\n  " + DRAW.format("roll") + '  Say roll.\n  Fail because "no".\n'
                  "If that fails:\n  " + DRAW.format("late") + "  Say late.\n")
        for each in (source, source.replace("4 times", "4 times, waiting 1 second between attempts")):
            drawn = said(each)
            self.assertEqual(len(set(drawn[:4])), 4)
            self.assertEqual(drawn[4], drawn[0])
            self.assertEqual(said(each), drawn)

    def test_a_try_inside_an_attempt_does_not_bring_the_same_numbers_back(self):
        for inner, count in (("  Try:\n", 3), ("  Try up to 2 times:\n", 6)):
            drawn = said(SEEDED + "Try up to 3 times:\n" + inner + "    " + DRAW.format("roll")
                         + '    Say roll.\n    Fail because "x".\n  If that fails:\n    Fail because "y".\n' + CAUGHT)
            self.assertEqual(len(set(drawn[:-1])), count)

    def test_a_plain_try_puts_the_numbers_back(self):
        drawn = said(SEEDED + "Try:\n  " + DRAW.format("roll") + '  Say roll.\n  Fail because "no".\nIf that fails:\n  '
                     + DRAW.format("late") + "  Say late.\n")
        self.assertEqual(drawn[0], drawn[1])


class DrawsTellOfPrivateData(unittest.TestCase):
    def test_what_a_private_value_decides_about_draws_is_private(self):
        waste = "  " + DRAW.format("waste")
        raised = "Set Ada's pin to Ada's pin + 400.\n"
        for name, body in {
            "bounds": "Draw a whole number from Ada's pin to Ada's pin and set Ada's log to the result.\n",
            "bounds before": "Draw a whole number from 1 to Ada's pin and ignore the result.\n" + LATER,
            "condition": "If Ada's pin is more than 5:\n" + waste + LATER,
            "bounds of a later draw": LATER + "Draw a whole number from 1 to Ada's pin and ignore the result.\n",
            "seed": "Seed randomness with Ada's pin.\n" + LATER,
            "seed through a role": "To begin with a start (number):\n  Seed randomness with the start.\n"
                                   "Begin with Ada's pin.\n" + LATER,
            "failure": "Try:\n" + waste + "  " + raised + CAUGHT + LATER,
            "waiting failure": "Try:\n" + waste + "  Wait for 1 second.\n  " + raised + CAUGHT + LATER,
            "attempts": "Try up to 3 times:\n  " + raised + CAUGHT + LATER,
            "failure of a verb": "To roll:\n" + waste + "Try:\n  Roll.\n  " + raised + CAUGHT + LATER,
            "length shuffled": "Add 1 to Ada's hand.\nShuffle Ada's hand.\n" + LATER,
            "length picked from": "Add 1 to Ada's hand.\nPick from Ada's hand and ignore the result.\n" + LATER,
        }.items():
            with self.subTest(name):
                self.assertIn("private", refusal(GUEST + body) or "accepted")

    def test_draws_at_another_place_or_in_a_worker_count_too(self):
        lines = GUEST.splitlines(keepends=True)
        guest = "".join([*lines[:3], "A guest lives on the server.\n", *lines[3:]])
        crossing = ("To go:\n  On the customer device:\n    Try:\n      On the server:\n{}"
                    '    If that fails because of a network outage:\n      Say "offline".\nGo.\n')
        worker = 'Supervise worker "w" with up to 2 restarts in 10 seconds, waiting 1 second between attempts:\n{}'
        private = "If Ada's pin is more than 5:\n  " + DRAW.format("waste")
        failing = DRAW.format("waste") + "Wait for 1 second.\nLet share be 1 / (Ada's pin - 3).\n"
        for name, around, indent, body, refused in (
                ("crossing", crossing, " " * 8, private, True), ("worker", worker, "  ", private, True),
                ("worker that fails", worker, "  ", failing, True),
                ("public crossing", crossing, " " * 8, DRAW.format("waste"), False),
                ("public worker", worker, "  ", DRAW.format("waste"), False)):
            with self.subTest(name):
                block = around.format("".join(indent + line for line in body.splitlines(keepends=True)))
                message = refusal(guest + block + LATER)
                self.assertIn("private", message or "accepted") if refused else self.assertIsNone(message)

    def test_draws_that_stay_private_are_accepted(self):
        for name, body in {
            "only private": "Draw a whole number from 1 to Ada's pin and set Ada's pin to the result.\n",
            "private hand": "Add 1 to Ada's hand.\nShuffle Ada's hand.\n",
            "public into private": "Draw a whole number from 1 to 6 and set Ada's pin to the result.\n" + LATER,
        }.items():
            with self.subTest(name):
                self.assertIsNone(refusal(GUEST + body))

    def test_an_opinion_that_decides_the_attempts_reaches_later_draws(self):
        source = SEEDED + """A refund has an amount (number).
There is a refund called Case whose amount is 0.
A refund's amount may never depend on an unconfirmed opinion.
Try up to 3 times:
  Ask the model "How much?" and let guess (number) be the reply.
  If guess is less than 3:
    Fail because "small".
""" + CAUGHT + DRAW.format("after") + "Set Case's amount to after.\n"
        self.assertIn("unconfirmed opinion", refusal(source) or "accepted")


JUDGED = 'Judge "It is good." about "tea" and let {} (percent) be the chance.\n'


class StrandsThatAsk(unittest.TestCase):
    def heard(self, source, replies, kind):
        replies, out = iter(replies), []

        async def listener(*_):
            reply = next(replies)
            await asyncio.sleep(0.01)
            return reply
        asyncio.run(asyncio.wait_for(compile_source(source).run_async(out=out.append, **{kind: listener}), 20))
        return [line.strip() for line in out]

    def test_the_first_answer_kept_stays(self):
        model = 'Ask the model "N?" and let {} (percent) be the reply.\n'
        for kind, form, replies in (("judge", JUDGED, [0.1, 0.9]), ("model", model, ["10%", "90%"])):
            with self.subTest(kind):
                out = self.heard("Meanwhile:\n  " + form.format("early") + "  Say early.\n" + form.format("first")
                                 + "Wait for 0.1 seconds.\n" + form.format("last") + 'Say "{first} {last}".\n', replies, kind)
                self.assertEqual(sorted(out), ["10%", "10% 10%"])

    def test_a_kept_reply_that_no_longer_meets_its_condition_is_asked_for_again(self):
        source = ('Let the floor be 1.\nTo choose:\n  Ask the model "N?" and let one (number) be the reply where one is '
                  "more than the floor.\n  Say one.\nChoose.\nSet the floor to 5.\nChoose.\n")
        self.assertEqual(self.heard(source, ["3", "9"], "model"), ["3", "9"])

    def example(self, body, replies):
        asking = 'Ask the model "{}" and let {} (text) be the reply.\n'
        report = run_all(compile_source(
            "To tell left:\n  " + asking.format("left", "one") + "  Say one.\nTo tell other:\n  "
            + asking.format("other", "two") + '  Say two.\nTo rest:\n  Wait for 1 second.\nExample "e":\n  The model replies:\n'
            + "".join(f'    "{reply}".\n' for reply in replies) + body.replace("ASK", asking.format("later", "three").strip())))
        return [one.fact for run in report.runs for one in run.outcomes if not one.held]

    def test_replies_are_in_order_when_the_strands_are(self):
        both = "  At the same time:\n    Tell left.\n    Rest.\n"
        self.assertEqual(self.example(both + '  ASK\n  Expect three to be "b".\n', "ab"), [])
        self.assertEqual(self.example("  ASK\n" + both, "ab"), [])
        self.assertEqual(self.example("  Whichever succeeds first:\n    Tell left.\n    Rest.\n  ASK\n", "ab"), [])

    def test_replies_are_refused_when_no_order_is_settled(self):
        for body in ("  At the same time:\n    Tell left.\n    Tell other.\n",
                     "  Meanwhile:\n    Tell left.\n  Wait for 2 seconds.\n  ASK\n"):
            with self.subTest(body):
                self.assertIn("Two things done at once", self.example(body, "ab")[0])


if __name__ == "__main__":
    unittest.main()
