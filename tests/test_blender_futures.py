"""Forecasts with "Imagine ... over N days:", choosing between them, and where the choice turns."""

import json
import unittest

from englishscript import EnglishError, compile_source

from tests.test_blender_estimates import forty


def table(*rows):
    return "  Consider these outcomes:\n" + "".join(f"    {row}\n" for row in rows)


def forecast(name, *rows, spend="$0", label="a choice", days=90, extra=""):
    return (f"Imagine {label} over {days} days:\n  Spend {spend} today.\n"
            "  Within 7 days, each contact costs $5.\n  Within 90 days, a return contributes $50.\n"
            f"{extra}{table(*rows)}  Call the forecast {name}.\n")


STANDARD_ROWS = ("40% return without a contact.", "20% return with one contact.",
                 "20% have one contact without a return.", "20% have neither.")
EXPRESS_ROWS = ("70% return without a contact.", "10% return with one contact.",
                "10% have one contact without a return.", "10% have neither.")
STANDARD = forecast("standard service", *STANDARD_ROWS, label="declining the upgrade")
EXPRESS = forecast("express service", *EXPRESS_ROWS, spend="$8", label="granting the upgrade")


def numbers(name):
    return "".join(f"Say the {field} of {name}.\n" for field in
                   ("expected contribution", "later contribution", "later cost", "cost today",
                    "worst contribution", "loss chance"))


REFUND = "  Within 90 days, each refund costs $0.\n"
OWED = forecast("standard service", "40% have a refund and 1 return.", "20% have a refund, a return and a contact.",
                "20% have a refund and one contact without a return.", "20% have a refund.", extra=REFUND)


def family(rate, refund="a refund and ", spend="$8", amount="$50"):
    return (f"Let the express return rate be {rate}.\nImagine granting the upgrade over 90 days:\n"
            f"  Spend {spend} today.\n  Within 7 days, each contact costs $5.\n"
            f"  Within 90 days, a return contributes {amount}.\n{REFUND}"
            + table(f"(the express return rate - 10%) have {refund}a return.",
                    "10% have a refund, a return and a contact.", "10% have a refund and a contact.",
                    f"(90% - the express return rate) have {refund}no contact.")
            + "  Call the forecast express service.\n")


def compare(budget="$8", rules="  Require every outcome to have a refund.\n"):
    return ("Compare standard service and express service over 90 days:\n"
            f"{rules}  Spend at most {budget} today.\n  Prefer the greatest expected net contribution.\n"
            "  When tied, prefer the lower cost today.\n  If still tied, ask for review.\n"
            "  Call the recommendation the preferred service.\n")


CHOSEN = 'Say the choice of the preferred service or else "review".\nSay the reason of the preferred service.\n'


def turning(low="60%", high="90%"):
    return ("Explain when the choice of the preferred service changes as the express return rate varies from "
            f"{low} to {high}, and let the turning point (text) be the explanation.\nSay the turning point.\n")


def said(body):
    out = []
    compile_source("Use structured English.\n" + body).run(out=out.append, simulated=True)
    return out


class Forecasts(unittest.TestCase):
    def refused(self, body, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source("Use structured English.\n" + body).run(out=lambda line: None)
        self.assertIn(words, caught.exception.message)
        self.assertIsNotNone(caught.exception.line)

    def test_each_total_reconciles_to_expense_contribution_and_contact_cost(self):
        self.assertEqual(said(STANDARD + EXPRESS + numbers("standard service") + numbers("express service")),
                         ["$28", "$30", "$2", "$0", "-$5", "20%", "$31", "$40", "$1", "$8", "-$13", "20%"])

    def test_the_order_of_outcomes_changes_nothing(self):
        turned = forecast("express service", *EXPRESS_ROWS[::-1], spend="$8")
        self.assertEqual(said(turned + numbers("express service")), ["$31", "$40", "$1", "$8", "-$13", "20%"])

    def test_the_same_marginals_with_another_joint_table_keep_the_mean_only(self):
        together = forecast("other", "80% have a return.", "20% have a contact.", spend="$8")
        self.assertEqual(said(together + numbers("other")), ["$31", "$40", "$1", "$8", "-$13", "20%"])
        both = forecast("other", "60% have a return.", "20% have a return and a contact.", "20% have neither.",
                        spend="$8")
        self.assertEqual(said(both + numbers("other")), ["$31", "$40", "$1", "$8", "-$8", "20%"])

    def test_the_breakdown_shows_each_cost(self):
        lines = said(EXPRESS + "Say express service.\n")[0].splitlines()
        self.assertIn("Spent today: $8.", lines)
        self.assertIn("Contact within 7 days: 20% expected, $5 each, -$1.", lines)
        self.assertIn("Return within 90 days: 80% expected, $50 each, $40.", lines)

    def test_delayed_purchases_and_two_support_contacts(self):
        rows = ("50% have a return on day 80.", "50% have two contacts on day 7 and no return.")
        self.assertEqual(said(forecast("late", *rows) + "Say the expected contribution of late.\n"), ["$20"])

    def test_the_highest_mean_can_have_the_worse_downside(self):
        safe = forecast("safe", "100% have neither.")
        bold = forecast("bold", "50% have a return.", "50% have neither.", spend="$20")
        body = safe + bold + ("Say the expected contribution of safe.\nSay the expected contribution of bold.\n"
                              "Say the worst contribution of safe.\nSay the worst contribution of bold.\n")
        self.assertEqual(said(body), ["$0", "$5", "$0", "-$20"])

    def test_tables_that_are_refused(self):
        self.refused(forecast("x", "-10% have a return.", "110% have neither."), "below 0%")
        self.refused(forecast("x", "40% have a return.", "50% have neither."), "total 90%")
        self.refused(forecast("x", "40% have a contact on day 8.", "60% have neither."), "outside the 7 days")
        self.refused(forecast("x", "40% have a return.", "60% have a return."), "already in the table")
        self.refused(forecast("x", "40% have a return and a return.", "60% have neither."), "listed twice")
        self.refused(forecast("x", "40% have a discount.", "60% have neither."), "An outcome is a chance")
        self.refused(forecast("x", "100% have neither.", days=30), "covers 30")
        self.refused(forecast("x", "100% have neither.", extra="  Within 7 days, each contact costs $5.\n"),
                     "already stated")
        self.refused(forecast("x", "100% have neither.", extra="  Within 7 days, each parcel costs €5.\n"),
                     "one currency")
        self.refused(forecast("x", *(f"1% have {n} contacts." for n in range(65))), "at most 64 rows")

    def test_a_missing_chance_leaves_the_forecast_incomplete_and_unscaled(self):
        world = "A shop has a rate (percent, if any).\nThere is a shop called Main.\n"
        body = world + forecast("x", "Main's rate have a return.", "60% have neither.") + (
            "Say the gap of x.\nSay the expected contribution of x or else -$1.\n"
            "Say the loss chance of x or else 100%.\n")
        self.assertEqual(said(body), ['the chance of "Main\'s rate have a return" is missing', "-$1", "100%"])

    def test_a_missing_amount_leaves_the_forecast_incomplete(self):
        world = "A shop has a fee (money, if any).\nThere is a shop called Main.\n"
        body = world + forecast("x", "100% have a parcel.", extra="  Within 7 days, each parcel costs Main's fee.\n")
        self.assertEqual(said(body + "Say the gap of x.\n"), ['what each "parcel" is worth is missing'])

    def test_forecasts_change_nothing_and_a_failed_one_leaves_the_other(self):
        world = "A jar has a total (money).\nThere is a jar called Main whose total is $7.\n"
        body = world + STANDARD + "Try:\n" + "".join(
            f"  {line}\n" for line in forecast("odd", "33% have a return.", "67% have neither.").splitlines()
        ) + 'If that fails:\n  Say "odd".\n' + EXPRESS + (
            "Say the expected contribution of standard service.\n"
            "Say the expected contribution of express service.\nSay Main's total.\n")
        self.assertEqual(said(body), ["$28", "$31", "$7"])

    def test_the_numbers_stay_imagined(self):
        world = "A jar has a total (money).\nThere is a jar called Main whose total is $0.\n"
        self.refused(world + STANDARD + "Set Main's total to the expected contribution of standard service.\n",
                     "imagined")
        body = world + STANDARD + (
            "Let guess be the expected contribution of standard service.\n"
            "Adapt guess to reality and let agreed be the result where:\n  agreed is at most $10.\n"
            "Set Main's total to agreed.\nSay Main's total.\n")
        self.assertEqual(said(body), ["$10"])

    def test_chances_and_amounts_come_from_estimates_with_their_evidence(self):
        estimate = ('Let the return rate be an estimate, as known on the date "2025-06-01":\n'
                    '  Follow each order whose remedy is "express" for 90 days from its sent day, entered on its '
                    "entry day.\n"
                    "  Look for purchases whose source is the order, dated by their day and entered on their entry "
                    "day.\n"
                    '  The records are complete through the date "2025-06-01".\n'
                    "  Require at least {} cases.\n")
        rows = ("the return rate's chance have a return.", "20% have neither.")
        show = "Say the expected contribution of x or else $0.\n"
        self.assertEqual(said(forty() + estimate.format(30) + forecast("x", *rows) + show), ["$40"])
        self.assertEqual(said(forty() + estimate.format(100) + forecast("x", *rows) + show), ["$0"])


class Choosing(unittest.TestCase):
    def chosen(self, rate, budget="$8", **kwargs):
        return said(OWED + family(rate, **kwargs) + compare(budget) + CHOSEN + turning())

    def test_the_boundary_at_74_percent(self):
        for rate, choice, difference in (("80%", "express service", "$3"), ("73%", "standard service", "$0.50"),
                                         ("74%", "standard service", "ties"), ("75%", "express service", "$0.50")):
            with self.subTest(rate=rate):
                out = self.chosen(rate)
                self.assertEqual(out[0], choice)
                self.assertIn(difference, out[1])
                self.assertIn("The choice turns at 74% of the express return rate: standard service below it and "
                              "express service above it.", out[2])
                self.assertIn("the choice is standard service; the lower side includes equality", out[2])

    def test_a_budget_below_the_upgrade_excludes_it_and_is_named(self):
        out = self.chosen("90%", budget="$7")
        self.assertEqual(out[0], "standard service")
        self.assertIn("express service may not be chosen: it costs $8 today, and the budget is $7.", out[1])
        self.assertIn("The choice stays standard service from 60% to 90%.", out[2])

    def test_skipping_the_refund_on_one_path_rules_an_option_out(self):
        out = self.chosen("90%", refund="")
        self.assertEqual(out[0], "standard service")
        self.assertIn("has no refund", out[1])

    def test_when_every_option_is_ruled_out_nothing_is_chosen(self):
        out = said(OWED + family("80%") + compare(rules="  Require every outcome to have a parcel.\n") + CHOSEN)
        self.assertEqual(out[0], "review")
        self.assertIn("No option may be chosen", out[1])

    def test_an_exact_tie_with_no_rule_left_asks_for_review(self):
        same = forecast("express service", *STANDARD_ROWS)
        out = said(STANDARD + same + compare(rules="") + CHOSEN)
        self.assertEqual(out[0], "review")
        self.assertIn("still tied", out[1])

    def test_no_crossover_in_the_range(self):
        out = said(OWED + family("80%") + compare() + turning("80%", "90%"))
        self.assertIn("The choice stays express service from 80% to 90%.", out[0])

    def test_values_that_give_no_table_of_chances_are_left_out(self):
        out = said(OWED + family("80%") + compare() + turning("0%", "100%"))
        self.assertIn("Below 10% some chance would be below 0%", out[0])
        self.assertIn("Above 90% some chance would be below 0%", out[0])

    def test_a_family_that_does_not_total_100_percent_is_reported(self):
        express = ("Let the express return rate be 80%.\n" + forecast(
            "express service", "the express return rate have a refund and a return.", "20% have a refund.",
            extra=REFUND))
        out = said(OWED + express + compare() + CHOSEN + turning())
        self.assertEqual(out[0], "express service")
        self.assertIn("don't stay at 100%", out[2])

    def test_a_nonlinear_chance_is_reported_apart_from_the_recommendation(self):
        express = ("Let the express return rate be 80%.\n" + forecast(
            "express service", "the smaller of the express return rate and 40% have a refund and a return.", "60% have a refund.",
            extra=REFUND))
        out = said(OWED + express + compare() + CHOSEN + turning())
        self.assertEqual(out[0], "standard service")
        self.assertIn("can't be worked out exactly", out[2])

    def test_missing_evidence_defers(self):
        world = "A shop has a rate (percent, if any).\nThere is a shop called Main.\n"
        unsure = forecast("express service", "Main's rate have a return.", "60% have neither.")
        out = said(world + STANDARD + unsure + compare(rules="") + CHOSEN)
        self.assertEqual(out[0], "review")
        self.assertIn("express service is incomplete", out[1])

    def test_horizons_and_currencies_must_match(self):
        short = forecast("express service", *EXPRESS_ROWS, days=60, spend="$8").replace("90 days, a", "60 days, a")
        with self.assertRaisesRegex(EnglishError, "covers 60 days"):
            compile_source("Use structured English.\n" + STANDARD + short + compare(rules=""))
        euros = forecast("express service", *EXPRESS_ROWS, spend="€8").replace("$", "€")
        with self.assertRaisesRegex(EnglishError, "different currencies"):
            compile_source("Use structured English.\n" + STANDARD + euros + compare(rules=""))

    def test_the_recommendation_is_advice_until_it_is_adapted(self):
        world = 'A customer has a remedy (text).\nThere is a customer called Ann whose remedy is "none".\n'
        base = world + STANDARD + EXPRESS + compare(rules="")
        with self.assertRaisesRegex(EnglishError, "imagined"):
            compile_source("Use structured English.\n" + base +
                           'Set Ann\'s remedy to the choice of the preferred service or else "review".\n')
        body = base + ('Adapt the preferred service to reality using (the choice of the preferred service or else '
                       '"review") and let agreed be the result.\nSet Ann\'s remedy to agreed.\nSay Ann\'s remedy.\n')
        self.assertEqual(said(body), ["express service"])

    def test_a_tone_may_not_decide_the_remedy(self):
        world = ('A customer has a tone (text) and a remedy (text).\n'
                 "A customer's remedy may never depend on the customer's tone.\n"
                 'There is a customer called Ann whose tone is "angry" and whose remedy is "none".\n')
        body = world + STANDARD + EXPRESS + compare(rules="") + (
            "Adapt the preferred service to reality using (the choice of the preferred service or else "
            '"review") and let agreed be the result.\nIf Ann\'s tone is "angry":\n  Set Ann\'s remedy to agreed.\n')
        with self.assertRaisesRegex(EnglishError, "may never depend on"):
            compile_source("Use structured English.\n" + body)

    def test_the_recommendation_can_be_read_by_a_program(self):
        out = said(OWED + family("80%") + compare() + "Say the workings of the preferred service.\n")
        data = json.loads(out[0])
        self.assertEqual(data["choice"], "express service")
        self.assertEqual([option["expected"] for option in data["options"]], ["28", "31"])
        self.assertEqual(data["options"][1]["outcomes"][0]["chance"], "7/10")

    def test_private_amounts_stay_private(self):
        world = ('A shop has a private fee (money) and a note (money).\n'
                 'There is a shop called Main whose fee is $8 and whose note is $0.\n')
        body = world + forecast("x", "100% have neither.", spend="Main's fee") + (
            "Let cost be the cost today of x.\nAdapt cost to reality and let agreed be the result where:\n"
            "  agreed is at least $0.\nSet Main's note to agreed.\n")
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source("Use structured English.\n" + body)


if __name__ == "__main__":
    unittest.main()
