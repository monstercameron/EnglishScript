import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_proof_fails,
    assert_proves,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TestFeat12VerbsReturningWorkedOutContractsAndFirstClass(unittest.TestCase):
    def test_multi_word_verbs_fixed_the_tail_and_preposition_order(self):
        source = '''
A knight has a purse (money).
There is a knight called Gawain whose purse is $100.
There is a knight called Robin whose purse is $20.

To hand over an amount (money) from a giver (knight) to a taker (knight):
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.

To draw the battle screen:
  Say "BATTLE".

Hand over $30 from Gawain to Robin.
Hand over $5 to Gawain from Robin.
Draw the battle screen.
Say "{Gawain's purse}/{Robin's purse}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["BATTLE", "$75/$45"])

    def test_multi_shape_overloading_and_same_preposition_collision_refused(self):
        source = '''
A knight has a purse (money).
A dragon has an age (number).
There is a knight called Gawain whose purse is $10.
There is a dragon called Smaug whose age is 700.

To dispatch:
  Say "none".
To dispatch a knight against a dragon:
  Say "{the knight} vs {the dragon}".
To dispatch a message (text) to a knight:
  Say "{the message}->{the knight}".

Dispatch.
Dispatch Gawain against Smaug.
Dispatch "Alert" to Gawain.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["none", "Gawain vs Smaug", "Alert->Gawain"])

        assert_refused(
            self,
            '''
A knight has a purse (money).
A dragon has an age (number).
To greet a knight:
  Say the knight.
To greet a dragon:
  Say the dragon.
''',
        )
        assert_refused(
            self,
            '''
To send a msg (text) to a dest (text):
  Say the msg.
To send a num (number) to a place (number):
  Say the num.
''',
        )

    def test_role_immutability_and_lexical_scoping(self):
        assert_refused(
            self,
            '''
To bump a count (number):
  Set the count to 5.
Bump 1.
''',
        )
        assert_refused(
            self,
            '''
To peek:
  Say secret.
To caller:
  Let secret be 9.
  Peek.
Caller.
''',
        )
        source = '''
Let global score be 10.
To report score:
  Say global score.
To caller:
  Let local score be 99.
  Add local score to global score.
  Report score.
Caller.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["109"])

    def test_returning_verbs_all_call_forms_and_choose_answer(self):
        source = '''
A grade is one of low, mid or high.
Let seq be 0.

To next rank for a score (number), giving (grade):
  Add 1 to seq.
  Choose the answer by the score:
    For less than 50, use low.
    For 50 to 79, use mid.
    Otherwise, use high.

Next rank for 30 and let the first (grade) be the result.
Next rank for 65 and set first to the result.
Next rank for 95 and ignore the result.
Say "{first}:{seq}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["mid:3"])

    def test_returning_verb_refusals(self):
        assert_refused(
            self,
            '''
To roll, giving (number):
  The answer is 6.
Roll.
''',
        )
        assert_refused(
            self,
            '''
To roll, giving (number):
  Stop.
''',
        )
        assert_refused(
            self,
            '''
To roll a n (number), giving (number):
  If the n is more than 0:
    The answer is the n.
''',
        )
        assert_refused(
            self,
            '''
To wave:
  Say "hi".
Wave and let x be the result.
''',
        )
        assert_refused(
            self,
            '''
To wave:
  Say "hi".
Wave and ignore the result.
''',
        )

    def test_worked_out_values_local_mutables_and_choose_answer(self):
        source = '''
A mood is one of calm, wary or fierce.

To work out the mood score (number) for a m (mood):
  Choose the answer by the m:
    For calm, use 1.
    For wary, use 2.
    For fierce, use 3.

To work out the weighted sum (number) from a start (number) to a finish (number):
  Let acc be 0.
  Let cur be the start.
  Let scratch be an empty list of numbers.
  While cur is at most the finish:
    Add cur to scratch.
    Add cur to acc.
    Add 1 to cur.
  The answer is acc + (the number of items in scratch).

Say the mood score for wary.
Say the weighted sum from 1 to 4.
Say the weighted sum to 3 from (1 + 1).
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["2", "14", "7"])

    def test_worked_out_value_purity_refusals(self):
        assert_refused(
            self,
            '''
Let ext be 0.
To work out the bad (number):
  Set ext to 1.
  The answer is ext.
''',
        )
        assert_refused(
            self,
            '''
A knight has a purse (money).
A knight can be sworn.
There is a knight called Robin whose purse is $10.
To work out the bad (number):
  Now Robin is sworn.
  The answer is 1.
''',
        )
        assert_refused(
            self,
            '''
Let ext list be an empty list of numbers.
To work out the bad (number):
  Add 1 to ext list.
  The answer is 1.
''',
        )
        assert_refused(
            self,
            '''
A knight has a purse (money).
There is a knight called Robin whose purse is $10.
To work out the bad (number):
  Remove Robin.
  The answer is 1.
''',
        )
        assert_refused(
            self,
            '''
To cheer:
  Say "hi".
To work out the bad (number):
  Cheer.
  The answer is 1.
''',
        )
        assert_refused(
            self,
            '''
To work out the bad (text):
  Ask "Name?" and let reply (text) be the reply.
  The answer is reply.
''',
        )
        assert_refused(
            self,
            '''
To work out the bad (number):
  Write "x" to the file "out.txt".
  The answer is 1.
''',
        )
        assert_refused(
            self,
            '''
Use the random library.
To work out the bad (number):
  Draw a whole number from 1 to 6 and let r be the result.
  The answer is r.
''',
        )
        assert_refused(
            self,
            '''
To work out the missing (number) for a n (number):
  If the n is more than 0:
    The answer is the n.
''',
        )

    def test_direct_and_mutual_recursion_and_top_level_forward_refusal(self):
        source = '''
To countdown a n (number):
  If the n is more than 0:
    Say "D{the n}".
    Countdown the n - 1.

To step left a n (number):
  If the n is more than 0:
    Say "A{the n}".
    Step right the n - 1.

To step right a n (number):
  If the n is more than 0:
    Say "B{the n}".
    Step left the n - 1.

To work out the fact (number) of a n (number):
  If the n is at most 1:
    The answer is 1.
  The answer is the n * (the fact of (the n - 1)).

To work out the even check (yes or no) of a n (number):
  If the n is 0:
    The answer is yes.
  The answer is the odd check of (the n - 1).

To work out the odd check (yes or no) of a n (number):
  If the n is 0:
    The answer is no.
  The answer is the even check of (the n - 1).

Countdown 2.
Step left 3.
Say "{the fact of 5}|{the even check of 4}|{the odd check of 4}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["D2", "D1", "A3", "B2", "A1", "120|yes|no"],
        )

        assert_refused(
            self,
            '''
Later.
To later:
  Say "too late".
''',
        )
        assert_refused(
            self,
            '''
Say the future value.
To work out the future value (number):
  The answer is 1.
''',
        )

    def test_recursion_depth_over_200_stops_cleanly(self):
        verb_source = '''
To dive a n (number):
  Dive the n + 1.

Try:
  Dive 1.
If that fails:
  Say "recovered".
'''
        err, out = assert_runtime_error(self, verb_source, "200")
        self.assertFalse(err.recoverable)
        self.assertEqual(out, [])

        workout_source = '''
To work out the abyss (number) of a n (number):
  The answer is the abyss of (the n + 1).

Try:
  Say the abyss of 1.
If that fails:
  Say "recovered".
'''
        err2, out2 = assert_runtime_error(self, workout_source, "200")
        self.assertFalse(err2.recoverable)
        self.assertEqual(out2, [])

        mutual_source = '''
To bounce left a n (number):
  Bounce right the n + 1.
To bounce right a n (number):
  Bounce left the n + 1.

Bounce left 1.
'''
        err3, _ = assert_runtime_error(self, mutual_source, "200")
        self.assertFalse(err3.recoverable)

    def test_behavioral_contract_inline_multiple_providers_and_dispatch(self):
        source = '''
A wallet has a balance (money).
A wallet's balance is never less than $0.

A billing engine must know how to:
  deduct an amount (money) from a wallet, giving (text).
  work out the fee (money) for an amount (money).

A billing engine must promise that:
  For deduct:
    This verb works only when the amount is more than $0.
    This verb produces no external effects.
    This verb changes only the wallet's balance.
    On failure, the wallet's balance stayed the same.
  For the fee:
    This value works only when the amount is at least $0.
    This value never fails.
    By the end, the answer is at least $0.

Flat Billing is a billing engine:
  To deduct a sum (money) from a w (wallet), giving (text):
    This verb works only when the sum is more than $0.
    If the w's balance is less than the sum:
      Fail because "Low funds.".
    Subtract the sum from the w's balance.
    The answer is "FLAT".
  To work out the fee (money) for a sum (money):
    This value works only when the sum is at least $0.
    The answer is $2.

Zero Billing is a billing engine:
  To deduct a sum (money) from a w (wallet), giving (text):
    This verb works only when the sum is more than $0.
    If the w's balance is less than the sum:
      Fail because "Low funds.".
    Subtract the sum from the w's balance.
    The answer is "ZERO".
  To work out the fee (money) for a sum (money):
    This value works only when the sum is at least $0.
    The answer is $0.

To run billing with an engine (billing engine) on a w (wallet) for a sum (money), giving (text):
  This verb works only when the sum is more than $0.
  This verb produces no external effects.
  Let f be the engine's fee for the sum.
  In every case, f is at least $0.
  In the engine, deduct the sum from the w and let tag be the result.
  The answer is "{tag}:{f}".

There is a wallet called Main whose balance is $50.
Let engines be a list of Flat Billing and Zero Billing.
Say "count={the number of items in engines}".
Run billing with Flat Billing on Main for $10 and let res1 be the result.
Say res1.
Run billing with Zero Billing on Main for $10 and let res2 be the result.
Say res2.
Say Main's balance.
'''
        assert_clean_lint(self, source)
        assert_proves(self, source)
        self.assertEqual(run_output(source), ["count=2", "FLAT:$2", "ZERO:$0", "$30"])

    def test_behavioral_contract_refusals_missing_and_wrong_types(self):
        assert_refused(
            self,
            '''
A notifier must know how to:
  alert a message (text).
  work out the prefix (text).

Missing Alert is a notifier:
  To work out the prefix (text):
    The answer is "P".
''',
        )
        assert_refused(
            self,
            '''
A notifier must know how to:
  alert a message (text).
  work out the prefix (text).

Wrong Type is a notifier:
  To alert a count (number):
    Say count.
  To work out the prefix (text):
    The answer is "P".
''',
        )
        assert_refused(
            self,
            '''
A scorer must know how to:
  work out the rating (number) for a count (number).

Wrong Return is a scorer:
  To work out the rating (text) for a count (number):
    The answer is "high".
''',
        )

    def test_behavioral_contract_refusals_precondition_totality_postcondition_and_effects(self):
        assert_refused(
            self,
            '''
A scorer must know how to:
  work out the rating (number) for a count (number).

A scorer must promise that:
  For the rating:
    This value works only when the count is at least 0.
    By the end, the answer is at least 0.

Stricter is a scorer:
  To work out the rating (number) for a count (number):
    This value works only when the count is at least 5.
    The answer is the count.
''',
        )
        assert_refused(
            self,
            '''
A divider must know how to:
  work out the share (number) for a denom (number).

A divider must promise that:
  For the share:
    This value never fails.

Risky Divider is a divider:
  To work out the share (number) for a denom (number):
    The answer is 10 / the denom.
''',
        )
        assert_refused(
            self,
            '''
A scorer must know how to:
  work out the rating (number) for a count (number).

A scorer must promise that:
  For the rating:
    By the end, the answer is at least 10.

Weak Scorer is a scorer:
  To work out the rating (number) for a count (number):
    The answer is the count.
''',
        )
        assert_refused(
            self,
            '''
A silent engine must know how to:
  run a tag (text).

A silent engine must promise that:
  For run:
    This verb produces no external effects.

Loud Engine is a silent engine:
  To run a tag (text):
    Say the tag.
''',
        )
        assert_refused(
            self,
            '''
Let tally be 0.

A pure engine must know how to:
  touch a count (number).

A pure engine must promise that:
  For touch:
    This verb changes nothing.

Leaky Engine is a pure engine:
  To touch a count (number):
    Add the count to tally.
''',
        )

    def test_first_class_verbs_perform_and_result_of(self):
        source = '''
Let log be an empty list of text.

To record a tag (text):
  Add tag to log.

To double a n (number), giving (number):
  The answer is the n * 2.

To work out the triple (number) of a n (number):
  The answer is the n * 3.

To invoke a fn (pure verb taking (number), giving (number)) on a v (number), giving (number):
  The answer is the result of the fn with the v.

Let rec (verb taking (text)) be the verb record.
Perform rec with "one".
Perform rec with "two".

Let dbl (verb taking (number), giving (number)) be the verb double.
Perform dbl with 6 and let p1 be the result.

Invoke (the verb double) on 4 and let p2 be the result.
Invoke (the worked-out value triple) on 4 and let p3 be the result.
Let joined log be log joined with ",".
Say "{joined log}|{p1}|{p2}|{p3}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["one,two|12|8|12"])

    def test_first_class_transforms_and_filtering_on_list_and_set(self):
        source = '''
To square a n (number), giving (number):
  The answer is the n * the n.

To work out the bump one (number) of a n (number):
  The answer is the n + 1.

To work out the big enough (yes or no) of a n (number):
  The answer is whether the n is at least 10.

To check even a n (number), giving (yes or no):
  The answer is whether the n is divisible by 2.

Let nums be a list of 2, 3 and 5.
Let sq be nums transformed by (the verb square).
Let bumped be sq transformed by (the worked-out value bump one).
Let large be bumped kept by (the worked-out value big enough).

Let num bag be a set of 1, 2, 3 and 4.
Let evens be num bag kept by (the verb check even).

Let empty nums be an empty list of numbers.
Let empty sq be empty nums transformed by (the verb square).

Say (sq joined with ",").
Say (bumped joined with ",").
Say (large joined with ",").
Say ((evens in order) joined with ",").
Say (the number of items in empty sq).
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["4,9,25", "5,10,26", "10,26", "2,4", "0"])

    def test_first_class_effect_bounds_valid_and_refused(self):
        valid_source = '''
Let total be 0.

To bump a n (number), giving (number):
  Add the n to total.
  The answer is total.

Let safe bump (verb taking (number), giving (number) with no external effects) be the verb bump.
Perform safe bump with 5 and let res be the result.
Say res.
'''
        assert_clean_lint(self, valid_source)
        self.assertEqual(run_output(valid_source), ["5"])

        assert_refused(
            self,
            '''
To chat a msg (text):
  Say the msg.
Let fn (verb taking (text) with no external effects) be the verb chat.
''',
        )
        assert_refused(
            self,
            '''
To ask ai a q (text), giving (text):
  Ask the model the q and let r (text) be the reply.
  The answer is r.
Let fn (verb taking (text), giving (text) asking no model) be the verb ask ai.
''',
        )
        assert_refused(
            self,
            '''
To save note a txt (text):
  Write the txt to the file "note.txt".
Let fn (verb taking (text) writing no files) be the verb save note.
''',
        )
        assert_refused(
            self,
            '''
Let count be 0.
To impure double a n (number), giving (number):
  Add 1 to count.
  The answer is the n * 2.
Let nums be a list of 1 and 2.
Let out be nums transformed by (the verb impure double).
''',
        )
        assert_refused(
            self,
            '''
Let count be 0.
To impure pred a n (number), giving (yes or no):
  Add 1 to count.
  The answer is whether the n is more than 0.
Let nums be a list of 1 and 2.
Let out be nums kept by (the verb impure pred).
''',
        )

    def test_first_class_zero_arg_and_multi_arg_verbs(self):
        source = '''
To greet:
  Say "hi".

To work out the constant (number):
  The answer is 42.

To format a label (text) with a count (number), giving (text):
  The answer is "{the label}={the count}".

Let g (verb taking nothing) be the verb greet.
Perform g.

Let c (pure verb taking nothing, giving (number)) be the worked-out value constant.
Say (the result of c).

Let fmt (pure verb taking (text) and (number), giving (text)) be the verb format.
Say (the result of fmt with "score" and 9).
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["hi", "42", "score=9"])

    def test_returning_verb_contracts_proved_and_refuted(self):
        good_source = '''
To clamp positive a n (number), giving (number):
  This verb changes nothing.
  By the end, the answer is at least 0.
  If the n is less than 0:
    The answer is 0.
  The answer is the n.

Clamp positive -5 and let v be the result.
In every case, v is at least 0.
Say v.
'''
        assert_proves(self, good_source)
        self.assertEqual(run_output(good_source), ["0"])

        bad_source = '''
To bad clamp a n (number), giving (number):
  By the end, the answer is at least 0.
  The answer is the n - 1.
'''
        assert_proof_fails(self, bad_source, status="fails")

    def test_worked_out_value_name_collision_and_property_ambiguity_refused(self):
        assert_refused(
            self,
            '''
Let score be 5.
To work out the score (number):
  The answer is 10.
''',
        )
        assert_refused(
            self,
            '''
A knight has a rank (number).
There is a knight called Gawain whose rank is 1.
To review a rank (number):
  Say the rank of Gawain.
''',
        )

    def test_contract_weaker_precondition_stronger_postcondition_and_atomic_allowed(self):
        source = '''
A meter has a reading (number).

A sensor must know how to:
  bump a meter by an amount (number), giving (number).

A sensor must promise that:
  For bump:
    This verb works only when the amount is at least 10.
    This verb produces no external effects.
    This verb changes only the meter's reading.
    By the end, the answer is at least 10.

Generous Sensor is a sensor:
  To bump a m (meter) by a delta (number), giving (number):
    This verb works only when the delta is at least 0.
    This verb produces no external effects.
    This verb changes only the m's reading.
    Add the delta to the m's reading.
    The answer is the delta + 20.

To apply atomically with a s (sensor) on a m (meter), giving (number):
  Together as one change:
    In the s, bump the m by 12 and let out be the result.
    The answer is out.

There is a meter called M1 whose reading is 5.
Apply atomically with Generous Sensor on M1 and let res be the result.
Say "{res}|{M1's reading}".
'''
        assert_clean_lint(self, source)
        assert_proves(self, source)
        self.assertEqual(run_output(source), ["32|17"])

    def test_first_class_impure_result_of_and_overloaded_verb_refusals(self):
        assert_refused(
            self,
            '''
Let tally be 0.
To bump a n (number), giving (number):
  Add 1 to tally.
  The answer is the n + tally.
Let fn (verb taking (number), giving (number)) be the verb bump.
Say (the result of fn with 5).
''',
        )
        assert_refused(
            self,
            '''
To greet:
  Say "hi".
To greet a name (text):
  Say the name.
Let fn (verb taking nothing) be the verb greet.
''',
        )
        assert_refused(
            self,
            '''
Use the web library.
To fetch a site (text), giving (text):
  Ask the web for the site and let r (text) be the reply.
  The answer is r.
Let fn (verb taking (text), giving (text) using no network) be the verb fetch.
''',
        )


if __name__ == "__main__":
    unittest.main()
