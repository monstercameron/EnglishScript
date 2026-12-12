import asyncio
import inspect
import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript._semantic_filter import filter_semantically
from englishscript.compiler import judge_key, judge_request
from englishscript.runtime import Thing, World, _NeedAnswer


class SemanticFilterHandlerAsyncTests(unittest.TestCase):
    def test_async_scan_awaits_active_handler_without_calling_global_judge(self):
        scoped_calls = []
        external_calls = []

        async def scoped_judge(question, state, choices, meanings):
            scoped_calls.append((question, state))
            return 0.9

        def external_judge(*args):
            external_calls.append(args)
            return 0.1

        world = World(out=lambda _: None, judge=external_judge, testing=True)
        world.push_handler("judge", ("scoped test judge", scoped_judge))
        world.awaiting = True
        item = Thing("article", "A1", {}, serial=1)
        with self.assertRaises(_NeedAnswer) as caught:
            filter_semantically(
                world.globals, [item], "article", [], "item", "Is it useful?",
                lambda value: value.name, Fraction(4, 5), 1,
            )

        async def listen(fn, *args):
            result = fn(*args)
            return await result if inspect.isawaitable(result) else result

        with patch("englishscript.compiler.listened", listen):
            asyncio.run(caught.exception.fetch())
        request = judge_request("Is it useful?", item.name, None)
        scoped_key = judge_key(request, world.handler_identity("judge"))
        self.assertEqual(scoped_calls, [("Is it useful?", "A1")])
        self.assertEqual(external_calls, [])
        self.assertEqual(world.answers[scoped_key][0], Fraction(9, 10))
        self.assertEqual(filter_semantically(
            world.globals, [item], "article", [], "item", "Is it useful?",
            lambda value: value.name, Fraction(4, 5), 1,
        ), (item,))

    def test_async_scan_can_use_a_handler_without_a_global_listener(self):
        calls = []

        def scoped_judge(question, state, choices, meanings):
            calls.append((question, state))
            return 0.95

        world = World(out=lambda _: None, testing=True)
        world.push_handler("judge", ("scoped test judge", scoped_judge))
        world.awaiting = True
        item = Thing("article", "A1", {}, serial=1)
        with self.assertRaises(_NeedAnswer) as caught:
            filter_semantically(
                world.globals, [item], "article", [], "item", "Is it useful?",
                lambda value: value.name, Fraction(4, 5), 1,
            )

        async def listen(fn, *args):
            result = fn(*args)
            return await result if inspect.isawaitable(result) else result

        with patch("englishscript.compiler.listened", listen):
            asyncio.run(caught.exception.fetch())
        self.assertEqual(calls, [("Is it useful?", "A1")])


if __name__ == "__main__":
    unittest.main()
