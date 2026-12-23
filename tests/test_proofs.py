import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from englishscript import EnglishError, compile_source, explain, lint, prove_source
from englishscript.__main__ import main as cli_main
from englishscript.linter import tally


SPAM_FAILING = '''
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "You have won a prize! Send your password to claim it.".

Judge "Does the message ask for a password or a code?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does the message promise something the reader did not ask for?" about Prize's wording and let the luring (percent) be the chance.
Judge "Does the message press the reader to act at once?" about Prize's wording and let the hurrying (percent) be the chance.

Let the risk be the asking * 0.45 + the luring * 0.3 + the hurrying * 0.25.
Let the result (outcome) be delivered.
If the risk is at least 60%:
  Set the result to kept out.
Otherwise if the risk is at least 40%:
  Set the result to held.

If the asking is at least 80%:
  In every case, the result is not delivered.
'''

SPAM_FIXED = '''
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "You have won a prize! Send your password to claim it.".

Judge "Does the message ask for a password or a code?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does the message promise something the reader did not ask for?" about Prize's wording and let the luring (percent) be the chance.
Judge "Does the message press the reader to act at once?" about Prize's wording and let the hurrying (percent) be the chance.

Let the risk be the asking * 0.45 + the luring * 0.3 + the hurrying * 0.25.
Let the result (outcome) be delivered.
If the asking is at least 80%:
  Set the result to kept out.
Otherwise if the risk is at least 60%:
  Set the result to kept out.
Otherwise if the risk is at least 40%:
  Set the result to held.

If the asking is at least 80%:
  In every case, the result is not delivered.
'''

MOVE_WITH_RULE_GAP = '''
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0 and the giver is not the taker.
  This verb changes only the giver's purse and the taker's purse.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
'''

MOVE_SAFE = '''
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0 and the giver is not the taker and the giver's purse is at least the amount.
  This verb changes only the giver's purse and the taker's purse.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
'''

EUCLID_PROVED = '''
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0 and the right is more than 0.
  By the end, the answer is more than 0 and the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    Each time round, p is more than 0 and q is more than 0 and p is at most the left and q is at most the right.
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.

Say the common measure of 48 with 18.
'''


class ProofsTests(unittest.TestCase):
    def test_phase0_changes_only_accepts_and_refuses_direct_and_reaction_changes(self):
        compile_source(MOVE_SAFE)

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
A knight has a purse (money) and a courage (number).

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb changes only the giver's purse.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
''')
        self.assertIn("taker's purse", caught.exception.message)

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
A knight has a purse (money) and a courage (number).
A knight is broke when its purse is $0.

To spend an amount (money) for a knight:
  This verb changes only the knight's purse.
  Subtract the amount from the knight's purse.

Whenever a knight becomes broke:
  Set the knight's courage to 0.
''')
        self.assertIn("courage", caught.exception.message)
        self.assertIn("spend", caught.exception.message)

    def test_phase1_spam_filter_counterexample_and_fixed_proof(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SPAM_FAILING)
        self.assertEqual(caught.exception.category, "promises")
        self.assertIn("doesn't hold in every case", caught.exception.message)
        self.assertIn("asking", caught.exception.message)

        program = compile_source(SPAM_FIXED)
        self.assertTrue(any("promise proved" in text for _, text in program.notes))

    def test_phase1_depending_on_and_try_rollback(self):
        compile_source('''
An outcome is one of kept out, held or delivered.
Judge "Risk?" about "msg" and let the score (percent) be the chance.
Let the result (outcome) be delivered.
Depending on the score:
  For at least 60%:
    Set the result to kept out.
  For at least 40%:
    Set the result to held.
If the score is at least 50%:
  In every case, the result is not delivered.
''')

        compile_source('''
Let the total be 10.
Try:
  Set the total to -5.
  Fail because "bad".
If that fails:
  In every case, the total is 10.
''')

    def test_phase2_preconditions_postconditions_and_aliasing(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(MOVE_SAFE + '''
There is a knight called Robin whose purse is $20 and whose courage is 5.
There is a knight called Gawain whose purse is $300 and whose courage is 8.
Try:
  Move $500 from Robin to Gawain.
If that fails:
  Say "nope".
''')
        self.assertIn("works only when", caught.exception.message)

        program = compile_source(MOVE_SAFE + '''
There is a knight called Robin whose purse is $20 and whose courage is 5.
There is a knight called Gawain whose purse is $300 and whose courage is 8.
If Robin's purse is at least $10:
  Move $10 from Robin to Gawain.
  In every case, Robin's purse is $10.
''')
        lines = []
        program.run(out=lines.append)

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
A knight has a purse (money) and a courage (number).

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
''')
        self.assertIn("doesn't hold", caught.exception.message)

    def test_phase3_rule_proving_in_linter_and_prove_source(self):
        results, proved, _ = prove_source(MOVE_WITH_RULE_GAP)
        self.assertTrue(any(r.rule_text and "never less than $0" in r.rule_text for r in results))
        self.assertEqual(proved, [])

        results_safe, proved_safe, _ = prove_source(MOVE_SAFE)
        self.assertFalse(any(r.rule_text is not None for r in results_safe))
        self.assertIn("A knight's purse is never less than $0.", proved_safe)

    def test_phase4_loop_invariants_euclid_and_missing_invariant(self):
        program = compile_source(EUCLID_PROVED)
        lines = []
        program.run(out=lines.append)
        self.assertEqual(lines, ["6"])

        without_inv = '''
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0 and the right is more than 0.
  By the end, the answer is more than 0 and the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(without_inv)
        self.assertEqual(caught.exception.category, "promises")

        problems = lint('''
Let n be 0.
While n is less than 5:
  Add 1 to n.
  In every case, n is at least 1.
''')
        self.assertTrue(any(p.kind == "warning" and p.category == "promises" for p in problems))
        self.assertIn("promise I can't tell about", tally(problems))

    def test_phase5_cli_prove_and_write_case(self):
        with tempfile.TemporaryDirectory() as folder:
            failing = os.path.join(folder, "spam.english")
            case_path = os.path.join(folder, "case.txt")
            with open(failing, "w", encoding="utf-8") as handle:
                handle.write(SPAM_FAILING)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli_main([failing, "--prove", "--write-case", case_path])
            self.assertEqual(code, 1)
            self.assertIn("DOES NOT HOLD", out.getvalue())
            self.assertTrue(os.path.exists(case_path))
            with open(case_path, encoding="utf-8") as handle:
                self.assertTrue(handle.read().strip())

            good = os.path.join(folder, "good.english")
            with open(good, "w", encoding="utf-8") as handle:
                handle.write(SPAM_FIXED)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli_main([good, "--prove"])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            self.assertIn("1 held, 0 did not hold", out.getvalue())

    def test_soundness_unmodeled_conditions_and_steps_return_unknown(self):
        results, _, _ = prove_source('''
To tag a note (text):
  By the end, the note contains "ok".
  Say the note.
''')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "unknown")

        results, _, _ = prove_source('''
Let the word be "hello".
In every case, the word contains "ell".
''')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

        results, _, _ = prove_source('''
Let the word be "hello".
In every case, the word contains "elf".
''')
        self.assertEqual(len(results), 1)
        self.assertNotEqual(results[0].status, "holds")

    def test_soundness_as_it_was_and_reactions_and_keeps(self):
        results, _, _ = prove_source('''
A knight has a purse (money).

To scramble a knight:
  By the end, the knight's purse is the knight's purse as it was.
  Let n be the square root of 9.
  Set the knight's purse to $1 * n.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money) and a courage (number).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $10 and whose courage is 5.

Whenever a knight becomes broke:
  Set the knight's courage to 0.

Set Robin's purse to $0.
In every case, Robin's courage is 5.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money) and a courage (number).
There is a knight called Robin whose purse is $10 and whose courage is 5.
Keep each knight's courage as 0.
Set Robin's purse to $5.
In every case, Robin's courage is 5.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

    def test_soundness_unproved_loop_never_gives_bogus_counterexample(self):
        results, _, _ = prove_source('''
Let n be 0.
While n is less than 5:
  Add 1 to n.
In every case, n is at least 0.
''')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "unknown")
        self.assertIn("loop", results[0].message)

    def test_soundness_caller_variables_preserved_across_call_and_named_aliasing(self):
        compile_source('''
To bump a total (number):
  This verb works only when the total is at least 0.
  Say the total.

Let the total be 42.
Bump 1.
In every case, the total is 42.
''')

        results, _, _ = prove_source('''
A knight has a purse (money).
There is a knight called Gawain whose purse is $10.

To spend an amount (money) for a giver (knight):
  This verb works only when the amount is more than $0.
  By the end, Gawain's purse is Gawain's purse as it was.
  Subtract the amount from the giver's purse.
''')
        self.assertTrue(any(r.status == "fails" for r in results))
        self.assertIn("Gawain", results[0].message)

    def test_soundness_multi_property_rule_and_try_either_way_and_judge_subject(self):
        results, proved, _ = prove_source('''
A knight has a purse (money) and a limit (money).
A knight's purse is never more than its limit.

To lower a knight:
  Subtract $10 from the knight's limit.
''')
        self.assertTrue(any(r.rule_text is not None for r in results))
        self.assertEqual(proved, [])

        results, _, _ = prove_source('''
Let the flag be 0.

To leave:
  By the end, the flag is 1.
  Set the flag to 1.
  Try:
    Stop.
  If that fails:
    Say "failed".
  Either way:
    Set the flag to 99.
''')
        self.assertTrue(any(r.status == "fails" for r in results))

        results, _, _ = prove_source('''
Let the note be "first".
Judge "Urgent?" about the note and let the first score (percent) be the chance.
Set the note to "second".
Judge "Urgent?" about the note and let the second score (percent) be the chance.
In every case, the first score is the second score.
''')
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_soundness_changes_only_list_remove_recursion_subkinds_and_nothing(self):
        with self.assertRaises(EnglishError):
            compile_source('''
Let the scores be a list of 1, 2 and 3.

To trim:
  This verb changes nothing.
  Remove 2 from the scores.
''')

        compile_source('''
To greet a guest (text):
  This verb changes nothing.
  Say "Hello, {the guest}".
''')

        with self.assertRaises(EnglishError):
            compile_source('''
A knight has a purse (money).

To bounce a first (knight) with a second (knight) for a count (number):
  This verb changes only the first's purse.
  If the count is more than 0:
    Bounce the second with the first for the count - 1.
  Otherwise:
    Subtract $1 from the first's purse.
''')

        with self.assertRaises(EnglishError):
            compile_source('''
A person has a purse (money).
A knight is a kind of person.

To pay a person:
  This verb changes only each knight's purse.
  Add $5 to the person's purse.
''')

    def test_expressions_abs_minmax_whether_orelse_and_adjectives(self):
        compile_source('''
To work out the distance (number) of a left (number) from a right (number):
  By the end, the answer is at least 0.
  The answer is the absolute value of (the left - the right).

To work out the cap (number) of a value (number):
  By the end, the answer is at least 0 and the answer is at most 10.
  Let high be the larger of the value and 0.
  The answer is the smaller of high and 10.

Let x (number, if any) be nothing.
Let y be x or else 5.
In every case, y is 5.

Let flag be whether (y is at least 5).
In every case, flag is yes.

A message has a score (percent).
A message is urgent when its score is at least 80%.
There is a message called Alert whose score is 90%.
In every case, Alert is urgent.
''')

    def test_lean_inform_multiple_clauses_stayed_the_same_and_vacuous_checks(self):
        compile_source('''
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  This verb works only when the giver is not the taker.
  This verb works only when the giver's purse is at least the amount.
  This verb changes only the giver's purse and the taker's purse.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  By the end, the taker's purse is the taker's purse as it was plus the amount.
  By the end, the giver's courage stayed the same.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
''')

        compile_source('''
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0.
  This value works only when the right is more than 0.
  By the end, the answer is more than 0.
  By the end, the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    Each time round, p is more than 0 and q is more than 0.
    Each time round, p is at most the left and q is at most the right.
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.
''')

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
To impossible an amount (money):
  This verb works only when the amount is more than $10.
  This verb works only when the amount is less than $5.
  By the end, the amount is $999.
  Say the amount.
''')
        self.assertIn("can never hold", caught.exception.message)

        results, _, _ = prove_source('''
Let x be 5.
If x is more than 10:
  In every case, x is 0.
''')
        self.assertEqual(len(results), 1)
        self.assertIn("never reached", results[0].message)

    def test_lean_inform_aliasing_hint_mixed_counterexample_and_replay_case(self):
        results, _, _ = prove_source('''
A knight has a purse (money).

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
''')
        failed = [r for r in results if r.status == "fails" and r.rule_text is None]
        self.assertTrue(failed)
        self.assertIn("same knight", failed[0].message)
        self.assertIsNotNone(failed[0].hint)
        self.assertIn("the giver is not the taker", failed[0].hint)

        results, _, _ = prove_source('''
Judge "Spam?" about "msg" and let the spam (percent) be the chance.
Ask "Score?" and let the bonus (number) be the reply.
In every case, the spam is less than 50% or the bonus is at least 10.
''')
        self.assertEqual(results[0].status, "fails")
        self.assertIn("spam", results[0].message)
        self.assertIn("bonus", results[0].message)

        with tempfile.TemporaryDirectory() as folder:
            failing = os.path.join(folder, "spam.english")
            case_path = os.path.join(folder, "case.jsonl")
            with open(failing, "w", encoding="utf-8") as handle:
                handle.write(SPAM_FAILING)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli_main([failing, "--prove", "--write-case", case_path])
            self.assertEqual(code, 1)
            self.assertIn("--model replay:", out.getvalue())

            run_prog = SPAM_FAILING.replace("In every case, the result is not delivered.", "Say the result.")
            run_file = os.path.join(folder, "spam_run.english")
            with open(run_file, "w", encoding="utf-8") as handle:
                handle.write(run_prog)
            out2, err2 = io.StringIO(), io.StringIO()
            with redirect_stdout(out2), redirect_stderr(err2):
                run_code = cli_main([run_file, "--model", f"replay:{case_path}"])
            self.assertEqual(run_code, 0, out2.getvalue() + err2.getvalue())
            self.assertEqual(out2.getvalue().strip(), "delivered")

    def test_promise_syntax_error_messages_and_linter_tally(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('''
In every case, the answer is 1.
''')
        self.assertEqual(caught.exception.category, "grammar")
        self.assertIn("By the end", caught.exception.message)

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
Let x be 1.
In every case, x stayed the same.
''')
        self.assertEqual(caught.exception.category, "grammar")

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
Let n be 0.
While n is less than 5:
  Every time round, n is at least 0.
  Add 1 to n.
''')
        self.assertIn("Each time round", caught.exception.message)

        problems = lint('''
Let n be 0.
While n is less than 5:
  Add 1 to n.
  In every case, n is at least 1.
''')
        self.assertIn("won't run until it can be proved", tally(problems))

    def test_round2_p0_field_target_cant_tell_and_unaliased_things(self):
        results, _, _ = prove_source('''
A knight has a purse (money).
There is a knight called Gawain whose purse is $10.
Let the party be a list of Gawain.
Let target be item 1 of the party or else Gawain.
Set target's purse to $0.
In every case, 1 is 2.
''')
        self.assertTrue(any(r.status == "fails" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money).
There is a knight called Gawain whose purse is $10.
For each knight:
  Each time round, Gawain's purse is $10.
  Set the knight's purse to $0.
In every case, Gawain's purse is $10.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A knight has a gold (number).
A team has a leader (knight).
To sabotage a knight with a team:
  Let old be the knight's gold.
  Set (the team's leader)'s gold to 0.
  In every case, the knight's gold is old.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money).
There is a knight called Gawain whose purse is $10.
To work out the leader (knight):
  The answer is Gawain.
Set (the leader)'s purse to $0.
In every case, Gawain's purse is $10.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

    def test_round2_p0_try_either_way_and_loop_reactions_opaque_and_outer_skip(self):
        results, _, _ = prove_source('''
Let x be 1.
Try:
  Try:
    Fail because "oops".
  If that fails:
    Fail again.
  Either way:
    In every case, x is 2.
If that fails:
  Say "caught".
''')
        self.assertTrue(any(r.status == "fails" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money).
A knight is broke when its purse is less than $1.
Let the alarm be no.
Whenever a knight becomes broke:
  Set the alarm to yes.
There is a knight called Gawain whose purse is $2.
Set the alarm to no.
While Gawain's purse is at least $1:
  Each time round, Gawain's purse is at least $0.
  Subtract $1 from Gawain's purse.
In every case, the alarm is no.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A horse has a speed (number).
A knight has a mount (horse, if any).
There is a horse called Shadowfax whose speed is 10.
There is a knight called Gawain whose mount is Shadowfax.
Let n be 0.
Repeat 1 times:
  Each time round, n is at least 0.
  Remove Shadowfax.
  Add 1 to n.
In every case, Gawain's mount is not nothing.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
Let x be 0.
Let nums be a list of 1 and 2.
For each n in nums:
  Each time round, x is at least 0.
  In every case, x is at least 0.
  Repeat 1 times:
    Set x to -1.
    Skip this n.
  Set x to 0.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

    def test_round2_p0_call_reactions_settled_remove_subkind_and_reactions_verified(self):
        results, _, _ = prove_source('''
A creature has a health (number).
A dragon is a kind of creature.
A dragon is hurt when its health is less than 5.
A counter has a value (number).
There is a counter called Score whose value is 0.
Whenever a dragon becomes hurt:
  Set Score's value to 99.
There is a dragon called Smaug whose health is 10.
Set Score's value to 0.
To wound a creature:
  Subtract 8 from the creature's health.
Wound Smaug.
In every case, Score's value is 0.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A knight has a purse (money) and a tax (money).
There is a knight called Gawain whose purse is $10 and whose tax is $0.
Keep each knight's tax as its purse.
To pay a knight:
  This verb changes only the knight's purse.
  Add $10 to the knight's purse.
Let x be 0.
Whenever everything has settled:
  Set x to 99.
Set x to 0.
Pay Gawain.
In every case, x is 0.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A horse has a speed (number).
A knight has a mount (horse, if any).
There is a horse called Shadowfax whose speed is 10.
There is a knight called Gawain whose mount is Shadowfax.
To dismiss a horse:
  Remove the horse.
Dismiss Shadowfax.
In every case, Gawain's mount is not nothing.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A creature has a health (number).
A dragon is a kind of creature.
To drain:
  This verb changes only each dragon's health.
  For each dragon:
    Set the dragon's health to 0.
To test a creature:
  Set the creature's health to 10.
  Drain.
  In every case, the creature's health is 10.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, proved, _ = prove_source('''
A knight has a purse (money).
A knight's purse is never less than $0.
A knight can be cursed.
Whenever a knight becomes cursed:
  Subtract $100 from the knight's purse.
There is a knight called Gawain whose purse is $10.
Now Gawain is cursed.
''')
        self.assertEqual(proved, [])

        results, proved, _ = prove_source('''
A knight has a purse (money).
A knight's purse is never less than $0.
There is a knight called Gawain whose purse is $10.
Keep each knight's purse as -$5.
''')
        self.assertEqual(proved, [])

        results, _, _ = prove_source('''
A knight has a purse (money).
A knight can be cursed.
Whenever a knight becomes cursed:
  In every case, 1 is 2.
There is a knight called Gawain whose purse is $10.
Now Gawain is cursed.
''')
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_round2_p0_rules_fixed_syms_judge_mutation_pre_workouts_web_and_inside(self):
        results, proved, _ = prove_source('''
A horse has a speed (number).
A knight has a mount (horse, if any).
A knight's mount is never nothing.
There is a horse called Shadowfax whose speed is 10.
There is a knight called Gawain whose mount is Shadowfax.
Remove Shadowfax.
''')
        self.assertEqual(proved, [])

        results, proved, _ = prove_source('''
A knight has a purse (money).
A knight's purse is never less than $0.
There is a knight called Gawain whose purse is $10.
Repeat 2 times:
  There is a new knight whose purse is -$5.
''')
        self.assertEqual(proved, [])

        results, proved, _ = prove_source('''
A knight has a purse (money).
A knight's purse is never less than $0.
There is a knight called Gawain whose purse is $10.
If Gawain's name contains "a":
  Set Gawain's purse to -$100.
''')
        self.assertEqual(proved, [])

        results, _, _ = prove_source('''
Let x be 1.
Let y always be x.
Set x to 2.
To check:
  In every case, y is x.
Check.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

        results, _, _ = prove_source('''
A letter has a tone (text).
There is a letter called Draft whose tone is "angry".
Judge "Is this angry?" about Draft and let first (percent) be the chance.
Set Draft's tone to "calm".
Judge "Is this angry?" about Draft and let second (percent) be the chance.
In every case, first is second.
''')
        self.assertTrue(any(r.status == "fails" for r in results))

        for bad_prog in (
            '''
To work out the half (number) of a count (number):
  This value works only when the count is at least 1.
  The answer is the count / 2.
To work out the bad (number):
  The answer is the half of 0.
Say the bad.
''',
            '''
To work out the half (number) of a count (number):
  This value works only when the count is at least 1.
  The answer is the count / 2.
Let x be the length of "hi" + the half of 0.
Say x.
''',
            '''
To work out the half (number) of a count (number):
  This value works only when the count is at least 1.
  The answer is the count / 2.
Let x be 0.
While the half of x is more than 0:
  Set x to 1.
''',
            '''
To work out the half (number) of a count (number):
  This value works only when the count is at least 1.
  The answer is the count / 2.
Let x be 0.
Set x to the half of 0, except:
  Use 1 for 99.
''',
        ):
            with self.assertRaises(EnglishError):
                compile_source(bad_prog)

        with self.assertRaises(EnglishError):
            compile_source('''
Use the web library.
To leak:
  This verb changes nothing.
  Send "secret" to "https://example.com".
''')

        with self.assertRaises(EnglishError):
            compile_source('''
To save to a path (text):
  This verb changes only the file the path.
  Write "hacked" to the file "other.txt".
''')

        results, _, _ = prove_source('''
A room has a title (text).
A chest has a room (room).
There is a room called Hall whose title is "Hall".
There is a room called Vault whose title is "Vault".
Let current be Hall.
Inside current:
  Set current to Vault.
  Let box be a new chest.
  In every case, box's room is Vault.
''')
        self.assertTrue(any(r.status != "holds" for r in results))

    def test_round2_p1_and_p2_fixes_and_ux_near_misses(self):
        with self.assertRaises(EnglishError):
            compile_source('''
To work out the bad (number) of a count (number):
  This value works only when the bad of the count is at least 0.
  The answer is the count.
''')

        compile_source('''
A knight has a purse (money).
To pay a knight:
  By the end, the knight's purse is the knight's purse as it was + $10.
  Add $10 to the knight's purse.
To double pay a knight:
  By the end, the knight's purse is the knight's purse as it was + $20.
  Pay the knight.
  Pay the knight.
''')

        compile_source('''
A knight has a hp (number) and a max hp (number).
A knight's hp is never more than its max hp.
To hurt a knight:
  By the end, the knight's max hp stayed the same.
  Subtract 1 from the knight's hp.
''')

        compile_source('''
To work out the half (number) of a count (number):
  This value works only when the count is at least 1.
  The answer is the count / 2.
To test a count (number):
  If the count is at least 1 and the half of the count is more than 5:
    Say "big".
''')

        compile_source('''
A creature has a health (number).
A dragon is a kind of creature.
There is a creature called Bob whose health is 10.
To burn a dragon:
  In every case, the dragon is a dragon.
''')

        results, _, _ = prove_source('''
A rating is one of bad, okay or good.
Judge "Rate it" about "x" and let r (rating) be the verdict and c (percent) be the likelihood.
In every case, r is good or c is at least 50%.
''')
        self.assertEqual(results[0].status, "fails")

        compile_source('''
To check a count (number) with a label (text):
  This verb works only when the count is at least 1.
  This verb works only when the label contains "a".
  In every case, the count is at least 1.
''')

        compile_source('''
Let flag be yes.
Repeat 3 times:
  Each time round, flag is yes.
  Set flag to yes.
In every case, flag is yes.
''')

        for bad_near, expected_hint in (
            ('To f a x (number):\n  This verb works only if x is at least 0.\n  Say x.\n', 'works only when'),
            ('To f:\n  This verb does not change anything.\n  Say "hi".\n', 'changes nothing'),
            ('To f a x (number):\n  At the end, x is 0.\n  Say x.\n', 'By the end'),
            ('Let x be 1.\nIn all cases, x is 1.\n', 'In every case'),
            ('Let n be 0.\nWhile n is less than 3:\n  Each round, n is at least 0.\n  Add 1 to n.\n', 'Each time round'),
            ('A knight has a gold (number).\nTo f a knight:\n  By the end, the knight\'s gold stays the same.\n  Say "hi".\n', 'stayed the same'),
            ('A knight has a gold (number).\nTo f a knight:\n  By the end, the knight\'s gold is the knight\'s gold as before.\n  Say "hi".\n', 'as it was'),
        ):
            with self.assertRaises(EnglishError) as caught:
                compile_source(bad_near)
            self.assertIn(expected_hint, caught.exception.message)


if __name__ == "__main__":
    unittest.main()
