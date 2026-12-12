import unittest

from englishscript.compiler import prove_source


POLICY = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  Refuse when the person's amount is more than $200 because "Blocked".
  However, if the person's amount is less than $100, the answer is yes.
  If the person's amount is less than $150, the answer is yes.
  Normally, the answer is no.
There is a person called Ada whose amount is $40.
Let first be the eligible of Ada.
'''


class ClosedPolicyProofTests(unittest.TestCase):
    def test_symbolic_policy_answer_proves_true_invariant(self):
        results, _, _ = prove_source(POLICY + 'In every case, first is yes.\n')
        self.assertEqual([result.status for result in results], ['holds'])

    def test_symbolic_policy_answer_refutes_false_invariant(self):
        results, _, _ = prove_source(POLICY + 'In every case, first is no.\n')
        self.assertEqual([result.status for result in results], ['fails'])
        self.assertIn('the first is yes', results[0].message)

    def test_policy_role_does_not_overwrite_same_named_caller_parameter(self):
        source = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  If the person's amount is less than $100, the answer is yes.
  Normally, the answer is no.
There is a person called Ada whose amount is $40.
There is a person called Bea whose amount is $180.
To decide the check for a person (person), giving (yes or no):
  This verb works only when the person's amount is more than $100.
  Let verdict be the eligible of Ada.
  In every case, the person's amount is more than $100.
  The answer is yes.
Decide the check for Bea and let checked be the result.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ['holds'])

    def test_refusing_policy_cannot_satisfy_never_fails_promise(self):
        source = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  Refuse when the person's amount is more than $200 because "Blocked".
  Normally, the answer is no.
There is a person called Ada whose amount is $300.
To decide the check for a person (person), giving (yes or no):
  This verb never fails.
  Let verdict be the eligible of Ada.
  The answer is yes.
Decide the check for Ada and let checked be the result.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(result.status == 'fails' and 'can fail' in result.message
                            for result in results))


if __name__ == '__main__':
    unittest.main()
