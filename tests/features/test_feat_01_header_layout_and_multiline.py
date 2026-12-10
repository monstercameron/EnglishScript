import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, lint
from tests.features._helpers import (
    assert_clean_lint,
    assert_no_banned_words,
    assert_refused,
    run_output,
)


class TestHeaderLayoutAndMultiline(unittest.TestCase):
    def test_version_header_1_0_and_0_1_accepted(self):
        src_10 = 'EnglishScript 1.0.\nSay "v1".\n'
        self.assertEqual(run_output(src_10), ["v1"])
        assert_clean_lint(self, src_10)

        src_01 = 'EnglishScript 0.1.\nSay "v01".\n'
        self.assertEqual(run_output(src_01), ["v01"])
        assert_clean_lint(self, src_01)

        src_case = 'englishscript 1.0.\nSay "lower".\n'
        self.assertEqual(run_output(src_case), ["lower"])
        assert_clean_lint(self, src_case, allow_warnings=True)

    def test_version_header_before_chapter_shares(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "helpers.english").write_text(
                "EnglishScript 1.0.\n"
                "This chapter shares only doubled.\n"
                "To work out the doubled (number) of a n (number):\n"
                "  The answer is the n * 2.\n",
                encoding="utf-8",
            )
            Path(tmp, "legacy.english").write_text(
                "EnglishScript 0.1.\n"
                "This chapter shares only tripled.\n"
                "To work out the tripled (number) of a n (number):\n"
                "  The answer is the n * 3.\n",
                encoding="utf-8",
            )
            main_src = (
                "EnglishScript 1.0.\n"
                "Use the helpers chapter.\n"
                "Use the legacy chapter.\n"
                'Say "{the doubled of 4}, {the tripled of 4}".\n'
            )
            self.assertEqual(run_output(main_src, folder=tmp), ["8, 12"])
            assert_clean_lint(self, main_src, folder=tmp)

    def test_version_header_refuses_unsupported_versions(self):
        for bad in ("9.9", "2.0", "0.2", "0.0", "10.0"):
            with self.subTest(version=bad):
                assert_refused(self, f'EnglishScript {bad}.\nSay "no".\n')

    def test_version_header_refuses_leading_zeros(self):
        for bad in ("01.0", "1.00", "00.1", "0.01"):
            with self.subTest(version=bad):
                assert_refused(self, f'EnglishScript {bad}.\nSay "no".\n')

    def test_version_header_refused_after_statement_or_duplicate(self):
        for label, src in [
            ("after_statement", 'Say "first".\nEnglishScript 1.0.\nSay "second".\n'),
            ("duplicate_header", 'EnglishScript 1.0.\nEnglishScript 1.0.\nSay "hi".\n'),
            ("after_kind", "A dragon has an age (number).\nEnglishScript 1.0.\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_version_header_refused_after_chapter_shares(self):
        src = (
            "This chapter shares only helper.\n"
            "EnglishScript 1.0.\n"
            "To work out the helper (number):\n"
            "  The answer is 1.\n"
        )
        assert_refused(self, src)

    def test_version_header_malformed_and_missing_period(self):
        for label, src in [
            ("missing_period", 'EnglishScript 1.0\nSay "hi".\n'),
            ("missing_minor", 'EnglishScript 1.\nSay "hi".\n'),
            ("three_parts", 'EnglishScript 1.0.0.\nSay "hi".\n'),
            ("extra_words", 'EnglishScript 1.0 beta.\nSay "hi".\n'),
            ("indented_header", '  EnglishScript 1.0.\nSay "hi".\n'),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_comments_and_blank_lines(self):
        src = (
            "# Leading comment\n"
            "\n"
            "   \n"
            'Say "hash # inside quote stays". # trailing comment\n'
            "If 2 is 2:\n"
            "  # indented comment\n"
            "\n"
            '  Say "after comment".\n'
            "# trailing comment at EOF"
        )
        self.assertEqual(
            run_output(src),
            ["hash # inside quote stays", "after comment"],
        )
        assert_clean_lint(self, src)

        only_comments = "# nothing here\n\n# still nothing\n"
        self.assertEqual(run_output(only_comments), [])
        assert_clean_lint(self, only_comments)

    def test_case_insensitivity_of_identifiers_vs_case_sensitivity_of_text(self):
        src = (
            "A Dragon has an Age (number).\n"
            "A DRAGON is Ancient when ITS age is at least 100.\n"
            "There is a dragon called Smaug whose AGE is 500.\n"
            "LET The Counter be 1.\n"
            "ADD 2 to the COUNTER.\n"
            "IF smaug is ANCIENT:\n"
            '  SAY "{smaug}: {SMAUG\'s age} / {THE counter}".\n'
            'If "Hello" is "hello":\n'
            '  Say "wrong".\n'
            'Otherwise:\n'
            '  Say "case matters in text".\n'
            "The codes are rank, in that order:\n"
            '  "Alpha" has 1.\n'
            '  "alpha" has 2.\n'
            'Let upper_row be the codes for "Alpha".\n'
            'Let lower_row be the codes for "alpha".\n'
            'Let miss_row be the codes for "ALPHA".\n'
            'Say "{upper_row\'s rank or else 0},{lower_row\'s rank or else 0},{miss_row\'s rank or else 0}".\n'
        )
        self.assertEqual(
            run_output(src),
            ["Smaug: 500 / 3", "case matters in text", "1,2,0"],
        )

    def test_unicode_names_and_non_ascii_digits_refused_as_numbers(self):
        src = (
            "A dragon has an age (number).\n"
            "There is a dragon called Fáfnir whose age is 99.\n"
            "Let Größe be 42.\n"
            'Say "{fáfnir} {größe}".\n'
        )
        self.assertEqual(run_output(src), ["Fáfnir 42"])
        assert_clean_lint(self, src)

        assert_refused(self, "Say \u0661\u0662.\n")
        assert_refused(self, "Say \uff11\uff12.\n")

    def test_curly_quotes_and_curly_apostrophe_rules(self):
        src = (
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "Say \u201cHello, curly world.\u201d\n"
            "Say \u201cOak\u2019s lab has Smaug\u2019s age: {Smaug\u2019s age}.\u201d\n"
            "Say Smaug\u2019s age.\n"
            "Let label be \u201cDon\u2019t fold\u201d.\n"
            "If label is \"Don\u2019t fold\" and label is not \"Don't fold\":\n"
            '  Say "preserved curly apostrophe".\n'
        )
        self.assertEqual(
            run_output(src),
            [
                "Hello, curly world.",
                "Oak\u2019s lab has Smaug\u2019s age: 771.",
                "771",
                "preserved curly apostrophe",
            ],
        )
        assert_clean_lint(self, src)

    def test_period_and_closing_quote_ending_rules(self):
        src = (
            'Say "No period needed"\n'
            'Say "Period allowed too".\n'
            'Let note be "Also ends with quote"\n'
            "Say note.\n"
        )
        self.assertEqual(
            run_output(src),
            ["No period needed", "Period allowed too", "Also ends with quote"],
        )
        assert_clean_lint(self, src)

        assert_refused(self, "Let x be 5\nSay x.\n")
        assert_refused(self, 'Say "hi" + "there"\n')
        assert_refused(self, "Say 42\n")

    def test_multiline_continuations_across_forms(self):
        src = (
            "A merchant ship has a hull (number)\n"
            "  and a crew (number)\n"
            "  and a home port (text).\n"
            "\n"
            "There is a merchant ship called Argo\n"
            "  whose hull is 100,\n"
            "  whose crew is 24,\n"
            '  and whose home port is "Iolcos".\n'
            "\n"
            "Let total score be\n"
            "  Argo's hull\n"
            "    + Argo's crew\n"
            "    + 6.\n"
            "\n"
            "If Argo's hull is at least 50\n"
            "  and Argo's crew is more than 10:\n"
            '  Say "{Argo} from {Argo\'s home port}: {total score}".\n'
        )
        self.assertEqual(run_output(src), ["Argo from Iolcos: 130"])
        assert_clean_lint(self, src)

    def test_multiline_continuation_ended_by_blank_line(self):
        src = (
            "Let x be 1 +\n"
            "\n"
            "  2.\n"
            "Say x.\n"
        )
        assert_refused(self, src)

        src_kind = (
            "A dragon has an age (number)\n"
            "\n"
            "  and a name tag (text).\n"
        )
        assert_refused(self, src_kind)

    def test_multiline_continuation_with_comments(self):
        src = (
            "Let total be 10 # start\n"
            "  + 20 # middle\n"
            "  + 30.\n"
            "Say total.\n"
        )
        self.assertEqual(run_output(src), ["60"])
        assert_clean_lint(self, src)

    def test_multiline_error_reports_physical_line_and_column(self):
        src = (
            "Let alpha be 10.\n"
            "Let total be alpha\n"
            "  + 5\n"
            "  + missing_var.\n"
        )
        err = assert_refused(self, src)
        phys_num, phys_text, phys_col, _ = err.line.physical_at(err.col, err.width)
        self.assertEqual(phys_num, 4)
        self.assertEqual(phys_col, 4)
        self.assertIn("missing_var", phys_text)
        self.assertIn("line 4", err.render())
        problems = lint(src)
        errs = [p for p in problems if p.kind == "error"]
        self.assertTrue(errs)
        self.assertEqual(errs[0].line, 4)

    def test_multiline_same_indent_does_not_continue(self):
        src = (
            "Let x be 10\n"
            "+ 5.\n"
        )
        assert_refused(self, src)

    def test_tabs_refused_in_indentation(self):
        for label, src in [
            ("leading_tab", '\tSay "hi".\n'),
            ("tab_in_block", 'If 1 is 1:\n\tSay "hi".\n'),
            ("space_then_tab", 'If 1 is 1:\n  \tSay "hi".\n'),
            ("tab_in_continuation", "Let x be 1\n\t+ 2.\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src, "tab")

    def test_empty_blocks_refused(self):
        for label, src in [
            ("if_eof", "If 1 is 1:\n"),
            ("if_followed_by_dedent", 'If 1 is 1:\nSay "outside".\n'),
            ("if_only_comment", "If 1 is 1:\n  # just a comment\nSay 1.\n"),
            ("verb_empty", "To do nothing:\n"),
            ("verb_followed_by_top", 'To do nothing:\nSay "hi".\n'),
            ("repeat_empty", 'Repeat 2 times:\nSay "done".\n'),
            ("otherwise_empty", 'If 1 is 2:\n  Say "a".\nOtherwise:\nSay "b".\n'),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_over_indentation_without_colon_and_mismatched_dedent(self):
        assert_refused(self, 'Say "one".\n  Say "two".\n', "block")
        assert_refused(self, 'Say "one"\n  Say "two"\n', "block")
        assert_refused(self, '  Say "indented start".\n')

        bad_dedent = (
            "If 1 is 1:\n"
            "    Say \"a\".\n"
            "  Say \"b\".\n"
        )
        assert_refused(self, bad_dedent)

        bad_nested_dedent = (
            "If 1 is 1:\n"
            "  If 2 is 2:\n"
            "      Say \"deep\".\n"
            "    Say \"wrong level\".\n"
        )
        assert_refused(self, bad_nested_dedent)

    def test_nul_byte_outside_quotes_and_crlf_handling(self):
        assert_refused(self, 'Say "hello".\x00\n')
        assert_refused(self, "\x00")

        crlf = 'EnglishScript 1.0.\r\nIf 1 is 1:\r\n  Say "crlf works".\r\n'
        self.assertEqual(run_output(crlf), ["crlf works"])
        assert_clean_lint(self, crlf)

    def test_nul_byte_inside_quotes_refused(self):
        assert_refused(self, 'Say "hel\x00lo".\n')

    def test_unclosed_quotes_fillins_and_single_quotes_refused(self):
        for label, src in [
            ("unclosed_double_quote", 'Say "never closed\n'),
            ("unclosed_curly_quote", "Say \u201cnever closed\n"),
            ("unclosed_fillin", 'Say "value {1 + 2".\n'),
            ("stray_close_brace", 'Say "bad } brace".\n'),
            ("empty_fillin", 'Say "empty {}".\n'),
            ("single_quoted_text", "Say 'hello'.\n"),
            ("quote_inside_fillin", 'Say "{"hi"}".\n'),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_deeply_nested_and_mismatched_parentheses(self):
        depth = 40
        expr = "(" * depth + "7" + ")" * depth
        self.assertEqual(run_output(f"Say {expr}.\n"), ["7"])

        for label, src in [
            ("unclosed_paren", "Say (1 + 2.\n"),
            ("stray_close_paren", "Say 1 + 2).\n"),
            ("empty_parens", "Say ().\n"),
            ("swapped_parens", "Say )(.\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)

    def test_extreme_parentheses_does_not_crash_with_recursion_error(self):
        extreme = "(" * 400 + "1" + ")" * 400
        try:
            out = run_output(f"Say {extreme}.\n")
            self.assertEqual(out, ["1"])
        except Exception as exc:
            from englishscript import EnglishError
            self.assertIsInstance(
                exc,
                EnglishError,
                f"Crashed instead of EnglishError: {type(exc).__name__}: {exc}",
            )
            assert_no_banned_words(self, exc.message, "extreme parens")

    def test_cut_short_sentences_and_lone_punctuation(self):
        for label, src in [
            ("lone_period", ".\n"),
            ("lone_colon", ":\n"),
            ("bare_let", "Let.\n"),
            ("let_no_value", "Let x be.\n"),
            ("set_no_value", "Let x be 1.\nSet x to.\n"),
            ("bare_if", "If:\n  Say 1.\n"),
            ("bare_say", "Say.\n"),
            ("bare_there_is", "There is a.\n"),
            ("bare_for_each", "For each:\n  Say 1.\n"),
            ("stray_otherwise", 'Otherwise:\n  Say "orphan".\n'),
            ("double_period", "Say 1..\n"),
        ]:
            with self.subTest(label=label):
                assert_refused(self, src)


if __name__ == "__main__":
    unittest.main()
