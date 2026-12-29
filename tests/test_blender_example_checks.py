import re
import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

ACCOUNT = "An account has a balance (money).\n"
WITHDRAW = ("To withdraw an amount (money) from an account:\n"
            "    This verb works only when the amount is more than $0.\n"
            "    Subtract the amount from the account's balance.\n")
MINE = "Let mine be a new account whose balance is $30.\n"
BANK = ACCOUNT + WITHDRAW + MINE
HALF = ("To work out the half (number) of a base (number):\n"
        "    This value works only when the base is more than 0.\n"
        "    The answer is the base / 2.\n")
OPEN = ("It is undecided whether:\n    An account may go overdrawn.\n"
        "Until decided:\n    Set referred to yes.\n")
TICKET = ("A ticket is a single-use record with:\n    a code (text).\n"
          "To redeem a ticket (consuming ticket):\n    Say the ticket's code.\n")


def example(prefix, body, heading='Example "x":'):
    return prefix + heading + "\n" + "".join(f"    {line}\n" for line in body.rstrip("\n").split("\n"))


class SameChecks(unittest.TestCase):
    def refused(self, source, said):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(said, caught.exception.message)
        return caught.exception.message

    def run_one(self, source):
        report = compile_source(source).test_report()
        self.assertEqual(report.refused, [])
        return report.runs[0]

    def passes(self, source):
        report = compile_source(source).test_report()
        self.assertFalse(report.failed, [(run.problem, run.outcomes) for run in report.runs])
        return report

    def both(self, prefix, body, said):
        at_top = self.refused(prefix + body, said)
        inside = self.refused(example(prefix, body), said)
        self.assertEqual(*(re.sub(r" (on|from) line \d+|\(from line \d+\)| Here .*", "", text) for text in (inside, at_top)))

    def test_a_verbs_condition(self):
        self.both(BANK, "Withdraw -$5 from mine.\n", "works only when the amount is more than $0")
        self.both(BANK, "Try:\n    Withdraw -$5 from mine.\nIf that fails:\n    Say \"no\".\n", "works only when")
        self.both(BANK, "Let n be mine's balance.\nWithdraw n from mine.\nSubtract $40 from mine's balance.\n"
                        "Let m be mine's balance.\nWithdraw m from mine.\n", "works only when")

    def test_a_values_condition(self):
        self.both(HALF, "Say the half of -4.\n", "works only when the base is more than 0")

    def test_a_guarded_call_runs(self):
        self.passes(example(BANK, "Let n be $5.\nIf n is more than $0:\n    Withdraw n from mine.\n"
                                  "Expect mine's balance to be $25.\n"))

    def test_the_cases_of_an_example(self):
        prefix = ACCOUNT + WITHDRAW + "Let amounts be a list of $1 and -$2.\n"
        body = "Let spare be a new account whose balance is $30.\n"
        heading = 'Example "x" for each amount in the amounts:'
        self.refused(example(prefix, body + "Withdraw the amount from spare.\n", heading), "works only when")
        report = self.passes(example(prefix, body + "If the amount is more than $0:\n    Withdraw the amount from spare.\n"
                                                    "Expect spare's balance to be at least $29.\n", heading))
        self.assertEqual(len(report.runs), 2)

    def test_generated_cases(self):
        body = "For 20 generated cases with a dollars (money):\n    Withdraw the dollars from mine.\n" \
               "    For example, mine's balance is mine's balance.\n"
        self.both(BANK, body, "works only when the amount is more than $0")
        guarded = body.replace("    Withdraw the", "    If the dollars is more than $0:\n        Withdraw the")
        compile_source(BANK + guarded)

    def test_a_single_use_value(self):
        made = 'Let t be a ticket whose code is "A".\n'
        self.both(TICKET, made + "Redeem t.\nRedeem t.\n", "used after consumption")
        self.refused(example(TICKET + made + "Redeem t.\n", "Redeem t.\n"), "used after consumption")
        self.both(TICKET, made, "must be consumed")
        once = example(TICKET, made + "Redeem t.\n")
        self.passes(once + example("", made + "Redeem t.\n", 'Example "y":'))

    def test_an_open_question_takes_the_until_steps(self):
        source = ACCOUNT + "Let referred be no.\n" + OPEN
        self.passes(example(source, 'If an account may go overdrawn:\n    Set referred to no.\n'
                                    "Expect referred to be yes.\n"))
        self.passes(example(source, "For each n in the numbers:\n    If an account may go overdrawn:\n"
                                    "        Set referred to no.\nExpect referred to be yes.\n").replace(
            "Let referred be no.\n", "Let referred be no.\nLet numbers be a list of 1 and 2.\n"))

    def test_a_question_cannot_wait_inside_suppose(self):
        self.both(ACCOUNT + "Let referred be no.\n" + OPEN,
                  "Suppose:\n    If an account may go overdrawn:\n        Set referred to no.\n", "nothing is real")

    def test_private_data_and_who_may(self):
        patient = 'A patient has a private diagnosis (text).\nLet p be a new patient whose diagnosis is "flu".\n'
        self.both(patient, 'Write p\'s diagnosis to the file "d.txt".\n', "private data")
        clerks = ("A clerk has a badge (text).\nTo withdraw from an account:\n"
                  "    Subtract $1 from the account's balance.\nOnly a clerk may withdraw.\n")
        self.both(ACCOUNT + clerks + MINE, "Withdraw from mine.\n", "authority")

    def test_rules_and_effects(self):
        run = self.run_one(example(ACCOUNT + "An account's balance is never less than $0.\n" + MINE,
                                   "Subtract $40 from mine's balance.\n"))
        self.assertIn("would break a rule", run.problem.message)
        order = "An order has a total (money).\nAn order's total may never increase.\n" \
                "Let o be a new order whose total is $5.\n"
        self.assertIn("never increase", self.run_one(example(order, "Add $1 to o's total.\n")).problem.message)
        spend = "To buy:\n    This verb spends $3.\n"
        self.both(spend, "Within an allowance of $5:\n    Buy.\n    Buy.\n", "exceeds this allowance")
        self.both("", "Let n be 1.\nIn every case, n is more than 3.\n", "every case")

    def test_conditions_inside_checks_figures_headings_and_replies(self):
        said = "works only when the base is more than 0"
        for body in ("Expect the half of -4 to be -2.\n", "For example, the half of -4 is -2.\n",
                     "Report the half of -4.\n"):
            self.refused(example(HALF, body), said)
        ask = HALF + ('To count, giving (number):\n    Ask the model "How many?" and let the count (number) be the '
                      "reply.\n    The answer is the count.\n")
        self.refused(example(ask, 'The model replies:\n    "{the half of -4}".\nCount and let n be the result.\n'), said)
        halves = ("To work out the halves (list of numbers) of a base (number):\n"
                  "    This value works only when the base is more than 0.\n"
                  "    Let found be an empty list of numbers.\n    Add the base / 2 to found.\n"
                  "    The answer is found.\n")
        self.refused(example(halves, 'Say "{the n}".\n', 'Example "x" for each n in the halves of -4:'), said)

    def test_scripted_replies_are_read_as_replies(self):
        source = ('A mood is one of calm or angry.\nTo read a note (text), giving (text):\n'
                  '    Judge "How does the writer feel?" about the note and let the verdict (mood) be the verdict.\n'
                  '    The answer is "{the verdict}".\n')
        run = self.run_one(example(source, 'The judge replies:\n    80% furious.\nRead "hi" and let result be the '
                                           "result.\n"))
        self.assertIn("could not be used", run.problem.message)


if __name__ == "__main__":
    unittest.main()
