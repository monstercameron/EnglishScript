import unittest

from englishscript import prove_source
from englishscript.prover import PathState, SAsk, SLoop, Verifier


BASE = '''Use structured English.
A package has a tracking code (text).
A package can be delivered.
Let parcel be a new package whose tracking code is "PX-1".
A participant has a role (text).
Let customer be a new participant whose role is "customer".
Let helper be a new participant whose role is "helper".
'''


def prove_by_sentence(source):
    results, _, compiler = prove_source(source)
    return {r.line.text.strip(): r for r in results if r.line}, compiler


class BeliefToolInvalidationTests(unittest.TestCase):
    def test_model_tool_call_clears_the_prior_belief_ledger(self):
        source = BASE + '''According to the customer, the parcel is delivered.
To recant the delivery:
  According to the customer, the parcel is not delivered.
Ask the model "Review this" and let note (text) be the reply, allowing up to 1 call allowing changes under helper to:
  Recant the delivery.
In every case, the customer believes the parcel is delivered.
'''
        results, compiler = prove_by_sentence(source)
        ask = next(step for step in compiler.main_steps_sym if isinstance(step, SAsk))
        verifier = Verifier(compiler)
        state = PathState()
        state.perspective_beliefs[(1, 2, "adjective", "delivered")] = ("lit", True)
        state.perspective_complete = True
        after = verifier._exec_one(ask, [state], None, ())[0]
        self.assertEqual(after.perspective_beliefs, {})
        self.assertFalse(after.perspective_complete)
        self.assertNotEqual(results["In every case, the customer believes the parcel is delivered."].status, "holds")

    def test_loop_summary_marks_a_mutating_model_tool_as_belief_change(self):
        source = BASE + '''To recant the delivery:
  According to the customer, the parcel is not delivered.
Repeat 2 times:
  Ask the model "Review this" and let note (text) be the reply, allowing up to 1 call allowing changes under helper to:
    Recant the delivery.
'''
        _, compiler = prove_by_sentence(source)
        loop = next(step for step in compiler.main_steps_sym if isinstance(step, SLoop))
        verifier = Verifier(compiler)
        self.assertTrue(verifier._modified_in(loop.body)[-1])

    def test_read_only_model_tool_preserves_known_beliefs(self):
        source = BASE + '''According to the customer, the parcel is delivered.
To inspect the parcel, giving (text):
  The answer is "read".
Ask the model "Review this" and let note (text) be the reply, allowing up to 1 call to:
  Inspect the parcel.
In every case, the customer believes the parcel is delivered.
'''
        results, _ = prove_by_sentence(source)
        self.assertEqual(results["In every case, the customer believes the parcel is delivered."].status, "holds")

    def test_direct_call_to_claiming_verb_invalidates_prior_belief(self):
        source = BASE + '''According to the customer, the parcel is delivered.
To recant the delivery:
  According to the customer, the parcel is not delivered.
Recant the delivery.
In every case, the customer believes the parcel is delivered.
'''
        results, _ = prove_by_sentence(source)
        self.assertNotEqual(results["In every case, the customer believes the parcel is delivered."].status, "holds")


if __name__ == "__main__":
    unittest.main()
