"""Tests for live upgrades: rewritable reactions/keepers, stored shapes, whole chapters, and attack cases."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript._live_upgrades import stage_chapter_replace, stage_shape_install, turn_pin_scope
from englishscript._revision import offer_revision, restore_revision


def _run(source: str, *, folder: str | None = None, testing: bool = True):
    out = []
    prog = compile_source(source, folder=folder)
    world = prog.run(out=out.append, testing=testing)
    return out, world, prog


class LiveUpgradeTests(unittest.TestCase):
    def test_rewritable_reaction_install_restore_and_active_revision(self):
        src = """
An account has a balance (money) and a fee (money).
An account's balance is never less than $0.
An account's fee is never less than $0.
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called higher fee for balance fee:
  Set the account's fee to $12.

Set Main's balance to $80.
Let r1 be the active revision of balance fee.
Say "{r1}|{Main's fee}".

Install higher fee.
Set Main's balance to $60.
Let r2 be the active revision of balance fee.
Say "{r2}|{Main's fee}".

Restore balance fee to the original.
Set Main's balance to $40.
Let r3 be the active revision of balance fee.
Say "{r3}|{Main's fee}".
"""
        out, _, _ = _run(src)
        self.assertEqual(out, ["1|$5", "2|$12", "1|$5"])

    def test_rewritable_keeper_install_restore_and_trial_rollout(self):
        src = """
An account has a balance (money) and a bonus (money).
An account's balance is never less than $0.
An account's bonus is never less than $0.
There is an account called Main whose balance is $100 and whose bonus is $0.

Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).

A revision called bigger bonus for bonus rule:
  Keep each account's bonus as 10% of its balance.

Set Main's balance to $80.
Say "{Main's bonus}".

Install bigger bonus for 50% of calls with seed 7.
Set Main's balance to $100.
Set Main's balance to $120.
Set Main's balance to $140.
Set Main's balance to $160.
Let calls be the trial calls of bonus rule.
Let diffs be the trial differences of bonus rule.
Say "{calls}|{diffs}".

Install bigger bonus.
Set Main's balance to $60.
Say "{Main's bonus}".

Restore bonus rule to the original.
Set Main's balance to $40.
Say "{Main's bonus}".
"""
        out, _, _ = _run(src)
        self.assertEqual(out[0], "$4")
        calls_s, diffs_s = out[1].split("|")
        self.assertGreater(int(calls_s), 0)
        self.assertGreater(int(diffs_s), 0)
        self.assertEqual(out[2], "$6")
        self.assertEqual(out[3], "$2")

    def test_reaction_revision_breaking_rule_or_contract_refused_at_compile_time(self):
        bad_rule = """
An account has a balance (money) and a fee (money).
An account's fee is never less than $0.
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called negative fee for balance fee:
  Set the account's fee to -$1.
"""
        with self.assertRaises(EnglishError):
            compile_source(bad_rule)

        bad_contract = """
An account has a balance (money), a fee (money), and a bonus (money).
There is an account called Main whose balance is $100, whose fee is $0, and whose bonus is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called sneaky bonus for balance fee:
  Set the account's bonus to $9.
"""
        with self.assertRaises(EnglishError):
            compile_source(bad_contract)

        bad_private_keeper = """
A vault has a private secret (number) and a badge (number).
There is a vault called V1 whose secret is 42 and whose badge is 0.

Keep each vault's badge as its secret, called badge rule (rewritable).
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_private_keeper)
        self.assertIn("private", ctx.exception.message.lower())

    def test_reactive_cycles_refused(self):
        self_cycle = """
An account has a balance (money).
There is an account called Main whose balance is $100.

Whenever an account's balance changes, called self loop:
  This reaction may be rewritten.
  This reaction changes only the account's balance.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's balance to $10.
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(self_cycle)
        self.assertIn("circle", ctx.exception.message.lower())

        two_reaction_cycle = """
An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

Whenever an account's fee changes:
  Set the account's balance to $10.
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(two_reaction_cycle)
        self.assertIn("circle", ctx.exception.message.lower())

        candidate_cycle = """
An account has a balance (money), a fee (money), and a note (number).
There is an account called Main whose balance is $100, whose fee is $0, and whose note is 0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee and the account's note.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's note to 1.

Whenever an account's fee changes:
  Set the account's balance to $10.

A revision called cyclic fee for balance fee:
  Set the account's fee to $5.
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(candidate_cycle)
        self.assertIn("circle", ctx.exception.message.lower())

        keeper_self_cycle = """
An account has a balance (money) and a bonus (money).
There is an account called Main whose balance is $100 and whose bonus is $0.

Keep each account's bonus as its bonus + $1, called self bonus (rewritable).
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(keeper_self_cycle)
        msg = ctx.exception.message.lower()
        self.assertTrue("circle" in msg or "would not settle" in msg, msg)

        reaction_keeper_cycle = """
An account has a balance (money) and a bonus (money).
There is an account called Main whose balance is $100 and whose bonus is $0.

Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).

Whenever an account's bonus changes, called bonus nudge:
  This reaction may be rewritten.
  This reaction changes only the account's balance.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's balance to $200.
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(reaction_keeper_cycle)
        self.assertIn("circle", ctx.exception.message.lower())

    def test_reaction_runtime_rule_rollback_records_reason(self):
        src = """
An account has a balance (money) and a fee (money).
An account's balance is never less than $0.
An account's fee is never less than $0.
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called huge fee for balance fee:
  Set the account's fee to $50.

Install huge fee.
"""
        from englishscript.compiler import Rule
        prog = compile_source(src)
        world = prog.run(out=lambda _: None, testing=True)
        self.assertEqual(world.revisions["react balance fee"].active_rev, 2)
        world.rules.setdefault("account", []).append(
            Rule(lambda _w, t: t.fields["fee"] <= 20, "An account's fee is never more than $20.", prop="fee", owner_kind="account")
        )
        main = world.named["main"]
        before = world.noting()
        main.fields["balance"] = main.fields["balance"] - 20
        with self.assertRaises(EnglishError) as rctx:
            world.react(before)
        self.assertIn("never more than $20", rctx.exception.message)
        self.assertEqual(world.revisions["react balance fee"].active_rev, 1)
        self.assertIn("never more than $20", world.revision_rollback_reasons["react balance fee"])
        before_next = world.noting()
        main.fields["balance"] = main.fields["balance"] - 10
        world.react(before_next)
        self.assertEqual(main.fields["fee"], 5)

    def test_turn_under_way_finishes_with_old_reaction_body(self):
        src = """
An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.
"""
        prog = compile_source(src)
        world = prog.run(out=lambda _: None, testing=True)
        slot_id = "react balance fee"
        res = offer_revision(world, slot_id, "Set the account's fee to $12.")
        self.assertIsNone(res.error)
        with turn_pin_scope(world):
            world._commit_pending_swaps()
            self.assertEqual(world.revisions[slot_id].active_rev, 2)
            main = world.named["main"]
            before = world.noting()
            main.fields["balance"] = main.fields["balance"] - 10
            world.react(before)
            self.assertEqual(main.fields["fee"], 5)
        main = world.named["main"]
        before2 = world.noting()
        main.fields["balance"] = main.fields["balance"] - 10
        world.react(before2)
        self.assertEqual(main.fields["fee"], 12)

    def test_shape_add_constant_conditional_and_optional_properties(self):
        src = """
An account has a balance (money).
There is an account called Big whose balance is $200.
There is an account called Small whose balance is $30.

A revision called customer tiers for account:
  Add a tier (text) starting as "vip" when its balance is at least $100, otherwise "standard".
  Add a note (text, if any).

Install customer tiers.
Let r be the active revision of account.
Say "{r}|{Big's tier}|{Small's tier}".
There is an account called Fresh whose balance is $150.
Say "{Fresh's tier}".
Set Fresh's note to "welcome".
Say "{Fresh's note}".
"""
        out, _, _ = _run(src)
        self.assertEqual(out, ["2|vip|standard", "vip", "welcome"])

    def test_shape_rename_preserves_values_rules_and_rejects_old_name(self):
        src = """
An account has a balance (money).
An account's balance is never less than $0.
There is an account called Main whose balance is $150.

A revision called amount field for account:
  Rename balance to amount.

Install amount field.
Say "{Main's amount}".
Try:
  Say "{Main's balance}".
If that fails:
  Say "old name refused".
Try:
  Set Main's amount to -$10.
If that fails:
  Say "rule held after rename".
There is an account called Second whose amount is $40.
Say "{Second's amount}".
"""
        out, _, _ = _run(src)
        self.assertEqual(out, ["$150", "old name refused", "rule held after rename", "$40"])

    def test_shape_all_or_nothing_rollback_on_rule_or_unique_violation(self):
        rule_fail = """
An account has a balance (money) and a limit (money, if any).
An account's limit is never less than $10.
There is an account called A1 whose balance is $100.
There is an account called A2 whose balance is $50.

A revision called bad limit for account:
  Make limit required, starting as $5 when nothing.

Try:
  Say "running".
If that fails:
  Say "unused".
"""
        prog = compile_source(rule_fail)
        world = prog.run(out=lambda _: None, testing=True)
        spec = prog.compiler._live_shape_specs["bad limit"]
        err = stage_shape_install(world, spec)
        self.assertIsNone(err)
        with self.assertRaises(EnglishError):
            world.settle(None)
        self.assertIsNone(world.named["a1"].fields["limit"])
        self.assertIsNone(world.named["a2"].fields["limit"])
        self.assertEqual(world.live_upgrades.shapes["account"].active_rev, 1)

        unique_fail = """
A member has a code (text, if any).
No two members may have the same code.
There is a member called M1 whose code is "X".
There is a member called M2.

A revision called fill codes for member:
  Make code required, starting as "X" when nothing.
"""
        prog2 = compile_source(unique_fail)
        world2 = prog2.run(out=lambda _: None, testing=True)
        spec2 = prog2.compiler._live_shape_specs["fill codes"]
        self.assertIsNone(stage_shape_install(world2, spec2))
        with self.assertRaises(EnglishError):
            world2.settle(None)
        self.assertEqual(world2.named["m1"].fields["code"], "X")
        self.assertIsNone(world2.named["m2"].fields["code"])
        self.assertEqual(world2.live_upgrades.shapes["member"].active_rev, 1)

    def test_shape_refuses_silent_loss_and_allows_explicit_disposition(self):
        for bad in (
            """
An item has a note (text, if any).
A revision called drop note for item:
  Remove note.
""",
            """
An item has a note (text, if any).
A revision called require note for item:
  Make note required.
""",
            """
An item has a label (text).
A revision called narrow label for item:
  Narrow label from text to number.
""",
        ):
            with self.assertRaises(EnglishError):
                compile_source(bad)

        explicit_ok = """
An item has a tag (text) and a note (text, if any).
There is an item called First whose tag is "alpha" and whose note is "first".
There is an item called Second whose tag is "beta".
Let archive be an empty list of text.

A revision called tidy item for item:
  Make note required, starting as "empty" when nothing.
  Remove tag, archiving its values into archive.

Install tidy item.
Say "{First's note}|{Second's note}|{the number of items in archive}".
Try:
  Say "{First's tag}".
If that fails:
  Say "tag removed".
"""
        out, _, _ = _run(explicit_ok)
        self.assertEqual(out, ["first|empty|2", "tag removed"])

    def test_shape_protections_preserved_across_rename_and_add(self):
        private_archive = """
A vault has a private pin (text).
Let leaked be an empty list of text.
A revision called leak pin for vault:
  Remove pin, archiving its values into leaked.
"""
        with self.assertRaises(EnglishError) as ctx:
            compile_source(private_archive)
        self.assertIn("private", ctx.exception.message.lower())

        perm_src = """
A record card has a permanent serial code (text).
There is a record card called C1 whose serial code is "S-1".

A revision called rename serial for record card:
  Rename serial code to card id.

Install rename serial.
Set C1's card id to "S-2".
"""
        with self.assertRaises(EnglishError) as pctx:
            compile_source(perm_src)
        self.assertIn("permanent", pctx.exception.message.lower())

        forgettable_leak_src = """Use structured English.
A customer has a forgettable email (text, if any).
There is a customer called Bob whose email is "bob@example.com".

A revision called rename email for customer:
  Rename email to contact.

Install rename email.
Say "{Bob's contact}".
"""
        with self.assertRaises(EnglishError) as fctx:
            compile_source(forgettable_leak_src)
        self.assertIn("forgettable", fctx.exception.message.lower())

        forgettable_src = """Use structured English.
A customer has a forgettable email (text, if any).
There is a customer called Alice whose email is "alice@example.com".
There is a customer called Bob whose email is "bob@example.com".

A revision called rename email for customer:
  Rename email to contact.

Forget Alice's email.
Install rename email.
Set Alice's contact to "came-back@example.com".
"""
        with self.assertRaises(EnglishError) as rctx:
            _run(forgettable_src)
        self.assertIn("forgotten", rctx.exception.message.lower())

        forgettable_keep_src = """Use structured English.
A customer has a forgettable email (text, if any).
There is a customer called Alice whose email is "alice@example.com".
There is a customer called Bob whose email is "bob@example.com".

A revision called rename email for customer:
  Rename email to contact.

Forget Alice's email.
Install rename email.
"""
        _, fworld, _ = _run(forgettable_keep_src)
        self.assertIsNone(fworld.named["alice"].fields["contact"])
        self.assertEqual(fworld.named["bob"].fields["contact"], "bob@example.com")
        self.assertIn(("customer", "contact"), getattr(fworld, "_forgettable_fields", set()))

        expiring_src = """Use structured English.
A session has a forgettable token (text, if any), expiring after 5 minutes.
There is a session called S1 whose token is "tok-1".

A revision called rename token for session:
  Rename token to auth code.

Install rename token.
"""
        _, exp_world, _ = _run(expiring_src)
        self.assertEqual(exp_world.named["s1"].fields["auth code"], "tok-1")
        self.assertIn(("session", "auth code"), getattr(exp_world, "_forgettable_expirations", {}))

        unique_src = """
A user has a handle (text).
No two users may have the same handle.
There is a user called U1 whose handle is "ada".
There is a user called U2 whose handle is "grace".

A revision called rename handle for user:
  Rename handle to username.

Install rename handle.
Try:
  Set U2's username to "ada".
If that fails:
  Say "still unique".
"""
        out, _, _ = _run(unique_src)
        self.assertEqual(out, ["still unique"])

        lifecycle_bad = """
An order status is one of draft, sent or paid.
An order status begins as draft.
An order status may move from draft to sent.
An order status may move from sent to paid.
An order has a status (order status).
There is an order called First Order.

A revision called rename status for order:
  Rename status to stage.

Install rename status.
If First Order's stage is draft:
  Set First Order's stage to sent.
Set First Order's stage to draft.
"""
        with self.assertRaises(EnglishError) as lctx:
            _run(lifecycle_bad)
        self.assertIn("move", lctx.exception.message.lower())

        lifecycle_ok = """
An order status is one of draft, sent or paid.
An order status begins as draft.
An order status may move from draft to sent.
An order status may move from sent to paid.
An order has a status (order status).
There is an order called First Order.

A revision called rename status for order:
  Rename status to stage.

Install rename status.
If First Order's stage is draft:
  Set First Order's stage to sent.
Say "{First Order's stage}".
"""
        l_out, _, _ = _run(lifecycle_ok)
        self.assertEqual(l_out, ["sent"])

        history_refused = """
An account has a balance (money).
An account's balance may never decrease.
A revision called rename balance for account:
  Rename balance to amount.
"""
        with self.assertRaises(EnglishError):
            compile_source(history_refused)

    def test_chapter_replace_switches_verbs_workouts_reactions_keepers_and_shapes_together(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pricing.english").write_text(
                """This chapter shares only order, apply fee, final price.

An order has a subtotal (money), a fee (money), and a total (money).
An order's subtotal is never less than $0.
An order's fee is never less than $0.

Whenever an order's subtotal changes:
  Set the order's fee to $5.

To apply fee to an order (order):
  Set the order's total to the order's subtotal + the order's fee.

To work out the final price (money) for an order (order):
  The answer is the order's subtotal + $5.
""",
                encoding="utf-8",
            )
            (p / "pricing_v2.english").write_text(
                """This chapter shares only order, apply fee, final price.

An order has a subtotal (money), a fee (money), a total (money), and a tag (text).
An order starts with a tag of "v2".
An order's subtotal is never less than $0.
An order's fee is never less than $0.

Whenever an order's subtotal changes:
  Set the order's fee to $10.

To apply fee to an order (order):
  Set the order's total to the order's subtotal + the order's fee.

To work out the final price (money) for an order (order):
  The answer is the order's subtotal + $10.
""",
                encoding="utf-8",
            )
            main = """
Use the pricing chapter.

There is an order called First whose subtotal is $0, whose fee is $0, and whose total is $0.
Set First's subtotal to $100.
Apply fee to First.
Let w1 be the final price for First.
Say "{First's fee}|{First's total}|{w1}".

Replace the pricing chapter with "pricing_v2.english".
Let ch rev be the active revision of the pricing chapter.
Set First's subtotal to $200.
Apply fee to First.
Let w2 be the final price for First.
Say "{ch rev}|{First's fee}|{First's total}|{w2}".
"""
            out, world, _ = _run(main, folder=td)
            self.assertEqual(out, ["$5|$105|$105", "2|$10|$210|$210"])
            self.assertEqual(world.named["first"].fields["tag"], "v2")

    def test_chapter_replace_refuses_dropped_shared_symbol_weakened_law_or_cycle(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pricing.english").write_text(
                """This chapter shares only order, apply fee.

An order has a subtotal (money) and a fee (money).
An order's subtotal is never less than $0.
An order's fee is never less than $0.

To apply fee to an order (order):
  Set the order's fee to $5.
""",
                encoding="utf-8",
            )
            (p / "missing_share.english").write_text(
                """This chapter shares only order.

An order has a subtotal (money) and a fee (money).
An order's subtotal is never less than $0.
An order's fee is never less than $0.
""",
                encoding="utf-8",
            )
            (p / "weakened_law.english").write_text(
                """This chapter shares only order, apply fee.

An order has a subtotal (money) and a fee (money).
An order's subtotal is never less than $0.

To apply fee to an order (order):
  Set the order's fee to $5.
""",
                encoding="utf-8",
            )
            (p / "cyclic.english").write_text(
                """This chapter shares only order, apply fee.

An order has a subtotal (money) and a fee (money).
An order's subtotal is never less than $0.
An order's fee is never less than $0.

Whenever an order's subtotal changes:
  Set the order's fee to $5.

Whenever an order's fee changes:
  Set the order's subtotal to $10.

To apply fee to an order (order):
  Set the order's fee to $5.
""",
                encoding="utf-8",
            )
            for fname in ("missing_share.english", "weakened_law.english", "cyclic.english", "../escape.english"):
                main = f"""
Use the pricing chapter.
There is an order called First whose subtotal is $100 and whose fee is $0.
Replace the pricing chapter with "{fname}".
"""
                with self.assertRaises(EnglishError):
                    _run(main, folder=td)

    def test_chapter_replace_atomic_rollback_when_existing_thing_breaks_new_rule(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "pricing.english").write_text(
                """This chapter shares only order, apply fee.

An order has a subtotal (money) and a fee (money).
An order's subtotal is never less than $0.
An order's fee is never less than $0.

Whenever an order's subtotal changes:
  Set the order's fee to $5.

To apply fee to an order (order):
  Set the order's fee to $5.
""",
                encoding="utf-8",
            )
            (p / "strict_v2.english").write_text(
                """This chapter shares only order, apply fee.

An order has a subtotal (money), a fee (money), and a tag (text).
An order starts with a tag of "v2".
An order's subtotal is never less than $50.
An order's fee is never less than $0.

Whenever an order's subtotal changes:
  Set the order's fee to $10.

To apply fee to an order (order):
  Set the order's fee to $10.
""",
                encoding="utf-8",
            )
            main = """
Use the pricing chapter.
There is an order called Small whose subtotal is $20 and whose fee is $0.
Replace the pricing chapter with "strict_v2.english".
"""
            prog = compile_source(main, folder=td)
            with self.assertRaises(EnglishError):
                prog.run(out=lambda _: None, testing=True)

            base_main = """
Use the pricing chapter.
There is an order called Small whose subtotal is $20 and whose fee is $0.
"""
            prog2 = compile_source(base_main, folder=td)
            world = prog2.run(out=lambda _: None, testing=True)
            prog2.compiler._replaceable_chapters = {"pricing": prog2.compiler.kinds["order"].unit}
            from englishscript._live_upgrades import prepare_compiled_program
            prepare_compiled_program(world, prog2.compiler)
            err = stage_chapter_replace(world, "pricing", "strict_v2.english", None)
            self.assertIsNone(err)
            with self.assertRaises(EnglishError):
                world.settle(None)
            self.assertEqual(world.live_upgrades.chapters["pricing"].active_rev, 1)
            self.assertNotIn("tag", world.named["small"].fields)
            before = world.noting()
            world.named["small"].fields["subtotal"] = 25
            world.react(before)
            self.assertEqual(world.named["small"].fields["fee"], 5)

    def test_attack_1_strands_waiting_in_old_version(self):
        src = """
An account has a balance (money) and a fee (money).
There is an account called A1 whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called higher fee for balance fee:
  Set the account's fee to $12.

Install higher fee.
"""
        prog = compile_source(src)
        world = prog.run(out=lambda _: None, testing=True)
        self.assertEqual(world.revisions["react balance fee"].active_rev, 2)

        class _FakeStrand:
            def __init__(self, pins):
                self.revision_pins = pins
                self.revision_fuel = None
                self.place = None

        class _FakeStrands:
            def __init__(self, cur):
                self.current = cur
                self.count = 0

        a1 = world.named["a1"]
        world.strands = _FakeStrands(_FakeStrand({"react balance fee": 1}))
        before1 = world.noting()
        a1.fields["balance"] = a1.fields["balance"] - 10
        world.react(before1)
        self.assertEqual(a1.fields["fee"], 5)

        world.strands = _FakeStrands(_FakeStrand({}))
        before2 = world.noting()
        a1.fields["balance"] = a1.fields["balance"] - 10
        world.react(before2)
        self.assertEqual(a1.fields["fee"], 12)
        world.strands = None

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "calc.english").write_text(
                """This chapter shares only rate.
To work out the rate (number):
  The answer is 1.
""",
                encoding="utf-8",
            )
            (p / "calc_v2.english").write_text(
                """This chapter shares only rate.
To work out the rate (number):
  The answer is 2.
""",
                encoding="utf-8",
            )
            ch_src = """
Use the calc chapter.

Let r0 be the rate.
Replace the calc chapter with "calc_v2.english".
Let r1 be the rate.
Say "{r0}|{r1}".
"""
            ch_out, ch_world, _ = _run(ch_src, folder=td)
            self.assertEqual(ch_out, ["1|2"])
            from englishscript._live_upgrades import _active_chapter_data
            unit = ch_world.live_upgrades.chapters["calc"].unit

            class _FakeStrand:
                def __init__(self, pins):
                    self.revision_pins = pins

            class _FakeStrands:
                def __init__(self, cur):
                    self.current = cur
                    self.count = 0

            ch_world.strands = _FakeStrands(_FakeStrand({("chapter", "calc"): 1}))
            self.assertEqual(_active_chapter_data(ch_world, unit).rev_id, 1)
            ch_world.strands = _FakeStrands(_FakeStrand({}))
            self.assertEqual(_active_chapter_data(ch_world, unit).rev_id, 2)

    def test_attack_2_try_rollback_over_install(self):
        for forbidden in (
            """
An account has a balance (money) and a fee (money).
Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.
A revision called higher fee for balance fee:
  Set the account's fee to $12.
Try:
  Install higher fee.
If that fails:
  Say "caught".
""",
            """
An account has a balance (money).
A revision called tier field for account:
  Add a tier (text) starting as "std".
Try:
  Install tier field.
If that fails:
  Say "caught".
""",
            """
An account has a balance (money).
A revision called rename balance for account:
  Rename balance to amount.
Try:
  Restore account to the original.
If that fails:
  Say "caught".
""",
        ):
            with self.assertRaises(EnglishError):
                compile_source(forbidden)

        src = """
An account has a balance (money) and a fee (money).
An account's balance is never less than $0.
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called higher fee for balance fee:
  Set the account's fee to $12.

Install higher fee.
Try:
  Set Main's balance to $50.
  Set Main's balance to -$1.
If that fails:
  Say "rolled back data".
Let rev be the active revision of balance fee.
Say "{rev}|{Main's balance}|{Main's fee}".
"""
        out, _, _ = _run(src)
        self.assertEqual(out, ["rolled back data", "2|$100|$0"])

    def test_attack_3_install_inside_reaction_refused(self):
        compile_refused = """
An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called higher fee for balance fee:
  Set the account's fee to $12.

Whenever an account's fee changes:
  Install higher fee.
"""
        with self.assertRaises(EnglishError):
            compile_source(compile_refused)

        runtime_src = """
An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called tier field for account:
  Add a tier (text) starting as "std".
"""
        prog = compile_source(runtime_src)
        world = prog.run(out=lambda _: None, testing=True)
        world.reacting = 1
        try:
            res_rx = offer_revision(world, "react balance fee", "Set the account's fee to $12.")
            self.assertIsNotNone(res_rx.error)
            self.assertIn("reaction", res_rx.error.lower())
            err_sh = stage_shape_install(world, prog.compiler._live_shape_specs["tier field"])
            self.assertIsNotNone(err_sh)
            self.assertIn("reaction", err_sh.lower())
            res_res = restore_revision(world, "react balance fee", 1)
            self.assertIsNotNone(res_res)
            self.assertIn("reaction", str(res_res).lower())
        finally:
            world.reacting = 0

    def test_attack_4_two_installs_in_one_turn(self):
        src = """
An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

A revision called tier field for account:
  Add a tier (text) starting as "std".

A revision called note field for account:
  Add a note (text, if any).
"""
        prog = compile_source(src)
        world = prog.run(out=lambda _: None, testing=True)
        res1 = offer_revision(world, "react balance fee", "Set the account's fee to $8.")
        self.assertIsNone(res1.error)
        res2 = offer_revision(world, "react balance fee", "Set the account's fee to $12.")
        self.assertIsNotNone(res2.error)
        self.assertIn("already waiting", res2.error.lower())

        sh1 = stage_shape_install(world, prog.compiler._live_shape_specs["tier field"])
        self.assertIsNone(sh1)
        sh2 = stage_shape_install(world, prog.compiler._live_shape_specs["note field"])
        self.assertIsNotNone(sh2)
        self.assertIn("already waiting", sh2.lower())

    def test_attack_5_trial_running_blocks_shape_and_chapter_upgrade(self):
        src = """
An account has a balance (money) and a bonus (money).
An account's balance is never less than $0.
An account's bonus is never less than $0.
There is an account called Main whose balance is $100 and whose bonus is $0.

Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).

A revision called bigger bonus for bonus rule:
  Keep each account's bonus as 10% of its balance.

A revision called tier field for account:
  Add a tier (text) starting as "std".

Install bigger bonus for 50% of calls with seed 7.
Install tier field.
"""
        with self.assertRaises(EnglishError) as ctx:
            _run(src)
        self.assertIn("trial", ctx.exception.message.lower())

    def test_attack_6_restore_older_version_after_shape_change(self):
        add_then_restore = """
An account has a balance (money).
There is an account called Main whose balance is $100.

A revision called tier field for account:
  Add a tier (text) starting as "vip".

Install tier field.
Restore account to the original.
"""
        with self.assertRaises(EnglishError) as ctx:
            _run(add_then_restore)
        self.assertIn("lose existing values", ctx.exception.message.lower())

        rename_then_restore = """
An account has a balance (money).
An account's balance is never less than $0.
There is an account called Main whose balance is $100.

A revision called amount field for account:
  Rename balance to amount.

Install amount field.
Set Main's amount to $175.
Restore account to the original.
Let rev be the active revision of account.
Say "{rev}|{Main's balance}".
"""
        out, _, _ = _run(rename_then_restore)
        self.assertEqual(out, ["1|$175"])

    def test_attack_7_private_values_never_leak_in_error_messages(self):
        secret_num = "987654"
        direct_src = f"""
A vault has a private secret (number).
A vault's secret is never less than 100.
There is a vault called V1 whose secret is {secret_num}.
Set V1's secret to 12.
"""
        with self.assertRaises(EnglishError) as ctx:
            _run(direct_src)
        rendered = ctx.exception.render()
        self.assertNotIn(secret_num, ctx.exception.message)
        self.assertNotIn(secret_num, ctx.exception.hint or "")
        self.assertNotIn(secret_num, rendered)
        self.assertNotIn("12", ctx.exception.hint or "")

        renamed_src = f"""
A vault has a private secret (number).
A vault's secret is never less than 100.
There is a vault called V1 whose secret is {secret_num}.

A revision called code field for vault:
  Rename secret to code.

Install code field.
Set V1's code to 12.
"""
        with self.assertRaises(EnglishError) as ctx2:
            _run(renamed_src)
        rendered2 = ctx2.exception.render()
        self.assertNotIn(secret_num, ctx2.exception.message)
        self.assertNotIn(secret_num, ctx2.exception.hint or "")
        self.assertNotIn(secret_num, rendered2)
        self.assertNotIn("12", ctx2.exception.hint or "")

        late_rule_src = f"""
A vault has a private secret (number).
There is a vault called V1 whose secret is {secret_num}.
A vault's secret is never more than 500.
"""
        with self.assertRaises(EnglishError) as ctx3:
            _run(late_rule_src)
        rendered3 = ctx3.exception.render()
        self.assertNotIn(secret_num, ctx3.exception.message)
        self.assertNotIn(secret_num, ctx3.exception.hint or "")
        self.assertNotIn(secret_num, rendered3)

    def test_cli_end_to_end_live_upgrades(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            f1 = p / "g1.english"
            f1.write_text(
                """An account has a balance (money), a fee (money), and a bonus (money).
An account's balance is never less than $0.
An account's fee is never less than $0.
An account's bonus is never less than $0.
There is an account called Main whose balance is $100, whose fee is $0, and whose bonus is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).

A revision called higher fee for balance fee:
  Set the account's fee to $12.

A revision called bigger bonus for bonus rule:
  Keep each account's bonus as 10% of its balance.

Set Main's balance to $80.
Say "{Main's fee}|{Main's bonus}".
Install higher fee.
Install bigger bonus.
Set Main's balance to $60.
Say "{Main's fee}|{Main's bonus}".
""",
                encoding="utf-8",
            )
            res = subprocess.run(
                [sys.executable, "-m", "englishscript", str(f1)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip().splitlines(), ["$5|$4", "$12|$6"])


if __name__ == "__main__":
    unittest.main()
