import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript import _semantic_join


def _program(setup, margin_clause="and a margin of at least 15%", tail=None):
    lines = [
        "EnglishScript 1.13.",
        "A charge has a merchant (text) and an amount (USD).",
        "A receipt has a vendor (text) and an amount (USD).",
        *setup,
        "Match each c in all charges to at most one r in all receipts:",
        "  Only pair when r's amount is c's amount.",
        f'  Judge whether they are "the same purchase" with at least 80% confidence {margin_clause}.',
        "  Judge at most 50 pairs.",
        "  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.",
    ]
    if tail:
        lines.extend(tail)
    else:
        lines.append(
            'Say "{the number of items in paired}, {the number of items in missing}, {the number of items in unclear}".'
        )
    return "\n".join(lines)


def _table_judge(scores):
    def judge(batch):
        replies = []
        for request in batch:
            state = request["state"]
            score = 0.0
            for (left_name, right_name), value in scores.items():
                if f"called {left_name}" in state and f"called {right_name}" in state:
                    score = value
                    break
            replies.append(score)
        return replies

    return judge


def _result_names(program, world):
    paired = world.globals.vars[program.compiler.globals.names["paired"].slot]
    missing = world.globals.vars[program.compiler.globals.names["missing"].slot]
    unclear = world.globals.vars[program.compiler.globals.names["unclear"].slot]
    return (
        [(item.field("left").name, item.field("right").name, item.field("confidence")) for item in paired],
        [item.name for item in missing],
        [item.name for item in unclear],
    )


class SemanticJoinMarginAndAssignmentTests(unittest.TestCase):
    def test_right_side_contention_within_margin_marks_all_competitors_ambiguous(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C3 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({("C1", "R1"): 0.90, ("C2", "R1"): 0.85, ("C3", "R1"): 0.84}),
        )
        self.assertEqual(out, ["0, 0, 3"])
        self.assertEqual(_result_names(program, world), ([], [], ["C1", "C2", "C3"]))

    def test_right_side_winner_clearing_exact_margin_matches_cleanly(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({("C1", "R1"): 0.95, ("C2", "R1"): 0.80}),
        )
        self.assertEqual(out, ["1, 1, 0"])
        self.assertEqual(
            _result_names(program, world),
            ([("C1", "R1", Fraction(19, 20))], ["C2"], []),
        )

    def test_below_threshold_runner_up_within_margin_abstains(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R2 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({("C1", "R1"): 0.85, ("C1", "R2"): 0.75}),
        )
        self.assertEqual(out, ["0, 0, 1"])
        self.assertEqual(_result_names(program, world), ([], [], ["C1"]))

    def test_below_threshold_competitor_on_right_abstains_without_marking_low_score_ambiguous(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({("C1", "R1"): 0.85, ("C2", "R1"): 0.75}),
        )
        self.assertEqual(out, ["0, 1, 1"])
        self.assertEqual(_result_names(program, world), ([], ["C2"], ["C1"]))

    def test_claimed_receipt_with_low_cross_score_does_not_block_clear_match(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Bakery" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R2 whose vendor is "Bakery" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({
                ("C1", "R1"): 0.85,
                ("C1", "R2"): 0.75,
                ("C2", "R2"): 0.95,
                ("C2", "R1"): 0.10,
            }),
        )
        self.assertEqual(out, ["2, 0, 0"])
        self.assertEqual(
            _result_names(program, world),
            ([("C1", "R1", Fraction(17, 20)), ("C2", "R2", Fraction(19, 20))], [], []),
        )

    def test_global_assignment_near_tie_abstains_even_when_each_row_clears_local_margin(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R2 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup, margin_clause="and margin at least 15%"))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({
                ("C1", "R1"): 0.96,
                ("C1", "R2"): 0.80,
                ("C2", "R1"): 0.95,
                ("C2", "R2"): 0.80,
            }),
        )
        self.assertEqual(out, ["0, 0, 2"])
        self.assertEqual(_result_names(program, world), ([], [], ["C1", "C2"]))

    def test_global_assignment_resolves_unique_one_to_one_elimination(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R2 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({
                ("C1", "R1"): 0.95,
                ("C1", "R2"): 0.85,
                ("C2", "R1"): 0.90,
                ("C2", "R2"): 0.10,
            }),
        )
        self.assertEqual(out, ["2, 0, 0"])
        self.assertEqual(
            _result_names(program, world),
            ([("C1", "R2", Fraction(17, 20)), ("C2", "R1", Fraction(9, 10))], [], []),
        )

    def test_second_choice_cascade_checks_margin_of_actual_assigned_edge(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R2 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R3 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({
                ("C1", "R1"): 0.97,
                ("C1", "R2"): 0.82,
                ("C1", "R3"): 0.80,
                ("C2", "R1"): 0.99,
            }),
        )
        self.assertEqual(out, ["1, 0, 1"])
        self.assertEqual(
            _result_names(program, world),
            ([("C2", "R1", Fraction(99, 100))], [], ["C1"]),
        )

    def test_unrelated_ambiguous_component_does_not_poison_clear_component(self):
        setup = [
            'There is a charge called C1 whose merchant is "Bookstore" and whose amount is $12.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Bookstore" and whose amount is $12.',
            'There is a receipt called R2 whose vendor is "Cafe" and whose amount is $5.',
            'There is a receipt called R3 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))
        out = []
        world = program.run(
            out=out.append,
            judges=_table_judge({
                ("C1", "R1"): 0.94,
                ("C2", "R2"): 0.90,
                ("C2", "R3"): 0.86,
            }),
        )
        self.assertEqual(out, ["1, 0, 1"])
        self.assertEqual(
            _result_names(program, world),
            ([("C1", "R1", Fraction(47, 50))], [], ["C2"]),
        )

    def test_assignment_verifier_rejects_duplicate_right_match(self):
        setup = [
            'There is a charge called C1 whose merchant is "Cafe" and whose amount is $5.',
            'There is a charge called C2 whose merchant is "Cafe" and whose amount is $5.',
            'There is a receipt called R1 whose vendor is "Cafe" and whose amount is $5.',
        ]
        program = compile_source(_program(setup))

        def broken_solver(left_ids, right_ids, edges):
            return [(left_ids[0], right_ids[0], Fraction(9, 10)), (left_ids[1], right_ids[0], Fraction(9, 10))]

        with patch("englishscript.solver.solve_max_weight_matching", side_effect=broken_solver):
            with self.assertRaises(EnglishError) as raised:
                program.run(
                    out=lambda _: None,
                    judges=_table_judge({("C1", "R1"): 0.90, ("C2", "R1"): 0.90}),
                )
        self.assertIn("one-to-one assignment check", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
