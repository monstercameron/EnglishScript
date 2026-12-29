"""What "may never depend on" follows: a form that has nothing to do with the rule is accepted, and one that reaches it is refused."""

import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

SHOP = """EnglishScript 1.41.
A tray has an amount (number) and a cost (money).
There is a tray called Oak whose amount is 0 and whose cost is $0.
A box has a size (number) and a price (money).
There is a box called Crate whose size is 3 and whose price is $5.
A tray's amount may never depend on a box's size.
A tray's cost may never depend on a box's price.
"""
AMOUNT = "Set Oak's amount to 7.\n"
COST = "Set Oak's cost to $1.\n"


class RecordedForms(unittest.TestCase):
    def runs(self, source, answer=lambda *asked: "7"):
        said = []
        compile_source(SHOP + source + "Say Oak's amount.\n").run(out=said.append, model=answer, testing=True)
        return said

    def reaches(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SHOP + source)
        self.assertIn('"may never depend on"', caught.exception.message)
        self.assertNotIn("can't tell", caught.exception.message)


SHARE = "To work out the share (number) of a box:\n  The answer is {} the box's size.\n"
BIG = "A box is big when {} the box's size is less than 1.\n"
USES_OF_SHARE = {
    "said": "Say the share of Crate.\n",
    "named": "Let x be the share of Crate.\n",
    "a condition": 'If the share of Crate is more than 5:\n  Say "y".\n',
    "an order": 'For each box in order of share:\n  Say "y".\n',
    "an adjective": 'A box is odd when the share of the box is 1.\nIf Crate is odd:\n  Say "y".\n',
    "a property": "The part of a box is the share of the box.\nSay Crate's part.\n",
    "a verb": "To look at a box:\n  Say the share of the box.\nLook at Crate.\n",
    "a value": "To work out the twice (number) of a box:\n  The answer is the share of the box * 2.\n"
               "Say the twice of Crate.\n",
}
USES_OF_BIG = {
    "a condition": 'If Crate is big:\n  Say "y".\n',
    "a count": "Let found be the number of big boxes.\n",
    "a loop": 'For each big box:\n  Say "y".\n',
    "an adjective": 'A box is odd when the box is not big.\nIf Crate is odd:\n  Say "y".\n',
    "a verb": 'To look at a box:\n  If the box is big:\n    Say "y".\nLook at Crate.\n',
}


class FailuresInDefinitions(RecordedForms):
    """What decides whether a sentence fails decides whether the next one is reached."""

    def test_a_worked_out_value(self):
        for name, use in USES_OF_SHARE.items():
            with self.subTest(name):
                self.reaches(SHARE.format("1 /") + use + AMOUNT)
                self.assertEqual(self.runs(SHARE.format("1 +") + use + AMOUNT)[-1], "7")

    def test_a_value_that_fails_before_its_answer(self):
        early = "To work out the share (number) of a box:\n  Let part be 1 / the box's size.\n  The answer is 1.\n"
        self.reaches(early + "Say the share of Crate.\n" + AMOUNT)

    def test_an_adjective(self):
        for name, use in USES_OF_BIG.items():
            with self.subTest(name):
                self.reaches(BIG.format("1 /") + use + AMOUNT)
                self.assertEqual(self.runs(BIG.format("") + use + AMOUNT)[-1], "7")

    def test_a_property_and_a_relation(self):
        part = "The part of a box is 1 {} the box's size.\nSay Crate's part.\n"
        fits = 'A box (first) fits a box (second) when 1 {} the first\'s size is 1.\nIf Crate fits Crate:\n  Say "y".\n'
        for definition in (part, fits):
            self.reaches(definition.format("/") + AMOUNT)
            self.assertEqual(self.runs(definition.format("+") + AMOUNT)[-1], "7")

    def test_which_thing_is_asked_about(self):
        vats = ("A vat has a mass (number).\nThere is a vat called One whose mass is 1.\n"
                "There is a vat called Two whose mass is 0.\nA vat is big when 1 / the vat's mass is less than 1.\n")
        chosen = "Let y be One.\nIf Crate's size is 3:\n  Set y to Two.\n"
        self.reaches(vats + chosen + 'If y is big:\n  Say "y".\n' + AMOUNT)
        self.assertEqual(self.runs(vats + 'If One is big:\n  Say "y".\n' + AMOUNT)[-1], "7")

    def test_a_value_that_is_kept(self):
        bell = ("A bell has a tone (number).\nA bell can be rung.\n"
                "There is a bell called Chime whose tone is 0.\n")
        for keep in ("Keep each bell's tone as 1 {} Crate's size.\n", "Keep Chime's tone as 1 {} Crate's size.\n",
                     "Keep each bell rung when 1 {} Crate's size is 1.\n"):
            with self.subTest(keep):
                self.reaches(bell + keep.format("/") + AMOUNT)
                self.reaches(bell + keep.format("/") + "To go:\n  Set Oak's amount to 7.\nGo.\n")
                self.assertEqual(self.runs(bell + keep.format("+") + AMOUNT)[-1], "7")

    def test_a_definition_nobody_uses_or_whose_failure_is_handled(self):
        definitions = SHARE.format("1 /") + BIG.format("1 /")
        self.assertEqual(self.runs(definitions + AMOUNT)[-1], "7")
        handled = 'Try:\n  If Crate is big:\n    Say "y".\nIf that fails:\n  Say "n".\n'
        self.assertEqual(self.runs(definitions + handled + AMOUNT)[-1], "7")


PLANS = """Imagine staying over 30 days:
  Spend $0 today.
  Within 30 days, a return contributes PRICE.
  Consider these outcomes:
    100% have a return.
  Call the forecast the first plan.
Imagine going over 30 days:
  Spend $1 today.
  Within 30 days, a return contributes $6.
  Consider these outcomes:
    100% have a return.
  Call the forecast the second plan.
"""
COMPARED = """Compare the first plan and the second plan over 30 days:
  Prefer the greatest expected contribution.
  When tied, prefer the lower cost today.
  Call the recommendation the advice.
Adapt the advice to reality using (the choice of the advice or else "x") and let pick be the result.
If pick is "first plan":
  Set Oak's cost to $1.
"""
ADAPTED = ("Adapt the first plan's expected contribution to reality using (the smaller of the first plan's expected "
           "contribution and $100) and let back be the result.\n")


class Forecasts(RecordedForms):
    reading = PLANS.replace("PRICE", "Crate's price")
    settled = PLANS.replace("PRICE", "$2")

    def test_a_forecast(self):
        self.assertEqual(self.runs(self.reading + ADAPTED + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(self.settled + ADAPTED + "Set Oak's cost to back.\n" + AMOUNT)[-1], "7")
        self.reaches(self.reading + ADAPTED + "Set Oak's cost to back.\n")

    def test_a_forecast_that_fails_first(self):
        self.reaches(self.reading + COST)

    def test_a_comparison(self):
        self.assertEqual(self.runs(self.settled + COMPARED + AMOUNT)[-1], "7")
        self.reaches(self.reading + COMPARED)

    def test_a_chance(self):
        self.reaches(self.settled.replace("100% have", "(Crate's size * 1%) have", 1) + AMOUNT)


CUP = "A cup has a level (number).\nThere is a cup called Tin whose level is 0.\n"
HAND = "To hand a job (verb taking nothing):\n  Perform the job.\n"
REST = "To rest:\n  Say \"z\".\n"


def load(*steps):
    return CUP + "To load:\n" + "".join(f"  {step}\n" for step in steps)


SETS_LEVEL = load("Set Tin's level to Crate's size.")
SETS_AMOUNT = load("Set Oak's amount to Crate's size.")


class PerformedVerbs(RecordedForms):
    def test_a_verb_that_is_passed(self):
        self.assertEqual(self.runs(SETS_LEVEL + HAND + "Hand the verb load.\n" + AMOUNT)[-1], "7")
        self.reaches(SETS_AMOUNT + HAND + "Hand the verb load.\n")
        self.reaches(SETS_LEVEL + HAND + "Hand the verb load.\nSet Oak's amount to Tin's level.\n")

    def test_a_verb_that_is_passed_on_or_kept(self):
        passed_on = HAND + "To pass a job (verb taking nothing):\n  Hand the job.\nPass the verb load.\n"
        listed = "Let jobs be a list of the verb load.\nFor each job in jobs:\n  Perform the job.\n"
        owned = ("A crew has a duty (verb taking nothing).\nThere is a crew called Ann whose duty is the verb load.\n"
                 "To go:\n  Perform Ann's duty.\nGo.\n")
        for use in (passed_on, listed, owned):
            with self.subTest(use):
                self.assertEqual(self.runs(SETS_LEVEL + use + AMOUNT)[-1], "7")
                self.reaches(SETS_AMOUNT + use)

    def test_a_verb_that_fails_or_ends_the_program(self):
        for steps in (("Say 1 / Crate's size.",), ("If Crate's size is 2:", "  End the program.")):
            self.reaches(load(*steps) + HAND + "Hand the verb load.\n" + AMOUNT)

    def test_why_it_is_performed_and_which_verb_it_is(self):
        sets = load(AMOUNT.strip()) + REST
        self.assertEqual(self.runs(sets + HAND + "Hand the verb load.\nHand the verb rest.\n")[-1], "7")
        self.reaches(sets + "To hand a job (verb taking nothing):\n  If Crate's size is 3:\n    Perform the job.\n"
                            "Hand the verb load.\n")
        self.reaches(sets + HAND + "If Crate's size is 3:\n  Hand the verb load.\nOtherwise:\n  Hand the verb rest.\n")
        self.reaches(sets + HAND + "Let j be the verb load.\nIf Crate's size is 3:\n  Set j to the verb rest.\nHand j.\n")

    def test_only_the_verbs_that_reach_it_count(self):
        both = (load(AMOUNT.strip()) + "To rest:\n  Set Tin's level to Crate's size.\n" + HAND
                + "To push a job (verb taking nothing):\n  Perform the job.\nHand the verb load.\nPush the verb rest.\n")
        self.assertEqual(self.runs(both)[-1], "7")

    def test_what_it_is_given_and_answers(self):
        gives = ("To put a sum (number):\n  Set Oak's amount to the sum.\n"
                 "To give a job (verb taking (number)) from a sum (number):\n  Perform the job with the sum.\n"
                 "Give the verb put from {}.\n")
        self.assertEqual(self.runs(gives.format("7"))[-1], "7")
        self.reaches(gives.format("Crate's size"))
        asks = ("To fetch a sum (number), giving (number):\n  The answer is the sum + {}.\n"
                "To query a job (verb taking (number), giving (number)), giving (number):\n"
                "  Perform the job with 1 and let x be the result.\n  The answer is x.\n"
                "Query the verb fetch and let y be the result.\n")
        self.assertEqual(self.runs(asks.format("6") + "Set Oak's amount to y.\n")[-1], "7")
        self.assertEqual(self.runs(asks.format("Crate's size") + AMOUNT)[-1], "7")
        self.reaches(asks.format("Crate's size") + "Set Oak's amount to y.\n")

    def test_the_result_of_a_worked_out_value(self):
        rule = "To work out the gauge (number) for a sum (number):\n  The answer is {}.\n"
        kept = rule + "Let rule be the worked-out value gauge.\n"
        role = ("To work out the echo (number) for a rule (pure verb taking (number), giving (number)):\n"
                "  The answer is (the result of the rule with 7).\n")
        self.assertEqual(self.runs(kept.format("the sum") + "Set Oak's amount to (the result of rule with 7).\n")[-1], "7")
        self.assertEqual(self.runs(kept.format("Crate's size") + "Say (the result of rule with 7).\n" + AMOUNT)[-1], "7")
        self.reaches(kept.format("the sum") + "Set Oak's amount to (the result of rule with Crate's size).\n")
        self.reaches(kept.format("Crate's size") + "Set Oak's amount to (the result of rule with 7).\n")
        self.reaches(kept.format("1 / Crate's size") + "Say (the result of rule with 7).\n" + AMOUNT)
        through = role + rule + "Set Oak's amount to the echo for the worked-out value gauge.\n"
        self.assertEqual(self.runs(through.format("the sum"))[-1], "7")
        self.reaches(through.format("Crate's size"))

    def test_in_a_strand(self):
        together = HAND + "At the same time:\n  Hand the verb load.\n  Set Oak's amount to 7.\n"
        self.assertEqual(self.runs(load("Say Crate's size.") + together)[-1], "7")
        self.reaches(load("Say 1 / Crate's size.") + together)


def meanwhile(*steps):
    return "Meanwhile:\n" + "".join(f"  {step}\n" for step in steps)


FAILS = "Say 1 / Crate's size."
LATER = "Wait for 1 second."


class Meanwhile(RecordedForms):
    """Work that goes on by itself and the rest of the program: either stops when the other fails or ends it."""

    def setUp(self):
        self.go = CUP + "To go:\n  Meanwhile:\n    Wait for 1 second.\n    {}\n"

    def test_what_it_changes(self):
        level = "Set Tin's level to Crate's size."
        self.assertEqual(self.runs(CUP + meanwhile(LATER, level) + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(CUP + meanwhile(LATER, AMOUNT.strip()) + level + "\nWait for 2 seconds.\n")[-1], "7")
        self.reaches(meanwhile(LATER, "Set Oak's amount to Crate's size."))
        self.reaches(CUP + meanwhile(LATER, level) + "Wait for 2 seconds.\nSet Oak's amount to Tin's level.\n")

    def test_when_it_stops_the_program(self):
        self.reaches(meanwhile(LATER, FAILS) + "Wait for 2 seconds.\n" + AMOUNT)
        self.reaches(meanwhile(LATER, "If Crate's size is 2:", "  End the program.") + "Wait for 2 seconds.\n" + AMOUNT)
        self.reaches(meanwhile(LATER, FAILS) + meanwhile(LATER, AMOUNT.strip()))
        self.assertIn("7", self.runs(meanwhile(LATER, FAILS) + AMOUNT))

    def test_when_the_program_stops_it(self):
        sets = meanwhile(LATER, AMOUNT.strip())
        self.reaches(sets + FAILS + "\n")
        self.reaches(sets + "If Crate's size is 2:\n  End the program.\n")
        self.reaches(sets + "Wait until Crate's size is 3.\nFail because \"x\".\n")
        self.assertEqual(self.runs(sets + "Wait until Crate's size is 3.\nWait for 2 seconds.\n")[-1], "7")

    def test_why_it_starts_and_what_stops_it_from_inside(self):
        self.reaches("If Crate's size is 3:\n  Meanwhile:\n    Set Oak's amount to 7.\n")
        self.reaches(meanwhile("Wait until Crate's size is 3.", AMOUNT.strip()))
        self.reaches(meanwhile(FAILS, AMOUNT.strip()))
        self.assertEqual(self.runs(meanwhile(AMOUNT.strip(), FAILS) + LATER + "\n")[-1], "7")
        self.reaches("Repeat 2 times:\n" + "".join(
            f"  {line}\n" for line in meanwhile(AMOUNT.strip(), LATER, FAILS).splitlines()))

    def test_one_that_a_verb_starts(self):
        fails, tried = self.go.format(FAILS), "Try:\n  Go.\nIf that fails:\n  Say 2.\n"
        for call in ("Go.\n", tried):
            self.reaches(fails + call + "Wait for 3 seconds.\n" + AMOUNT)
        self.assertIn("7", self.runs(fails + "Go.\n" + AMOUNT))
        self.reaches(self.go.format(AMOUNT.strip()) + tried.replace("Go.\n", f"Go.\n  {FAILS}\n"))
        self.assertEqual(self.runs(self.go.format(AMOUNT.strip()) + tried.replace("Go.", FAILS)
                                   + "Go.\nWait for 2 seconds.\n")[-1], "7")


CUP = "A cup has a level (number).\nThere is a cup called Tin whose level is 4.\n"
IF_SIZE = "If Crate's size is 3:\n  "


def attempt(*lines):
    return "Try:\n" + "".join(f"  {line}\n" for line in lines) + "If that fails:\n  Say 0.\n"


class WhatCanFail(RecordedForms):
    """A sentence that can fail because of the size decides whether the next one is reached."""

    FAIL = {
        "square root": "Say the square root of {}.",
        "character code": "Say the character for {}.",
        "power": "Say 2 raised to the power of {}.",
        "part of a list": "Let some be items 2 to {} of nums.",
        "first ones": "Let some be the first {} of nums.",
        "times": "Repeat {} times:\n  Say 1.",
        "divisible": "If 6 is divisible by {}:\n  Say 1.",
        "nearest": "Say 3.14 rounded to the nearest {}.",
        "remove an item": "Remove item {} from nums.",
        "set an item": "Set item {} of nums to 4.",
        "a file": 'Let z be the lines of the file "{{{}}}.txt".',
        "a model": 'Ask the model "is {{{}}} big" and let r (number) be the reply.',
    }
    START = CUP + "Let nums be a list of 1, 2, 3, 4, 5.\n"

    def test_a_sentence_that_can_fail(self):
        for name, sentence in self.FAIL.items():
            with self.subTest(name):
                self.reaches(self.START + sentence.format("Crate's size") + "\n" + AMOUNT)
                self.reaches(self.START + attempt(AMOUNT.strip(), *sentence.format("Crate's size").split("\n")))

    def test_the_same_sentence_about_something_else(self):
        for name, sentence in self.FAIL.items():
            if name != "a file":
                with self.subTest(name):
                    self.assertEqual(self.runs(self.START + sentence.format("Tin's level") + "\n" + AMOUNT)[-1], "7")

    def test_a_number_that_is_written_cannot_fail(self):
        for sentence in ("Say Crate's size raised to the power of 2.", "Say Crate's size rounded to the nearest 0.5.",
                         "If Crate's size is divisible by 2:\n  Say 1.", "Say Crate's size / 2."):
            with self.subTest(sentence):
                self.assertEqual(self.runs(sentence + "\n" + AMOUNT)[-1], "7")

    def test_a_list_or_map_that_may_lack_something(self):
        self.reaches("Let l be a list of 1.\n" + IF_SIZE + "Add 1 to l.\nRemove the last item from l.\n" + AMOUNT)
        self.reaches("Let m be an empty map from number to number.\nSet the entry for Crate's size in m to 1.\n"
                     "Add 1 to the entry for 3 in m.\n" + AMOUNT)
        self.assertEqual(self.runs("Let l be a list of 1.\nRemove the last item from l.\n" + AMOUNT)[-1], "7")


class RemovedThings(RecordedForms):
    GONE = CUP + IF_SIZE + "Remove Tin.\n"

    def test_using_what_may_have_been_removed(self):
        for use in ("Say Tin's level.\n", "Set Tin's level to 5.\n", "Remove Tin.\n"):
            with self.subTest(use):
                self.reaches(self.GONE + use + AMOUNT)
        self.reaches(self.GONE + attempt(AMOUNT.strip(), "Say Tin's level."))
        self.reaches(CUP + "To drop a cup:\n  Remove the cup.\n" + IF_SIZE + "Drop Tin.\nSay Tin's level.\n" + AMOUNT)
        self.reaches(CUP + "To work out the fill (number) of a cup:\n  The answer is the cup's level + 1.\n"
                     + IF_SIZE + "Remove Tin.\nSay the fill of Tin.\n" + AMOUNT)
        self.reaches(CUP + "A lid has a home (cup).\nThere is a lid called Top whose home is Tin.\n" + IF_SIZE
                     + "Remove Tin and everything inside it.\nSay Top's home's level.\n" + AMOUNT)

    def test_what_is_still_there(self):
        for use in ("", "For each cup:\n  Say the cup's level.\n", "Say the number of cups whose level is 3.\n"):
            with self.subTest(use):
                self.assertIn("7", self.runs(self.GONE + use + AMOUNT))
        self.assertIn("7", self.runs(CUP + "Say Tin's level.\n" + AMOUNT + IF_SIZE + "Remove Tin.\n"))
        self.assertIn("7", self.runs(CUP + "If Tin's level is 9:\n  Remove Tin.\nSay Tin's level.\n" + AMOUNT))


class WhatIsSaid(RecordedForms):
    def test_an_example_that_expects_words(self):
        self.runs('Example "a":\n  Say Crate\'s size.\n  Expect what is said to be "3".\n  ' + AMOUNT)


POLICY = ("Policy for whether big ok from a {}:\n  Refuse when the {}'s {} is less than 1 because \"no\".\n"
          "  Normally, the answer is yes.\n")
MANAGERS = ("A manager has a rank (number).\nThere is a manager called Bob whose rank is 1.\nTo adjust:\n  Say 1.\n"
            "{} may adjust when {}.\nActing as Bob:\n  Adjust.\n")


class Refusals(RecordedForms):
    def test_a_policy(self):
        ask = "Let r be the big ok from {}.\n"
        self.reaches(POLICY.format("box", "box", "size") + ask.format("Crate") + AMOUNT)
        self.reaches(POLICY.format("box", "box", "size") + attempt(AMOUNT.strip(), ask.format("Crate").strip()))
        self.assertIn("7", self.runs(CUP + POLICY.format("cup", "cup", "level") + ask.format("Tin") + AMOUNT))
        answers = POLICY.format("box", "box", "size").replace(
            'Refuse when the box\'s size is less than 1 because "no".', "If the box's size is 3, the answer is no.")
        self.assertIn("7", self.runs(answers + ask.format("Crate") + AMOUNT))
        self.reaches(answers + ask.format("Crate") + "If r is yes:\n  " + AMOUNT)

    def test_who_may_do_it(self):
        for who in ("Only a manager", "A manager"):
            with self.subTest(who):
                self.reaches(MANAGERS.format(who, "Crate's size is 3") + AMOUNT)
                self.assertIn("7", self.runs(CUP + MANAGERS.format(who, "Tin's level is 4") + AMOUNT))
        chosen = MANAGERS.format("Only a manager", "the manager's rank is 1").replace(
            "Acting as Bob", "There is a manager called Ann whose rank is 2.\nLet who be Bob.\n" + IF_SIZE
            + "Set who to Ann.\nActing as who")
        self.reaches(chosen + AMOUNT)

    def test_what_a_verb_is_given(self):
        log = "To log a level (number):\n  This verb works only when the level is more than 0.\n  Say 1.\n"
        self.reaches(log + "Log Crate's size.\n" + AMOUNT)
        self.assertIn("7", self.runs(log + "Log 1.\n" + AMOUNT))


CHARGE = "To charge a fee (money):\n  This verb spends the fee.\n  Say 1.\n"


class Spending(RecordedForms):
    TILL = "An allowance called the till has a limit of $5.\nWithin an allowance of $4 from the till:\n  {}"
    LEFT = "If the till's remaining allowance is $4:\n  " + AMOUNT

    def test_what_is_spent_decides_whether_it_is_refused(self):
        for spends in ("Within an allowance of $5:\n  Charge ($2 * Crate's size).\n",
                       "Within an allowance of ($1 * Crate's size):\n  Charge $1.\n",
                       "Within an allowance of $5:\n  If Crate's size is 3:\n    Charge $4.\n  Charge $2.\n"):
            with self.subTest(spends):
                self.reaches(CHARGE + spends + AMOUNT)
        self.assertIn("7", self.runs(CHARGE + "Within an allowance of $5:\n  Charge $1.\nSay Crate's size.\n" + AMOUNT))

    def test_what_is_left(self):
        self.reaches(CHARGE + self.TILL.format("If Crate's size is 3:\n    Charge $1.\n") + self.LEFT)
        self.assertIn("7", self.runs(CHARGE + self.TILL.format("Charge $1.\n") + self.LEFT))


class Tries(RecordedForms):
    def test_only_what_can_fail_undoes_it(self):
        for line in ("Say Crate's size.", "Set Crate's size to 4."):
            for lines in ((line, AMOUNT.strip()), (AMOUNT.strip(), line)):
                with self.subTest(lines):
                    self.assertIn("7", self.runs(attempt(*lines)))
        self.assertIn("7", self.runs(attempt("Say Crate's size.") + AMOUNT))
        self.assertIn("7", self.runs(attempt(AMOUNT.strip(), "Try:", "  Say 1 / Crate's size.", "If that fails:", "  Say 3.")))

    def test_what_can_fail_still_counts(self):
        for lines in (("Say 1 / Crate's size.",), ("If Crate's size is 3:", '  Fail because "x".'),
                      ("Set Crate's size to 1 / Crate's size.",)):
            for either in ((*lines, AMOUNT.strip()), (AMOUNT.strip(), *lines)):
                with self.subTest(either):
                    self.reaches(attempt(*either))
        self.reaches("Try:\n  Say 1 / Crate's size.\nIf that fails:\n  " + AMOUNT)

    def test_what_a_set_replaces(self):
        self.assertIn("7", self.runs(CUP + "Set Crate's size to 10 / Tin's level.\n" + AMOUNT))
        self.reaches("Whenever a box's size changes:\n  " + AMOUNT + "Set Crate's size to 4.\n")


LOOK = """Look 1 step ahead, giving the act (text, if any) and the score (number, if any):
  Option "wait" does nothing.
  Option "go":
    Set {} to {}.
  Score by {}.
  Search at most 10 states.
"""
SCORE = "If the score is not nothing:\n  Set Oak's amount to the score.\n"


class LookAhead(RecordedForms):
    def test_one_about_something_else(self):
        plain = CUP + LOOK.format("Tin's level", "7", "Tin's level")
        self.assertEqual(self.runs(plain + SCORE)[-1], "7")
        self.assertEqual(self.runs(plain + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(CUP + LOOK.format("Crate's size", "5", "Tin's level") + AMOUNT)[-1], "7")

    def test_one_that_looks_at_the_size(self):
        self.reaches(CUP + LOOK.format("Tin's level", "Crate's size", "Tin's level") + SCORE)
        self.reaches(CUP + LOOK.format("Tin's level", "3", "Crate's size") + SCORE)
        self.reaches(CUP + LOOK.format("Tin's level", "100 / Crate's size", "Tin's level") + AMOUNT)


class Generators(RecordedForms):
    MAKE = "To produce, giving each (number):\n  {}\n"
    USE = "For each v in produce:\n  {}\n"

    def test_one_about_something_else(self):
        self.assertEqual(self.runs(self.MAKE.format("Give the next value 7.")
                                   + self.USE.format("Set Oak's amount to v."))[-1], "7")
        self.assertEqual(self.runs(self.MAKE.format("Give the next value Crate's size.")
                                   + self.USE.format("Say v.") + AMOUNT)[-1], "7")

    def test_one_that_reads_the_size(self):
        gives = "Give the next value {}."
        self.reaches(self.MAKE.format(gives.format("Crate's size")) + self.USE.format("Set Oak's amount to v."))
        self.reaches(self.MAKE.format("If Crate's size is 3:\n    " + gives.format(1)) + self.USE.format(AMOUNT.strip()))
        self.reaches(self.MAKE.format(gives.format("1 / Crate's size")) + self.USE.format("Say v.") + AMOUNT)
        self.reaches("To produce for a level (number), giving each (number):\n  Give the next value the level.\n"
                     "For each v in produce for Crate's size:\n  Set Oak's amount to v.\n")


class KnownValues(RecordedForms):
    KNOWN = 'Let f be known {} from "a report" for 1 day.\n'
    USE = "Set Oak's amount to the current value of f.\n"

    def test_one_about_something_else(self):
        self.assertEqual(self.runs(self.KNOWN.format(7) + self.USE)[-1], "7")
        self.assertEqual(self.runs(self.KNOWN.format(7) + "Set Crate's size to the current value of f.\n" + AMOUNT)[-1], "7")

    def test_one_that_reaches_the_size(self):
        wait = "Wait for Crate's size * 1 second.\n"
        for source in (self.KNOWN.format("Crate's size") + self.USE, self.KNOWN.format(7) + wait + self.USE,
                       wait + self.KNOWN.format(7) + self.USE):
            with self.subTest(source):
                self.reaches(source)


class Providers(RecordedForms):
    SCALE = ("A scale must know how to:\n  work out the weight (number) for a sum (number).\nBest is a scale:\n"
             "  To work out the weight (number) for a sum (number):\n    The answer is {}.\n")

    def test_one_about_something_else(self):
        self.assertEqual(self.runs(self.SCALE.format("the sum") + "Set Oak's amount to Best's weight for 7.\n")[-1], "7")
        self.assertEqual(self.runs(self.SCALE.format("Crate's size") + "Say Best's weight for 7.\n" + AMOUNT)[-1], "7")

    def test_one_that_reads_the_size(self):
        self.reaches(self.SCALE.format("Crate's size") + "Set Oak's amount to Best's weight for 7.\n")
        self.reaches(self.SCALE.format("the sum") + "Set Oak's amount to Best's weight for Crate's size.\n")
        self.reaches(self.SCALE.format("1 / Crate's size") + "Say Best's weight for 7.\n" + AMOUNT)


class ValuesGivenToValues(RecordedForms):
    """What fails in a worked-out value can fail because of what it is given."""

    ODD = 'To work out the odd (number) of a count (number):\n  If the count is 9:\n    Fail because "no".\n  The answer is 1.\n'
    TWIN = "To work out the twin (number) of a count (number):\n  The answer is the count.\n"

    def test_one_given_something_else(self):
        self.assertEqual(self.runs(self.ODD + "Say the odd of 4.\n" + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(self.TWIN + "Say the twin of Crate's size.\n" + AMOUNT)[-1], "7")

    def test_one_given_the_size(self):
        for use in ("Say the odd of Crate's size.\n", "Let x be the odd of Crate's size.\n",
                    "Let y be Crate's size.\nLet x be the odd of y.\n",
                    "To look at a box:\n  Say the odd of the box's size.\nLook at Crate.\n"):
            with self.subTest(use):
                self.reaches(self.ODD + use + AMOUNT)
        self.reaches(self.TWIN + "Set Oak's amount to the twin of (the twin of Crate's size).\n")

    def test_one_read_as_a_property(self):
        oddity = 'To work out the oddity (number) of a box:\n  If the box\'s {} is {}:\n    Fail because "no".\n  The answer is 1.\n'
        self.reaches(oddity.format("size", "9") + "Say Crate's oddity.\n" + AMOUNT)
        self.assertEqual(self.runs(oddity.format("price", "$9") + "Say Crate's oddity.\n" + AMOUNT)[-1], "7")


class ReadAnotherWay(RecordedForms):
    """Reading a value as another type, or finding where it stands, never fails."""

    SIZE = "Crate's size"
    FORMS = ("{} as text", "{} as money", 'the position of ({} as text) in "137"', "the position of {} in (a list of 1 and 3)")

    def test_one_that_is_not_in_the_way(self):
        for form in self.FORMS:
            with self.subTest(form):
                self.assertEqual(self.runs(f"Let e be {form.format(self.SIZE)}.\n" + AMOUNT)[-1], "7")

    def test_one_that_reaches_the_amount(self):
        for form in self.FORMS[2:]:
            with self.subTest(form):
                self.reaches(f"Set Oak's amount to {form.format(self.SIZE)} or else 0.\n")
        self.reaches("Set Oak's amount to the length of (Crate's size as text).\n")
        self.reaches("Let e be (1 / Crate's size) as text.\n" + AMOUNT)


class Authorizations(RecordedForms):
    """Whether a verb that only some may do goes through rests on who was authorized, and on what was spent since."""

    PAY = ("A helper is a kind of thing.\nThere is a helper called Bo.\nA keeper is a kind of thing.\n"
           "There is a keeper called Ines.\nTo pay a total (money):\n  This verb spends the total.\n  Say \"paid\".\n"
           "Only a keeper may pay.\n")
    ALLOW = "Acting as Ines:\n  Authorize Bo on behalf of Ines to pay{}.\n"
    REVOKE = "Revoke Bo's authorization from Ines to pay.\n"

    def paid(self, amount="$5"):
        return f"Acting as Bo:\n  Pay {amount}.\n"

    def test_one_about_something_else(self):
        for source in (self.ALLOW.format(" up to $5") + self.paid() + "Say Crate's size.\n", self.ALLOW.format("") + self.paid(),
                       self.ALLOW.format("") + "Acting as Ines:\n  " + self.REVOKE):
            with self.subTest(source):
                self.assertEqual(self.runs(self.PAY + source + AMOUNT)[-1], "7")

    def test_one_that_the_size_decides(self):
        allow = self.ALLOW.format("")
        for source in (self.ALLOW.format(" up to $5 * Crate's size") + self.paid(),
                       "If Crate's size is 3:\n  " + allow.replace("\n  ", "\n    ") + self.paid(),
                       allow + "Acting as Ines:\n  If Crate's size is 4:\n    " + self.REVOKE + self.paid(),
                       self.ALLOW.format(" up to $50") + "If Crate's size is 3:\n  Try:\n    Acting as Bo:\n      Pay $1.\n"
                       "  If that fails:\n    Say 0.\n" + self.paid()):
            with self.subTest(source):
                self.reaches(self.PAY + source + AMOUNT)


class LoopsThatAreStopped(RecordedForms):
    """A "While" is stopped after a million rounds, so what decides how long it goes on decides what comes after it."""

    LOOP = "Let i be 0.\nWhile i is {}:\n  {}\n"

    def test_one_that_the_size_does_not_keep_going(self):
        for source in (self.LOOP.format("less than 3", "Add 1 to i.\n  Say Crate's size.") + AMOUNT,
                       AMOUNT + self.LOOP.format("less than Crate's size", "Add 1 to i."),
                       "Let i be Crate's size.\nWhile i is at least 1:\n  Each time round, i gets smaller.\n"
                       "  Subtract 1 from i.\n" + AMOUNT):
            with self.subTest(source):
                self.runs(source)

    def test_one_that_the_size_keeps_going(self):
        for source in (self.LOOP.format("less than Crate's size", "Add 1 to i."),
                       self.LOOP.format("less than 3", "Add Crate's size to i."),
                       self.LOOP.format("at least 0", "Add 1 to i.\n  If i is Crate's size:\n    Stop repeating."),
                       "If Crate's size is 3:\n  " + self.LOOP.format("less than 3", "Add 1 to i.").strip().replace("\n", "\n  ")
                       + "\n"):
            with self.subTest(source):
                self.reaches(source + AMOUNT)


class Assumptions(RecordedForms):
    """A change to what a formal assumption reads stops the program where the assumption no longer holds."""

    RATE = "Let rate be 2.\n"
    HELD = RATE + "An assumption called ceiling is that rate is at least 1.\n"
    SET = "Set rate to Crate's size.\n"

    def test_a_change_that_cannot_break_one(self):
        for source in (self.RATE + self.SET, self.HELD + "Set rate to 4.\nSay Crate's size.\n",
                       self.HELD + "Let x be 1.\nSet x to Crate's size.\n"):
            with self.subTest(source):
                self.assertEqual(self.runs(source + AMOUNT)[-1], "7")

    def test_a_change_that_can(self):
        for source in (self.SET + AMOUNT, "Add Crate's size to rate.\n" + AMOUNT,
                       "If Crate's size is 3:\n  Set rate to 1.\n" + AMOUNT,
                       "To go:\n  " + self.SET + "Go.\n" + AMOUNT,
                       "To go:\n  " + self.SET + "  Set Oak's amount to 5.\nGo.\n",
                       "Try:\n  " + self.SET + "If that fails:\n  Set Oak's amount to 5.\n",
                       "Repeat 2 times:\n  Set Oak's amount to 5.\n  " + self.SET):
            with self.subTest(source):
                self.reaches(self.HELD + source)

    def test_a_new_thing_that_breaks_one_is_reported_where_it_is_made(self):
        few = "An assumption called few is that the number of trays is less than 3.\n"
        new = "Let {} be a new tray whose amount is 1 and whose cost is $1.\n"
        with self.assertRaises(EnglishError) as caught:
            self.runs(few + new.format("k") + new.format("j") + AMOUNT)
        self.assertEqual(caught.exception.line.text, new.format("j").strip())
        said = self.runs(few + "Try:\n  " + new.format("k") + "  " + new.format("j") + "If that fails:\n  Say the problem.\n"
                         "Say the number of trays.\n")
        self.assertEqual(said[:2], ['The formal assumption "few" no longer holds.', "1"])

    def test_one_that_does_not_hold_from_the_start(self):
        self.reaches(self.HELD.replace("be 2", "be Crate's size") + AMOUNT)


class Searches(RecordedForms):
    """A "Find" stops the program where it reaches its step limit or has no finite best value."""

    FIND = "Find n ∈ ℕ₀ where:\n  n ≤ 20.\n  n > {}.\n"

    def test_one_about_something_else(self):
        for low in ("4", "(the number of trays)"):
            with self.subTest(low):
                self.assertEqual(self.runs(self.FIND.format(low) + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(AMOUNT + self.FIND.format("Crate's size"))[-1], "7")

    def test_one_that_reads_the_size(self):
        find = self.FIND.format("Crate's size")
        self.reaches(find + AMOUNT)
        self.reaches("Try:\n  " + find.replace("\n  ", "\n    ") + "If that fails:\n  Set Oak's amount to 5.\n")


class FailingReactions(RecordedForms):
    """What a sentence sets off can fail, and then what comes after it is not reached."""

    BELL = "A bell can be rung.\nA bell has a tone (number).\nThere is a bell called Chime whose tone is 0.\n"
    HEARS = "Whenever a bell becomes rung:\n  Say 1 {} Crate's size.\n"
    RING = "Now Chime is rung.\n"

    def test_one_that_is_not_in_the_way(self):
        fails = self.BELL + self.HEARS.format("/")
        self.assertEqual(self.runs(self.BELL + self.HEARS.format("+") + self.RING + AMOUNT)[-1], "7")
        for source in (AMOUNT, AMOUNT + self.RING, "Set Crate's price to $4.\n" + AMOUNT):
            with self.subTest(source):
                self.assertEqual(self.runs(fails + source)[-1], "7")

    def test_one_that_is_set_off_first(self):
        fails = self.BELL + self.HEARS.format("/")
        for source in (self.RING + AMOUNT, "To go:\n  Now Chime is rung.\nGo.\n" + AMOUNT,
                       "Repeat 2 times:\n  Set Oak's amount to 5.\n  Now Chime is rung.\n",
                       "Try:\n  Set Oak's amount to 5.\n  Now Chime is rung.\nIf that fails:\n  Say 0.\n",
                       "To go:\n  Now Chime is rung.\nLet v be the verb go.\nPerform v.\n" + AMOUNT):
            with self.subTest(source):
                self.reaches(fails + source)
        self.reaches(self.BELL + "To go:\n  Now Chime is rung.\n  Set Oak's amount to 5.\n" + self.HEARS.format("/") + "Go.\n")

    def test_one_that_sets_off_another(self):
        self.reaches("A cup has a level (number).\nThere is a cup called Tin whose level is 0.\n" + self.BELL
                     + "Whenever a bell becomes rung:\n  Set Tin's level to 4.\n"
                     + "Whenever a cup's level changes:\n  Say 1 / Crate's size.\n" + self.RING + AMOUNT)


class FromOutside(RecordedForms):
    """A file and the sandbox library may hold what an earlier run put there, so what they give is never called
    independent. What this program writes, and what can fail because of what it hands over, is followed."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.note = f"{folder.name}/note.txt"
        Path(self.note).write_text("4")
        self.read = f'Let z be the text of the file "{self.note}".\n'
        self.write = 'Write "{}" to the file "' + self.note + '".\n'
        self.size = self.write.format("{Crate's size}")

    USE = "Set Oak's amount to (z as a number or else 0).\n"
    SANDBOX = "Use the sandbox library.\n"

    def untold(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SHOP + source)
        self.assertIn("I can't tell whether", caught.exception.message)

    def test_writing_something_else(self):
        self.assertEqual(self.runs(self.write.format("8") + AMOUNT)[-1], "7")
        self.assertEqual(self.runs(self.size + AMOUNT)[-1], "7")

    def test_a_write_that_does_not_go_through(self):
        once = "If Crate's size is 3:\n  "
        for source in (once + self.write.format("8") + AMOUNT, self.write.format("{1 / Crate's size}") + AMOUNT,
                       "To jot a box:\n  If the box's size is 3:\n    " + self.write.format("8") + "Jot Crate.\n" + AMOUNT,
                       "Try:\n  " + once.replace("  ", "    ") + self.write.format("8")
                       + "If that fails:\n  Set Oak's amount to 5.\n"):
            with self.subTest(source):
                self.reaches(source)
        self.assertEqual(self.runs("Try:\n  " + self.size + "If that fails:\n  Set Oak's amount to 5.\n" + AMOUNT)[-1], "7")
        self.assertEqual(self.runs("Try:\n  " + once.replace("  ", "    ") + self.write.format("8")
                                   + "If that fails:\n  Say 0.\n" + AMOUNT)[-1], "7")

    def test_what_a_file_holds(self):
        self.untold(self.read + self.USE)
        self.untold(self.write.format("8") + self.read + self.USE)
        self.untold(f'For each line in the lines of the file "{self.note}":\n  Set Oak\'s amount to 5.\n')

    def test_a_file_that_the_size_was_written_to(self):
        for source in (self.size + self.read, "If Crate's size is 3:\n  " + self.write.format("8") + self.read,
                       "To jot a box:\n  " + self.size.replace("Crate", "the box") + "Jot Crate.\n" + self.read,
                       f'To work out the held (text):\n  The answer is the text of the file "{self.note}".\n' + self.size
                       + "Let z be the held.\n"):
            with self.subTest(source):
                self.reaches(source + self.USE)

    def test_a_file_that_the_size_names(self):
        named = "{Crate's size}.txt"
        for source in (f'Let z be the text of the file "{named}".\n' + self.USE,
                       f'Let z be the text of the file "{named}".\n' + AMOUNT,
                       f'Write "8" to the file "{named}".\n' + AMOUNT,
                       f'For each line in the lines of the file "{named}":\n  Set Oak\'s amount to 5.\n'):
            with self.subTest(source):
                self.reaches(source)

    def test_a_reaction_that_watches_a_file(self):
        ready = ("A cup has a level (number).\nThere is a cup called Tin whose level is 0.\n"
                 f'A cup is ready when the text of the file "{self.note}" is "3".\n'
                 "Whenever a cup becomes ready:\n  Set Oak's amount to 5.\n")
        self.reaches(ready + self.size)
        self.reaches(ready + "To jot a box:\n  " + self.size.replace("Crate", "the box") + "Jot Crate.\n")

    def test_what_the_sandbox_gives(self):
        give = 'Let z be the run output of "Say {}.".\n'
        self.untold(self.SANDBOX + give.format(1) + self.USE)
        self.assertEqual(self.runs(self.SANDBOX + give.format(1) + AMOUNT)[-1], "7")
        self.reaches(self.SANDBOX + give.format("{Crate's size}") + self.USE)
        self.reaches(self.SANDBOX + "If Crate's size is 3:\n  Lend the shelf \"examples\".\n" + give.format(1) + self.USE)
        self.reaches(self.SANDBOX + self.size + give.format(1) + self.USE)

    def test_whether_the_sandbox_goes_through(self):
        tries = 'Try:\n  Let z be the trial terms of "a" from "{}".\nIf that fails:\n  Set Oak\'s amount to 5.\n'
        self.runs(self.SANDBOX + tries.format("b"))
        self.reaches(self.SANDBOX + tries.format("{Crate's size}"))


if __name__ == "__main__":
    unittest.main()
