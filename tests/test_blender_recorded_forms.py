"""What "may never depend on" follows: a form that has nothing to do with the rule is accepted, and one that reaches it is refused."""

import unittest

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


if __name__ == "__main__":
    unittest.main()
