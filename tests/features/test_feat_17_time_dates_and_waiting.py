import time
import unittest

from englishscript import EnglishError, compile_source
from tests.features._helpers import (
    assert_clean_lint,
    assert_error_is_clean,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TimeDatesAndWaitingTests(unittest.TestCase):
    def test_time_units_and_formatting(self):
        source = (
            "Let ms1 (time) be 1 millisecond.\n"
            "Let ms2 (time) be 500 milliseconds.\n"
            "Let s1 (time) be 1 second.\n"
            "Let s2 (time) be 90 seconds.\n"
            "Let m1 (time) be 1 minute.\n"
            "Let m2 (time) be 2 minutes.\n"
            "Let h1 (time) be 1 hour.\n"
            "Let h2 (time) be 2 hours.\n"
            "Say s1.\n"
            "Say s2.\n"
            "Say m1.\n"
            "Say m2.\n"
            "Say h1.\n"
            "Say h2.\n"
            "Say ms2.\n"
            "Say ms1.\n"
        )
        self.assertEqual(
            run_output(source),
            [
                "1 second",
                "90 seconds",
                "60 seconds",
                "120 seconds",
                "3,600 seconds",
                "7,200 seconds",
                "0.5 seconds",
                "0.001 seconds",
            ],
        )
        assert_clean_lint(self, source)

    def test_time_arithmetic_and_comparisons(self):
        source = (
            "Let first span be 1 minute + 30 seconds.\n"
            "Let second span be first span - 15 seconds.\n"
            "Let third span be second span * 2.\n"
            "Let fourth span be 3 * 20 seconds.\n"
            "Let fifth span be third span / 3.\n"
            "Let ratio be 1 hour / 15 minutes.\n"
            'Say "{first span} | {second span} | {third span} | {fourth span} | {fifth span} | {ratio}".\n'
            "If 1 minute is 60 seconds and 500 milliseconds is less than 1 second:\n"
            '  Say "eq-lt".\n'
            "If 2 minutes is more than 90 seconds and 1 hour is at least 60 minutes:\n"
            '  Say "gt-ge".\n'
            "If 30 seconds is at most 1 minute and 45 seconds is between 30 seconds and 1 minute:\n"
            '  Say "le-between".\n'
        )
        self.assertEqual(
            run_output(source),
            [
                "90 seconds | 75 seconds | 150 seconds | 60 seconds | 50 seconds | 4",
                "eq-lt",
                "gt-ge",
                "le-between",
            ],
        )
        assert_clean_lint(self, source)

    def test_time_unit_words_remain_free_as_ordinary_names(self):
        source = (
            "Let the second be 2.\n"
            "Let the minute be 15.\n"
            "Let the hour be 8.\n"
            "Let the second guess be 42.\n"
            'Say "{the second}:{the minute}:{the hour}:{the second guess}".\n'
        )
        self.assertEqual(run_output(source), ["2:15:8:42"])
        assert_clean_lint(self, source)

    def test_time_invalid_arithmetic_refused(self):
        assert_refused(self, "Say 5 seconds + 3.\n")
        assert_refused(self, "Say 5 seconds - 1.\n")
        assert_refused(self, "Say 5 seconds * 2 seconds.\n")
        assert_refused(self, "Say 10 / 2 seconds.\n")

    def test_fixed_durations_and_calendar_offsets_in_the_same_program(self):
        source = (
            'Let launch be the date "2028-02-28".\n'
            'Let deadline be 1 day after launch.\n'
            'Let review window be 1 week - 3 days.\n'
            'Say "{deadline} | {the review window / 1 hour}".\n'
        )
        self.assertEqual(run_output(source), ["2028-02-29 | 96"])

    def test_date_creation_arithmetic_and_parts(self):
        source = (
            'Let launch be the date "2026-03-01".\n'
            "Let after ten be 10 days after launch.\n"
            "Let before one be 1 day before launch.\n"
            "Let span be the days from before one to after ten.\n"
            "Let neg span be the days from after ten to before one.\n"
            'Say "{launch} | {after ten} | {before one}".\n'
            'Say "{span} | {neg span}".\n'
            'Say "{the year of launch}-{the month of launch}-{the day of launch} ({the weekday of launch})".\n'
        )
        self.assertEqual(
            run_output(source),
            [
                "2026-03-01 | 2026-03-11 | 2026-02-28",
                "11 | -11",
                "2,026-3-1 (Sunday)",
            ],
        )
        assert_clean_lint(self, source)

    def test_leap_year_valid_and_invalid_dates(self):
        valid_leap = (
            'Let leap be the date "2024-02-29".\n'
            "Let next day be 1 day after leap.\n"
            'Say "{leap} -> {next day}".\n'
        )
        self.assertEqual(run_output(valid_leap), ["2024-02-29 -> 2024-03-01"])

        for bad in ("2026-02-30", "not-a-date", "2026-13-01", "2025-02-29"):
            with self.subTest(bad=bad):
                assert_refused(self, f'Let d be the date "{bad}".\n')

        runtime_parse = (
            'Let bad1 be "2026-02-30" as a date.\n'
            'Let bad2 be "not-a-date" as a date.\n'
            'Let bad3 be "2026-13-01" as a date.\n'
            'Let bad4 be "2025-02-29" as a date.\n'
            'Let good be "2024-02-29" as a date.\n'
            'Say "{bad1}|{bad2}|{bad3}|{bad4}|{good}".\n'
        )
        self.assertEqual(
            run_output(runtime_parse),
            ["nothing|nothing|nothing|nothing|2024-02-29"],
        )

    def test_date_comparisons(self):
        source = (
            'Let d1 be the date "2026-01-10".\n'
            'Let d2 be the date "2026-01-15".\n'
            'Let d3 be the date "2026-01-20".\n'
            'Let d2 copy be the date "2026-01-15".\n'
            "If d1 is less than d2 and d3 is more than d2:\n"
            '  Say "lt-gt".\n'
            "If d1 is at most d2 and d2 is at most d2 copy and d3 is at least d2:\n"
            '  Say "le-ge".\n'
            "If d2 is d2 copy and d1 is not d3:\n"
            '  Say "eq-ne".\n'
            "If d2 is between d1 and d3:\n"
            '  Say "between".\n'
            "If d1 comes before d2 and d3 comes after d2:\n"
            '  Say "before-after".\n'
        )
        self.assertEqual(
            run_output(source),
            ["lt-gt", "le-ge", "eq-ne", "between", "before-after"],
        )
        assert_clean_lint(self, source)

    def test_date_in_records_maps_sets_json_and_depending_on(self):
        source = (
            "A milestone is a record with a label (text) and a due (date).\n"
            'Let d1 be the date "2026-03-01".\n'
            'Let d2 be the date "2026-04-01".\n'
            'Let m be a milestone whose label is "Alpha" and whose due is d1.\n'
            "Let calendar be an empty map from date to text.\n"
            'Set the entry for d1 in calendar to "Launch".\n'
            'Set the entry for d2 in calendar to "Review".\n'
            "Let holidays be a set of d1, d2, and d1.\n"
            "Let encoded be the json of m.\n"
            "Let decoded be encoded from json as milestone.\n"
            "If decoded is not nothing:\n"
            '  Say "{decoded\'s label}:{decoded\'s due}".\n'
            'Let found event be the entry for d1 in calendar or else "?".\n'
            'Say "{found event}|{the number of items in holidays}".\n'
            "Depending on d2:\n"
            '  For the date "2026-03-01":\n'
            '    Say "march".\n'
            '  For the date "2026-04-01":\n'
            '    Say "april".\n'
            "  Otherwise:\n"
            '    Say "other".\n'
        )
        self.assertEqual(
            run_output(source),
            ["Alpha:2026-03-01", "Launch|2", "april"],
        )
        assert_clean_lint(self, source)

    def test_date_depending_on_ranges(self):
        source = (
            'To classify a day (date):\n'
            "  Depending on the day:\n"
            '    For before the date "2026-03-01":\n'
            '      Say "winter".\n'
            '    For the date "2026-03-01" to the date "2026-05-31":\n'
            '      Say "spring".\n'
            "    Otherwise:\n"
            '      Say "later".\n'
            'Classify the date "2026-02-15".\n'
            'Classify the date "2026-04-10".\n'
            'Classify the date "2026-08-01".\n'
        )
        self.assertEqual(run_output(source), ["winter", "spring", "later"])

    def test_wait_time_runs_instantly_on_simulated_clock(self):
        source = (
            'Say "start".\n'
            "Wait for 2 hours.\n"
            "Wait for 30 minutes.\n"
            "Wait for 500 milliseconds.\n"
            'Say "end".\n'
        )
        started = time.perf_counter()
        out = run_output(source, testing=True)
        elapsed = time.perf_counter() - started
        self.assertEqual(out, ["start", "end"])
        self.assertLess(elapsed, 2.0)

    def test_wait_until_already_true_does_not_pause(self):
        source = (
            "Let ready be yes.\n"
            "Meanwhile:\n"
            "  Wait for 1 second.\n"
            '  Say "later".\n'
            "Wait until ready is yes.\n"
            'Say "immediate".\n'
        )
        self.assertEqual(run_output(source, testing=True), ["immediate", "later"])

    def test_wait_until_waits_for_background_change(self):
        source = (
            "Let gate be 0.\n"
            "Meanwhile:\n"
            "  Wait for 2 seconds.\n"
            "  Set gate to 1.\n"
            "  Wait for 2 seconds.\n"
            "  Set gate to 2.\n"
            "Wait until gate is 2.\n"
            'Say "reached:{gate}".\n'
        )
        self.assertEqual(run_output(source, testing=True), ["reached:2"])

    def test_every_time_until_condition(self):
        source = (
            "Let ticks be 0.\n"
            "Every 5 seconds until ticks is 3:\n"
            "  Add 1 to ticks.\n"
            '  Say "tick-{ticks}".\n'
            'Say "done".\n'
        )
        self.assertEqual(
            run_output(source, testing=True),
            ["tick-1", "tick-2", "tick-3", "done"],
        )
        assert_clean_lint(self, source)

    def test_every_when_condition_starts_true_skips_body_after_wait(self):
        source = (
            "Let done be yes.\n"
            "Every 1 second until done is yes:\n"
            '  Say "should-not-run".\n'
            'Say "finished".\n'
        )
        self.assertEqual(run_output(source, testing=True), ["finished"])

    def test_try_within_timeout_and_success(self):
        timed_out = (
            "Let value be 10.\n"
            "Try within 1 second:\n"
            "  Set value to 99.\n"
            "  Wait for 3 seconds.\n"
            '  Say "never".\n'
            "If that fails because of a timeout:\n"
            '  Say "timed-out:{value}".\n'
        )
        self.assertEqual(run_output(timed_out, testing=True), ["timed-out:10"])

        succeeded = (
            "Let value be 10.\n"
            "Try within 5 seconds:\n"
            "  Wait for 1 second.\n"
            "  Set value to 42.\n"
            "If that fails because of a timeout:\n"
            '  Say "timed-out".\n'
            'Say "ok:{value}".\n'
        )
        self.assertEqual(run_output(succeeded, testing=True), ["ok:42"])

    def test_try_while_interruption_and_already_false(self):
        interrupted = (
            "Let active be yes.\n"
            "Meanwhile:\n"
            "  Wait for 1 second.\n"
            "  Set active to no.\n"
            "Try while active is yes:\n"
            "  Wait for 4 seconds.\n"
            '  Say "late".\n'
            "If that fails because of an interruption:\n"
            '  Say "interrupted".\n'
        )
        self.assertEqual(run_output(interrupted, testing=True), ["interrupted"])

        already_false = (
            "Let active be no.\n"
            "Try while active is yes:\n"
            "  Wait for 1 second.\n"
            '  Say "late".\n'
            "If that fails because of an interruption:\n"
            '  Say "stopped-at-once".\n'
        )
        self.assertEqual(run_output(already_false, testing=True), ["stopped-at-once"])

    def test_try_within_while_simultaneous_expiry_and_false_condition_is_interruption(self):
        source = (
            "Let active be yes.\n"
            "Meanwhile:\n"
            "  Wait for 1 second.\n"
            "  Set active to no.\n"
            "Try within 2 seconds while active is yes:\n"
            "  Wait for 5 seconds.\n"
            '  Say "late".\n'
            "If that fails because of an interruption:\n"
            '  Say "interruption-wins".\n'
            "If that fails because of a timeout:\n"
            '  Say "timeout-won".\n'
        )
        self.assertEqual(run_output(source, testing=True), ["interruption-wins"])

    def test_wait_negative_time_refused_or_runtime_error(self):
        source = "Wait for -1 seconds.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda *_: None, testing=True)
        assert_error_is_clean(self, caught.exception, "negative wait")

        dynamic_neg = (
            "Let span be 1 second - 3 seconds.\n"
            "Wait for span.\n"
        )
        assert_runtime_error(self, dynamic_neg, testing=True)

    def test_wait_inside_to_work_out_refused(self):
        source = (
            "To work out the delayed (number):\n"
            "  Wait for 1 second.\n"
            "  The answer is 1.\n"
            "Say the delayed.\n"
        )
        assert_refused(self, source)

    def test_wait_inside_together_as_one_change_refused(self):
        source = (
            "Let n be 0.\n"
            "Together as one change:\n"
            "  Add 1 to n.\n"
            "  Wait for 1 second.\n"
        )
        assert_refused(self, source)

        transitive = (
            "Let n be 0.\n"
            "To pause briefly:\n"
            "  Wait for 1 second.\n"
            "Together as one change:\n"
            "  Add 1 to n.\n"
            "  Pause briefly.\n"
        )
        assert_refused(self, transitive)

    def test_every_without_until_refused(self):
        source = (
            "Every 2 seconds:\n"
            '  Say "forever".\n'
        )
        assert_refused(self, source, fragment="until")


if __name__ == "__main__":
    unittest.main()
