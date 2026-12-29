import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TextInterpolationSlicingAndLinesTests(unittest.TestCase):
    def test_quoted_text_eager_interpolation_and_curly_quotes(self):
        src = """
Let count be 1.
Let snapshot be "count={count}".
Set count to 99.
Say "{snapshot}|now={count}".
Say “Curly quotes keep Oak’s apostrophe: {count + 1}.”
"""
        self.assertEqual(
            run_output(src),
            ["count=1|now=99", "Curly quotes keep Oak’s apostrophe: 100."],
        )

    def test_escapes_quotes_braces_and_new_line(self):
        src = '''
Say "The ""Lonely"" Mountain".
Say "Empty quote: """"".
Say "{{literal}} and {1 + 2}".
Say "{{{{double}}}}".
Let multi be "line one{new line}line two{new line}line three".
Let parts be the lines of multi.
Let p1 be item 1 of parts or else "".
Let p3 be item 3 of parts or else "".
Say "{the number of items in parts}|{p1}|{p3}".
'''
        self.assertEqual(
            run_output(src),
            [
                'The "Lonely" Mountain',
                'Empty quote: ""',
                "{literal} and 3",
                "{{double}}",
                "3|line one|line three",
            ],
        )

    def test_fill_in_refusals(self):
        for bad in (
            'Say "a {"b"} c".\n',
            'Say "empty {}".\n',
            'Say "unclosed {1 + 2".\n',
            'Say "stray } brace".\n',
            'Say "unterminated\n',
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_these_lines_all_valid_positions(self):
        src = """
Let hero be "Ada".
Let intro be these lines:
  "Hello {hero}."
  ""
  "Welcome back.".
Set intro to these lines:
  "Updated for {hero}"
  "Line 2".

To work out the banner (text) for a label (text):
  The answer is these lines:
    "=== {the label} ==="
    "Ready".

To work out the template (text) for a code (number):
  Choose the answer by the code:
    For 1, use these lines:
      "First line"
      "Second line".
    Otherwise, use "fallback".

Let intro lines be the lines of intro.
Let banner lines be the lines of (the banner for hero).
Let tpl lines be the lines of (the template for 1).
Let i1 be item 1 of intro lines or else "".
Let i2 be item 2 of intro lines or else "".
Let b1 be item 1 of banner lines or else "".
Let t2 be item 2 of tpl lines or else "".
Say "{the number of items in intro lines}|{i1}|{i2}".
Say "{the number of items in banner lines}|{b1}".
Say "{the number of items in tpl lines}|{t2}".
"""
        self.assertEqual(
            run_output(src),
            [
                "2|Updated for Ada|Line 2",
                "2|=== Ada ===",
                "2|Second line",
            ],
        )

    def test_these_lines_refusals(self):
        assert_refused(self, 'Say these lines:\n  "Nope."\n')
        assert_refused(self, "Let x be these lines:\n  42.\n")
        assert_refused(self, "Let x be these lines:\nSay 1.\n")

    def test_length_upper_lower_and_precedence(self):
        src = """
Let s be "The ""Lonely"" Mountain".
Say the length of s.
Say the length of "".
Say s in upper case.
Say s in lower case.
Say "café" in upper case.
Say "ÜBER" in lower case.
Say the length of (s in upper case).
"""
        self.assertEqual(
            run_output(src),
            [
                "21",
                "0",
                'THE "LONELY" MOUNTAIN',
                'the "lonely" mountain',
                "CAFÉ",
                "über",
                "21",
            ],
        )

        assert_refused(self, 'Let t be "hi".\nSay the length of t in upper case.\n')
        assert_refused(self, 'Let t be "hi".\nSay the length of t in lower case.\n')

    def test_first_and_last_letters_and_bad_counts(self):
        src = """
Say the first 3 letters of "Dragon".
Say the last 3 letters of "Dragon".
Say the first 0 letters of "Dragon".
Say the last 0 letters of "Dragon".
Say the first 50 letters of "Dragon".
Say the last 50 letters of "Dragon".
Say the first 2 letters of "".
Try:
  Say the first -1 letters of "Dragon".
If that fails because of a bad count:
  Say "neg-first".
Try:
  Say the last 1.5 letters of "Dragon".
If that fails because of a bad count:
  Say "frac-last".
"""
        self.assertEqual(
            run_output(src),
            ["Dra", "gon", "", "", "Dragon", "Dragon", "", "neg-first", "frac-last"],
        )

    def test_letter_n_and_letters_range_slicing(self):
        src = """
Let w be "English".
Say letter 1 of w or else "none".
Say letter 7 of w or else "none".
Say letter 0 of w or else "none".
Say letter (-1) of w or else "none".
Say letter 8 of w or else "none".
Say letter 2.5 of w or else "none".
Say letter 1 of "" or else "none".
Say the first 3 letters of w.
Say letters 4 to 7 of w.
Say letters 5 to 2 of w.
Say letter 1 of w or else "".
Say the first 50 letters of w.
Say letters 10 to 20 of w.
"""
        self.assertEqual(
            run_output(src),
            [
                "E",
                "h",
                "none",
                "none",
                "none",
                "none",
                "none",
                "Eng",
                "lish",
                "",
                "E",
                "English",
                "",
            ],
        )

        assert_refused(self, 'Say (letter 1 of "abc") in upper case.\n')

        bad_slice_neg = """
Try:
  Say letters -1 to 2 of "abc".
If that fails because of a bad count:
  Say "neg-slice".
"""
        self.assertEqual(run_output(bad_slice_neg), ["neg-slice"])

        bad_slice_frac = """
Try:
  Say letters 1.5 to 3 of "abc".
If that fails because of a bad count:
  Say "frac-slice".
"""
        self.assertEqual(run_output(bad_slice_frac), ["frac-slice"])

        bad_slice_zero = """
Try:
  Say letters 0 to 2 of "abc".
If that fails because of a bad count:
  Say "zero-slice".
"""
        self.assertEqual(run_output(bad_slice_zero), ["zero-slice"])

    def test_letter_unary_minus_before_or_else(self):
        src = 'Let w be "English".\nSay letter -1 of w or else "none".\n'
        self.assertEqual(run_output(src), ["none"])

    def test_words_lines_letters_split_and_trimmed(self):
        src = """
Let ws be the words of "  fire   and{new line}smoke  ".
Let ws joined be ws joined with "-".
Say "{the number of items in ws}|{ws joined}".
Let empty ws be the words of "   {new line}  ".
Say the number of items in empty ws.
Let ls be the lines of "a{new line}b{new line}".
Let ls joined be ls joined with "|".
Say "{the number of items in ls}|{ls joined}".
Let empty ls be the lines of "".
Say the number of items in empty ls.
Let chs be the letters of "Ice".
Say chs joined with ":".
Let parts be "a,,b,c" split by ",".
Let parts joined be parts joined with "|".
Say "{the number of items in parts}|{parts joined}".
Let unmatched be "abc" split by "::".
Let nm joined be unmatched joined with "|".
Say "{the number of items in unmatched}|{nm joined}".
Let clean be "  {new line} hello  world {new line}  " trimmed.
Say "[{clean}]".
"""
        self.assertEqual(
            run_output(src),
            [
                "3|fire-and-smoke",
                "0",
                "2|a|b",
                "0",
                "I:c:e",
                "4|a||b|c",
                "1|abc",
                "[hello  world]",
            ],
        )

    def test_position_of_in_text(self):
        src = """
Let s be "banana bread".
Say the position of "na" in s or else 0.
Say the position of "bread" in s or else 0.
Say the position of "BREAD" in s or else 0.
Say the position of "xyz" in s or else 0.
Say the position of "" in s or else 0.
"""
        self.assertEqual(run_output(src), ["3", "8", "0", "0", "1"])

        assert_refused(self, 'Say (the position of "a" in "cat") + 1.\n')

    def test_character_code_and_character_for(self):
        src = """
Say the character code of "A".
Say the character code of "é".
Say the character for 65.
Say the character for 233.
Say the character for (the character code of "Z").
Try:
  Say the character code of "".
If that fails:
  Say "empty-code".
Try:
  Say the character code of "ab".
If that fails:
  Say "multi-code".
Try:
  Say the character for -1.
If that fails because of a bad number:
  Say "neg-char".
Try:
  Say the character for 2,000,000.
If that fails because of a bad number:
  Say "huge-char".
Try:
  Say the character for 65.5.
If that fails because of a bad number:
  Say "frac-char".
Try:
  Say the character for 55,296.
If that fails because of a bad number:
  Say "surrogate-char".
Try:
  Let xs be "abc" split by "".
  Say the number of items in xs.
If that fails:
  Say "empty-sep".
"""
        self.assertEqual(
            run_output(src),
            [
                "65",
                "233",
                "A",
                "é",
                "Z",
                "empty-code",
                "multi-code",
                "neg-char",
                "huge-char",
                "frac-char",
                "surrogate-char",
                "empty-sep",
            ],
        )

    def test_single_character_predicates_and_negations(self):
        src = """
Let tab be the character for 9.
Let nl be "{new line}".
If "7" is a digit and "a" is not a digit and "12" is not a digit and "" is not a digit:
  Say "digit-ok".
If "٥" is not a digit:
  Say "arabic-digit-rejected".
If "A" is a letter and "é" is a letter and "7" is not a letter and "ab" is not a letter:
  Say "letter-ok".
If "A" is a capital letter and "É" is a capital letter and "a" is not a capital letter:
  Say "cap-ok".
If "z" is a small letter and "é" is a small letter and "Z" is not a small letter:
  Say "small-ok".
If " " is a space and tab is not a space and nl is not a space:
  Say "space-ok".
If nl is a line break and " " is not a line break:
  Say "nl-ok".
If " " is whitespace and tab is whitespace and nl is whitespace and "a" is not whitespace:
  Say "ws-ok".
"""
        self.assertEqual(
            run_output(src),
            [
                "digit-ok",
                "arabic-digit-rejected",
                "letter-ok",
                "cap-ok",
                "small-ok",
                "space-ok",
                "nl-ok",
                "ws-ok",
            ],
        )

    def test_conversions_valid_cases(self):
        src = """
A mood is one of calm or eager.
A hero has a title (text).
There is a hero called Robin whose title is "Archer".

Say "42" as a number or else 0.
Say "-5" as a number or else 0.
Say "007" as a number or else 0.
Say "1,000.25" as a number or else 0.
Say "  -1,234.5  " as a number or else 0.
Say "$5.50" as money or else $0.
Say "5" as money or else $0.
Say "-$3.25" as money or else $0.
Say "12.50 EUR" as EUR or else 0 EUR.
Say "10%" as a percent or else 0%.
Say "-2.5%" as a percent or else 0%.
Say "yes" as yes or no or else no.
Say "NO" as yes or no or else yes.
Say "y" as yes or no or else no.
Say "N" as yes or no or else yes.
Say "EAGER" as a mood or else calm.
Say 1234 as text.
Say $5.50 as text.
Say 10% as text.
Say yes as text.
Say Robin as text.
Say eager as text.
"""
        self.assertEqual(
            run_output(src),
            [
                "42",
                "-5",
                "7",
                "1,000.25",
                "-1,234.5",
                "$5.50",
                "$5",
                "-$3.25",
                "€12.50",
                "10%",
                "-2.5%",
                "yes",
                "no",
                "yes",
                "no",
                "eager",
                "1,234",
                "$5.50",
                "10%",
                "yes",
                "Robin",
                "eager",
            ],
        )

    def test_strict_as_a_number_rejections(self):
        src = """
Let samples be a list of "+5", "5.", ".5", "1e3", "$5", "5%", "0,123", "1,00", "1,2345", "٥", "", "   ", "NaN", "1_000".
Let failures be 0.
For each sample in samples:
  Let parsed be sample as a number.
  If parsed is nothing and sample cannot be read as a number:
    Add 1 to failures.
Say failures.
"""
        self.assertEqual(run_output(src), ["14"])

    def test_can_be_read_as_and_cannot_be_read_as(self):
        src = """
A level is one of low or high.
An order code looks like "#" and 3 digits.
If "42" can be read as a number and "abc" cannot be read as a number:
  Say "num-check".
If "$10" can be read as money and "ten" cannot be read as money:
  Say "money-check".
If "25%" can be read as a percent and "25" cannot be read as a percent:
  Say "pct-check".
If "y" can be read as yes or no and "maybe" cannot be read as yes or no:
  Say "yn-check".
If "HIGH" can be read as a level and "mid" cannot be read as a level:
  Say "choice-check".
If "#123" can be read as an order code and "#12" cannot be read as an order code:
  Say "pat-check".
If "2026-03-01" can be read as a date and "2026-02-30" cannot be read as a date:
  Say "date-check".
"""
        self.assertEqual(
            run_output(src),
            [
                "num-check",
                "money-check",
                "pct-check",
                "yn-check",
                "choice-check",
                "pat-check",
                "date-check",
            ],
        )

    def test_conversion_and_text_refusals(self):
        for bad in (
            'Say "12" as a number + 1.\n',
            "Let xs be a list of 1 and 2.\nSay xs as text.\n",
            'Say the words of "fire and smoke".\n',
            "Say 5 as a percent.\n",
            "Say 10% as a number.\n",
            'Say "12" as a number or else 0 + 1.\n',
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_unicode_and_emoji_handling(self):
        src = """
Let s be "café😀日本".
Say the length of s.
Say the first 4 letters of s.
Say the last 3 letters of s.
Say letter 5 of s or else "none".
Say letters 4 to 6 of s.
Say the position of "😀" in s or else 0.
Say the character code of "😀".
Say the character for 128512.
Let ls be the letters of s.
Let ls joined be ls joined with "|".
Say "{the number of items in ls}|{ls joined}".
"""
        self.assertEqual(
            run_output(src),
            [
                "7",
                "café",
                "😀日本",
                "😀",
                "é😀日",
                "5",
                "128,512",
                "😀",
                "7|c|a|f|é|😀|日|本",
            ],
        )

    def test_text_comparisons_and_clean_lint(self):
        src = """
Let word be "DragonScale".
If word contains "Scale" and word does not contain "scale":
  Say "contains-case".
If word starts with "Drag" and word does not start with "drag":
  Say "starts-case".
If word ends with "Scale" and word does not end with "scale":
  Say "ends-case".
If "apple" comes before "Banana" and "zebra" comes after "Mango":
  Say "order-fold".
"""
        assert_clean_lint(self, src)
        self.assertEqual(
            run_output(src),
            ["contains-case", "starts-case", "ends-case", "order-fold"],
        )


if __name__ == "__main__":
    unittest.main()
