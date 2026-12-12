import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript.runtime import RecordValue


def _source(block, setup=None):
    lines = [
        "EnglishScript 1.13.",
        "A charge has a merchant (text) and an amount (USD).",
        "A receipt has a vendor (text) and an amount (USD).",
    ]
    if setup:
        lines.extend(setup)
    lines.extend(block)
    return "\n".join(lines)


def _join_block(*, rule="Only pair when r's amount is c's amount.", cap="Judge at most 10 pairs.", margin=""):
    judge = 'Judge whether they are "the same merchant" with at least 80% confidence'
    if margin:
        judge += f" and a margin of at least {margin}"
    judge += "."
    return [
        "Match each c in all charges to at most one r in all receipts:",
        "  " + rule,
        "  " + judge,
        "  " + cap,
        "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
    ]


class SemanticJoinTests(unittest.TestCase):
    def test_blocked_match_is_tagged_as_inferred_and_keeps_confidence(self):
        source = _source(
            _join_block() + ['Say "{the number of items in paired}, {the number of items in missing}, {the number of items in unclear}".'],
            [
                'There is a charge called C1 whose merchant is "Cafe Joe" and whose amount is $5.',
                'There is a receipt called R1 whose vendor is "Joe Coffee" and whose amount is $5.',
            ],
        )
        program = compile_source(source)
        requests = []

        def judge_batch(batch):
            requests.extend(batch)
            return [0.93 for _ in batch]

        output = []
        world = program.run(out=output.append, judges=judge_batch)
        self.assertEqual(output, ["1, 0, 0"])
        self.assertEqual(len(requests), 1)
        binding = program.compiler.globals.names["paired"]
        match = world.globals.vars[binding.slot][0]
        self.assertIsInstance(match, RecordValue)
        self.assertEqual(match.field("origin"), "model_inferred")
        self.assertEqual(match.field("confidence"), Fraction(93, 100))
        self.assertEqual(match.field("left").name, "C1")
        self.assertEqual(match.field("right").name, "R1")

    def test_margin_abstains_instead_of_claiming_an_identity(self):
        source = _source(
            _join_block(margin="15%") + ['Say "{the number of items in paired}, {the number of items in missing}, {the number of items in unclear}".'],
            [
                'There is a charge called C1 whose merchant is "Cafe Joe" and whose amount is $5.',
                'There is a receipt called R1 whose vendor is "Joe Coffee" and whose amount is $5.',
                'There is a receipt called R2 whose vendor is "Cafe Joe" and whose amount is $5.',
            ],
        )
        program = compile_source(source)
        output = []
        world = program.run(out=output.append, judges=lambda batch: [0.9, 0.85])
        self.assertEqual(output, ["0, 0, 1"])
        unclear = program.compiler.globals.names["unclear"]
        self.assertEqual(world.globals.vars[unclear.slot][0].name, "C1")

    def test_pair_limit_refuses_before_any_judge_request(self):
        source = _source(
            _join_block(cap="Judge at most 1 pairs."),
            [
                'There is a charge called C1 whose merchant is "Cafe Joe" and whose amount is $5.',
                'There is a charge called C2 whose merchant is "Corner Cafe" and whose amount is $5.',
                'There is a receipt called R1 whose vendor is "Joe Coffee" and whose amount is $5.',
            ],
        )
        program = compile_source(source)
        calls = []
        with self.assertRaises(EnglishError) as raised:
            program.run(out=lambda _: None, judges=lambda batch: calls.append(batch) or [0.9 for _ in batch])
        self.assertEqual(raised.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_missing_blocking_rule_is_refused(self):
        source = _source([
            "Match each c in all charges to at most one r in all receipts:",
            '  Judge whether they are "the same merchant" with at least 80% confidence.',
            "  Judge at most 10 pairs.",
            "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
        ])
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertIn('needs a pure System 0 "Only pair when" blocking rule', str(raised.exception))

    def test_async_only_judge_is_batched(self):
        source = _source(
            _join_block() + ['Say "{the number of items in paired}".'],
            [
                'There is a charge called C1 whose merchant is "Cafe Joe" and whose amount is $5.',
                'There is a receipt called R1 whose vendor is "Joe Coffee" and whose amount is $5.',
            ],
        )
        program = compile_source(source)
        output = []
        calls = []

        async def judge_batch(batch):
            calls.append(batch)
            return [0.91 for _ in batch]

        world = asyncio.run(program.run_async(out=output.append, judges=judge_batch))
        self.assertEqual(output, ["1"])
        self.assertEqual([len(batch) for batch in calls], [1])
        self.assertEqual(world.globals.vars[program.compiler.globals.names["paired"].slot][0].field("origin"),
                         "model_inferred")

    def test_async_judges_respect_batch_size(self):
        setup = [
            f'There is a charge called C{index} whose merchant is "Cafe {index}" and whose amount is $5.'
            for index in range(33)
        ] + ['There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.']
        block = _join_block(cap="Judge at most 40 pairs.") + ['Say "{the number of items in paired}".']
        program = compile_source(_source(block, setup))
        output = []
        calls = []

        async def judge_batch(batch):
            calls.append(batch)
            return [0.9 for _ in batch]

        asyncio.run(program.run_async(out=output.append, judges=judge_batch))
        self.assertEqual(output, ["1"])
        self.assertEqual([len(batch) for batch in calls], [32, 1])

    def test_private_judge_property_is_refused(self):
        source = "\n".join([
            "EnglishScript 1.13.",
            "A charge has a private merchant (text) and an amount (USD).",
            "A receipt has a vendor (text) and an amount (USD).",
            "Match each c in all charges to at most one r in all receipts:",
            "  Only pair when r's amount is c's amount.",
            '  Judge whether they are "same merchant" with at least 80% confidence.',
            "  Judge at most 10 pairs.",
            "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
        ])
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertIn("private data", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
