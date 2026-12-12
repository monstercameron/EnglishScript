import unittest
import re

from englishscript import EnglishError, compile_source


def _source(block, setup):
    return "\n".join([
        "EnglishScript 1.13.",
        "A charge has an amount (USD).",
        "A receipt has an amount (USD).",
        *setup,
        *block,
    ])


def _join_block(rule, cap):
    return [
        "Match each c in all charges to at most one r in all receipts:",
        "  " + rule,
        '  Judge whether they are "the same purchase" with at least 80% confidence.',
        f"  Judge at most {cap} pairs.",
        "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
    ]


class SemanticRangeTests(unittest.TestCase):
    def test_range_blocking_avoids_cartesian_scan_and_preserves_matches(self):
        setup = [
            f"There is a charge called C{index} whose amount is ${index}."
            for index in range(25)
        ] + [
            f"There is a receipt called R{index} whose amount is ${index}."
            for index in range(25)
        ]
        source = _source(
            _join_block("Only pair when r's amount is at least c's amount.", 350)
            + ['Say "{the number of items in paired}".'],
            setup,
        )
        calls = []
        lines = []
        compile_source(source).run(
            out=lines.append,
            judges=lambda batch: calls.extend(batch) or [0.95 for _ in batch],
        )
        self.assertEqual(lines, ["25"])
        self.assertEqual(len(calls), 325)
        self.assertLess(len(calls), 25 * 25)

    def test_multiple_inequalities_fall_back_to_the_pair_cap(self):
        setup = [
            "There is a charge called C1 whose amount is $1.",
            "There is a charge called C2 whose amount is $3.",
            "There is a receipt called R1 whose amount is $2.",
            "There is a receipt called R2 whose amount is $4.",
        ]
        source = _source(
            _join_block(
                "Only pair when r's amount is at least c's amount and "
                "r's amount is at most c's amount + $1.",
                3,
            ),
            setup,
        )
        calls = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(
                out=lambda _: None,
                judges=lambda batch: calls.extend(batch) or [0.95 for _ in batch],
            )
        self.assertEqual(caught.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_range_candidates_over_the_cap_fail_before_judging(self):
        setup = [
            "There is a charge called C1 whose amount is $1.",
            "There is a charge called C2 whose amount is $2.",
            "There is a receipt called R1 whose amount is $1.",
            "There is a receipt called R2 whose amount is $2.",
        ]
        source = _source(
            _join_block("Only pair when r's amount is at least c's amount.", 2), setup,
        )
        calls = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(
                out=lambda _: None,
                judges=lambda batch: calls.extend(batch) or [0.95 for _ in batch],
            )
        self.assertEqual(caught.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_selected_right_candidates_keep_source_order_for_equal_and_unsorted_values(self):
        setup = ["There is a charge called C1 whose amount is $5."] + [
            f"There is a receipt called R{index} whose amount is ${amount}."
            for index, amount in enumerate((9, 5, 7, 5), 1)
        ]
        calls = []
        compile_source(_source(
            _join_block("Only pair when r's amount is at least c's amount.", 4), setup,
        )).run(
            out=lambda _: None,
            judges=lambda batch: calls.extend(batch) or [0.95 for _ in batch],
        )
        requested = [re.search(r"receipt called (R\d+)", request["state"]).group(1) for request in calls]
        self.assertEqual(requested, ["R1", "R2", "R3", "R4"])

    def test_strict_and_reversed_inequalities_keep_their_boundaries(self):
        setup = [
            f"There is a charge called C{index} whose amount is ${index}."
            for index in range(3)
        ] + [
            f"There is a receipt called R{index} whose amount is ${index}."
            for index in range(3)
        ]
        for rule, expected in (
            ("Only pair when r's amount is more than c's amount.", 3),
            ("Only pair when c's amount is less than r's amount.", 3),
            ("Only pair when r's amount is at most c's amount.", 6),
            ("Only pair when c's amount is at least r's amount.", 6),
        ):
            with self.subTest(rule=rule):
                calls = []
                compile_source(_source(
                    _join_block(rule, 9), setup,
                )).run(
                    out=lambda _: None,
                    judges=lambda batch: calls.extend(batch) or [0.95 for _ in batch],
                )
                self.assertEqual(len(calls), expected)


if __name__ == "__main__":
    unittest.main()
