import unittest

from englishscript import EnglishError, compile_source


REASSESSMENT = '''An assessment of any value type is a record with:
  a value (value type).
  a likelihood (percent, if any).
  a fingerprint (text).
  an assessment time (text).
  a judge provider (text).
  a superseded mark (yes or no).
A transaction has an evidence statement (text) and a suspicion (assessment of percent, if any).
A transaction is suspicious according to a judge when:
  "It makes a suspicious request."
'''


class ReassessmentCycleTests(unittest.TestCase):
    def test_rejects_a_reaction_that_watches_its_assessment_as_evidence(self):
        source = REASSESSMENT + '''The evidence string of a transaction is (its suspicion's fingerprint if it has a suspicion, otherwise "").
A transaction is assessed when it has a suspicion.
There is a transaction called T whose evidence statement is "Seed evidence.".
Whenever a transaction becomes assessed:
  Reconsider whether the transaction is suspicious about the transaction's evidence string and set the transaction's suspicion to the assessment.
'''

        with self.assertRaises(EnglishError) as caught:
            compile_source(source)

        self.assertIn("watches the assessment field", caught.exception.message)
        self.assertIn("trigger another reconsideration", caught.exception.message)

    def test_allows_reassessment_when_the_reaction_does_not_change_its_evidence(self):
        source = REASSESSMENT + '''A transaction can be ready.
There is a transaction called T whose evidence statement is "Check the evidence.".
Whenever a transaction becomes ready:
  Reconsider whether the transaction is suspicious about the transaction's evidence statement and set the transaction's suspicion to the assessment.
'''

        compile_source(source)

    def test_rejects_two_assessments_whose_evidence_depends_on_each_other(self):
        source = '''An assessment of any value type is a record with:
  a value (value type).
  a likelihood (percent, if any).
  a fingerprint (text).
  an assessment time (text).
  a judge provider (text).
  a superseded mark (yes or no).
A transaction has a risk (assessment of percent, if any), a confidence (assessment of percent, if any), and a statement (text).
A transaction is risky according to a judge when:
  "It presents a risk."
A transaction is credible according to a judge when:
  "It presents credible evidence."
The risk evidence of a transaction is (its confidence's fingerprint if it has a confidence, otherwise "").
The confidence evidence of a transaction is (its risk's fingerprint if it has a risk, otherwise "").
A transaction is ready when it has a risk.
There is a transaction called T whose statement is "start".
Whenever a transaction becomes ready:
  Reconsider whether the transaction is risky about the transaction's risk evidence and set the transaction's risk to the assessment.
  Reconsider whether the transaction is credible about the transaction's confidence evidence and set the transaction's confidence to the assessment.
'''

        with self.assertRaises(EnglishError) as caught:
            compile_source(source)

        self.assertIn("cycle of mutually dependent assessment evidence", caught.exception.message)

    def test_allows_an_acyclic_chain_of_assessment_evidence(self):
        source = '''An assessment of any value type is a record with:
  a value (value type).
  a likelihood (percent, if any).
  a fingerprint (text).
  an assessment time (text).
  a judge provider (text).
  a superseded mark (yes or no).
A transaction has a risk (assessment of percent, if any), a confidence (assessment of percent, if any), and a statement (text).
A transaction is risky according to a judge when:
  "It presents a risk."
A transaction is credible according to a judge when:
  "It presents credible evidence."
The risk evidence of a transaction is its statement.
The confidence evidence of a transaction is (its risk's fingerprint if it has a risk, otherwise "").
A transaction is ready when it has a risk.
There is a transaction called T whose statement is "Review this record.".
Whenever a transaction becomes ready:
  Reconsider whether the transaction is risky about the transaction's risk evidence and set the transaction's risk to the assessment.
  Reconsider whether the transaction is credible about the transaction's confidence evidence and set the transaction's confidence to the assessment.
'''

        compile_source(source)

    TWO_REACTIONS = REASSESSMENT + '''A transaction can be flagged.
There is a transaction called T whose evidence statement is "Check the evidence.".
Whenever a transaction's evidence statement changes:
  Reconsider whether the transaction is suspicious about the transaction's evidence statement and set the transaction's suspicion to the assessment.
'''

    def test_rejects_a_later_reaction_that_changes_the_evidence(self):
        source = self.TWO_REACTIONS + '''Whenever a transaction's suspicion changes:
  Set the transaction's evidence statement to "Changed again.".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("would ask for itself again", caught.exception.message)

    def test_rejects_a_loop_that_passes_through_another_kind(self):
        source = self.TWO_REACTIONS + '''A note has a body (text).
There is a note called N whose body is "x".
To record a transaction:
  Set N's body to "assessed".
Whenever a transaction's suspicion changes:
  Record the transaction.
Whenever a note's body changes:
  Set T's evidence statement to "Changed again.".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("would ask for itself again", caught.exception.message)

    def test_allows_a_later_reaction_that_leaves_the_evidence_alone(self):
        source = self.TWO_REACTIONS + '''Whenever a transaction's suspicion changes:
  Now the transaction is flagged.
Set T's evidence statement to "Send your password.".
Wait for 1 second.
If T is flagged:
  Say "flagged".
'''
        output, asked = [], []

        def judge(_question, state, _choices, _meanings):
            asked.append(state)
            return 0.9

        compile_source(source).run(out=output.append, judge=judge)
        self.assertEqual(output, ["flagged"])
        self.assertEqual(asked, ["Send your password."])


if __name__ == "__main__":
    unittest.main()
