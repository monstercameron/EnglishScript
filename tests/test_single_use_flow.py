import unittest

from englishscript.compiler import EnglishError, compile_source


TOKEN = '''A prescription token is a single-use record with:
  a patient code (text).
  a medicine (text).

To dispense a prescription (consuming prescription token):
  Say "Dispensing {the prescription's medicine}.".

To cancel a prescription (consuming prescription token):
  Say "Cancelled {the prescription's medicine}.".
'''


class SingleUseFlowTests(unittest.TestCase):
    def test_double_use_error_names_value_consumed_line_and_reuse_line(self):
        source = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Dispense rx.
Cancel rx.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        message = str(caught.exception)
        self.assertIn('"rx"', message)
        self.assertIn("line 12", message)
        self.assertIn("line 13", message)
        self.assertEqual(caught.exception.line.number, 13)

    def test_copy_and_overwrite_into_another_name_are_refused(self):
        copy_src = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Let rx2 be rx.
Dispense rx.
'''
        with self.assertRaisesRegex(EnglishError, '"rx".*cannot be copied.*line 12'):
            compile_source(copy_src)

        set_src = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Let other be a prescription token whose patient code is "P-2", whose medicine is "B".
Set other to rx.
Dispense other.
'''
        with self.assertRaisesRegex(EnglishError, '"rx".*cannot be copied.*line 13'):
            compile_source(set_src)

    def test_escape_into_record_thing_field_and_list_are_refused(self):
        record_src = TOKEN + '''
A holder is a record with a tok (prescription token).
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Let h be a holder whose tok is rx.
Dispense rx.
'''
        with self.assertRaisesRegex(EnglishError, "non-linear record"):
            compile_source(record_src)

        thing_src = TOKEN + '''
A desk has a slot (prescription token, if any).
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
There is a desk called Front whose slot is rx.
Dispense rx.
'''
        with self.assertRaisesRegex(EnglishError, "non-linear kind"):
            compile_source(thing_src)

        list_lit_src = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Let bag be a list of rx.
Dispense rx.
'''
        with self.assertRaisesRegex(EnglishError, '"rx".*cannot escape'):
            compile_source(list_lit_src)

        list_add_src = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Let bag be an empty list of prescription tokens.
Add rx to bag.
Dispense rx.
'''
        with self.assertRaisesRegex(EnglishError, "collection"):
            compile_source(list_add_src)

    def test_loops_cannot_consume_outer_handle_but_may_consume_inner_handle(self):
        for body in (
            'Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".\n'
            'Repeat 2 times:\n  Dispense rx.\n',
            'Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".\n'
            'Let n be 0.\nWhile n is less than 2:\n  Add 1 to n.\n  Dispense rx.\n',
            'Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".\n'
            'Let nums be a list of 1 and 2.\nFor each n in nums:\n  Dispense rx.\n',
        ):
            with self.subTest(body=body), self.assertRaisesRegex(EnglishError, 'Loop cannot consume.*rx'):
                compile_source(TOKEN + "\n" + body)

        valid = TOKEN + '''
Repeat 2 times:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
'''
        out = []
        compile_source(valid).run(out=out.append)
        self.assertEqual(out, ["Dispensing A.", "Dispensing A."])

    def test_if_one_branch_consumption_and_consuming_verb_reuse_report_lines(self):
        if_src = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
If 1 is 1:
  Dispense rx.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(if_src)
        self.assertIn("every branch", str(caught.exception))
        self.assertIn('"rx"', str(caught.exception))
        self.assertIn("line 13", str(caught.exception))

        verb_src = TOKEN + '''
To spend twice a prescription (consuming prescription token):
  Dispense prescription.
  Cancel prescription.
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Spend twice rx.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(verb_src)
        self.assertIn('"prescription"', str(caught.exception))
        self.assertIn("line 12", str(caught.exception))
        self.assertIn("line 13", str(caught.exception))

    def test_concurrent_strands_refuse_shared_or_internal_misuse(self):
        at_same_time = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
At the same time:
  Dispense rx.
  Cancel rx.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(at_same_time)
        self.assertIn('"rx"', str(caught.exception))
        self.assertIn("line 13", str(caught.exception))
        self.assertIn("line 14", str(caught.exception))

        meanwhile_outer = TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Meanwhile:
  Dispense rx.
Cancel rx.
'''
        with self.assertRaisesRegex(EnglishError, "strand boundary"):
            compile_source(meanwhile_outer)

        meanwhile_inner_double = TOKEN + '''
Meanwhile:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
  Cancel rx.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(meanwhile_inner_double)
        self.assertIn('"rx"', str(caught.exception))
        self.assertIn("line 13", str(caught.exception))
        self.assertIn("line 14", str(caught.exception))

        meanwhile_inner_leak = TOKEN + '''
Meanwhile:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Say rx's medicine.
'''
        with self.assertRaisesRegex(EnglishError, "must be consumed before leaving"):
            compile_source(meanwhile_inner_leak)

    def test_early_stop_and_answer_cannot_forget_local_or_delegated_consuming_handle(self):
        for source in (
            TOKEN + '''
To handle a flag (number):
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  If flag is 1:
    Stop.
  Dispense rx.
''',
            TOKEN + '''
To handle a flag (number), giving (number):
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  If flag is 1:
    The answer is 0.
  Dispense rx.
  The answer is 1.
''',
            TOKEN + '''
To handle a prescription (consuming prescription token) with a flag (number):
  If flag is 1:
    Stop.
  Dispense prescription.
''',
            TOKEN + '''
To handle a prescription (consuming prescription token) with a flag (number), giving (number):
  If flag is 1:
    The answer is 0.
  Dispense prescription.
  The answer is 1.
''',
            TOKEN + '''
To handle a flag (number):
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Before leaving:
    Say "audit only".
  If flag is 1:
    Stop.
  Dispense rx.
''',
        ):
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, "must be consumed before leaving"):
                compile_source(source)

        valid_cleanup = TOKEN + '''
To handle a flag (number):
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Before leaving:
    Cancel rx.
  If flag is 1:
    Stop.
  Say rx's medicine.
Handle 1.
'''
        out = []
        compile_source(valid_cleanup).run(out=out.append)
        self.assertEqual(out, ["Cancelled A."])

    def test_definite_use_after_remove_direct_alias_branches_and_always_removing_verb(self):
        direct = '''A voucher has a code (text).
To burn a voucher:
  Remove the voucher.
  Say the voucher's code.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(direct)
        self.assertIn('"voucher"', str(caught.exception))
        self.assertIn("line 3", str(caught.exception))
        self.assertIn("line 4", str(caught.exception))

        alias = '''A voucher has a code (text).
To burn a voucher:
  Let copy be the voucher.
  Remove the voucher.
  Say copy's code.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(alias)
        self.assertIn('"copy"', str(caught.exception))
        self.assertIn("line 4", str(caught.exception))
        self.assertIn("line 5", str(caught.exception))

        alias_reverse = '''A voucher has a code (text).
To burn a voucher:
  Let copy be the voucher.
  Remove copy.
  Say the voucher's code.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(alias_reverse)
        self.assertIn('"voucher"', str(caught.exception))
        self.assertIn("line 4", str(caught.exception))
        self.assertIn("line 5", str(caught.exception))

        via_verb = '''A voucher has a code (text).
To destroy a voucher:
  Remove the voucher.
To burn a voucher:
  Destroy the voucher.
  Say the voucher's code.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(via_verb)
        self.assertIn('"voucher"', str(caught.exception))
        self.assertIn('by "destroy"', str(caught.exception))
        self.assertIn("line 5", str(caught.exception))
        self.assertIn("line 6", str(caught.exception))

        both_branches = '''A voucher has a code (text).
To burn either a voucher with a flag (number):
  If flag is 1:
    Remove the voucher.
  Otherwise:
    Remove the voucher.
  Say the voucher's code.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(both_branches)
        self.assertIn('"voucher"', str(caught.exception))
        self.assertIn("line 7", str(caught.exception))

    def test_possible_remove_is_not_refused_at_compile_time_and_keeps_runtime_check(self):
        one_branch = '''A voucher has a code (text).
To maybe burn a voucher with a flag (number):
  If flag is 1:
    Remove the voucher.
  Say the voucher's code.
There is a voucher called V whose code is "X".
Maybe burn V with 0.
'''
        out = []
        compile_source(one_branch).run(out=out.append)
        self.assertEqual(out, ["X"])

        one_branch_fail_at_run = '''A voucher has a code (text).
To maybe burn a voucher with a flag (number):
  If flag is 1:
    Remove the voucher.
  Say the voucher's code.
There is a voucher called V whose code is "X".
Maybe burn V with 1.
'''
        prog = compile_source(one_branch_fail_at_run)
        with self.assertRaises(EnglishError) as caught:
            prog.run(out=lambda _: None)
        self.assertEqual(caught.exception.stage, "run")

        maybe_verb = '''A voucher has a code (text).
To maybe destroy a voucher with a flag (number):
  If flag is 1:
    Remove the voucher.
To burn a voucher with a flag (number):
  Maybe destroy the voucher with flag.
  Say the voucher's code.
There is a voucher called V whose code is "X".
Burn V with 0.
'''
        out = []
        compile_source(maybe_verb).run(out=out.append)
        self.assertEqual(out, ["X"])

        reassigned_alias = '''A voucher has a code (text).
To swap a first (voucher) with a second (voucher):
  Let cur be the first.
  Remove the first.
  Set cur to the second.
  Say cur's code.
There is a voucher called V1 whose code is "A".
There is a voucher called V2 whose code is "B".
Swap V1 with V2.
'''
        out = []
        compile_source(reassigned_alias).run(out=out.append)
        self.assertEqual(out, ["B"])

        removed_then_stopped = '''A voucher has a code (text).
To check a voucher with a flag (number):
  If flag is 1:
    Remove the voucher.
    Stop.
  Say the voucher's code.
There is a voucher called V whose code is "X".
Check V with 0.
'''
        out = []
        compile_source(removed_then_stopped).run(out=out.append)
        self.assertEqual(out, ["X"])

    def test_inline_nested_tagged_union_and_returned_single_use_values_are_checked(self):
        pure_token = TOKEN + '''
To peek at a prescription (prescription token):
  Say "Peek {the prescription's medicine}.".
'''
        for source in (
            pure_token + '''
Say (a prescription token whose patient code is "P-1", whose medicine is "A")'s medicine.
''',
            pure_token + '''
Peek at (a prescription token whose patient code is "P-1", whose medicine is "A").
''',
            TOKEN + '''
A wrapper is a single-use record with an inner (prescription token).
''',
            TOKEN + '''
A box is one of:
  empty.
  full with a tok (prescription token).
''',
            TOKEN + '''
To work out the minted (prescription token) of a n (number):
  The answer is a prescription token whose patient code is "P-1", whose medicine is "A".
Say (the minted of 1)'s medicine.
''',
            TOKEN + '''
To mint a n (number), giving (prescription token):
  The answer is a prescription token whose patient code is "P-1", whose medicine is "A".
Mint 1 and let rx be the result.
Say "leaked".
''',
            TOKEN + '''
To mint a n (number), giving (prescription token):
  The answer is a prescription token whose patient code is "P-1", whose medicine is "A".
Mint 1 and let rx be the result.
Dispense rx.
Cancel rx.
''',
            TOKEN + '''
To mint a n (number), giving (prescription token):
  The answer is a prescription token whose patient code is "P-1", whose medicine is "A".
Let f (verb taking (number), giving (prescription token)) be the verb mint.
Perform f with 1 and let rx be the result.
Say "leaked".
''',
        ):
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertNotIn("fixed form", caught.exception.render())
            self.assertTrue(caught.exception.hint)

        valid_mint = TOKEN + '''
To mint a n (number), giving (prescription token):
  The answer is a prescription token whose patient code is "P-1", whose medicine is "A".
Mint 1 and let rx be the result.
Dispense rx.
'''
        out = []
        compile_source(valid_mint).run(out=out.append)
        self.assertEqual(out, ["Dispensing A."])

    def test_try_retries_consider_suppose_find_reactions_and_strands_enforce_single_use(self):
        pure_token = TOKEN + '''
To pure spend a prescription (consuming prescription token):
  Let m be the prescription's medicine.
'''
        for source in (
            pure_token + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Try up to 3 times:
  Pure spend rx.
If that fails:
  Pure spend rx.
''',
            pure_token + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Try:
  Pure spend rx.
  Fail because "boom".
If that fails:
  Say "recovered".
Dispense rx.
''',
            'EnglishScript 1.12.\n' + pure_token + '''
Let score be 0.
Consider these possibilities:
  Possibility "One":
    Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
    Set score to 1.
Carry out the possibility with the smallest score.
''',
            'EnglishScript 1.12.\n' + pure_token + '''
Let score be 0.
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Consider these possibilities:
  Possibility "One":
    Set score to 1.
    Pure spend rx.
  Possibility "Two":
    Set score to 2.
    Pure spend rx.
Carry out the possibility with the smallest score.
Dispense rx.
''',
            'EnglishScript 1.12.\n' + pure_token + '''
Suppose:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Pure spend rx.
  Pure spend rx.
''',
            TOKEN + '''
Find a x (whole number between 1 and 2) where:
  x is 99.
If none exists:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
  Cancel rx.
''',
            TOKEN + '''
A lamp has a label (text).
A lamp can be lit.
There is a lamp called Desk whose label is "Desk".
Whenever a lamp becomes lit:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
  Cancel rx.
Now Desk is lit.
''',
            TOKEN + '''
A lamp has a label (text).
A lamp can be lit.
There is a lamp called Desk whose label is "Desk".
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Whenever a lamp becomes lit:
  Dispense rx.
Now Desk is lit.
Dispense rx.
''',
            TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Dispense rx.
Meanwhile:
  Cancel rx.
''',
            TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Dispense rx.
Let nums be a list of 1 and 2.
For each n in nums at the same time:
  Cancel rx.
''',
            TOKEN + '''
Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
Dispense rx.
Whichever finishes first:
  Cancel rx.
  Say "other".
''',
            TOKEN + '''
Let ticks be 0.
Every 1 second until ticks is 2:
  Add 1 to ticks.
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
  Cancel rx.
''',
            TOKEN + '''
Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
  Cancel rx.
''',
        ):
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertNotIn("fixed form", caught.exception.render())
            self.assertTrue(caught.exception.hint)

    def test_valid_structured_english_loop_cleanup_and_safe_remove_patterns_are_accepted(self):
        structured_start = 'Use structured English.\n' + TOKEN + '''
When the program starts:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Dispense rx.
'''
        out = []
        compile_source(structured_start).run(out=out.append)
        self.assertEqual(out, ["Dispensing A."])

        loop_cleanup = TOKEN + '''
Repeat 2 times:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Before leaving:
    Cancel rx.
  Say rx's medicine.
'''
        out = []
        compile_source(loop_cleanup).run(out=out.append)
        self.assertEqual(out, ["A", "Cancelled A.", "A", "Cancelled A."])

        loop_cleanup_stop = TOKEN + '''
Repeat 2 times:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Before leaving:
    Cancel rx.
  If 1 is 1:
    Stop repeating.
'''
        out = []
        compile_source(loop_cleanup_stop).run(out=out.append)
        self.assertEqual(out, ["Cancelled A."])

        remove_then_say_and_compare = '''A dragon has an age (number).
To note a dragon:
  Say "Gone: {the dragon}.".
To retire a dragon against an other (dragon):
  Remove the dragon.
  Say "Retired {the dragon}.".
  Note the dragon.
  If the dragon is the other:
    Say "same".
  Try:
    Say the dragon's age.
  If that fails because of a removed thing:
    Say "caught".
There is a dragon called Norbert whose age is 2.
Retire Norbert against Norbert.
'''
        out = []
        compile_source(remove_then_say_and_compare).run(out=out.append)
        self.assertEqual(out, ["Retired Norbert.", "Gone: Norbert.", "same", "caught"])

        remove_and_recreate = '''A voucher has a code (text).
There is a voucher called V whose code is "old".
To remake:
  Remove V.
  There is a new voucher called "V" whose code is "new".
  Let fresh be the voucher called "V".
  If fresh is not nothing:
    Say fresh's code.
Remake.
'''
        out = []
        compile_source(remove_and_recreate).run(out=out.append)
        self.assertEqual(out, ["new"])

        rollback_try_and_suppose = '''EnglishScript 1.12.
A voucher has a code (text).
To destroy a voucher:
  Remove the voucher.
To attempt a voucher:
  Suppose:
    Destroy the voucher.
  Try:
    Destroy the voucher.
    Fail because "rollback".
  If that fails:
    Say the voucher's code.
  Say the voucher's code.
There is a voucher called V whose code is "X".
Attempt V.
'''
        out = []
        compile_source(rollback_try_and_suppose).run(out=out.append)
        self.assertEqual(out, ["X", "X"])

        snapshot_restore = '''Use structured English.
A voucher has a code (text).
There is a voucher called V whose code is "X".
Let saved be a snapshot of the world.
Remove V.
Restore the world to saved.
Say V's code.
'''
        out = []
        compile_source(snapshot_restore).run(out=out.append)
        self.assertEqual(out, ["X"])

    def test_messages_use_plain_english_hints_and_fitting_rules(self):
        unconsumed = TOKEN + '''
To check:
  Let rx be a prescription token whose patient code is "P-1", whose medicine is "A".
  Say rx's medicine.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(unconsumed)
        formatted = caught.exception.render()
        self.assertNotIn("value(s)", formatted)
        self.assertNotIn("fixed form", formatted)
        self.assertTrue(caught.exception.hint)
        self.assertEqual(caught.exception.key, "fit")

        removed_use = '''A voucher has a code (text).
To burn a voucher:
  Remove the voucher.
  Say the voucher's code.
'''
        with self.assertRaises(EnglishError) as caught_rem:
            compile_source(removed_use)
        formatted_rem = caught_rem.exception.render()
        self.assertNotIn("fixed form", formatted_rem)
        self.assertNotIn("While running", formatted_rem)
        self.assertIn("a removed thing cannot be used", formatted_rem)
        self.assertTrue(caught_rem.exception.hint)
        self.assertEqual(caught_rem.exception.key, "removed")


if __name__ == "__main__":
    unittest.main()
