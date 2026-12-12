import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply


def source_for(clause):
    return (
        'Let documents be a list of "A", "B", "C", and "D".\n'
        f'For each document in documents{clause}:\n'
        '  Ask the model "Review {the document}" and let note (text) be the reply.\n'
        '  Say "{the document}:{note}".\n'
    )


class BoundedConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_positive_bound_limits_live_requests_and_orders_outputs_across_completion_orders(self):
        async def run_once(first_release):
            active = 0
            peak = 0
            started = asyncio.Queue()
            release = {item: asyncio.Event() for item in "ABCD"}

            async def model(question, state, shape, complaint):
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                item = question.rsplit(" ", 1)[-1]
                await started.put(item)
                await release[item].wait()
                active -= 1
                return item

            output = []
            task = asyncio.create_task(
                compile_source(source_for(", at most 2 at a time")).run_async(out=output.append, model=model)
            )
            first, second = await started.get(), await started.get()
            self.assertEqual({first, second}, {"A", "B"})
            release[first_release].set()
            third = await started.get()
            self.assertEqual(third, "C")
            release["A" if first_release == "B" else "B"].set()
            fourth = await started.get()
            self.assertEqual(fourth, "D")
            release["D" if first_release == "A" else "C"].set()
            release["C" if first_release == "A" else "D"].set()
            await task
            return output, peak

        first, peak = await run_once("A")
        second, second_peak = await run_once("B")
        self.assertEqual(peak, 2)
        self.assertEqual(second_peak, 2)
        self.assertEqual(first, second)
        self.assertEqual(first, ["A:A", "B:B", "C:C", "D:D"])
        self.assertEqual(sorted(first), ["A:A", "B:B", "C:C", "D:D"])

    async def test_failed_iteration_cancels_active_work_and_does_not_start_queue(self):
        started = []
        cancelled = asyncio.Event()

        async def model(question, state, shape, complaint):
            item = question.rsplit(" ", 1)[-1]
            started.append(item)
            if item == "A":
                raise EnglishError("A failed request.", stage="run", recoverable=True)
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        with self.assertRaises(EnglishError) as caught:
            await compile_source(source_for(", at most 2 at a time")).run_async(model=model)
        self.assertIn("failed request", caught.exception.message)
        self.assertEqual(set(started), {"A", "B"})
        self.assertTrue(cancelled.is_set())

    async def test_cancelling_program_cancels_only_the_active_window(self):
        started = asyncio.Queue()
        cancelled = set()

        async def model(question, state, shape, complaint):
            item = question.rsplit(" ", 1)[-1]
            await started.put(item)
            try:
                await asyncio.Future()
            finally:
                cancelled.add(item)

        task = asyncio.create_task(
            compile_source(source_for(", at most 2 at a time")).run_async(model=model)
        )
        self.assertEqual({await started.get(), await started.get()}, {"A", "B"})
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)
        self.assertEqual(cancelled, {"A", "B"})

    async def test_bounded_loop_preserves_f4_allowance_accounting(self):
        class MeteredModel:
            f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))

            def __init__(self):
                self.calls = 0

            async def __call__(self, question, state, shape, complaint):
                self.calls += 1
                await asyncio.sleep(0)
                return MeteredReply("ok", 10, 10)

        bounded = source_for(", at most 2 at a time")
        text = (
            'An allowance called Monthly AI has a limit of $0.20.\n'
            'Try:\n'
            '  Within an allowance of $0.10 from Monthly AI:\n'
            + "\n".join("    " + line for line in bounded.splitlines())
            + '\nIf that fails because of an exhausted allowance:\n'
            + '  Say "over allowance".\n'
        )
        model = MeteredModel()
        output = []
        world = await compile_source(text).run_async(out=output.append, model=model)
        self.assertEqual(model.calls, 4, (output, world.external_spend))
        self.assertEqual(output, ["A:ok", "B:ok", "C:ok", "D:ok"])
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 1250))

    async def test_unbounded_same_time_form_still_starts_every_iteration(self):
        active = 0
        peak = 0
        started = asyncio.Event()

        async def model(question, state, shape, complaint):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if active == 4:
                started.set()
            await started.wait()
            active -= 1
            return question.rsplit(" ", 1)[-1]

        output = []
        await compile_source(source_for(" at the same time")).run_async(out=output.append, model=model)
        self.assertEqual(peak, 4)
        self.assertEqual(sorted(output), ["A:A", "B:B", "C:C", "D:D"])

    def test_zero_and_fractional_bounds_are_refused_at_compile_time(self):
        for clause in (", at most 0 at a time", ", at most 1.5 at a time"):
            with self.subTest(clause=clause), self.assertRaises(EnglishError):
                compile_source(source_for(clause))


if __name__ == "__main__":
    unittest.main()
