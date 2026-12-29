import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.models import Transcript


class BoundedConcurrencyReplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_reverse_model_completion_keeps_public_output_transcript_in_input_order(self):
        source = (
            'Let documents be a list of "A", "B", "C", and "D".\n'
            'For each document in documents, at most 2 at a time:\n'
            '  Ask the model "Review {the document}" and let note (text) be the reply.\n'
            '  Say "{the document}:{note}".\n'
        )
        started = asyncio.Queue()
        completed = []
        release_a = asyncio.Event()
        release_c = asyncio.Event()
        release_d = asyncio.Event()
        b_done = asyncio.Event()

        async def model(question, state, shape, complaint):
            document = question.rsplit(' ', 1)[-1]
            await started.put(document)
            if document == 'A':
                await release_a.wait()
            elif document == 'B':
                completed.append(document)
                b_done.set()
                return document
            elif document == 'C':
                await release_c.wait()
            else:
                await release_d.wait()
            completed.append(document)
            return document

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'bounded.jsonl'
            recorder = Transcript(path, (model, None))
            output = []
            task = asyncio.create_task(
                compile_source(source).run_async(out=output.append, model=recorder.model, simulated=True)
            )
            first = await started.get()
            second = await started.get()
            self.assertEqual((first, second), ('A', 'B'))
            await b_done.wait()
            self.assertEqual(await started.get(), 'C')
            release_a.set()
            self.assertEqual(await started.get(), 'D')
            release_c.set()
            release_d.set()
            await task

            entries = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            self.assertEqual([entry['number'] for entry in entries], [1, 2, 3, 4])
            self.assertEqual([entry['question'].rsplit(' ', 1)[-1] for entry in entries],
                             ['A', 'B', 'C', 'D'])
            self.assertEqual(completed[:2], ['B', 'A'])
            self.assertEqual(output, ['A:A', 'B:B', 'C:C', 'D:D'])

            replay = Transcript(path)
            replay_output = []
            await compile_source(source).run_async(out=replay_output.append, model=replay.model, simulated=True)
            self.assertEqual(replay_output, output)

    async def test_bounded_waits_advance_virtual_clock_by_fifo_windows(self):
        source = (
            'Let documents be a list of "A", "B", "C", and "D".\n'
            'For each document in documents, at most 2 at a time:\n'
            '  Wait for 3 seconds.\n'
            '  Say document.\n'
        )
        output = []
        world = await compile_source(source).run_async(out=output.append, simulated=True)
        self.assertEqual(output, ['A', 'B', 'C', 'D'])
        self.assertEqual(world.strands.clock, 6)

    async def test_bounded_loop_accepts_async_judge_and_keeps_verdicts_associated(self):
        source = (
            'A team is one of sales or returns.\n'
            'Let documents be a list of "invoice", "broken mug", "refund", and "delivery".\n'
            'For each document in documents, at most 2 at a time:\n'
            '  Judge "Route this document." about the document and let team (team) be the verdict.\n'
            '  Say "{the document}:{team}".\n'
        )
        active = 0
        peak = 0
        seen = []

        async def judge(question, state, choices, meanings):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0)
            active -= 1
            seen.append((state, tuple(choices or ())))
            return {choice: (0.9 if (state == 'broken mug' and choice == 'returns') else 0.1)
                    for choice in choices}

        output = []
        await compile_source(source).run_async(out=output.append, judge=judge)
        self.assertEqual(peak, 2)
        self.assertEqual(seen, [
            ('invoice', ('sales', 'returns')),
            ('broken mug', ('sales', 'returns')),
            ('refund', ('sales', 'returns')),
            ('delivery', ('sales', 'returns')),
        ])
        self.assertEqual(output, [
            'invoice:sales', 'broken mug:returns', 'refund:sales', 'delivery:sales'
        ])


if __name__ == '__main__':
    unittest.main()
