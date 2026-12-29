import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from englishscript import __main__
from englishscript._intent import CandidateCheck


INTENT = '''To decoy:
    On success, 1 is 1.
    Let unused (number) be 1.
To welcome:
    This verb changes nothing.
    This verb produces no external effects.
    This verb never fails.
    On success, 1 is 1.
    Let original (number) be 1.
The purpose of welcome is "Greet the visitor.".
'''
BODY = "    Let replacement (number) be 1.\n"


class IntentCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.intent = self.root / "intent.english"
        self.body = self.root / "candidate-body.english"
        self.intent.write_text(INTENT, encoding="utf-8")
        self.body.write_text(BODY, encoding="utf-8", newline="")

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["--synthesize", str(self.intent), "--target", "welcome", *extra]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = __main__.main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_candidate_mode_reports_proof_count_and_keeps_file_unchanged(self):
        original = self.body.read_bytes()
        code, output, error = self.invoke(["--candidate", str(self.body)])
        self.assertEqual(code, 0, error)
        self.assertIn("proof obligations hold", output)
        self.assertIn("Source was not run", output)
        self.assertNotIn("Greet the visitor", output)
        self.assertEqual(self.body.read_bytes(), original)
        self.assertEqual(error, "")

    def test_candidate_mode_never_connects_a_model(self):
        with patch("englishscript.models.connect") as connect:
            code, output, error = self.invoke(["--candidate", str(self.body)])
        self.assertEqual(code, 0, error)
        self.assertIn("Candidate checked:", output)
        connect.assert_not_called()

    def test_candidate_crlf_is_normalized_only_for_safe_display(self):
        crlf = BODY.replace("\n", "\r\n")
        self.body.write_bytes(crlf.encode("utf-8"))
        code, output, error = self.invoke(["--candidate", str(self.body)])
        self.assertEqual(code, 0, error)
        self.assertIn("Candidate checked:", output)
        self.assertEqual(self.body.read_bytes(), crlf.encode("utf-8"))

    def test_subprocess_replays_a_verified_proposal_without_the_original_body(self):
        from englishscript import models
        transcript = self.root / "review.jsonl"
        author = models.Canned(replies=[BODY])
        recorder = models.Transcript(transcript, (author.model, author.judge))
        with patch("englishscript.models.connect", return_value=(recorder.model, recorder.judge)):
            self.assertEqual(self.invoke(["--model", "recording"]), (0, BODY, ""))
        recorded = transcript.read_text(encoding="utf-8")
        self.assertNotIn("Let original", recorded)
        self.assertNotIn("decoy", recorded)
        replay = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "englishscript", "--synthesize", str(self.intent),
             "--target", "welcome", "--model", "replay:" + str(transcript)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(replay.stdout, BODY)
        self.assertEqual(self.intent.read_text(encoding="utf-8"), INTENT)

    def test_model_mode_passes_only_json_context_through_the_text_listener(self):
        listener = Mock(return_value=BODY)
        with patch("englishscript.models.connect", return_value=(listener, None)) as connect:
            code, output, error = self.invoke(["--model", "replay:offline-transcript.jsonl"])
        self.assertEqual(code, 0, error)
        self.assertEqual(output, BODY)
        connect.assert_called_once_with("replay:offline-transcript.jsonl")
        prompt, state, shape, complaint = listener.call_args.args
        context = json.loads(state)
        self.assertEqual(set(context), {"target", "purpose", "signature", "contracts",
                                        "body_indentation", "response_format"})
        self.assertEqual(json.dumps(context, ensure_ascii=False, sort_keys=True), state)
        self.assertIn("plain text", prompt)
        self.assertIn("no tools", prompt)
        self.assertEqual(shape, {"type": "text"})
        self.assertIsNone(complaint)

    def test_model_crlf_is_normalized_only_for_safe_display(self):
        listener = Mock(return_value=BODY.replace("\n", "\r\n"))
        with patch("englishscript.models.connect", return_value=(listener, None)):
            code, output, error = self.invoke(["--model", "replay:offline-transcript.jsonl"])
        self.assertEqual(code, 0, error)
        self.assertEqual(output, BODY)

    def test_invalid_intent_is_refused_before_connecting(self):
        self.intent.write_text('To welcome:\n  Say "hi".\nThe purpose of welcome is "Greet the visitor.".\n', encoding="utf-8")
        with patch("englishscript.models.connect") as connect:
            code, output, error = self.invoke(["--model", "replay:offline-transcript.jsonl"])
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("did not pass verification", error)
        connect.assert_not_called()

    def test_model_failure_never_displays_a_rejected_body(self):
        listener = Mock(return_value="    Say \"not permitted\".\n")
        with patch("englishscript.models.connect", return_value=(listener, None)):
            code, output, error = self.invoke(["--model", "replay:offline-transcript.jsonl"])
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertNotIn("not permitted", error)

    def test_terminal_control_characters_are_never_written(self):
        listener = Mock(return_value=BODY + "    # \x1b[2J\n")

        def accept_for_display_test(source, target, proposer, **kwargs):
            proposer({"target": target, "purpose": "Greet the visitor."})
            return CandidateCheck(True, source, (), ())

        with patch("englishscript.models.connect", return_value=(listener, None)), \
                patch("englishscript._intent.synthesize_candidate", side_effect=accept_for_display_test):
            code, output, error = self.invoke(["--model", "replay:offline-transcript.jsonl"])
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("safe text", error)

    def test_candidate_and_model_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit) as caught:
            self.invoke(["--candidate", str(self.body), "--model", "replay:unused"])
        self.assertEqual(caught.exception.code, 2)

    def test_duplicate_options_are_refused_instead_of_using_the_last_value(self):
        with self.assertRaises(SystemExit) as caught:
            self.invoke(["--candidate", str(self.body), "--candidate", str(self.body)])
        self.assertEqual(caught.exception.code, 2)

    def test_synthesis_rejects_other_cli_modes_and_program_arguments(self):
        for extra in (["--candidate", str(self.body), "--test"],
                      ["--model", "replay:unused", "--json"],
                      ["--candidate", str(self.body), "--", "argument"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit) as caught:
                self.invoke(extra)
            self.assertEqual(caught.exception.code, 2)

    def test_synthesis_requires_target_and_one_body_source(self):
        for argv in (
            ["--synthesize", str(self.intent)],
            ["--synthesize", str(self.intent), "--target", "welcome"],
            ["--synthesize", str(self.intent), "--candidate", str(self.body)],
        ):
            with self.subTest(argv=argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    __main__.main(argv)
            self.assertEqual(caught.exception.code, 2)


FREIGHT = '''To work out the freight (money) for a weight (number):
  This value works only when the weight is at least 0.
  This value never fails.
  By the end, the answer is at least $0.
  Implement this to satisfy its purpose.

The purpose of the freight is to quote a delivery charge.
'''
LEDGER = '''An account has a balance (money).

To record a charge (money) on an account:
  This verb changes only the account's balance.
  This verb never fails.
  Implement this to satisfy its purpose.

The purpose of record is to add a charge to an account.
'''
DEPOT = '''Use the freight chapter.
Use the ledger chapter.

To work out the bill (money) for a weight (number):
  This value works only when the weight is at least 0.
  This value never fails.
  By the end, the answer is at least $5.
  The answer is $5 + the freight for the weight.

To work out the double (number) of a count (number):
  By the end, the answer is the count times 2.
  The answer is count + count.

To charge an account for a weight (number):
  This verb works only when the weight is at least 0.
  This verb changes only the account's balance.
  Record the bill for the weight on the account.

There is an account called Acme whose balance is $0.
Charge Acme for 3.
'''


class UnwrittenStepsAcrossChaptersTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, text in (("freight", FREIGHT), ("ledger", LEDGER), ("depot", DEPOT)):
            self.write(name, text)
        self.write("project", "Project depot.\nVersion 0.1.0.\nThe main program is depot.\n")

    def write(self, name, text):
        (self.root / f"{name}.english").write_text(text, encoding="utf-8")

    def check(self, source=DEPOT):
        from englishscript import _placeholders
        return _placeholders.check(source, str(self.root), "depot.english")

    def command(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = __main__.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def bases(self, report):
        return {(check["line"], check["sentence"]): (check["basis"], check["status"]) for check in report["checks"]}

    def test_both_unwritten_places_are_reported_with_types_and_users(self):
        code, output, error = self.command("check", str(self.root), "--partial", "--json")
        self.assertEqual(code, 3, error)
        report = json.loads(output)
        self.assertEqual((report["verdict"], report["complete"]), ("partial", False))
        freight, record = sorted(report["placeholders"], key=lambda each: each["symbol"])
        self.assertEqual((freight["symbol"], freight["file"], freight["line"], freight["returns"]),
                         ("freight.freight", "freight.english", 1, "money"))
        self.assertEqual(freight["roles"], [{"name": "weight", "type": "a plain number", "linking_word": "for"}])
        self.assertIn("By the end, the answer is at least $0.", freight["promises"])
        self.assertIn("the bill", freight["used_by"])
        self.assertIn("charge", freight["used_by"])
        self.assertTrue(all(", line " in each for each in freight["used_by"] if "line " in each), freight["used_by"])
        self.assertEqual((record["symbol"], record["file"], record["line"], record["returns"]),
                         ("ledger.record", "ledger.english", 3, None))
        self.assertEqual(record["changes"], "This verb changes only the account's balance.")
        self.assertIn("charge", record["used_by"])
        found = self.bases(report)
        self.assertEqual(found[(7, "By the end, the answer is at least $5.")], ("conditional", "holds"))
        self.assertEqual(found[(11, "By the end, the answer is the count times 2.")], ("independent", "holds"))

    def test_the_text_says_it_is_only_partial(self):
        code, output, error = self.command(str(self.root / "depot.english"), "--check", "--partial")
        self.assertEqual(code, 3, error)
        self.assertIn("Partial check only.", output)
        self.assertIn("not a release certificate", output)
        self.assertIn("freight.english, line 1: the freight (the freight chapter), which gives money", output)

    def test_text_for_a_numeric_role_is_an_ordinary_type_error(self):
        report = self.check(DEPOT + 'Say the freight for "heavy".\n')
        self.assertEqual(report["verdict"], "refused")
        self.assertIn("text", report["error"])
        self.assertNotIn("no steps yet", report["error"])

    def test_writing_one_body_discharges_only_what_rested_on_it(self):
        self.write("freight", FREIGHT.replace("Implement this to satisfy its purpose.", "The answer is $2."))
        report = self.check()
        self.assertEqual(report["verdict"], "partial")
        self.assertEqual([each["symbol"] for each in report["placeholders"]], ["ledger.record"])
        found = self.bases(report)
        self.assertEqual(found[(7, "By the end, the answer is at least $5.")], ("independent", "holds"))
        self.write("ledger", LEDGER.replace("Implement this to satisfy its purpose.",
                                            "Add the charge to the account's balance."))
        report = self.check()
        self.assertEqual((report["verdict"], report["complete"], report["placeholders"]), ("complete", True, []))
        code, output, error = self.command(str(self.root / "depot.english"), "--prove")
        self.assertEqual(code, 0, output + error)

    def test_a_body_that_breaks_the_agreed_interface_is_refused(self):
        from englishscript import verify_candidate
        checked = verify_candidate(FREIGHT, "  The answer is $2.\n", "freight")
        self.assertTrue(checked.proofs_hold, checked.reasons)
        for body in ('  The answer is "two".\n', '  Say "hi".\n  The answer is $2.\n', "  The answer is -$2.\n",
                     "  This value works only when the weight is at least 1.\n  The answer is $2.\n",
                     "  Implement this to satisfy its purpose.\n"):
            with self.subTest(body=body):
                self.assertFalse(verify_candidate(FREIGHT, body, "freight").proofs_hold)

    def test_unwritten_steps_that_rely_on_each_other_prove_nothing_on_their_own(self):
        both = '''To work out the near (number) of a count (number):
  This value never fails.
  By the end, the answer is at least 0.
  Implement this to satisfy its purpose.
To work out the far (number) of a count (number):
  This value never fails.
  By the end, the answer is at least the near of the count.
  Implement this to satisfy its purpose.
To work out the sum (number) of a count (number):
  By the end, the answer is at least 0.
  The answer is (the far of the count) + (the near of the count).
The purpose of the near is to count.
The purpose of the far is to count.
'''
        report = self.check(both)
        self.assertEqual(report["verdict"], "partial", report.get("error"))
        self.assertEqual({check["basis"] for check in report["checks"]}, {"conditional"})

    def test_a_promise_the_unwritten_verb_could_break_is_not_settled(self):
        source = DEPOT + '''
To settle an account:
  By the end, the account's balance is at least $0.
  Record $5 on the account.
'''
        report = self.check(source)
        self.assertEqual(report["verdict"], "failed")
        basis, status = self.bases(report)[(23, "By the end, the account's balance is at least $0.")]
        self.assertEqual(basis, "blocked")
        self.assertNotEqual(status, "holds")

    def test_a_promise_about_effects_is_not_let_through_an_unwritten_verb(self):
        source = '''To greet a guest (text):
  Implement this to satisfy its purpose.
The purpose of greet is to welcome a guest.

To welcome a guest (text):
  Greet the guest.

To receive a guest (text):
  This verb produces no external effects.
  Welcome the guest.

Say "ready".
'''
        report = self.check(source)
        self.assertEqual(report["verdict"], "failed", report.get("error"))
        found = next(check for check in report["checks"]
                     if check["sentence"] == "This verb produces no external effects.")
        self.assertEqual((found["line"], found["status"], found["basis"], found["relies_on"]),
                         (9, "unknown", "blocked", ["greet"]))
        self.assertIn("Can't tell yet", found["message"])
        settled = self.check(source.replace("  Implement this", "  This verb produces no external effects.\n  Implement this"))
        self.assertEqual(settled["verdict"], "partial", settled.get("error"))

    def test_nothing_runs_or_is_certified_while_steps_are_unwritten(self):
        from englishscript import EnglishError, run_source
        from englishscript.describe import build_certificate
        with self.assertRaisesRegex(EnglishError, "has no steps yet"):
            run_source(DEPOT, folder=str(self.root))
        for option in ("--test", "--check", "--prove"):
            with self.subTest(option=option):
                self.assertEqual(self.command(str(self.root / "depot.english"), option)[0], 1)
        certificate = build_certificate(DEPOT, folder=str(self.root))
        self.assertEqual({entry["claim"] for entry in certificate.unconditional},
                         {"By the end, the answer is the count times 2."})
        self.assertIn("By the end, the answer is at least $5.",
                      {entry["claim"] for entry in certificate.conditional})


if __name__ == "__main__":
    unittest.main()
