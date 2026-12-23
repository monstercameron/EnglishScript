import asyncio
from fractions import Fraction
import unittest

from englishscript import compile_source
from englishscript._checked_rules import (
    CheckedRuleEvidence,
    apply,
    apply_async,
    bind,
    install,
    register_fallback_verb,
    withdraw,
)
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
    distill_rule,
)
from englishscript._distill_mining import mine_proposals
from englishscript._revision import seal_contract
from englishscript.lexer import EnglishError
from englishscript.runtime import World


KEYS = {"reviewer": b"r" * 32}
PRELUDE = "A department is one of billing, engineering, or support."


def make_classify_world(*, effects=frozenset({"judge"}), post_texts=()):
    contract = seal_contract(
        "classify",
        (("", "subject", "text"),),
        "department",
        post_texts=post_texts,
        changes_only=(),
        never_fails=True,
        allowed_effects=effects,
    )
    world = World(out=lambda _text: None)
    slot = register_fallback_verb(world, contract, type_prelude=PRELUDE)
    return world, slot


def make_classification_evidence(
    slot,
    proposal,
    train_pairs,
    holdout_pairs,
    *,
    drift=DistillationDriftPolicy(sample_every=2, maximum_samples=8, maximum_disagreements=0),
    policy=DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
    trusted=None,
):
    authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])
    train_rows = [
        authority.confirm(f"train-{idx}", {"subject": text}, label)
        for idx, (text, label) in enumerate(train_pairs)
    ]
    hold_rows = [
        authority.confirm(f"hold-{idx}", {"subject": text}, label)
        for idx, (text, label) in enumerate(holdout_pairs)
    ]
    training = authority.seal_dataset(slot, "training", train_rows)
    holdout = authority.seal_dataset(slot, "holdout", hold_rows, proposal=proposal)
    return CheckedRuleEvidence(
        training,
        holdout,
        proposal,
        policy,
        drift,
        trusted if trusted is not None else dict(KEYS),
        type_prelude=PRELUDE,
    )


class LearnedRuleFallbackTests(unittest.TestCase):
    def test_mines_text_contains_rule_and_admits_in_front_of_judge_fallback(self):
        world, slot = make_classify_world()
        authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])
        train_rows = [
            authority.confirm("t1", {"subject": "Monthly invoice question"}, "billing"),
            authority.confirm("t2", {"subject": "Duplicate invoice charge"}, "billing"),
            authority.confirm("t3", {"subject": "Update invoice address"}, "billing"),
            authority.confirm("t4", {"subject": "Password reset help"}, "support"),
        ]
        training = authority.seal_dataset(slot, "training", train_rows)
        mined = mine_proposals(slot, training, trusted_confirmers=KEYS, minimum_support=3)
        self.assertTrue(mined)
        invoice_proposal = next(
            item.proposal for item in mined
            if item.proposal.guard == FieldCondition("subject", "contains", "invoice")
        )
        self.assertEqual(invoice_proposal.source, "The answer is billing.")

        holdout = authority.seal_dataset(
            slot,
            "holdout",
            [
                authority.confirm("h1", {"subject": "Invoice copy needed"}, "billing"),
                authority.confirm("h2", {"subject": "Paid invoice receipt"}, "billing"),
            ],
            proposal=invoice_proposal,
        )
        evidence = CheckedRuleEvidence(
            training,
            holdout,
            invoice_proposal,
            DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
            DistillationDriftPolicy(sample_every=2, maximum_samples=8, maximum_disagreements=0),
            KEYS,
            type_prelude=PRELUDE,
        )
        bind(world, {"invoice route": evidence})
        admitted = install(world, "invoice route", "classify")
        self.assertTrue(admitted.provenance.startswith("distilled_rule("))

        fallback_calls = []

        def judge_fallback(inputs):
            fallback_calls.append(inputs["subject"])
            if "invoice" in inputs["subject"].lower():
                return "billing"
            return "support"

        first = apply(world, "classify", {"subject": "Invoice for April"}, judge_fallback)
        self.assertEqual(first, "billing")
        self.assertEqual(fallback_calls, [])

        miss = apply(world, "classify", {"subject": "Login issue"}, judge_fallback)
        self.assertEqual(miss, "support")
        self.assertEqual(fallback_calls, ["Login issue"])

        sampled = apply(world, "classify", {"subject": "Invoice for May"}, judge_fallback)
        self.assertEqual(sampled, "billing")
        self.assertEqual(fallback_calls, ["Login issue", "Invoice for May"])
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched"])
        self.assertEqual(world.distillation_audit[0].provenance, admitted.provenance)

    def test_gate_one_rejects_impure_candidate_and_contract_violation(self):
        world, slot = make_classify_world(
            effects=frozenset({"model"}),
            post_texts=('By the end, if the subject is "OUTAGE", the answer is engineering.',),
        )
        impure = RuleProposal(
            'Ask the model "dept?" about subject and let dept (department) be the reply.\nThe answer is dept.',
            FieldCondition("subject", "contains", "invoice"),
        )
        ev_impure = make_classification_evidence(
            slot,
            impure,
            [("invoice one", "billing"), ("invoice two", "billing"), ("invoice three", "billing")],
            [("invoice four", "billing"), ("invoice five", "billing")],
        )
        rule, decision = distill_rule(
            slot, ev_impure.training, ev_impure.holdout, impure,
            policy=ev_impure.policy, drift_policy=ev_impure.drift_policy,
            trusted_confirmers=KEYS, type_prelude=PRELUDE,
        )
        self.assertIsNone(rule)
        self.assertFalse(decision.admitted)
        self.assertIn("proof gate refused", decision.reason)

        unsafe = RuleProposal(
            "The answer is billing.",
            FieldCondition("subject", "contains", "invoice"),
        )
        ev_unsafe = make_classification_evidence(
            slot,
            unsafe,
            [("invoice one", "billing"), ("invoice two", "billing"), ("invoice three", "billing")],
            [("invoice four", "billing"), ("invoice five", "billing")],
        )
        rule, decision = distill_rule(
            slot, ev_unsafe.training, ev_unsafe.holdout, unsafe,
            policy=ev_unsafe.policy, drift_policy=ev_unsafe.drift_policy,
            trusted_confirmers=KEYS, type_prelude=PRELUDE,
        )
        self.assertIsNone(rule)
        self.assertFalse(decision.admitted)
        self.assertIn("proof gate refused", decision.reason)

        safe = RuleProposal(
            'If the subject is "OUTAGE":\n  The answer is engineering.\nOtherwise:\n  The answer is billing.',
            FieldCondition("subject", "contains", "invoice"),
        )
        ev_safe = make_classification_evidence(
            slot,
            safe,
            [("invoice one", "billing"), ("invoice two", "billing"), ("invoice three", "billing")],
            [("invoice four", "billing"), ("invoice five", "billing")],
        )
        rule, decision = distill_rule(
            slot, ev_safe.training, ev_safe.holdout, safe,
            policy=ev_safe.policy, drift_policy=ev_safe.drift_policy,
            trusted_confirmers=KEYS, type_prelude=PRELUDE,
        )
        self.assertTrue(decision.admitted, decision.reason)
        self.assertIsNotNone(rule)

    def test_automatic_withdrawal_on_drift_blocks_readmission_and_routes_to_fallback(self):
        world, slot = make_classify_world(effects=frozenset({"model"}))
        proposal = RuleProposal(
            "The answer is billing.",
            FieldCondition("subject", "contains", "invoice"),
        )
        evidence = make_classification_evidence(
            slot,
            proposal,
            [("invoice one", "billing"), ("invoice two", "billing"), ("invoice three", "billing")],
            [("invoice four", "billing"), ("invoice five", "billing")],
            drift=DistillationDriftPolicy(sample_every=1, maximum_samples=8, maximum_disagreements=0),
        )
        bind(world, {"invoice route": evidence, "retry route": evidence})
        install(world, "invoice route", "classify")
        self.assertIn("invoice route", world._checked_rules_active)

        calls = []

        def drifted_model(inputs):
            calls.append(inputs["subject"])
            return "engineering"

        first = apply(world, "classify", {"subject": "invoice api error"}, drifted_model)
        self.assertEqual(first, "engineering")
        self.assertNotIn("invoice route", world._checked_rules_active)
        self.assertEqual([row.decision for row in world.distillation_audit], ["disagreement", "deactivated"])

        second = apply(world, "classify", {"subject": "invoice again"}, drifted_model)
        self.assertEqual(second, "engineering")
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(world.distillation_audit), 2)

        with self.assertRaisesRegex(EnglishError, "disabled after drift"):
            install(world, "retry route", "classify")

    def test_multiple_learned_rules_sit_in_front_of_fallback_and_work_async(self):
        world, slot = make_classify_world(effects=frozenset({"judge"}))
        invoice_prop = RuleProposal("The answer is billing.", FieldCondition("subject", "contains", "invoice"))
        outage_prop = RuleProposal("The answer is engineering.", FieldCondition("subject", "contains", "outage"))
        ev_invoice = make_classification_evidence(
            slot,
            invoice_prop,
            [("invoice 1", "billing"), ("invoice 2", "billing"), ("invoice 3", "billing")],
            [("invoice 4", "billing"), ("invoice 5", "billing")],
            drift=DistillationDriftPolicy(sample_every=2, maximum_samples=8),
        )
        ev_outage = make_classification_evidence(
            slot,
            outage_prop,
            [("outage 1", "engineering"), ("outage 2", "engineering"), ("outage 3", "engineering")],
            [("outage 4", "engineering"), ("outage 5", "engineering")],
            drift=DistillationDriftPolicy(sample_every=2, maximum_samples=8),
        )
        bind(world, {"invoice route": ev_invoice, "outage route": ev_outage})
        r_inv = install(world, "invoice route", "classify")
        r_out = install(world, "outage route", "classify")

        fallback_calls = []

        async def async_judge(inputs):
            fallback_calls.append(inputs["subject"])
            return "support"

        async def scenario():
            a = await apply_async(world, "classify", {"subject": "Invoice question"}, async_judge)
            b = await apply_async(world, "classify", {"subject": "Production outage"}, async_judge)
            c = await apply_async(world, "classify", {"subject": "General question"}, async_judge)
            return a, b, c

        a, b, c = asyncio.run(scenario())
        self.assertEqual((a, b, c), ("billing", "engineering", "support"))
        self.assertEqual(fallback_calls, ["General question"])
        self.assertNotEqual(r_inv.provenance, r_out.provenance)

        withdraw(world, "invoice route", "classify")
        self.assertNotIn("invoice route", world._checked_rules_active)
        self.assertIn("outage route", world._checked_rules_active)

    def test_real_compiled_program_routes_two_admitted_checked_rules(self):
        source = '''To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  If the purchase is at least $100:
    The answer is 15% of the purchase.
  Otherwise:
    The answer is 5% of the purchase.
Admit the checked rule "large rate" for calculate discount.
Admit the checked rule "mid rate" for calculate discount.
Calculate discount for $200 and let large fee be the result.
Calculate discount for $40 and let mid fee be the result.
Say large fee.
Say mid fee.
'''
        program = compile_source(source)
        seed_world = compile_source(source.split("Admit")[0]).run(out=lambda _t: None)
        slot = seed_world.revisions["calculate discount"]
        authority = ConfirmationAuthority("reviewer", KEYS["reviewer"])
        large_prop = RuleProposal("The answer is 15% of the purchase.", FieldCondition("purchase", "at_least", 100))
        mid_prop = RuleProposal("The answer is 5% of the purchase.", FieldCondition("purchase", "greater_than", 0))

        def make_ev(prop, train_vals, hold_vals, rate, tag):
            tr = authority.seal_dataset(
                slot, "training",
                [authority.confirm(f"{tag}-tr-{v}", {"purchase": v}, Fraction(v * rate, 100)) for v in train_vals],
            )
            ho = authority.seal_dataset(
                slot, "holdout",
                [authority.confirm(f"{tag}-ho-{v}", {"purchase": v}, Fraction(v * rate, 100)) for v in hold_vals],
                proposal=prop,
            )
            return CheckedRuleEvidence(
                tr, ho, prop,
                DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=1000),
                DistillationDriftPolicy(sample_every=1, maximum_samples=8),
                KEYS,
            )

        out = []
        world = program.run(
            out=out.append,
            checked_rules={
                "large rate": make_ev(large_prop, (100, 120, 140), (160, 180), 15, "large"),
                "mid rate": make_ev(mid_prop, (10, 20, 30), (50, 60), 5, "mid"),
            },
        )
        self.assertEqual(out, ["$30", "$2"])
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched", "sample_matched"])


if __name__ == "__main__":
    unittest.main()
