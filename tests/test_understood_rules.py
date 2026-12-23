import json
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript.describe import build_certificate

MESSAGE = "The parcel is late, 70% urgent, ORD-1234: net $10 plus tax $2 makes $12."
RULES = '''An order code looks like "ORD-" and 4 digits.
A complaint is a record with:
  a customer issue (text).
  an urgency (percent).
  a net (money).
  a tax (money).
  a total (money).
  an affected order (order code, if any).
It is understood from a message (text), grounded in its passages, where:
  its urgency must be between 0% and 100%.
  its total must be its net + its tax.
  its customer issue must contain "late".
  its affected order, if any, must match the order code pattern.
  it should faithfully represent the message (at least 85%).
'''
SOURCE = RULES + f'''Let the message be "{MESSAGE}".
Understand the message as a complaint and let found be the result.
'''
ABSENT = {"value": None, "passage": None, "start": None}


def cell(value):
    return {"value": value, "passage": value, "start": MESSAGE.find(value) + 1}


def reply(**changes):
    fields = {"customer issue": cell("parcel is late"), "urgency": cell("70%"), "net": cell("$10"),
              "tax": cell("$2"), "total": cell("$12"), "affected order": cell("ORD-1234")}
    fields.update({name.replace("_", " "): value for name, value in changes.items()})
    return json.dumps(fields)


def run(source, *replies):
    output, questions, waiting = [], [], iter(replies)

    def model(question, *rest):
        questions.append(question)
        return next(waiting)

    compile_source(source).run(output.append, model=model, judge=lambda *asked: 0.9)
    return output, questions


class UnderstoodRuleTests(unittest.TestCase):
    def test_required_values_need_no_check_and_are_marked_as_inferred(self):
        source = SOURCE + '''Say found's urgency's value.
Let the order be found's affected order's value.
If the order is not nothing:
  Say the order.
If the order was inferred:
  Say "inferred".
'''
        self.assertEqual(run(source, reply())[0], ["70%", "ORD-1234", "inferred"])

    def test_a_broken_rule_is_explained_to_the_model_and_tried_again(self):
        output, questions = run(SOURCE + "Say found's total's value.\n", reply(total=cell("$10")), reply())
        self.assertEqual(output, ["$12"])
        self.assertIn('The understood "total" must be "net" + "tax".', questions[1])

    def test_a_missing_required_value_is_asked_for_again(self):
        _, questions = run(SOURCE, reply(urgency=ABSENT), reply())
        self.assertIn('The understood "urgency" is required.', questions[1])

    def test_an_optional_value_may_be_missing(self):
        self.assertEqual(len(run(SOURCE, reply(affected_order=ABSENT))[1]), 1)

    def test_three_broken_replies_raise_a_problem_that_can_be_handled(self):
        with self.assertRaises(EnglishError) as caught:
            run(SOURCE, *[reply(total=cell("$10"))] * 3)
        self.assertEqual(caught.exception.problem, "must rule")
        self.assertTrue(caught.exception.recoverable)

    def test_the_prover_knows_the_must_rules(self):
        claims = {
            "found's urgency's value is at most 100%": "holds",
            "found's urgency's value is at most 50%": "fails",
            "found's total's value is found's net's value + found's tax's value": "holds",
            "found's tax's value is at least $0": "fails",
            "found was inferred": "holds",
        }
        for claim, status in claims.items():
            with self.subTest(claim=claim):
                self.assertEqual([r.status for r in prove_source(SOURCE + f"In every case, {claim}.\n")[0]], [status])

    def test_what_may_be_missing_stays_unproved(self):
        claim = "In every case, found's affected order's value is nothing.\n"
        self.assertNotEqual(prove_source(SOURCE + claim)[0][-1].status, "holds")

    def test_the_certificate_lists_the_model_and_the_quality_goal(self):
        listed = {(item["category"], item["line"]) for item in build_certificate(SOURCE).empirical}
        self.assertLessEqual({("judge", 14), ("model", 16)}, listed)

    def test_rules_that_cannot_be_checked_exactly_are_refused(self):
        for rule, message in (
            ("its colour must be 3.", "not a field"),
            ("its net must be less than its urgency.", "can't compare"),
            ("its net must sparkle.", 'After "must" comes a condition'),
            ("its affected order must match the order code pattern.", "if any, must"),
        ):
            with self.subTest(rule=rule), self.assertRaises(EnglishError) as caught:
                compile_source(RULES.replace("its total must be its net + its tax.", rule))
            self.assertIn(message, caught.exception.message)
            self.assertEqual(caught.exception.line.number, 11)

    def test_it_needs_a_record_before_it(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source("It is understood from a message (text), grounded in its passages, where:\n"
                           "  it should be polite (at least 80%).\n")
        self.assertIn("follows the description of a record", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
