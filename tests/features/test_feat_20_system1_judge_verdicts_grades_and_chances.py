import math
import tempfile
import unittest
from pathlib import Path

from englishscript import lint
from englishscript.runtime import ImageState
from tests.features._helpers import (
    assert_clean_lint,
    assert_no_banned_words,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class System1JudgeVerdictsGradesAndChancesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_judge_chance_basic_and_formatting(self):
        seen = []

        def judge(question, state, choices, meanings):
            seen.append((question, state, choices, meanings))
            return 0.725

        source = (
            'Judge "Is the tone urgent?" about "Please reply today." and let the urgency (percent) be the chance.\n'
            "Say the urgency.\n"
        )
        self.assertEqual(run_output(source, judge=judge), ["72.5%"])
        self.assertEqual(seen, [("Is the tone urgent?", "Please reply today.", None, None)])
        assert_clean_lint(self, source)

    def test_judge_verdict_with_and_without_likelihood_and_tie_break(self):
        def judge(question, state, choices, meanings):
            if "tie" in question.lower():
                return {"sales": 0.4, "support": 0.4, "returns": 0.2}
            return {"sales": 0.1, "support": 0.65, "returns": 0.25}

        source = (
            "A team is one of sales, support or returns.\n"
            'Judge "Route this note." about "Broken mug" and let first pick (team) be the verdict.\n'
            'Judge "Route with tie." about "Broken mug" and let tie pick (team) be the verdict and tie sure (percent) be the likelihood.\n'
            'Say "{first pick} | {tie pick} ({tie sure})".\n'
        )
        self.assertEqual(run_output(source, judge=judge), ["support | sales (40%)"])
        assert_clean_lint(self, source)

    def test_judge_grade_weighted_mean_half_rounds_up_and_split_differs_from_verdict(self):
        def judge(question, state, choices, meanings):
            if "halfway" in question:
                return {"low": 0.5, "middle": 0.5, "high": 0.0}
            if "split" in question:
                return {"low": 0.45, "middle": 0.10, "high": 0.45}
            return {"low": 0.1, "middle": 0.2, "high": 0.7}

        source = (
            "A level is one of low, middle or high.\n"
            'Judge "halfway case" about "note" and let half grade (level) be the grade and half prob (percent) be the likelihood.\n'
            'Judge "split case" about "note" and let split verdict (level) be the verdict.\n'
            'Judge "split case" about "note" and let split grade (level) be the grade and split prob (percent) be the likelihood.\n'
            'Judge "weighted case" about "note" and let top grade (level) be the grade.\n'
            'Say "{half grade} ({half prob}) | {split verdict} vs {split grade} ({split prob}) | {top grade}".\n'
        )
        self.assertEqual(
            run_output(source, judge=judge),
            ["middle (50%) | low vs middle (10%) | high"],
        )

    def test_choice_meanings_passed_isolated_per_set_and_refusals(self):
        seen = []

        def judge(question, state, choices, meanings):
            seen.append((choices, dict(meanings or {})))
            return {c: (0.8 if c == "returns" else 0.2) for c in choices}

        source = (
            "A team is one of sales or returns.\n"
            "A reason is one of billing or returns.\n"
            'For a team, returns means "the returns desk".\n'
            'For a reason, returns means "customer wants a refund".\n'
            'Judge "Which team?" about "x" and let t (team) be the verdict.\n'
            'Judge "Which reason?" about "x" and let r (reason) be the verdict.\n'
            'Say "{t}:{r}".\n'
        )
        self.assertEqual(run_output(source, judge=judge), ["returns:returns"])
        self.assertEqual(
            seen,
            [
                (["sales", "returns"], {"returns": "the returns desk"}),
                (["billing", "returns"], {"returns": "customer wants a refund"}),
            ],
        )

        assert_refused(
            self,
            (
                "A team is one of sales or returns.\n"
                'For a team, calm means "no action".\n'
            ),
        )
        assert_refused(
            self,
            (
                "Let label be \"desk\".\n"
                "A team is one of sales or returns.\n"
                'For a team, returns means "the {label}".\n'
            ),
        )

    def test_chance_band_exhaustiveness_gap_warning_and_modified_chance(self):
        covered = (
            "To triage:\n"
            '  Judge "Urgent?" about "msg" and let p (percent) be the chance.\n'
            "  Depending on p:\n"
            "    For less than 30%:\n"
            '      Say "low".\n'
            "      Stop.\n"
            "    For 30% to 70%:\n"
            '      Say "mid".\n'
            "      Stop.\n"
            "    For more than 70%:\n"
            '      Say "high".\n'
            "      Stop.\n"
            '  Say "unreachable".\n'
            "Triage.\n"
        )
        warnings = [p.message for p in lint(covered) if p.kind == "warning"]
        self.assertIn("This sentence is never reached: the one before it always leaves.", warnings)
        self.assertEqual(run_output(covered, judge=lambda *_: 0.705), ["high"])

        gapped = (
            "To triage:\n"
            '  Judge "Urgent?" about "msg" and let p (percent) be the chance.\n'
            "  Depending on p:\n"
            "    For less than 30%:\n"
            '      Say "low".\n'
            "    For 30% to 70%:\n"
            '      Say "mid".\n'
            "    For at least 71%:\n"
            '      Say "high".\n'
            "Triage.\n"
        )
        gap_warnings = [p.message for p in lint(gapped) if p.kind == "warning"]
        self.assertIn("No case takes a chance of more than 70% and less than 71%.", gap_warnings)
        for p in lint(gapped):
            assert_no_banned_words(self, p.message, "gap warning")

        modified = (
            "To triage:\n"
            '  Judge "Urgent?" about "msg" and let p (percent) be the chance.\n'
            "  Set p to 150%.\n"
            "  Depending on p:\n"
            "    For less than 30%:\n"
            "      Stop.\n"
            "    For 30% to 70%:\n"
            "      Stop.\n"
            "    For more than 70%:\n"
            "      Stop.\n"
            '  Say "after".\n'
            "Triage.\n"
        )
        mod_warnings = [p.message for p in lint(modified) if p.kind == "warning"]
        self.assertNotIn("This sentence is never reached: the one before it always leaves.", mod_warnings)

    def test_batched_judges_groups_independent_consecutive_questions(self):
        batches = []

        def judges(requests):
            batches.append([(r["question"], r["scale"]) for r in requests])
            out = []
            for req in requests:
                if req["choices"] is None:
                    out.append(0.6)
                else:
                    out.append({"low": 0.1, "high": 0.9})
            return out

        source = (
            "A level is one of low or high.\n"
            'Judge "Angry?" about "Order broke" and let anger (percent) be the chance.\n'
            'Judge "Refund?" about "Order broke" and let refund (percent) be the chance.\n'
            'Judge "Severity?" about "Order broke" and let severity (level) be the grade.\n'
            'Say "{anger}|{refund}|{severity}".\n'
        )
        self.assertEqual(run_output(source, judges=judges), ["60%|60%|high"])
        self.assertEqual(
            batches,
            [[("Angry?", False), ("Refund?", False), ("Severity?", True)]],
        )

    def test_batched_judges_breaks_on_dependency(self):
        batches = []

        def judges(requests):
            batches.append([r["question"] for r in requests])
            return [0.8] * len(requests)

        source = (
            'Judge "First?" about "note" and let risk score (percent) be the chance.\n'
            'Judge "Given {risk score}, escalate?" about "note" and let esc (percent) be the chance.\n'
            'Say "{risk score}|{esc}".\n'
        )
        self.assertEqual(run_output(source, judges=judges), ["80%|80%"])
        self.assertEqual(batches, [["First?"], ["Given 80%, escalate?"]])

    def test_batched_judges_error_in_second_preserves_first_answer(self):
        calls = []

        def judges(requests):
            calls.append([r["question"] for r in requests])
            if len(requests) == 2:
                return [0.4, 2.5]
            return [0.9]

        source = (
            "Try:\n"
            '  Judge "First?" about "mail" and let first score (percent) be the chance.\n'
            '  Judge "Second?" about "mail" and let second score (percent) be the chance.\n'
            '  Say "unreachable".\n'
            "If that fails because of a bad reply:\n"
            '  Judge "First?" about "mail" and let cached (percent) be the chance.\n'
            '  Judge "Second?" about "mail" and let retried (percent) be the chance.\n'
            '  Say "{cached}|{retried}".\n'
        )
        self.assertEqual(run_output(source, judges=judges), ["40%|90%"])
        self.assertEqual(calls, [["First?", "Second?"], ["Second?"]])

    def test_memoization_caches_across_calls_and_survives_failed_try(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state))
            return 0.35

        source = (
            "Try:\n"
            '  Judge "Spam?" about "Buy now" and let first (percent) be the chance.\n'
            '  Fail because "rollback world".\n'
            "If that fails:\n"
            '  Judge "Spam?" about "Buy now" and let second (percent) be the chance.\n'
            "  Say second.\n"
        )
        self.assertEqual(run_output(source, judge=judge), ["35%"])
        self.assertEqual(calls, [("Spam?", "Buy now")])

    def test_memoization_distinguishes_verdict_vs_grade_and_chapter_meanings(self):
        (self.root / "east_mod.english").write_text(
            (
                "This chapter shares only check east.\n"
                "A tone is one of red or blue.\n"
                'For a tone, red means "warm".\n'
                "To check east:\n"
                '  Judge "Tone?" about "text" and let pick (tone) be the verdict.\n'
                "  Say pick.\n"
            ),
            encoding="utf-8",
        )
        (self.root / "west_mod.english").write_text(
            (
                "This chapter shares only check west.\n"
                "A tone is one of red or blue.\n"
                'For a tone, red means "danger".\n'
                "To check west:\n"
                '  Judge "Tone?" about "text" and let pick (tone) be the verdict.\n'
                "  Say pick.\n"
            ),
            encoding="utf-8",
        )
        calls = []

        def judge(question, state, choices, meanings):
            calls.append(meanings.get("red"))
            if meanings.get("red") == "warm":
                return {"red": 0.9, "blue": 0.1}
            return {"red": 0.1, "blue": 0.9}

        source = (
            "Use the east mod chapter.\n"
            "Use the west mod chapter.\n"
            "Check east.\n"
            "Check west.\n"
            "Check east.\n"
        )
        self.assertEqual(run_output(source, folder=self.root, judge=judge), ["red", "blue", "red"])
        self.assertEqual(calls, ["warm", "danger"])

    def test_memoization_distinguishes_distinct_patterns_with_same_shape(self):
        calls = []

        def model(question, state, shape, complaint):
            calls.append(question)
            return "#1111" if len(calls) == 1 else "#2222"

        source = (
            'A first tag looks like "#" and 4 digits.\n'
            'A second tag looks like "#" and 4 digits.\n'
            'Ask the model "Code?" about "doc" and let first code (first tag) be the reply.\n'
            'Ask the model "Code?" about "doc" and let second code (second tag) be the reply.\n'
            'Say "{first code}|{second code}".\n'
        )
        self.assertEqual(run_output(source, model=model), ["#1111|#2222"])
        self.assertEqual(len(calls), 2)

    def test_judge_about_records_tagged_unions_lists_maps_sets_and_dates(self):
        states = []

        def judge(question, state, choices, meanings):
            states.append((question, state))
            return 0.5

        source = (
            "An item is a record with a title (text) and a qty (number).\n"
            "A status is one of:\n"
            "  idle.\n"
            "  ready with a note (text).\n"
            'Let rec be an item whose title is "Pen" and whose qty is 3.\n'
            'Let st (status) be ready whose note is "go".\n'
            "Let nums be a list of 1, 2 and 3.\n"
            "Let scores be an empty map from text to number.\n"
            'Set the entry for "Ada" in scores to 9.\n'
            'Let tags be a set of "fast" and "clean".\n'
            'Let day be the date "2026-03-01".\n'
            'Judge "Rec?" about rec and let p1 (percent) be the chance.\n'
            'Judge "Union?" about st and let p2 (percent) be the chance.\n'
            'Judge "List?" about nums and let p3 (percent) be the chance.\n'
            'Judge "Map?" about scores and let p4 (percent) be the chance.\n'
            'Judge "Set?" about tags and let p5 (percent) be the chance.\n'
            'Judge "Date?" about day and let p6 (percent) be the chance.\n'
            'Say "{p1}|{p2}|{p3}|{p4}|{p5}|{p6}".\n'
        )
        self.assertEqual(run_output(source, judge=judge), ["50%|50%|50%|50%|50%|50%"])
        self.assertEqual(len(states), 6)
        self.assertIn("Pen", states[0][1])
        self.assertIn("ready", states[1][1])
        self.assertIn("1", states[2][1])
        self.assertIn("Ada", states[3][1])
        self.assertIn("fast", states[4][1])
        self.assertIn("2026-03-01", states[5][1])

    def test_judge_about_valid_png_and_jpeg_images(self):
        png_path = self.root / "sample.png"
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        png_path.write_bytes(png_bytes)

        jpg_path = self.root / "sample.jpg"
        jpg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
        jpg_path.write_bytes(jpg_bytes)

        seen = []

        def judge(question, state, choices, meanings):
            seen.append(state)
            return 0.9

        source = (
            f'Judge "Clear?" about the image in the file "{png_path.as_posix()}" and let p1 (percent) be the chance.\n'
            f'Judge "Sharp?" about the image in the file "{jpg_path.as_posix()}" and let p2 (percent) be the chance.\n'
            'Say "{p1}|{p2}".\n'
        )
        self.assertEqual(run_output(source, judge=judge), ["90%|90%"])
        self.assertIsInstance(seen[0], ImageState)
        self.assertEqual(seen[0].format, "png")
        self.assertEqual(seen[0].data, png_bytes)
        self.assertIsInstance(seen[1], ImageState)
        self.assertEqual(seen[1].format, "jpeg")
        self.assertEqual(seen[1].data, jpg_bytes)

    def test_judge_about_missing_non_image_and_oversized_image_fails_cleanly(self):
        missing = self.root / "does_not_exist.png"
        text_file = self.root / "notes.txt"
        text_file.write_text("plain text, not an image", encoding="utf-8")
        huge_png = self.root / "huge.png"
        huge_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * (16 * 1024 * 1024 + 32))

        for path in (missing, text_file, huge_png):
            with self.subTest(path=path.name):
                source = (
                    f'Judge "Ok?" about the image in the file "{path.as_posix()}" '
                    "and let p (percent) be the chance.\n"
                    "Say p.\n"
                )
                assert_runtime_error(self, source, judge=lambda *_: 0.5)

                recoverable = (
                    "Try:\n"
                    f'  Judge "Ok?" about the image in the file "{path.as_posix()}" '
                    "and let p (percent) be the chance.\n"
                    "If that fails:\n"
                    '  Say "caught".\n'
                )
                self.assertEqual(run_output(recoverable, judge=lambda *_: 0.5), ["caught"])

    def test_failure_no_model_when_nothing_listening(self):
        source = (
            "Try:\n"
            '  Judge "Ok?" about "text" and let p (percent) be the chance.\n'
            "If that fails because of no model:\n"
            '  Say "no-model:{the problem}".\n'
        )
        self.assertEqual(run_output(source), ["no-model:No model is listening."])

    def test_failure_bad_reply_for_out_of_range_nan_missing_extra_and_all_zero_grade(self):
        bad_chances = [-0.1, 1.1, math.nan, math.inf, "not-a-number"]
        chance_src = (
            "Try:\n"
            '  Judge "Ok?" about "x" and let p (percent) be the chance.\n'
            "If that fails because of a bad reply:\n"
            '  Say "bad-reply".\n'
        )
        for bad in bad_chances:
            with self.subTest(bad=bad):
                self.assertEqual(run_output(chance_src, judge=lambda *_, v=bad: v), ["bad-reply"])

        verdict_src = (
            "A team is one of sales or support.\n"
            "Try:\n"
            '  Judge "Team?" about "x" and let t (team) be the verdict.\n'
            "If that fails because of a bad reply:\n"
            '  Say "bad-verdict".\n'
        )
        bad_verdicts = [
            {"sales": 1.0},
            {"sales": 0.5, "support": 0.5, "extra": 0.0},
            {"sales": -0.2, "support": 0.8},
            {"sales": math.nan, "support": 0.5},
        ]
        for bad in bad_verdicts:
            with self.subTest(bad=bad):
                self.assertEqual(run_output(verdict_src, judge=lambda *_, v=bad: v), ["bad-verdict"])

        all_zero_grade = (
            "A level is one of low, middle or high.\n"
            "Try:\n"
            '  Judge "Level?" about "x" and let g (level) be the grade.\n'
            "If that fails because of a bad reply:\n"
            '  Say "bad-grade".\n'
        )
        self.assertEqual(
            run_output(all_zero_grade, judge=lambda *_: {"low": 0.0, "middle": 0.0, "high": 0.0}),
            ["bad-grade"],
        )

    def test_failure_bad_batch_length_raises_clean_error(self):
        source = (
            'Judge "A?" about "x" and let p1 (percent) be the chance.\n'
            'Judge "B?" about "x" and let p2 (percent) be the chance.\n'
            'Say "{p1}|{p2}".\n'
        )
        assert_runtime_error(self, source, judges=lambda reqs: [0.5])

    def test_refused_judge_without_about(self):
        assert_refused(
            self,
            'Judge "Is it raining?" and let rain (percent) be the chance.\n',
        )

    def test_refused_chance_with_likelihood(self):
        assert_refused(
            self,
            'Judge "Angry?" about "text" and let a (percent) be the chance and s (percent) be the likelihood.\n',
        )

    def test_refused_verb_named_judge_ambiguity(self):
        source = (
            "To judge a prompt (text) about a subject (text):\n"
            '  Say "{the prompt}:{the subject}".\n'
            'Judge "Angry?" about "text" and let a (percent) be the chance.\n'
        )
        assert_refused(self, source)

    def test_refused_judge_inside_to_work_out(self):
        source = (
            "To work out the risk (percent) of a note (text):\n"
            '  Judge "Risky?" about the note and let p (percent) be the chance.\n'
            "  The answer is p.\n"
            'Say the risk of "hello".\n'
        )
        assert_refused(self, source)


if __name__ == "__main__":
    unittest.main()
