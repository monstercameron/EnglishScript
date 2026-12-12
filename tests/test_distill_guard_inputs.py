from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
import unittest

from englishscript._distill import (
    ConfirmationAuthority,
    DistillationDriftPolicy,
    DistillationPolicy,
    FieldCondition,
    RuleProposal,
    _input_fingerprint,
    _valid_confirmation,
)
from englishscript._distill_mining import mine_proposals
from englishscript._revision import initialize_revisions, seal_contract
from englishscript.pgre import VerbSlot, verify_candidate_rewrite
from englishscript.runtime import World


KEY = b'g' * 32
TRUST = {'reviewer': KEY}
AUTHORITY = ConfirmationAuthority('reviewer', KEY)
POLICY = DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=100)
IDENTITY = 'The answer is the purchase.'


def make_slot(kind='number', result='number'):
    contract = seal_contract('calculate result', (('for', 'purchase', kind),), result)
    return VerbSlot(contract.verb_id, contract, {}, 1)


def dataset(slot, purpose, pairs, prefix, proposal=None):
    rows = [AUTHORITY.confirm(f'{prefix}-{index}', {'purchase': value}, Fraction(expected))
            for index, (value, expected) in enumerate(pairs)]
    return AUTHORITY.seal_dataset(slot, purpose, rows, proposal=proposal)


def admit(slot, guard, drift_policy=DistillationDriftPolicy()):
    proposal = RuleProposal(IDENTITY, guard)
    training = dataset(slot, 'training', ((1, 1), (2, 2), (3, 3)), 'train')
    held_out = dataset(slot, 'holdout', ((4, 4), (5, 5)), 'hold', proposal=proposal)
    from englishscript._distill import distill_rule
    return distill_rule(slot, training, held_out, proposal,
                        policy=POLICY, drift_policy=drift_policy, trusted_confirmers=TRUST)


class DistillationGuardInputTests(unittest.TestCase):
    def test_duplicate_spellings_cannot_select_a_different_fast_path_input(self):
        rule, decision = admit(make_slot(), FieldCondition('purchase', 'greater_than', 0))
        self.assertTrue(decision.admitted, decision.reason)
        original = {'purchase': 20, 'purchase ': 5}
        calls = []
        result = rule.run(original, lambda values: calls.append(values) or 'fallback')
        self.assertEqual(result, 'fallback')
        self.assertEqual(calls, [original])

    def test_guard_compares_numeric_values_as_exact_decimals(self):
        rule, decision = admit(make_slot(), FieldCondition('purchase', 'greater_than', 0.3))
        self.assertTrue(decision.admitted, decision.reason)
        for equal in (Fraction(3, 10), Decimal('0.30'), 0.3):
            with self.subTest(equal=equal):
                self.assertEqual(rule.run({'purchase': equal}, lambda _: 'fallback'), 'fallback')
        self.assertEqual(rule.run({'purchase': Fraction(301, 1000)}, lambda _: 'fallback'),
                         Fraction(301, 1000))

    def test_signed_aliases_are_distinct_evidence_but_canonical_input_collides(self):
        first = AUTHORITY.confirm('one', {'purchase': Fraction(3, 10)}, 1)
        alias = AUTHORITY.confirm('two', {'purchase ': Decimal('0.30')}, 1)
        self.assertEqual(_input_fingerprint(first.inputs), _input_fingerprint(alias.inputs))
        self.assertTrue(_valid_confirmation(alias, TRUST))
        self.assertFalse(_valid_confirmation(replace(alias, inputs={'purchase': Decimal('0.30')}), TRUST))
        slot = make_slot()
        with self.assertRaisesRegex(ValueError, 'distinct inputs'):
            AUTHORITY.seal_dataset(slot, 'training', (first, alias))

    def test_teacher_and_guard_receive_the_same_canonical_mapping(self):
        contract = make_slot().sealed_contract
        probe = VerbSlot(contract.verb_id, contract, {}, 1)
        implementation, error = verify_candidate_rewrite(probe, IDENTITY)
        self.assertIsNone(error)
        world = World(out=lambda _text: None)
        slot, error = initialize_revisions(world, contract, implementation)
        self.assertIsNone(error)
        rule, decision = admit(slot, FieldCondition('purchase', 'greater_than', 0),
                               DistillationDriftPolicy(sample_every=1, maximum_samples=8))
        self.assertTrue(decision.admitted, decision.reason)
        answer = rule.run({' Purchase ': Fraction(10)}, lambda _: 'fallback', world=world)
        self.assertEqual(answer, 10)
        self.assertEqual([row.decision for row in world.distillation_audit], ['sample_matched'])

    def test_money_and_percent_nonzero_intercepts_are_not_synthesized(self):
        for kind in ('money', 'percent'):
            with self.subTest(kind=kind):
                slot = make_slot(kind, kind)
                rows = [AUTHORITY.confirm(f'{kind}-{index}', {'purchase': value},
                                          Fraction(value, 10) + 1)
                        for index, value in enumerate((10, 20, 30, 40))]
                sealed = AUTHORITY.seal_dataset(slot, 'training', rows)
                self.assertEqual(mine_proposals(slot, sealed, trusted_confirmers=TRUST,
                                                minimum_support=4), ())


if __name__ == '__main__':
    unittest.main()
