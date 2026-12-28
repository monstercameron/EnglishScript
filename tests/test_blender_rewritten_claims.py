import unittest

from englishscript import EnglishError, compile_source


CUSTOMER = '''A customer has a nickname (text), a score (number) and a bonus (number).
There is a customer called Ann whose nickname is "Al" and whose score is 5 and whose bonus is 0.
'''
CLAIM = "Changing only the customer's nickname may never change the answer."
PRICE = CUSTOMER + '''To price a customer, giving (number):
  This verb may be rewritten.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
{}  By the end, the answer is at least 0.
  The answer is 10.

A revision called friendly price for price:
  If the customer's nickname is "Al":
    The answer is 1.
  The answer is 10.
'''
QUOTE = '''To quote a customer, giving (number):
  {}
  Price the customer and let found be the result.
  The answer is found.
'''
INSTALL = "Install friendly price.\n"
USE = "Price Ann and let first be the result.\nSay first.\n"
KEPT = CUSTOMER + '''Keep each customer's bonus as {}{}.
To price a customer, giving (number):
  {}
  The answer is the customer's bonus.
'''
NOSY = '''A revision called nosy bonus for bonus rule:
  Keep each customer's bonus as the length of its nickname.
'''


def run(source):
    said = []
    compile_source(source).run(said.append)
    return said


class RewrittenClaims(unittest.TestCase):
    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertEqual(caught.exception.stage, "compile")
        for word in words:
            self.assertIn(word, caught.exception.message)

    def test_a_revision_that_breaks_the_claim_is_refused(self):
        self.refused(PRICE.format(f"  {CLAIM}\n") + INSTALL + USE, "Changing only the customer's nickname changes the answer")

    def test_a_revision_of_a_verb_the_claim_goes_through_is_refused(self):
        self.refused(PRICE.format("") + QUOTE.format(CLAIM) + INSTALL + "Quote Ann and let first be the result.\nSay first.\n",
                     "Changing only the customer's nickname changes the answer")

    def test_a_revision_nobody_installs_changes_nothing(self):
        self.assertEqual(run(PRICE.format(f"  {CLAIM}\n") + USE), ["10"])
        self.assertEqual(run(PRICE.format("") + QUOTE.format(CLAIM) + USE), ["10"])

    def test_a_revised_keep_rule_that_breaks_the_claim_is_refused(self):
        self.refused(KEPT.format("2 times its score", ", called bonus rule (rewritable)", CLAIM) + NOSY
                     + "Install nosy bonus.\nSet Ann's score to 6.\n" + USE,
                     "Changing only the customer's nickname changes the answer")

    def test_a_keep_rule_that_reads_what_is_changed_is_refused(self):
        for name in ("", ", called bonus rule (rewritable)"):
            self.refused(KEPT.format("the length of its nickname", name, CLAIM) + USE,
                         "Changing only the customer's nickname changes the answer")
            self.assertEqual(run(KEPT.format("2 times its score", name, CLAIM) + USE), ["10"])

    def test_the_other_claims_about_a_revised_verb_are_refused(self):
        for claim in ("The answer may never depend on the customer's nickname.",
                      "The answer depends only on the customer's score."):
            self.refused(PRICE.format(f"  {claim}\n") + INSTALL + USE, "I can't tell whether")
            self.refused(PRICE.format("") + QUOTE.format(claim) + INSTALL + USE, "I can't tell whether")
        self.refused(PRICE.format("") + INSTALL + USE + "In every case, first is 10.\n", "This doesn't hold in every case")
        self.refused(PRICE.format("") + QUOTE.format("By the end, the answer is 10.") + INSTALL + USE, "I can't tell whether")
        self.refused(PRICE.format("") + "To need a figure (number):\n  This verb works only when the figure is 10.\n  Say the figure.\n"
                     + INSTALL + USE + "Need first.\n", "Need works only when the figure is 10")


REVIEW = '''A review has a stars (number) and a note (text).
There is a review called First whose stars is 6 and whose note is "n".
A review's stars may never depend on the review's note.
'''


class ProvedPromises(unittest.TestCase):
    refused = RewrittenClaims.refused

    def test_a_proved_promise_is_not_something_unrecorded(self):
        self.assertEqual(run(REVIEW + "Set First's stars to 3.\nIn every case, First's stars is at most 5.\n"
                             "Set First's stars to 4.\nSay First's stars.\n"), ["4"])

    def test_the_rule_is_still_kept_after_a_promise(self):
        self.refused(REVIEW + "In every case, First's stars is 6.\nSet First's stars to the length of First's note.\n",
                     "The review's stars depends on the review's note")


STALL = '''A stall has some votes (number), a frontage (number) and a till (money){}.
{}There is a stall called Ann whose votes is 3, whose frontage is 2, whose till is $5{}.
A stall's till is never less than $0.
To take a fee (money) from a stall:
  Subtract the fee from the stall's till.
To work out the standing (number) of a stall:
  Changing only the stall's till may never change the answer.
  The answer is {}.
{}Say the standing of Ann.
'''
FAIR = "the stall's votes / the stall's frontage"
TRIED = '''Example "short":
  Set Ann's till to $1.
  Try:
    Take $2 from Ann.
  If that fails:
    Say "no".
'''


class WhatTheCallReaches(unittest.TestCase):
    refused = RewrittenClaims.refused

    def test_what_runs_outside_the_call_does_not_count(self):
        held = " and a job (verb taking (stall))", 'To greet a stall:\n  Say "Hi".\n', " and whose job is the verb greet"
        for kind in (("", "", ""), held):
            for outside in ("", TRIED, "Take $2 from Ann.\n"):
                self.assertEqual(run(STALL.format(*kind, FAIR, outside)), ["1.5"])

    def test_an_answer_that_reads_it_is_refused(self):
        self.refused(STALL.format("", "", "", "the stall's till / $1", TRIED), "Changing only the stall's till changes the answer")

    def test_what_the_call_sets_off_counts(self):
        price = f"To price a customer, giving (number):\n  {CLAIM}\n"
        length = "the length of the customer's nickname"
        note = f"Let held be 0.\nTo note a customer:\n  Set held to {length}.\n"
        settled = "Whenever everything has settled:\n  For each customer:\n"
        for before, body in (
                (note, "  Note the customer.\n  The answer is held.\n"),
                (note + "Note Ann.\n", "  Note the customer.\n  The answer is held.\n"),
                ("Set Ann's bonus to the length of Ann's nickname.\n",
                 f"  Set the customer's bonus to {length}.\n  The answer is the customer's bonus.\n"),
                (note + "Whenever a customer's score changes:\n  Note the customer.\n",
                 "  Add 1 to the customer's score.\n  The answer is held.\n"),
                (settled + f"    Set the customer's bonus to {length}.\n", "  The answer is the customer's bonus.\n"),
                ("A customer can be vip.\n" + settled + '    If the customer\'s nickname is "Al", now the customer is vip.\n',
                 "  If the customer is vip:\n    The answer is 1.\n  The answer is 2.\n")):
            with self.subTest(before=before, body=body):
                self.refused(CUSTOMER + before + price + body + USE, "Changing only the customer's nickname changes the answer")


if __name__ == "__main__":
    unittest.main()
