import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.describe import simulate_removal
from englishscript._memory import replay_safety_reason, resolve_recorded_transcript, separate_rule_metadata
from englishscript.__main__ import main
from englishscript.models import Transcript


class TestExecutableMemory(unittest.TestCase):
    def test_annotated_rule_compiles_through_public_source_api(self):
        source = (
            'EnglishScript 1.19.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0 because '
            '"Do not allow a negative balance.".\n'
        )
        program = compile_source(source)
        self.assertEqual(program.compiler.rule_metadata[3]["reason"], "Do not allow a negative balance.")

    def test_cli_why_reports_metadata_from_a_real_source_file(self):
        source = (
            'EnglishScript 1.19.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0 because '
            '"Do not allow a negative balance.".\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "wallet.english"
            path.write_text(source, encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(path), "--why", "3", "--json"])
        self.assertEqual(code, 0)
        self.assertIn('"reason": "Do not allow a negative balance."', output.getvalue())

    def test_cli_why_replays_safe_recorded_model_interaction_without_claiming_verification(self):
        source = (
            'EnglishScript 1.19.\n'
            'Ask the model "What was the incident outcome?" and let status (text) be the reply.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0 because "Prevent a negative balance." '
            '[verified by "incident.jsonl"].\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / "wallet.english"
            path.write_text(source, encoding="utf-8")
            program = compile_source(source, folder=folder, name=str(path))
            transcript = Transcript(
                folder / "incident.jsonl",
                (lambda _question, _state, _shape, _complaint: "original outcome",
                 lambda _question, _state, _choices, _meanings: None),
            )
            program.run(
                out=lambda _text: None,
                ask=lambda _question: None,
                model=transcript.model,
                judge=transcript.judge,
                judges=transcript.judges,
                testing=True,
                simulated=True,
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(path), "--why", "4", "--json"])
        self.assertEqual(code, 0)
        self.assertIn('"status": "replayed"', output.getvalue())
        self.assertIn('"verified": false', output.getvalue())

    def test_cli_why_reports_unchecked_for_an_unsafe_compiled_operation(self):
        source = (
            'EnglishScript 1.19.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0 because "Prevent a negative balance." '
            '[verified by "incident.jsonl"].\n'
            'Write "x" to the file "side-effect.txt".\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / "wallet.english"
            path.write_text(source, encoding="utf-8")
            (folder / "incident.jsonl").write_text(
                '{"kind":"ask","question":"Unused?","state":null,"answer":"yes"}\n',
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(path), "--why", "3", "--json"])
        self.assertEqual(code, 0)
        self.assertIn('"status": "unchecked"', output.getvalue())
        self.assertIn("compiled operation outside the inert replay subset", output.getvalue())

    def test_cli_why_reports_failed_when_a_safe_replay_cannot_match_the_transcript(self):
        source = (
            'EnglishScript 1.19.\n'
            'Ask the model "What was the incident outcome?" and let status (text) be the reply.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0 because "Prevent a negative balance." '
            '[verified by "incident.jsonl"].\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = folder / "wallet.english"
            path.write_text(source, encoding="utf-8")
            (folder / "incident.jsonl").write_text(
                '{"kind":"ask","question":"A different question","state":null,"answer":"yes"}\n',
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(path), "--why", "4", "--json"])
        self.assertEqual(code, 0)
        self.assertIn('"status": "failed"', output.getvalue())
        self.assertIn("Nothing was recorded", output.getvalue())

    def test_removal_does_not_run_examples_with_external_file_operations(self):
        source = (
            'EnglishScript 1.19.\n'
            'A wallet has a balance (number).\n'
            'A wallet\'s balance is provably never less than 0.\n'
            'For example, 1 is 1.\n'
            'Write "x" to the file "side-effect.txt".\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "wallet.english"
            path.write_text(source, encoding="utf-8")
            report = simulate_removal(source, 3, folder=temp, name=str(path))
            self.assertFalse((Path(temp) / "side-effect.txt").exists())
        self.assertEqual(report["examples_status"], "unchecked")
        self.assertEqual(report["broken_tests"], [])
        self.assertIn("example checks were not run", report["summary"])

    def test_separates_metadata_without_changing_source_line_numbers(self):
        source = (
            'EnglishScript 1.52.\n'
            'An account has a balance (USD).\n'
            'An account\'s balance is provably never less than $0 because '
            '"Prevent negative balances after a ""refund"" incident." '
            '[verified by "cases/refund.jsonl"].\n'
        )
        clean, metadata = separate_rule_metadata(source)
        self.assertTrue(clean.splitlines()[2].startswith("An account's balance is provably never less than $0."))
        self.assertEqual(len(clean.splitlines()[2]), len(source.splitlines()[2]))
        self.assertEqual(len(clean.splitlines()), len(source.splitlines()))
        self.assertEqual(metadata[3], {
            "reason": 'Prevent negative balances after a "refund" incident.',
            "verified_by": "cases/refund.jsonl",
            "source_line": 3,
        })

    def test_preserves_fail_because_and_non_rule_sentences(self):
        source = 'Fail because "the move is missing".\nA note because "not metadata".\n'
        clean, metadata = separate_rule_metadata(source)
        self.assertEqual(clean, source)
        self.assertEqual(metadata, {})

    def test_recognizes_comma_after_every_case(self):
        source = 'In every case, delay is at most 2 because "Keep the wait bounded.".\n'
        clean, metadata = separate_rule_metadata(source)
        self.assertTrue(clean.startswith("In every case, delay is at most 2."))
        self.assertEqual(metadata[1]["reason"], "Keep the wait bounded.")

    def test_quoted_because_is_not_metadata(self):
        source = 'Say "This says because ""why"" and stays text.".\n'
        clean, metadata = separate_rule_metadata(source)
        self.assertEqual(clean, source)
        self.assertEqual(metadata, {})

    def test_or_else_fail_reason_is_not_metadata(self):
        source = 'Let a move be moves or else fail because "No move is available.".\n'
        clean, metadata = separate_rule_metadata(source)
        self.assertEqual(clean, source)
        self.assertEqual(metadata, {})

    def test_validates_jsonl_transcript_inside_project(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "incident.jsonl").write_text(
                '{"kind":"ask","question":"Which move?","answer":"Tackle"}\n',
                encoding="utf-8",
            )
            found = resolve_recorded_transcript(folder, "incident.jsonl")
            self.assertEqual(found["status"], "recorded")
            self.assertEqual(found["resolved"], (folder / "incident.jsonl").resolve())

    def test_replay_safety_allows_closed_world_model_transcript(self):
        program = compile_source(
            'EnglishScript 1.19.\n'
            'Ask the model "What is the status?" and let status (text) be the reply.\n'
        )
        self.assertIsNone(replay_safety_reason(program, transcript=True))

    def test_replay_safety_allows_recorded_judgements(self):
        program = compile_source(
            'EnglishScript 1.19.\n'
            'Judge "Is this correct?" about "a claim" and let confidence (percent) be the chance.\n'
        )
        self.assertIsNone(replay_safety_reason(program, transcript=True))

    def test_replay_safety_refuses_file_effects(self):
        program = compile_source('EnglishScript 1.19.\nWrite "x" to the file "safe.txt".\n')
        reason = replay_safety_reason(program)
        self.assertIn("compiled operation", reason)

    def test_replay_safety_uses_compiled_operations_not_identifier_spelling(self):
        program = compile_source(
            'EnglishScript 1.19.\n'
            'Let message be "open the file".\n'
            'Say message.\n'
        )
        self.assertIsNone(replay_safety_reason(program))

    def test_refuses_absolute_and_escaping_paths(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as outside:
            folder = Path(temp)
            self.assertEqual(resolve_recorded_transcript(folder, "../outside.jsonl")["status"], "refused")
            self.assertEqual(resolve_recorded_transcript(folder, str(Path(outside) / "x.jsonl"))["status"], "refused")

    def test_rejects_malformed_transcript(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "broken.jsonl").write_text('{"kind":"ask"}\n', encoding="utf-8")
            self.assertEqual(resolve_recorded_transcript(folder, "broken.jsonl")["status"], "unreadable")


if __name__ == "__main__":
    unittest.main()
