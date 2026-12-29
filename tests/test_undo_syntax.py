import unittest

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError


class UndoSyntaxTests(unittest.TestCase):
    def test_step_reverses_changes_runs_compensations_in_reverse_and_reports(self):
        source = '''An order has an amount (number).
An order can be charged.
An order can be refunded.
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.

To refund an order:
  Now the order is refunded.
  Say "Refund note for {the order's name}".

To charge an order:
  Now the order is charged.
  Add 50 to the order's amount.
  Say "Receipt sent for {the order's name}".

To compensate for charging an order:
  Refund the order.

Do as a step called "approval":
  Charge First.
  Charge Second.

Undo the step called "approval".

Let rev be the reversed changes of the step called "approval".
Let comp be the compensated actions of the step called "approval".
Let left be the remaining effects of the step called "approval".
'''
        out = []
        world = compile_source(source).run(out=out.append)
        self.assertEqual(out, [
            "Receipt sent for First",
            "Receipt sent for Second",
            "Refund note for Second",
            "Refund note for First",
        ])
        self.assertEqual(world.named["first"].fields["amount"], 50)
        self.assertEqual(world.named["second"].fields["amount"], 20)
        self.assertNotIn("charged", world.named["first"].marks)
        self.assertNotIn("charged", world.named["second"].marks)
        self.assertIn("refunded", world.named["first"].marks)
        self.assertIn("refunded", world.named["second"].marks)
        self.assertTrue(any("First's amount" in item for item in world.globals.vars["rev"]))
        self.assertEqual(world.globals.vars["comp"], ("compensated charge (Second)", "compensated charge (First)"))
        self.assertEqual(world.globals.vars["left"], ())

    def test_failed_compensation_marks_progress_so_retry_only_runs_remaining_compensations(self):
        source = '''An order has an amount (number).
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.
Let block first (yes or no) be yes.

To charge an order:
  Add 10 to the order's amount.
  Say "charged {the order's name}".

To compensate for charging an order:
  If the order's name is "First" and block first is yes:
    Fail because "gateway down".
  Say "refunded {the order's name}".

Do as a step called "pay":
  Charge First.
  Charge Second.

Try:
  Undo the step called "pay".
If that fails:
  Set block first to no.

Undo the step called "pay".
Let comp be the compensated actions of the step called "pay".
'''
        out = []
        world = compile_source(source).run(out=out.append)
        self.assertEqual(out, [
            "charged First",
            "charged Second",
            "refunded Second",
            "refunded First",
        ])
        self.assertEqual(world.named["first"].fields["amount"], 50)
        self.assertEqual(world.named["second"].fields["amount"], 20)
        self.assertEqual(world.globals.vars["comp"], ("compensated charge (Second)", "compensated charge (First)"))

    def test_nested_compensated_verbs_record_only_the_outermost(self):
        source = '''An order has an amount (number).
There is an order called First whose amount is 50.

To notify an order:
  Say "notify".

To compensate for notifying an order:
  Say "comp-notify".

To charge an order:
  Notify the order.
  Say "charge".

To compensate for charging an order:
  Say "comp-charge".

Do as a step called "pay":
  Charge First.

Undo the step called "pay".
Let comp be the compensated actions of the step called "pay".
'''
        out = []
        world = compile_source(source).run(out=out.append)
        self.assertEqual(out, ["notify", "charge", "comp-charge"])
        self.assertEqual(world.globals.vars["comp"], ("compensated charge (First)",))

    def test_partial_step_failure_records_step_and_marks_unfinished_verb_as_remaining(self):
        source = '''An order has an amount (number).
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.

To charge an order:
  Add 20 to the order's amount.
  Say "charged {the order's name}".
  If the order's name is "Second":
    Fail because "network drop".

To compensate for charging an order:
  Say "refunded {the order's name}".

Try:
  Do as a step called "pay":
    Charge First.
    Charge Second.
If that fails:
  Say "step failed".

Undo the step called "pay".
Let comp be the compensated actions of the step called "pay".
Let left be the remaining effects of the step called "pay".
'''
        out = []
        world = compile_source(source).run(out=out.append)
        self.assertEqual(out, [
            "charged First",
            "charged Second",
            "step failed",
            "refunded First",
        ])
        self.assertEqual(world.named["first"].fields["amount"], 50)
        self.assertEqual(world.named["second"].fields["amount"], 20)
        self.assertEqual(world.globals.vars["comp"], ("compensated charge (First)",))
        self.assertEqual(world.globals.vars["left"], ("unfinished charge (Second)",))

    def test_conflict_kind_rule_lifecycle_permanent_authority_unique_forgettable_and_reactions(self):
        conflict_src = '''An order has an amount (number) and a status (text).
There is an order called First whose amount is 50 and whose status is "new".
Do as a step called "approval":
  Add 50 to First's amount.
  Set First's status to "approved".
Set First's status to "disputed".
Undo the step called "approval".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(conflict_src).run(out=lambda *_: None)
        self.assertTrue(ctx.exception.recoverable)
        self.assertIn('status was "approved" when the step ended and is "disputed" now', ctx.exception.message)

        rule_src = '''An account has a balance (number).
An account's balance is never less than 0.
There is an account called Ada whose balance is 0.
Do as a step called "deposit":
  Add 50 to Ada's balance.
Subtract 40 from Ada's balance.
Undo the step called "deposit".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(rule_src).run(out=lambda *_: None)
        self.assertTrue(ctx.exception.recoverable)

        lifecycle_src = '''A status is one of open or closed.
A status begins as open.
A status may move from open to closed.
An order has a status (status).
There is an order called First whose status is open.
Do as a step called "close":
  Set First's status to closed.
Undo the step called "close".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(lifecycle_src).run(out=lambda *_: None)
        self.assertIn("because a status may not move from closed to open", ctx.exception.message)

        permanent_src = '''An order has a permanent code (text).
There is an order called First whose code is "A1".
Do as a step called "seal":
  Set First's code to "A2".
Undo the step called "seal".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(permanent_src)
        self.assertIn("permanent", ctx.exception.message)

        unique_src = '''An order has a code (text).
No two orders may have the same code.
There is an order called First whose code is "A1".
There is an order called Second whose code is "B2".
Do as a step called "swap":
  Set First's code to "C3".
Set Second's code to "A1".
Undo the step called "swap".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(unique_src).run(out=lambda *_: None)
        self.assertTrue(ctx.exception.recoverable)

        authority_src = '''Use structured English.
An order has a status (text).
Only approve may change an order's status after creation.
There is an order called First whose status is "new".
To approve an order:
  Set the order's status to "ok".
Do as a step called "s":
  Approve First.
Undo the step called "s".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(authority_src).run(out=lambda *_: None)
        self.assertIn("only some verbs may change First's status", ctx.exception.message)

        forgettable_src = '''Use structured English.
An account has a forgettable secret (text, if any).
There is an account called Ada whose secret is "x".
Do as a step called "s":
  Set Ada's secret to "y".
'''
        world = compile_source(forgettable_src + 'Undo the step called "s".\n').run(out=lambda *_: None)
        self.assertEqual(world.named["ada"].fields["secret"], "x")
        with self.assertRaises(EnglishError) as ctx:
            compile_source(forgettable_src + 'Forget Ada\'s secret.\nUndo the step called "s".\n').run(out=lambda *_: None)
        self.assertIn("something was forgotten in it or after it", ctx.exception.message)
        with self.assertRaises(EnglishError) as ctx:
            compile_source(forgettable_src + '  Forget Ada\'s secret.\nUndo the step called "s".\n').run(out=lambda *_: None)
        self.assertIn("something was forgotten in it or after it", ctx.exception.message)

        reaction_src = '''An order is a kind of thing.
An order can be flagged.
There is an order called First.
Whenever First becomes flagged:
  Say "alert".
Do as a step called "flag":
  Now First is flagged.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(reaction_src)
        self.assertIn("line 4", ctx.exception.message)
        self.assertIn("no compensation", ctx.exception.message)

    def test_private_data_cannot_be_revealed_through_undo_reports(self):
        private_src = '''An account has a private balance (number).
There is an account called Ada whose balance is 9999.
Do as a step called "pay":
  Add 123 to Ada's balance.
Undo the step called "pay".
For each item in the reversed changes of the step called "pay":
  Say item.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(private_src)
        self.assertIn("protected", ctx.exception.message.lower())

    def test_undo_inside_verb_respects_changes_only_contract(self):
        no_contract = '''An order has a note (text).
There is an order called First whose note is "a".
Do as a step called "s":
  Set First's note to "b".
To clean up:
  Undo the step called "s".
Clean up.
'''
        world = compile_source(no_contract).run(out=lambda *_: None)
        self.assertEqual(world.named["first"].fields["note"], "a")
        with self.assertRaises(EnglishError) as ctx:
            compile_source(no_contract.replace("Clean up.\n", "To tidy:\n  This verb changes nothing.\n  Clean up.\n"))
        self.assertIn("promises to change nothing", ctx.exception.message)

        narrow_contract = '''An order has an amount (number) and a note (text).
There is an order called First whose amount is 50 and whose note is "a".
Do as a step called "s":
  Set First's note to "b".
To touch amount:
  This verb changes only each order's amount.
  Undo the step called "s".
Touch amount.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(narrow_contract).run(out=lambda *_: None)
        self.assertIn("this verb may not change First's note", ctx.exception.message)

    def test_waiting_inside_step_and_duplicate_literal_names_refused_at_compile_time(self):
        waiting_src = '''An order has an amount (number).
There is an order called First whose amount is 50.
Do as a step called "slow":
  Set First's amount to 60.
  Wait 1 second.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(waiting_src)
        self.assertIn("cannot wait", ctx.exception.message)

        waiting_helper_src = '''An order has an amount (number).
There is an order called First whose amount is 50.
To pause briefly:
  Wait 1 second.
Do as a step called "slow":
  Pause briefly.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(waiting_helper_src)
        self.assertIn("cannot wait", ctx.exception.message)

        dup_src = '''An order has an amount (number).
There is an order called First whose amount is 50.
Do as a step called "dup":
  Set First's amount to 60.
Do as a step called "dup":
  Set First's amount to 70.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(dup_src)
        self.assertIn("already defined", ctx.exception.message)

        double_undo = '''An order has an amount (number).
There is an order called First whose amount is 50.
Do as a step called "once":
  Set First's amount to 60.
Undo the step called "once".
Undo the step called "once".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(double_undo).run(out=lambda *_: None)
        self.assertIn("already undone", ctx.exception.message)

    def test_prover_holds_before_undo_and_forgets_after_undo(self):
        before_undo = '''An order has an amount (number).
To approve an order:
  By the end, the order's amount is 100.
  Do as a step called "approval":
    Set the order's amount to 100.
'''
        after_undo = '''An order has an amount (number).
To reverse approval on an order:
  This verb changes only each order's amount.
  By the end, the order's amount is 100.
  Do as a step called "approval":
    Set the order's amount to 100.
  Undo the step called "approval".
'''
        before_results, _, _ = prove_source(before_undo)
        after_results, _, _ = prove_source(after_undo)
        self.assertEqual(len(before_results), 1)
        self.assertEqual(before_results[0].status, "holds")
        self.assertEqual(len(after_results), 1)
        self.assertNotEqual(after_results[0].status, "holds")

    def test_order_approval_with_reactions_keep_settled_and_compensation(self):
        source = '''An order has a total (number), a fee (number), and a grand total (number).
An order can be approved.
An order can be flagged.
An order can be refunded.
Keep each order's grand total as the order's total plus the order's fee.
There is an order called Order1042 whose total is 100 and whose fee is 0 and whose grand total is 100.
There is an order called Order2000 whose total is 40 and whose fee is 0 and whose grand total is 40.
Let unapprove count be 0.
Let refund count be 0.
Let settle count be 0.

Whenever an order becomes approved:
  Now the order is flagged.
  Add 25 to the order's total.

Whenever an order becomes flagged:
  Add 5 to the order's fee.

Whenever an order becomes not approved:
  Add 1 to unapprove count.

Whenever an order becomes refunded:
  Add 1 to refund count.

Whenever everything has settled:
  Add 1 to settle count.

To charge an order:
  Now the order is approved.
  Say "Charged {the order's name}".

To compensate for charging an order:
  Now the order is refunded.
  Say "Refunded {the order's name}".

Do as a step called "approval":
  Charge Order1042.

Set Order2000's total to 60.
Undo the step called "approval".
'''
        out = []
        world = compile_source(source).run(out=out.append)
        order = world.named["order1042"]
        other = world.named["order2000"]
        self.assertEqual(out, ["Charged Order1042", "Refunded Order1042"])
        self.assertEqual(order.fields["total"], 100)
        self.assertEqual(order.fields["fee"], 0)
        self.assertEqual(order.fields["grand total"], 100)
        self.assertNotIn("approved", order.marks)
        self.assertNotIn("flagged", order.marks)
        self.assertIn("refunded", order.marks)
        self.assertEqual(other.fields["total"], 60)
        self.assertEqual(other.fields["grand total"], 60)
        self.assertEqual(world.globals.vars["unapprove count"], 0)
        self.assertEqual(world.globals.vars["refund count"], 1)
        self.assertGreaterEqual(world.globals.vars["settle count"], 3)

    def test_reaction_outside_effects_are_refused_at_compile_time_across_chains_and_verbs(self):
        two_hop_src = '''An order is a kind of thing.
An order can be approved.
An order can be flagged.
There is an order called First.
Whenever an order becomes approved:
  Now the order is flagged.
Whenever an order becomes flagged:
  Say "alert".
Do as a step called "s":
  Now First is approved.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(two_hop_src)
        self.assertIn("line 7", ctx.exception.message)

        via_verb_write_src = '''An order is a kind of thing.
An order can be approved.
There is an order called First.
Whenever an order becomes approved:
  Write "x" to the file "out.txt".
To inner approve an order:
  Now the order is approved.
To outer approve an order:
  Inner approve the order.
Do as a step called "s":
  Outer approve First.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(via_verb_write_src)
        self.assertIn("line 4", ctx.exception.message)

        via_compensated_verb_src = '''An order is a kind of thing.
An order can be charged.
There is an order called First.
Whenever an order becomes charged:
  Write "x" to the file "audit.txt".
To charge an order:
  Now the order is charged.
  Say "charged".
To compensate for charging an order:
  Say "refunded".
Do as a step called "s":
  Charge First.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(via_compensated_verb_src)
        self.assertIn("line 4", ctx.exception.message)

        waiting_rx_src = '''An order is a kind of thing.
An order can be approved.
There is an order called First.
Whenever an order becomes approved, stopping any earlier run:
  Wait 1 second.
Do as a step called "s":
  Now First is approved.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(waiting_rx_src)
        self.assertIn("line 4", ctx.exception.message)

        asking_rx_src = '''An order is a kind of thing.
An order can be approved.
There is an order called First.
Whenever an order becomes approved:
  Ask "ok?" and let note (text) be the reply.
Do as a step called "s":
  Now First is approved.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(asking_rx_src)
        self.assertIn("line 4", ctx.exception.message)

        debounced_rx_src = '''An order has a total (number).
An order can be approved.
There is an order called First whose total is 10.
Whenever an order becomes approved, after 1 second of stillness:
  Add 5 to the order's total.
Do as a step called "s":
  Now First is approved.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(debounced_rx_src)
        self.assertIn("line 4", ctx.exception.message)

    def test_keep_and_settled_compile_time_hazards_are_refused(self):
        keep_triggers_rx = '''An order has a price (number) and a total (number).
An order can be flagged.
Keep each order's total as the order's price plus 10.
There is an order called First whose price is 50 and whose total is 60.
Whenever an order's total changes:
  Now the order is flagged.
Do as a step called "s":
  Set First's price to 80.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(keep_triggers_rx)
        self.assertIn("line 3", ctx.exception.message)
        self.assertIn("line 5", ctx.exception.message)

        settled_overlap = '''An order has a total (number).
There is an order called First whose total is 50.
Whenever everything has settled:
  Add 1 to First's total.
Do as a step called "s":
  Set First's total to 80.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(settled_overlap)
        self.assertIn("line 3", ctx.exception.message)

    def test_history_rule_and_ordinary_snapshot_restrictions_still_hold(self):
        history_src = '''An order has a total (number).
An order's total may never decrease.
An order can be approved.
There is an order called First whose total is 100.
Whenever an order becomes approved:
  Add 25 to the order's total.
Do as a step called "s":
  Now First is approved.
Undo the step called "s".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(history_src).run(out=lambda *_: None)
        self.assertTrue(ctx.exception.recoverable)
        self.assertIn("never decrease", ctx.exception.message)

        ordinary_patch_src = '''An order has a total (number).
An order can be approved.
There is an order called First whose total is 100.
Whenever an order becomes approved:
  Add 25 to the order's total.
Let before be a snapshot of the world.
Now First is approved.
Let diff be the differences from before to the world.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(ordinary_patch_src).run(out=lambda *_: None)
        self.assertIn("no longer match the values put back", ctx.exception.message)

    def test_try_rollback_of_pure_step_clears_record_and_allows_retry(self):
        rollback_src = '''An order has a total (number).
An order can be approved.
There is an order called First whose total is 50.
Whenever an order becomes approved:
  Add 25 to the order's total.
Try:
  Do as a step called "inner":
    Now First is approved.
  Fail because "boom".
If that fails:
  Say "rolled back {First's total}".
Undo the step called "inner".
'''
        out = []
        with self.assertRaises(EnglishError) as ctx:
            compile_source(rollback_src).run(out=out.append)
        self.assertEqual(out, ["rolled back 50"])
        self.assertIn('No step called "inner"', ctx.exception.message)

        retry_src = '''An order has a total (number).
There is an order called First whose total is 50.
To run inner with a target (number):
  Do as a step called "inner":
    Set First's total to target.
Try:
  Run inner with 99.
  Fail because "first attempt failed".
If that fails:
  Run inner with 75.
Undo the step called "inner".
'''
        world = compile_source(retry_src).run(out=lambda *_: None)
        self.assertEqual(world.named["first"].fields["total"], 50)

    def test_undo_inside_reaction_or_active_step_is_refused(self):
        direct_rx = '''An order has a total (number).
An order can be flagged.
There is an order called First whose total is 50.
Do as a step called "s":
  Set First's total to 80.
Whenever an order becomes flagged:
  Undo the step called "s".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(direct_rx)
        self.assertIn("cannot be undone", ctx.exception.message)

        indirect_rx = '''An order has a total (number).
An order can be flagged.
There is an order called First whose total is 50.
Do as a step called "s":
  Set First's total to 80.
To rollback:
  This verb changes only each order's total.
  Undo the step called "s".
Whenever an order becomes flagged:
  Rollback.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(indirect_rx)
        self.assertIn("undoes a step", ctx.exception.message)

        inside_active_step = '''An order has a total (number).
There is an order called First whose total is 50.
Do as a step called "first":
  Set First's total to 60.
Do as a step called "second":
  Undo the step called "first".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(inside_active_step)
        self.assertIn("another step is running", ctx.exception.message)

        inside_active_step_via_verb = '''An order has a total (number).
There is an order called First whose total is 50.
Do as a step called "first":
  Set First's total to 60.
To rollback:
  This verb changes only each order's total.
  Undo the step called "first".
Do as a step called "second":
  Rollback.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(inside_active_step_via_verb).run(out=lambda *_: None)
        self.assertIn("another step is still running", ctx.exception.message)

    def test_dependent_steps_wrong_order_and_later_reaction_conflicts(self):
        dependent_src = '''An order has a total (number).
An order can be approved.
An order can be discounted.
There is an order called First whose total is 50.
There is an order called Second whose total is 10.
Whenever an order becomes approved:
  Add 10 to the order's total.
Do as a step called "first":
  Now First is approved.
Do as a step called "second":
  Add 20 to First's total.
  Now First is discounted.
Set Second's total to 99.
Try:
  Undo the step called "first".
If that fails:
  Say "blocked {First's total}".
Undo the step called "second".
Undo the step called "first".
Say "done {First's total} {Second's total}".
'''
        out = []
        world = compile_source(dependent_src).run(out=out.append)
        self.assertEqual(out, ["blocked 80", "done 50 99"])
        self.assertEqual(world.named["first"].marks, set())

        later_rx_src = '''An order has a total (number).
An order can be approved.
An order can be audited.
There is an order called First whose total is 50.
Whenever an order becomes approved:
  Add 10 to the order's total.
Whenever an order becomes audited:
  Add 5 to the order's total.
Do as a step called "s":
  Now First is approved.
Now First is audited.
Undo the step called "s".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(later_rx_src).run(out=lambda *_: None)
        self.assertIn("First's total was 60 when the step ended and is 65 now", ctx.exception.message)

    def test_reaction_making_and_removing_things_reverses_and_enforces_conflicts(self):
        make_src = '''An order is a kind of thing.
An order can be approved.
A notice has a summary (text).
A ticket has a label (text).
There is an order called First.
Whenever an order becomes approved:
  There is a new notice called "Alert1" whose summary is "ok".
Do as a step called "s":
  Now First is approved.
There is a new ticket whose label is "keep".
Undo the step called "s".
'''
        world = compile_source(make_src).run(out=lambda *_: None)
        self.assertEqual(len(world.things.get("notice", ())), 0)
        self.assertEqual(len(world.things.get("ticket", ())), 1)

        remove_src = '''An order is a kind of thing.
An order can be approved.
A ticket has a label (text).
There is an order called First.
There is a ticket called T1 whose label is "open".
There is a new ticket whose label is "temp".
Whenever an order becomes approved:
  For each ticket:
    Remove the ticket.
Do as a step called "s":
  Now First is approved.
Undo the step called "s".
'''
        world = compile_source(remove_src).run(out=lambda *_: None)
        self.assertEqual(len(world.things.get("ticket", ())), 2)
        self.assertFalse(world.named["t1"].removed)

        unique_conflict_src = '''An order is a kind of thing.
An order can be approved.
A ticket has a code (text).
No two tickets may have the same code.
There is an order called First.
There is a ticket called T1 whose code is "X1".
There is a ticket called T2 whose code is "X2".
Whenever an order becomes approved:
  Remove T1.
Do as a step called "s":
  Now First is approved.
Set T2's code to "X1".
Undo the step called "s".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(unique_conflict_src).run(out=lambda *_: None)
        self.assertIn("No two tickets may have the same code", ctx.exception.message)

    def test_failed_compensation_retry_with_reactions_and_conflict_check(self):
        retry_conflict_src = '''An order has an amount (number).
There is an order called First whose amount is 50.
There is an order called Second whose amount is 20.
Let block first (yes or no) be yes.

To charge an order:
  Add 10 to the order's amount.
  Say "charged {the order's name}".

To compensate for charging an order:
  If the order's name is "First" and block first is yes:
    Fail because "gateway down".
  Say "refunded {the order's name}".

Do as a step called "pay":
  Charge First.
  Charge Second.

Try:
  Undo the step called "pay".
If that fails:
  Set block first to no.

Set First's amount to 999.
Undo the step called "pay".
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(retry_conflict_src).run(out=lambda *_: None)
        self.assertIn("First's amount was 60 when the step ended and is 999 now", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
