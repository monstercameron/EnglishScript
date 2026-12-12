import asyncio
import unittest
import tempfile
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError
from englishscript._scales import AnchoredScale, expected_value
from englishscript.compiler import compile_source
from englishscript.models import Transcript


class AnchoredScaleTests(unittest.TestCase):
    def urgency(self):
        return AnchoredScale.define(
            "urgency",
            0,
            100,
            ((0, "no rush"), (50, "needs attention today"), (100, "immediate emergency")),
        )

    def test_accepts_a_public_anchored_scale_and_preserves_ordered_criteria(self):
        scale = self.urgency()
        self.assertEqual(scale.low, Fraction(0))
        self.assertEqual(scale.high, Fraction(100))
        self.assertEqual(scale.displays, ("0", "50", "100"))
        self.assertEqual(dict(scale.meanings), {
            "0": "no rush",
            "50": "needs attention today",
            "100": "immediate emergency",
        })
        choices = scale.choice_set()
        self.assertEqual(choices.displays, ["0", "50", "100"])
        self.assertEqual(choices.meanings, {
            "0": "no rush",
            "50": "needs attention today",
            "100": "immediate emergency",
        })

    def test_expected_rating_is_exact_and_bounded_by_declared_anchors(self):
        scale = self.urgency()
        self.assertEqual(expected_value(scale, {"0": Fraction(1, 4), "50": Fraction(1, 2),
                                                "100": Fraction(1, 4)}), Fraction(50))
        self.assertEqual(expected_value(scale, {"0": 0.2, "50": 0.3, "100": 0.5}), Fraction(65))
        self.assertEqual(expected_value(scale, {"0": 1, "50": 0, "100": 0}), scale.low)
        self.assertEqual(expected_value(scale, {"0": 0, "50": 0, "100": 1}), scale.high)

    def test_decimal_anchors_keep_natural_labels_without_float_rounding(self):
        scale = AnchoredScale.define("calibration", -1.5, 1.5,
                                     ((-1.5, "below"), (0.25, "near zero"), (1.5, "above")))
        self.assertEqual(scale.displays, ("-1.5", "0.25", "1.5"))
        self.assertEqual(expected_value(scale, {"-1.5": 0.25, "0.25": 0.5, "1.5": 0.25}), Fraction(1, 8))

    def test_refuses_public_scale_definitions_outside_the_anchor_contract(self):
        cases = (
            (0, 100, ((0, "low"),)),
            (0, 100, tuple((i, str(i)) for i in range(11))),
            (0, 100, ((1, "low"), (100, "high"))),
            (0, 100, ((0, "low"), (70, "middle"), (60, "high"), (100, "end"))),
            (0, 100, ((0, "low"), (100, "high"), (101, "outside"))),
            (0, 100, ((0, "low"), (100, ""))),
            (0, 100, ((False, "low"), (100, "high"))),
        )
        for low, high, anchors in cases:
            with self.subTest(anchors=anchors):
                with self.assertRaises(EnglishError):
                    AnchoredScale.define("urgency", low, high, anchors)

    def test_refuses_malformed_and_degenerate_judge_distributions(self):
        scale = self.urgency()
        cases = (
            {},
            {"0": 0, "50": 0, "100": 0},
            {"0": 0.2, "50": 0.3},
            {"0": 0.2, "50": 0.3, "100": 0.5, "other": 0},
            {"0": -0.1, "50": 0.3, "100": 0.8},
            {"0": 0.2, "50": True, "100": 0.8},
            {"0": float("nan"), "50": 0, "100": 1},
        )
        for reply in cases:
            with self.subTest(reply=reply):
                with self.assertRaises(EnglishError) as caught:
                    expected_value(scale, reply)
                self.assertTrue(caught.exception.recoverable)

    def test_public_source_runs_assess_with_the_full_scale_and_exact_expectation(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
Say "{score}".
'''
        calls = []
        lines = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, choices, meanings))
            return {"0": 0.2, "50": 0.3, "100": 0.5}

        compile_source(source).run(out=lines.append, judge=judge)
        self.assertEqual(lines, ["65"])
        self.assertEqual(calls[0][2:], (["0", "50", "100"], {
            "0": "no rush", "50": "needs attention today", "100": "immediate emergency",
        }))

    def test_public_assessment_result_keeps_opinion_integrity(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
'''
        program = compile_source(source)
        score = next(binding for binding in program.compiler.globals.names.values() if binding.name == "score")
        self.assertEqual(score.integrity, "opinion")
        self.assertEqual(score.integrity_from, "a judge")

    def test_public_source_refuses_private_subjects_before_any_judge_call(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
A person has a private note (text).
There is a person called Alice whose note is "private".
Assess Alice's note on the urgency scale and let score be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())

    def test_assess_collision_with_a_program_verb_is_refused(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
To assess a note (text):
  Say "custom".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("could be your verb", caught.exception.message)

    def test_public_source_rejects_non_increasing_anchor_order(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  70 means "needs attention today".
  60 means "urgent".
  100 means "immediate emergency".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("increase strictly", caught.exception.message)

    def test_transcript_replays_anchor_probabilities_and_expected_rating(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
Say "{score}".
'''
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "assessment.jsonl"
            recorder = Transcript(path, inner=(None, lambda *_: {"0": .2, "50": .3, "100": .5}))
            recorded = []
            compile_source(source).run(out=recorded.append, judge=recorder.judge)
            replayed = []
            compile_source(source).run(out=replayed.append, judge=Transcript(path).judge)
        self.assertEqual(recorded, ["65"])
        self.assertEqual(replayed, recorded)

    def test_async_judge_answers_assess(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
Say "{score}".
'''

        async def judge(*_):
            return {"0": .2, "50": .3, "100": .5}

        lines = []
        asyncio.run(compile_source(source).run_async(out=lines.append, judge=judge))
        self.assertEqual(lines, ["65"])

    def test_try_recovers_from_a_judge_reply_with_no_positive_weight(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Try:
  Assess ticket on the urgency scale and let score be the result.
  Say "{score}".
If that fails:
  Say "no usable rating".
'''
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *_: {"0": 0, "50": 0, "100": 0})
        self.assertEqual(lines, ["no usable rating"])

    def test_prover_establishes_only_the_declared_scale_bounds(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
To review a ticket (text):
  Assess ticket on the urgency scale and let score be the result.
  In every case, score is between 0 and 100.
'''
        from englishscript.compiler import prove_source
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])

    def test_protected_control_flow_cannot_trigger_assessment(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
A person has a private secret (text).
There is a person called Alice whose secret is "private".
Let ticket be "public".
If Alice's secret is "private":
  Assess ticket on the urgency scale and let score be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())

    def test_a_shared_scale_can_be_reused_from_a_chapter(self):
        scale_chapter = '''This chapter shares only urgency scale.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
'''
        source = '''EnglishScript 1.26.
Use the scores chapter.
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
Say "{score}".
'''
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "scores.english").write_text(scale_chapter, encoding="utf-8")
            lines = []
            compile_source(source, folder).run(out=lines.append, judge=lambda *_: {"0": 0, "50": 1, "100": 0})
        self.assertEqual(lines, ["50"])

    def test_private_same_named_scales_remain_isolated_by_chapter(self):
        scale_source = '''This chapter shares nothing.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  100 means "immediate emergency".
'''
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "first.english").write_text(scale_source, encoding="utf-8")
            Path(folder, "second.english").write_text(scale_source, encoding="utf-8")
            compile_source("Use the first and second chapters.\n", folder)

    def test_assess_is_not_a_total_never_fails_verb(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
To review:
  This verb never fails.
  Let ticket be "A test.".
  Assess ticket on the urgency scale and let score be the result.
'''
        from englishscript.compiler import prove_source
        results, _, _ = prove_source(source)
        self.assertEqual(results[0].status, "fails")


if __name__ == "__main__":
    unittest.main()
