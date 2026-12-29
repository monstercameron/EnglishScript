import unittest

from englishscript import EnglishError, compile_source

GREET = '''To greet:
  Ask "Who are you?" and let the guest (text) be the reply.
  Say "Hello {the guest}."
'''
COUNT = '''To count loaves, giving (text):
  Ask "How many loaves?" and let the loaves (number) be the reply.
  The answer is "{the loaves} loaves".
'''


def example(source, body, title="x"):
    return source + f'Example "{title}":\n' + "".join(f"  {line}\n" for line in body.splitlines())


def says(*replies):
    return "The person replies:\n" + "".join(f"  {reply}.\n" for reply in replies)


class PersonReplies(unittest.TestCase):
    def outcomes(self, source):
        report = compile_source(source).test_report()
        self.assertEqual(report.refused, [])
        return [outcome for run in report.runs for outcome in run.outcomes]

    def faults(self, source):
        return [outcome.fact for outcome in self.outcomes(source) if not outcome.held]

    def holds(self, source):
        outcomes = self.outcomes(source)
        self.assertEqual([outcome.fact for outcome in outcomes if not outcome.held], [])
        self.assertTrue(outcomes)

    def assert_fault(self, source, *said):
        faults = self.faults(source)
        self.assertTrue(faults)
        for text in said:
            self.assertIn(text, " ".join(faults))

    def test_a_reply_is_given_to_ask(self):
        self.holds(example(COUNT, says('"2"') + 'Count loaves and let slip be the result.\n'
                           'Expect slip to be "2 loaves".'))

    def test_a_reply_that_is_turned_down_takes_the_next_line(self):
        self.holds(example(COUNT, says('"a couple"', '"2"') + 'Count loaves and let slip be the result.\n'
                           'Expect slip to be "2 loaves".'))
        self.assert_fault(example(COUNT, says('"a couple"') + "Count loaves and let slip be the result."),
                          "asked 2 times, but this example lists 1 reply", '"a couple" was not what the question needs')

    def test_missing_unused_and_unlisted_replies_are_said(self):
        self.assert_fault(example(GREET, "Greet."), 'The person was asked "Who are you?"', '"The person replies:"')
        self.assert_fault(example(GREET, says('"Ada"', '"Ben"') + "Greet."), "Reply 2 of the person was never used.")
        self.assert_fault(example(GREET, says('"Ada"') + "Greet.\nGreet."), "asked 2 times, but this example lists 1")

    def test_checks_the_program_ended_before_do_not_pass(self):
        self.assert_fault(example(GREET, says("Nothing") + "Greet.\nExpect 1 to be 2."), "came to this check")
        stop = "To halt:\n  End the program.\n"
        self.assert_fault(example(stop, "Halt.\nIf 1 is 1:\n  Expect 1 to be 2."), "came to this check")

    def test_an_example_that_ends_with_the_program_passes(self):
        self.assertEqual(self.faults(example("To halt:\n  End the program.\n", "Expect 1 to be 1.\nHalt.")), [])

    def test_the_programs_own_question_is_not_answered_by_an_example(self):
        own = 'Ask "Which shop?" and let shop (text) be the reply.\n' + GREET
        self.assert_fault(example(own, says('"Ada"') + "Greet.\nExpect 1 to be 1."),
                          "own sentences ask a person", '"Which shop?"')

    def test_the_model_and_a_person_each_reply(self):
        source = ('To welcome, giving (text):\n  Ask "Who?" and let the guest (text) be the reply.\n'
                  '  Ask the model "Greet {the guest}" and let the greeting (text) be the reply.\n'
                  '  The answer is the greeting.\n')
        both = says('"Ada"') + 'The model replies:\n  "Hi Ada".\n'
        self.holds(example(source, both + 'Welcome and let said be the result.\nExpect said to be "Hi Ada".'))
        self.assert_fault(example(source, says('"Ada"') + "Welcome and let said be the result."),
                          "lists only what the person replies")

    def test_try_and_until_decided(self):
        source = ('It is undecided whether:\n  weekends count toward the deadline.\nUntil decided:\n'
                  '  Ask "Who decides?" and let the decider (text) be the reply.\n  Say "{the decider} decides."\n'
                  'To check the weekend:\n  If weekends count toward the deadline:\n    Say "x".\n'
                  'To read days:\n  Try:\n    Ask "How long?" and let the days (number) be the reply.\n'
                  '  If that fails:\n    Say "?".\n')
        self.holds(example(source, says('"Ines"') + "Check the weekend.\nExpect 1 to be 1."))
        self.holds(example(source, says('"3"') + "Read days.\nExpect 1 to be 1."))

    def test_each_case_has_its_own_reply(self):
        source = GREET.replace("To greet:", "To greet, giving (text):") + "  The answer is the guest.\n"
        source += 'Let the names be a list of "Ada" and "Ben".\n'
        source += ('Example "x" for each wanted in the names:\n  The person replies:\n    the wanted.\n'
                   "  Greet and let got be the result.\n  Expect got to be the wanted.\n")
        self.holds(source)

    def test_two_things_done_at_once_may_not_both_ask(self):
        source = GREET + ("To chat:\n  Meanwhile:\n    Wait for 1 second.\n    Greet.\n  Wait for 2 seconds.\n  Greet.\n")
        self.assert_fault(example(source, says('"Ada"', '"Ben"') + "Chat."), "both asked the person")

    def test_a_person_replies_only_with_text_or_nothing(self):
        for reply in ("A timeout", "No model", "4"):
            with self.subTest(reply), self.assertRaises(EnglishError) as caught:
                compile_source(example(GREET, says(reply) + "Greet."))
            self.assertIn("person", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
