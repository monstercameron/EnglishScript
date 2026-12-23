import asyncio
from fractions import Fraction
from types import SimpleNamespace
import unittest

from englishscript import EnglishError, compile_source
from englishscript._revision import (
    _RevisionRuntimeFailure,
    dispatch_revision,
    get_last_rollback_reason,
    get_trial_stats,
    offer_revision,
    restore_revision,
    start_trial_rollout,
)


PURE_TARGET = '''To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
'''

STATE_ACCOUNT = '''An account has a balance (money) and a fee count (number).
An account's balance is never less than $0.
There is an account called Main whose balance is $100 and whose fee count is 0.
'''

STATE_CHARGE = '''To charge an account (account) with a fee (money):
  This verb may be rewritten.
  This verb works only when the fee is at least $0 and the account's balance is at least the fee.
  This verb changes only the account's balance and the account's fee count.
  This verb produces no external effects.
  This verb never fails.
  By the end, the account's balance is at least $0.
  Subtract the fee from the account's balance.
  Add 1 to the account's fee count.
'''


class RevisionRolloutTests(unittest.TestCase):
    def test_helper_verb_in_running_program_and_live_compatible_replacement(self):
        source = '''To compute markup for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 4.
  The answer is the price * 2.

To compute total for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 2.
  The answer is the price.

A revision called markup total for compute total:
  Compute markup for the price and let marked be the result.
  The answer is marked.

A revision called gentle markup for compute markup:
  The answer is the price * 1.

Install markup total.
Compute total for $10 and let first be the result.
Say first.
Install gentle markup.
Compute total for $10 and let second be the result.
Say second.
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["$20", "$10"])

    def test_plain_helper_verb_without_rewritable_flag_is_proved_and_called(self):
        source = '''To compute base fee for a price (money), giving (money):
  The answer is 5% of the price.

To compute fee for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the price.
  The answer is 10% of the price.

A revision called helper fee for compute fee:
  Compute base fee for the price and let base be the result.
  The answer is base * 2.

Install helper fee.
Compute fee for $100 and let paid be the result.
Say paid.
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["$10"])

    def test_adversarial_helper_changed_after_proof_is_refused(self):
        source = '''To compute markup for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 4.
  The answer is the price * 2.

To compute total for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 2.
  The answer is the price.

A revision called markup total for compute total:
  Compute markup for the price and let marked be the result.
  The answer is marked.

A revision called higher markup for compute markup:
  The answer is the price * 3.

Install markup total.
Install higher markup.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source).run(out=lambda *_: None)
        self.assertIn("compute total", ctx.exception.message)
        self.assertIn("By the end, the answer is at most the price * 2.", ctx.exception.message)

    def test_adversarial_helper_changed_before_install_refuses_stale_candidate(self):
        source = '''To compute markup for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 4.
  The answer is the price * 2.

To compute total for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 2.
  The answer is the price.

A revision called markup total for compute total:
  Compute markup for the price and let marked be the result.
  The answer is marked.

A revision called higher markup for compute markup:
  The answer is the price * 3.

Install higher markup.
Install markup total.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source).run(out=lambda *_: None)
        self.assertIn("By the end, the answer is at most the price * 2.", ctx.exception.message)

    def test_adversarial_tampered_helper_slot_blocks_stale_caller_dispatch(self):
        source = '''To compute markup for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 4.
  The answer is the price * 2.

To compute total for a price (money), giving (money):
  This verb may be rewritten.
  This verb works only when the price is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most the price * 2.
  The answer is the price.

A revision called markup total for compute total:
  Compute markup for the price and let marked be the result.
  The answer is marked.

Install markup total.
'''
        world = compile_source(source).run(out=lambda *_: None)
        world.revisions["compute markup"].active_rev = 99
        with self.assertRaises(EnglishError) as ctx:
            dispatch_revision(world, "compute total", {"price": Fraction(10)})
        self.assertIn("old proof cannot stand", ctx.exception.message)

    def test_adversarial_rollback_in_middle_of_change_and_no_private_leak(self):
        source = '''A customer has a private secret code (text).
There is a customer called Ada whose secret code is "TOP-SECRET-999123".
''' + STATE_ACCOUNT + STATE_CHARGE + '''
A revision called double step for charge:
  Subtract the fee from the account's balance.
  Add 2 to the account's fee count.

Install double step.
'''
        world = compile_source(source).run(out=lambda *_: None)
        self.assertEqual(world.revisions["charge"].active_rev, 2)

        world.rules.setdefault("account", []).append(
            SimpleNamespace(
                text="An account's fee count is never more than 1.",
                fn=lambda _w, thing: thing.fields["fee count"] <= 1,
            )
        )

        with self.assertRaises(EnglishError) as ctx:
            dispatch_revision(world, "charge", {"account": world.named["main"], "fee": Fraction(10)})

        self.assertTrue(ctx.exception.recoverable)
        self.assertEqual(world.named["main"].fields["balance"], Fraction(100))
        self.assertEqual(world.named["main"].fields["fee count"], Fraction(0))
        self.assertEqual(world.revisions["charge"].active_rev, 1)
        reason = get_last_rollback_reason(world, "charge")
        self.assertIn("fee count is never more than 1", reason)
        self.assertIn("rolled back to revision 1", reason)
        self.assertNotIn("TOP-SECRET-999123", reason)
        self.assertNotIn("TOP-SECRET-999123", ctx.exception.message)

        dispatch_revision(world, "charge", {"account": world.named["main"], "fee": Fraction(10)})
        self.assertEqual(world.named["main"].fields["balance"], Fraction(90))
        self.assertEqual(world.named["main"].fields["fee count"], Fraction(1))

    def test_rolling_back_a_helper_keeps_the_verbs_that_use_it_working(self):
        source = STATE_ACCOUNT + STATE_CHARGE.replace("To charge", "To bill") + STATE_CHARGE + '''
A revision called double step for bill:
  Subtract the fee from the account's balance.
  Add 2 to the account's fee count.
A revision called via bill for charge:
  Bill the account with the fee.
Install via bill.
Install double step.
'''
        world = compile_source(source).run(out=lambda *_: None)
        main = world.named["main"]
        world.rules.setdefault("account", []).append(SimpleNamespace(
            text="An account's fee count is never exactly 2.",
            fn=lambda _w, thing: thing.fields["fee count"] != 2,
        ))
        epoch = world.code_epoch
        with self.assertRaises(EnglishError):
            dispatch_revision(world, "bill", {"account": main, "fee": Fraction(10)})
        self.assertEqual(world.revisions["bill"].active_rev, 1)
        self.assertEqual(world.code_epoch, epoch + 1)
        dispatch_revision(world, "charge", {"account": main, "fee": Fraction(10)})
        self.assertEqual(main.fields["fee count"], 1)

    def test_automatic_rollback_on_broken_promise_preserves_private_input_and_tells_program(self):
        source = '''A person has a private pay (money).
There is a person called Ada whose pay is $888777.
''' + PURE_TARGET + '''
A revision called alternate for compute fee:
  The answer is 5% of the purchase.

Install alternate.
'''
        world = compile_source(source).run(out=lambda *_: None)
        slot = world.revisions["compute fee"]
        original_invoke = slot.revisions[2]["invoke"]

        def broken_invoke(w, args, *, nested=False):
            raise _RevisionRuntimeFailure('broke the promise "By the end, the answer is at most 20% of the purchase."')

        slot.revisions[2]["invoke"] = broken_invoke
        from englishscript import _revision as rev_mod
        cert = rev_mod._REVISION_CERTIFICATES[id(slot)][2][2]
        rev_mod._REVISION_CERTIFICATES[id(slot)][2][2] = (cert[0], cert[1], broken_invoke, *cert[3:])

        try:
            with self.assertRaises(EnglishError) as ctx:
                dispatch_revision(world, "compute fee", {"purchase": world.named["ada"].fields["pay"]})
        finally:
            slot.revisions[2]["invoke"] = original_invoke
            rev_mod._REVISION_CERTIFICATES[id(slot)][2][2] = cert

        self.assertEqual(slot.active_rev, 1)
        reason = get_last_rollback_reason(world, "compute fee")
        self.assertIn("broke the promise", reason)
        self.assertIn("rolled back to revision 1", reason)
        self.assertNotIn("888777", reason)
        self.assertNotIn("888777", ctx.exception.message)

    def test_trial_rollout_is_repeatable_compares_results_and_respects_pinned_strands(self):
        source = PURE_TARGET + '''
A revision called lower fee for compute fee:
  If the purchase is at most $50:
    The answer is 10% of the purchase.
  Otherwise:
    The answer is 5% of the purchase.

Install lower fee for 50% of calls with seed 7.
Let idx (number) be 1.
Repeat 10 times:
  Each time round, idx is at least 1.
  If idx is at most 5:
    Compute fee for $40 and let paid be the result.
    Say paid.
  Otherwise:
    Compute fee for $100 and let paid be the result.
    Say paid.
  Add 1 to idx.
Let calls be the trial calls of compute fee.
Let matched be the trial matches of compute fee.
Let differed be the trial differences of compute fee.
Let active be the active revision of compute fee.
Say calls.
Say matched.
Say differed.
Say active.
'''
        out_a = []
        world_a = compile_source(source).run(out=out_a.append)
        out_b = []
        compile_source(source).run(out=out_b.append)

        self.assertEqual(out_a, out_b)
        calls = world_a.globals.vars["calls"]
        matched = world_a.globals.vars["matched"]
        differed = world_a.globals.vars["differed"]
        self.assertGreater(calls, 0)
        self.assertLess(calls, 10)
        self.assertEqual(calls, matched + differed)
        self.assertGreater(matched, 0)
        self.assertGreater(differed, 0)
        self.assertEqual(world_a.globals.vars["active"], 1)

    def test_stateful_trial_rollout_compares_without_leaking_baseline_mutation(self):
        source = STATE_ACCOUNT + STATE_CHARGE + '''
A revision called gentle fees for charge:
  If the fee is at most $5:
    Subtract the fee from the account's balance.
  Otherwise:
    Subtract $5 from the account's balance.
  Add 1 to the account's fee count.

Install gentle fees for 50% of calls with seed 3.
Repeat 6 times:
  Each time round, Main's balance is at least $0.
  If Main's balance is at least $10:
    Charge Main with $10.
Let calls be the trial calls of charge.
Let differed be the trial differences of charge.
'''
        world = compile_source(source).run(out=lambda *_: None)
        calls = int(world.globals.vars["calls"])
        differed = int(world.globals.vars["differed"])
        self.assertGreater(calls, 0)
        self.assertEqual(differed, calls)
        self.assertEqual(world.named["main"].fields["fee count"], Fraction(6))
        expected_balance = Fraction(100) - Fraction(5) * calls - Fraction(10) * (6 - calls)
        self.assertEqual(world.named["main"].fields["balance"], expected_balance)

    def test_adversarial_strand_keeps_old_revision_across_trial_and_rollback(self):
        source = PURE_TARGET + '''
A revision called alternate for compute fee:
  The answer is 5% of the purchase.

Meanwhile:
  Compute fee for $100 and let before be the result.
  Ask "Hold?" and let response (text) be the reply.
  Compute fee for $100 and let after be the result.
  Say before.
  Say after.
'''
        out = []
        gate = asyncio.Event()
        asked = asyncio.Event()
        holder = {}

        async def ask(_q):
            asked.set()
            await gate.wait()
            return "ok"

        async def run_all():
            program = compile_source(source)

            def on_world(w):
                holder["world"] = w

            task = asyncio.create_task(program.run_async(out=out.append, ask=ask, on_world=on_world, simulated=True))
            await asked.wait()
            world = holder["world"]
            trial_res = start_trial_rollout(world, "compute fee", "The answer is 5% of the purchase.", 50, seed=1)
            self.assertIsNone(trial_res.error)
            inst_res = offer_revision(world, "compute fee", "The answer is 5% of the purchase.")
            self.assertIsNone(inst_res.error)
            world.settle()
            self.assertEqual(world.revisions["compute fee"].active_rev, 2)
            self.assertEqual(dispatch_revision(world, "compute fee", {"purchase": Fraction(100)}), Fraction(5))
            gate.set()
            await task

        asyncio.run(run_all())
        self.assertEqual(out, ["$10", "$10"])

    def test_bounded_loops_allowed_and_unbounded_or_unproved_loops_refused_with_sentence(self):
        good_fixed = '''To grow amount for a start (number), giving (number):
  This verb may be rewritten.
  This verb works only when the start is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least the start.
  The answer is the start.

A revision called five steps for grow amount:
  Let total (number) be the start.
  Repeat 5 times:
    Each time round, total is at least the start.
    Add 3 to total.
  The answer is total.

Install five steps.
Grow amount for 10 and let out be the result.
Say out.
'''
        out = []
        compile_source(good_fixed).run(out=out.append)
        self.assertEqual(out, ["25"])

        good_param_bound = '''A step tally is a whole number.
To step count for a start (number) with a steps (step tally), giving (number):
  This verb may be rewritten.
  This verb works only when the start is at least 0 and the steps is at least 0 and the steps is at most 20.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least the start.
  The answer is the start.

A revision called counted steps for step count:
  Let total (number) be the start.
  Repeat the steps times:
    Each time round, total is at least the start.
    Add 2 to total.
  The answer is total.

Install counted steps.
Step count for 10 with 4 and let out be the result.
Say out.
'''
        out2 = []
        compile_source(good_param_bound).run(out=out2.append)
        self.assertEqual(out2, ["18"])

        missing_invariant = good_fixed.replace("    Each time round, total is at least the start.\n", "")
        with self.assertRaises(EnglishError) as ctx_inv:
            compile_source(missing_invariant)
        self.assertIn("Repeat 5 times:", ctx_inv.exception.message)

        unbounded_param = good_param_bound.replace(" and the steps is at most 20", "")
        with self.assertRaises(EnglishError) as ctx_unb:
            compile_source(unbounded_param)
        self.assertIn("Repeat the steps times:", ctx_unb.exception.message)

        while_loop = '''To grow amount for a start (number), giving (number):
  This verb may be rewritten.
  This verb works only when the start is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least the start.
  The answer is the start.

A revision called looping growth for grow amount:
  Let total (number) be the start.
  Let left (number) be 3.
  While left is at least 1:
    Each time round, total is at least the start and left is at least 0.
    Each time round, left gets smaller.
    Add 1 to total.
    Subtract 1 from left.
  The answer is total.
'''
        with self.assertRaises(EnglishError) as ctx_while:
            compile_source(while_loop)
        self.assertIn("While left is at least 1:", ctx_while.exception.message)

    def test_stateful_helper_verb_and_in_language_rollback_reason_query(self):
        source = STATE_ACCOUNT + '''To deduct fee from an account (account) by a fee (money):
  This verb works only when the fee is at least $0 and the account's balance is at least the fee.
  This verb changes only the account's balance.
  This verb produces no external effects.
  This verb never fails.
  By the end, the account's balance is at least $0.
  Subtract the fee from the account's balance.

''' + STATE_CHARGE + '''
A revision called via helper for charge:
  Deduct fee from the account by the fee.
  Add 1 to the account's fee count.

Install via helper.
If Main's balance is at least $10:
  Charge Main with $10.
Let reason be the last rollback reason of charge.
Say Main's balance.
Say Main's fee count.
Say reason.
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["$90", "1", ""])

    def test_unknown_timeout_or_skipped_proof_is_never_accepted(self):
        from englishscript.pgre import VerbSlot, _format_proof_failure, verify_candidate_rewrite
        from englishscript._revision import seal_contract

        contract = seal_contract(
            "compute fee",
            (("for", "purchase", "money"),),
            "money",
            pre_texts=("This verb works only when the purchase is at least $0.",),
            post_texts=("By the end, the answer is at least $0.",),
        )
        slot = VerbSlot("compute fee", contract, {}, 1)
        body = "Let total (money) be the purchase.\nRepeat 3 times:\n  Add $1 to total.\nThe answer is total.\n"
        impl, err = verify_candidate_rewrite(slot, body)
        self.assertIsNone(impl)
        self.assertIsNotNone(err)
        self.assertIn("Repeat 3 times:", err)

        fake_line = SimpleNamespace(text="By the end, the answer is at least $0.")
        for bad_status in ("unknown", "timeout", "skipped"):
            fake_res = SimpleNamespace(
                status=bad_status,
                message=f"proof {bad_status}",
                counterexample=None,
                line=fake_line,
            )
            msg = _format_proof_failure([fake_res])
            self.assertIn("By the end, the answer is at least $0.", msg)
            self.assertIn(bad_status, msg)


if __name__ == "__main__":
    unittest.main()
