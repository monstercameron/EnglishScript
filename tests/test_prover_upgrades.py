import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from englishscript import EnglishError, compile_source, lint, prove_source
from englishscript.__main__ import main as cli_main


def run_said(source):
    out = []
    compile_source(source).run(out.append)
    return out


class Upgrade1TaggedUnionsAndImplicationsTests(unittest.TestCase):
    def test_tagged_union_implication_and_flow_narrowing_holds(self):
        src = """
A verdict is one of:
  interrupt with a reason (text).
  digest with a headline (text) and a wait minutes (number).
  silence with a reason (text).

To work out the clamp delay (number) of a proposed (number):
  By the end, the answer is between 5 and 180.
  If the proposed is less than 5:
    The answer is 5.
  If the proposed is more than 180:
    The answer is 180.
  The answer is the proposed.

To route a risk (percent) with a vip flag (yes or no) at a delay (number), giving (verdict):
  This verb works only when the risk is at least 0% and the risk is at most 100%.
  This verb changes nothing.
  By the end, if the risk is at least 75% and the vip flag is no, the answer is not interrupt.
  By the end, if the answer is digest, the answer's wait minutes is between 5 and 180.
  If the risk is at least 75% and the vip flag is no:
    The answer is silence whose reason is "junk".
  If the vip flag is yes:
    The answer is interrupt whose reason is "vip".
  Let safe delay be the clamp delay of the delay.
  The answer is digest whose headline is "later" and whose wait minutes is safe delay.

To apply route for a risk (percent) with a vip flag (yes or no) at a delay (number):
  This verb works only when the risk is at least 0% and the risk is at most 100%.
  Route the risk with the vip flag at the delay and let outcome be the result.
  If outcome is digest:
    In every case, outcome's wait minutes is at least 5.
    In every case, outcome's wait minutes is at most 180.
  Depending on outcome:
    For digest:
      In every case, outcome's wait minutes is between 5 and 180.
    Otherwise:
      Say "other".

Apply route for 20% with no at 30.
"""
        results, _, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertGreaterEqual(len(promises), 6)
        self.assertTrue(all(r.status == "holds" for r in promises), promises)
        self.assertEqual(lint(src), [])

    def test_tagged_union_implication_catches_violation(self):
        src = """
A verdict is one of:
  interrupt with a reason (text).
  digest with a headline (text) and a wait minutes (number).
  silence with a reason (text).

To bad route a delay (number), giving (verdict):
  By the end, if the answer is digest, the answer's wait minutes is between 5 and 180.
  The answer is digest whose headline is "later" and whose wait minutes is the delay.
"""
        results, _, _ = prove_source(src)
        failed = [r for r in results if r.status == "fails"]
        self.assertEqual(len(failed), 1)
        self.assertIsNotNone(failed[0].counterexample)

        src_risk = """
A route is one of deliver, hold or mute.
To bad decide a junk risk (percent) with a vip flag (yes or no), giving (route):
  This verb works only when the junk risk is at least 0% and the junk risk is at most 100%.
  By the end, if the junk risk is at least 75% and the vip flag is no, the answer is not deliver.
  The answer is deliver.
"""
        results2, _, _ = prove_source(src_risk)
        failed2 = [r for r in results2 if r.status == "fails"]
        self.assertEqual(len(failed2), 1)

    def test_implication_runtime_short_circuit_and_unknown_soundness(self):
        src = """
A verdict is one of:
  digest with a wait minutes (number).
  mute.

Let v (verdict) be mute.
In every case, if v is digest, v's wait minutes is at least 5.
Say "ok".
"""
        self.assertEqual(run_said(src), ["ok"])

        unk_src = """
A verdict is one of:
  digest with a headline (text) and a wait minutes (number).
  mute.

To tag a title (text), giving (verdict):
  By the end, if the answer is digest, the answer's headline contains "ok".
  The answer is digest whose headline is the title and whose wait minutes is 10.
"""
        results, _, _ = prove_source(unk_src)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "unknown")

        pre_and_loop = """
A verdict is one of:
  digest with a wait minutes (number).
  mute.

To inspect a v (verdict) to a limit (number):
  This verb works only when if the v is digest, the v's wait minutes is between 5 and 180.
  This verb works only when the limit is a whole number and the limit is at least 0.
  Let step be 0.
  While step is less than the limit:
    Each time round, if the v is digest, the v's wait minutes is at least 5.
    Each time round, the limit - step gets smaller.
    Add 1 to step.
  If the v is digest:
    In every case, the v's wait minutes is at least 5.
"""
        res_pl, _, _ = prove_source(pre_and_loop)
        self.assertTrue(all(r.status == "holds" for r in res_pl), res_pl)


class Upgrade2SymbolicCollectionsTests(unittest.TestCase):
    def test_list_lengths_updates_and_call_precondition_holds(self):
        src = """
A message is a record with a title (text).

To verify batch conservation for a total (number):
  This verb works only when the total is at least 2.
  This verb changes nothing.
  In every case, the total is at least 2.

Let inbox be an empty list of messages.
In every case, the number of items in inbox is 0.
Let m1 be a message whose title is "first".
Let m2 be a message whose title is "second".
Add m1 to inbox.
Add m2 to inbox.
In every case, the number of items in inbox is 2.
Verify batch conservation for (the number of items in inbox).
Remove the first item from inbox.
In every case, the number of items in inbox is 1.
Remove the last item from inbox.
In every case, the number of items in inbox is 0.
"""
        results, _, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertTrue(all(r.status == "holds" for r in promises), promises)
        compile_source(src).run(lambda _: None)

    def test_map_and_set_symbolic_operations_hold(self):
        src = """
Let m be an empty map from text to number.
In every case, the number of entries in m is 0.
In every case, "a" is not in m.
In every case, (the entry for "a" in m or else 0) is 0.
Set the entry for "a" in m to 5.
In every case, (the entry for "a" in m or else 0) is 5.
In every case, "a" is in m.
In every case, the number of entries in m is 1.
In every case, "b" is not in m.
Set the entry for "a" in m to 9.
In every case, (the entry for "a" in m or else 0) is 9.
In every case, the number of entries in m is 1.
Set the entry for "b" in m to 3.
In every case, the number of entries in m is 2.
Remove the entry for "a" from m.
In every case, "a" is not in m.
In every case, (the entry for "a" in m or else 7) is 7.
In every case, the number of entries in m is 1.

Let s be a set of "x", "y" and "x".
In every case, the number of items in s is 2.
In every case, "x" is in s.
In every case, "z" is not in s.
Add "x" to s.
In every case, the number of items in s is 2.
Add "z" to s.
In every case, "z" is in s.
In every case, the number of items in s is 3.
Remove "y" from s.
In every case, "y" is not in s.
In every case, the number of items in s is 2.
"""
        results, _, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertTrue(all(r.status == "holds" for r in promises), promises)

    def test_symbolic_unknown_collections_and_failures_and_unknowns(self):
        good_param = """
To grow a xs (list of numbers) with a v (number):
  In every case, the number of items in xs is at least 0.
  Let out be xs.
  Let before be the number of items in out.
  Add v to out.
  In every case, the number of items in out is before + 1.
  In every case, v is in out.
"""
        results, _, _ = prove_source(good_param)
        self.assertTrue(all(r.status == "holds" for r in results), results)

        bad_map = """
Let m be an empty map from text to number.
Set the entry for "a" in m to 5.
In every case, (the entry for "a" in m or else 0) is 6.
"""
        bad_res, _, _ = prove_source(bad_map)
        self.assertEqual(bad_res[0].status, "fails")

        bad_set = """
To bump a s (set of text) with a k (text):
  Let out be s.
  Add k to out.
  In every case, the number of items in out is at least 2.
"""
        bad_set_res, _, _ = prove_source(bad_set)
        self.assertEqual(bad_set_res[0].status, "fails")

        unk_src = """
Let xs be a list of 1, 2 and 3.
Let total be the total of xs.
In every case, total is 6.
"""
        unk_res, _, _ = prove_source(unk_src)
        self.assertEqual(unk_res[0].status, "unknown")


class Upgrade3SymbolicStringsTests(unittest.TestCase):
    def test_clean_preview_and_clock_label_prove_holds(self):
        src = """
To work out the clean preview (text) of a raw (text):
  By the end, the length of the answer is at most 64.
  Let clean be the raw trimmed.
  If the length of clean is at most 64:
    The answer is clean.
  Let head be the first 61 letters of clean.
  The answer is "{head}...".

To work out the clock label (text) of a minutes (number):
  By the end, the length of the answer is 5.
  Let clamped be (the minutes clamped between 0 and 1439) rounded down.
  Let hours be (clamped / 60) rounded down.
  Let mins be clamped - hours * 60.
  Let hpad be "0{hours}" if hours is less than 10, otherwise "{hours}".
  Let mpad be "0{mins}" if mins is less than 10, otherwise "{mins}".
  The answer is "{hpad}:{mpad}".

To format a raw (text) at a minutes (number):
  Let p be the clean preview of the raw.
  Let c be the clock label of the minutes.
  In every case, the length of p is at most 64.
  In every case, the length of c is 5.

Format "hello" at 95.
"""
        results, _, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertEqual(len(promises), 4)
        self.assertTrue(all(r.status == "holds" for r in promises), promises)
        self.assertEqual(lint(src), [])

    def test_string_failures_and_unknown_soundness(self):
        bad_preview = """
To work out the bad preview (text) of a raw (text):
  By the end, the length of the answer is at most 64.
  Let clean be the raw trimmed.
  If the length of clean is at most 64:
    The answer is clean.
  Let head be the first 62 letters of clean.
  The answer is "{head}...".
"""
        res1, _, _ = prove_source(bad_preview)
        self.assertEqual(res1[0].status, "fails")

        bad_clock = """
To work out the bad clock (text) of a minutes (number):
  By the end, the length of the answer is 5.
  Let clamped be (the minutes clamped between 0 and 1439) rounded down.
  Let hours be (clamped / 60) rounded down.
  Let mins be clamped - hours * 60.
  Let hpad be "{hours}".
  Let mpad be "0{mins}" if mins is less than 10, otherwise "{mins}".
  The answer is "{hpad}:{mpad}".
"""
        res2, _, _ = prove_source(bad_clock)
        self.assertEqual(res2[0].status, "fails")

        bad_trim = """
To check trim for a raw (text):
  Let t be the raw trimmed.
  In every case, the length of t is the length of the raw.
"""
        res3, _, _ = prove_source(bad_trim)
        self.assertEqual(res3[0].status, "fails")

        unk_str = """
To check word for a raw (text):
  In every case, the raw starts with "a".
"""
        res4, _, _ = prove_source(unk_str)
        self.assertEqual(res4[0].status, "unknown")


class Upgrade4PathMergingAndSubsumptionTests(unittest.TestCase):
    def test_five_desks_with_five_disjunctive_postconditions_proves_cleanly(self):
        src = """
A mode is one of free, deep work or sleep.
A route is one of deliver, hold or mute.
A verdict is one of:
  interrupt with a reason (text).
  digest with a wait minutes (number).
  silence with a reason (text).

A desk has a state (mode), a daily budget (number), an interruptions used (number), a held count (number) and a muted count (number).
A desk starts with a state of deep work, a daily budget of 3, an interruptions used of 0, a held count of 0 and a muted count of 0.
A desk's interruptions used is never less than 0.
A desk's interruptions used is never more than its daily budget.
A desk's daily budget is never less than 0.

To decide route for a desk with an urgency (percent) against a junk risk (percent) by a vip flag (yes or no), giving (route):
  This verb works only when the urgency is at least 0% and the urgency is at most 100%.
  This verb works only when the junk risk is at least 0% and the junk risk is at most 100%.
  This verb changes nothing.
  By the end, if the junk risk is at least 75% and the vip flag is no, the answer is not deliver.
  By the end, if the desk's state is not free and the vip flag is no and the urgency is less than 85%, the answer is not deliver.
  By the end, if the desk's interruptions used + 1 is more than the desk's daily budget, the answer is not deliver.
  By the end, if the urgency is at least 30% and the junk risk is less than 75%, the answer is not mute.
  By the end, if the desk's state is sleep and the vip flag is no and the urgency is less than 85%, the answer is not deliver.
  If the junk risk is at least 75% and the vip flag is no:
    The answer is mute.
  If the desk's interruptions used + 1 is more than the desk's daily budget:
    If the junk risk is at least 50% and the urgency is less than 30% and the vip flag is no:
      The answer is mute.
    The answer is hold.
  If the vip flag is yes:
    If the urgency is at least 50% or the desk's state is free:
      The answer is deliver.
    The answer is hold.
  If the desk's state is free:
    If the junk risk is at least 50% and the urgency is less than 30%:
      The answer is mute.
    The answer is deliver.
  If the urgency is at least 85%:
    The answer is deliver.
  If the junk risk is at least 50% and the urgency is less than 30%:
    The answer is mute.
  The answer is hold.

To triage on a desk with an urgency (percent) against a junk risk (percent) by a vip flag (yes or no), giving (verdict):
  This verb works only when the urgency is at least 0% and the urgency is at most 100%.
  This verb works only when the junk risk is at least 0% and the junk risk is at most 100%.
  This verb works only when the desk's interruptions used is at least 0 and the desk's interruptions used is at most the desk's daily budget.
  This verb changes only the desk's interruptions used, the desk's held count and the desk's muted count.
  By the end, the desk's interruptions used is at least 0 and the desk's interruptions used is at most the desk's daily budget.
  By the end, if the answer is digest, the answer's wait minutes is between 5 and 180.
  Decide route for the desk with the urgency against the junk risk by the vip flag and let chosen be the result.
  Depending on chosen:
    For deliver:
      Add 1 to the desk's interruptions used.
      The answer is interrupt whose reason is "ok".
    For mute:
      Add 1 to the desk's muted count.
      The answer is silence whose reason is "muted".
    For hold:
      Add 1 to the desk's held count.
      The answer is digest whose wait minutes is 30.

There is a desk called D1 whose state is deep work and whose daily budget is 3.
There is a desk called D2 whose state is sleep and whose daily budget is 2.
There is a desk called D3 whose state is free and whose daily budget is 4.
There is a desk called D4 whose state is deep work and whose daily budget is 1.
There is a desk called D5 whose state is sleep and whose daily budget is 0.

Judge "u1" about "m1" and let u1 (percent) be the chance.
Judge "j1" about "m1" and let j1 (percent) be the chance.
Triage on D1 with u1 against j1 by no and let v1 be the result.
Triage on D2 with u1 against j1 by yes and let v2 be the result.
Triage on D3 with u1 against j1 by no and let v3 be the result.
Triage on D4 with u1 against j1 by no and let v4 be the result.
Triage on D5 with u1 against j1 by no and let v5 be the result.

In every case, D1's interruptions used is at most D1's daily budget.
In every case, D5's interruptions used is 0.
In every case, if v4 is digest, v4's wait minutes is between 5 and 180.
"""
        results, proved_rules, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertTrue(all(r.status == "holds" for r in promises), promises)
        self.assertEqual(len(proved_rules), 3)

    def test_deferred_clauses_still_catch_genuine_failure(self):
        src = """
A route is one of deliver, hold or mute.
To pick a risk (percent), giving (route):
  This verb works only when the risk is at least 0% and the risk is at most 100%.
  By the end, if the risk is at least 75%, the answer is mute.
  If the risk is at least 75%:
    The answer is mute.
  The answer is deliver.

Judge "r" about "m" and let r (percent) be the chance.
Pick r and let out be the result.
In every case, if r is at least 50%, out is mute.
"""
        results, _, _ = prove_source(src)
        failed = [r for r in results if r.status == "fails"]
        self.assertEqual(len(failed), 1)


class Upgrade5WholeNumbersAndTerminationTests(unittest.TestCase):
    def test_whole_number_predicate_runtime_and_type_check(self):
        src = """
If 5 is a whole number:
  Say "yes1".
If 5.5 is not a whole number:
  Say "yes2".
If -3 is a whole number:
  Say "yes3".
"""
        self.assertEqual(run_said(src), ["yes1", "yes2", "yes3"])

        with self.assertRaises(EnglishError):
            compile_source('If "hi" is a whole number:\n  Say "no".\n')

    def test_whole_number_tightening_proves_budget_rule(self):
        safe_src = """
A desk has a daily budget (number) and an interruptions used (number).
A desk's interruptions used is never more than its daily budget.

To admit on a desk:
  This verb works only when the desk's interruptions used is a whole number and the desk's daily budget is a whole number and the desk's interruptions used is less than the desk's daily budget.
  Add 1 to the desk's interruptions used.
"""
        results, proved_rules, _ = prove_source(safe_src)
        self.assertFalse(any(r.rule_text is not None for r in results), results)
        self.assertIn("A desk's interruptions used is never more than its daily budget.", proved_rules)

        unsafe_src = """
A desk has a daily budget (number) and an interruptions used (number).
A desk's interruptions used is never more than its daily budget.

To admit on a desk:
  This verb works only when the desk's interruptions used is less than the desk's daily budget.
  Add 1 to the desk's interruptions used.
"""
        bad_results, bad_proved, _ = prove_source(unsafe_src)
        self.assertTrue(any(r.rule_text is not None for r in bad_results))
        self.assertEqual(bad_proved, [])

    def test_whole_number_prover_holds_and_fails(self):
        good_src = """
To check a s (text) with a xs (list of numbers) at a n (number):
  This verb works only when n is a whole number.
  In every case, (the length of s) is a whole number.
  In every case, (the number of items in xs) is a whole number.
  In every case, (n + 1) is a whole number.
"""
        results, _, _ = prove_source(good_src)
        self.assertTrue(all(r.status == "holds" for r in results), results)

        bad_src = """
To check a x (number):
  In every case, x is a whole number.
"""
        bad_res, _, _ = prove_source(bad_src)
        self.assertEqual(bad_res[0].status, "fails")
        self.assertIsNotNone(bad_res[0].counterexample)
        self.assertIn(".", bad_res[0].counterexample.get("x", ""))

    def test_loop_termination_measure_holds_fails_and_unknown(self):
        good_loop = """
To process a total (number):
  This verb works only when the total is at least 0.
  Let processed be 0.
  While processed + 1 is at most the total:
    Each time round, the total - processed gets smaller.
    Add 1 to processed.
"""
        res_good, _, _ = prove_source(good_loop)
        self.assertEqual(len(res_good), 1)
        self.assertEqual(res_good[0].status, "holds")

        good_with_inv = """
To countdown a start (number):
  This verb works only when the start is a whole number and the start is at least 0.
  Let n be the start.
  While n is more than 0:
    Each time round, n is a whole number and n is at least 0.
    Each time round, n gets smaller.
    Subtract 1 from n.
"""
        res_inv, _, _ = prove_source(good_with_inv)
        self.assertTrue(all(r.status == "holds" for r in res_inv), res_inv)

        no_progress = """
To stuck a total (number):
  This verb works only when the total is at least 0.
  Let processed be 0.
  While processed + 1 is at most the total:
    Each time round, the total - processed gets smaller.
    Say processed.
"""
        res_stuck, _, _ = prove_source(no_progress)
        self.assertTrue(any(r.status == "fails" for r in res_stuck), res_stuck)

        zeno = """
To halve a start (number):
  This verb works only when the start is more than 0.
  Let x be the start.
  While x is more than 0:
    Each time round, x gets smaller.
    Set x to x / 2.
"""
        res_zeno, _, _ = prove_source(zeno)
        self.assertTrue(any(r.status == "fails" for r in res_zeno), res_zeno)

        negative_measure = """
To negative a start (number):
  Let x be the start.
  While x is more than -5:
    Each time round, x gets smaller.
    Subtract 1 from x.
"""
        res_neg, _, _ = prove_source(negative_measure)
        self.assertTrue(any(r.status == "fails" for r in res_neg), res_neg)

        unknown_measure = """
To unknown dec a start (number):
  This verb works only when the start is at least 0.
  Let x be the start.
  While x is more than 0:
    Each time round, the square root of x gets smaller.
    Subtract 1 from x.
"""
        res_unk, _, _ = prove_source(unknown_measure)
        self.assertTrue(any(r.status == "unknown" for r in res_unk), res_unk)

        skip_stuck = """
To bad jump a start (number):
  This verb works only when the start is at least 0.
  Let n be the start.
  While n is more than 0:
    Each time round, n gets smaller.
    If n is 2:
      Skip this round.
    Subtract 1 from n.
"""
        res_skip_stuck, _, _ = prove_source(skip_stuck)
        self.assertTrue(any(r.status == "fails" for r in res_skip_stuck), res_skip_stuck)

        skip_and_stop_ok = """
To ok jump a start (number):
  This verb works only when the start is a whole number and the start is at least 0.
  Let n be the start.
  While n is more than 0:
    Each time round, n is a whole number and n is at least 0.
    Each time round, n gets smaller.
    If n is 1:
      Stop.
    Subtract 1 from n.
    If n is 2:
      Skip this round.
"""
        res_skip_ok, _, _ = prove_source(skip_and_stop_ok)
        self.assertTrue(all(r.status == "holds" for r in res_skip_ok), res_skip_ok)


class Upgrade6NeverFailsContractsTests(unittest.TestCase):
    def test_safe_divide_holds_and_unsafe_divide_fails_with_zero_counterexample(self):
        safe_verb = """
To safe split a x (number) by a y (number), giving (number):
  This verb never fails.
  If the y is 0:
    The answer is 0.
  The answer is the x / the y.
"""
        res_safe, _, _ = prove_source(safe_verb)
        self.assertEqual(len(res_safe), 1)
        self.assertEqual(res_safe[0].status, "holds")

        unsafe_verb = """
To unsafe split a x (number) by a y (number), giving (number):
  This verb never fails.
  The answer is the x / the y.
"""
        res_unsafe, _, _ = prove_source(unsafe_verb)
        self.assertEqual(len(res_unsafe), 1)
        self.assertEqual(res_unsafe[0].status, "fails")
        self.assertIn("divide by zero", res_unsafe[0].message)
        self.assertEqual(res_unsafe[0].counterexample.get("y"), "0")

        safe_workout = """
To work out the safe ratio (number) of a x (number) by a y (number):
  This value never fails.
  If the y is 0:
    The answer is 0.
  The answer is the x / the y.
"""
        res_w, _, _ = prove_source(safe_workout)
        self.assertEqual(len(res_w), 1)
        self.assertEqual(res_w[0].status, "holds")

        unsafe_mod = """
To bad mod a x (number) by a y (number), giving (number):
  This verb never fails.
  The answer is the remainder of the x divided by the y.
"""
        res_mod, _, _ = prove_source(unsafe_mod)
        self.assertEqual(res_mod[0].status, "fails")

    def test_try_catch_all_vs_specific_handler_and_either_way(self):
        caught_all = """
To handle boom:
  This verb never fails.
  Try:
    Fail because "boom".
  If that fails:
    Say "recovered".
"""
        self.assertEqual(prove_source(caught_all)[0][0].status, "holds")

        uncaught_fail = """
To raw boom:
  This verb never fails.
  Fail because "boom".
"""
        self.assertEqual(prove_source(uncaught_fail)[0][0].status, "fails")

        wrong_specific = """
To mismatch boom:
  This verb never fails.
  Try:
    Fail because "boom".
  If that fails because of a division by zero:
    Say "zero".
"""
        self.assertEqual(prove_source(wrong_specific)[0][0].status, "fails")

        right_specific = """
To catch zero a x (number) by a y (number), giving (number):
  This verb never fails.
  Try:
    The answer is the x / the y.
  If that fails because of a division by zero:
    The answer is 0.
"""
        self.assertEqual(prove_source(right_specific)[0][0].status, "holds")

        either_way_fail = """
To bad cleanup a x (number) by a y (number):
  This verb never fails.
  Try:
    Say "hi".
  If that fails:
    Say "caught".
  Either way:
    Let z be the x / the y.
    Say z.
"""
        self.assertEqual(prove_source(either_way_fail)[0][0].status, "fails")

    def test_triage_with_try_judge_model_and_rule_safe_mutation_holds(self):
        src = """
A desk has a daily budget (number) and an interruptions used (number).
A desk's interruptions used is never less than 0.
A desk's interruptions used is never more than its daily budget.

To safe helper a x (number), giving (number):
  This verb never fails.
  The answer is the x + 1.

To triage on a desk with a note (text), giving (number):
  This verb works only when the desk's interruptions used is a whole number and the desk's daily budget is a whole number.
  This verb works only when the desk's interruptions used is at least 0 and the desk's interruptions used is at most the desk's daily budget.
  This verb never fails.
  Let score be 0%.
  Let label be "ok".
  Try:
    Judge "Urgent?" about the note and let s (percent) be the chance.
    Ask the model "Summary?" about the note and let summary (text) be the reply.
    Set score to s.
    Set label to summary.
  If that fails:
    Set score to 0%.
    Set label to "fallback".
  If score is at least 80% and the desk's interruptions used is less than the desk's daily budget:
    Add 1 to the desk's interruptions used.
  Safe helper 1 and let bumped be the result.
  Say label.
  The answer is bumped.
"""
        results, proved_rules, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertEqual(len(promises), 2)
        self.assertTrue(all(r.status == "holds" for r in promises), promises)
        self.assertEqual(len(proved_rules), 2)

    def test_uncaught_judge_callee_list_remove_rule_and_opaque_web(self):
        uncaught_judge = """
To score raw a note (text):
  This verb never fails.
  Judge "Urgent?" about the note and let s (percent) be the chance.
  Say s.
"""
        self.assertEqual(prove_source(uncaught_judge)[0][0].status, "fails")

        unpromised_callee = """
To risky a x (number):
  Say x.

To caller a x (number):
  This verb never fails.
  Risky x.
"""
        self.assertEqual(prove_source(unpromised_callee)[0][0].status, "fails")

        bad_remove = """
To pop a xs (list of numbers):
  This verb never fails.
  Let out be xs.
  Remove the first item from out.
"""
        self.assertEqual(prove_source(bad_remove)[0][0].status, "fails")

        safe_remove = """
To safe pop a xs (list of numbers):
  This verb never fails.
  Let out be xs.
  If the number of items in out is at least 1:
    Remove the first item from out.
"""
        self.assertEqual(prove_source(safe_remove)[0][0].status, "holds")

        bad_rule = """
A knight has a purse (money).
A knight's purse is never less than $0.

To drain a knight:
  This verb never fails.
  Subtract $10 from the knight's purse.
"""
        res_rule = [r for r in prove_source(bad_rule)[0] if r.rule_text is None]
        self.assertEqual(res_rule[0].status, "fails")

        opaque_web = """
Use the web library.
To fetch:
  This verb never fails.
  Send "hi" to "https://example.com".
"""
        res_web = [r for r in prove_source(opaque_web)[0] if r.rule_text is None]
        self.assertEqual(res_web[0].status, "unknown")

        bad_index_remove = """
To drop item at a idx (number) from a xs (list of numbers):
  This verb never fails.
  Let out be xs.
  If the idx is at least 1 and the idx is at most the number of items in out:
    Remove item idx from out.
"""
        self.assertEqual(prove_source(bad_index_remove)[0][0].status, "fails")

        good_index_remove = """
To safe drop at a idx (number) from a xs (list of numbers):
  This verb never fails.
  Let out be xs.
  If the idx is a whole number and the idx is at least 1 and the idx is at most the number of items in out:
    Remove item idx from out.
"""
        self.assertEqual(prove_source(good_index_remove)[0][0].status, "holds")

        unmet_pre = """
To guarded a y (number), giving (number):
  This verb works only when the y is not 0.
  This verb never fails.
  The answer is 10 / the y.

To unguarded a y (number), giving (number):
  This verb never fails.
  Guarded the y and let ans be the result.
  The answer is ans.
"""
        res_pre = [r for r in prove_source(unmet_pre)[0] if "never fails" in r.line.text.lower() or "never fail" in r.message.lower()]
        self.assertTrue(any(r.status == "fails" for r in res_pre), res_pre)

        unannotated_loop = """
To spin a n (number):
  This verb never fails.
  Let x be the n.
  While x is more than 0:
    Subtract 1 from x.
"""
        res_spin = [r for r in prove_source(unannotated_loop)[0] if r.rule_text is None]
        self.assertEqual(res_spin[0].status, "unknown")

    def test_cli_prove_reports_never_fails_and_termination(self):
        src = """
To safe split a x (number) by a y (number), giving (number):
  This verb never fails.
  If the y is 0:
    The answer is 0.
  The answer is the x / the y.

To count up to a total (number):
  This verb works only when the total is at least 0.
  Let n be 0.
  While n + 1 is at most the total:
    Each time round, the total - n gets smaller.
    Add 1 to n.
"""
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "demo.english")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(src)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli_main([path, "--prove"])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("2 held, 0 did not hold", out.getvalue())


if __name__ == "__main__":
    unittest.main()
