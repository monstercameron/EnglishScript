from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
import unittest

from englishscript._distill import ConfirmationAuthority, DistillationPolicy
from englishscript._distill_mining import mine_proposals
from englishscript._revision import seal_contract
from englishscript.pgre import VerbSlot, distill_rule


KEY = b'r' * 32
TRUST = {'reviewer': KEY}
AUTHORITY = ConfirmationAuthority('reviewer', KEY)
POLICY = DistillationPolicy(minimum_support=3, minimum_held_out_matches=2, maximum_latency_ms=100)


def slot(kind='money', result='money', **options):
    contract = seal_contract('calculate discount', (('for', 'purchase', kind),), result,
                             pre_texts=('the purchase is at least $0',) if kind == 'money' else (),
                             post_texts=('the answer is at least $0', 'the answer is at most 20% of the purchase')
                             if result == 'money' else (), **options)
    return VerbSlot(contract.verb_id, contract, {}, 1)


def rows(values, prefix='train', ratio=Fraction(1, 10)):
    return [AUTHORITY.confirm(f'{prefix}-{index}', {'purchase': value}, Fraction(value) * ratio)
            for index, value in enumerate(values)]


def dataset(verb, purpose, examples, proposal=None):
    return AUTHORITY.seal_dataset(verb, purpose, examples, proposal=proposal)


class MiningTests(unittest.TestCase):
    def test_mined_candidate_passes_real_proof_and_separate_heldout(self):
        verb = slot()
        training = rows((1, 2, 3))
        held_out = rows((10, 11), 'held')
        mined = mine_proposals(verb, dataset(verb, "training", training), trusted_confirmers=TRUST, minimum_support=3)
        self.assertEqual(len(mined), 1)
        self.assertEqual(mined[0].support, 3)
        self.assertEqual(mined[0].distinct_values, 3)
        rule, decision = distill_rule(verb, dataset(verb, "training", training),
                                      dataset(verb, "holdout", held_out, proposal=mined[0].proposal), mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertTrue(decision.admitted, decision.reason)
        self.assertEqual(rule.implementation.proof_summary['status'], 'holds')
        self.assertEqual(rule.run({'purchase': 100}, lambda _: 'fallback'), 10)
        self.assertEqual(rule.run({'purchase': 0}, lambda _: 'fallback'), 'fallback')
        self.assertEqual(verb.revisions, {})
        self.assertEqual(verb.active_rev, 1)

    def test_exact_negative_number_rule_passes_both_gates(self):
        contract = seal_contract('calculate result', (('for', 'purchase', 'number'),), 'number')
        verb = VerbSlot(contract.verb_id, contract, {}, 1)
        training = rows((1, 2, 3), ratio=Fraction(-2))
        held_out = rows((5, 6), 'held', Fraction(-2))
        mined = mine_proposals(verb, dataset(verb, "training", training), trusted_confirmers=TRUST, minimum_support=3)
        rule, decision = distill_rule(verb, dataset(verb, "training", training),
                                      dataset(verb, "holdout", held_out, proposal=mined[0].proposal), mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertTrue(decision.admitted, decision.reason)
        self.assertEqual(rule.run({'purchase': 7}, lambda _: 'fallback'), -14)

    def test_heldout_disagreement_fails_the_real_gate(self):
        training = rows((1, 2, 3))
        mined = mine_proposals(slot(), dataset(slot(), "training", training), trusted_confirmers=TRUST, minimum_support=3)
        wrong = rows((10, 11), 'held', Fraction(1, 5))
        verb = slot()
        mined = mine_proposals(verb, dataset(verb, "training", training), trusted_confirmers=TRUST, minimum_support=3)
        rule, decision = distill_rule(verb, dataset(verb, "training", training),
                                      dataset(verb, "holdout", wrong, proposal=mined[0].proposal), mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertIsNone(rule)
        self.assertFalse(decision.admitted)
        self.assertIsNone(decision.precision)
        self.assertEqual(decision.held_out_matches, 0)

    def test_untrusted_tampered_and_duplicate_identity_fail(self):
        training = rows((1, 2, 3))
        for invalid in ([replace(training[0], receipt='reviewer:' + '0' * 64), *training[1:]],
                        [replace(training[0], expected=99), *training[1:]],
                        [training[0], training[0], training[1]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                mine_proposals(slot(), dataset(slot(), "training", invalid), trusted_confirmers=TRUST, minimum_support=2)
        with self.assertRaises(ValueError):
            mine_proposals(slot(), dataset(slot(), "training", training), trusted_confirmers={}, minimum_support=2)

    def test_support_uses_distinct_inputs_across_exact_numeric_spellings(self):
        repeated = rows((1, Fraction(1, 1), Decimal('1.0')))
        with self.assertRaisesRegex(ValueError, 'distinct inputs'):
            mine_proposals(slot(), dataset(slot(), "training", repeated), trusted_confirmers=TRUST, minimum_support=3)
        conflicting = [AUTHORITY.confirm('one', {'purchase': 1}, Fraction(1, 10)),
                       AUTHORITY.confirm('two', {'purchase': Fraction(1, 1)}, Fraction(1, 5))]
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            mine_proposals(slot(), dataset(slot(), "training", conflicting), trusted_confirmers=TRUST, minimum_support=2)

    def test_training_order_is_deterministic_and_boundary_excludes_conflicts(self):
        training = rows((1, 2, 3, 4, 5))
        training[1] = AUTHORITY.confirm('train-1', {'purchase': 2}, Fraction(3, 10))
        first = mine_proposals(slot(), dataset(slot(), "training", training), trusted_confirmers=TRUST, minimum_support=3)
        second = mine_proposals(slot(), dataset(slot(), "training", list(reversed(training))), trusted_confirmers=TRUST, minimum_support=3)
        self.assertEqual(first, second)
        self.assertEqual(first[0].proposal.guard.value, 3)
        self.assertEqual(first[0].support, 3)

    def test_miner_has_no_held_out_input(self):
        class HeldOut:
            def __iter__(self):
                raise AssertionError('held-out data was touched')

        with self.assertRaises(TypeError):
            mine_proposals(slot(), dataset(slot(), "training", rows((1, 2, 3))), trusted_confirmers=TRUST,
                           minimum_support=3, held_out=HeldOut())

    def test_invalid_types_and_effectful_contracts_are_refused(self):
        for value in (True, '1', None):
            bad = [AUTHORITY.confirm('bad', {'purchase': value}, 1), *rows((2, 3))]
            with self.subTest(value=value), self.assertRaises(ValueError):
                mine_proposals(slot(), bad, trusted_confirmers=TRUST, minimum_support=2)
        with self.assertRaises(ValueError):
            mine_proposals(slot(allowed_effects=frozenset({'web'})), dataset(slot(allowed_effects=frozenset({'web'})), "training", rows((1, 2, 3))),
                           trusted_confirmers=TRUST, minimum_support=2)
        with self.assertRaises(ValueError):
            mine_proposals(slot(result='text'), dataset(slot(result='text'), "training", rows((1, 2, 3))), trusted_confirmers=TRUST, minimum_support=2)


    def test_manifests_bind_contract_purpose_and_exact_complete_rows(self):
        verb = slot()
        other_contract = seal_contract('calculate fee', (('for', 'purchase', 'money'),), 'money',
                                       pre_texts=('the purchase is at least $0',),
                                       post_texts=('the answer is at least $0', 'the answer is at most 20% of the purchase'))
        other_verb = VerbSlot(other_contract.verb_id, other_contract, {}, 1)
        training_rows = rows((1, 2, 3))
        holdout_rows = rows((10, 11), 'held')
        training = dataset(verb, 'training', training_rows)
        mined = mine_proposals(verb, training, trusted_confirmers=TRUST, minimum_support=3)
        holdout = dataset(verb, 'holdout', holdout_rows, proposal=mined[0].proposal)
        with self.assertRaisesRegex(ValueError, 'sealed for this contract'):
            mine_proposals(other_verb, training, trusted_confirmers=TRUST, minimum_support=3)
        with self.assertRaisesRegex(ValueError, 'sealed for this contract'):
            mine_proposals(verb, holdout, trusted_confirmers=TRUST, minimum_support=3)
        with self.assertRaisesRegex(ValueError, 'training dataset'):
            mine_proposals(verb, training_rows, trusted_confirmers=TRUST, minimum_support=3)
        altered = replace(training, rows=training.rows[:-1])
        rule, decision = distill_rule(verb, altered, holdout, mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertIsNone(rule)
        self.assertIn('separately sealed', decision.reason)
        spliced = replace(training, rows=(training.rows[0], holdout.rows[0], *training.rows[1:]))
        rule, decision = distill_rule(verb, spliced, holdout, mined[0].proposal,
                                      policy=POLICY, trusted_confirmers=TRUST)
        self.assertIsNone(rule)
        self.assertIn('separately sealed', decision.reason)

    def test_valid_but_nonmatching_training_produces_no_proposals(self):
        training = [AUTHORITY.confirm(f'train-{x}', {'purchase': x}, x + 1) for x in (1, 2, 3)]
        self.assertEqual(mine_proposals(slot(), dataset(slot(), "training", training), trusted_confirmers=TRUST, minimum_support=2), ())


if __name__ == '__main__':
    unittest.main()
