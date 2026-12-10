import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import englishscript
from englishscript import compile_source, lint, prove_source
from englishscript.lexer import EnglishError


def run_src(src, **kwargs):
    out = []
    compile_kw = {k: v for k, v in kwargs.items() if k in ("folder", "name")}
    run_kw = {k: v for k, v in kwargs.items() if k not in ("folder", "name")}
    prog = compile_source(src, **compile_kw)
    world = prog.run(out=out.append, **run_kw)
    return out, world


SHOWCASE_1_0 = '''
EnglishScript 1.0.
Use the random library.

A quantity is a whole number that is never negative.
A discount is a percent between 0% and 100%.
A positive amount is USD that is always positive.
A euro price is EUR that is never negative.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.

A bank account has a permanent account code (text),
  a balance (USD),
  and a private routing key (text).
A bank account's balance is provably never less than $0.
No two bank accounts may have the same account code.

A customer has a permanent identifier (text),
  a full title (text),
  an email (email address),
  a private password (text),
  and an account (bank account).
No two customers may have the same email.

A product is a record with:
  a sku (text).
  a title (text).
  a price (euro price).

A recommendation is a record with:
  a suggested discount (discount).
  a pitch (text).

A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A page of any item type is a record with:
  some entries (list of that type).
  a page index (number).
  a total count (number).

A payment provider must know how to:
  charge an amount (positive amount) from an account (bank account), giving (result of text).

A payment provider must promise that:
  For charge:
    This verb produces no external effects.
    This verb changes only the account's balance.
    On failure, the account's balance stayed the same.

Local Ledger is a payment provider:
  To charge an amount (positive amount) from an account (bank account), giving (result of text):
    This verb produces no external effects.
    This verb changes only the account's balance.
    On failure, the account's balance stayed the same.
    Together as one change:
      If the account's balance is less than the amount:
        The answer is failure whose reason is "Not enough balance.".
      Subtract the amount from the account's balance.
      The answer is success whose value is "PAID-{the account's account code}".

To work out the discounted price (USD) of a base (USD) with a cut (discount):
  This value works only when the base is at least $0.
  By the end, the answer is at least $0 and the answer is at most the base.
  The answer is the base - (the cut of the base).

To work out the loyalty steps (number) for a count (quantity):
  Each recursive call uses a smaller count.
  By the end, the answer is at least 0.
  If the count is 0:
    The answer is 0.
  The answer is 1 + (the loyalty steps for (the count - 1)).

To suggest the deal for a shopper (customer) on an item (product), giving (recommendation):
  This verb may ask a model.
  This verb uses no network.
  This verb changes nothing.
  By the end, the answer's suggested discount is between 0% and 25%.
  Try up to 3 times, waiting 1 second between attempts:
    Ask the model "Suggest a discount and short pitch for {the shopper's full title} buying {the item's title}."
      about the item
      and let drafted (recommendation) be the reply
      where drafted's suggested discount is between 0% and 25%
        and the length of drafted's pitch is at most 120.
    The answer is drafted.
  If that fails because of no model or a bad reply:
    The answer is a recommendation whose suggested discount is 10% and whose pitch is "Standard member offer.".

To check out a shopper (customer)
  for an item (product)
  at an exchange rate (number)
  through a gateway (payment provider), giving (result of text):
  This verb works only when the exchange rate is more than 0.
  This verb may ask a model.
  This verb uses no network.
  Suggest the deal for the shopper on the item and let deal be the result.
  Let base usd be the item's price converted to USD at the exchange rate.
  Let final usd be the discounted price of base usd with (deal's suggested discount).
  If final usd is more than $0:
    In the gateway, charge final usd from (the shopper's account) and let outcome be the result.
    The answer is outcome.
  The answer is success whose value is "FREE".

Seed randomness with 42.
Draw a whole number from 1 to 100 and let lucky ticket be the result.
In every case, lucky ticket is between 1 and 100.

There is a bank account called Alice Vault
  whose account code is "ACC-001",
  whose balance is $250,
  and whose routing key is "SECRET-999".
There is a customer called Alice
  whose identifier is "CUST-1",
  whose full title is "Alice Chen",
  whose email is "alice@example.com",
  whose password is "hunter2",
  and whose account is Alice Vault.

Let catalog be a list of
  (a product whose sku is "KB-1" and whose title is "Mechanical Keyboard" and whose price is 100 EUR)
  and (a product whose sku is "MS-1" and whose title is "Wireless Mouse" and whose price is 40 EUR).
Let premium be catalog where its price is at least 50 EUR.
Let first page (page of product) be a page of product
  whose entries are premium,
  whose page index is 1,
  and whose total count is the number of items in premium.

In every case, every bank account's balance is at least $0.

Let chosen item be item 1 of premium.
If chosen item is nothing:
  Fail because "Empty catalog.".
Let tier points be the loyalty steps for (first page's total count).
Check out Alice for chosen item at 1.1 through Local Ledger and let receipt be the result.
Depending on receipt:
  For success:
    Say "Order confirmed: {receipt's value} (ticket #{lucky ticket}, tier {tier points})."
  For failure:
    Say "Order declined: {receipt's reason}."
'''


class TestV1M06And10Release(unittest.TestCase):
    def assertCompileFails(self, src, contains=None, key=None, **kwargs):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src, **kwargs)
        err = ctx.exception
        if contains is not None:
            self.assertIn(contains.lower(), err.message.lower(), f"Got: {err.message}")
        if key is not None:
            self.assertEqual(err.key, key, f"Expected {key}, got {err.key}: {err.message}")
        return err

    def test_retries_rollback_selective_and_simulated_wait(self):
        src = '''
Let tries be 0.
Let ledger be 10.
Try up to 3 times, waiting 2 seconds between attempts:
  Add 1 to ledger.
  Ask the model "Number?" and let n (number) be the reply.
  Say "Got {n} (ledger {ledger})".
If that fails because of a bad reply or no model:
  Say "Failed (ledger {ledger})".
Either way:
  Say "Done".
'''
        calls = []
        def flaky_model(q, st, sh, comp):
            calls.append(1)
            return "oops" if len(calls) <= 3 else "7"
        out, world = run_src(src, model=flaky_model, simulated=True)
        self.assertEqual(out, ["Got 7 (ledger 11)", "Done"])
        self.assertEqual(len(calls), 4)
        self.assertEqual(world.strands.now(), 2)

        out2, _ = run_src(src, simulated=True)
        self.assertEqual(out2, ["Failed (ledger 10)", "Done"])

        sel = '''
Let runs be 0.
Try:
  Try up to 3 times:
    Add 1 to runs.
    Let x be 1 / 0.
    Say x.
  If that fails because of no model:
    Say "no model".
If that fails because of a division by zero:
  Say "div0 runs={runs}".
'''
        out3, _ = run_src(sel)
        self.assertEqual(out3, ["div0 runs=0"])

    def test_retries_validation_and_atomic_refusal(self):
        self.assertCompileFails('''
Try up to 0 times:
  Say "x".
If that fails:
  Say "f".
''', contains="at least 1", key="count")

        self.assertCompileFails('''
Try up to 1.5 times:
  Say "x".
If that fails:
  Say "f".
''', contains="whole number", key="count")

        self.assertCompileFails('''
Try up to 2 times, waiting -1 seconds between attempts:
  Say "x".
If that fails:
  Say "f".
''', contains="negative")

        self.assertCompileFails('''
Try up to 2 times within 5 seconds:
  Say "x".
If that fails:
  Say "f".
''', contains="cannot be combined")

        self.assertCompileFails('''
Together as one change:
  Try up to 2 times, waiting 1 second between attempts:
    Say "x".
  If that fails:
    Say "f".
''', contains="Together as one change:", key="atomic")

        dyn = '''
Let n be 0.
Try:
  Try up to n times:
    Say "x".
  If that fails:
    Say "inner".
If that fails because of a bad count:
  Say "caught-bad-count".
'''
        out, _ = run_src(dyn)
        self.assertEqual(out, ["caught-bad-count"])

    def test_multi_currency_money_and_conversion(self):
        src = '''
BRL (written "R$") is a currency.
KRW with 0 decimal places is a currency.

A euro price is EUR that is never negative.

Let usd total be $5 + 10 USD.
Let eur price (euro price) be €25.50.
Let gbp price be £12.99.
Let jpy price be ¥1,500.
Let cad price be 10 CAD.
Let brl price be R$50.
Let krw price be 500 KRW.
Let converted be eur price converted to USD at 1.2.
Let parsed be "12.50 EUR" as EUR.
Let plain num be (10 EUR) as a number.
Let gbp built be 4 as GBP.
Let prices (list of EUR) be a list of €10 and 20 EUR.
Let j be the json of prices.
Let empty euros (list of EUR) be an empty list of EUR.
Let back be j from json as (list of EUR) or else empty euros.

Say "{usd total}|{eur price}|{gbp price}|{jpy price}|{cad price}|{brl price}|{krw price}|{converted}".
Say "{parsed or else 0 EUR}|{plain num}|{gbp built}|{the total of prices}|{the number of items in back}".

To convert positive a p (euro price) at a r (number), giving (USD):
  This verb works only when the r is more than 0.
  By the end, the answer is at least $0.
  The answer is the p converted to USD at the r.
'''
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])
        out, _ = run_src(src)
        self.assertEqual(out, [
            "$15|€25.50|£12.99|¥1,500|10 CAD|R$50|500 KRW|$30.60",
            "€12.50|10|£4|€30|2",
        ])

    def test_multi_currency_refusals(self):
        self.assertCompileFails('Let x be $10 + €5.', contains="converted to USD")
        self.assertCompileFails('If $10 is more than €5:\n  Say "no".', contains="converted to USD")
        self.assertCompileFails('Let x be the larger of $10 and €5.', contains="converted to USD")
        self.assertCompileFails('Let x be 10 EUR as USD.', contains="converted to USD")
        self.assertCompileFails('Let x be 10 USD converted to USD at 1.', contains="already in USD")
        self.assertCompileFails('Let x be 10 EUR converted to USD at 0.', contains="more than 0")

        dyn_bad = '''
Let r be 0.
Try:
  Let x be 10 EUR converted to USD at r.
  Say x.
If that fails because of a bad number:
  Say "bad-rate".
'''
        out, _ = run_src(dyn_bad)
        self.assertEqual(out, ["bad-rate"])

    def test_seeded_random_determinism_rollback_and_proofs(self):
        src = '''
Use the random library.

Seed randomness with 42.
Draw a whole number from 1 to 6 and let r1 be the result.
Draw a chance and let c1 be the result.
In every case, r1 is between 1 and 6.
In every case, c1 is between 0% and 100%.

Let deck be a list of "A", "B", "C" and "D".
Shuffle deck.
In every case, the number of items in deck is 4.
Pick from deck and let top be the result.
Let top label be top or else "none".
Say "{r1}|{top label}|{the number of items in deck}".

Let saved roll be 0.
Try:
  Draw a whole number from 1 to 1000 and let x be the result.
  Set saved roll to x.
  Fail because "undo".
If that fails:
  Draw a whole number from 1 to 1000 and let y be the result.
  Set saved roll to y.
Seed randomness with 42.
Draw a whole number from 1 to 6 and let r2 be the result.
Say "replay={whether r1 is r2}".
'''
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])
        out1, _ = run_src(src)
        out2, _ = run_src(src)
        self.assertEqual(out1, out2)
        self.assertEqual(out1[1], "replay=yes")

        rollback_src = '''
Use the random library.
Seed randomness from "battle-1".
Try:
  Draw a whole number from 1 to 100000 and let first be the result.
  Say "try={first}".
  Fail because "boom".
If that fails:
  Draw a whole number from 1 to 100000 and let second be the result.
  Say "after={second}".
'''
        rb_out, _ = run_src(rollback_src)
        self.assertEqual(rb_out[0].split("=")[1], rb_out[1].split("=")[1])

        atomic_ok = '''
Use the random library.
To roll safe, giving (number):
  This verb produces no external effects.
  Together as one change:
    Draw a whole number from 1 to 6 and let n be the result.
    The answer is n.
Roll safe and let v be the result.
Say "{v}".
'''
        a_out1, _ = run_src(atomic_ok, seed=99)
        a_out2, _ = run_src(atomic_ok, seed=99)
        self.assertEqual(a_out1, a_out2)

    def test_seeded_random_purity_and_privacy_refusals(self):
        self.assertCompileFails('''
Use the random library.
To roll bad, giving (number):
  This verb changes nothing.
  Draw a whole number from 1 to 6 and let n be the result.
  The answer is n.
''', contains="random", key="promise_changes")

        self.assertCompileFails('''
Use the random library.
To work out the lucky (number):
  Draw a whole number from 1 to 6 and let n be the result.
  The answer is n.
''', contains="working something out")

        self.assertCompileFails('''
Use the random library.
To roll, giving (number):
  Draw a whole number from 1 to 6 and let n be the result.
  The answer is n.
Let fn (pure verb taking nothing, giving (number)) be the verb roll.
''', contains="pure verb")

        self.assertCompileFails('''
Use the random library.
A user has a private token (text).
There is a user called Bob whose token is "secret".
Let secrets be a list of Bob's token.
Pick from secrets and let chosen be the result.
If chosen is not nothing:
  Ask the model "Hi" about chosen and let r (text) be the reply.
''', contains="private", key="privacy")

    def test_version_100_and_mixed_chapters(self):
        self.assertEqual(englishscript.__version__, englishscript.SYNTAX_VERSION)
        self.assertTrue(englishscript.__version__.startswith("1."))
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", "--version"],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(proc.stdout.strip(), f"EnglishScript {englishscript.__version__}")

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "legacy.english").write_text(
                'EnglishScript 0.1.\nTo work out the double (number) of a n (number):\n  The answer is the n * 2.\n',
                encoding="utf-8",
            )
            out, _ = run_src('EnglishScript 1.0.\nUse the legacy chapter.\nSay the double of 21.', folder=tmp)
            self.assertEqual(out, ["42"])

        for bad in ("1.0.0", "0.01", "1.00", "0.10", "2.0", "9.9"):
            self.assertCompileFails(f'EnglishScript {bad}.\nSay "no".')

    def test_showcase_1_0_program_proves_lints_and_runs(self):
        problems = lint(SHOWCASE_1_0)
        self.assertEqual(problems, [], [str(p) for p in problems])

        results, _, _ = prove_source(SHOWCASE_1_0)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])

        out_fallback, _ = run_src(SHOWCASE_1_0, simulated=True)
        self.assertEqual(len(out_fallback), 1)
        self.assertTrue(out_fallback[0].startswith("Order confirmed: PAID-ACC-001 (ticket #"), out_fallback)
        self.assertTrue(out_fallback[0].endswith(", tier 1)."), out_fallback)

        def deal_model(q, st, sh, comp):
            return '{"suggested discount": "20%", "pitch": "VIP member deal!"}'

        out_model, _ = run_src(SHOWCASE_1_0, model=deal_model, simulated=True)
        self.assertEqual(out_model, out_fallback)

    def test_critic_m06_regressions(self):
        out, _ = run_src('''
Use the random library.
Try:
  Draw a whole number from 10 to 5 and let x be the result.
If that fails because of a bad number:
  Say "CAUGHT-DRAW-LIT".
Let lo be 10.
Let hi be 5.
Try:
  Draw a whole number from lo to hi and let x be the result.
If that fails because of a bad number:
  Say "CAUGHT-DRAW-DYN".
Try:
  Seed randomness with 1.5.
If that fails because of a bad number:
  Say "CAUGHT-SEED-LIT".
Let s be 1.5.
Try:
  Seed randomness with s.
If that fails because of a bad number:
  Say "CAUGHT-SEED-DYN".
''')
        self.assertEqual(out, ["CAUGHT-DRAW-LIT", "CAUGHT-DRAW-DYN", "CAUGHT-SEED-LIT", "CAUGHT-SEED-DYN"])

        res_seed, _, _ = prove_source('''
Use the random library.
To bad seed:
  This verb never fails.
  Seed randomness with 1.5.
''')
        self.assertTrue(any(r.status == "fails" for r in res_seed), [(r.status, r.message) for r in res_seed])

        res_draw, _, _ = prove_source('''
Use the random library.
To bad draw, giving (number):
  This verb never fails.
  Draw a whole number from 10 to 5 and let x be the result.
  The answer is x.
''')
        self.assertTrue(any(r.status == "fails" for r in res_draw), [(r.status, r.message) for r in res_draw])

        p_a = compile_source('ZZQ (written "Q$") with 2 decimal places is a currency.\nSay Q$12.50.\n')
        p_b = compile_source('ZZQ with 0 decimal places is a currency.\nSay 12 ZZQ.\n')
        out_a1, out_b, out_a2 = [], [], []
        p_a.run(out=out_a1.append)
        p_b.run(out=out_b.append)
        p_a.run(out=out_a2.append)
        self.assertEqual(out_a1, ["Q$12.50"])
        self.assertEqual(out_b, ["12 ZZQ"])
        self.assertEqual(out_a2, ["Q$12.50"])

        out_case, _ = run_src('''
BRL (written "R$") is a currency.

To work out the tier (text) for a p (EUR):
  Depending on the p:
    For less than 50 EUR:
      The answer is "low".
    For 50 EUR to 100 EUR:
      The answer is "mid".
    Otherwise:
      The answer is "high".

To work out the brl label (text) for a b (BRL):
  Choose the answer by the b:
    For R$50, use "exact".
    For more than 50 BRL, use "big".
    Otherwise, use "small".

Say "{the tier for €20}|{the tier for 75 EUR}|{the tier for €150}|{the brl label for R$50}|{the brl label for R$80}".
''')
        self.assertEqual(out_case, ["low|mid|high|exact|big"])

        self.assertCompileFails('''
To work out the tier (text) for a p (EUR):
  Depending on the p:
    For less than $50:
      The answer is "low".
    Otherwise:
      The answer is "high".
''', contains="EUR")

        out_tables, _ = run_src('''
BRL (written "R$") is a currency.

A product has a price (EUR) and a brl price (BRL).
A product starts with a price of 10 EUR and a brl price of R$25.
There is a product called Widget.

The rates give a fee (EUR) for a code (text):
  "A" gives 10 EUR.
  "B" gives €25.

The exports are cost in that order:
  "X" has R$40.
  "Y" has 60 BRL.

Let ra be the rates for "A".
Let rb be the rates for "B".
Let ex be the exports for "X".
Let ey be the exports for "Y".
If ra is not nothing and rb is not nothing and ex is not nothing and ey is not nothing:
  Say "{Widget's price}|{Widget's brl price}|{ra's fee}|{rb's fee}|{ex's cost}|{ey's cost}".
''')
        self.assertEqual(out_tables, ["€10|R$25|€10|€25|R$40|R$60"])

        self.assertCompileFails('''
A product has a price (EUR).
A product starts with a price of $10.
''', contains="EUR")

        self.assertCompileFails('''
The rates give a fee (EUR) for a code (text):
  "A" gives $10.
''', contains="EUR")


if __name__ == "__main__":
    unittest.main()
