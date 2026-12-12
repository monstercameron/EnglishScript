import unittest
import asyncio
import tempfile
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript.models import Transcript


class RecognizeTests(unittest.TestCase):
    def test_single_label_returns_choice_and_likelihood(self):
        source = '''EnglishScript 1.14.
A sentiment is one of positive, neutral or negative.
Let note be "The parcel arrived late, and the charge was wrong.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 10% and let mood be the result and let certainty (percent) be the likelihood.
Say "{mood}: {certainty}".
'''
        lines = []
        program = compile_source(source)
        program.run(out=lines.append, judge=lambda *_: {"positive": 0.8, "neutral": 0.1, "negative": 0.1})
        self.assertIn("positive: 80%", lines)

    def test_single_label_abstains_on_confidence_or_margin(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Mixed signals.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 60% and let mood be the result.
If mood is nothing:
  Say "uncertain".
'''
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *_: {
            "positive": 0.7, "neutral": 0.2, "negative": 0.1,
        })
        self.assertEqual(lines, ["uncertain"])

    def test_equal_scores_follow_choice_declaration_order(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Mixed.".
Recognize the sentiment of note and let mood be the result.
Say "{mood}".
'''
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *_: {
            "negative": 0.2, "neutral": 0.4, "positive": 0.4,
        })
        self.assertEqual(lines, ["positive"])

    def test_unknown_choice_is_explicit_abstention_value(self):
        source = '''A sentiment is one of positive, negative or unknown.
Let note be "Unclear.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
Say "{mood}".
'''
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *_: {
            "positive": 0.4, "negative": 0.35, "unknown": 0.25,
        })
        self.assertEqual(lines, ["unknown"])

    def test_explicit_nonoptional_result_type_is_refused_when_abstention_is_possible(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Maybe.".
Recognize the sentiment of note with at least 65% confidence and let mood (sentiment) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("Because the result may be uncertain", caught.exception.message)

    def test_all_applicable_batches_binary_questions_and_keeps_declared_order(self):
        source = '''A topic is one of billing, delivery or support.
Let note be "The package was late and the invoice is wrong.".
Recognize all applicable topics in note with at least 60% confidence and let found topics be the result.
Say "{found topics}".
'''
        batches = []

        def judge_many(requests):
            batches.append(requests)
            return [0.9, 0.7, 0.2]

        lines = []
        compile_source(source).run(out=lines.append, judges=judge_many)
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 3)
        self.assertEqual(lines, ["billing, delivery"])

    def test_single_label_threshold_must_be_in_range(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Maybe.".
Recognize the sentiment of note with at least 101% confidence and let mood be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("between 0% and 100%", caught.exception.message)

    def test_unprotected_result_carries_opinion_integrity(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Maybe.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
'''
        program = compile_source(source)
        result = next(binding for binding in program.compiler.globals.names.values() if binding.name == "mood")
        self.assertEqual(result.integrity, "opinion")

    def test_set_target_form_assigns_the_recognized_result(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Let saved (sentiment, if any) be nothing.
Recognize the sentiment of note with at least 65% confidence and set saved to the result.
Say "{saved}".
'''
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *_: {
            "positive": 0.8, "neutral": 0.1, "negative": 0.1,
        })
        self.assertEqual(lines, ["positive"])

    def test_private_subject_is_refused(self):
        source = '''A sentiment is one of positive, neutral or negative.
A user has a private note (text).
There is a user called Alice whose note is "A private message.".
Recognize the sentiment of Alice's note with at least 65% confidence and let mood be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message)

    def test_async_judge_is_supported(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
Say "{mood}".
'''

        async def judge(*_):
            return {"positive": 0.8, "neutral": 0.1, "negative": 0.1}

        lines = []
        asyncio.run(compile_source(source).run_async(out=lines.append, judge=judge))
        self.assertEqual(lines, ["positive"])

    def test_recorded_distribution_replays_the_same_recognition(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 10% and let mood be the result.
Say "{mood}".
'''
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recognition.jsonl"
            recorder = Transcript(path, inner=(None, lambda *_: {
                "positive": 0.8, "neutral": 0.1, "negative": 0.1,
            }))
            recorded = []
            compile_source(source).run(out=recorded.append, judge=recorder.judge)
            replay = Transcript(path)
            replayed = []
            compile_source(source).run(out=replayed.append, judge=replay.judge)
        self.assertEqual(recorded, ["positive"])
        self.assertEqual(replayed, recorded)

    def test_replay_keeps_the_distribution_so_new_thresholds_are_applied(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 10% and let mood be the result.
Say "{mood}".
'''
        stricter = source.replace("65% confidence", "90% confidence")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recognition.jsonl"
            recorder = Transcript(path, inner=(None, lambda *_: {
                "positive": 0.8, "neutral": 0.1, "negative": 0.1,
            }))
            compile_source(source).run(out=lambda _: None, judge=recorder.judge)
            replay = Transcript(path)
            program = compile_source(stricter)
            world = program.run(out=lambda _: None, judge=replay.judge)
        binding = next(binding for binding in program.compiler.globals.names.values() if binding.name == "mood")
        self.assertIsNone(world.globals.get(binding.slot))

    def test_invalid_distribution_fails_closed(self):
        source = '''A sentiment is one of positive, neutral or negative.
Let note be "Clear.".
Recognize the sentiment of note and let mood be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(judge=lambda *_: {"positive": 1.0})
        self.assertIn("could not be used", caught.exception.message)

    def test_protected_control_flow_cannot_trigger_recognition(self):
        source = '''A sentiment is one of positive, neutral or negative.
A user has a private secret (text).
There is a user called Alice whose secret is "private".
Let note be "public".
If Alice's secret is "private":
  Recognize the sentiment of note with at least 65% confidence and let mood be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message)

    def test_recognition_requires_the_judge_capability(self):
        source = '''A sentiment is one of positive, neutral or negative.
To entry:
  This verb asks no judge.
  Let note be "Clear.".
  Recognize the sentiment of note and let mood be the result.
Entry.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("asks a judge", caught.exception.message)

    def test_all_applicable_supports_async_batch_listeners(self):
        source = '''A topic is one of billing, delivery or support.
Let note be "The package was late and the invoice is wrong.".
Recognize all applicable topics in note with at least 60% confidence and let found topics be the result.
Say "{found topics}".
'''

        async def judges(requests):
            return [0.9, 0.7, 0.2]

        lines = []
        asyncio.run(compile_source(source).run_async(out=lines.append, judges=judges))
        self.assertEqual(lines, ["billing, delivery"])

    def test_all_applicable_refuses_a_single_likelihood(self):
        source = '''A topic is one of billing, delivery or support.
Let note be "The package was late.".
Recognize all applicable topics in note and let found topics be the result and let confidence be the likelihood.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("does not return one likelihood", caught.exception.message)

    def test_all_applicable_refuses_margin_abstention(self):
        source = '''A topic is one of billing, delivery or support.
Let note be "The package was late.".
Recognize all applicable topics in note with at least 60% confidence and a margin of at least 10% and let found topics be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot use a margin", caught.exception.message)

    def test_verb_name_collision_is_reported_only_for_recognition_form(self):
        source = '''A sentiment is one of positive, neutral or negative.
To recognize a note (text):
  Say note.
Let note be "Clear.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("could be your verb \"recognize\"", caught.exception.message)

        call_source = '''To recognize a note (text):
  Say note.
Recognize "hello".
'''
        lines = []
        compile_source(call_source).run(out=lines.append)
        self.assertEqual(lines, ["hello"])


if __name__ == "__main__":
    unittest.main()
