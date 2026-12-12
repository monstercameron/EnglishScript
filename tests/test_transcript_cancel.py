import asyncio
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.models import Transcript


class TranscriptInterruptionTests(unittest.IsolatedAsyncioTestCase):
    def source(self):
        return (
            'Let documents be a list of "A", "B", and "C".\n'
            'For each document in documents, at most 2 at a time:\n'
            '  Ask the model "Review {the document}" and let note (text) be the reply.\n'
        )

    async def test_unrecordable_provider_failure_refuses_the_next_recorded_call(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recording.jsonl'
            calls = []
            b_done = asyncio.Event()

            async def model(question, state, shape, complaint):
                item = question.rsplit(' ', 1)[-1]
                calls.append(item)
                if item == 'A':
                    await b_done.wait()
                    raise RuntimeError('private-provider-detail')
                if item == 'B':
                    b_done.set()
                    return 'B result'
                if item == 'C':
                    await asyncio.Future()
                return 'unexpected follow-up'

            recorder = Transcript(path, (model, None))
            with self.assertRaises(EnglishError):
                await compile_source(self.source()).run_async(
                    out=lambda _: None, model=recorder.model, simulated=True
                )
            self.assertEqual(calls[:2], ['A', 'B'])
            self.assertNotIn('Follow-up', calls)
            self.assertFalse(path.exists())
            self.assertNotIn('private-provider-detail', str(path))

            follow_up = (
                'Ask the model "Follow-up" and let later note (text) be the reply.\n'
                'Say later note.\n'
            )
            with self.assertRaises(EnglishError) as caught:
                await compile_source(follow_up).run_async(out=lambda _: None, model=recorder.model)
            self.assertIn('transcript recording was interrupted', caught.exception.message.lower())
            self.assertNotIn('Follow-up', calls)
            with self.assertRaisesRegex(EnglishError, 'recording was interrupted'):
                recorder.finish()

    async def test_cancelled_pending_request_refuses_the_follow_up_recording(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recording.jsonl'
            calls = []
            started = asyncio.Queue()
            b_done = asyncio.Event()

            async def model(question, state, shape, complaint):
                item = question.rsplit(' ', 1)[-1]
                calls.append(item)
                await started.put(item)
                if item == 'B':
                    b_done.set()
                    return 'B result'
                if item in ('A', 'C'):
                    await asyncio.Future()
                return 'unexpected follow-up'

            recorder = Transcript(path, (model, None))
            task = asyncio.create_task(
                compile_source(self.source()).run_async(out=lambda _: None, model=recorder.model)
            )
            self.assertEqual(await started.get(), 'A')
            self.assertEqual(await started.get(), 'B')
            await b_done.wait()
            self.assertEqual(await started.get(), 'C')
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            self.assertTrue(recorder._recording_problem)
            self.assertIn('B', calls)
            self.assertEqual(calls[:3], ['A', 'B', 'C'])
            self.assertFalse(path.exists())
            follow_up = (
                'Ask the model "Follow-up" and let later note (text) be the reply.\n'
                'Say later note.\n'
            )
            with self.assertRaises(EnglishError) as caught:
                await compile_source(follow_up).run_async(out=lambda _: None, model=recorder.model)
            self.assertIn('transcript recording was interrupted', caught.exception.message.lower())
            self.assertNotIn('Follow-up', calls)
            with self.assertRaisesRegex(EnglishError, 'recording was interrupted'):
                recorder.finish()


if __name__ == '__main__':
    unittest.main()
