import unittest

from englishscript import EnglishError, _cases, compile_source
from englishscript.compiler import prove_source

SHOP = """A size is one of small, medium or extra large.
The prices give a cost (money) for a size (size):
  small gives $2.
  medium gives $3.
  extra large gives $4.
A customer has a size (size).
Let the till be $0.
To sell to a customer (customer):
  This verb changes only the till.
  Add the cost of the prices for the customer's size to the till.
To serve, giving (text):
  Ask "Which size?" and let the order (size) be the reply.
  Let guest be a new customer whose size is the order.
  Sell to guest.
  Depending on the order:
    For small or medium:
      The answer is "a {the order} one for {the till}".
    For extra large:
      The answer is "the big one for {the till}".
"""


def example(body, replies):
    lines = "".join(f'    "{reply}".\n' for reply in replies)
    return SHOP + f'Example "x":\n  The person replies:\n{lines}' + "".join(f"  {line}\n" for line in body)


class AskForAChoice(unittest.TestCase):
    def failures(self, source):
        report = compile_source(source).test_report()
        self.assertEqual(report.refused, [])
        return [outcome.fact for run in report.runs for outcome in run.outcomes if not outcome.held]

    def test_the_reply_is_read_as_the_choice_in_any_case(self):
        body = ["Serve and let got be the result.", 'Expect got to be "the big one for $4".']
        self.assertEqual(self.failures(example(body, ["Extra  Large."])), [])

    def test_any_other_reply_is_asked_again_with_the_choices(self):
        source = example(["Serve and let got be the result.", 'Expect got to be "a medium one for $3".'],
                         ["huge", "medium"])
        self.assertEqual(self.failures(source), [])
        said = []
        replies = iter(["huge", " SMALL "])
        program = compile_source(SHOP + "Serve and let got be the result.\nSay got.\n")
        program.run(ask=lambda prompt: next(replies), out=said.append)
        self.assertEqual(said, ["Please answer with small, medium or extra large.", "a small one for $2"])

    def test_every_choice_must_still_be_handled(self):
        source = SHOP.replace("    For extra large:\n      The answer is \"the big one for {the till}\".\n", "")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("reaches an answer", str(caught.exception))

    def test_choices_that_carry_values_cannot_be_typed_in(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('A parcel is one of:\n  waiting.\n  sent with a day (number).\n'
                           'Ask "State?" and let the state (parcel) be the reply.\n')
        self.assertIn("carry values", str(caught.exception))

    def test_a_case_found_by_proving_keeps_the_choice_that_was_typed(self):
        source = ('A size is one of small or large.\n'
                  'To serve, giving (number):\n  By the end, the answer is at most 1.\n'
                  '  Ask "Which size?" and let the order (size) be the reply.\n'
                  '  Depending on the order:\n    For small:\n      The answer is 1.\n'
                  '    For large:\n      The answer is 2.\n'
                  'Serve and let got be the result.\n')
        results, _, compiler = prove_source(source)
        (case,) = _cases.collect(source, results, compiler)["cases"]
        self.assertEqual(case["status"], "reproduced", case["reason"])


if __name__ == "__main__":
    unittest.main()
