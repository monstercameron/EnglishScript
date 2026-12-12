import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile
from englishscript._profiles import (
    Profile, ProfileRun, active_effort, await_reply, check_deadline, current_provider_context,
    invoke_sync, reserve_call,
)
from englishscript.runtime import World


class NamedProfileLimitTests(unittest.TestCase):
    def test_time_and_effort_are_declared_and_legacy_defaults_remain(self):
        program = compile_source(
            "Quick consideration is a thinking profile with:\n"
            "  at most 2 model calls.\n"
            "  at most 400 generated tokens.\n"
            "  within 1.5 seconds.\n"
            "  effort low.\n"
        )
        quick = program.compiler.execution_profiles[program.compiler.main]["quick consideration"]
        self.assertEqual(quick.max_seconds, Fraction(3, 2))
        self.assertEqual(quick.effort, "low")

        legacy = compile_source(
            "Quick consideration is a thinking profile with:\n"
            "  at most 2 model calls.\n"
            "  at most 400 generated tokens.\n"
        )
        default = legacy.compiler.execution_profiles[legacy.compiler.main]["quick consideration"]
        self.assertIsNone(default.max_seconds)
        self.assertEqual(default.effort, "medium")

    def test_invalid_or_duplicate_time_and_effort_are_rejected(self):
        for lines in (
            "  within 0 seconds.\n",
            "  within 1 seconds.\n  within 2 seconds.\n",
            "  effort low.\n  effort high.\n",
            "  effort urgently.\n",
        ):
            source = (
                "Quick consideration is a thinking profile with:\n"
                "  at most 2 model calls.\n"
                "  at most 400 generated tokens.\n"
                + lines
            )
            with self.subTest(lines=lines), self.assertRaises(EnglishError):
                compile_source(source)

    def test_expired_profile_blocks_provider_dispatch(self):
        now = [10.0]
        run = ProfileRun(Profile("quick", 3, 100, Fraction(1), "low"), clock=lambda: now[0])
        world = World(testing=True)
        world.push_handler("execution_profile", run)
        now[0] = 11.0
        dispatched = []
        with self.assertRaisesRegex(EnglishError, "time limit"):
            reservation = reserve_call(world, object(), "model")
            dispatched.append(reservation)
        self.assertEqual(dispatched, [])
        self.assertEqual(run.calls, 0)

    def test_nested_profiles_share_outer_deadline_and_use_lower_effort(self):
        now = [0.0]
        outer = ProfileRun(Profile("careful", 5, 1000, Fraction(5), "high"), clock=lambda: now[0])
        inner = ProfileRun(Profile("quick", 2, 200, Fraction(10), "low"), clock=lambda: now[0])
        world = World(testing=True)
        world.push_handler("execution_profile", outer)
        world.push_handler("execution_profile", inner)
        self.assertEqual(active_effort(world), "low")
        now[0] = 5.0
        with self.assertRaisesRegex(EnglishError, "time limit"):
            check_deadline(((outer, inner), 0))

    def test_sync_reply_crossing_deadline_is_rejected_before_next_dispatch(self):
        now = [0.0]
        run = ProfileRun(Profile("quick", 2, 100, Fraction(1), "low"), clock=lambda: now[0])
        world = World(testing=True)
        world.push_handler("execution_profile", run)
        listener = type("Listener", (), {
            "f4_profile": ExecutionProfile(1000, 100, Fraction(0), Fraction(0)),
        })()
        reservation = reserve_call(world, listener, "model")

        def slow_reply():
            now[0] = 1.0
            return "late"

        with self.assertRaisesRegex(EnglishError, "time limit"):
            invoke_sync(reservation, slow_reply)
        with self.assertRaisesRegex(EnglishError, "time limit"):
            reserve_call(world, listener, "model")
        self.assertEqual(run.calls, 1)

    def test_async_reply_that_finishes_after_deadline_is_refused(self):
        async def scenario():
            now = [0.0]
            run = ProfileRun(Profile("quick", 1, 100, Fraction(2), "low"), clock=lambda: now[0])

            async def slow_reply():
                now[0] = 2.0
                return "late"

            with self.assertRaisesRegex(EnglishError, "time limit"):
                await await_reply(((run,), 20), slow_reply())

        asyncio.run(scenario())

    def test_provider_context_is_isolated_across_concurrent_calls(self):
        async def scenario():
            worlds = []
            reservations = []
            for effort in ("low", "high"):
                run = ProfileRun(Profile(effort, 1, 100, Fraction(3), effort))
                world = World(testing=True)
                world.push_handler("execution_profile", run)
                listener = type("Listener", (), {
                    "f4_profile": ExecutionProfile(1000, 100, Fraction(0), Fraction(0)),
                })()
                worlds.append(world)
                reservations.append(reserve_call(world, listener, "model"))

            async def read_context(reservation):
                async def listener_reply():
                    context = current_provider_context()
                    await asyncio.sleep(0)
                    return context
                return await await_reply(reservation, listener_reply())

            low, high = await asyncio.gather(*(read_context(item) for item in reservations))
            self.assertEqual(low.effort, "low")
            self.assertEqual(high.effort, "high")
            self.assertGreater(low.remaining_seconds, 0)
            self.assertGreater(high.remaining_seconds, 0)
            self.assertIsNone(current_provider_context())

        asyncio.run(scenario())

    def test_sync_provider_context_is_restored_after_listener(self):
        run = ProfileRun(Profile("quick", 1, 100, Fraction(3), "low"))
        world = World(testing=True)
        world.push_handler("execution_profile", run)
        listener = type("Listener", (), {
            "f4_profile": ExecutionProfile(1000, 100, Fraction(0), Fraction(0)),
        })()
        reservation = reserve_call(world, listener, "model")
        result = invoke_sync(reservation, current_provider_context)
        self.assertEqual(result.effort, "low")
        self.assertIsNone(current_provider_context())


if __name__ == "__main__":
    unittest.main()
