import asyncio
import unittest

from englishscript import compile_source, prove_source


class ProposalProofTests(unittest.TestCase):
    def test_accepted_proposal_conditions_are_available_to_later_promises(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 3 times:
  Ask the model "Suggest a repayment plan." and let plan (text) be the reply.
Accept when:
  plan is "complete".
  plan is not "rejected".
Otherwise:
  End the program.
In every case, plan is "complete".
'''
        results, _, _ = prove_source(source)
        promise = next(result for result in results if result.line is not None
                       and result.line.text.strip() == 'In every case, plan is "complete".')
        self.assertEqual(promise.status, "holds")

    def test_unchecked_fallback_has_its_own_counterexample(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 3 times:
  Ask the model "Suggest a repayment plan." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-review-required".
In every case, plan is "complete".
'''
        results, _, _ = prove_source(source)
        promise = next(result for result in results if result.line is not None
                       and result.line.text.strip() == 'In every case, plan is "complete".')
        self.assertEqual(promise.status, "fails")
        self.assertIn('officer-review-required', promise.message)

    def test_unreadable_reply_takes_fallback_even_when_every_number_is_acceptable(self):
        source = '''Let reviewed be no.
Propose until accepted, at most 2 times:
  Ask the model "How many?" and let offer (number) be the reply.
Accept when:
  offer is offer.
Otherwise:
  Set offer to 0.
  Set reviewed to yes.
'''
        results, _, _ = prove_source(source + "In every case, reviewed is no.")
        self.assertEqual(results[0].status, "fails")
        self.assertIn("no usable reply", results[0].message)
        world = compile_source(source).run(model=lambda *_: "bad", testing=True)
        self.assertIs(world.globals.vars["reviewed"], True)

    def test_unusable_reply_can_reach_fallback_even_when_acceptance_is_implied_by_reply_filter(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Suggest a number." and let n (number) be the reply where n is 5.
Accept when:
  n is 5.
Otherwise:
  Set n to 0.
In every case, n is more than 0.
'''
        results, _, _ = prove_source(source)
        promise = next(result for result in results if result.line is not None
                       and result.line.text.strip() == "In every case, n is more than 0.")
        self.assertEqual(promise.status, "fails")
        self.assertIn("no usable reply reaches the acceptance check", promise.message)
        self.assertNotIn("the model replies no for the proposal reply is readable", promise.message)
        self.assertNotIn("proposal reply is readable", promise.counterexample)

    def test_fallback_can_read_the_result_after_replacing_it(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Suggest a plan." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-reviewed".
  Say "Using {plan}.".
'''
        output = []
        compile_source(source).run(out=output.append, model=lambda *_: "draft", testing=True)
        self.assertEqual(output, ["Using officer-reviewed."])

    def test_first_failed_check_short_circuits_later_arithmetic_and_is_the_feedback(self):
        source = '''EnglishScript 1.41.
Let budget be 100.
Propose until accepted, at most 2 times:
  Ask the model "Suggest a term." and let months (number) be the reply.
Accept when:
  months is more than 0.
  budget / months is at most 20.
Otherwise:
  Set months to 1.
Say "Using {months} months.".
'''
        replies = iter(("0", "5"))
        complaints = []

        def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        output = []
        compile_source(source).run(out=output.append, model=model, testing=True)
        self.assertEqual(output, ["Using 5 months."])
        self.assertEqual(complaints, [None, 'The proposal failed acceptance checks 1: ["months is more than 0."].'])

    def test_async_first_failed_check_short_circuits_later_arithmetic(self):
        source = '''EnglishScript 1.41.
Let budget be 100.
Propose until accepted, at most 2 times:
  Ask the model "Suggest a term." and let months (number) be the reply.
Accept when:
  months is more than 0.
  budget / months is at most 20.
Otherwise:
  Set months to 1.
Say "Using {months} months.".
'''
        replies = iter(("0", "5"))
        complaints = []

        async def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        output = []
        asyncio.run(compile_source(source).run_async(out=output.append, model=model))
        self.assertEqual(output, ["Using 5 months."])
        self.assertEqual(complaints, [None, 'The proposal failed acceptance checks 1: ["months is more than 0."].'])

    def test_model_receives_exact_escaped_failed_check_with_recorded_replies(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Suggest a repayment plan." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-review-required".
'''
        complaints = []
        replies = iter(('draft "one" \\\\ unfinished', 'complete'))

        def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        compile_source(source).run(out=lambda _: None, model=model, testing=True)
        self.assertIsNone(complaints[0])
        self.assertEqual(complaints[1],
                         'The proposal failed acceptance checks 1: ["plan is \\\"complete\\\"."].')


if __name__ == "__main__":
    unittest.main()
