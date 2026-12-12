import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript import models


TRANSFER = '''EnglishScript 1.0.
A fund has a balance (money).
A resident has a received total (money), a remembered fund balance (money), a request (money), an offer (money), and a priority (percent).
A fund's balance is provably never less than $0.
A resident's received total is provably never less than $0.

To transfer a grant (money) from a fund to a resident:
  This verb works only when the grant is at least $0.
  This verb changes only the fund's balance and the resident's received total.
  On success, the fund's balance is the fund's balance as it was - the grant.
  On success, the resident's received total is the resident's received total as it was + the grant.
  On success, the fund's balance + the resident's received total is the fund's balance as it was + the resident's received total as it was.
  On failure, the fund's balance stayed the same.
  On failure, the resident's received total stayed the same.
  Together as one change:
    If the fund's balance is less than the grant:
      Fail because "not enough money in the community fund".
    Subtract the grant from the fund's balance.
    Add the grant to the resident's received total.
'''


SIMULATION = '''A resident view of a resident shows:
  Its remembered fund balance.
  Its request.

To seek funding for a resident:
  This verb may ask a model.
  This verb changes only the resident's offer.
  Try:
    Ask the model "Propose a grant no larger than this resident's request."
      about the resident view of the resident
      and let suggestion (money) be the reply.
    If the suggestion is less than $0:
      Fail because "a grant cannot be negative".
    If the suggestion is more than the resident's request:
      Fail because "the proposal exceeds the resident's request".
    Set the resident's offer to the suggestion.
  If that fails:
    Set the resident's offer to $0.

To assess priority for a resident:
  This verb may ask a judge.
  This verb changes only the resident's priority.
  Judge "Should this request receive priority?" about the resident view of the resident and let confidence (percent) be the chance.
  Set the resident's priority to confidence.

There is a fund called Shared whose balance is $13.
There is a resident called Ada whose received total is $0, whose remembered fund balance is $10, whose request is $8, whose offer is $0, and whose priority is 0%.
There is a resident called Bo whose received total is $0, whose remembered fund balance is $6, whose request is $7, whose offer is $0, and whose priority is 0%.

Seek funding for Ada.
Seek funding for Bo.
Assess priority for Ada.
Assess priority for Bo.

Let recipient be Ada.
If Bo's priority is more than Ada's priority:
  Set recipient to Bo.
Let award be the recipient's offer.
If award is at most $0:
  Say "No safe offer was made.".
  End the program.
If award is more than Shared's balance:
  Say "The winning offer exceeds the fund.".
  End the program.
Transfer award from Shared to recipient.
Say "{recipient} receives {award}.".
'''


SOURCE = TRANSFER + SIMULATION


class Civilization(unittest.TestCase):
    def assert_conserved(self, world, expected_fund, expected_ada, expected_bo):
        self.assertEqual(world.named["shared"].fields["balance"], Fraction(expected_fund))
        self.assertEqual(world.named["ada"].fields["received total"], Fraction(expected_ada))
        self.assertEqual(world.named["bo"].fields["received total"], Fraction(expected_bo))
        total = sum(world.named[name].fields[field] for name, field in (
            ("shared", "balance"), ("ada", "received total"), ("bo", "received total"),
        ))
        self.assertEqual(total, Fraction(13))

    def test_general_transfer_conserves_the_pair_and_keeps_each_balance_nonnegative(self):
        results, _, _ = prove_source(TRANSFER)
        self.assertTrue(results)
        self.assertEqual([result.status for result in results], ["holds"] * len(results))
        conservation = next(result for result in results
                            if "fund's balance + the resident's received total" in result.line.text)
        self.assertEqual(conservation.status, "holds")
        self.assertTrue(all(not result.assumptions for result in results))

    def test_empirical_tie_is_broken_by_written_order_and_transcript_replays(self):
        program = compile_source(SOURCE)
        model_requests = []
        judge_requests = []

        def model(question, state, shape, complaint):
            model_requests.append((question, state, shape, complaint))
            return "$8" if "request: 8" in state else "$7"

        def judge(question, state, choices, meanings):
            judge_requests.append((question, state, choices, meanings))
            return 0.99

        with tempfile.TemporaryDirectory() as directory:
            tape = Path(directory) / "civilization.jsonl"
            recorder = models.Transcript(tape, (model, judge))
            output = []
            world = program.run(output.append, model=recorder.model, judge=recorder.judge)
            self.assertEqual(output, ["Ada receives $8."])
            self.assert_conserved(world, 5, 8, 0)
            self.assertEqual(len(model_requests), 2)
            self.assertEqual(len(judge_requests), 2)
            for requests in (model_requests, judge_requests):
                self.assertIn("remembered fund balance: 10", requests[0][1])
                self.assertIn("request: 8", requests[0][1])
                self.assertNotIn("Bo", requests[0][1])
                self.assertNotIn("13", requests[0][1])
                self.assertIn("remembered fund balance: 6", requests[1][1])
                self.assertIn("request: 7", requests[1][1])
                self.assertNotIn("Ada", requests[1][1])
                self.assertNotIn("13", requests[1][1])

            replay = models.Transcript(tape)
            replay_output = []
            replayed = program.run(replay_output.append, model=replay.model, judge=replay.judge)
            self.assertEqual(replay_output, output)
            self.assert_conserved(replayed, 5, 8, 0)
            self.assertEqual(len(model_requests), 2)
            self.assertEqual(len(judge_requests), 2)
            self.assertEqual(len(tape.read_text(encoding="utf-8").splitlines()), 4)

    def test_bo_can_win_and_receive_the_only_transfer(self):
        output = []
        world = compile_source(SOURCE).run(
            output.append,
            model=lambda _question, state, _shape, _complaint: "$8" if "request: 8" in state else "$7",
            judge=lambda _question, state, _choices, _meanings: 0.9 if "request: 7" in state else 0.1,
        )
        self.assertEqual(output, ["Bo receives $7."])
        self.assert_conserved(world, 6, 0, 7)

    def test_adversarial_model_answers_and_unsafe_winner_leave_the_fund_intact(self):
        output = []
        world = compile_source(SOURCE).run(
            output.append,
            model=lambda _question, state, _shape, _complaint: "$500" if "request: 8" in state else "-$1",
            judge=lambda _question, state, _choices, _meanings: 0.99 if "request: 8" in state else 0.01,
        )
        self.assertEqual(output, ["No safe offer was made."])
        self.assertEqual(world.named["ada"].fields["offer"], 0)
        self.assertEqual(world.named["bo"].fields["offer"], 0)
        self.assert_conserved(world, 13, 0, 0)

        unsafe = SOURCE.replace('whose request is $8', 'whose request is $15')
        unsafe_output = []
        unsafe_world = compile_source(unsafe).run(
            unsafe_output.append,
            model=lambda _question, state, _shape, _complaint: "$15" if "request: 15" in state else "$7",
            judge=lambda _question, state, _choices, _meanings: 0.99 if "request: 15" in state else 0.01,
        )
        self.assertEqual(unsafe_output, ["The winning offer exceeds the fund."])
        self.assert_conserved(unsafe_world, 13, 0, 0)


if __name__ == "__main__":
    unittest.main()
