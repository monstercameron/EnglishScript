import unittest
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from englishscript._teaching import (TeachingConcept, TeachingSyntaxError, concept_hash,
                                    consume_teaching_blocks, parse_teaching_concepts)
from englishscript.eval_challenge import evaluate_concepts
from englishscript import compile_source
from englishscript.lexer import EnglishError, read_source
from englishscript.models import Transcript


class TeachingConceptTests(unittest.TestCase):
    def concept(self, **changes):
        values = dict(
            name="frustrated",
            subject_kind="message",
            definition="dissatisfaction caused by a delay",
            examples=("I called three times.",),
            counterexamples=("Thanks for the update.",),
            borderline=("I hope this is fixed soon.",),
            test_cases=(("Still waiting for two weeks.", "yes"),),
        )
        values.update(changes)
        return TeachingConcept(**values)

    def test_fingerprints_separate_teaching_from_held_out_suite(self):
        base = self.concept()
        changed_test = self.concept(test_cases=(("A different held-out message.", "no"),))
        changed_example = self.concept(examples=("A revised prompt example.",))

        self.assertEqual(base.concept_hash, changed_test.concept_hash)
        self.assertNotEqual(base.suite_hash, changed_test.suite_hash)
        self.assertNotEqual(base.concept_hash, changed_example.concept_hash)

    def test_judge_context_contains_teaching_material_but_not_held_out_cases(self):
        concept = self.concept()
        prompt = concept.judge_question()

        self.assertIn("I called three times.", prompt)
        self.assertIn("Thanks for the update.", prompt)
        self.assertIn("I hope this is fixed soon.", prompt)
        self.assertNotIn("Still waiting for two weeks.", prompt)

    def test_invalid_held_out_verdict_is_rejected(self):
        with self.assertRaises(ValueError):
            self.concept(test_cases=(("text", "maybe"),))

    def test_source_parser_accepts_all_teaching_sections_and_multiple_concepts(self):
        concepts = parse_teaching_concepts(HeldOutEvaluationTests.SOURCE + '''
A text is urgent according to a judge:
  It means "needs a timely response".
  Test cases:
    "Please respond today." is yes.
''')

        self.assertEqual([item.name for item in concepts], ["frustrated", "urgent"])
        self.assertEqual(concepts[0].test_cases[0], ("Still waiting for two weeks.", "yes"))
        self.assertEqual(concepts[0].borderline, ("I hope this is resolved soon.",))

    def test_malformed_c11_block_is_rejected_with_line(self):
        with self.assertRaises(TeachingSyntaxError) as caught:
            parse_teaching_concepts('''A text is urgent according to a judge:
  Examples:
    not quoted
''')
        self.assertEqual(caught.exception.line, 3)

    def test_compiler_hook_removes_only_the_concept_block(self):
        source = '''EnglishScript 1.22.
A message is frustrated according to a judge:
  It means "delay".
  Test cases:
    "waiting" is yes.
Say "still compiled".
'''
        ordinary, concepts = consume_teaching_blocks(read_source(source))

        self.assertEqual([line.text for line in ordinary], ["EnglishScript 1.22.", 'Say "still compiled".'])
        self.assertEqual([item.name for item in concepts], ["frustrated"])

    def test_unit_and_source_line_are_attached_but_not_hashed(self):
        lines = read_source('''A text is urgent according to a judge:
  It means "needs a timely response".
''')
        unit = object()
        _, concepts = consume_teaching_blocks(lines, unit=unit)

        self.assertIs(concepts[0].unit, unit)
        self.assertIs(concepts[0].line, lines[0])
        self.assertEqual(concepts[0].concept_hash,
                         TeachingConcept("urgent", "text", "needs a timely response").concept_hash)

    def test_compiler_rejects_unknown_kind_and_duplicate_names_at_exact_lines(self):
        with self.assertRaises(EnglishError) as unknown:
            compile_source('''A missing kind is urgent according to a judge:
  It means "needs a timely response".
''')
        self.assertIn('cannot find "missing kind"', unknown.exception.message)
        self.assertEqual(unknown.exception.line.number, 1)

        with self.assertRaises(EnglishError) as duplicate:
            compile_source('''A text is urgent according to a judge:
  It means "one definition".
A text is urgent according to a judge:
  It means "another definition".
''')
        self.assertIn("declared more than once", duplicate.exception.message)
        self.assertEqual(duplicate.exception.line.number, 3)

    def test_invalid_surrounding_english_is_not_skipped_by_eval(self):
        source = HeldOutEvaluationTests.SOURCE + "This sentence has no period\n"
        with self.assertRaises(EnglishError):
            evaluate_concepts(source, listeners=lambda *_: 0.8)

    def test_compatibility_hash_is_stable_and_covers_each_prompt_section(self):
        first = concept_hash("meaning", ["yes"], ["no"], ["maybe"])
        self.assertEqual(first, concept_hash("meaning", ["yes"], ["no"], ["maybe"]))
        self.assertNotEqual(first, concept_hash("meaning", ["yes"], ["no"], []))


class HeldOutEvaluationTests(unittest.TestCase):
    SOURCE = '''A message has a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by an unresolved delay".
  Examples:
    "I called three times.".
  Counterexamples:
    "Thanks for the update.".
  Borderline examples:
    "I hope this is resolved soon.".
  Test cases:
    "Still waiting for two weeks." is yes.
    "Can you share the tracking number?" is no.
'''

    def test_eval_sends_held_out_subjects_separately_from_prompt(self):
        seen = []

        def judge(question, state, choices, meanings):
            seen.append((question, state))
            return 0.9 if state == "Still waiting for two weeks." else 0.1

        report = evaluate_concepts(self.SOURCE, listeners=judge)

        self.assertTrue(report.passed)
        self.assertTrue(report.evaluated_at.endswith("+00:00"))
        self.assertIsNone(report.provider_version)
        self.assertEqual([state for _, state in seen], [
            "Still waiting for two weeks.",
            "Can you share the tracking number?",
        ])
        for question, _ in seen:
            self.assertIn("I called three times.", question)
            self.assertIn("Thanks for the update.", question)
            self.assertNotIn("Still waiting for two weeks.", question)
            self.assertNotIn("Can you share the tracking number?", question)

    def test_missing_test_cases_warns_and_fails_closed(self):
        source = '''A message has a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by a delay".
  Examples:
    "I called three times.".
'''
        report = evaluate_concepts(source, listeners=lambda *_: self.fail("prompt examples must not be scored"))

        self.assertEqual(len(report.warnings), 1)
        self.assertIn('has no held-out "Test cases:"', report.warnings[0])
        self.assertFalse(report.passed)
        self.assertEqual(report.concepts[0]["total"], 0)
        self.assertFalse(report.concepts[0]["scored_prompt_examples_only"])

    def test_invalid_probability_and_bad_batch_cardinality_are_refused(self):
        with self.assertRaises(EnglishError):
            evaluate_concepts(self.SOURCE, listeners=lambda *_: float("nan"))

        class BatchJudge:
            def judge(self, *args):
                return 0.5

            def judges(self, requests):
                return [0.5]

        with self.assertRaises(EnglishError):
            evaluate_concepts(self.SOURCE, listeners=BatchJudge())

    def test_eval_cli_emits_json_object_and_pass_exit_with_replay_listener(self):
        concept = TeachingConcept(
            "frustrated", "message", "dissatisfaction caused by an unresolved delay",
            examples=("I called three times.",),
            counterexamples=("Thanks for the update.",),
            borderline=("I hope this is resolved soon.",),
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_path = root / "support.english"
            source_path.write_text(self.SOURCE, encoding="utf-8")
            tape_path = root / "eval.jsonl"
            recording = Transcript(
                tape_path,
                (None, lambda question, state, choices, meanings:
                 0.9 if state == "Still waiting for two weeks." else 0.1),
            )
            question = concept.judge_question()
            recording.judge(question, "Still waiting for two weeks.", None, None)
            recording.judge(question, "Can you share the tracking number?", None, None)
            result = subprocess.run(
                [sys.executable, "-m", "englishscript", str(source_path), "--eval",
                 "--model", f"replay:{tape_path}", "--json"],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["passed"])
        self.assertEqual(data["concepts"][0]["total"], 2)
        self.assertIn("evaluated_at", data)

    def test_teaching_edits_change_transcript_question_identity(self):
        concept = TeachingConcept(
            "frustrated", "message", "meaning", examples=("I called three times.",)
        )
        revised = TeachingConcept(
            "frustrated", "message", "meaning", examples=("I called four times.",)
        )
        self.assertNotEqual(concept.concept_hash, revised.concept_hash)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "answers.jsonl"
            recording = Transcript(path, (None, lambda *_: 0.9))
            recording.judge(concept.judge_question(), "case", None, None)
            replay = Transcript(path)
            with self.assertRaises(EnglishError):
                replay.judge(revised.judge_question(), "case", None, None)


class ExplicitRecognitionTests(unittest.TestCase):
    SOURCE = '''EnglishScript 1.19.
A message is a record with:
  a body (text).
A message is urgent according to a judge:
  It means "needs a timely response".
  Examples:
    "I need this today".
  Test cases:
    "Please handle this today" is yes.
Let note be a message whose body is "Please handle this today".
Recognize whether note is urgent with at least 75% confidence and let urgency be the result and let certainty (percent) be the likelihood.
Say "{urgency} at {certainty}".
'''

    def test_recognize_queries_teaching_context_for_typed_message(self):
        program = compile_source(self.SOURCE)
        outputs = []
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, choices, meanings))
            return 0.9

        program.run(out=outputs.append, judge=judge)

        self.assertEqual(outputs, ["yes at 90%"])
        self.assertEqual(len(calls), 1)
        question, state, choices, meanings = calls[0]
        self.assertIn("Meaning: needs a timely response", question)
        self.assertIn("Examples: \"I need this today\"", question)
        self.assertIn("Concept fingerprint: sha256:", question)
        self.assertNotIn("Please handle this today", question)
        self.assertEqual(state, "message\nbody: Please handle this today")
        self.assertIsNone(choices)
        self.assertIsNone(meanings)

    def test_recognize_applies_confidence_threshold(self):
        program = compile_source(self.SOURCE)
        outputs = []
        program.run(out=outputs.append, judge=lambda question, state, choices, meanings: 0.6)
        self.assertEqual(outputs, ["no at 60%"])

    def test_recognize_rejects_subject_of_wrong_kind_at_source_line(self):
        source = self.SOURCE.replace(
            'Recognize whether note is urgent',
            'Recognize whether "a plain text" is urgent',
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('is for', caught.exception.message)
        self.assertEqual(caught.exception.line.number, 11)

    def test_recognize_preserves_existing_privacy_gate(self):
        source = '''EnglishScript 1.19.
A message is a record with a private body (text).
A message is urgent according to a judge:
  It means "needs a timely response".
Let note be a message whose body is "secret".
Recognize whether note is urgent and let urgency be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.casefold())


if __name__ == "__main__":
    unittest.main()
