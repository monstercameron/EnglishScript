import asyncio
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript._allowance import ExecutionProfile
from englishscript.models import Transcript
from englishscript.prover import SOpaque


COMPARE = '''EnglishScript 1.36.
Compare "Short clear reply." and "Long vague reply."
  by "clarity and directness"
  and let winner be the result and let certainty be the likelihood.
If winner is nothing:
  Say "No clear winner ({certainty})."
Otherwise:
  Say "{winner}: {certainty}".
'''

RANK = '''EnglishScript 1.36.
Let drafts be a list of "Draft A", "Draft B" and "Draft C".
Rank drafts by "clarity and directness" and let ordered be the result.
'''


class JudgeComparisonTests(unittest.TestCase):
    def test_compare_batches_both_orders_and_averages_the_original_item_preference(self):
        batches = []

        def judges(requests):
            batches.append(requests)
            return [{"first": .8, "second": .2}, {"first": .2, "second": .8}]

        lines = []
        compile_source(COMPARE).run(out=lines.append, judges=judges)
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 2)
        self.assertEqual(batches[0][0]["choices"], ["first", "second"])
        self.assertIn("Short clear reply.", batches[0][0]["state"])
        self.assertIn("Long vague reply.", batches[0][0]["state"])
        self.assertIn("Long vague reply.", batches[0][1]["state"])
        self.assertIn("Short clear reply.", batches[0][1]["state"])
        self.assertEqual(lines, ["Short clear reply.: 80%"])

    def test_compare_abstains_when_position_bias_cancels_under_the_margin(self):
        source = COMPARE.replace(
            'and let winner be the result',
            'with a margin of at least 10% and let winner be the result',
        )
        lines = []
        program = compile_source(source)
        binding = next(binding for binding in program.compiler.globals.names.values() if binding.name == "winner")
        self.assertEqual(binding.type, "text?")
        program.run(
            out=lines.append,
            judges=lambda _requests: [{"first": .9, "second": .1}, {"first": .9, "second": .1}],
        )
        self.assertEqual(lines, ["No clear winner (50%)."])

    def test_compare_abstains_on_an_exact_no_margin_tie(self):
        lines = []
        program = compile_source(COMPARE)
        binding = next(binding for binding in program.compiler.globals.names.values() if binding.name == "winner")
        self.assertEqual(binding.type, "text?")
        program.run(
            out=lines.append,
            judges=lambda _requests: [{"first": .5, "second": .5}, {"first": .5, "second": .5}],
        )
        self.assertEqual(lines, ["No clear winner (50%)."])

    def test_compare_abstains_on_a_position_biased_no_margin_tie(self):
        lines = []
        compile_source(COMPARE).run(
            out=lines.append,
            judges=lambda _requests: [{"first": .9, "second": .1}, {"first": .9, "second": .1}],
        )
        self.assertEqual(lines, ["No clear winner (50%)."])

    def test_rank_uses_scores_and_stably_sorts_original_items(self):
        calls = []

        def judges(requests):
            calls.append(requests)
            return [
                {"0": .1, "1": .9},
                {"0": .5, "1": .5},
                {"0": .1, "1": .9},
            ]

        program = compile_source(RANK)
        rank_step = next(step for step in program.steps if step.line.text.startswith("Rank"))
        self.assertIsInstance(rank_step.sym, SOpaque)
        self.assertIn("order returned by Rank", rank_step.sym.reason)
        world = program.run(out=lambda _line: None, judges=judges)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]), 3)
        self.assertTrue(all(request["scale"] for request in calls[0]))
        binding = next(binding for binding in program.compiler.globals.names.values() if binding.name == "ordered")
        self.assertEqual(world.globals.get(binding.slot), ("Draft A", "Draft C", "Draft B"))

    def test_rank_preserves_original_entity_references(self):
        source = '''EnglishScript 1.36.
A proposal has a title (text).
There is a proposal called Alpha whose title is "Alpha".
There is a proposal called Beta whose title is "Beta".
Let drafts be a list of Alpha and Beta.
Rank drafts by "clarity" and let ordered be the result.
'''
        program = compile_source(source)
        world = program.run(out=lambda _line: None,
                            judges=lambda _requests: [{"0": 0, "1": 1}, {"0": 0, "1": 1}])
        original = world.globals.get("drafts")
        ordered = world.globals.get("ordered")
        self.assertEqual(len(ordered), len(original))
        self.assertEqual({id(item) for item in ordered}, {id(item) for item in original})
        self.assertIs(ordered[0], original[0])
        self.assertIs(ordered[1], original[1])

    def test_rank_preserves_length_without_inventing_a_winner(self):
        source = '''EnglishScript 1.36.
Let drafts be a list of "Draft A" and "Draft B".
Rank drafts by "clarity" and let ordered be the result.
In every case, the number of items in ordered is the number of items in drafts.
In every case, the first of ordered is "Draft A".
'''
        from englishscript.compiler import prove_source
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "unknown"])

    def test_rank_returns_empty_and_singleton_lists_without_asking_a_judge(self):
        source = '''EnglishScript 1.36.
Let empty be an empty list of text.
Rank empty by "clarity" and let first order be the result.
Let one be a list of "One".
Rank one by "clarity" and let second order be the result.
'''
        program = compile_source(source)
        world = program.run(out=lambda _line: None,
                            judges=lambda _requests: self.fail("a list of at most one needs no ranking"))
        self.assertEqual(world.globals.get("first order"), ())
        self.assertEqual(world.globals.get("second order"), ("One",))

    def test_transcript_replays_both_compare_orders(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "comparison.jsonl"
            recorded = []

            def judge(_question, state, _choices, _meanings):
                preferred = .8 if state.index("Short clear reply.") < state.index("Long vague reply.") else .2
                return {"first": preferred, "second": 1 - preferred}

            recorder = Transcript(path, inner=(None, judge))
            compile_source(COMPARE).run(out=recorded.append, judge=recorder.judge)
            replayed = []
            compile_source(COMPARE).run(out=replayed.append, judge=Transcript(path).judge)
        self.assertEqual(recorded, ["Short clear reply.: 80%"])
        self.assertEqual(replayed, recorded)

    def test_compare_supports_async_batched_judgements(self):
        async def judges(requests):
            return [{"first": .8, "second": .2}, {"first": .2, "second": .8}]

        lines = []
        asyncio.run(compile_source(COMPARE).run_async(out=lines.append, judges=judges))
        self.assertEqual(lines, ["Short clear reply.: 80%"])

    def test_compare_exhausted_allowance_fails_before_provider_dispatch(self):
        source = '''EnglishScript 1.36.
An allowance called Monthly AI has a limit of $0.05.
Try:
  Within an allowance of $0.01 from Monthly AI:
    Compare "A" and "B" by "clarity" and let winner be the result.
If that fails because of an exhausted allowance:
  Say "reserved call refused".
'''
        calls = []

        def judges(requests):
            calls.append(requests)
            return [{"first": 1, "second": 0}, {"first": 0, "second": 1}]

        judges.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        lines = []
        world = compile_source(source).run(out=lines.append, judges=judges)
        self.assertEqual(lines, ["reserved call refused"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_compare_refuses_mismatched_value_types(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('Compare "text" and 7 by "fit" and let winner be the result.')
        self.assertIn("same type", caught.exception.message)

    def test_rank_refuses_a_non_list(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('Rank "one item" by "clarity" and let ordered be the result.')
        self.assertIn("expects a list", caught.exception.message)

    def test_private_candidate_data_is_refused_before_a_judge_can_see_it(self):
        source = '''EnglishScript 1.36.
A proposal has a private draft (text).
There is a proposal called Alpha whose draft is "confidential".
Compare Alpha's draft and "public" by "clarity" and let winner be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())

    def test_rank_is_refused_when_the_verb_forbids_judging(self):
        source = '''EnglishScript 1.36.
To inspect:
  This verb asks no judge.
  Let drafts be a list of "A" and "B".
  Rank drafts by "clarity" and let ordered be the result.
Inspect.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("asks a judge", caught.exception.message)

    def test_invalid_zero_weight_comparison_is_recoverable_in_try(self):
        source = '''EnglishScript 1.36.
Try:
  Compare "A" and "B" by "clarity" and let winner be the result.
  Say "{winner}".
If that fails:
  Say "no usable comparison".
'''
        lines = []
        compile_source(source).run(
            out=lines.append,
            judges=lambda _requests: [{"first": 0, "second": 0}, {"first": .5, "second": .5}],
        )
        self.assertEqual(lines, ["no usable comparison"])


if __name__ == "__main__":
    unittest.main()
