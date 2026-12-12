import asyncio
import unittest

from englishscript import EnglishError as CompileError, compile_source
from englishscript._semantic_filter import filter_semantically
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing, World


class TestSemanticCollectionOperations(unittest.TestCase):
    def make_world(self, judge=None, judges=None):
        return World(out=lambda _: None, judge=judge, judges=judges, testing=True)

    def test_pure_predicates_run_before_the_fanout_limit(self):
        calls = []

        def batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]

        world = self.make_world(judges=batch)
        env = world.globals
        items = [Thing("article", f"A{i}", {}, serial=i) for i in range(1, 6)]
        result = filter_semantically(
            env, items, "article", [lambda frame: frame.get("item").serial == 4], "item",
            "Is it useful?", lambda item: item.name, 0.8, 1,
        )
        self.assertEqual([item.name for item in result], ["A4"])
        self.assertEqual([len(batch_) for batch_ in calls], [1])

    def test_fanout_is_checked_before_any_judge_request(self):
        calls = []

        def batch(requests):
            calls.append(requests)
            return [0.9 for _ in requests]

        world = self.make_world(judges=batch)
        items = [Thing("article", f"A{i}", {}, serial=i) for i in range(1, 4)]
        with self.assertRaises(EnglishError) as raised:
            filter_semantically(world.globals, items, "article", [], "item", "Is it useful?",
                                lambda item: item.name, 0.8, 2)
        self.assertEqual(raised.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_batched_calls_are_capped_at_32_and_threshold_is_exact(self):
        calls = []

        def batch(requests):
            calls.append(requests)
            return [0.75 if request["state"].endswith("0") else 0.749999 for request in requests]

        world = self.make_world(judges=batch)
        items = [Thing("article", f"A{i}", {}, serial=i) for i in range(1, 36)]
        result = filter_semantically(
            world.globals, items, "article", [], "item", "Is it useful?",
            lambda item: item.name, 0.75, 35,
        )
        self.assertEqual([len(batch_) for batch_ in calls], [32, 3])
        self.assertEqual([item.name for item in result], ["A10", "A20", "A30"])

    def test_top_k_orders_by_score_then_stable_serial_and_caches_duplicate_questions(self):
        calls = []

        def batch(requests):
            calls.append(requests)
            return [0.9, 0.9, 0.8]

        world = self.make_world(judges=batch)
        items = [
            Thing("article", "Later tie", {}, serial=8),
            Thing("article", "Earlier tie", {}, serial=2),
            Thing("article", "Lower", {}, serial=10),
            Thing("article", "Repeated earlier tie", {}, serial=1),
        ]
        result = filter_semantically(
            world.globals, items, "article", [], "item", "Is it useful?",
            lambda item: "same state" if item.name in ("Later tie", "Repeated earlier tie") else item.name,
            0.8, 4, top_k=2,
        )
        self.assertEqual([item.name for item in result], ["Repeated earlier tie", "Earlier tie"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]), 3)

    def test_semantic_filter_returns_a_set_when_requested(self):
        world = self.make_world(judge=lambda *args: 1.0)
        items = [Thing("article", "A", {}, serial=1)]
        result = filter_semantically(
            world.globals, items, "article", [], "item", "Is it useful?",
            lambda item: item.name, 1, 1, set_result=True,
        )
        self.assertEqual([item.name for item in result], ["A"])

    def test_malformed_judgement_is_recoverable_and_not_cached_as_a_match(self):
        world = self.make_world(judge=lambda *args: "uncertain")
        item = Thing("article", "A", {}, serial=1)
        with self.assertRaises(EnglishError) as raised:
            filter_semantically(world.globals, [item], "article", [], "item", "Is it useful?",
                                lambda value: value.name, 0.8, 1)
        self.assertTrue(raised.exception.recoverable)
        self.assertEqual(world.answers, {})

    def test_malformed_batched_reply_is_not_cached(self):
        world = self.make_world(judges=lambda requests: [])
        item = Thing("article", "A", {}, serial=1)
        with self.assertRaises(EnglishError) as raised:
            filter_semantically(world.globals, [item], "article", [], "item", "Is it useful?",
                                lambda value: value.name, 0.8, 1)
        self.assertIn("asked 1 questions at once", str(raised.exception))
        self.assertEqual(world.answers, {})

    def test_compiler_routes_typed_collection_query_and_pushes_down_conditions(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a status (text).",
            'There is an article called A1 whose status is "published".',
            'There is an article called A2 whose status is "draft".',
            "Let matches be all articles where:",
            '  The article\'s status is "published".',
            "  According to a judge, the article is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
            'Say "{the number of items in matches}".',
        ])
        program = compile_source(source)
        self.assertEqual(program.compiler.globals.names["matches"].integrity, "opinion")
        requests = []

        def judge_batch(batch):
            requests.extend(batch)
            return [0.9 for _ in batch]

        output = []
        program.run(out=output.append, judges=judge_batch)
        self.assertEqual(output, ["1"])
        self.assertEqual(len(requests), 1)

    def test_compiler_requires_a_fanout_limit(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a status (text).",
            "Let matches be all articles where:",
            '  According to a judge, the article is useful with at least 80% confidence.',
        ])
        with self.assertRaises(CompileError) as raised:
            compile_source(source)
        self.assertIn('needs an upper limit on judged items', str(raised.exception))

    def test_private_fields_are_omitted_from_judge_state(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a private note (text) and a status (text).",
            'There is an article called A1 whose note is "secret" and whose status is "published".',
            "Let matches be all articles where:",
            "  According to a judge, the article is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
        ])
        program = compile_source(source)
        states = []

        def judge_batch(requests):
            states.extend(request["state"] for request in requests)
            return [0.9 for _ in requests]

        program.run(out=lambda _: None, judges=judge_batch)
        self.assertIn("status: published", states[0])
        self.assertNotIn("secret", states[0])
        self.assertNotIn("note:", states[0])

    def test_private_field_in_judge_condition_is_refused(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a private note (text) and a status (text).",
            "Let matches be all articles where:",
            "  According to a judge, the article's note is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
        ])
        with self.assertRaises(CompileError) as raised:
            compile_source(source)
        self.assertEqual(raised.exception.key, "privacy")

    def test_compiler_filters_a_list_into_a_typed_set(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a status (text).",
            'There is an article called A1 whose status is "published".',
            "Let candidates be all articles.",
            "Let matches (set of articles) be candidates where:",
            '  The article\'s status is "published".',
            "  According to a judge, the article is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
            'Say "{the number of items in matches}".',
        ])
        program = compile_source(source)
        output = []
        program.run(out=output.append, judge=lambda *args: 0.9)
        self.assertEqual(output, ["1"])

    def test_set_source_infers_a_set_result(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a status (text).",
            'There is an article called A1 whose status is "published".',
            "Let candidates (set of articles) be an empty set of articles.",
            "Add A1 to candidates.",
            "Let matches be candidates where:",
            '  The article\'s status is "published".',
            "  According to a judge, the article is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
            'Say "{the number of items in matches}".',
        ])
        program = compile_source(source)
        output = []
        program.run(out=output.append, judge=lambda *args: 0.9)
        self.assertEqual(output, ["1"])

    def test_async_run_batches_semantic_judgements(self):
        source = "\n".join([
            "EnglishScript 1.17.",
            "An article has a status (text).",
            'There is an article called A1 whose status is "published".',
            "Let matches be all articles where:",
            '  The article\'s status is "published".',
            "  According to a judge, the article is useful with at least 80% confidence.",
            "  Judge at most 1 articles.",
            'Say "{the number of items in matches}".',
        ])
        program = compile_source(source)
        output = []
        requests = []

        async def judge_batch(batch):
            requests.extend(batch)
            return [0.9 for _ in batch]

        asyncio.run(program.run_async(out=output.append, judges=judge_batch))
        self.assertEqual(output, ["1"])
        self.assertEqual(len(requests), 1)


if __name__ == "__main__":
    unittest.main()
