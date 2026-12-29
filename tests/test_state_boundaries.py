import unittest

from englishscript import EnglishError, compile_source


class StateBoundaryTests(unittest.TestCase):
    def test_failed_try_rolls_back_claims_and_authorized_writer_together(self):
        source = '''Use structured English.
A package has a delivery status (text) and a label (text).
A participant has a private secret (text).
A credit line has a balance (number).
Let the parcel be a new package whose delivery status is "pending" and whose label is "Parcel".
Let the customer be a new participant whose secret is "classified".
Let the courier be a new participant whose secret is "public".
Let the facility be a new credit line whose balance is 2.
Only spend may change a credit line's balance after creation.
To spend:
  Subtract 1 from the facility's balance.
According to the customer, the parcel's delivery status is "pending".
Try:
  According to the courier, the parcel's delivery status is "delivered".
  Spend.
  Fail because "cancel the trial".
If that fails:
  Say "rolled back".
  Say the facility's balance.
'''
        output = []
        world = compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["rolled back", "2"])
        self.assertTrue(world.beliefs)
        self.assertFalse(any(record[0] is world.globals.vars["courier"]
                             for record in world.beliefs.values()))
        self.assertTrue(any(record[0] is world.globals.vars["customer"]
                            and record[1] == "pending" for record in world.beliefs.values()))

    def test_disagreement_refuses_authorized_writer_but_agreement_succeeds(self):
        common = '''Use structured English.
A package has a delivery status (text) and a label (text).
A participant has a title (text).
A credit line has a balance (number).
Let the parcel be a new package whose delivery status is "pending" and whose label is "Parcel".
Let the customer be a new participant whose title is "customer".
Let the courier be a new participant whose title is "courier".
Let the facility be a new credit line whose balance is 1.
Only approve may change a credit line's balance after creation.
To approve:
  Subtract 1 from the facility's balance.
A participant may approve.
Nobody may approve when the customer and the courier disagree about the parcel's delivery status.
'''
        conflict = common + '''According to the customer, the parcel's delivery status is "lost".
According to the courier, the parcel's delivery status is "arrived".
Try:
  Acting as the customer:
    Approve.
If that fails:
  Say "refused: {the problem}".
  Say the facility's balance.
'''
        output = []
        compile_source(conflict).run(out=output.append, testing=True)
        self.assertIn("not allowed to approve", output[0])
        self.assertEqual(output[1:], ["1"])

        agreement = common + '''According to the customer, the parcel's delivery status is "arrived".
According to the courier, the parcel's delivery status is "arrived".
Acting as the customer:
  Approve.
'''
        world = compile_source(agreement).run(out=lambda _text: None, testing=True)
        self.assertEqual(world.globals.vars["facility"].fields["balance"], 0)

    def test_removing_private_claim_speaker_erases_accounts_from_future_reads(self):
        source = '''A package has a private delivery status (text) and a label (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending" and whose label is "Parcel".
Let the customer be a new participant whose secret is "classified".
According to the customer, the parcel's delivery status is the customer's secret.
Let before be the accounts of the parcel.
Remove the customer.
Let after be the accounts of the parcel.
'''
        world = compile_source(source).run(out=lambda _text: None, testing=True)
        before = world.globals.vars["before"]
        after = world.globals.vars["after"]
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0].field("claimed value"), "classified")
        self.assertEqual(after, ())
        self.assertEqual(world.beliefs, {})

    def test_stale_knowledge_cannot_authorize_another_grant_spend(self):
        source = '''Use structured English.
A person has a title (text).
A credit line has a balance (number).
There is a person called Alice whose title is "reviewer".
Let the facility be a new credit line whose balance is 2.
Let debt be known no from "credit report" for 1 day.
Only issue may change a credit line's balance after creation.
To issue:
  Subtract 1 from the facility's balance.
A person may issue when the current value of debt is no.
Acting as Alice:
  Issue.
Wait for 1 day.
Try:
  Acting as Alice:
    Issue.
If that fails:
  Say "refused: {the problem}".
  Say the facility's balance.
'''
        output = []
        world = compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(len(output), 2)
        self.assertIn("stale", output[0])
        self.assertEqual(output[1], "1")
        self.assertEqual(world.globals.vars["facility"].fields["balance"], 1)

    def test_snapshot_handles_cannot_be_said_interpolated_or_sent_to_a_model(self):
        sources = {
            "said": "Let saved be a snapshot of the world.\nSay saved.\n",
            "interpolated": 'Let saved be a snapshot of the world.\nSay "Saved: {saved}".\n',
            "model context": 'Let saved be a snapshot of the world.\nAsk the model "Summarize" about saved and let answer (text) be the reply.\n',
        }
        for use, source in sources.items():
            with self.subTest(use=use), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertEqual(caught.exception.key, "privacy")

    def test_snapshot_private_field_query_is_refused_before_read(self):
        source = '''A person has a private pin (number).
There is a person called Alice whose pin is 42.
Let saved be a snapshot of the world.
Let old pin be the pin of Alice in saved.
'''
        with self.assertRaisesRegex(EnglishError, "Snapshot reads of private person's pin are not allowed"):
            compile_source(source)

    def test_removal_cannot_be_reversed_from_a_snapshot_to_resurrect_claims(self):
        source = '''Use structured English.
A package has a private delivery status (text) and a label (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending" and whose label is "Parcel".
Let the customer be a new participant whose secret is "classified".
According to the customer, the parcel's delivery status is the customer's secret.
Let saved be a snapshot of the world.
Remove the customer.
To restore attempt:
  This verb changes only each package's label.
  Restore the world to saved.
Try:
  Restore attempt.
If that fails:
  Say "erasure held: {the problem}".
Let current accounts be the accounts of the parcel.
Say the number of items in current accounts.
'''
        output = []
        world = compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["erasure held: A global still holds a removed unnamed entity; its identity cannot be restored safely.", "0"])
        self.assertEqual(world.beliefs, {})

    def test_earlier_declared_verb_cannot_send_later_private_claim_accounts_to_model(self):
        source = '''A package has a private delivery status (text) and a label (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending" and whose label is "Parcel".
Let the customer be a new participant whose secret is "classified".
To summarize the parcel:
  Ask the model "Summarize the parcel's accounts." about the accounts of the parcel and let summary (text) be the reply.
According to the customer, the parcel's delivery status is the customer's secret.
Summarize the parcel.
'''
        calls = []

        def model(*args):
            calls.append(args)
            return "summary"

        try:
            program = compile_source(source)
        except EnglishError as error:
            self.assertEqual(error.key, "privacy")
        else:
            with self.assertRaises(EnglishError) as caught:
                program.run(out=lambda _text: None, model=model, testing=True)
            self.assertEqual(caught.exception.key, "privacy")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
