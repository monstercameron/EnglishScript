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


if __name__ == "__main__":
    unittest.main()
