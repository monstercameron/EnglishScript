import asyncio
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript.describe import build_certificate

KIND = '''EnglishScript 1.41.
An order has a code (text).
There is an order called Lunch whose code is "ORD-42".
A customer response is text where:
  the number of words in it must be at most 20.
  it must not contain "refund".
  it should be respectful (at least 85%).
  it should address the customer's concern (at least 80%).
'''
COMPOSE = KIND + '''Compose a customer response about Lunch where it must contain Lunch's code and let message be the reply.
Say message.
'''
GOOD = "Your order ORD-42 is on its way."


def compose(source, replies, judge=lambda *_: 0.95):
    said, asked = [], []
    left = iter(replies)

    def model(question, state, shape, complaint):
        asked.append((question, state, complaint))
        return next(left)

    compile_source(source).run(said.append, model=model, judge=judge)
    return said, asked


def problem(source, *args, **kwargs):
    try:
        compose(source, *args, **kwargs)
    except EnglishError as error:
        return error
    raise AssertionError("the program ran")


class ComposeTests(unittest.TestCase):
    def test_a_reply_that_breaks_a_must_rule_is_asked_for_again(self):
        said, asked = compose(COMPOSE, ["We refund it.", "Hello there.", GOOD])
        self.assertEqual(said, [GOOD])
        self.assertIn('must not contain "refund"', asked[1][2])
        self.assertIn("it must contain Lunch's code", asked[2][2])

    def test_the_model_is_told_the_rules_and_the_subject(self):
        _, asked = compose(COMPOSE, [GOOD])
        self.assertIn("at most 20", asked[0][0])
        self.assertIn("address the customer's concern", asked[0][0])
        self.assertIn("ORD-42", str(asked[0][1]))

    def test_a_reply_below_a_goal_is_asked_for_again(self):
        scores = iter([0.5, 0.9, 0.9])
        said, asked = compose(COMPOSE, [GOOD, GOOD + " Thanks!"], judge=lambda *_: next(scores))
        self.assertEqual(said, [GOOD + " Thanks!"])
        self.assertIn("respectful", asked[1][2])

    def test_a_goal_that_is_never_met_is_a_problem_the_program_can_handle(self):
        handled = KIND + '''Try:
  Compose a customer response about Lunch and let message be the reply.
  Say message.
If that fails:
  Say "A person will write to you.".
'''
        replies = [GOOD, GOOD + " Thanks!", GOOD + " Bye!"]
        said, asked = compose(handled, replies, judge=lambda *_: 0.2)
        self.assertEqual(said, ["A person will write to you."])
        self.assertEqual(len(asked), 3)
        self.assertIn("below its required", problem(COMPOSE, replies, judge=lambda *_: 0.2).message)

    def test_goals_need_a_judge_before_the_model_is_asked(self):
        self.assertIn("A judge is required", problem(COMPOSE, [], judge=None).message)

    def test_models_and_judges_can_be_waited_for(self):
        replies, said = iter(["We refund it.", GOOD, GOOD + " Thanks!"]), []
        scores = iter([0.1, 0.9, 0.9])

        async def model(*_):
            return next(replies)

        async def judge(*_):
            return next(scores)

        asyncio.run(compile_source(COMPOSE).run_async(said.append, model=model, judge=judge))
        self.assertEqual(said, [GOOD + " Thanks!"])

    def test_several_rules_can_stand_after_where(self):
        source = COMPOSE.replace("Lunch's code and let", "Lunch's code and the number of words in it must be at most 3 and let")
        self.assertEqual(compose(source, [GOOD, "ORD-42 is coming."])[0], ["ORD-42 is coming."])

    def test_a_program_can_have_its_own_verb_compose(self):
        source = '''EnglishScript 1.41.
To compose a song (text):
  Say song.
Compose "La la".
'''
        self.assertEqual(compose(source, [])[0], ["La la"])

    def test_only_a_text_with_rules_can_be_composed(self):
        error = problem(KIND + "Compose an order and let message be the reply.\n", [])
        self.assertIn("rules of its own", error.message)


class MustRuleTests(unittest.TestCase):
    def test_plain_text_is_checked_without_a_judge(self):
        written = KIND + 'Let message (customer response) be "{}".\nSay message.\n'
        self.assertEqual(compose(written.format("Hello."), [], judge=None)[0], ["Hello."])
        self.assertIn("does not fit", problem(written.format("We refund it."), [], judge=None).message)

    def test_a_rule_can_be_any_exact_condition(self):
        source = '''EnglishScript 1.41.
A headline is text where:
  it must start with "News" and it must not end with "!".
  the length of it must be between 5 and 30.
Let title (headline) be "{}".
Say title.
'''
        self.assertEqual(compose(source.format("News of the day"), [])[0], ["News of the day"])
        for wrong in ("Old news", "News today!", "News", "News " * 10):
            self.assertIn("does not fit", problem(source.format(wrong), []).message, wrong)

    def test_a_rule_that_depends_on_the_program_belongs_on_compose(self):
        error = problem(KIND.replace('"refund"', "Lunch's code"), [])
        self.assertIn("cannot use a value of the program", error.message)
        self.assertIn("Compose a customer response", error.hint)

    def test_a_rule_needs_a_condition(self):
        self.assertIn("comes a condition", problem(KIND.replace('contain "refund"', "annoy anyone"), []).message)


class ProofTests(unittest.TestCase):
    def statuses(self, claims, body, giving=", giving (customer response)", role="an order"):
        lines = "".join(f"  By the end, {claim}.\n" for claim in claims)
        source = KIND + f"To handle {role}{giving}:\n{lines}{body}"
        return [result.status for result in prove_source(source)[0]]

    def test_the_prover_knows_every_must_rule_and_no_goal(self):
        body = '''  Compose a customer response about the order where it must contain the order's code and let message be the reply.
  The answer is message.
'''
        self.assertEqual(self.statuses(
            ["the number of words in the answer is at most 25", 'the answer does not contain "refunded"',
             "the answer contains the order's code", 'the answer contains "respect"'], body),
            ["holds", "holds", "holds", "unknown"])

    def test_text_facts_follow_from_each_other(self):
        source = '''EnglishScript 1.41.
To file a note (text), giving (text):
  This verb works only when the note {}.
  By the end, the answer {}.
  The answer is the note.
'''
        for given, claimed, status in (
                ('starts with "Re: bill"', 'starts with "Re"', "holds"),
                ('starts with "Re: bill"', 'contains "bill"', "holds"),
                ('starts with "Re"', 'does not start with "Fw"', "holds"),
                ('does not contain "x"', 'does not end with "xy"', "holds"),
                ('contains "bill"', 'contains "bills"', "unknown"),
                ('contains "bill"', 'starts with "bill"', "unknown"),
                ('does not start with "bill"', 'does not contain "bill"', "unknown")):
            with self.subTest(given=given, claimed=claimed):
                results = prove_source(source.format(given, claimed))[0]
                self.assertEqual([result.status for result in results], [status])

    def test_a_certificate_keeps_rules_apart_from_goals(self):
        certificate = build_certificate(COMPOSE)
        self.assertIn('customer response: must not contain "refund"', [item["claim"] for item in certificate.unconditional])
        self.assertIn("customer response: should be respectful (at least 85%)",
                      [item["claim"] for item in certificate.empirical])
        self.assertFalse(any("respectful" in item["claim"] for item in certificate.unconditional))

    def test_composing_can_fail(self):
        body = '''  This verb never fails.
  Compose a customer response about the order and let message be the reply.
  Say message.
'''
        self.assertEqual(self.statuses([], body, giving=""), ["fails"])


if __name__ == "__main__":
    unittest.main()
