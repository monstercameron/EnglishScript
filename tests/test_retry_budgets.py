import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply
from englishscript._profiles import Profile, ProfileRun


def profiled_source(body, calls=2, tokens=32):
    return (
        "Quick review is a thinking profile with:\n"
        f"  at most {calls} model calls.\n"
        f"  at most {tokens} generated tokens.\n"
        "Careful review is a thinking profile with:\n"
        "  at most 5 model calls.\n"
        "  at most 100 generated tokens.\n"
        "With quick review:\n"
        "  With careful review:\n"
        + "".join(f"    {line}\n" for line in body.splitlines())
    )


class ProfileEnforcementRegressionTests(unittest.TestCase):
    def test_invalid_reply_retry_is_charged_to_the_nested_call_budget(self):
        source = profiled_source(
            'Ask the model "Choose" and let decision (yes or no) be the reply.\n'
            "Say decision.",
            calls=1,
        )
        listener = type("Listener", (), {
            "f4_profile": ExecutionProfile(1000, 16, Fraction(0), Fraction(0)),
        })()
        listener.replies = [MeteredReply("perhaps", 1, 2), MeteredReply("yes", 1, 2)]
        listener.calls = 0

        def reply(*_args):
            listener.calls += 1
            return listener.replies.pop(0)

        listener.__class__.__call__ = lambda self, *args: reply(*args)
        with self.assertRaisesRegex(EnglishError, "no model calls remaining"):
            compile_source(source).run(out=lambda _text: None, model=listener)
        self.assertEqual(listener.calls, 1)

    def test_tool_follow_up_is_charged_to_outer_nested_call_cap(self):
        source = profiled_source(
            'Ask the model "Check audit" and let result (text) be the reply, allowing up to 1 call to:\n'
            "  Inspect audit.\n"
            "Say result.",
            calls=1,
        )
        source = source.replace(
            "Careful review is a thinking profile with:\n"
            "  at most 5 model calls.\n"
            "  at most 100 generated tokens.\n",
            "Careful review is a thinking profile with:\n"
            "  at most 5 model calls.\n"
            "  at most 100 generated tokens.\n"
            "To inspect audit, giving (text):\n"
            '  The answer is "checked".\n',
        )
        listener = type("Listener", (), {
            "f4_profile": ExecutionProfile(1000, 16, Fraction(0), Fraction(0)),
            "calls": 0,
        })()
        replies = [MeteredReply({"tool_call": {"name": "inspect audit", "args": {}}}, 1, 5),
                   MeteredReply("done", 1, 5)]

        def call(self, *_args):
            self.calls += 1
            return replies.pop(0)

        listener.__class__.__call__ = call
        with self.assertRaisesRegex(EnglishError, "no model calls remaining"):
            compile_source(source).run(out=lambda _text: None, model=listener)
        self.assertEqual(listener.calls, 1)

    def test_sync_late_reply_is_rejected_before_follow_up_dispatch(self):
        now = [0.0]
        quick = ProfileRun(Profile("quick", 2, 100, Fraction(1)), clock=lambda: now[0])
        careful = ProfileRun(Profile("careful", 5, 100, Fraction(5)), clock=lambda: now[0])
        listener = type("Listener", (), {
            "f4_profile": ExecutionProfile(1000, 10, Fraction(0), Fraction(0)),
            "calls": 0,
        })()

        def call(self, *_args):
            self.calls += 1
            now[0] = 1.0
            return MeteredReply("late", 1, 2)

        listener.__class__.__call__ = call
        from englishscript.compiler import metered_call
        from englishscript.runtime import World

        world = World(testing=True)
        world.push_handler("execution_profile", careful)
        world.push_handler("execution_profile", quick)
        with self.assertRaisesRegex(EnglishError, "time limit"):
            metered_call(world, "model", listener)
        with self.assertRaisesRegex(EnglishError, "time limit"):
            metered_call(world, "model", listener)
        self.assertEqual(listener.calls, 1)
        self.assertEqual(quick.calls, 1)
        self.assertEqual(careful.calls, 1)


if __name__ == "__main__":
    unittest.main()
