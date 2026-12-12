import unittest

from englishscript import compile_source, prove_source
from englishscript.prover import PathState, SAttributedValue, SVar, Verifier, _CantTell


class PerspectiveProofTests(unittest.TestCase):
    def prove_by_sentence(self, source):
        results, _, _ = prove_source(source)
        return {result.line.text.strip(): result for result in results if result.line is not None}

    def test_claim_and_belief_query_are_separate_from_ground_truth(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
In every case, the parcel is not delivered.
In every case, the customer believes the parcel is delivered.
'''
        results = self.prove_by_sentence(source)
        self.assertEqual(results['In every case, the parcel is not delivered.'].status, 'holds')
        belief = results['In every case, the customer believes the parcel is delivered.']
        self.assertEqual(belief.status, 'holds')

    def test_claim_cannot_prove_a_false_ground_truth_invariant(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
In every case, the parcel is delivered.
'''
        results = self.prove_by_sentence(source)
        self.assertEqual(results['In every case, the parcel is delivered.'].status, 'fails')

    def test_claim_query_returns_the_last_exact_speaker_value(self):
        source = '''Use structured English.
A package has a delivery status (text).
Let parcel be a new package whose delivery status is "pending".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel's delivery status is "lost".
Let claim (text, if any) be According to the customer, the parcel's delivery status.
In every case, claim is "lost".
'''
        results = self.prove_by_sentence(source)
        self.assertEqual(results['In every case, claim is "lost".'].status, 'holds')

    def test_disagreement_requires_two_exact_and_conflicting_accounts(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".
According to the customer, the parcel is delivered.
According to the courier, the parcel is not delivered.
In every case, the customer and the courier disagree about whether the parcel is delivered.
'''
        results = self.prove_by_sentence(source)
        statement = 'In every case, the customer and the courier disagree about whether the parcel is delivered.'
        self.assertEqual(results[statement].status, 'holds')

    def test_disagreement_condition_can_guard_an_invariant(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".
According to the customer, the parcel is delivered.
According to the courier, the parcel is not delivered.
Let review be "pending".
If the customer and the courier disagree about whether the parcel is delivered:
  Set review to "manual".
In every case, if the customer and the courier disagree about whether the parcel is delivered, review is "manual".
'''
        results = self.prove_by_sentence(source)
        statement = 'In every case, if the customer and the courier disagree about whether the parcel is delivered, review is "manual".'
        self.assertEqual(results[statement].status, 'holds')

    def test_disagreement_guard_counterexample_is_reported(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".
According to the customer, the parcel is delivered.
According to the courier, the parcel is not delivered.
Let review be "pending".
If the customer and the courier disagree about whether the parcel is delivered:
  Set review to "denied".
In every case, if the customer and the courier disagree about whether the parcel is delivered, review is "manual".
'''
        results = self.prove_by_sentence(source)
        statement = 'In every case, if the customer and the courier disagree about whether the parcel is delivered, review is "manual".'
        self.assertEqual(results[statement].status, 'fails')

    def test_agreement_is_not_disagreement(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".
According to the customer, the parcel is delivered.
According to the courier, the parcel is delivered.
In every case, the customer and the courier disagree about whether the parcel is delivered.
'''
        results = self.prove_by_sentence(source)
        statement = 'In every case, the customer and the courier disagree about whether the parcel is delivered.'
        self.assertEqual(results[statement].status, 'fails')

    def test_explicit_nothing_claim_is_present_but_missing_claim_is_not(self):
        source = '''Use structured English.
A package has a note (text, if any).
Let parcel be a new package whose note is nothing.
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".
According to the customer, the parcel's note is nothing.
In every case, the customer and the courier disagree about the parcel's note.
'''
        results = self.prove_by_sentence(source)
        statement = "In every case, the customer and the courier disagree about the parcel's note."
        self.assertEqual(results[statement].status, 'fails')

        source = source.replace(
            'In every case, the customer and the courier disagree',
            'According to the courier, the parcel\'s note is "lost".\n'
            'In every case, the customer and the courier disagree',
        )
        results = self.prove_by_sentence(source)
        self.assertEqual(results[statement].status, 'holds')

    def test_open_world_ledger_does_not_assume_absence(self):
        source = '''Use structured English.
A package has a tracking code (text).
A participant has a role (text).
'''
        program = compile_source(source)
        verifier = Verifier(program.compiler)
        state = PathState()
        state.env['speaker'] = ('thing', 'speaker')
        state.env['subject'] = ('thing', 'subject')
        query = SAttributedValue(
            SVar('speaker', 'speaker', 'participant'),
            SVar('subject', 'subject', 'package'),
            'field', 'tracking code', 'text?',
        )
        with self.assertRaisesRegex(_CantTell, 'initial attributed accounts are not known'):
            verifier._eval_expr_branches(query, state)

    def test_unknown_thing_identity_is_not_used_as_a_ledger_key(self):
        source = '''Use structured English.
A package has a tracking code (text).
A participant has a role (text).
'''
        program = compile_source(source)
        verifier = Verifier(program.compiler)
        query = SAttributedValue(
            SVar('speaker', 'speaker', 'participant'),
            SVar('subject', 'subject', 'package'),
            'field', 'tracking code', 'text?',
        )
        with self.assertRaisesRegex(_CantTell, 'speaker identity is not exact'):
            verifier._eval_expr_branches(query, PathState())

    def test_claim_ledger_is_copied_per_symbolic_branch(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Ask the model "Delivered?" and let response (yes or no) be the reply.
If response is yes:
  According to the customer, the parcel is delivered.
Otherwise:
  According to the customer, the parcel is not delivered.
If response is yes:
  In every case, the customer believes the parcel is delivered.
Otherwise:
  In every case, the customer believes the parcel is not delivered.
In every case, the parcel is not delivered.
'''
        results = self.prove_by_sentence(source)
        self.assertEqual(results['In every case, the customer believes the parcel is delivered.'].status, 'holds')
        self.assertEqual(results['In every case, the customer believes the parcel is not delivered.'].status, 'holds')
        self.assertEqual(results['In every case, the parcel is not delivered.'].status, 'holds')


if __name__ == '__main__':
    unittest.main()
