import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply


def bounded_source(prefix, clause, body='  Say document.'):
    return (
        prefix
        + 'Let documents be a list of "A", "B", "C", and "D".\n'
        + f'For each document in documents, at most {clause} at a time:\n'
        + body + '\n'
    )


class ConcurrencyValueTests(unittest.IsolatedAsyncioTestCase):
    async def test_named_compile_time_whole_constant_sets_the_window(self):
        source = bounded_source(
            'Before running, let the window always be 2.\n', 'the window',
            '  Ask the model "Review {the document}" and let note (text) be the reply.\n'
            '  Say "{the document}:{note}".'
        )
        active = 0
        peak = 0
        started = asyncio.Event()

        async def model(question, state, shape, complaint):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if peak >= 2:
                started.set()
            await started.wait()
            active -= 1
            return question.rsplit(' ', 1)[-1]

        output = []
        await compile_source(source).run_async(out=output.append, model=model)
        self.assertEqual(peak, 2)
        self.assertEqual(output, ['A:A', 'B:B', 'C:C', 'D:D'])

    async def test_m2_positive_whole_value_can_bound_concurrency(self):
        source = bounded_source(
            'EnglishScript 1.35.\nLet the window (ℕ) be 1.\n', 'the window',
            '  Ask the model "Review {the document}" and let note (text) be the reply.\n'
            '  Say "{the document}:{note}".'
        )
        active = 0
        peak = 0

        async def model(question, state, shape, complaint):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0)
            active -= 1
            return question.rsplit(' ', 1)[-1]

        output = []
        await compile_source(source).run_async(out=output.append, model=model)
        self.assertEqual(peak, 1)
        self.assertEqual(len(output), 4)

    async def test_m2_bound_composes_with_nested_profile_and_f4_allowance(self):
        source = (
            'EnglishScript 1.35.\n'
            'Let the window (ℕ) be 2.\n'
            'Quick consideration is a thinking profile with:\n'
            '  at most 4 model calls.\n'
            '  at most 100000 generated tokens.\n'
            'An allowance called Monthly AI has a limit of $0.20.\n'
            'Try:\n'
            '  Within an allowance of $0.10 from Monthly AI:\n'
            '    With quick consideration:\n'
            '      Let documents be a list of "A", "B", "C", and "D".\n'
            '      For each document in documents, at most the window at a time:\n'
            '        Ask the model "Review {the document}" and let note (text) be the reply.\n'
            '        Say "{the document}:{note}".\n'
            'If that fails because of an exhausted allowance:\n'
            '  Say "over allowance".\n'
        )

        class MeteredModel:
            f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))

            def __init__(self):
                self.calls = 0

            async def __call__(self, question, state, shape, complaint):
                self.calls += 1
                await asyncio.sleep(0)
                return MeteredReply('ok', 10, 10)

        model = MeteredModel()
        output = []
        world = await compile_source(source).run_async(out=output.append, model=model)
        self.assertEqual(model.calls, 4)
        self.assertEqual(output, ['A:ok', 'B:ok', 'C:ok', 'D:ok'])
        self.assertEqual(world.external_spend[('named-allowance', 'monthly ai')], Fraction(1, 1250))

    def test_empty_collection_keeps_a_valid_positive_bound(self):
        source = (
            'Before running, let the window always be 1.\n'
            'Let documents be an empty list of text.\n'
            'For each document in documents, at most the window at a time:\n'
            '  Say document.\n'
        )
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, [])

    def test_unsafe_or_not_statically_known_bounds_are_refused(self):
        prefixes = (
            'EnglishScript 1.35.\nLet the window (ℕ₀) be 2.\n',
            'Let the window be 2.\n',
            'Let the window always be 0.\n',
            'Let the window always be 1.5.\n',
        )
        for prefix in prefixes:
            with self.subTest(prefix=prefix), self.assertRaises(EnglishError):
                compile_source(bounded_source(prefix, 'the window'))

    def test_positive_constant_arithmetic_is_folded_but_variable_math_is_not(self):
        positive = bounded_source(
            'Before running, let the window always be 1 + 1.\n', 'the window'
        )
        world = compile_source(positive).run(lambda _: None)
        self.assertEqual(world.globals.vars['window'], 2)
        mutable_math = bounded_source(
            'EnglishScript 1.35.\nLet the window (ℕ) be 2.\n', 'the window + 1'
        )
        with self.assertRaises(EnglishError):
            compile_source(mutable_math)


if __name__ == '__main__':
    unittest.main()
