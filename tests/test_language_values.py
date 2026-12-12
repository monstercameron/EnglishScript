import unittest

from englishscript import compile_source
from englishscript._language_tasks import violations

LANGUAGES = ("en", "es")


class LanguageValueNormalizationTests(unittest.TestCase):
    def test_number_words_are_explicitly_limited_and_normalized(self):
        equivalents = (
            ("Ship 3 apples.", "Envía tres manzanas."),
            ("Ship 21 apples.", "Envía twenty-one manzanas."),
            ("Ship 32 apples.", "Envía treinta y dos manzanas."),
            ("Ship uno apple.", "Ship 1 apple."),
        )
        for source, output in equivalents:
            with self.subTest(source=source, output=output):
                self.assertEqual(violations(output, source, preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertTrue(violations("Envía tres manzanas.", "Envía cuatro manzanas.", preserve_numbers=True, number_languages=LANGUAGES))
        self.assertTrue(violations("Envía cuatro manzanas.", "Ship 3 apples.", preserve_numbers=True, number_languages=LANGUAGES))
        self.assertTrue(violations("Envía tres manzanas.", "Ship 3 apples." , preserve_numbers=True))
        with self.assertRaisesRegex(ValueError, "selected from 'en' and 'es'"):
            violations("tres", "3", preserve_numbers=True, number_languages=("fr",))

    def test_spoken_values_do_not_erase_currency_or_percentage(self):
        self.assertEqual(violations("three dollars", "$3", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertEqual(violations("one thousand USD", "$1,000", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertEqual(violations("mil dólares", "$1,000", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertEqual(violations("tres dólares", "$3", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertTrue(violations("three euros", "$3", preserve_numbers=True, number_languages=LANGUAGES))
        self.assertTrue(violations("four dollars", "$3", preserve_numbers=True, number_languages=LANGUAGES))
        self.assertEqual(violations("three percent", "3%", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertEqual(violations("tres por ciento", "3%", preserve_numbers=True, number_languages=LANGUAGES), ())
        self.assertEqual(violations("1.000 USD", "$1,000", preserve_numbers=True), ())
        self.assertTrue(violations("$1,001", "$1,000", preserve_numbers=True))

    def test_full_english_and_spanish_month_dates_match_but_changed_or_added_dates_fail(self):
        self.assertEqual(violations("The visit is 1 de mayo de 2026.", "The visit is May 1, 2026.", preserve_dates=True), ())
        self.assertEqual(violations("The visit is 1 de mayo de 2026.", "The visit is 2026-05-01.", preserve_dates=True), ())
        self.assertTrue(violations("The visit is 2 de mayo de 2026.", "The visit is May 1, 2026.", preserve_dates=True))
        self.assertTrue(violations("The visit is May 1, 2026 and June 2, 2026.", "The visit is May 1, 2026.", preserve_dates=True))

    def test_numeric_dates_require_an_explicit_locale_when_formats_are_ambiguous(self):
        self.assertTrue(violations("Visit 2/1/2026.", "Visit 1/2/2026.", preserve_dates=True))
        self.assertEqual(violations("Visit January 2, 2026.", "Visit 1/2/2026.", preserve_dates=True, date_locale="en-US"), ())
        self.assertEqual(violations("Visit 1 de febrero de 2026.", "Visit 1/2/2026.", preserve_dates=True, date_locale="en-GB"), ())
        with self.assertRaisesRegex(ValueError, "date locale must be explicit"):
            violations("Visit 1/2/2026.", "Visit 1/2/2026.", preserve_dates=True, date_locale="en")

    def test_number_violations_return_complete_messages(self):
        self.assertEqual(
            violations("No quedan 8.", "Quedan 7.", preserve_numbers=True),
            ("Preserve exactly the source's number, amount, and percentage occurrences. "
             "The output must not add, omit, or duplicate them.",),
        )

    def test_language_task_retries_changed_spelled_numbers_then_accepts_equivalent_spanish(self):
        source = '''EnglishScript 1.13.
Let message be "Ship 3 apples.".
Translate the message into "Spanish" preserving all numbers and let translated (text) be the result.
Say translated.
'''
        class Model:
            def __init__(self):
                self.replies = iter(("Envía cuatro manzanas.", "Envía tres manzanas."))
                self.calls = 0

            def __call__(self, question, state, shape, complaint):
                self.calls += 1
                return next(self.replies)

        model = Model()
        output = []
        compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["Envía tres manzanas."])
        self.assertEqual(model.calls, 2)


if __name__ == "__main__":
    unittest.main()
