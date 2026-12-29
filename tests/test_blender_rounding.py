import unittest
from fractions import Fraction

from englishscript.compiler import compile_source, prove_source


HEAD = "To work out the result (money) for an amount (money):\n"
NUMBERS = "To work out the result (number) for an amount (number):\n"
NEVER_MORE = "  This value works only when the amount is at least $0 and the amount is at most $100.\n"


def promises(source):
    return [one for one in prove_source(source)[0]
            if one.line is not None and one.line.text.strip().startswith(("By the end", "Each time round"))]


def said(source):
    heard = []
    compile_source(source, prove=False).run(out=heard.append)
    return heard


class Rounding(unittest.TestCase):
    def holds(self, source):
        found = promises(source)
        self.assertTrue(found)
        self.assertEqual({one.status for one in found}, {"holds"}, [one.message for one in found])

    def fails(self, source):
        found = [one for one in promises(source) if one.status != "holds"]
        self.assertEqual([one.status for one in found], ["fails"], [one.message for one in found])
        return found[0].counterexample

    def cannot_tell(self, source, reason):
        found = [one for one in promises(source) if one.status != "holds"]
        self.assertEqual([one.status for one in found], ["unknown"], [one.message for one in found])
        self.assertIn(reason, found[0].message)

    def disproved_by_running(self, head, promise, *body):
        source = head + f"  By the end, {promise}.\n" + "".join(f"  {line}\n" for line in body)
        given = self.fails(source)["the amount"].replace("$", "")
        sign = "$" if head == HEAD else ""
        value = f"{sign}{given}" if not given.startswith("-") else f"({sign}0 - {sign}{given[1:]})"
        condition = promise.replace("the answer", f"(the result for {value})").replace("the amount", f"({value})")
        program = head + "".join(f"  {line}\n" for line in body)
        self.assertEqual(said(f'{program}\nIf {condition}:\n  Say "kept".\nOtherwise:\n  Say "broken".\n'), ["broken"])


class ToAStep(Rounding):
    def test_nearest_is_within_half_a_step(self):
        body = "  The answer is the amount rounded to the nearest $0.05.\n"
        self.holds(HEAD + "  By the end, the answer is at least the amount - $0.025 and the answer is at most "
                   "the amount + $0.025.\n" + body)
        self.disproved_by_running(HEAD, "the answer is at most the amount + $0.02",
                                  "The answer is the amount rounded to the nearest $0.05.")

    def test_up_and_down_are_less_than_one_step_away(self):
        self.holds(HEAD + "  By the end, the answer is at least the amount and the answer is less than the amount + $5."
                   "\n  The answer is the amount rounded up to the nearest $5.\n")
        self.holds(HEAD + "  By the end, the answer is at most the amount and the answer is more than the amount - $5."
                   "\n  The answer is the amount rounded down to the nearest $5.\n")
        self.disproved_by_running(HEAD, "the answer is at least the amount - $4.98",
                                  "The answer is the amount rounded down to the nearest $5.")
        self.disproved_by_running(HEAD, "the answer is at most the amount + $4.98",
                                  "The answer is the amount rounded up to the nearest $5.")

    def test_a_total_that_is_already_a_whole_number_of_steps_does_not_move(self):
        self.holds(HEAD + "  By the end, the answer is $0.\n"
                   "  Let cents be the amount rounded to the nearest $0.01.\n"
                   "  The answer is (cents rounded up to the nearest $0.01) - cents.\n")


class Ties(Rounding):
    def test_a_tie_goes_away_from_zero_on_both_sides(self):
        for amount, answer in (("5 / 2", "3"), ("(0 - 5) / 2", "(0 - 3)"), ("7 / 2", "4"), ("(0 - 1) / 2", "(0 - 1)")):
            program = NUMBERS + "  The answer is the amount rounded.\n"
            self.assertEqual(said(f'{program}\nIf (the result for ({amount})) is {answer}:\n  Say "y".\n'), ["y"])
            self.holds(NUMBERS + f"  This value works only when the amount is {amount}.\n"
                       f"  By the end, the answer is {answer}.\n  The answer is the amount rounded.\n")

    def test_a_tie_rounded_the_other_way_is_refused_with_the_tie(self):
        given = self.fails(NUMBERS + "  This value works only when the amount is (0 - 5) / 2.\n"
                           "  By the end, the answer is (0 - 2).\n  The answer is the amount rounded.\n")
        self.assertEqual(given["the amount"], "-2.5")

    def test_negative_amounts(self):
        self.holds(HEAD + "  This value works only when the amount is less than $0.\n"
                   "  By the end, the answer is at most $0 and the answer is at least the amount - $0.5.\n"
                   "  The answer is the amount rounded to the nearest $1.\n")
        self.holds(HEAD + "  By the end, the answer is at most the amount.\n"
                   "  The answer is the amount rounded down to the nearest $1.\n")
        self.disproved_by_running(HEAD, "the answer is at least $0 - $3",
                                  "If the amount is at least $0 - $3 and the amount is less than $0:",
                                  "  The answer is the amount rounded down to the nearest $2.",
                                  "The answer is $0.")


class Totals(Rounding):
    def test_shares_that_must_add_up(self):
        self.holds(HEAD + "  This value works only when the amount is at least $0.\n"
                   "  By the end, the answer is at least $0.\n"
                   "  Let share be (the amount / 3) rounded down to the nearest $0.01.\n"
                   "  The answer is the amount - share - share.\n")
        self.disproved_by_running(HEAD, "the answer is at least $0",
                                  "Let share be (the amount / 3) rounded up to the nearest $1.",
                                  "The answer is the amount - share - share - share.")

    def test_rounding_each_part_is_not_rounding_the_total(self):
        self.disproved_by_running(
            HEAD, "the answer is the amount rounded to the nearest $1",
            "Let half be the amount / 2.",
            "The answer is (half rounded to the nearest $1) + (half rounded to the nearest $1).")

    def test_the_same_rounding_twice_is_the_same_amount(self):
        self.holds(HEAD + "  By the end, the answer is $0.\n"
                   "  Let one be (the amount / 3) rounded to the nearest $0.01.\n"
                   "  Let two be (the amount / 3) rounded to the nearest $0.01.\n"
                   "  The answer is one - two.\n")


class WhatCannotBeSettled(Rounding):
    def test_an_unknown_step(self):
        self.cannot_tell(
            "To work out the result (money) for an amount (money) by a step (money):\n"
            "  By the end, the answer is at least the amount.\n"
            "  The answer is the amount rounded up to the nearest the step.\n",
            "the step it is rounded to isn't known to be one amount of more than nothing")

    def test_a_hidden_condition_inside_a_rounded_value_is_still_checked(self):
        source = ("To work out the fee (money) for an order (money):\n"
                  "  This value works only when the order is at least $1.\n  The answer is the order.\n\n"
                  "To work out the bill (money) for an order (money):\n"
                  "  The answer is (the fee for the order) rounded to the nearest $0.05.\n")
        self.assertIn("fails", [one.status for one in prove_source(source)[0]])


class Loops(Rounding):
    BASKET = ("To work out the total (money) for a basket (list of money):\n"
              "  By the end, the answer is at least $0.\n  Let sum be $0.\n  For each price in the basket:\n"
              "    Each time round, sum is at least $0.\n    If price is more than $0:\n"
              "      Set sum to sum + (price rounded to the nearest $0.05).\n  The answer is sum.\n")

    def test_a_promise_kept_each_time_round(self):
        self.holds(self.BASKET)

    def test_a_promise_broken_before_the_first_round(self):
        found = promises(self.BASKET.replace("Each time round, sum is at least $0.",
                                             "Each time round, sum is at least $1."))
        self.assertIn("fails", [one.status for one in found])

    def test_a_round_that_can_break_the_promise_is_not_accepted(self):
        source = self.BASKET.replace("price rounded to the nearest $0.05)",
                                     "price rounded down to the nearest $0.05) - $0.01")
        self.assertNotEqual({one.status for one in promises(source)}, {"holds"})


class PrivateAndImagined(Rounding):
    MEMBER = ("A member has a confidential balance (money).\n"
              "To work out the shown (money) for a member (member):\n"
              "  By the end, the answer is at {} the member's balance.\n"
              "  The answer is the member's balance rounded up to the nearest $10.\n")

    def test_private(self):
        self.holds(self.MEMBER.format("least"))
        self.fails(self.MEMBER.format("most"))

    def test_imagined(self):
        source = ("A till has a sum (money).\nTo round a till (till):\n  This verb changes only the till's sum.\n"
                  "  By the end, the till's sum is at least $0.\n  If the till's sum is less than $0:\n"
                  "    Set the till's sum to $0.\n  Suppose:\n    Set the till's sum to $7.\n"
                  "  Let guess be the till's sum rounded down to the nearest $5.\n"
                  "  Set the till's sum to the till's sum rounded down to the nearest $5.\n\n"
                  "There is a till called Front whose sum is $12.\nRound Front.\nSay Front's sum.\n")
        self.holds(source)
        self.assertEqual(said(source), ["$10"])


class Remainders(Rounding):
    def test_the_remainder_by_a_known_divisor_is_exact(self):
        head = NUMBERS + "  This value works only when the amount is at least 0 and the amount is a whole number.\n"
        self.holds(head + "  By the end, the answer is 0.\n"
                   "  The answer is the remainder of (the amount * 4) divided by 2.\n")
        self.holds(NUMBERS + "  By the end, the answer is at most 0 and the answer is more than 0 - 4.\n"
                   "  The answer is the remainder of the amount divided by (0 - 4).\n")
        self.disproved_by_running(NUMBERS, "the answer is at most 3",
                                  "The answer is the remainder of the amount divided by 4.")
        self.disproved_by_running(NUMBERS, "the answer is at least 0 - 1",
                                  "The answer is the remainder of the amount divided by (0 - 4).")


class UnknownDivisors(Rounding):
    REST = ("To rest for an amount (number), giving (number):\n"
            "  This verb works only when the amount is at least 0.\n"
            "  By the end, the answer is at most the amount.\n"
            "  Let divisor be 1 + the amount.\n"
            "  The answer is the remainder of 5 divided by divisor.\n")

    def test_a_remainder_that_cannot_be_worked_out_is_not_a_crash(self):
        self.cannot_tell(self.REST, "remainder by an unknown divisor")

    def test_it_is_no_crash_where_a_verb_promises_never_to_fail(self):
        source = self.REST.replace("  By the end, the answer is at most the amount.\n", "  This verb never fails.\n")
        source = source.replace("The answer is the remainder of 5 divided by divisor.",
                                "The answer is 1 / ((the remainder of 5 divided by divisor) - 4.9).")
        self.assertEqual({one.status for one in prove_source(source)[0]}, {"unknown"})


class ApproximateNumbers(Rounding):
    def test_rounding_an_approximate_number_beside_a_promise(self):
        source = ("To work out the size (number) for a side (approximate number):\n"
                  "  By the end, the answer is 1.\n"
                  "  Let shown be the side rounded to 1 decimal place.\n"
                  "  If shown is more than 0:\n    The answer is 1.\n"
                  "  The answer is 0.\n")
        self.assertEqual([one.status for one in promises(source)], ["unknown"])


if __name__ == "__main__":
    unittest.main()
