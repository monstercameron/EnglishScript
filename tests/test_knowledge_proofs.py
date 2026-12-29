import unittest

from englishscript import prove_source


class KnowledgeProofTests(unittest.TestCase):
    def proof_for(self, source, sentence):
        results, _, _ = prove_source(source)
        return next(result for result in results if result.line is not None
                    and result.line.text.strip() == sentence)

    def test_explicit_known_value_proves_matching_status_and_refutes_contrary_value(self):
        source = '''Let debt be known no from "credit report".
In every case, debt is known no.
'''
        result = self.proof_for(source, 'In every case, debt is known no.')
        self.assertEqual(result.status, 'holds')

        source = '''Let debt be known no from "credit report".
In every case, debt is known yes.
'''
        result = self.proof_for(source, 'In every case, debt is known yes.')
        self.assertEqual(result.status, 'fails')

    def test_unknown_is_not_current_and_keeps_the_explicit_default_assumption(self):
        source = '''Let debt (known yes or no) be unknown.
In every case, debt is unknown.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is unknown.').status, 'holds')

        source = '''Let debt (known yes or no) be unknown.
In every case, debt is current.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is current.').status, 'unknown')

        source = '''Let debt (known yes or no) be unknown.
In every case, As far as we know, debt is no.
'''
        self.assertEqual(self.proof_for(source, 'In every case, As far as we know, debt is no.').status, 'holds')

    def test_disputed_is_not_assumed_to_match_a_plain_value(self):
        source = '''Let debt (known number) be disputed.
In every case, debt is disputed.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is disputed.').status, 'holds')

        source = '''Let debt (known number) be disputed.
In every case, As far as we know, debt is 5.
'''
        self.assertEqual(self.proof_for(source, 'In every case, As far as we know, debt is 5.').status, 'fails')

    def test_ttl_boundary_is_exact_and_wait_does_not_preserve_currentness(self):
        source = '''Let debt be known no from "credit report" for 1 day.
In every case, debt is current.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is current.').status, 'holds')

        source = '''Let debt be known no from "credit report" for 0 days.
In every case, debt is stale.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is stale.').status, 'holds')

        source = '''Let debt be known no from "credit report" for 1 day.
Wait for 1 day.
In every case, debt is current.
'''
        results, _, _ = prove_source(source)
        self.assertFalse(any(result.status == 'holds' and result.line is not None
                             and result.line.text.strip() == 'In every case, debt is current.'
                             for result in results))
        self.assertTrue(any(result.status == 'unknown' for result in results))

    def test_symbolic_payload_must_match_for_known_value_claim(self):
        source = '''Ask the model "Debt?" and let response (yes or no) be the reply.
Let debt be known response from "model".
In every case, debt is known yes.
'''
        self.assertEqual(self.proof_for(source, 'In every case, debt is known yes.').status, 'fails')


if __name__ == '__main__':
    unittest.main()
