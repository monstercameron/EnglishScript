from fractions import Fraction
from itertools import product
import unittest

from englishscript import compile_source, prove_source
from englishscript._cash_horizon import plan_draws
from englishscript.lexer import EnglishError


def look(days, *rows, unit="cash", amount="money", amounts="money", cost="money"):
    heading = (f"Look {days} days ahead for {unit}, giving the outcome (text), the first draw ({amount}, if any), "
               f"the draws (list of {amounts}), the price ({cost}, if any), and the bad day (number, if any):\n")
    return heading + "".join(f"  {row}\n" for row in rows)


REPORT = """Say outcome.
Say first draw or else $0.
Say price or else $0.
Say bad day or else 0.
"""


def run(source):
    lines = []
    compile_source(source).run(out=lines.append)
    return lines


class CashHorizonTests(unittest.TestCase):
    def assertRefused(self, source, text, stage=None):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertIn(text, caught.exception.message)
        if stage:
            self.assertEqual(caught.exception.stage, stage)

    def test_draws_come_as_late_as_the_daily_limit_allows(self):
        lines = run(look(
            5, "Start with $100.50.", "Keep at least $20.00.", "On day 3, spend $150.25.", "On day 5, receive $80.00.",
            "Credit line up to $50.00 per day, at most $100.00 in total, costing $0.05 per dollar.",
        ) + REPORT + "For each draw in draws:\n  Say draw.\n")
        self.assertEqual(lines, ["planned", "$0", "$3.49", "0", "$0", "$19.75", "$50", "$0", "$0"])

    def test_the_first_day_that_cannot_work_is_named(self):
        lines = run(look(
            10, "Start with $100.", "Keep at least $50.", "On day 4, spend $120.", "On day 6, spend $500.",
            "Credit line up to $100 per day, at most $150 in total, costing 5%.",
        ) + REPORT)
        self.assertEqual(lines, ["nothing works", "$0", "$0", "6"])

    def test_a_year_is_planned_exactly(self):
        lines = run(look(
            365, "Start with $1000.", "Keep at least $0.", "Every day, spend $20.", "Every day, receive $19.50.",
            "On day 300, spend $3000.", "Credit line up to $100 per day, at most $4000 in total, costing 5%.",
        ) + REPORT)
        self.assertEqual(lines, ["planned", "$0", "$109.13", "0"])

    def test_a_daily_cost_counts_every_day_the_draw_is_owed(self):
        plan, failing = plan_draws(Fraction(0), [Fraction(-10), Fraction(0), Fraction(-5)], Fraction(0),
                                   rate=Fraction(1, 100), per_day=True)
        self.assertIsNone(failing)
        self.assertEqual(plan.draws, (10, 0, 5))
        self.assertEqual(plan.total_cost, Fraction(35, 100))

    def test_plans_match_an_exhaustive_search(self):
        for flows in product((-2, 0, 1), repeat=3):
            for ceiling, daily, total in product((None, 2), (None, 1, 2), (None, 3)):
                highest = daily if daily is not None else 6
                fitting = []
                for draws in product(range(highest + 1), repeat=3):
                    balance, works = 1, total is None or sum(draws) <= total
                    for flow, draw in zip(flows, draws):
                        balance += flow + draw
                        works = works and balance >= 0 and (ceiling is None or balance <= ceiling)
                    if works:
                        fitting.append(3 * draws[0] + 2 * draws[1] + draws[2])
                with self.subTest(flows=flows, ceiling=ceiling, daily=daily, total=total):
                    plan, _ = plan_draws(Fraction(1), [Fraction(flow) for flow in flows], Fraction(0), ceiling=ceiling,
                                         daily_limit=daily, total_limit=total, rate=Fraction(1), per_day=True)
                    self.assertEqual(None if plan is None else plan.total_cost, min(fitting, default=None))

    def test_stock_takes_a_list_of_flows_and_a_ceiling(self):
        lines = run("""Let demand be an empty list of numbers.
Add -30 to demand.
Add -40 to demand.
Add -20 to demand.
Add 10 to demand.
""" + look(4, "Start with 50.", "Keep at least 10.", "Keep at most 80.", "With daily flows demand.",
           "Allow up to 35 per day, costing $2.50 per unit.", unit="stock", amount="number", amounts="numbers")
            + "Say outcome.\nSay price or else $0.\nFor each draw in draws:\n  Say draw.\n")
        self.assertEqual(lines, ["planned", "$125", "0", "30", "20", "0"])

    def test_plans_work_inside_a_verb(self):
        block = look(5, "Start with the opening.", "Keep at least $0.", "Every day, spend $30.",
                     "Credit line up to $50 per day, costing 5%.")
        body = "".join(f"  {line}\n" for line in block.splitlines())
        lines = run(f"To forecast an opening (money):\n{body}  Say outcome.\n  Say price or else $0.\nForecast $100.\n")
        self.assertEqual(lines, ["planned", "$2.50"])

    def test_a_plan_made_from_private_amounts_stays_private(self):
        firm = "A firm has a private balance (money).\nThere is a firm called Acme whose balance is $100.\n"
        plan = look(5, "Start with Acme's balance.", "Keep at least $0.", "Every day, spend $30.",
                    "Credit line up to $50 per day, costing 5%.")
        for result in ("outcome", "first draw or else $0", "price or else $0", "bad day or else 0"):
            with self.subTest(result=result):
                self.assertRefused(f"{firm}{plan}Write \"{{{result}}}\" to the file \"plan.txt\".\n", "private data", "compile")

    def test_wrong_rows_are_refused(self):
        start, floor, credit = "Start with $10.", "Keep at least $0.", "Credit line up to $5 per day, costing 5%."
        self.assertRefused(look(366, start, floor, credit), "from 1 to 365", "compile")
        self.assertRefused(look(5, floor, credit), "Start with", "compile")
        self.assertRefused(look(5, start, floor), "needs a source", "compile")
        self.assertRefused(look(5, start, floor, credit, credit), "one source", "compile")
        self.assertRefused(look(5, start, floor, "On day 6, spend $1.", credit), "Day 6", "compile")
        self.assertRefused(look(5, start, floor, "On day 2, spend 4.", credit), "must be", "compile")
        self.assertRefused(look(5, start, floor, "On day 2, spend -$5.", credit), "less than zero", "run")
        self.assertRefused(look(5, "Start with $10.005.", floor, credit), "whole cents")

    def test_the_prover_does_not_claim_to_know_the_plan(self):
        block = look(2, "Start with $10.", "Keep at least $0.", "Credit line up to $10 per day, costing 5%.")
        body = "".join(f"  {line}\n" for line in block.splitlines())
        results, _, _ = prove_source(
            f'To plan today, giving (text):\n  By the end, the answer is "planned".\n{body}  The answer is outcome.\n')
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))


if __name__ == "__main__":
    unittest.main()
