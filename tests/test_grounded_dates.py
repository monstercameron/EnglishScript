from datetime import date
import unittest

from englishscript._grounded import _date_value_matches, _ground_field
from englishscript.runtime import RecordValue


def candidate(value, passage, start=None):
    return RecordValue("candidate", (("value", value), ("passage", passage), ("start", start)))


class GroundedDateTests(unittest.TestCase):
    def ground(self, value, passage, source=None, start=None):
        return _ground_field(candidate(value, passage, start), source or passage,
                             "due date", "date", {})

    def test_iso_and_us_written_dates_bind_to_same_calendar_date(self):
        expected = date(2026, 3, 13)
        for passage in ("2026-03-13", "March 13, 2026", "Mar. 13th, 2026", "March 13 2026"):
            with self.subTest(passage=passage):
                result, complaint = self.ground(expected, passage)
                self.assertIsNone(complaint)
                self.assertEqual(result.field("value"), expected)
                self.assertEqual(result.field("start"), 1)
                self.assertEqual(result.field("end"), len(passage))

    def test_leap_day_is_calendar_validated(self):
        result, complaint = self.ground(date(2024, 2, 29), "February 29, 2024")
        self.assertIsNone(complaint)
        self.assertEqual(result.field("value"), date(2024, 2, 29))
        self.assertFalse(_date_value_matches(date(2023, 2, 28), "February 29, 2023"))

    def test_invalid_dates_and_wrong_dates_are_rejected(self):
        for expected, passage in (
            (date(2026, 3, 13), "March 14, 2026"),
            (date(2026, 3, 13), "February 30, 2026"),
            (date(2026, 3, 13), "March 13rd, 2026"),
            ("2023-02-29", "February 29, 2023"),
            (date(2026, 3, 13), "13 March 2026"),
        ):
            with self.subTest(expected=expected, passage=passage):
                result, complaint = self.ground(expected, passage)
                self.assertIsNone(result)
                self.assertIn("does not support", complaint)

    def test_date_token_boundaries_prevent_substring_matches(self):
        expected = date(2026, 3, 13)
        for passage in ("x2026-03-13", "2026-03-13x", "March 13, 20260", "xMarch 13, 2026", "_2026-03-13", "2026-03-13_"):
            with self.subTest(passage=passage):
                self.assertFalse(_date_value_matches(expected, passage))

    def test_quote_must_be_verbatim_and_repeated_quote_uses_nearest_offset(self):
        expected = date(2026, 3, 13)
        passage = "March 13, 2026"
        source = f"Originally {passage}; revised {passage}."
        second_start = source.rfind(passage) + 1
        result, complaint = self.ground(expected, passage, source=source, start=second_start)
        self.assertIsNone(complaint)
        self.assertEqual(result.field("start"), second_start)
        self.assertEqual(result.field("end"), second_start + len(passage) - 1)

        result, complaint = self.ground(expected, "Mar 13, 2026", source=source)
        self.assertIsNone(result)
        self.assertIn("word-for-word", complaint)


if __name__ == "__main__":
    unittest.main()
