import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript._allowance import AllowanceFrame, ExecutionProfile, MeteredReply
from englishscript._semantic_filter import filter_semantically
from englishscript.compiler import judge_key, judge_request
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing, World


def source_for(count, cap):
    declarations = [
        "EnglishScript 1.17.",
        "An article has a status (text).",
    ]
    declarations.extend(
        f'There is an article called A{index} whose status is "published".'
        for index in range(count)
    )
    declarations.extend([
        "An allowance called Research has a limit of $1.",
        "Try:",
        f"  Within an allowance of {cap} from Research:",
        "    Let matches be all articles where:",
        '      According to a judge, the article is useful with at least 80% confidence.',
        '    Say "accepted".',
        "If that fails because of an exhausted allowance:",
        '  Say "refused".',
    ])
    return "\n".join(declarations)


class SemanticAllowanceTests(unittest.TestCase):
    def test_f4_allowance_can_bound_query_and_settles_actual_usage(self):
        program = compile_source(source_for(2, "$0.02"))
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 100, 100)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        output = []
        world = program.run(out=output.append, judges=judge_batch)

        self.assertEqual(output, ["accepted"])
        self.assertEqual([len(batch) for batch in calls], [2])
        self.assertEqual(world.external_spend[("named-allowance", "research")], Fraction(1, 500))

    def test_insufficient_allowance_refuses_before_any_batch_dispatch(self):
        program = compile_source(source_for(33, "$0.03"))
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        output = []
        world = program.run(out=output.append, judges=judge_batch)

        self.assertEqual(output, ["refused"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_async_query_preflights_all_chunks_and_settles_each_reply(self):
        program = compile_source(source_for(33, "$0.04"))
        calls = []

        async def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 100, 100)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        output = []

        import asyncio
        world = asyncio.run(program.run_async(out=output.append, judges=judge_batch))

        self.assertEqual(output, ["accepted"])
        self.assertEqual([len(batch) for batch in calls], [32, 1])
        self.assertEqual(world.external_spend[("named-allowance", "research")], Fraction(1, 250))

    def test_runtime_call_outside_allowance_cannot_bypass_compile_time_guard(self):
        calls = []
        def judge_batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]
        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = World(out=lambda _: None, judges=judge_batch, testing=True)
        item = Thing("article", "A1", {}, serial=1)

        with self.assertRaises(EnglishError):
            filter_semantically(
                world.globals, [item], "article", [], "item", "Is it useful?",
                lambda value: value.name, Fraction(4, 5), None,
            )

        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_sequential_judge_can_use_allowance_when_every_call_is_preflighted(self):
        calls = []
        def judge_batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]
        judge_batch.sequential = True
        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = World(out=lambda _: None, judges=judge_batch, testing=True)
        world.allowance_stack.append(AllowanceFrame(("named-allowance", "test"), Fraction(1, 50), "test"))
        item = Thing("article", "A1", {}, serial=1)

        result = filter_semantically(
            world.globals, [item], "article", [], "item", "Is it useful?",
            lambda value: value.name, Fraction(4, 5), None,
        )

        self.assertEqual([value.name for value in result], ["A1"])
        self.assertEqual([len(batch) for batch in calls], [1])
        self.assertEqual(world.external_spend[("named-allowance", "test")], Fraction(1, 50))

    def test_async_sequential_judges_settle_each_preflighted_call(self):
        import asyncio
        program = compile_source(source_for(2, "$0.04"))
        calls = []

        async def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 100, 100)

        judge_batch.sequential = True
        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        output = []
        world = asyncio.run(program.run_async(out=output.append, judges=judge_batch))

        self.assertEqual(output, ["accepted"])
        self.assertEqual([len(batch) for batch in calls], [1, 1])
        self.assertEqual(world.external_spend[("named-allowance", "research")], Fraction(1, 250))

    def test_sequential_explicit_limit_preflights_all_calls_before_dispatch(self):
        calls = []
        def judge_batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]
        judge_batch.sequential = True
        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = World(out=lambda _: None, judges=judge_batch, testing=True)
        world.allowance_stack.append(AllowanceFrame(("named-allowance", "test"), Fraction(3, 100), "test"))
        items = [Thing("article", "A1", {}, serial=1), Thing("article", "A2", {}, serial=2)]

        with self.assertRaises(EnglishError):
            filter_semantically(
                world.globals, items, "article", [], "item", "Is it useful?",
                lambda value: value.name, Fraction(4, 5), 2,
            )

        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_replayed_judge_failure_is_consumed_before_reservation(self):
        calls = []
        def judge_batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]
        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = World(out=lambda _: None, judges=judge_batch, testing=True)
        world.allowance_stack.append(AllowanceFrame(("named-allowance", "test"), Fraction(1), "test"))
        item = Thing("article", "A1", {}, serial=1)
        request = judge_request("Is it useful?", item.name, None)
        error = EnglishError("replayed judgement failed")
        world.given[judge_key(request, world.handler_identity("judge"))] = error

        with self.assertRaisesRegex(EnglishError, "replayed judgement failed"):
            filter_semantically(
                world.globals, [item], "article", [], "item", "Is it useful?",
                lambda value: value.name, Fraction(4, 5), None,
            )

        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_cached_results_reduce_the_preflighted_fanout(self):
        calls = []
        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 100, 100)
        judge_batch.f4_profile = lambda kind, requests: ExecutionProfile(
            1000 * len(requests), 1000 * len(requests), Fraction(10), Fraction(10)
        )
        world = World(out=lambda _: None, judges=judge_batch, testing=True)
        world.allowance_stack.append(AllowanceFrame(("named-allowance", "test"), Fraction(1, 50), "test"))
        cached = Thing("article", "Cached", {}, serial=1)
        fresh = Thing("article", "Fresh", {}, serial=2)
        request = judge_request("Is it useful?", cached.name, None)
        world.answers[judge_key(request, world.handler_identity("judge"))] = Fraction(9, 10)

        result = filter_semantically(
            world.globals, [cached, fresh], "article", [], "item", "Is it useful?",
            lambda value: value.name, Fraction(4, 5), None,
        )

        self.assertEqual([value.name for value in result], ["Cached", "Fresh"])
        self.assertEqual([len(batch) for batch in calls], [1])
        self.assertEqual(world.external_spend[("named-allowance", "test")], Fraction(1, 500))

    def test_missing_profile_refuses_before_dispatch(self):
        program = compile_source(source_for(2, "$0.02"))
        calls = []
        output = []
        world = program.run(
            out=output.append,
            judges=lambda requests: calls.append(requests) or [0.9 for _ in requests],
        )

        self.assertEqual(output, ["refused"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})


if __name__ == "__main__":
    unittest.main()
