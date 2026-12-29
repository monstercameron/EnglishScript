import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


CLAIMS = '''A package can be delivered.
A package has a delivery status (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
Let the courier be a new participant whose secret is "public".
According to the customer, the parcel is delivered.
According to the courier, the parcel is not delivered.
According to the customer, the parcel's delivery status is "lost".
According to the courier, the parcel's delivery status is "arrived".
'''


class PerspectiveSourceTests(unittest.TestCase):
    def test_claims_are_typed_separate_and_queryable(self):
        source = CLAIMS + '''If the customer and the courier disagree about whether the parcel is delivered:
  Say "adjective dispute".
If the customer and the courier disagree about the parcel's delivery status:
  Say "property dispute".
If the customer believes the parcel is delivered:
  Say "belief".
Let the claim (text, if any) be According to the customer, the parcel's delivery status.
Let the report be the accounts of the parcel.
For each account in the report:
  If the account's claimed value is "lost":
    Say "account inspected".
If the parcel is not delivered:
  Say "ground remains false".
'''
        output = []
        world = compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["adjective dispute", "property dispute", "belief", "account inspected",
                                  "ground remains false"])
        self.assertEqual(world.globals.vars["parcel"].fields["delivery status"], "pending")
        self.assertEqual(world.globals.vars["claim"], "lost")
        report = world.globals.vars["report"]
        self.assertEqual([row.field("claimed value") for row in report], ["yes", "no", "lost", "arrived"])
        self.assertEqual([row.field("speaker") for row in report], [
            world.globals.vars["customer"], world.globals.vars["courier"],
            world.globals.vars["customer"], world.globals.vars["courier"],
        ])

    def test_one_account_does_not_count_as_disagreement(self):
        source = CLAIMS.split('According to the courier, the parcel is not delivered.')[0]
        source += '''If the customer and the courier disagree about whether the parcel is delivered:
  Say "incorrect".
Otherwise:
  Say "not yet disputed".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["not yet disputed"])

    def test_claim_type_is_checked_against_the_property(self):
        source = '''A package has a delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new package whose delivery status is "other".
According to the customer, the parcel's delivery status is 3.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "fit")

    def test_claim_from_private_value_stays_private_through_query(self):
        source = '''A participant has a private secret (text).
A package has a delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
According to the customer, the parcel's delivery status is the customer's secret.
Let the claim (text, if any) be According to the customer, the parcel's delivery status.
If the claim is not nothing:
  Ask the model "What is the status?" about the claim and let answer (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_accounts_with_private_claims_cannot_be_sent_to_a_model(self):
        source = '''A participant has a private secret (text).
A package has a delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
According to the customer, the parcel's delivery status is the customer's secret.
Ask the model "What do these claims say?" about the accounts of the parcel and let answer (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_public_accounts_can_be_a_model_question(self):
        source = '''A package has a delivery status (text).
A participant has a role (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose role is "customer".
According to the customer, the parcel's delivery status is "lost".
Ask the model "Summarize the claims." about the accounts of the parcel and let summary (text) be the reply.
'''
        requests = []

        def model(question, about, shape, complaint):
            requests.append((question, about))
            return "one customer reports lost"

        world = compile_source(source).run(lambda *_: None, model=model, testing=True)
        self.assertEqual(world.globals.vars["summary"], "one customer reports lost")
        self.assertEqual(len(requests), 1)
        self.assertIn("claimed value is lost", requests[0][1])

    def test_try_rollback_removes_attributed_write(self):
        source = '''A package can be delivered.
A package has a tracking code (text).
A participant has a private secret (text).
Let the parcel be a new package whose tracking code is "PX-1".
Let the customer be a new participant whose secret is "classified".
Try:
  According to the customer, the parcel is delivered.
  Fail because "roll back the claim".
If that fails:
  If the customer believes the parcel is delivered:
    Say "claim leaked".
  Otherwise:
    Say "claim rolled back".
'''
        output = []
        world = compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["claim rolled back"])
        self.assertEqual(world.beliefs, {})
        self.assertEqual(world.belief_clock, 0)

    def test_removing_speaker_prunes_their_accounts(self):
        source = CLAIMS.split('According to the courier, the parcel is not delivered.')[0]
        source += '''Remove the customer.
Let the report be the accounts of the parcel.
'''
        world = compile_source(source).run(lambda *_: None, testing=True)
        self.assertEqual(world.globals.vars["report"], ())
        self.assertEqual(world.beliefs, {})

    def test_removing_subject_prunes_its_accounts(self):
        source = CLAIMS + "Remove the parcel.\n"
        world = compile_source(source).run(lambda *_: None, testing=True)
        self.assertEqual(world.beliefs, {})

    def test_according_to_query_is_optional_when_no_claim_exists(self):
        source = '''A package has a delivery status (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
Let the claim (text, if any) be According to the customer, the parcel's delivery status.
'''
        world = compile_source(source).run(lambda *_: None, testing=True)
        self.assertIsNone(world.globals.vars["claim"])

    def test_non_atomic_according_sentence_is_not_captured(self):
        source = '''A package can be delivered.
A package has a delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new package whose delivery status is "other".
According to the customer the parcel is delivered.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_claim_write_is_rejected_inside_a_worked_out_value(self):
        source = '''A package can be delivered.
A package has a tracking code (text).
A participant has a private secret (text).
Let the parcel be a new package whose tracking code is "PX-1".
Let the customer be a new participant whose secret is "classified".
To work out the investigation (text):
  According to the customer, the parcel is delivered.
  The answer is "done".
'''
        with self.assertRaisesRegex(EnglishError, "can't record an attributed claim"):
            compile_source(source)

    def test_unrelated_condition_words_do_not_activate_account_grammar(self):
        source = '''A package has a note (text).
Let the disagree parcel be a new package whose note is "about".
If the disagree parcel's note is "about":
  Say "ordinary conjunction".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["ordinary conjunction"])

    def test_property_named_believes_does_not_activate_account_grammar(self):
        source = '''A package has a believes (number).
Let the parcel be a new package whose believes is 1.
If the parcel's believes is 1:
  Say "ordinary property condition".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["ordinary property condition"])

    def test_confidential_claim_cannot_flow_into_public_account_target(self):
        requests = []
        source = '''A participant has a private secret (text).
A package has a delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
To summarize the parcel:
  Ask the model "Summarize the claims." about the accounts of the parcel and let summary (text) be the reply.
According to the customer, the parcel's delivery status is the customer's secret.
Summarize the parcel.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda *_: None, model=lambda *args: requests.append(args), testing=True)
        self.assertEqual(caught.exception.key, "privacy")
        self.assertEqual(requests, [])

    def test_confidential_claim_is_allowed_in_private_target(self):
        source = '''A participant has a private secret (text).
A package has a private delivery status (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
According to the customer, the parcel's delivery status is the customer's secret.
'''
        compile_source(source).run(lambda *_: None, testing=True)

    def test_claim_in_may_suspend_try_is_rejected(self):
        source = '''A package can be delivered.
A package has a tracking code (text).
A participant has a role (text).
Let the parcel be a new package whose tracking code is "PX-1".
Let the customer be a new participant whose role is "customer".
Try within 2 seconds:
  According to the customer, the parcel is delivered.
  Fail because "roll back the claim".
If that fails:
  Say "recovered".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "try")

    def test_forgettable_target_field_cannot_receive_an_account_claim(self):
        source = '''Use structured English.
A package has a private forgettable note (text, if any).
Let the parcel be a new package whose note is "secret".
According to the parcel, the parcel's note is "remembered".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_forgettable_value_cannot_be_claimed_even_into_a_private_field(self):
        source = '''Use structured English.
A package has a private note (text, if any) and a forgettable remembered value (text, if any).
Let the parcel be a new package whose remembered value is "secret".
According to the parcel, the parcel's note is the parcel's remembered value.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_claim_in_waiting_user_verb_is_rejected_inside_try(self):
        source = '''A package can be delivered.
A package has a tracking code (text).
A participant has a role (text).
Let the parcel be a new package whose tracking code is "PX-1".
Let the customer be a new participant whose role is "customer".
To record the claim:
  According to the customer, the parcel is delivered.
  Wait for 1 second.
Try:
  Record the claim.
  Fail because "rollback".
If that fails:
  Say "recovered".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "try")


if __name__ == "__main__":
    unittest.main()
