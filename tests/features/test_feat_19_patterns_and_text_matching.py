import time
import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    run_output,
)


class PatternsAndTextMatchingTests(unittest.TestCase):
    def test_quoted_literals_treat_regex_metacharacters_literally(self):
        source = (
            'A regex lookalike looks like ".*", "+", "(", some digits called the num (number), ")", "[a-z]", and "\\".\n'
            'Let ok be ".*+(42)[a-z]\\".\n'
            'Let bad be "xyz+(42)a\\".\n'
            "Say whether ok matches a regex lookalike.\n"
            "Say whether bad matches a regex lookalike.\n"
            "Let found be the regex lookalike in ok.\n"
            "If found is not nothing:\n"
            "  Say found's num + 8.\n"
            'Say "a+b.c" with each "." replaced by "\\1".\n'
        )
        self.assertEqual(run_output(source), ["yes", "no", "50", "a+b\\1c"])
        assert_clean_lint(self, source)

    def test_character_classes_and_unicode_letters(self):
        source = (
            "A tag looks like a capital letter, a small letter, a digit, a space, a quote mark, and any character.\n"
            'Say whether "Ab3 ""!" matches a tag.\n'
            'Say whether "Éé9 ""x" matches a tag.\n'
            'Say whether "½a3 ""!" matches a tag.\n'
            'Say whether "ab3 ""!" matches a tag.\n'
            "A two line looks like some letters, a line break, and some letters.\n"
            'Let sample be "alpha{new line}beta".\n'
            "Say whether sample matches a two line.\n"
            'Say whether "alpha beta" matches a two line.\n'
        )
        self.assertEqual(
            run_output(source),
            ["yes", "yes", "no", "no", "yes", "no"],
        )

    def test_character_sets_negation_and_unions(self):
        source = (
            'A hex digit looks like one of the characters of "0123456789abcdef".\n'
            "A non digit looks like a character other than a digit.\n"
            "An alnum looks like a letter or a digit.\n"
            "A phrase looks like some letters or spaces.\n"
            'Say whether "f" matches a hex digit.\n'
            'Say whether "g" matches a hex digit.\n'
            'Say whether "!" matches a non digit.\n'
            'Say whether "5" matches a non digit.\n'
            'Say whether "7" matches an alnum.\n'
            'Say whether "q" matches an alnum.\n'
            'Say whether "_" matches an alnum.\n'
            'Say whether "hello world" matches a phrase.\n'
            'Say whether "hello 2" matches a phrase.\n'
        )
        self.assertEqual(
            run_output(source),
            ["yes", "no", "yes", "no", "yes", "yes", "no", "yes", "no"],
        )

    def test_one_of_subpatterns_and_anchors(self):
        source = (
            'A prefix looks like one of "Mr", "Ms" or "Dr" called the title.\n'
            'A full title looks like the start, a prefix, ". ", some letters called the surname, and the end.\n'
            'Let first be the full title in "Dr. Ada".\n'
            "If first is not nothing:\n"
            "  Say first's surname.\n"
            'Say whether "Ms. Lovelace" matches a full title.\n'
            'Say whether "Hello Dr. Ada" contains a full title.\n'
            'Say whether "Mrs. Ada" matches a full title.\n'
            'Let p be the prefix in "Ms".\n'
            "If p is not nothing:\n"
            "  Say p's title.\n"
        )
        self.assertEqual(run_output(source), ["Ada", "yes", "no", "no", "Ms"])

    def test_quantifiers_counts_some_any_number_perhaps_and_any_text(self):
        source = (
            'A serial looks like 1 digit, "-", 2 to 4 digits, "-", at least 2 letters, at most 3 spaces, any number of digits, and perhaps "!".\n'
            'Say whether "7-12-ab   " matches a serial.\n'
            'Say whether "7-1234-xyz99!" matches a serial.\n'
            'Say whether "7-1-ab" matches a serial.\n'
            'Say whether "7-12-a" matches a serial.\n'
            'Say whether "7-12-ab    " matches a serial.\n'
            'A bracketed looks like "[", any text called the body, and "]".\n'
            'For each m in the bracketeds in "x[one]y[two]z":\n'
            "  Say m's body.\n"
        )
        self.assertEqual(
            run_output(source),
            ["yes", "yes", "no", "no", "no", "one", "two"],
        )

    def test_named_captures_numeric_and_optional_inside_perhaps(self):
        source = (
            'A stamp looks like 4 digits called the year (number), "-", 2 digits called the month (number), perhaps ("-" and 2 digits called the day (number)).\n'
        )
        assert_refused(self, source)

        valid_optional = (
            'A code looks like some letters called the head, perhaps "-" called the sep, and some digits called the num (number).\n'
            'Let first match be the code in "AB-42".\n'
            "If first match is not nothing:\n"
            '  Let first sep be first match\'s sep or else "none".\n'
            '  Say "{first match\'s head}|{first sep}|{first match\'s num + 1}".\n'
            'Let second match be the code in "CD7".\n'
            "If second match is not nothing:\n"
            '  Let second sep be second match\'s sep or else "none".\n'
            '  Say "{second match\'s head}|{second sep}|{second match\'s num + 1}".\n'
        )
        self.assertEqual(run_output(valid_optional), ["AB|-|43", "CD|none|8"])
        assert_clean_lint(self, valid_optional)

    def test_optional_capture_requires_nothing_check(self):
        source = (
            'A code looks like some letters, perhaps "-" called the sep, and some digits.\n'
            'Let m be the code in "AB42".\n'
            "If m is not nothing:\n"
            "  Say the length of m's sep.\n"
        )
        assert_refused(self, source)

    def test_predicates_matches_contains_starts_ends_and_negations(self):
        source = (
            "A run looks like 3 digits.\n"
            'If "123" matches a run and "1234" does not match a run:\n'
            '  Say "match-ok".\n'
            'If "x123y" contains a run and "x12y" does not contain a run:\n'
            '  Say "contain-ok".\n'
            'If "123abc" starts with a run and "a123" does not start with a run:\n'
            '  Say "start-ok".\n'
            'If "abc123" ends with a run and "123a" does not end with a run:\n'
            '  Say "end-ok".\n'
        )
        self.assertEqual(
            run_output(source),
            ["match-ok", "contain-ok", "start-ok", "end-ok"],
        )
        assert_clean_lint(self, source)

    def test_find_first_find_all_non_overlapping_and_replace(self):
        source = (
            "A pair looks like 2 letters called the letters.\n"
            'Let first be the pair in "12abcde34".\n'
            "If first is not nothing:\n"
            "  Say first.\n"
            'Let found pairs be the pairs in "12abcde34".\n'
            "Say the number of items in found pairs.\n"
            "For each found in found pairs:\n"
            "  Say found's letters.\n"
            'A tag looks like "[", some letters called the label, and "]".\n'
            'Let line be "Hi [ada] and [alan]".\n'
            "Say line with each tag replaced by (the tag's label in upper case).\n"
            'Say "a-b-c" with each "-" replaced by "::".\n'
        )
        self.assertEqual(
            run_output(source),
            ["ab", "2", "ab", "cd", "Hi ADA and ALAN", "a::b::c"],
        )

    def test_pattern_as_type_in_property_var_role_and_workout(self):
        source = (
            'An order code looks like "#" and 6 digits called the figures (number).\n'
            "A parcel has a code (order code).\n"
            'There is a parcel called Box whose code is "#123456".\n'
            "To work out the next code value (number) for a tag (order code):\n"
            "  The answer is the tag's figures + 1.\n"
            "To announce a tag (order code):\n"
            '  Say "{the tag} -> {the next code value for the tag}".\n'
            'Let local code (order code) be "#000010".\n'
            "Announce Box's code.\n"
            "Announce local code.\n"
        )
        self.assertEqual(
            run_output(source),
            ["#123456 -> 123,457", "#000010 -> 11"],
        )
        assert_clean_lint(self, source)

    def test_compile_time_literal_check_against_pattern_type(self):
        assert_refused(
            self,
            (
                'An order code looks like "#" and 6 digits.\n'
                'Let bad (order code) be "#12".\n'
            ),
        )
        assert_refused(
            self,
            (
                'An order code looks like "#" and 6 digits.\n'
                "A parcel has a code (order code).\n"
                'There is a parcel called Box whose code is "NOPE".\n'
            ),
        )

    def test_runtime_as_pattern_and_match_comparisons(self):
        source = (
            'An order code looks like "#" and 4 digits called the num (number).\n'
            'Let raw ok be "#0042".\n'
            'Let raw bad be "#42".\n'
            "Let parsed ok be raw ok as an order code.\n"
            "Let parsed bad be raw bad as an order code.\n"
            "Say parsed bad.\n"
            "If parsed ok is not nothing:\n"
            '  Let literal match (order code) be "#0042".\n'
            '  If parsed ok is "#0042" and parsed ok is literal match:\n'
            '    Say "eq:{parsed ok\'s num}".\n'
            '  If parsed ok is not "#0043":\n'
            '    Say "neq".\n'
        )
        self.assertEqual(run_output(source), ["nothing", "eq:42", "neq"])
        assert_clean_lint(self, source)

    def test_pattern_in_depending_on_and_choose_the_answer(self):
        source = (
            'An order code looks like "#" and 4 digits.\n'
            'A word tag looks like some letters.\n'
            "To work out the kind label (text) of a raw (text):\n"
            "  Choose the answer by the raw:\n"
            '    For an order code, use "order".\n'
            '    For a word tag, use "word".\n'
            '    Otherwise, use "other".\n'
            'Let first label be the kind label of "#1234".\n'
            'Let second label be the kind label of "hello".\n'
            'Let third label be the kind label of "12!".\n'
            'Say "{first label}|{second label}|{third label}".\n'
        )
        self.assertEqual(run_output(source), ["order|word|other"])

    def test_refused_zero_counts(self):
        assert_refused(self, "A bad looks like 0 digits.\n")
        assert_refused(self, "A bad looks like at most 0 digits.\n")
        source = (
            "A small run looks like 0 to 3 digits.\n"
            'Say whether "" matches a small run.\n'
            'Say whether "123" matches a small run.\n'
            'Say whether "1234" matches a small run.\n'
        )
        self.assertEqual(run_output(source), ["yes", "yes", "no"])

    def test_refused_oversized_or_explosive_pattern(self):
        assert_refused(self, "A huge looks like 10001 digits.\n")
        assert_refused(self, "A wide looks like 20000 letters.\n")
        assert_refused(
            self,
            (
                "A ten looks like at most 10 letters.\n"
                "A hundred looks like a ten, a ten, a ten, a ten, a ten, a ten, a ten, a ten, a ten, and a ten.\n"
                "A thousand looks like a hundred, a hundred, a hundred, a hundred, a hundred, a hundred, a hundred, a hundred, a hundred, and a hundred.\n"
                "A giant looks like a thousand, a thousand, a thousand, a thousand, a thousand.\n"
            ),
        )

    def test_refused_number_capture_on_non_digits(self):
        assert_refused(self, "A bad looks like some letters called the count (number).\n")
        assert_refused(self, 'A bad looks like "123" called the count (number).\n')
        assert_refused(self, "A bad looks like a letter or a digit called the count (number).\n")

    def test_refused_part_named_after_kind(self):
        source = (
            "A knight has a rank (number).\n"
            "A line looks like some letters called the knight.\n"
        )
        assert_refused(self, source)

    def test_refused_undefined_subpattern_and_self_recursion(self):
        assert_refused(self, 'A wrapper looks like a ghost piece and "!".\n')
        assert_refused(self, 'A loop looks like "a" and a loop.\n')

    def test_refused_duplicate_capture_names_and_empty_literal(self):
        assert_refused(
            self,
            'A dup looks like some letters called the part, ":", and some letters called the part.\n',
        )
        assert_refused(self, 'An empty looks like "".\n')

    def test_refused_unwrapped_text_assigned_to_pattern_type(self):
        source = (
            'An order code looks like "#" and 4 digits.\n'
            'Let raw be "#1234".\n'
            "Let typed (order code) be raw.\n"
        )
        assert_refused(self, source)

    def test_adversarial_long_input_runs_in_linear_time_without_backtracking(self):
        source = (
            'A trap looks like some letters, some letters, some letters, some letters, and "!".\n'
            f'Let huge be "{"a" * 15000}".\n'
            "Say whether huge contains a trap.\n"
            "Say whether huge matches a trap.\n"
        )
        started = time.perf_counter()
        out = run_output(source)
        elapsed = time.perf_counter() - started
        self.assertEqual(out, ["no", "no"])
        self.assertLess(elapsed, 4.0)


if __name__ == "__main__":
    unittest.main()
