import textwrap
import threading
import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply
from englishscript._profiles import current_provider_context
from englishscript.describe import analyze_questions


class SyncProfileDeadlineTests(unittest.TestCase):
    def test_sync_deadline_reports_before_blocked_listener_returns(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "  within 0.05 seconds.\n"
            "  effort low.\n"
            "With quick consideration:\n"
            '  Ask the model "Summarize." and let response (text) be the reply.\n'
            "  Say response.\n"
        )
        entered = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def slow_model(*_args):
            entered.set()
            release.wait(timeout=5.0)
            finished.set()
            return MeteredReply("late", 5, 5)

        slow_model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        program = compile_source(source)
        try:
            with self.assertRaises(EnglishError) as raised:
                program.run(lambda _text: None, model=slow_model)
            self.assertEqual(raised.exception.problem, "model budget")
            self.assertIn("time limit", raised.exception.message)
            self.assertTrue(entered.is_set())
            self.assertFalse(finished.is_set())
            self.assertIsNone(current_provider_context())
        finally:
            release.set()

    def test_try_recovers_from_sync_deadline_before_late_listener_returns(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "  within 0.05 seconds.\n"
            "  effort low.\n"
            "Try:\n"
            "  With quick consideration:\n"
            '    Ask the model "Summarize." and let response (text) be the reply.\n'
            "    Say response.\n"
            "If that fails:\n"
            '  Say "timed out".\n'
        )
        release = threading.Event()
        finished = threading.Event()

        def slow_model(*_args):
            release.wait(timeout=5.0)
            finished.set()
            return MeteredReply("late", 5, 5)

        slow_model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        output = []
        program = compile_source(source)
        try:
            program.run(output.append, model=slow_model)
            self.assertEqual(output, ["timed out"])
            self.assertFalse(finished.is_set())
        finally:
            release.set()

    def test_nested_outer_deadline_interrupts_sync_listener_in_longer_inner_profile(self):
        source = (
            "Outer limit is a thinking profile with:\n"
            "  at most 2 model calls.\n"
            "  at most 100 generated tokens.\n"
            "  within 0.05 seconds.\n"
            "  effort high.\n"
            "Inner limit is a thinking profile with:\n"
            "  at most 2 model calls.\n"
            "  at most 100 generated tokens.\n"
            "  within 5 seconds.\n"
            "  effort low.\n"
            "With outer limit:\n"
            "  With inner limit:\n"
            '    Ask the model "Summarize." and let response (text) be the reply.\n'
            "    Say response.\n"
        )
        release = threading.Event()
        finished = threading.Event()
        seen_context = []

        def slow_model(*_args):
            seen_context.append(current_provider_context())
            release.wait(timeout=5.0)
            finished.set()
            return MeteredReply("late", 5, 5)

        slow_model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        program = compile_source(source)
        try:
            with self.assertRaises(EnglishError) as raised:
                program.run(lambda _text: None, model=slow_model)
            self.assertEqual(raised.exception.problem, "model budget")
            self.assertIn("time limit", raised.exception.message)
            self.assertFalse(finished.is_set())
            self.assertEqual(len(seen_context), 1)
            self.assertEqual(seen_context[0].effort, "low")
            self.assertLessEqual(seen_context[0].remaining_seconds, 0.1)
            self.assertIsNone(current_provider_context())
        finally:
            release.set()

    def test_questions_ask_about_a_time_limit_without_a_fallback(self):
        profile = ("Quick consideration is a thinking profile with:\n  at most 1 model call.\n"
                   "  at most 100 generated tokens.\n  within 5 seconds.\n")
        block = 'With quick consideration:\n  Ask the model "Hi?" and let response (text) be the reply.\n  Say response.\n'
        guarded = "Try:\n" + textwrap.indent(block, "  ") + 'If that fails:\n  Say "Too slow.".\n'

        def checks(source):
            return [question["check"] for question in analyze_questions(source)]

        self.assertIn("time_limit_without_fallback", checks(profile + block))
        self.assertNotIn("time_limit_without_fallback", checks(profile + guarded))
        self.assertNotIn("time_limit_without_fallback", checks(profile.replace("  within 5 seconds.\n", "") + block))

    def test_a_listener_is_called_directly_where_threads_cannot_start(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "  within 5 seconds.\n"
            "With quick consideration:\n"
            '  Ask the model "Summarize." and let response (text) be the reply.\n'
            "  Say response.\n"
        )

        def model(*_args):
            return MeteredReply("ready", 5, 5)

        model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        output = []
        with patch("threading.Thread.start", side_effect=RuntimeError("can't start new thread")):
            compile_source(source).run(output.append, model=model)
        self.assertEqual(output, ["ready"])

    def test_sync_listener_error_before_deadline_propagates_and_restores_context(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "  within 2 seconds.\n"
            "  effort low.\n"
            "With quick consideration:\n"
            '  Ask the model "Summarize." and let response (text) be the reply.\n'
            "  Say response.\n"
        )

        def failing_model(*_args):
            raise RuntimeError("boom")

        failing_model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda _text: None, model=failing_model)
        self.assertEqual(raised.exception.key, "model_fault")
        self.assertIsNone(current_provider_context())

    def test_fast_sync_listener_succeeds_with_provider_context(self):
        source = (
            "Quick consideration is a thinking profile with:\n"
            "  at most 1 model call.\n"
            "  at most 100 generated tokens.\n"
            "  within 2 seconds.\n"
            "  effort low.\n"
            "With quick consideration:\n"
            '  Ask the model "Summarize." and let response (text) be the reply.\n'
            "  Say response.\n"
        )
        seen = []

        def fast_model(*_args):
            seen.append(current_provider_context())
            return MeteredReply("ok", 4, 6)

        fast_model.f4_profile = ExecutionProfile(100, 50, Fraction(0), Fraction(0))
        output = []
        compile_source(source).run(output.append, model=fast_model)
        self.assertEqual(output, ["ok"])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].effort, "low")
        self.assertGreater(seen[0].remaining_seconds, 0)
        self.assertIsNone(current_provider_context())


if __name__ == "__main__":
    unittest.main()
