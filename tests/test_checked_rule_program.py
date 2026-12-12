from dataclasses import replace
from fractions import Fraction
import unittest
import asyncio

from englishscript import compile_source
from englishscript._checked_rules import CheckedRuleEvidence
from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
)
from englishscript.lexer import EnglishError


TARGET = '''To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
'''
RULE_NAME = "weekday rate"
RULE_SOURCE = "The answer is 10% of the purchase."


def evidence_for(*, candidate=RULE_SOURCE, guard=None, trusted=None, tamper=None):
    declaration_world = compile_source(TARGET).run(out=lambda _text: None)
    slot = declaration_world.revisions["calculate discount"]
    invoke = slot.revisions[slot.active_rev]["invoke"]
    authority = ConfirmationAuthority("reviewer", b"r" * 32)
    proposal = RuleProposal(candidate, guard or FieldCondition("purchase", "greater_than", 0))
    def signed_rows(start, count):
        rows = []
        for index in range(start, start + count):
            inputs = {"purchase": index}
            expected = invoke(declaration_world, inputs, nested=False)
            rows.append(authority.confirm(f"purchase-{index}", inputs, expected))
        return rows
    training = authority.seal_dataset(slot, "training", signed_rows(100, 3))
    holdout = authority.seal_dataset(slot, "holdout", signed_rows(200, 2), proposal=proposal)
    if tamper == "row":
        changed = replace(training.rows[0], inputs={"purchase": 101})
        training = replace(training, rows=(changed, *training.rows[1:]))
    if tamper == "holdout":
        holdout = replace(holdout, proposal_sha256="0" * 64)
    return CheckedRuleEvidence(
        training,
        holdout,
        proposal,
        DistillationPolicy(minimum_support=3, minimum_held_out_matches=2,
                          maximum_latency_ms=1000),
        DistillationDriftPolicy(sample_every=1, maximum_samples=8),
        trusted if trusted is not None else {"reviewer": b"r" * 32},
    )


def program_source(*statements, candidate_revision=False):
    source = TARGET
    if candidate_revision:
        source += '''A revision called alternate for calculate discount:
  The answer is 5% of the purchase.
'''
    return source + "\n".join(statements) + "\n"


class CheckedRuleProgramTests(unittest.TestCase):
    def test_public_admit_routes_through_proved_rule_and_records_teacher_sample(self):
        evidence = evidence_for()
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $100 and let first be the result.',
            'Say first.',
        ))
        output = []
        world = program.run(out=output.append, checked_rules={RULE_NAME: evidence})
        self.assertEqual(output, ["$10"])
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched"])
        self.assertEqual(world._checked_rules_active[RULE_NAME].rule.provenance.startswith("distilled_rule("), True)

    def test_guard_miss_uses_the_ordinary_verb_without_sampling_candidate(self):
        evidence = evidence_for(guard=FieldCondition("purchase", "greater_than", 10))
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $5 and let result be the result.',
            'Say result.',
        ))
        output = []
        world = program.run(out=output.append, checked_rules={RULE_NAME: evidence})
        self.assertEqual(output, ["$0.50"])
        self.assertEqual(getattr(world, "distillation_audit", []), [])
        self.assertIn(RULE_NAME, world._checked_rules_active)

    def test_withdrawal_stops_future_checked_rule_routing(self):
        evidence = evidence_for()
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $100 and let first be the result.',
            'Withdraw the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $200 and let second be the result.',
            'Say first.',
            'Say second.',
        ))
        output = []
        world = program.run(out=output.append, checked_rules={RULE_NAME: evidence})
        self.assertEqual(output, ["$10", "$20"])
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched"])

    def test_signed_rows_must_match_the_active_revision_before_admission(self):
        evidence = evidence_for()

        source = TARGET + '''A revision called alternate for calculate discount:
  The answer is 5% of the purchase.
Install alternate.
Admit the checked rule "weekday rate" for calculate discount.
'''
        program = compile_source(source)
        with self.assertRaises(EnglishError):
            program.run(out=lambda _text: None, checked_rules={RULE_NAME: evidence})

    def test_different_rate_is_rejected_even_when_the_contract_allows_it(self):
        evidence = evidence_for(candidate="The answer is 5% of the purchase.")
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $100 and let result be the result.',
        ))
        with self.assertRaises(EnglishError):
            program.run(out=lambda _text: None, checked_rules={RULE_NAME: evidence})

    def test_signed_evidence_tampering_fails_closed(self):
        for tamper in ("row", "holdout"):
            with self.subTest(tamper=tamper):
                evidence = evidence_for(tamper=tamper)
                program = compile_source(program_source(
                    'Admit the checked rule "weekday rate" for calculate discount.',
                ))
                with self.assertRaises(EnglishError):
                    program.run(out=lambda _text: None, checked_rules={RULE_NAME: evidence})

    def test_untrusted_confirmation_key_cannot_admit_a_rule(self):
        evidence = evidence_for(trusted={"reviewer": b"x" * 32})
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
        ))
        with self.assertRaises(EnglishError):
            program.run(out=lambda _text: None, checked_rules={RULE_NAME: evidence})

    def test_revision_change_after_admit_invalidates_route_and_uses_new_teacher(self):
        evidence = evidence_for()
        source = program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Install alternate.',
            'Calculate discount for $100 and let result be the result.',
            'Say result.',
            candidate_revision=True,
        )
        output = []
        world = compile_source(source).run(out=output.append, checked_rules={RULE_NAME: evidence})
        self.assertEqual(output, ["$5"])
        self.assertEqual(getattr(world, "distillation_audit", []), [])


    def test_async_public_entry_uses_the_same_checked_rule_evidence(self):
        evidence = evidence_for()
        program = compile_source(program_source(
            'Admit the checked rule "weekday rate" for calculate discount.',
            'Calculate discount for $100 and let result be the result.',
            'Say result.',
        ))
        output = []
        async def run():
            return await program.run_async(out=output.append, checked_rules={RULE_NAME: evidence})
        world = asyncio.run(run())
        self.assertEqual(output, ["$10"])
        self.assertEqual([row.decision for row in world.distillation_audit], ["sample_matched"])
if __name__ == "__main__":
    unittest.main()
