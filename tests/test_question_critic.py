import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript._questions import critic_request_state, parse_critic_reply
from englishscript.describe import analyze_questions, describe_program
from englishscript.lexer import EnglishError


class QuestionCriticTests(unittest.TestCase):
    source = '''Use the web library.
A packet has a private token (text) and a label (text).
There is a packet called payload whose token is "source-secret" and whose label is "public-label".
Send "payload" to "https://example.test/submit?token=source-secret".
'''
    prompt = (
        "Review the serialized program structure and the static specification questions. "
        "Ask concise domain questions about missing edge cases, business policies, or unclear responsibilities. "
        "Return only a JSON array of up to 20 plain-text questions. Use [] if there are no additional questions."
    )
    shape = {"type": "text", "choices": None, "items": None, "optional": False}

    def safe_state(self, source, name="<program>"):
        static = [question for question in analyze_questions(source, name=name) if question.get("source") == "static"]
        summary = json.loads(describe_program(source, name=name, fmt="json"))
        return critic_request_state(summary, static)

    def test_critic_gets_serialized_redacted_request_and_static_results_stay_unchanged(self):
        expected_static = analyze_questions(self.source, name="policy.english")
        calls = []

        def model(prompt, state, shape, complaint):
            calls.append((prompt, state, shape, complaint))
            return '["Which callers may submit this request?"]'

        report = analyze_questions(self.source, name="policy.english", critic_model=model)
        self.assertEqual([item for item in report if item.get("source") == "static"], expected_static)
        self.assertEqual(len(calls), 1)
        prompt, state, shape, complaint = calls[0]
        self.assertEqual(prompt, self.prompt)
        self.assertEqual(shape, self.shape)
        self.assertIsNone(complaint)
        self.assertIsInstance(state, str)
        self.assertNotIn("source-secret", state)
        self.assertNotIn("public-label", state)
        self.assertNotIn("https://example.test", state)
        self.assertNotIn("private token", state)
        self.assertNotIn("evidence", state)
        self.assertNotIn("detail", state)
        critic_items = [item for item in report if item.get("source") == "critic"]
        self.assertEqual([item["question"] for item in critic_items], ["Which callers may submit this request?"])
        self.assertTrue(all(item["advisory"] for item in critic_items))

    def test_cli_critic_uses_offline_replay_with_the_public_request_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "policy.english"
            source_path.write_text(self.source, encoding="utf-8")
            state = self.safe_state(self.source, name=str(source_path))
            transcript = root / "critic.jsonl"
            transcript.write_text(json.dumps({
                "kind": "ask",
                "question": self.prompt,
                "state": state,
                "request": {"shape": self.shape, "complaint": None},
                "answer": '["What happens when the service is unavailable?"]',
            }) + "\n", encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main([str(source_path), "--questions", "--critic", "--model", f"replay:{transcript}"])
            self.assertEqual(status, 0)
            self.assertIn("What happens when the service is unavailable?", output.getvalue())

    def test_listener_errors_are_not_converted_to_no_questions(self):
        def unavailable(*_):
            raise EnglishError("The recorded critic is unavailable.", stage="run", recoverable=True)

        with self.assertRaisesRegex(EnglishError, "recorded critic is unavailable"):
            analyze_questions(self.source, critic_model=unavailable)

    def test_malformed_or_empty_replies_are_errors_not_empty_reports(self):
        for reply in (None, "not JSON", "{}", "[1]", '["   "]'):
            with self.subTest(reply=reply):
                with self.assertRaises(EnglishError):
                    parse_critic_reply(reply)

    def test_critic_output_rejects_terminal_control_characters(self):
        with self.assertRaisesRegex(EnglishError, "console-control"):
            parse_critic_reply(json.dumps(["review\u001b[31mnow"]))

    def test_critic_output_rejects_unpaired_surrogates(self):
        with self.assertRaisesRegex(EnglishError, "invalid Unicode"):
            parse_critic_reply('["\\ud800"]')

    def test_cli_does_not_report_no_questions_for_malformed_control_or_unicode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "policy.english"
            source_path.write_text(self.source, encoding="utf-8")
            state = self.safe_state(self.source, name=str(source_path))
            transcript = root / "critic.jsonl"
            for answer in (json.dumps(["bad\u001btext"]), '["\\ud800"]'):
                transcript.write_text(json.dumps({
                    "kind": "ask",
                    "question": self.prompt,
                    "state": state,
                    "request": {"shape": self.shape, "complaint": None},
                    "answer": answer,
                }) + "\n", encoding="utf-8")
                output = io.StringIO()
                errors = io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    status = main([str(source_path), "--questions", "--critic", "--model", f"replay:{transcript}"])
                self.assertEqual(status, 1)
                self.assertNotIn("No specification questions were found", output.getvalue())
                self.assertNotIn("bad\u001btext", errors.getvalue())
                self.assertNotIn("\\ud800", errors.getvalue())

    def test_critic_reply_has_a_bounded_question_count_and_length(self):
        with self.assertRaisesRegex(EnglishError, "at most 20"):
            parse_critic_reply(json.dumps(["question"] * 21))
        with self.assertRaisesRegex(EnglishError, "cannot exceed 500"):
            parse_critic_reply(json.dumps(["q" * 501]))


if __name__ == "__main__":
    unittest.main()
