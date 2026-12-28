import datetime
import time
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, prove_source

ROOT = Path(__file__).resolve().parent.parent

KINDS = """An order has a permanent sent day (date) and a permanent remedy (text) and a permanent entry day (date) and a mood (text).
A purchase has a permanent source (order) and a permanent day (date) and a permanent value (money) and a permanent entry day (date).
A contact has a permanent source (order) and a permanent day (date) and a permanent entry day (date).
"""


def day(text):
    return f'the date "{text}"'


def later(days, start="2025-01-01"):
    return (datetime.date.fromisoformat(start) + datetime.timedelta(days=days)).isoformat()


def order(name, sent="2025-01-01", remedy="express", entered=None):
    return (f'There is an order called {name} whose sent day is {day(sent)} and whose remedy is "{remedy}" and whose '
            f'entry day is {day(entered or sent)} and whose mood is "calm".\n')


def purchase(name, source, on, value="$50", entered=None):
    return (f"There is a purchase called {name} whose source is {source} and whose day is {day(on)} and whose value is "
            f"{value} and whose entry day is {day(entered or on)}.\n")


def contact(name, source, on, entered=None):
    return (f"There is a contact called {name} whose source is {source} and whose day is {day(on)} and whose entry day "
            f"is {day(entered or on)}.\n")


def estimate(name, days=90, records="purchases", average="", known="2025-06-01", covered=None, minimum=30,
             cases='order whose remedy is "express"'):
    lines = [f"Let {name} be an estimate, as known on {day(known)}:",
             f"  Follow each {cases} for {days} days from its sent day, entered on its entry day.",
             f"  Look for {records} whose source is the order, dated by their day and entered on their entry day.",
             f"  The records are complete through {day(covered or known)}.",
             f"  Require at least {minimum} cases."]
    if average:
        lines.insert(3, f"  {average}")
    return "\n".join(lines) + "\n"


def told(name):
    return (f'Say "{{{name}\'s matched}} of {{{name}\'s cases}}, waiting {{{name}\'s waiting}}: '
            f'{{{name}\'s chance or else 0%}} [{{{name}\'s reason}}]".\n')


def money(name):
    return f'Say "{{{name}\'s amount}} mean {{{name}\'s mean or else $0}}".\n'


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error.message
    raise AssertionError("the program was accepted")


def forty(count=40, buyers=32, contacted=8):
    world = [KINDS]
    for number in range(count):
        world.append(order(f"O{number}"))
        if number < buyers:
            world.append(purchase(f"P{number}", f"O{number}", "2025-01-20"))
        if number < contacted:
            world.append(contact(f"C{number}", f"O{number}", "2025-01-03"))
    return "".join(world)


class Rates(unittest.TestCase):
    def test_chances_of_a_purchase_and_of_a_contact(self):
        source = (forty() + contact("Again", "O0", "2025-01-04") +
                  estimate("the return rate") + estimate("the contact rate", 7, "contacts") +
                  told("the return rate") + told("the contact rate"))
        self.assertEqual(said(source), ["32 of 40, waiting 0: 80% []", "8 of 40, waiting 0: 20% []"])

    def test_the_mean_of_those_with_one_is_kept_apart_from_the_mean_of_all(self):
        source = (forty() +
                  estimate("the returning value", average="Average the value of those purchases for each order that has one.") +
                  estimate("the value", average="Average the value of those purchases for each order.") +
                  money("the returning value") + money("the value"))
        self.assertEqual(said(source), ["$1,600 mean $50", "$1,600 mean $40"])

    def test_a_young_order_waits_only_for_the_longer_window(self):
        source = (forty() + order("Young", "2025-05-22") + estimate("the return rate") +
                  estimate("the contact rate", 7, "contacts") + told("the return rate") + told("the contact rate"))
        self.assertEqual(said(source), ["32 of 40, waiting 1: 80% []",
                                        "8 of 41, waiting 0: 19" + said_tail(8, 41)])

    def test_both_ends_of_each_window(self):
        for days in (7, 90):
            with self.subTest(days=days):
                world = KINDS
                for number, offset in enumerate((0, 1, days, days + 1)):
                    world += order(f"O{number}") + purchase(f"P{number}", f"O{number}", later(offset))
                source = world + estimate("the rate", days, minimum=1) + told("the rate")
                self.assertEqual(said(source), ["2 of 4, waiting 0: 50% []"])

    def test_a_window_is_complete_on_its_last_day_and_not_before(self):
        for covered, expected in (("2025-04-01", "1 of 1, waiting 0: 100% []"),
                                  ("2025-03-31",
                                   "0 of 0, waiting 1: 0% [too few cases have finished (0, and 1 are needed)]")):
            with self.subTest(covered=covered):
                source = (KINDS + order("Alone") + purchase("P", "Alone", "2025-01-05") +
                          estimate("the rate", covered=covered, minimum=1) + told("the rate"))
                self.assertEqual(said(source), [expected])

    def test_too_few_cases_give_no_estimate(self):
        source = (forty(29, 20, 0) + estimate("the return rate") +
                  "If the return rate's chance is nothing:\n  Say the return rate's reason.\n")
        self.assertEqual(said(source), ["too few cases have finished (29, and 30 are needed)"])

    def test_too_few_with_one_give_no_mean_of_them(self):
        source = (forty(40, 29, 0) +
                  estimate("the returning value", average="Average the value of those purchases for each order that has one.") +
                  "If the returning value's mean is nothing:\n  Say the returning value's reason.\n")
        self.assertEqual(said(source), ["too few cases have one (29, and 30 are needed)"])

    def test_the_example_reports_both_remedies_without_messages_or_names(self):
        path = ROOT / "examples" / "service_desk" / "late_delivery_remedies.english"
        told_lines = said(path.read_text(encoding="utf-8"))
        self.assertEqual(told_lines[1:5], ["  2 of 3 bought again, 0 still inside 90 days.",
                                           "  1 of 3 got in touch, 0 still inside 7 days.",
                                           "  Those who bought again spent $50 on average.", "Standard:"])
        self.assertEqual(told_lines[-1], "  No mean purchase yet: too few cases have one (1, and 2 are needed).")
        self.assertNotRegex("\n".join(told_lines), "Alder|Birch|Holly|Late again")


class Replay(unittest.TestCase):
    def test_what_is_entered_later_changes_only_a_later_review(self):
        world = forty() + order("Late", "2025-01-01", entered="2025-07-01")
        world += purchase("Fix", "O39", "2025-02-01", "$10", entered="2025-07-01")
        average = "Average the value of those purchases for each order."
        source = (world + estimate("the first review", average=average) +
                  estimate("the later review", average=average, known="2025-08-01") +
                  told("the first review") + money("the first review") +
                  told("the later review") + money("the later review") +
                  f'Say the number of purchases whose entry day is more than {day("2025-06-01")}.\n')
        self.assertEqual(said(source), ["32 of 40, waiting 0: 80% []", "$1,600 mean $40",
                                        "33 of 41, waiting 0: 80" + said_tail(33, 41), "$1,610 mean $39.27", "1"])

    def test_a_property_that_can_change_is_refused(self):
        world = KINDS.replace("a permanent day (date) and a permanent value", "a day (date) and a permanent value")
        self.assertIn("a purchase's day can change", refusal(world + estimate("the rate", minimum=1)).lower())

    def test_cases_are_chosen_only_by_what_was_fixed_when_they_began(self):
        for cases, why in (('order whose mood is "calm"', "not fixed when a case begins"),
                           ('order whose remedy is "express" and whose mood is "calm"', "not fixed when a case begins"),
                           ("order whose remedy is in the repeaters", "learned later")):
            with self.subTest(cases=cases):
                before = KINDS + ('Let the repeaters be a list of "express".\n' if "repeaters" in cases else "")
                self.assertIn(why, refusal(before + estimate("the rate", cases=cases, minimum=1)))

    def test_cases_are_not_chosen_by_an_adjective(self):
        source = (KINDS + "An order is calm when its mood is \"calm\".\n" +
                  estimate("the rate", cases="calm order", minimum=1))
        self.assertIn("fixed when each one began", refusal(source))

    def test_a_sentence_left_out_is_asked_for(self):
        lines = estimate("the rate").splitlines()
        for number in range(1, len(lines)):
            with self.subTest(line=lines[number]):
                source = KINDS + "\n".join(lines[:number] + lines[number + 1:]) + "\n"
                self.assertIn("leaves something out", refusal(source))


class Care(unittest.TestCase):
    def test_private_cases_stay_private(self):
        world = forty().replace("a permanent remedy (text)", "a private permanent remedy (text)")
        source = world + estimate("the rate") + told("the rate")
        self.assertIn("private", refusal(source).lower())

    def test_private_values_stay_private(self):
        world = forty().replace("a permanent value (money)", "a private permanent value (money)")
        source = (world + estimate("the value", average="Average the value of those purchases for each order.") +
                  money("the value"))
        self.assertIn("private", refusal(source).lower())

    def test_the_refusal_names_the_private_property(self):
        for declared, named in (("a permanent remedy (text)", "order's private remedy"),
                                ("a permanent source (order)", "purchase's private source")):
            with self.subTest(named=named):
                world = forty().replace(declared, declared.replace("a permanent", "a private permanent"))
                said = refusal(world + estimate("the rate") + told("the rate"))
                self.assertIn("An estimate can't use private data", said)
                self.assertIn(named, said)

    def test_an_estimate_is_no_proof_of_its_own_rate(self):
        source = (forty() + estimate("the return rate") +
                  "In every case, the return rate's chance or else 0% is at least 50%.\n")
        results, _, _ = prove_source(source)
        self.assertNotIn("holds", [result.status for result in results])

    def test_two_estimates_in_a_verb_and_an_assumption_for_a_missing_one(self):
        inner = estimate("the rate") + "Say the rate's chance or else 25%.\n"
        source = (forty(3, 1, 0) + "To review a day (date):\n" +
                  "".join(f"  {line}\n" for line in inner.splitlines()) +
                  f"Review {day('2025-06-01')}.\nReview {day('2025-06-01')}.\n")
        self.assertEqual(said(source), ["25%", "25%"])


def compared(average="", known="2025-08-01"):
    return estimate("the later review", average=average, known=known).replace(
        "  Require", "  List what arrived since the first review as the arrivals.\n  Require")


class Later(unittest.TestCase):
    AVERAGE = "Average the value of those purchases for each order."
    TOLD = ('Say the later review\'s changes.\nFor each purchase in the arrivals:\n'
            '  Say "arrived {the purchase\'s value}".\n')

    def reviews(self, between="", world=""):
        return said(forty() + world + estimate("the first review", average=self.AVERAGE) + between +
                    compared(self.AVERAGE) + self.TOLD)

    def test_it_lists_what_arrived_and_says_the_earlier_figures_still_hold(self):
        world = (order("Late", entered="2025-07-01") +
                 purchase("Fix", "O39", "2025-02-01", "$10", entered="2025-07-01"))
        self.assertEqual(self.reviews(world=world),
                         ["new records: 1, more cases counted: 1; the earlier review still comes out the same",
                          "arrived $10"])

    def test_what_arrived_is_named_the_general_way_too(self):
        for named, name in (("let the arrivals be the list", "arrivals"), ("let haul be the result", "haul"),
                            ("let the newly arrived records be the list", "newly arrived records"),
                            ("let theory be the list", "theory"), ("let review be the list", "review")):
            with self.subTest(named=named):
                source = (forty() + order("Late", entered="2025-07-01") +
                          estimate("the first review", average=self.AVERAGE) +
                          compared(self.AVERAGE).replace("as the arrivals.", f"and {named}.") +
                          f"Say the later review's changes.\nSay the number of items in the {name}.\n")
                self.assertEqual(said(source),
                                 ["new records: 0, more cases counted: 1; the earlier review still comes out the same",
                                  "0"])

    def test_a_record_backdated_after_the_earlier_review_is_noticed(self):
        told_lines = self.reviews(purchase("Old", "O35", "2025-01-09", entered="2025-05-01"))
        self.assertIn("would not come out the same now (33 of 40, not 32 of 40)", told_lines[0])

    def test_a_record_removed_after_the_earlier_review_is_noticed(self):
        told_lines = self.reviews("Remove P0.\n")
        self.assertIn("would not come out the same now (31 of 40, not 32 of 40)", told_lines[0])

    def test_it_counts_cases_entered_after_they_began_and_says_what_it_assumes(self):
        source = (forty() + order("Slow", entered="2025-01-05") + estimate("the rate") +
                  'Say the rate\'s late.\nSay the rate\'s assumption.\nSay "[{the rate\'s changes}]".\n')
        told_lines = said(source)
        self.assertEqual(told_lines[0], "1")
        self.assertIn("records and entry days are as written", told_lines[1])
        self.assertEqual(told_lines[2], "[]")

    def test_the_earlier_review_must_count_the_same_thing(self):
        world = forty() + estimate("the first review", days=7)
        self.assertIn("counts something else", refusal(world + compared()))
        self.assertIn("isn't an estimate made above", refusal(forty() + compared()))


class Scale(unittest.TestCase):
    def test_records_are_looked_up_for_each_case_however_the_filters_are_ordered(self):
        program = """Let the first day be the date "2025-01-01".
Let the count be 0.
While the count is less than 1000:
  Let fresh be a new order whose sent day is the first day and whose remedy is "express" and whose entry day is the first day and whose mood is "calm".
  Let the made be 0.
  While the made is less than 5:
    Let bought be a new purchase whose source is fresh and whose day is 3 days after the first day and whose value is $10 and whose entry day is 3 days after the first day.
    Add 1 to the made.
  Add 1 to the count.
Say "built".
"""
        review = estimate("the rate").replace("purchases whose source", "purchases whose value is more than $0 and whose source")
        source = KINDS + program + review + told("the rate")
        seen = []
        compile_source(source).run(out=lambda text: seen.append((time.monotonic(), text)))
        self.assertEqual(seen[-1][1], "1,000 of 1,000, waiting 0: 100% []")
        self.assertLess(seen[-1][0] - seen[0][0], 6)


def said_tail(matched, cases):
    from fractions import Fraction

    out = []
    compile_source(f'Say "{{({matched} / {cases}) * 100%}}".').run(out=out.append)
    return out[0].removeprefix(str(int(Fraction(matched, cases) * 100))) + " []"


class InALoopTests(unittest.TestCase):
    def test_a_value_carried_from_round_to_round_with_an_estimate(self):
        source = (KINDS + order("First") + purchase("Lamp", "First", "2025-01-20", "$7") + "Let last be $0.\nRepeat 2 times:\n"
                  + "".join("  " + line + "\n" for line in estimate(
                      "habit", average="Average the value of those purchases for each order.", minimum=1).splitlines())
                  + "  Set last to last + (the habit's mean or else $0).\nSay last.\n")
        self.assertEqual(said(source), ["$14"])


if __name__ == "__main__":
    unittest.main()
