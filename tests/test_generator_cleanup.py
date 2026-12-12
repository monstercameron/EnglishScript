import asyncio
import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._generators import PullStream


class GeneratorCleanupLaneTests(unittest.IsolatedAsyncioTestCase):
    def test_early_exit_closes_stream_after_the_first_pulled_value(self):
        source = '''To produce letters, giving each (text):
  Give the next value "A".
  Give the next value "B".
For each letter in produce letters:
  Say the letter.
  Stop repeating.
'''
        output = []
        closed = []
        original_close = PullStream.close

        def close(stream):
            closed.append(stream)
            original_close(stream)

        with patch.object(PullStream, "close", close):
            compile_source(source).run(out=output.append)

        self.assertEqual(output, ["A"])
        self.assertEqual(len(closed), 1)
        self.assertTrue(closed[0].closed)
        self.assertIsNone(closed[0].frame)

    def test_injected_producer_failure_closes_stream(self):
        source = '''To produce numbers, giving each (number):
  Give the next value 1.
  Give the next value 1 / 0.
For each item in produce numbers:
  Say the item.
'''
        output = []
        closed = []
        original_close = PullStream.close

        def close(stream):
            closed.append(stream)
            original_close(stream)

        with patch.object(PullStream, "close", close):
            with self.assertRaises(EnglishError):
                compile_source(source).run(out=output.append)
        self.assertTrue(closed)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    async def test_cancellation_while_consumer_waits_closes_nested_streams(self):
        source = '''To produce inner letters, giving each (text):
  Give the next value "A".
  Give the next value "B".
To produce outer letters, giving each (text):
  For each letter in produce inner letters:
    Give the next value the letter.
For each letter in produce outer letters:
  Ask the model "Describe this letter." about the letter and let description (text) be the reply.
'''
        entered = asyncio.Event()

        async def model(*args):
            entered.set()
            await asyncio.Future()

        closed = []
        original_close = PullStream.close

        def close(stream):
            closed.append(stream)
            original_close(stream)

        with patch.object(PullStream, "close", close):
            task = asyncio.create_task(compile_source(source).run_async(model=model))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(len(closed), 2)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    def test_generator_body_cannot_suspend_for_model_output(self):
        source = '''To produce results, giving each (text):
  Ask the model "Question?" and let result (text) be the reply.
  Give the next value the result.
For each result in produce results:
  Say the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)

        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot wait for an answer", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
