import unittest

from englishscript import prove_source
from englishscript.prover import PathState, SIndirectCall, Verifier


class PerspectiveHavocTests(unittest.TestCase):
    def prove_by_sentence(self, source):
        results, _, compiler = prove_source(source)
        return {result.line.text.strip(): result for result in results if result.line is not None}, compiler

    def test_unproved_loop_invalidates_earlier_belief(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
Repeat 3 times:
  According to the customer, the parcel is not delivered.
In every case, the customer believes the parcel is delivered.
'''
        results, _ = self.prove_by_sentence(source)
        claim = results['In every case, the customer believes the parcel is delivered.']
        self.assertNotEqual(claim.status, "holds")

    def test_verb_effect_on_beliefs_invalidates_earlier_claim(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
To recant the delivery:
  According to the customer, the parcel is not delivered.
Recant the delivery.
In every case, the customer believes the parcel is delivered.
'''
        results, _ = self.prove_by_sentence(source)
        claim = results['In every case, the customer believes the parcel is delivered.']
        self.assertNotEqual(claim.status, "holds")

    def test_loop_cannot_treat_an_unrecorded_account_as_known_absent(self):
        source = '''Use structured English.
A package has a delivery status (text).
Let parcel be a new package whose delivery status is "pending".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Repeat 3 times:
  According to the customer, the parcel's delivery status is "delivered".
Let observed (text, if any) be According to the customer, the parcel's delivery status.
In every case, observed is nothing.
'''
        results, _ = self.prove_by_sentence(source)
        claim = results['In every case, observed is nothing.']
        self.assertNotEqual(claim.status, "holds")

    def test_indirect_perform_invalidates_prior_beliefs(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
To recant the delivery:
  According to the customer, the parcel is not delivered.
Let chosen action (verb taking nothing) be the verb recant the delivery.
Perform chosen action.
In every case, the customer believes the parcel is delivered.
'''
        results, compiler = self.prove_by_sentence(source)
        symbols = tuple(getattr(compiler, "main_steps_sym", ()))
        indirect = next(symbol for symbol in symbols if isinstance(symbol, SIndirectCall))
        verifier = Verifier(compiler)
        state = PathState()
        state.perspective_beliefs[(1, 2, "adjective", "delivered")] = ("lit", True)
        state.perspective_complete = True
        states = verifier._exec_one(indirect, [state], None, ())
        self.assertEqual(states[0].perspective_beliefs, {})
        self.assertFalse(states[0].perspective_complete)
        claim = results['In every case, the customer believes the parcel is delivered.']
        self.assertNotEqual(claim.status, "holds")

    def test_exact_removal_prunes_belief_for_removed_subject(self):
        source = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
According to the customer, the parcel is delivered.
Remove parcel.
In every case, the customer believes the parcel is delivered.
'''
        results, _ = self.prove_by_sentence(source)
        claim = results['In every case, the customer believes the parcel is delivered.']
        self.assertNotEqual(claim.status, "holds")


if __name__ == "__main__":
    unittest.main()
