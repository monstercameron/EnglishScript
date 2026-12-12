import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply
from englishscript._profiles import current_provider_context


def source(tokens=32):
    return (
        "Quick review is a thinking profile with:\n"
        "  at most 2 model calls.\n"
        f"  at most {tokens} generated tokens.\n"
        "  effort low.\n"
        "To inspect audit, giving (text):\n"
        '  The answer is "checked".\n'
        "With quick review:\n"
        '  Ask the model "Check audit" and let result (text) be the reply, allowing up to 1 call to:\n'
        "    Inspect audit.\n"
        "  Say result.\n"
    )


def profile():
    return ExecutionProfile(1000, 16, Fraction(0), Fraction(0))


class ProfiledToolModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.f4_profile = profile()
        self.calls = []
        self.contexts = []

    def __call__(self, question, state, shape, complaint=None):
        self.calls.append((question, state, shape, complaint))
        self.contexts.append(current_provider_context())
        return self.replies.pop(0)


class ToolProfileBudgetTests(unittest.TestCase):
    def test_sync_tool_turns_use_profile_context_and_report_each_reply(self):
        model = ProfiledToolModel([
            MeteredReply({"tool_call": {"name": "inspect audit", "args": {}}}, 40, 5),
            MeteredReply("done", 30, 7),
        ])
        output = []

        compile_source(source()).run(out=output.append, model=model)

        self.assertEqual(output, ["done"])
        self.assertEqual(len(model.calls), 2)
        self.assertEqual([context.effort for context in model.contexts], ["low", "low"])
        self.assertEqual(model.calls[1][2]["tool_history"][0]["result"], "checked")

    def test_async_tool_turns_use_profile_context_and_report_each_reply(self):
        class AsyncModel(ProfiledToolModel):
            async def __call__(self, question, state, shape, complaint=None):
                self.calls.append((question, state, shape, complaint))
                self.contexts.append(current_provider_context())
                await asyncio.sleep(0)
                return self.replies.pop(0)

        async def run():
            model = AsyncModel([
                MeteredReply({"tool_call": {"name": "inspect audit", "args": {}}}, 40, 5),
                MeteredReply("done", 30, 7),
            ])
            output = []
            await compile_source(source()).run_async(out=output.append, model=model)
            self.assertEqual(output, ["done"])
            self.assertEqual(len(model.calls), 2)
            self.assertEqual([context.effort for context in model.contexts], ["low", "low"])
            self.assertEqual(model.calls[1][2]["tool_history"][0]["result"], "checked")

        asyncio.run(run())

    def test_reported_tool_turn_usage_exhausts_profile_before_next_dispatch(self):
        model = ProfiledToolModel([
            MeteredReply({"tool_call": {"name": "inspect audit", "args": {}}}, 40, 10),
            MeteredReply("done", 30, 1),
        ])

        with self.assertRaises(EnglishError) as raised:
            compile_source(source(tokens=25)).run(out=lambda _text: None, model=model)

        self.assertEqual(raised.exception.problem, "model budget")
        self.assertIn("response bound", raised.exception.message)
        self.assertEqual(len(model.calls), 1)


if __name__ == "__main__":
    unittest.main()
