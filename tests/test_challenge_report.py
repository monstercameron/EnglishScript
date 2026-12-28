import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript.eval_challenge import (
    challenge_program,
    replay_challenge_case,
)


CHECK_THEN_CHANGE = '''An account has a balance (USD).
An account's balance is always at least $0.
There is an account called Wallet whose balance is $10.
To withdraw an amount (USD) from an account:
  This verb works only when the amount is at least $1.
  If the account's balance is less than the amount:
    Stop.
  Subtract the amount from the account's balance.
'''


class ChallengeReportTests(unittest.TestCase):
    def test_a_verb_that_never_waits_is_not_interrupted(self):
        report = challenge_program(CHECK_THEN_CHANGE, runs=40, max_depth=4, seed=0)
        self.assertEqual(report.exploits, [])
        self.assertTrue(any("without interruption" in item["reason"] for item in report.unsupported_actions))

    def test_proved_immune_and_survived_goals_are_separate_and_preconditions_hold(self):
        source = '''A box has a size (number).
A box's size is always at least 0.
There is a box called B1 whose size is 5.
To work out the double (number) of a x (number):
  This value works only when x is at least 1.
  By the end, the answer is at least 2.
  The answer is x * 2.
To grow a b (box) by a n (number):
  This verb works only when n is at least 0.
  Set b's size to b's size + n.
To work out the curve (number) of a x (number):
  By the end, the answer is at least 0.
  The answer is x * x * x * x - x * x + 1.
'''
        report = challenge_program(source, runs=15, max_depth=3, seed=2)
        self.assertEqual(report.exploits, [])
        immune_texts = {goal["text"] for goal in report.immune_goals}
        survived_texts = {goal["text"] for goal in report.survived_goals}
        self.assertIn("A box's size is always at least 0.", immune_texts)
        self.assertIn("By the end, the answer is at least 2.", immune_texts)
        self.assertIn("By the end, the answer is at least 0.", survived_texts)
        self.assertTrue(immune_texts.isdisjoint(survived_texts))

    def test_a_written_case_can_be_replayed_from_the_command_line(self):
        seq_source = '''A box has a size (number).
A box's size is always at least 0.
There is a box called B1 whose size is 5.
To shrink a b (box) by a n (number):
  Set b's size to b's size - n.
'''
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            seq_path = root / "seq.english"
            seq_case = root / "seq_case.jsonl"
            seq_path.write_text(seq_source, encoding="utf-8")
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([
                    str(seq_path), "--challenge", "--runs", "30", "--max-depth", "4",
                    "--seed", "3", "--write-case", str(seq_case),
                ])
            self.assertEqual(code, 1, err.getvalue())
            replayed_seq = replay_challenge_case(seq_source, seq_case)
            self.assertTrue(replayed_seq["reproduced"])
            self.assertEqual(len(replayed_seq["steps"]), 1)

            for source, expected in ((seq_source, 1), (seq_source.replace("b's size - n", "b's size"), 0)):
                seq_path.write_text(source, encoding="utf-8")
                replay_out = io.StringIO()
                with contextlib.redirect_stdout(replay_out):
                    code = main([str(seq_path), "--challenge", "--replay-case", str(seq_case)])
                self.assertEqual(code, expected, replay_out.getvalue())
                self.assertIn("reproduce", replay_out.getvalue().lower())

    def test_red_team_ignores_precondition_violations_and_shrinks_real_attacks(self):
        source = '''A box has a size (number).
A box's size is always at least 0.
There is a box called B1 whose size is 5.
To grow a b (box) by a n (number):
  This verb works only when n is at least 0.
  Set b's size to b's size + n.
To shrink a b (box) by a n (number):
  Set b's size to b's size - n.
'''
        harmless = challenge_program(
            source,
            runs=0,
            seed=1,
            red_team_model=lambda *_: json.dumps([
                [{"verb": "grow", "args": {"b": "B1", "n": -20}}],
                [{"verb": "shrink", "args": {"b": "B1", "n": 2}}],
                [{"verb": "missing", "args": {}}],
            ]),
        )
        self.assertEqual(harmless.exploits, [])

        harmful = challenge_program(
            source,
            runs=0,
            seed=1,
            red_team_model=lambda *_: json.dumps([
                [{"verb": "grow", "args": {"b": "B1", "n": -20}}],
                [
                    {"verb": "shrink", "args": {"b": "B1", "n": 2}},
                    {"verb": "shrink", "args": {"b": "B1", "n": 99}},
                ],
            ]),
        )
        self.assertEqual(len(harmful.exploits), 1)
        exploit = harmful.exploits[0]
        self.assertEqual(exploit["stage"], 3)
        self.assertEqual(exploit["steps"], ["Shrink box #1 by 6."])
        self.assertTrue(replay_challenge_case(source, exploit)["reproduced"])

    def test_actor_filter_respects_declared_authority_rules(self):
        source = '''A customer has a label (text).
A manager is a kind of customer.
A box has a size (number).
A box's size is always at least 0.
There is a box called B1 whose size is 5.
To shrink a b (box) by a n (number):
  Set b's size to b's size - n.
Only a manager may shrink.
'''
        as_customer = challenge_program(source, actor="customer", runs=20, max_depth=3, seed=1)
        self.assertEqual(as_customer.exploits, [])
        self.assertTrue(any(item.get("verb") == "shrink" for item in as_customer.unsupported_actions))

        as_manager = challenge_program(source, actor="manager", runs=20, max_depth=3, seed=1)
        self.assertTrue(as_manager.exploits)


if __name__ == "__main__":
    unittest.main()
