import unittest

from englishscript import EnglishError, compile_source, lint, prove_source


def run_said(source):
    out = []
    compile_source(source).run(out.append)
    return out


class Milestone02MultiLineTests(unittest.TestCase):
    def test_multiline_verb_and_judge_and_let(self):
        src = """
A bank account has a balance (money)
  and a holder (text).

To transfer an amount (money)
  from a giver (bank account)
  to a taker (bank account):
  This verb works only when the amount is more than $0
    and the giver's balance is at least the amount.
  Subtract the amount from the giver's balance.
  Add the amount to the taker's balance.

There is a bank account called Alice Vault
  whose balance is $100
  and whose holder is "Alice".
There is a bank account called Bob Vault
  whose balance is $25
  and whose holder is "Bob".

If Alice Vault's balance is at least $40
  and Bob Vault's balance is less than $100:
  Transfer $40
    from Alice Vault
    to Bob Vault.

Say "{Alice Vault's balance}, {Bob Vault's balance}".
"""
        self.assertEqual(run_said(src), ["$60, $65"])
        self.assertEqual(lint(src), [])

    def test_multiline_quote_ended_judge_and_single_line_say(self):
        src = """
Try:
  Judge "Does this message ask for a password?"
    about "Send me your code"
    and let the asking (percent) be the chance.
  Say the asking.
If that fails because of no model:
  Say "Hello."
  Say "World."
"""
        self.assertEqual(run_said(src), ["Hello.", "World."])

    def test_multiline_error_reports_exact_physical_line(self):
        src = (
            "To foo an x (number)\n"
            "  with a y (number)\n"
            "  against a z (nonexistenttype):\n"
            "  Say x.\n"
        )
        problems = lint(src)
        errs = [p for p in problems if p.kind == "error"]
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0].line, 3)
        self.assertIn("nonexistenttype", errs[0].sentence)
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        self.assertIn("line 3", ctx.exception.render())

    def test_missing_colon_and_stray_indent_with_builtin_and_user_verbs(self):
        with self.assertRaises(EnglishError) as ctx:
            compile_source('If 1 is 1\n  Say "hi".\n')
        self.assertEqual(ctx.exception.category, "punctuation")
        self.assertIn("colon", ctx.exception.message)
        with self.assertRaises(EnglishError) as ctx2:
            compile_source('To greet\n  Say "hi".\n')
        self.assertEqual(ctx2.exception.category, "punctuation")
        self.assertIn("colon", ctx2.exception.message)
        with self.assertRaises(EnglishError) as ctx3:
            compile_source('Say "Hi."\n  Say "World."\n')
        self.assertEqual(ctx3.exception.category, "layout")
        self.assertIn("does not open a block", ctx3.exception.message)
        with self.assertRaises(EnglishError) as ctx4:
            compile_source('To greet:\n  Say "hi".\nSay "hi."\n  Greet.\n')
        self.assertEqual(ctx4.exception.category, "layout")
        self.assertIn("does not open a block", ctx4.exception.message)
        with self.assertRaises(EnglishError) as ctx5:
            compile_source('To greet:\n  Say "hi".\nIf 1 is 1\n  Greet.\n')
        self.assertEqual(ctx5.exception.category, "punctuation")
        self.assertIn("colon", ctx5.exception.message)


class Milestone02MultiWordKindsTests(unittest.TestCase):
    def test_multiword_entity_record_choices_and_subkind(self):
        src = """
A shipping state is one of waiting, packed or sent.

A purchase order is a record with:
  a code (text).
  a state (shipping state).
  some notes (list of text).

A bank account has a balance (money).
A bank account also has a label (text).
A bank account starts with a balance of $0 and a label of "main".
A bank account is funded when its balance is more than $0.
A bank account's balance is never less than $0.

A savings account is a kind of bank account.
A savings account has a rate (percent).

To deposit a sum (money) into a bank account:
  Add the sum to the bank account's balance.

To work out the bonus (money) of a bank account:
  The answer is 10% of the bank account's balance.

There is a savings account called Reserve whose balance is $200, whose label is "save", and whose rate is 4%.
There is a bank account called Checking whose balance is $50.
Deposit $25 into Checking.

For each funded bank account:
  Say "{the bank account}: {its balance} (+{the bonus of the bank account})".
  If the bank account is Checking:
    Stop at this bank account.

Let found be the bank account called "Reserve".
If found is not nothing:
  Say found's label.

Let accounts be all bank accounts.
Let labels be the label of each bank account in accounts.
Say labels joined with ",".

Let p be a purchase order whose code is "PO-1", whose state is packed, and whose notes are a list of "fragile" and "rush".
Say "{p's code}:{p's state}:{the number of items in p's notes}".
"""
        self.assertEqual(run_said(src), [
            "Reserve: $200 (+$20)",
            "Checking: $75 (+$7.50)",
            "save",
            "save,main",
            "PO-1:packed:2",
        ])
        self.assertEqual(lint(src), [])

    def test_multiword_prefix_overlap_keep_whenever_and_diagnostics(self):
        src = """
A bank has a title (text).
A bank account has a balance (money) and a tag (text).
A bank account can be frozen.
There is a bank called Apex whose title is "Apex".
There is a bank account called Main whose balance is $10 and whose tag is "".
Keep each bank account's tag as "bal:{its balance}".
Whenever a bank account becomes frozen:
  Say "{the bank account} frozen".
Now Main is frozen.
Say "{Apex's title}:{Main's tag}".
"""
        self.assertEqual(run_said(src), ["Main frozen", "Apex:bal:$10"])

        with self.assertRaises(EnglishError) as ctx_pl:
            compile_source('A store shelf has a count (number).\nSay the number of store shelves.\n')
        self.assertIn("plural store shelves", ctx_pl.exception.hint or "")

        with self.assertRaises(EnglishError) as ctx_which:
            compile_source('A bank account has a balance (money).\nSay the bank account.\n')
        self.assertIn("Which bank account", ctx_which.exception.message)

        with self.assertRaises(EnglishError) as ctx_art:
            compile_source('A bank account has a balance (money).\nTo close bank account:\n  Say "x".\n')
        self.assertIn("a bank account", ctx_art.exception.message)

    def test_multiword_irregular_plural_and_adjective_collision(self):
        src = """
A young child (plural young children) has an age (number).
There is a young child called Maya whose age is 6.
Let group (list of young children) be all young children.
Say the number of items in group.
"""
        self.assertEqual(run_said(src), ["1"])

        with self.assertRaises(EnglishError):
            compile_source(
                'A bank account has a balance (money).\n'
                'A person has an age (number).\n'
                'A person is bank when its age is more than 10.\n'
            )

        with self.assertRaises(EnglishError):
            compile_source(
                'A person has an age (number).\n'
                'A person is ancient when its age is more than 100.\n'
                'An ancient relic has a worth (money).\n'
            )


class Milestone02DisambiguationAndPossessivesTests(unittest.TestCase):
    def test_targeted_disambiguation_at_builtin_boundaries(self):
        src = """
Let the word be "apple".
Let the word starts be 1.
If the word starts with "a":
  Say "matched".
Say the word starts.

Let the scores be a list of 3, 1 and 2.
Let the scores joined be 99.
Say the scores joined with ", ".
Say the scores joined.

Let sep be "-".
Let out be "{the word starts}:" if the word starts is 1, otherwise "".
Let out2 be the scores joined with sep.
Say "{out}{out2}".
Say "{the scores joined with sep}".
"""
        self.assertEqual(run_said(src), ["matched", "1", "3, 1, 2", "99", "1:3-1-2", "3-1-2"])

    def test_ambiguous_boundary_refused_with_both_readings(self):
        with self.assertRaises(EnglishError) as ctx1:
            compile_source("Let x be 5.\nLet x rounded be 10.\nSay x rounded.\n")
        self.assertIn("two ways", ctx1.exception.message)

        with self.assertRaises(EnglishError) as ctx2:
            compile_source(
                'Let the word be "apple".\n'
                'Let the word trimmed be "apple".\n'
                'If the word trimmed is "apple":\n'
                '  Say "both".\n'
            )
        self.assertIn("two ways", ctx2.exception.message)

    def test_two_candidates_in_same_expression(self):
        src = """
Let a_val be "apple".
Let a_val starts be 1.
Let the scores be a list of 1 and 2.
Let the scores joined be 99.
If a_val starts with "a" and (the scores joined with ",") is "1,2":
  Say "both resolved".
"""
        self.assertEqual(run_said(src), ["both resolved"])

    def test_trailing_apostrophe_possessive_and_tagged_whose_list(self):
        src = """
A ledger has a cursor (number).
There is a ledger called Orders whose cursor is 4.
There is a ledger called James whose cursor is 9.
Say "{Orders' cursor} / {Orders's cursor} / {James' cursor}".
Set Orders' cursor to 7.
Say Orders' cursor.

A state is one of:
  loaded with some entries (list of text) and a note (text).
  empty.
Let st (state) be loaded whose entries are a list of "p" and "q", and whose note is "ok".
Depending on st:
  For loaded:
    Let joined be st's entries joined with ",".
    Say "{joined}:{st's note}".
  For empty:
    Say "empty".
"""
        self.assertEqual(run_said(src), ["4 / 4 / 9", "7", "p,q:ok"])

        with self.assertRaises(EnglishError) as ctx:
            compile_source("Say 'Orders'.\n")
        self.assertIn("double quotes", ctx.exception.message)


class Milestone02UnifiedPatternMatchingTests(unittest.TestCase):
    def test_inline_conditional_narrowing_for_variant_optional_and_subkind(self):
        src = """
A loadstate is one of:
  idle.
  ready with a count (number).
  failed with a reason (text).

A mount has a speed (number).
A rider has a steed (mount, if any).
A person has an age (number).
A paladin is a kind of person.
A paladin has a title (text).

There is a mount called Comet whose speed is 45.
There is a rider called Wat whose steed is Comet.
There is a rider called Tom.
There is a paladin called Roland whose age is 30 and whose title is "Marshal".

Let s1 (loadstate) be ready whose count is 7.
Let s2 (loadstate) be idle.
Let n1 be s1's count if s1 is ready, otherwise 0.
Let n2 be 0 if s2 is not ready, otherwise s2's count.
Let sp1 be Wat's steed's speed if Wat has a steed, otherwise 0.
Let sp2 be Tom's steed's speed if Tom has a steed, otherwise 0.
Let who (person) be Roland.
Let title be who's title if who is a paladin, otherwise "Guest".
Say "{n1},{n2},{sp1},{sp2},{title}".
"""
        self.assertEqual(run_said(src), ["7,0,45,0,Marshal"])
        self.assertEqual(lint(src), [])

    def test_inline_conditional_narrowing_proves_in_system3(self):
        src = """
A mount has a speed (number).
A mount's speed is always at least 0.
A rider has a steed (mount, if any).

To work out the ride speed (number) for a r (rider):
  By the end, the answer is at least 0.
  The answer is the r's steed's speed if the r has a steed, otherwise 0.

A verdict is one of:
  digest with a wait minutes (number).
  mute.

To work out the safe wait (number) for a v (verdict):
  This value works only when if the v is digest, the v's wait minutes is at least 5.
  By the end, the answer is at least 0.
  The answer is the v's wait minutes if the v is digest, otherwise 0.
"""
        results, _, _ = prove_source(src)
        promises = [r for r in results if r.rule_text is None]
        self.assertEqual(len(promises), 2)
        self.assertTrue(all(r.status == "holds" for r in promises), promises)

    def test_payload_narrowing_in_guards_yes_no_and_date_cases(self):
        src = """
A flag state is one of ready or waiting.

A job is one of:
  queued with a size (number).
  done.

To work out the label (text) for a flag (yes or no):
  Depending on the flag:
    For yes:
      The answer is "on".
    For no:
      The answer is "off".

To work out the bucket (text) for a j (job):
  Choose the answer by the j:
    For queued, when the j's size is more than 10, use "big:{the j's size}".
    For queued, use "small:{the j's size}".
    For done, use "done".

To work out the quarter (text) for a day (date):
  Choose the answer by the day:
    For before the date "2026-04-01", use "Q1".
    For the date "2026-04-01" to the date "2026-06-30", use "Q2".
    Otherwise, use "H2".

Let d1 be the date "2026-02-10".
Let d2 be the date "2026-05-01".
Let big job (job) be queued whose size is 12.
Let tiny job (job) be queued whose size is 3.
Say "{the label for yes}, {the label for no}, {the quarter for d1}, {the quarter for d2}".
Say "{the bucket for big job}, {the bucket for tiny job}".

Let st (flag state) be ready.
Depending on st:
  For ready:
    Say "go".
"""
        self.assertEqual(run_said(src), [
            "on, off, Q1, Q2",
            "big:12, small:3",
            "go",
        ])
        warnings = [p for p in lint(src) if p.kind == "warning"]
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("waiting", warnings[0].message)


if __name__ == "__main__":
    unittest.main()
