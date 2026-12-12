import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript import _semantic_join


def _source(block, setup, left_fields="a merchant (text) and an amount (USD)",
            right_fields="a vendor (text) and an amount (USD)"):
    lines = [
        "EnglishScript 1.13.",
        f"A charge has {left_fields}.",
        f"A receipt has {right_fields}.",
        *setup,
        "Match each c in all charges to at most one r in all receipts:",
        f"  {block}",
        '  Judge whether they are "the same purchase" with at least 80% confidence.',
        "  Judge at most 200 pairs.",
        "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
    ]
    return "\n".join(lines)


def _charges_and_receipts(count):
    return [
        f'There is a charge called C{i} whose merchant is "Shop {i}" and whose amount is ${i}.'
        for i in range(count)
    ] + [
        f'There is a receipt called R{i} whose vendor is "Shop {i}" and whose amount is ${i}.'
        for i in range(count)
    ]


class JoinBlockingTests(unittest.TestCase):
    def test_exact_key_joins_measure_only_matching_predicate_checks(self):
        source = _source("Only pair when r's amount is c's amount.", _charges_and_receipts(100))
        program = compile_source(source)
        measured = []
        original = _semantic_join._blocking_candidates

        def count_checks(*args, **kwargs):
            result, checks = original(*args, **kwargs)
            measured.append((len(result), checks))
            return result, checks

        with patch.object(_semantic_join, "_blocking_candidates", side_effect=count_checks):
            program.run(out=lambda _: None, judges=lambda batch: [0.9 for _ in batch])

        self.assertEqual(measured, [(100, 100)])

    def test_non_indexable_scan_over_budget_fails_before_provider_dispatch(self):
        setup = _charges_and_receipts(3)
        source = _source("Only pair when r's amount + $0 is more than c's amount.", setup)
        source = source.replace("Judge at most 200 pairs.", "Judge at most 3 pairs.")
        program = compile_source(source)
        calls = []

        with self.assertRaises(EnglishError) as raised:
            program.run(out=lambda _: None, judges=lambda batch: calls.append(batch) or [0.9] * len(batch))

        self.assertEqual(raised.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_indexed_inequality_counts_the_three_actual_candidates(self):
        source = _source("Only pair when r's amount is more than c's amount.", _charges_and_receipts(3))
        for limit in (2, 3):
            program = compile_source(source.replace("Judge at most 200 pairs.", f"Judge at most {limit} pairs."))
            calls = []

            def judge(batch):
                calls.extend(batch)
                return [0.9] * len(batch)

            if limit == 2:
                with self.assertRaises(EnglishError) as raised:
                    program.run(out=lambda _: None, judges=judge)
                self.assertEqual(raised.exception.problem, "a scan limit")
                self.assertEqual(calls, [])
            else:
                program.run(out=lambda _: None, judges=judge)
                self.assertEqual(len(calls), 3)

    def test_or_condition_is_not_mistaken_for_an_exact_blocking_key(self):
        setup = [
            'There is a charge called C1 whose merchant is "One" and whose amount is $1.',
            'There is a charge called C2 whose merchant is "Two" and whose amount is $2.',
            'There is a receipt called R1 whose vendor is "One" and whose amount is $1.',
            'There is a receipt called R2 whose vendor is "Two" and whose amount is $2.',
        ]
        source = _source("Only pair when r's amount is c's amount or r's amount is more than c's amount.", setup)
        source = source.replace("Judge at most 200 pairs.", "Judge at most 4 pairs.")
        program = compile_source(source)
        requests = []

        program.run(out=lambda _: None, judges=lambda batch: requests.extend(batch) or [0.9] * len(batch))

        self.assertEqual(len(requests), 3)

    def test_duplicate_exact_keys_are_capped_before_any_judgement(self):
        setup = [
            'There is a charge called C1 whose merchant is "One" and whose amount is $1.',
            'There is a charge called C2 whose merchant is "Two" and whose amount is $1.',
            'There is a receipt called R1 whose vendor is "One" and whose amount is $1.',
            'There is a receipt called R2 whose vendor is "Two" and whose amount is $1.',
        ]
        source = _source("Only pair when r's amount is c's amount.", setup)
        source = source.replace("Judge at most 200 pairs.", "Judge at most 3 pairs.")
        program = compile_source(source)
        calls = []

        with self.assertRaises(EnglishError) as raised:
            program.run(out=lambda _: None, judges=lambda batch: calls.append(batch) or [0.9] * len(batch))

        self.assertEqual(raised.exception.problem, "a scan limit")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
