import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply
from englishscript._profiles import Profile, ProfileRun, observe_reply, reserve_call, visible_profiles
from englishscript.compiler import Compiler, Unit
from englishscript.runtime import World


def profile_source(body, calls=1, tokens=100):
    return (
        "Quick consideration is a thinking profile with:\n"
        f"  at most {calls} model calls.\n"
        f"  at most {tokens} generated tokens.\n"
        "With quick consideration:\n"
        + "".join(f"  {line}\n" for line in body.splitlines())
    )


class Metered:
    def __init__(self, replies, max_output=100):
        self.replies = list(replies)
        self.f4_profile = ExecutionProfile(1000, max_output, Fraction(0), Fraction(0))
        self.calls = 0

    def __call__(self, *args):
        self.calls += 1
        reply = self.replies.pop(0)
        return reply


class NamedProfileTests(unittest.TestCase):
    def test_one_call_profile_runs_and_restores_scope(self):
        source = profile_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            "Say response."
        )
        listener = Metered([MeteredReply("ok", 10, 20)])
        output = []
        compile_source(source).run(output.append, model=listener)
        self.assertEqual(output, ["ok"])
        self.assertEqual(listener.calls, 1)

    def test_each_with_block_gets_a_fresh_budget(self):
        first = 'Ask the model "First" and let first (text) be the reply.'
        second = 'Ask the model "Second" and let second (text) be the reply.'
        source = profile_source(first, calls=1, tokens=100)
        source += "With quick consideration:\n  " + second + "\n"
        listener = Metered([MeteredReply("one", 10, 60), MeteredReply("two", 10, 60)])
        output = []
        compile_source(source).run(output.append, model=listener)
        self.assertEqual(listener.calls, 2)

    def test_nested_profile_cannot_bypass_its_outer_call_cap(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "Careful consideration is a thinking profile with:\n"
            "  at most 3 model calls.\n"
            "  at most 100 generated tokens.\n"
            "With quick consideration:\n"
            "  With careful consideration:\n"
            '    Ask the model "First" and let first (text) be the reply.\n'
            '    Ask the model "Second" and let second (text) be the reply.\n'
        )
        listener = Metered([MeteredReply("one", 10, 10), MeteredReply("two", 10, 10)])
        with self.assertRaisesRegex(EnglishError, "An active profile has no model calls remaining"):
            compile_source(source).run(lambda _text: None, model=listener)
        self.assertEqual(listener.calls, 1)

    def test_worst_case_response_bound_is_reserved_before_dispatch(self):
        run = ProfileRun(Profile("small", 2, 100))
        world = World(testing=True)
        world.push_handler("execution_profile", run)
        listener = Metered([], max_output=60)
        reservation = reserve_call(world, listener, "model")
        with self.assertRaisesRegex(EnglishError, "this response bound"):
            reserve_call(world, listener, "model")
        self.assertEqual(run.calls, 1)
        self.assertEqual(run.pending_tokens, [60])
        self.assertEqual(reservation, ((run,), 60))


    def test_mixed_reservations_settle_against_their_own_bounds_in_reverse_order(self):
        run = ProfileRun(Profile("mixed", 2, 100))
        world = World(testing=True)
        world.push_handler("execution_profile", run)
        listener = Metered([], max_output=100)
        listener.f4_profile = {
            "small": ExecutionProfile(1000, 20, Fraction(0), Fraction(0)),
            "large": ExecutionProfile(1000, 80, Fraction(0), Fraction(0)),
        }
        small = reserve_call(world, listener, "small")
        large = reserve_call(world, listener, "large")

        observe_reply(small, MeteredReply("small reply", 0, 15))
        observe_reply(large, MeteredReply("large reply", 0, 70))

        self.assertEqual(run.generated_tokens, 85)
        self.assertEqual(run.pending_tokens, [])


    def test_profiles_follow_declaring_unit_visibility(self):
        compiler = Compiler()
        chapter = Unit("chapter", "policy")
        compiler.main.uses.add(chapter)
        chapter.shares = {"shared profile"}
        compiler.execution_profiles = {
            compiler.main: {
                "local profile": Profile("local profile", 1, 10, unit=compiler.main),
            },
            chapter: {
                "shared profile": Profile("shared profile", 1, 10, unit=chapter),
                "private profile": Profile("private profile", 1, 10, unit=chapter),
            },
        }
        compiler.unit = compiler.main
        self.assertEqual(set(visible_profiles(compiler)), {"local profile", "shared profile"})
        compiler.unit = chapter
        self.assertEqual(set(visible_profiles(compiler)), {"shared profile", "private profile"})

    def test_no_profile_reservation_passes_reply_through(self):
        reply = MeteredReply("unscoped", 2, 3)
        self.assertIs(observe_reply(None, reply), reply)

    def test_call_cap_blocks_before_the_second_provider_call(self):
        body = (
            'Ask the model "First" and let first (text) be the reply.\n'
            'Ask the model "Second" and let second (text) be the reply.'
        )
        source = profile_source(body, calls=1)
        listener = Metered([MeteredReply("one", 10, 10), MeteredReply("two", 10, 10)])
        output = []
        with self.assertRaisesRegex(EnglishError, "no model calls remaining"):
            compile_source(source).run(output.append, model=listener)
        self.assertEqual(output, [])
        self.assertEqual(listener.calls, 1)

    def test_total_generated_usage_over_cap_refuses_the_answer(self):
        source = profile_source('Ask the model "Review" and let response (text) be the reply.', tokens=50)
        listener = Metered([MeteredReply("too much", 10, 51)], max_output=50)
        output = []
        with self.assertRaisesRegex(EnglishError, "reserved response bound"):
            compile_source(source).run(output.append, model=listener)
        self.assertEqual(output, [])

    def test_unknown_listener_response_bound_fails_before_call(self):
        source = profile_source('Ask the model "Review" and let response (text) be the reply.')
        calls = []

        def listener(*args):
            calls.append(args)
            return "unmetered"

        output = []
        with self.assertRaisesRegex(EnglishError, "response bound is unknown"):
            compile_source(source).run(output.append, model=listener)
        self.assertEqual(output, [])
        self.assertEqual(calls, [])

    def test_unsupported_or_invalid_profile_field_is_refused(self):
        for option in ("effort urgently.", "within 0 seconds.", "swap-check comparisons."):
            source = (
                "Quick consideration is a thinking profile with:\n"
                "  at most 1 model call.\n"
                "  at most 100 generated tokens.\n"
                f"  {option}\n"
            )
            with self.subTest(option=option), self.assertRaises(EnglishError):
                compile_source(source)

    def test_unknown_profile_name_is_refused(self):
        with self.assertRaises(EnglishError):
            compile_source("With quick consideration:\n  Say 1.\n")


if __name__ == "__main__":
    unittest.main()
