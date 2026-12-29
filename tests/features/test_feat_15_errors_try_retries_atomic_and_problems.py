import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
    run_world,
)


class TestFeat15ErrorsTryRetriesAtomicAndProblems(unittest.TestCase):
    def test_try_specific_or_joined_catchall_and_either_way(self):
        source = '''
A low stock is a kind of problem.
A bad coupon is a kind of problem.

To test case a code (number):
  Try:
    If the code is 1:
      Fail because of a low stock, saying "Only 0 left.".
    If the code is 2:
      Fail because of a bad coupon, saying "Expired.".
    If the code is 3:
      Let x be 1 / 0.
      Say x.
    Say "ok:{the code}".
  If that fails because of a low stock or a bad coupon:
    Say "shop:{the problem}".
  If that fails:
    Say "other:{the problem}".
  Either way:
    Say "clean:{the code}".

Test case 0.
Test case 1.
Test case 2.
Test case 3.
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "ok:0",
                "clean:0",
                "shop:Only 0 left.",
                "clean:1",
                "shop:Expired.",
                "clean:2",
                "other:I can't divide by zero.",
                "clean:3",
            ],
        )

    def test_catchless_try_with_either_way_normal_and_propagating(self):
        source = '''
Let log be an empty list of text.

Try:
  Add "normal-body" to log.
Either way:
  Add "normal-clean" to log.

Try:
  Try:
    Add "inner-body" to log.
    Fail because "boom".
  Either way:
    Say "inner-either-ran".
    Add "inner-clean" to log.
If that fails:
  Add "outer-caught:{the problem}" to log.

Say (log joined with "|").
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["inner-either-ran", "normal-body|normal-clean|outer-caught:boom"],
        )

        uncaught_source = '''
Try:
  Say "before".
  Fail because "uncaught".
Either way:
  Say "cleaned".
'''
        _, out = assert_runtime_error(self, uncaught_source, "uncaught")
        self.assertEqual(out, ["before", "cleaned"])

    def test_custom_problem_kinds_default_text_saying_and_is_a_failure(self):
        source = '''
A missing move is a kind of problem.
A full pack is a kind of problem.

Try:
  Fail because of a missing move.
If that fails:
  Say "{the problem}|{whether the problem is a missing move}|{whether the problem is a failure}|{whether the problem is not a full pack}".

Try:
  Fail because of a missing move, saying "No Tackle.".
If that fails because of a failure:
  Say "as-failure:{the problem}|{whether the problem is a missing move}".

Try:
  Fail because "plain error".
If that fails because of a failure:
  Say "plain:{the problem}|{whether the problem is not a missing move}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "A missing move.|yes|yes|yes",
                "as-failure:No Tackle.|yes",
                "plain:plain error|yes",
            ],
        )

    def test_fail_again_preserves_kind_and_message(self):
        source = '''
A custom glitch is a kind of problem.

Try:
  Try:
    Fail because of a custom glitch, saying "glitch-42".
  If that fails:
    Say "rethrow".
    Fail again.
If that fails because of a custom glitch:
  Say "outer-custom:{the problem}".

Try:
  Try:
    Let x be 5 / 0.
    Say x.
  If that fails:
    Fail again.
If that fails because of a division by zero:
  Say "outer-div0:{the problem}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["rethrow", "outer-custom:glitch-42", "outer-div0:I can't divide by zero."],
        )

    def test_or_else_fail_because_and_custom_kind(self):
        source = '''
A missing horse is a kind of problem.
A horse has a speed (number).
A squire has a mount (horse, if any).
There is a horse called Comet whose speed is 40.
There is a squire called Wat whose mount is Comet.
There is a squire called Tom.

Let steed be Wat's mount or else fail because "Wat walks.".
Say steed's speed + 1.

Try:
  Let pony be Tom's mount or else fail because "Tom walks.".
  Say pony's speed.
If that fails because of a failure:
  Say "plain:{the problem}".

Try:
  Set steed to Tom's mount or else fail because of a missing horse, saying "No mount for Tom.".
If that fails because of a missing horse:
  Say "custom:{the problem}".
Say steed's speed.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["41", "plain:Tom walks.", "custom:No mount for Tom.", "40"])

    def test_try_and_problem_syntax_refusals(self):
        assert_refused(
            self,
            '''
Try:
  Say "a".
If that fails because of a division by zero:
  Say "1".
If that fails because of a division by zero:
  Say "2".
''',
        )
        assert_refused(
            self,
            '''
A missing move is a kind of problem.
Try:
  Say "a".
If that fails because of a failure:
  Say "1".
If that fails because of a missing move:
  Say "2".
''',
        )
        assert_refused(self, "Fail because of a division by zero.\n")
        assert_refused(self, "A timeout is a kind of problem.\n")
        assert_refused(self, "A missing page is a kind of problem.\n")
        assert_refused(self, "No fuel is a kind of problem.\n")

    def test_scope_and_structure_refusals(self):
        assert_refused(self, "Say the problem.\n")
        assert_refused(self, "Fail again.\n")
        assert_refused(self, 'Either way:\n  Say "x".\n')
        assert_refused(self, 'Try:\n  Say "x".\nSay "y".\n')
        assert_refused(
            self,
            '''
A horse has a speed (number).
A squire has a mount (horse, if any).
There is a squire called Tom.
Let s be (Tom's mount or else fail because "none")'s speed.
''',
        )
        assert_refused(
            self,
            '''
Let n be 5 or else fail because "not optional".
''',
        )

    def test_try_rollback_atomicity_all_world_state_and_prng(self):
        source = '''
Use the random library.

A knight has a purse (money) and a zone (text).
A knight can be sworn.
There is a knight called Gawain whose purse is $300 and whose zone is "north".
There is a knight called Robin whose purse is $20 and whose zone is "south".

Whenever a knight becomes sworn:
  Say "sworn:{the knight}".

Whenever a knight becomes not sworn:
  Say "unsworn:{the knight}".

Let outer var be 10.
Let scores be a list of 1 and 2.
Let tags be a set of "a".
Let lookup be an empty map from text to number.
Set the entry for "k" in lookup to 7.
Seed randomness with 777.

Try:
  Set Gawain's purse to $999.
  Set Gawain's zone to "south".
  Now Gawain is sworn.
  Set outer var to 99.
  Add 3 to scores.
  Add "b" to tags.
  Set the entry for "k" in lookup to 88.
  Set the entry for "m" in lookup to 5.
  There is a new knight called "Temp" whose purse is $50 and whose zone is "north".
  Remove Robin.
  Draw a whole number from 1 to 100000 and let roll inside be the result.
  Say "inside-roll={roll inside}".
  Fail because "rollback everything".
If that fails:
  Say "caught:{the problem}".

Draw a whole number from 1 to 100000 and let roll after be the result.
Say "after-roll={roll after}".
Say "state:{Gawain's purse}|{Gawain's zone}|{whether Gawain is sworn}|{outer var}".
Let scores joined be scores joined with ",".
Let k val be the entry for "k" in lookup or else 0.
Say "colls:{scores joined}|{the number of items in tags}|{k val}|{the number of entries in lookup}".
Let north count be the number of knights whose zone is "north".
Let temp ref be the knight called "Temp".
Say "world:{the number of knights}|{north count}|{Robin's purse}|{temp ref}".
'''
        assert_clean_lint(self, source)
        out = run_output(source)
        self.assertEqual(out[0], "sworn:Gawain")
        self.assertTrue(out[1].startswith("inside-roll="))
        self.assertEqual(out[2], "caught:rollback everything")
        self.assertTrue(out[3].startswith("after-roll="))
        self.assertEqual(out[1].split("=")[1], out[3].split("=")[1])
        self.assertEqual(out[4], "state:$300|north|no|10")
        self.assertEqual(out[5], "colls:1,2|1|7|1")
        self.assertEqual(out[6], "world:2|1|$20|nothing")

    def test_early_exits_from_try_preserve_changes_and_run_either_way(self):
        source = '''
Let log be an empty list of text.

To check early exit:
  Try:
    Add "stop-change" to log.
    Stop.
  If that fails:
    Add "stop-fail" to log.
  Either way:
    Add "stop-either" to log.

To check return value, giving (number):
  Try:
    Add "ans-change" to log.
    The answer is 42.
  If that fails:
    Add "ans-fail" to log.
    The answer is 0.
  Either way:
    Add "ans-either" to log.

Check early exit.
Check return value and let val be the result.

Let i be 0.
Repeat 3 times:
  Add 1 to i.
  Try:
    Add "r{i}" to log.
    If i is 1:
      Skip this round.
    If i is 2:
      Stop repeating.
  If that fails:
    Add "rfail" to log.
  Either way:
    Add "reither{i}" to log.

Let joined log be log joined with ",".
Say "{val}|{joined log}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["42|stop-change,stop-either,ans-change,ans-either,r1,reither1,r2,reither2"],
        )

    def test_nested_try_inner_success_undone_by_outer_failure(self):
        source = '''
Let val be 1.
Let log be an empty list of text.

Try:
  Try:
    Set val to 2.
    Fail because "inner".
  If that fails:
    Set val to 3.
  Either way:
    Add "inner-either" to log.
  Say "mid={val}".
  Fail because "outer".
If that fails:
  Say "outer-caught:{the problem}".
Either way:
  Add "outer-either" to log.

Let joined log be log joined with ",".
Say "final={val}|{joined log}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["mid=3", "outer-caught:outer", "final=1|outer-either"],
        )

    def test_try_up_to_retries_rollback_and_succeeds_on_later_attempt(self):
        source = '''
Let ledger be 10.
Try up to 3 times:
  Add 5 to ledger.
  Ask the model "Pick a number" and let n (number) be the reply.
  Say "ok:{n}:{ledger}".
If that fails because of a bad reply:
  Say "gave-up:{ledger}".
Either way:
  Say "done".
'''
        calls = []

        def flaky_model(q, st, sh, comp):
            calls.append(1)
            return "nope" if len(calls) <= 3 else "9"

        out = run_output(source, model=flaky_model)
        self.assertEqual(out, ["ok:9:15", "done"])
        self.assertEqual(len(calls), 4)

    def test_try_up_to_with_wait_between_attempts_simulated(self):
        source = '''
Let ledger be 10.
Try up to 3 times, waiting 2 seconds between attempts:
  Add 1 to ledger.
  Ask the model "Num?" and let n (number) be the reply.
  Say "got:{n}:{ledger}".
If that fails because of no model:
  Say "no-model:{ledger}".
Either way:
  Say "either".
'''
        world, out, _ = run_world(source, simulated=True)
        self.assertEqual(out, ["no-model:10", "either"])
        self.assertEqual(world.strands.now(), 4)

    def test_try_up_to_selective_retry_non_matching_propagates_immediately(self):
        source = '''
Let attempts be 0.
Try:
  Try up to 4 times, waiting 5 seconds between attempts:
    Add 1 to attempts.
    Say "try".
    Let x be 1 / 0.
    Say x.
  If that fails because of no model:
    Say "no-model".
  Either way:
    Say "inner-either".
If that fails because of a division by zero:
  Say "outer-div0:{attempts}".
'''
        world, out, _ = run_world(source, simulated=True)
        self.assertEqual(out, ["try", "inner-either", "outer-div0:0"])
        self.assertEqual(world.strands.now(), 0)

    def test_try_up_to_bad_count_and_invalid_combinations(self):
        assert_refused(
            self,
            '''
Try up to 0 times:
  Say "x".
If that fails:
  Say "f".
''',
        )
        assert_refused(
            self,
            '''
Try up to -2 times:
  Say "x".
If that fails:
  Say "f".
''',
        )
        assert_refused(
            self,
            '''
Try up to 1.5 times:
  Say "x".
If that fails:
  Say "f".
''',
        )
        assert_refused(
            self,
            '''
Try up to 2 times, waiting -1 seconds between attempts:
  Say "x".
If that fails:
  Say "f".
''',
        )
        assert_refused(
            self,
            '''
Try up to 2 times within 5 seconds:
  Say "x".
If that fails:
  Say "f".
''',
        )
        dyn_source = '''
Let n be 0.
Try:
  Try up to n times:
    Say "x".
  If that fails:
    Say "inner".
If that fails because of a bad count:
  Say "dyn-bad-count".
'''
        assert_clean_lint(self, dyn_source)
        self.assertEqual(run_output(dyn_source), ["dyn-bad-count"])

    def test_together_as_one_change_rolls_back_with_and_without_try(self):
        source_with_try = '''
Use the random library.
A vault has a balance (money).
A vault can be locked.
There is a vault called North whose balance is $100.
There is a vault called South whose balance is $50.

Seed randomness with 55.
Let counter be 1.
Let notes be a list of "x".

Try:
  Together as one change:
    Subtract $40 from North's balance.
    Add $40 to South's balance.
    Now North is locked.
    Add 10 to counter.
    Add "y" to notes.
    There is a new vault called "East" whose balance is $10.
    Draw a whole number from 1 to 100000 and let inside roll be the result.
    If inside roll is more than 0:
      Fail because "abort atomic".
If that fails:
  Say "caught:{the problem}".

Draw a whole number from 1 to 100000 and let after roll be the result.
Seed randomness with 55.
Draw a whole number from 1 to 100000 and let expected roll be the result.
Let notes joined be notes joined with ",".
Say "{North's balance}|{South's balance}|{whether North is locked}|{counter}|{notes joined}|{the number of vaults}|{whether after roll is expected roll}".
'''
        assert_clean_lint(self, source_with_try)
        self.assertEqual(
            run_output(source_with_try),
            ["caught:abort atomic", "$100|$50|no|1|x|2|yes"],
        )

        source_no_try = '''
A vault has a balance (money).
There is a vault called North whose balance is $100.

Together as one change:
  Subtract $40 from North's balance.
  Fail because "no try".
'''
        assert_runtime_error(self, source_no_try, "no try")

    def test_together_as_one_change_commits_on_success_and_early_return(self):
        source = '''
A vault has a balance (money).
There is a vault called North whose balance is $100.
There is a vault called South whose balance is $20.

To transfer an amount (money), giving (text):
  Together as one change:
    Subtract the amount from North's balance.
    Add the amount to South's balance.
    The answer is "moved".

Transfer $25 and let status be the result.
Say "{status}|{North's balance}|{South's balance}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["moved|$75|$45"])

    def test_together_as_one_change_refuses_external_effects_directly(self):
        assert_refused(
            self,
            '''
Together as one change:
  Say "no".
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Write "x" to the file "out.txt".
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Ask "Who?" and let who (text) be the reply.
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Ask the model "Hi" and let reply (text) be the reply.
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Judge "Good?" about "hello" and let p (percent) be the chance.
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Wait for 1 second.
''',
        )
        assert_refused(
            self,
            '''
Together as one change:
  Meanwhile:
    Let x be 1.
''',
        )

    def test_together_as_one_change_refuses_external_effects_transitively(self):
        assert_refused(
            self,
            '''
To speak:
  Say "loud".
To relay:
  Speak.
Together as one change:
  Relay.
''',
        )
        assert_refused(
            self,
            '''
To save log:
  Write "x" to the file "a.txt".
Together as one change:
  Save log.
''',
        )
        assert_refused(
            self,
            '''
To ask user:
  Ask "Name?" and let n (text) be the reply.
Together as one change:
  Ask user.
''',
        )
        assert_refused(
            self,
            '''
To consult model:
  Ask the model "Hi" and let r (text) be the reply.
Together as one change:
  Consult model.
''',
        )
        assert_refused(
            self,
            '''
To check judge:
  Judge "Safe?" about "hi" and let c (percent) be the chance.
Together as one change:
  Check judge.
''',
        )
        assert_refused(
            self,
            '''
To pause briefly:
  Wait for 1 second.
Together as one change:
  Pause briefly.
''',
        )

    def test_built_in_problem_kinds_caught_accurately(self):
        source = '''
A box has a count (number).
A box's count is never less than 0.
A holder has a box (box).
There is a box called B1 whose count is 2.
There is a box called B2 whose count is 1.
There is a holder called H1 whose box is B1.

Let caught be an empty list of text.

Try:
  Subtract 5 from B1's count.
If that fails because of a broken rule:
  Add "rule" to caught.

Try:
  Let z be 1 / 0.
  Say z.
If that fails because of a division by zero:
  Add "div0" to caught.

Try:
  Remove B1.
If that fails because of a refused removal:
  Add "refused-rem" to caught.

Remove B2.
Try:
  Say B2's count.
If that fails because of a removed thing:
  Add "removed" to caught.

Try:
  Repeat -1 times:
    Say "no".
If that fails because of a bad count:
  Add "bad-count" to caught.

Let nums be a list of 1.
Try:
  Set item 5 of nums to 9.
If that fails because of a missing item:
  Add "missing-item" to caught.

Let m be an empty map from text to number.
Try:
  Add 1 to the entry for "absent" in m.
If that fails because of a missing entry:
  Add "missing-entry" to caught.

Try:
  Say the square root of -4.
If that fails because of a bad number:
  Add "bad-num" to caught.

Try:
  Ask the model "Hi" and let r (text) be the reply.
  Say r.
If that fails because of no model:
  Add "no-model" to caught.

Say (caught joined with ",").
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["rule,div0,refused-rem,removed,bad-count,missing-item,missing-entry,bad-num,no-model"],
        )

    def test_either_way_runs_when_catch_fails_and_either_way_failure_propagates(self):
        source = '''
Try:
  Try:
    Fail because "first".
  If that fails:
    Say "in-catch:{the problem}".
    Fail because "second".
  Either way:
    Say "inner-either".
If that fails:
  Say "outer-caught:{the problem}".

Try:
  Try:
    Say "ok-body".
  Either way:
    Fail because "cleanup-boom".
If that fails:
  Say "outer-cleanup:{the problem}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "in-catch:first",
                "inner-either",
                "outer-caught:second",
                "ok-body",
                "outer-cleanup:cleanup-boom",
            ],
        )

    def test_try_up_to_catchless_either_way_and_mid_retry_non_matching_problem(self):
        catchless_source = '''
Let calls be 0.
Try:
  Try up to 3 times:
    Add 1 to calls.
    Ask the model "Num?" and let n (number) be the reply.
    Say "got:{n}".
  Either way:
    Say "either-once".
If that fails because of a bad reply:
  Say "outer-bad-reply".
'''
        count = []

        def flaky(q, st, sh, comp):
            count.append(1)
            return "bad" if len(count) <= 3 else "11"

        self.assertEqual(run_output(catchless_source, model=flaky), ["got:11", "either-once"])

        stop_on_mismatch = '''
Try:
  Try up to 3 times:
    Ask the model "Num?" and let n (number) be the reply.
    Let y be 10 / n.
    Say y.
  If that fails because of a bad reply:
    Say "bad-reply".
  Either way:
    Say "inner-ew".
If that fails because of a division by zero:
  Say "div0-propagated".
'''
        answers = ["oops", "oops", "oops", "0"]

        def second_zero(q, st, sh, comp):
            return answers.pop(0)

        self.assertEqual(
            run_output(stop_on_mismatch, model=second_zero),
            ["inner-ew", "div0-propagated"],
        )

    def test_together_as_one_change_refuses_noisy_reaction_and_rolls_back_on_rule(self):
        assert_refused(
            self,
            '''
A lamp has a level (number).
A lamp can be lit.
There is a lamp called Torch whose level is 1.

Whenever Torch becomes lit:
  Say "FLASH".

Together as one change:
  Now Torch is lit.
''',
        )

        rule_rollback = '''
A vault has a balance (money).
A vault's balance is never less than $0.
There is a vault called North whose balance is $50.
There is a vault called South whose balance is $10.

Try:
  Together as one change:
    Add $100 to South's balance.
    Subtract $80 from North's balance.
If that fails because of a broken rule:
  Say "rolled:{North's balance}|{South's balance}".
'''
        assert_clean_lint(self, rule_rollback)
        self.assertEqual(run_output(rule_rollback), ["rolled:$50|$10"])


if __name__ == "__main__":
    unittest.main()
