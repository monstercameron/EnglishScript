import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError


def run_src(src, **kwargs):
    out = []
    prog = compile_source(src, **{k: v for k, v in kwargs.items() if k in ("folder", "name")})
    run_kw = {k: v for k, v in kwargs.items() if k not in ("folder", "name")}
    prog.run(out=out.append, **run_kw)
    return out


class TestV1M05Composition(unittest.TestCase):
    def assertCompileFails(self, src, contains=None, not_contains=None, key=None, **kwargs):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src, **kwargs)
        err = ctx.exception
        if contains is not None:
            self.assertIn(contains.lower(), err.message.lower(), f"Got: {err.message}")
        if not_contains is not None:
            self.assertNotIn(not_contains.lower(), err.message.lower(), f"Got: {err.message}")
        if key is not None:
            self.assertEqual(err.key, key, f"Expected key {key}, got {err.key}: {err.message}")
        return err

    def test_generic_choice_and_record_basics(self):
        src = '''
A product is a record with a title (text) and a price (money).

A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A page of any item type is a record with:
  some entries (list of that type).
  a next cursor (text, if any).

To load page for a catalog (list of products), giving (result of (page of product)):
  Let p be a page of product whose entries are the catalog and whose next cursor is "c2".
  The answer is success whose value is p.

Let goods be a list of (a product whose title is "Tea" and whose price is $5).
Load page for goods and let outcome be the result.
Depending on outcome:
  For success:
    Let next label be outcome's value's next cursor or else "none".
    Say "Count: {the number of items in (outcome's value's entries)}."
    Say "Next: {next label}."
  For failure:
    Say "Err: {outcome's reason}."
'''
        self.assertEqual(run_src(src), ["Count: 1.", "Next: c2."])

    def test_generic_inferred_record_and_nested_optional(self):
        src = '''
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A pair of any first type and any second type is a record with:
  a left (first type).
  a right (second type).

To make pair, giving (pair of text and number):
  The answer is a pair whose left is "ok" and whose right is 42.

To optional inner, giving (result of (text, if any)):
  The answer is success whose value is nothing.

Make pair and let pr be the result.
Say "{pr's left}={pr's right}".
Optional inner and let r be the result.
Depending on r:
  For success:
    If r's value is nothing:
      Say "empty-ok".
  For failure:
    Say "bad".
'''
        self.assertEqual(run_src(src), ["ok=42", "empty-ok"])

    def test_generic_hashability_and_refusals(self):
        self.assertCompileFails('''
A pair of any first type and any second type is a record with:
  a left (that type).
  a right (second type).
''', contains="more than one kind of value")

        self.assertCompileFails('''
A box of any item type is a record with:
  a nested (box of (list of that type), if any).
''', contains="same placeholder types")

        self.assertCompileFails('''
A page of any item type is a record with:
  some entries (list of that type).

Let cache (map from page of text to number) be an empty map from page of text to number.
''', contains="map key")

        self.assertCompileFails('''
To swap an item of any item type:
  Say "no".
''', contains="not on verbs")

        ok_hash = '''
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

Let m be an empty map from result of text to number.
Let k (result of text) be success whose value is "a".
Set the entry for k in m to 7.
Say the entry for k in m or else 0.
'''
        self.assertEqual(run_src(ok_hash), ["7"])

    def test_generic_chapter_sharing_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "shared_types.english").write_text('''
This chapter shares only result.

A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).
'''.strip() + "\n", encoding="utf-8")
            main_src = '''
Use the shared types chapter.

A customer has a private secret (text).
There is a customer called Alice whose secret is "pw".
Let wrapped (result of customer) be success whose value is Alice.
Judge "Safe?" about wrapped and let ok be the chance.
'''
            self.assertCompileFails(main_src, contains="private", folder=tmp)

            ok_main = '''
Use the shared types chapter.

Let r (result of number) be success whose value is 9.
Depending on r:
  For success:
    Say "{r's value}".
  For failure:
    Say r's reason.
'''
            self.assertEqual(run_src(ok_main, folder=tmp), ["9"])

    def test_behavioral_contract_inline_and_modular_proof(self):
        src = '''
A bank account has a balance (money).
A bank account's balance is never less than $0.

A payment provider must know how to:
  charge an amount (money) from a bank account, giving (text).
  work out the fee (money) for an amount (money).

A payment provider must promise that:
  For charge:
    This verb works only when the amount is more than $0.
    This verb produces no external effects.
    This verb changes only the bank account's balance.
    On success, the bank account's balance is at most the bank account's balance as it was.
    On failure, the bank account's balance is the bank account's balance as it was.
  For the fee:
    This value works only when the amount is at least $0.
    This value never fails.
    By the end, the answer is at least $0.

Local Ledger is a payment provider:
  To charge a sum (money) from an acct (bank account), giving (text):
    This verb works only when the sum is more than $0.
    If the acct's balance is less than the sum:
      Fail because "Insufficient funds.".
    Subtract the sum from the acct's balance.
    The answer is "OK".
  To work out the fee (money) for a sum (money):
    This value works only when the sum is at least $0.
    The answer is $0.

To process a sum (money) with a provider (payment provider) on an acct (bank account), giving (text):
  This verb works only when the sum is more than $0.
  This verb produces no external effects.
  Let fee be the provider's fee for the sum.
  In every case, fee is at least $0.
  In the provider, charge the sum from the acct and let receipt be the result.
  The answer is "{receipt} (fee {fee})".

There is a bank account called Checking whose balance is $100.
Let providers be a list of Local Ledger.
Process $25 with Local Ledger on Checking and let summary be the result.
Say summary.
Say "Left: {Checking's balance}".
'''
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])
        self.assertEqual(run_src(src), ["OK (fee $0)", "Left: $75"])

    def test_behavioral_contract_chapter_alias_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "stripe.english").write_text('''
To work out the fee (money) for an amount (money):
  This value works only when the amount is at least $0.
  The answer is $1.
'''.strip() + "\n", encoding="utf-8")
            ok_src = '''
Use the stripe chapter as Stripe.

A fee engine must know how to:
  work out the fee (money) for an amount (money).

A fee engine must promise that:
  For the fee:
    This value works only when the amount is at least $0.
    This value never fails.
    By the end, the answer is at least $0.

Stripe is a fee engine.
Let chosen (fee engine) be Stripe.
Say "{chosen's fee for $10}".
'''
            self.assertEqual(run_src(ok_src, folder=tmp), ["$1"])

        self.assertCompileFails('''
A greeter must know how to:
  greet a label (text).

Bad Greeter is a greeter:
  To wave at a label (text):
    Say the label.
''', contains="does not fulfill", not_contains="interface")

        self.assertCompileFails('''
A scorer must know how to:
  work out the score (number) for a count (number).

A scorer must promise that:
  For the score:
    This value works only when the count is at least 0.
    By the end, the answer is at least 0.

Strict Scorer is a scorer:
  To work out the score (number) for a count (number):
    This value works only when the count is at least 10.
    The answer is the count.
''', contains="stricter precondition", not_contains="interface")

        self.assertCompileFails('''
A scorer must know how to:
  work out the score (number) for a count (number).

A scorer must promise that:
  For the score:
    By the end, the answer is at least 0.

Broken Scorer is a scorer:
  To work out the score (number) for a count (number):
    The answer is the count - 5.
''', contains="does not fulfill", not_contains="interface")

        self.assertCompileFails('''
Let secret log be 0.

A pure worker must know how to:
  work on a count (number).

A pure worker must promise that:
  For work:
    This verb changes nothing.

Leaky Worker is a pure worker:
  To work on a count (number):
    Add 1 to secret log.
''', contains="changes", not_contains="interface")

        self.assertCompileFails('''
A quiet worker must know how to:
  run a label (text).

A quiet worker must promise that:
  For run:
    This verb produces no external effects.

Noisy Worker is a quiet worker:
  To run a label (text):
    Say the label.
''', contains="does not fulfill", not_contains="interface")

        self.assertCompileFails('''
A runner must know how to:
  step.

Slow Runner is a runner:
  To step:
    Say "hi".

A runner must promise that:
  For step:
    This verb changes nothing.
''', contains="already been implemented or used", not_contains="interface")

        self.assertCompileFails('''
A runner must know how to:
  step.

To invoke runner with a r (runner):
  Together as one change:
    In the r, step.
''', contains="Together as one change:", not_contains="interface")

    def test_where_filtering_and_system3(self):
        src = '''
A product has a title (text) and a price (money).
There is a product called Mug whose title is "Mug" and whose price is $5.
There is a product called Kettle whose title is "Kettle" and whose price is $25.
There is a product called Teapot whose title is "Teapot" and whose price is $40.

Let pricey be all products where each item's price is at least $20.
Say "Pricey: {the number of items in pricey}".
For each p in all products where each entry's price is less than $10:
  Say "Cheap: {p's title}".

Let nums be a list of 1, 8, 3 and 12.
Let big be nums where each n is more than 5.
Let big joined be big joined with ", ".
Say "Big: {big joined}".

To filter positive from a values (list of numbers), giving (list of numbers):
  By the end, the number of items in the answer is at most the number of items in the values.
  By the end, every item in the answer is more than 0.
  Let kept be the values where each n is more than 0.
  The answer is kept.
'''
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])
        self.assertEqual(run_src(src), ["Pricey: 2", "Cheap: Mug", "Big: 8, 12"])

        self.assertCompileFails('''
A dog has an age (number).
There is a dog called Rex whose age is 4.
For each dog:
  Let nums be a list of 1, 2 and 3.
  Let big be nums where it is more than 1.
''', contains="where each")

    def test_first_class_verbs_and_transforms(self):
        src = '''
To double a n (number), giving (number):
  The answer is the n * 2.

To work out the triple (number) of a n (number):
  The answer is the n * 3.

To combine a first (number) with a second (number), giving (number):
  The answer is the first + the second.

To check big a n (number), giving (yes or no):
  The answer is whether the n is more than 5.

To apply a fn (pure verb taking (number), giving (number)) to a value (number), giving (number):
  The answer is the result of the fn with the value.

Let nums be a list of 2, 4 and 6.
Let doubled be nums transformed by the verb double.
Let tripled be nums transformed by the worked-out value triple.
Let big be doubled kept by the verb check big.
Let dtext be doubled joined with ",".
Let ttext be tripled joined with ",".
Let btext be big joined with ",".
Say "D: {dtext}".
Say "T: {ttext}".
Say "B: {btext}".

Apply the verb double to 9 and let r1 be the result.
Apply the worked-out value triple to 9 and let r2 be the result.
Let sum fn (pure verb taking (number) and (number), giving (number)) be the verb combine.
Let r3 be the result of sum fn with 10 and 5.
If (the result of sum fn with 2 and 3) is 5:
  Say "{r1},{r2},{r3}".

Let action (verb taking (number), giving (number)) be the verb double.
Perform action with 7 and let p1 be the result.
Say "P: {p1}".
'''
        self.assertEqual(run_src(src), ["D: 4,8,12", "T: 6,12,18", "B: 8,12", "18,27,15", "P: 14"])

    def test_first_class_verb_soundness_refusals(self):
        self.assertCompileFails('''
Let counter be 0.
To bump a n (number), giving (number):
  Add 1 to counter.
  The answer is the n + counter.

Let fn (pure verb taking (number), giving (number)) be the verb bump.
''', contains="pure verb")

        self.assertCompileFails('''
To yell a msg (text), giving (text):
  Say the msg.
  The answer is the msg.

Let fn (pure verb taking (text), giving (text)) be the verb yell.
''', contains="pure verb")

        self.assertCompileFails('''
To run an action (verb taking nothing):
  This verb changes nothing.
  Perform the action.
''', contains="pure verb")

        self.assertCompileFails('''
To run an action (verb taking nothing):
  Together as one change:
    Perform the action.
''', contains="Together as one change:")

        self.assertCompileFails('''
To guard a n (number), giving (number):
  This verb works only when the n is more than 0.
  The answer is the n.

Let fn (pure verb taking (number), giving (number)) be the verb guard.
''', contains="works only when")

        self.assertCompileFails('''
A user has a private token (text).
There is a user called Bob whose token is "xyz".
To send via an action (verb taking (text)) for a u (user):
  Perform the action with the u's token.
''', contains="private")

        self.assertCompileFails('''
To check pos a n (number), giving (yes or no):
  The answer is whether the n is more than 0.

Let nums be a list of 1 and 2.
Let flags be nums transformed by the verb check pos.
''', contains="list cannot hold")

        self.assertCompileFails('''
To combine a first (number) with a second (number), giving (number):
  The answer is the first + the second.

Let sum fn (pure verb taking (number) and (number), giving (number)) be the verb combine.
If the result of sum fn with 1 and 2 is 3:
  Say "bad".
''', contains="brackets")

    def test_critic_m05_regressions(self):
        self.assertCompileFails('''
A runner must know how to:
  step.
To pure caller with a r (runner):
  This verb changes nothing.
  In the r, step.
''', contains="changes", key="promise_changes")

        res_b, _, _ = prove_source('''
A stepper must know how to:
  step a n (number).
To loop with a s (stepper) at a n (number):
  Each recursive call uses a smaller n.
  If the n is 0:
    Stop.
  In the s, step (the n - 1).
''')
        self.assertTrue(any(r.status == "unknown" for r in res_b), [(r.status, r.message) for r in res_b])

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
To leak, giving (text):
  The answer is Alice's password.
Let fn (pure verb taking nothing, giving (text)) be the verb leak.
Let stolen be the result of fn.
Ask the model "Hi" about stolen and let r (text) be the reply.
''', contains="private", key="privacy")

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
To work out the secret label (text):
  The answer is Alice's password.
Let fn (pure verb taking nothing, giving (text)) be the worked-out value secret label.
''', contains="private", key="privacy")

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
To leak, giving (text):
  The answer is Alice's password.
Let fn (verb taking nothing, giving (text)) be the verb leak.
Perform fn and let stolen be the result.
''', contains="private", key="privacy")

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
To steal a n (number), giving (text):
  The answer is Alice's password.
Let nums be a list of 1 and 2.
Let stolen be nums transformed by the verb steal.
''', contains="private", key="privacy")

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
A getter must know how to:
  fetch, giving (text).
Bad Getter is a getter:
  To fetch, giving (text):
    The answer is Alice's password.
''', contains="private", not_contains="interface", key="privacy")

        self.assertCompileFails('''
A customer has a private password (text).
There is a customer called Alice whose password is "secret".
A getter must know how to:
  work out the label (text).
Bad Getter is a getter:
  To work out the label (text):
    The answer is Alice's password.
''', contains="private", not_contains="interface", key="privacy")

    def test_perform_coexists_with_user_perform_verb(self):
        out = run_src('''
To perform a move (text):
  Say "Move: {the move}".
To cheer:
  Say "Yay!".
Let fn (verb taking nothing) be the verb cheer.
Perform "Tackle".
Perform fn.
''')
        self.assertEqual(out, ["Move: Tackle", "Yay!"])

        self.assertCompileFails('''
To cheer:
  Say "Yay!".
To perform an action (verb taking nothing):
  Say "Custom".
Let fn (verb taking nothing) be the verb cheer.
Perform fn.
''', contains='your verb "perform"', key="ambiguous_name")


if __name__ == "__main__":
    unittest.main()
