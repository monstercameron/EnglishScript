import unittest

from englishscript import compile_source, prove_source


def _source(claim_in_verb):
    claim = "According to the customer, the parcel is delivered."
    if claim_in_verb:
        claim = f"To record delivery:\n  {claim}\nRecord delivery."
    return f'''Use structured English.
A package has a tracking code (text).
A package can be delivered.
A participant has a role (text).
Let parcel be a new package whose tracking code is "PX-1".
Let customer be a new participant whose role is "customer".
A package is trusted when the customer believes it is delivered.
A ledger has a count (number).
Let audit be a new ledger whose count is 0.
Whenever a package becomes trusted:
  Add 1 to the audit's count.
{claim}
In every case, the audit's count is 0.
Say audit's count.
'''


class BeliefReactionTests(unittest.TestCase):
    def test_claim_triggers_reaction_on_belief_derived_adjective(self):
        for claim_in_verb in (False, True):
            with self.subTest(claim_in_verb=claim_in_verb):
                source = _source(claim_in_verb)
                results, _, _ = prove_source(source)
                count_claim = next(r for r in results if r.line and r.line.text.strip() == "In every case, the audit's count is 0.")
                self.assertNotEqual(count_claim.status, "holds")
                output = []
                runtime_source = source.replace("In every case, the audit's count is 0.\n", "")
                compile_source(runtime_source).run(out=output.append)
                self.assertEqual(output, ["1"])

    def test_loop_cannot_hide_a_claim_from_a_reaction(self):
        for indirect in (False, True):
            with self.subTest(indirect=indirect):
                claim = "Record delivery." if indirect else "According to the customer, the parcel is delivered."
                source = _source(indirect).replace(claim, "Repeat 2 times:\n  " + claim)
                results, _, _ = prove_source(source)
                self.assertEqual(len(results), 1)
                self.assertNotEqual(results[0].status, "holds")
                output = []
                compile_source(source.replace("In every case, the audit's count is 0.\n", "")).run(output.append)
                self.assertEqual(output, ["1"])

    def test_global_reaction_does_not_fire_without_a_claim(self):
        source = _source(False).replace(
            "According to the customer, the parcel is delivered.\n", ""
        )
        results, _, _ = prove_source(source)
        count_claim = next(r for r in results if r.line and r.line.text.strip() == "In every case, the audit's count is 0.")
        self.assertEqual(count_claim.status, "holds")
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["0"])


if __name__ == "__main__":
    unittest.main()
