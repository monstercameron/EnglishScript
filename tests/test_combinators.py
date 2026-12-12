import asyncio
import unittest

from englishscript._combinators import (
    ConfirmedMemo,
    batched_map_filter,
    deterministic_first,
    propose_until_accepted,
)
from englishscript import compile_source
from englishscript.lexer import EnglishError


class TestCognitiveCombinators(unittest.TestCase):
    def test_bounded_proposal_feeds_exact_rejection_and_stops_on_acceptance(self):
        complaints = []
        checked = []

        def propose(complaint):
            complaints.append(complaint)
            return ("short", "complete")[len(complaints) - 1]

        result = propose_until_accepted(
            propose,
            lambda value: checked.append(value) or (value == "complete", "The plan is too short."),
            3,
            lambda reason: self.fail(reason),
        )
        self.assertEqual(result.value, "complete")
        self.assertTrue(result.accepted)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(complaints, [None, "The plan is too short."])
        self.assertEqual(checked, ["short", "complete"])

    def test_bounded_proposal_requires_explicit_otherwise_after_cap(self):
        complaints = []
        result = propose_until_accepted(
            lambda complaint: complaints.append(complaint) or "bad",
            lambda _: (False, "Counterexample: balance is short by $2."),
            2,
            lambda reason: "escalated: " + reason,
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.value, "escalated: Counterexample: balance is short by $2.")
        self.assertEqual(complaints, [None, "Counterexample: balance is short by $2."])

    def test_proposal_cap_is_bounded_and_requires_otherwise_callable(self):
        for cap in (0, 9, True, 1.5):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                propose_until_accepted(lambda _: None, lambda _: False, cap, lambda _: None)
        with self.assertRaises(TypeError):
            propose_until_accepted(lambda _: None, lambda _: False, 1, None)

    def test_deterministic_first_skips_model_and_records_origin(self):
        calls = []
        result = deterministic_first(lambda: "2026-12-12", lambda: calls.append("model"))
        self.assertEqual((result.value, result.origin), ("2026-12-12", "exact_parsed"))
        self.assertEqual(calls, [])

    def test_deterministic_first_uses_model_only_after_exact_failure(self):
        calls = []
        result = deterministic_first(lambda: None, lambda: calls.append("model") or "2026-12-13")
        self.assertEqual((result.value, result.origin), ("2026-12-13", "model_inferred"))
        self.assertEqual(calls, ["model"])

    def test_batched_filter_checks_cap_before_call_and_preserves_order(self):
        calls = []
        with self.assertRaises(EnglishError):
            batched_map_filter((1, 2, 3), batch=lambda items: calls.append(items) or (True,) * len(items), limit=2)
        self.assertEqual(calls, [])
        result = batched_map_filter(
            tuple(range(1, 7)), batch=lambda items: calls.append(items) or tuple(item % 2 == 0 for item in items),
            limit=6, batch_size=2,
        )
        self.assertEqual(result, (2, 4, 6))
        self.assertEqual(calls, [(1, 2), (3, 4), (5, 6)])

    def test_batched_filter_refuses_malformed_batch_reply(self):
        with self.assertRaises(EnglishError):
            batched_map_filter(("a", "b"), batch=lambda _: (True,), limit=2)
        with self.assertRaises(EnglishError):
            batched_map_filter(("a",), batch=lambda _: ("yes",), limit=1)

    def test_confirmed_memo_requires_confirmation_and_is_versioned(self):
        memo = ConfirmedMemo("policy-4")
        with self.assertRaises(EnglishError):
            memo.remember("loan-2", "approved", confirmed=False)
        self.assertIsNone(memo.lookup("loan-2"))
        memo.remember("loan-2", "approved", confirmed=True)
        self.assertEqual(memo.lookup("loan-2"), "approved")
        self.assertIsNone(memo.lookup("loan-2", version="policy-5"))
        self.assertEqual(memo.items(), (("loan-2", "approved"),))

    def test_public_bounded_proposal_syntax_retries_with_exact_counterexample(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 3 times:
  Ask the model "Propose a monthly schedule." about "the loan" and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Say "escalated".
  End the program.
Say "{plan}".
'''
        requests = []
        replies = iter(("short", "complete"))

        def model(question, about, shape, complaint):
            requests.append(complaint)
            return next(replies)

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["complete"])
        self.assertEqual(len(requests), 2)
        self.assertIsNone(requests[0])
        self.assertIn("checks 1", requests[1])

    def test_public_bounded_proposal_syntax_runs_otherwise_at_the_cap(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." about "the loan" and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-reviewed".
Say "{plan}".
'''
        complaints = []
        output = []
        compile_source(source).run(
            output.append,
            model=lambda question, about, shape, complaint: complaints.append(complaint) or "short",
            testing=True,
        )
        self.assertEqual(output, ["officer-reviewed"])
        self.assertEqual(len(complaints), 2)
        self.assertIsNone(complaints[0])
        self.assertIn("checks 1", complaints[1])
        self.assertEqual(compile_source(source).compiler.globals.names["plan"].integrity, "opinion")

    def test_public_bounded_proposal_awaits_provider_and_publishes_only_accepted_result(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." about "the loan" and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  End the program.
Say "{plan}".
'''
        complaints = []
        replies = iter(("short", "complete"))

        async def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        output = []
        asyncio.run(compile_source(source).run_async(output.append, model=model))
        self.assertEqual(output, ["complete"])
        self.assertEqual(len(complaints), 2)
        self.assertIsNone(complaints[0])
        self.assertIn("checks 1", complaints[1])

    def test_public_bounded_proposal_refuses_fallback_without_assignment_or_termination(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Say "escalated".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_public_bounded_proposal_fallback_cannot_read_a_rejected_candidate(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Say "Rejected: {plan}".
  Set plan to "officer-reviewed".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_public_bounded_proposal_fallback_value_has_the_result_type(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to 12.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_public_bounded_proposal_rejects_judged_acceptance(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." and let plan (text) be the reply.
Accept when:
  According to a judge, the plan is useful with at least 80% confidence.
Otherwise:
  End the program.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_public_bounded_proposal_terminal_fallback_does_not_publish_rejected_value(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 1 times:
  Ask the model "Propose a monthly schedule." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  End the program.
'''
        program = compile_source(source)
        slot = program.compiler.globals.names["plan"].slot
        world = program.run(out=lambda _: None, model=lambda *_: "rejected", testing=True)
        with self.assertRaises(KeyError):
            world.globals.get(slot)

    def test_public_bounded_proposal_counts_invalid_provider_replies_against_cap(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a number." and let plan (number) be the reply.
Accept when:
  plan is 5.
Otherwise:
  Set plan to 9.
Say "{plan}".
'''
        replies = iter(("not a number", "2"))
        complaints = []
        output = []

        def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["9"])
        self.assertEqual(len(complaints), 2)
        self.assertIsNone(complaints[0])
        self.assertIn("could not be read", complaints[1])

    def test_public_bounded_proposal_does_not_route_privacy_errors_to_fallback(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a number." and let plan (number) be the reply.
Accept when:
  plan is 5.
Otherwise:
  Set plan to 9.
'''

        def model(*_):
            raise EnglishError("The model cannot receive this information.", stage="run", teach="privacy")

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(out=lambda _: None, model=model, testing=True)
        self.assertEqual(raised.exception.key, "privacy")

    def test_public_bounded_proposal_does_not_swallow_cancellation(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a number." and let plan (number) be the reply.
Accept when:
  plan is 5.
Otherwise:
  Set plan to 9.
'''

        async def model(*_):
            raise asyncio.CancelledError()

        async def run():
            return await compile_source(source).run_async(out=lambda _: None, model=model)

        with self.assertRaises(EnglishError) as raised:
            asyncio.run(run())
        self.assertNotEqual(raised.exception.own, "model_reply")

    def test_public_bounded_proposal_does_not_route_unrelated_provider_errors_to_fallback(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a number." and let plan (number) be the reply.
Accept when:
  plan is 5.
Otherwise:
  Set plan to 9.
'''

        def model(*_):
            raise RuntimeError("provider unavailable")

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(out=lambda _: None, model=model, testing=True)
        self.assertEqual(raised.exception.key, "model_fault")

    def test_async_bounded_proposal_caps_unusable_replies_and_runs_fallback(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a number." and let plan (number) be the reply.
Accept when:
  plan is 5.
Otherwise:
  Set plan to 9.
Say "{plan}".
'''
        replies = iter(("not a number", "2"))
        complaints = []

        async def model(question, about, shape, complaint):
            complaints.append(complaint)
            return next(replies)

        output = []
        asyncio.run(compile_source(source).run_async(output.append, model=model))
        self.assertEqual(output, ["9"])
        self.assertEqual(len(complaints), 2)
        self.assertIsNone(complaints[0])
        self.assertIn("could not be read", complaints[1])

    def test_bounded_proposal_in_repeat_is_not_proved_to_change_nothing(self):
        source = '''EnglishScript 1.41.
Let counter be 0.
To prepare:
  This verb changes nothing.
  Repeat 1 times:
    Propose until accepted, at most 2 times:
      Ask the model "Propose a number." and let plan (number) be the reply.
    Accept when:
      plan is 5.
    Otherwise:
      Set plan to 9.
      Set counter to counter + 1.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_public_bounded_proposal_syntax_requires_acceptance_and_otherwise(self):
        missing_otherwise = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Say "candidate".
Accept when:
  1 is 1.
'''
        over_cap = '''EnglishScript 1.41.
Propose until accepted, at most 9 times:
  Say "candidate".
Accept when:
  1 is 1.
Otherwise:
  Say "fallback".
'''
        for source in (missing_otherwise, over_cap):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_public_bounded_proposal_rejects_side_effects_in_each_attempt(self):
        source = '''EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Say "this would happen twice".
  Ask the model "Propose a plan." and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Say "escalated".
  End the program.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
