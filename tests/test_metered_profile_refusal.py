import asyncio
from fractions import Fraction
import unittest
from unittest.mock import Mock, patch

from englishscript import _profiles
from englishscript._allowance import AllowanceFrame, ExecutionProfile, MeteredReply
from englishscript._profiles import Profile, ProfileRun
from englishscript.compiler import metered_answer, metered_call
from englishscript.runtime import World
from englishscript.lexer import EnglishError


PROFILE = ExecutionProfile(10, 5, Fraction(1_000_000), Fraction(1_000_000))


class Listener:
    f4_profile = {"judge": PROFILE}

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.answer


def allowance_world():
    world = World(out=lambda _text: None)
    world.allowance_stack = [
        AllowanceFrame(("inner", 1), Fraction(100), "inner"),
        AllowanceFrame(("outer", 1), Fraction(50), "outer"),
    ]
    world.external_spend = {
        ("inner", 1): Fraction(3),
        ("outer", 1): Fraction(7),
    }
    return world


def exhausted_profile_run(name):
    run = ProfileRun(Profile(name, max_calls=1, max_generated_tokens=100))
    run.calls = 1
    return run


class MeteredProfileRefusalTests(unittest.TestCase):
    def test_sync_profile_refusal_releases_all_nested_allowance_reservations(self):
        world = allowance_world()
        listener = Listener(MeteredReply("answer", 1, 1))
        world.push_handler("execution_profile", exhausted_profile_run("inner"))
        world.push_handler("execution_profile", exhausted_profile_run("outer"))
        with self.assertRaises(EnglishError):
            metered_call(world, "judge", listener, "question")
        self.assertEqual(listener.calls, [])
        self.assertEqual(world.external_spend, {("inner", 1): Fraction(3), ("outer", 1): Fraction(7)})

    def test_async_profile_refusal_releases_all_nested_allowance_reservations(self):
        world = allowance_world()
        listener = Listener(MeteredReply("answer", 1, 1))
        world.push_handler("execution_profile", exhausted_profile_run("inner"))
        world.push_handler("execution_profile", exhausted_profile_run("outer"))
        listened = Mock()
        with patch("englishscript.compiler.listened", listened):
            with self.assertRaises(EnglishError):
                asyncio.run(metered_answer(world, "judge", listener, "question"))
        self.assertEqual(listener.calls, [])
        listened.assert_not_called()
        self.assertEqual(world.external_spend, {("inner", 1): Fraction(3), ("outer", 1): Fraction(7)})

    def test_sync_pre_dispatch_deadline_refusal_restores_allowance_and_profile_reservations(self):
        world = allowance_world()
        listener = Listener(MeteredReply("answer", 1, 1))
        ticks = iter((0.0, 0.0, 2.0, 2.0))
        run = ProfileRun(Profile("timed", max_calls=2, max_generated_tokens=100, max_seconds=Fraction(1)),
                         clock=lambda: next(ticks, 2.0))
        world.push_handler("execution_profile", run)
        with self.assertRaises(EnglishError):
            metered_call(world, "judge", listener, "question")
        self.assertEqual(listener.calls, [])
        self.assertEqual(run.calls, 0)
        self.assertEqual(run.pending_tokens, [])
        self.assertEqual(world.external_spend, {("inner", 1): Fraction(3), ("outer", 1): Fraction(7)})

    def test_async_pre_dispatch_deadline_refusal_restores_both_reservations(self):
        world = allowance_world()
        listener = Listener(MeteredReply("answer", 1, 1))
        ticks = iter((0.0, 0.0, 2.0, 2.0))
        run = ProfileRun(Profile("timed", max_calls=2, max_generated_tokens=100, max_seconds=Fraction(1)),
                         clock=lambda: next(ticks, 2.0))
        world.push_handler("execution_profile", run)
        with self.assertRaises(EnglishError):
            asyncio.run(metered_answer(world, "judge", listener, "question"))
        self.assertEqual(listener.calls, [])
        self.assertEqual(run.calls, 0)
        self.assertEqual(run.pending_tokens, [])
        self.assertEqual(world.external_spend, {("inner", 1): Fraction(3), ("outer", 1): Fraction(7)})

    def test_dispatched_sync_and_async_calls_keep_actual_nested_cost(self):
        for asynchronous in (False, True):
            with self.subTest(asynchronous=asynchronous):
                world = allowance_world()
                listener = Listener(MeteredReply("answer", 2, 3))
                if asynchronous:
                    async def immediate(fn, *args):
                        return fn(*args)

                    with patch("englishscript.compiler.listened", immediate):
                        answer = asyncio.run(metered_answer(world, "judge", listener, "question"))
                else:
                    answer = metered_call(world, "judge", listener, "question")
                self.assertEqual(answer, "answer")
                self.assertEqual(len(listener.calls), 1)
                self.assertEqual(world.external_spend, {("inner", 1): Fraction(8), ("outer", 1): Fraction(12)})


if __name__ == "__main__":
    unittest.main()
