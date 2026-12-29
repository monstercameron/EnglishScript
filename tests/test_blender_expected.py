import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, _check_tests, compile_source

BANK = '''Let the balance be 100.

To withdraw an amount (number):
  If the amount is more than the balance, fail because "too much".
  Subtract the amount from the balance.
  Say "Took {the amount}.".

To pay an amount (number):
  This verb works only when the amount is at most the balance.
  Subtract the amount from the balance.
  Say "Paid {the amount}.".

To work out the half (number) of a figure (number):
  This value works only when the figure is more than 0.
  The answer is the figure / 2.

'''


def example(source, body, title="x"):
    return source + f'Example "{title}":\n' + "".join(f"  {line}\n" for line in body.splitlines())


class Checked(unittest.TestCase):
    def outcomes(self, source, **options):
        report = compile_source(source, **options).test_report()
        self.assertEqual(report.refused, [])
        self.assertEqual([run.problem for run in report.runs if run.problem], [])
        return [outcome for run in report.runs for outcome in run.outcomes]

    def holds(self, source, **options):
        outcomes = self.outcomes(source, **options)
        self.assertEqual([outcome.fact for outcome in outcomes if not outcome.held], [])
        self.assertTrue(outcomes)

    def assert_fault(self, source, *said):
        faults = [outcome.fact for outcome in self.outcomes(source) if not outcome.held]
        self.assertEqual(len(faults), 1)
        for text in said:
            self.assertIn(text, faults[0])

    def refused(self, source, *said):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        told = f"{caught.exception.message} {caught.exception.hint}"
        for text in said:
            self.assertIn(text, told)
        return told


class WhatIsSaid(Checked):
    def test_the_lines_said_so_far_in_order(self):
        self.holds(example(BANK, 'Expect what is said to be "".\nWithdraw 10.\nSay "".\nWithdraw 5.\n'
                           'Expect what is said to be "Took 10.{new line}{new line}Took 5.".\n'
                           'Expect what is said to contain "Took 5".\nExpect what is said not to contain "Took 6".\n'
                           'For example, what is said contains "10".'))

    def test_wrong_words_are_shown_one_by_one(self):
        self.assert_fault(example(BANK, 'Withdraw 10.\nWithdraw 5.\nExpect what is said to be "Took 10.".'),
                          'this was said: "Took 10.", then "Took 5.".')
        self.assert_fault(example(BANK, 'Expect what is said to contain "x".'), "nothing was said")

    def test_what_the_program_said_before_does_not_count(self):
        self.holds(example('Say "Welcome".\n' + BANK, 'Withdraw 1.\nExpect what is said to be "Took 1.".'))

    def test_every_case_starts_with_nothing_said(self):
        self.holds(BANK + 'Let the sums be a list of 1 and 2.\nExample "x" for each sum in the sums:\n'
                   '  Withdraw the sum.\n  Expect what is said to be "Took {the sum}.".\n')

    def test_reactions_and_blocks_count_where_they_happen(self):
        source = BANK + ('A door has a width (number).\nA door is narrow when its width is less than 50.\n'
                         'There is a door called Gate whose width is 60.\n'
                         'Whenever a door becomes narrow:\n  Say "Low.".\n')
        self.holds(example(source, 'Withdraw 60.\nSet Gate\'s width to 9.\nSay "Done.".\nIf the balance is 40:\n  Say "Forty.".\n'
                           'Expect what is said to be "Took 60.{new line}Low.{new line}Done.{new line}Forty.".'))

    def test_a_verb_of_a_chapter_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "greetings.english").write_text(
                'Chapter Greetings.\n\nTo greet a guest (text):\n  Say "Hello {the guest}.".\n')
            self.holds(example("Use the Greetings chapter.\n", 'Greet "Ada".\nExpect what is said to be "Hello Ada.".'),
                       folder=folder)

    def test_strands_count_in_the_order_they_speak(self):
        source = ('To chat:\n  Meanwhile:\n    Wait for 2 seconds.\n    Say "second".\n  Wait for 1 second.\n'
                  '  Say "first".\n  Wait for 2 seconds.\n  Say "third".\n')
        self.holds(example(source, 'Chat.\nExpect what is said to be "first{new line}second{new line}third".'))

    def test_it_stands_only_in_a_check_of_an_example(self):
        self.refused(example(BANK, 'Say what is said.'), "only for an", "Expect what is said to be")
        self.refused(BANK + 'For example, what is said is "".\n', "only for an")


class ExpectThatToFail(Checked):
    def test_a_failure_with_and_without_its_reason(self):
        self.holds(example(BANK, 'Withdraw 200.\nExpect that to fail.\nWithdraw 200.\n'
                           'Expect that to fail because "too much".\nExpect the balance to be 100.'))

    def test_what_the_sentence_changed_is_put_back(self):
        source = BANK + 'To spend twice:\n  Withdraw 60.\n  Withdraw 60.\n'
        self.holds(example(source, 'Spend twice.\nExpect that to fail.\nExpect the balance to be 100.\n'
                           'Expect what is said to be "Took 60.".'))

    def test_no_failure_and_another_reason_do_not_hold(self):
        self.assert_fault(example(BANK, 'Withdraw 10.\nExpect that to fail.'), "It did not fail.")
        self.assert_fault(example(BANK, 'Withdraw 200.\nExpect that to fail because "shut".'), "another reason", "too much")

    def test_the_outcome_is_told_on_the_line_of_the_expectation(self):
        found = self.outcomes(example(BANK, "Withdraw 200.\nExpect that to fail."))
        self.assertEqual([(one.line, one.sentence) for one in found], [(19, "Expect that to fail.")])

    def test_a_kind_of_failure(self):
        look = 'To look:\n  Let the words be the text of the file "missing.txt".\n  Say the words.\n'
        self.holds(example(look, "Look.\nExpect that to fail because of a missing file."))
        self.assert_fault(example(BANK, "Withdraw 200.\nExpect that to fail because of a missing file."), "too much")

    def test_inside_a_block_and_for_each_case(self):
        self.holds(example(BANK, "Let the sums be a list of 101 and 300.\nFor each sum in the sums:\n  Withdraw the sum.\n"
                           "  Expect that to fail."))
        self.holds(BANK + 'Let the sums be a list of 101 and 300.\nExample "x" for each sum in the sums:\n'
                   '  Withdraw the sum.\n  Expect that to fail.\n')

    def test_a_condition_that_is_plainly_false_counts(self):
        self.holds(example(BANK, "Pay 101.\nExpect that to fail.\nExpect the balance to be 100.\nPay 100.\n"
                           "Expect the balance to be 0."))
        self.holds(example(BANK, "Say the half of 0.\nExpect that to fail."))

    def test_a_condition_that_holds_lets_the_call_run(self):
        self.assert_fault(example(BANK, "Pay 100.\nExpect that to fail."), "It did not fail.")
        source = BANK + ('To lend an amount (number):\n  This verb works only when the amount is more than 0.\n'
                         '  Fail because "nobody lends".\n')
        self.holds(example(source, 'Lend 5.\nExpect that to fail because "nobody lends".'))

    def test_a_refusal_has_no_reason_of_its_own(self):
        self.assert_fault(example(BANK, 'Pay 101.\nExpect that to fail because "too much".'),
                          "This verb works only when the amount is at most the balance", "has no other reason")

    def test_a_condition_that_cannot_be_settled_is_still_refused(self):
        told = self.refused(BANK + 'Let the sums be a list of 1 and 300.\nExample "x" for each sum in the sums:\n'
                            "  Pay the sum.\n  Expect that to fail.\n", "works only when")
        self.assertNotIn("rule of the language", told)

    def test_the_same_call_without_the_expectation_is_refused(self):
        self.refused(example(BANK, "Pay 101.\nExpect that to fail.\nPay 101."), "Pay works only when")
        self.refused(example(BANK, "Try:\n  Pay 101.\nIf that fails:\n  Say 1."), "Pay works only when")

    def test_a_rule_of_the_language_is_still_broken(self):
        self.refused(example(BANK, 'Withdraw "ten".\nExpect that to fail.'), "a sentence that breaks a rule of the language")

    def test_what_it_may_follow(self):
        self.refused(example(BANK, "Expect that to fail."), "No sentence stands before")
        self.refused(example(BANK, "Let sum be the half of 4.\nExpect that to fail."), 'A "Let" only gives')
        self.refused(example(BANK, "If 1 is 1:\n  Withdraw 200.\nExpect that to fail."), "is a block")
        self.refused(example(BANK, "Expect 1 to be 1.\nExpect that to fail."), "itself a check")
        self.refused(example(BANK, "Withdraw 200.\nExpect that to fail.\nExpect that to fail."), "itself a check")
        self.refused(BANK + "Withdraw 200.\nExpect that to fail.\n", 'belongs in an "Example" block')
        self.refused(BANK + "To test:\n  Withdraw 200.\n  Expect that to fail.\n", 'belongs in an "Example" block')
        self.refused(example(BANK, "Withdraw 200.\nExpect that to fail because 4."), "is a text")

    def test_a_variable_called_that_is_still_read(self):
        self.holds(example('Let that be 4.\n', "Expect that to be 4."))
        self.refused(example(BANK, "Withdraw 200.\nExpect that to stop."), 'After "Expect that to" comes "fail".')
        self.refused(example(BANK, "Expect the balance."), 'needs "to"')

    def test_a_program_with_its_own_verb_expect_keeps_it(self):
        source = "To expect a guest (text):\n  Say the guest.\n" + BANK
        self.refused(example(source, "Withdraw 200.\nExpect that to fail."), "that")

    def test_a_check_the_program_ends_before_does_not_pass(self):
        source = "To halt:\n  End the program.\n"
        self.assert_fault(example(source, "Halt.\nExpect that to fail."), "came to this check")


class WithReplies(Checked):
    ASKS = ('To count loaves:\n  Ask "How many?" and let the loaves (number) be the reply.\n'
            '  If the loaves is more than 9, fail because "too many".\n  Say "{the loaves} loaves".\n')

    def test_a_person(self):
        self.holds(example(self.ASKS, 'The person replies:\n  "10".\n  "2".\nCount loaves.\n'
                           'Expect that to fail because "too many".\nCount loaves.\nExpect what is said to be "2 loaves".'))

    def test_the_model_and_the_judge(self):
        source = ('To welcome a guest (text):\n'
                  '  Ask the model "Greet {the guest}" and let the greeting (text) be the reply.\n  Say the greeting.\n'
                  'To weigh a letter (text):\n  Judge "Is it calm?" about the letter and let hope (percent) be the chance.\n'
                  '  If hope is less than 50%, fail because "angry".\n  Say "calm".\n')
        self.holds(example(source, 'The model replies:\n  "Hi".\n  A timeout.\nThe judge replies:\n  20%.\n'
                           'Welcome "Ada".\nWelcome "Ben".\nExpect that to fail because of a bad reply.\nWeigh "Grr".\n'
                           'Expect that to fail because "angry".\nExpect what is said to be "Hi".'))

    def test_an_undecided_question(self):
        source = ('It is undecided whether:\n  weekends count toward the deadline.\nUntil decided:\n'
                  '  Ask "Who decides?" and let the decider (text) be the reply.\n  Say "{the decider} decides.".\n'
                  'To check the weekend:\n  If weekends count toward the deadline:\n    Say "x".\n')
        self.holds(example(source, 'The person replies:\n  "Ines".\nCheck the weekend.\n'
                           'Expect what is said to be "Ines decides.".'))


class WithTheOtherTools(Checked):
    def test_check_tests_sees_a_changed_say_and_a_lost_failure(self):
        source = example(BANK, 'Withdraw 5.\nExpect what is said to be "Took 5.".\nWithdraw 101.\nExpect that to fail.')
        found = {(one["line"], one["kind"]): one["outcome"] for one in _check_tests.check(source)["trials"]}
        self.assertEqual(found[4, "omission"], "caught by an example")
        self.assertEqual(found[6, "omission"], "caught by an example")

    def test_structured_english(self):
        self.holds("Use structured English.\n\n" + example(BANK, 'Withdraw 200.\nExpect that to fail because "too much".\n'
                                                           'Withdraw 1.\nExpect what is said to be "Took 1.".'))


if __name__ == "__main__":
    unittest.main()
