import unittest
from fractions import Fraction

from englishscript._allowance import AllowanceFrame, ExecutionProfile, MeteredReply
from englishscript._profiles import Profile, ProfileRun
from englishscript._semantic_filter import filter_semantically
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing, World


def scan_world(listener, max_calls, max_tokens):
    world = World(out=lambda _: None, judges=listener, testing=True)
    run = ProfileRun(Profile("scan budget", max_calls, max_tokens))
    world.push_handler("execution_profile", run)
    return world, run


def articles(count):
    return [Thing("article", f"A{index}", {}, serial=index) for index in range(count)]


def scan(world, items, judge_limit):
    return filter_semantically(
        world.globals, items, "article", [], "item", "Is it useful?",
        lambda item: item.name, Fraction(4, 5), judge_limit,
    )


class SemanticProfileScanTests(unittest.TestCase):
    def test_profile_call_limit_refuses_all_batches_before_dispatch(self):
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 10, 10)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world, run = scan_world(judge_batch, max_calls=1, max_tokens=5000)
        world.allowance_stack.append(AllowanceFrame(("named-allowance", "scan"), Fraction(1), "scan"))
        with self.assertRaisesRegex(EnglishError, "entire scan"):
            scan(world, articles(33), judge_limit=33)

        self.assertEqual(calls, [])
        self.assertEqual(run.calls, 0)
        self.assertEqual(run.pending_tokens, [])
        self.assertEqual(world.external_spend, {})

    def test_profile_output_token_limit_refuses_aggregate_batch_bounds(self):
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 10, 10)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world, run = scan_world(judge_batch, max_calls=2, max_tokens=1500)
        with self.assertRaisesRegex(EnglishError, "entire scan"):
            scan(world, articles(33), judge_limit=33)

        self.assertEqual(calls, [])
        self.assertEqual(run.calls, 0)
        self.assertEqual(run.generated_tokens, 0)
        self.assertEqual(run.pending_tokens, [])

    def test_individual_sequential_calls_are_checked_as_one_fanout(self):
        calls = []

        def judge_sequential(requests):
            calls.append(requests)
            return MeteredReply([0.9], 10, 10)

        judge_sequential.sequential = True
        judge_sequential.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world, run = scan_world(judge_sequential, max_calls=1, max_tokens=5000)
        with self.assertRaisesRegex(EnglishError, "entire scan"):
            scan(world, articles(2), judge_limit=2)

        self.assertEqual(calls, [])
        self.assertEqual(run.calls, 0)

    def test_scoped_judge_handler_is_preflighted_per_request(self):
        calls = []

        def scoped_judge(question, state, choices, meanings):
            calls.append((question, state))
            return MeteredReply(0.9, 10, 10)

        scoped_judge.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = World(out=lambda _: None, testing=True)
        run = ProfileRun(Profile("scan budget", max_calls=1, max_generated_tokens=5000))
        world.push_handler("execution_profile", run)
        world.push_handler("judge", ("scoped", scoped_judge, None))

        with self.assertRaisesRegex(EnglishError, "entire scan"):
            scan(world, articles(2), judge_limit=2)

        self.assertEqual(calls, [])
        self.assertEqual(run.calls, 0)

    def test_profile_only_limits_a_scan_but_does_not_create_financial_spend(self):
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 10, 10)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world, run = scan_world(judge_batch, max_calls=1, max_tokens=1000)
        result = scan(world, articles(2), judge_limit=2)

        self.assertEqual(len(result), 2)
        self.assertEqual([len(batch) for batch in calls], [2])
        self.assertEqual(run.calls, 1)
        self.assertEqual(run.generated_tokens, 10)
        self.assertEqual(world.external_spend, {})
        self.assertEqual(world.allowance_stack, [])

    def test_profile_does_not_replace_allowance_or_explicit_scan_limit(self):
        calls = []

        def judge_batch(requests):
            calls.append(requests)
            return MeteredReply([0.9 for _ in requests], 10, 10)

        judge_batch.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world, _run = scan_world(judge_batch, max_calls=5, max_tokens=5000)
        with self.assertRaisesRegex(EnglishError, "active allowance or an explicit judge limit"):
            scan(world, articles(1), judge_limit=None)

        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})


if __name__ == "__main__":
    unittest.main()
