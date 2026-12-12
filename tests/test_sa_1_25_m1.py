import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._math_notation import style_findings
from englishscript.lexer import Line, tokenize


class MathNotationTests(unittest.TestCase):
    def tokens(self, text, *, math_symbols=True):
        line = Line(1, text, 0)
        return tokenize(text, line, 0, len(text), math_symbols=math_symbols)

    def test_comparison_and_logic_symbols_become_english_tokens_at_original_span(self):
        tokens = self.tokens("If 1 ≤ 2 ∧ 3 ≠ 4:")
        signs = [token for token in tokens if token.text in {"is", "at", "most", "and", "not"}]
        self.assertEqual([(token.text, token.col, token.end) for token in signs], [
            ("is", 5, 6), ("at", 5, 6), ("most", 5, 6),
            ("and", 9, 10), ("is", 13, 14), ("not", 13, 14),
        ])

    def test_ascii_not_equal_is_normalized_and_equality_operator_refused(self):
        tokens = self.tokens("If 1 != 2:")
        self.assertEqual([token.text for token in tokens[2:4]], ["is", "not"])
        with self.assertRaisesRegex(EnglishError, 'doesn\'t use "!="'):
            self.tokens("If 1 != 2:", math_symbols=False)
        with self.assertRaisesRegex(EnglishError, 'doesn\'t use "=="'):
            compile_source("If 1 == 2:\n  Say 1.\n")

    def test_strings_and_decimal_points_are_opaque(self):
        tokens = self.tokens('Let value be 3.14. Say "≤ ∧ 3.14".')
        self.assertEqual([token.text for token in tokens if token.kind == "NUMBER"], ["3.14"])
        quoted = next(token for token in tokens if token.kind == "STRING")
        self.assertEqual(quoted.value, "≤ ∧ 3.14")
        self.assertFalse(any(token.kind == "MATH" for token in tokens))

    def test_style_findings_are_token_and_quote_aware(self):
        tokens = self.tokens('If 1 ≤ 2: Say "∧".')
        findings = style_findings(tokens, "english-only")
        self.assertEqual([(item.spelling, item.replacement) for item in findings], [("≤", "is at most")])
        self.assertEqual(style_findings(tokens, "mixed"), [])
        with self.assertRaises(ValueError):
            style_findings(tokens, "fancy")

    def test_supported_comparison_symbol_compiles_and_runs(self):
        out = []
        program = compile_source('''EnglishScript 1.25.
If 1 ≤ 2 ∧ 3 ≠ 4:
  Say "ok".
''')
        program.run(out.append)
        self.assertEqual(out, ["ok"])

    def test_ascii_not_equal_has_same_runtime_meaning(self):
        out = []
        compile_source('''EnglishScript 1.25.
If 1 != 2:
  Say "different".
''').run(out.append)
        self.assertEqual(out, ["different"])

    def test_math_membership_quantifier_matches_plain_english(self):
        source = '''EnglishScript 1.25.
Let scores be a list of 10, 20 and 30.
If 20 ∈ scores ∧ ∀ x ∈ scores, x is at least 10:
  Say "all good".
If 40 ∉ scores:
  Say "missing".
If ∃ x ∈ scores, x is 20:
  Say "found one".
If exists x in scores, x is 30:
  Say "ascii exists".
If forall x in scores, x is at least 10:
  Say "ascii quantifier".
'''
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["all good", "missing", "found one", "ascii exists", "ascii quantifier"])

    def test_magnitude_member_dot_and_numeric_prefix_multiplication(self):
        source = '''EnglishScript 1.25.
A customer has a label (text).
There is a customer called Ada whose label is "Ada".
Let x be 4.
Let scores be a list of 3, 8 and 5.
Say Ada.label.
Say |(-3)|.
Say |scores|.
Say 3x.
Say 2(1 + x).
'''
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["Ada", "3", "3", "12", "10"])

    def test_implication_and_equivalence_symbols(self):
        source = '''EnglishScript 1.25.
If 1 is 1 ⇒ 2 is 2:
  Say "implied".
If 1 is 1 ⇔ 1 is 1:
  Say "equivalent".
'''
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["implied", "equivalent"])

    def test_subset_symbol_uses_set_membership_semantics(self):
        source = '''EnglishScript 1.25.
Let small be a set of 1 and 2.
Let large be a set of 1, 2 and 3.
If small ⊆ large:
  Say "subset".
'''
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["subset"])

    def test_ascii_not_in_and_unsupported_double_pipe_diagnostics(self):
        source = '''EnglishScript 1.25.
Let scores be a list of 1 and 2.
If 3 not in scores:
  Say "missing".
'''
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["missing"])
        with self.assertRaisesRegex(EnglishError, r'doesn\'t use "\|\|"'):
            compile_source('''EnglishScript 1.25.
If 1 is 1 || 2 is 2:
  Say "bad".
''')
        with self.assertRaisesRegex(EnglishError, "Put brackets inside nested"):
            compile_source('''EnglishScript 1.25.
Let x be 1.
Let y be 2.
Say ||x| - |y||.
''')

    def test_ascii_quantifier_words_are_only_special_in_quantifier_form(self):
        out = []
        compile_source('''EnglishScript 1.25.
Let forall be 3.
Say forall.
''').run(out.append)
        self.assertEqual(out, ["3"])
        tokens = self.tokens("If none exists:")
        self.assertEqual([token.text for token in tokens if token.kind == "WORD"], ["If", "none", "exists"])
        out = []
        compile_source('''EnglishScript 1.25.
Find a quantity (whole number between 1 and 10) where:
  The quantity is at least 3.
Maximize the quantity.
If none exists:
  Fail because "No result exists.".
Say quantity.
''').run(out.append)
        self.assertEqual(out, ["10"])

    def test_unit_variable_collision_is_only_refused_for_fused_prefix(self):
        declaration = '''EnglishScript 1.25.
A m (plural metres) is a unit of length.
Let m be 4.
'''
        with self.assertRaisesRegex(EnglishError, "can mean a measure or multiplication"):
            compile_source(declaration + "Say 10m.\n")
        out = []
        compile_source(declaration + '''If 10 metres is 10 metres:
  Say "measure".
Say 10 * m.
''').run(out.append)
        self.assertEqual(out, ["measure", "40"])

    def test_math_symbols_are_enabled_by_a_1_25_header_only(self):
        line = Line(1, "If 1 ≤ 2:", 0)
        with self.assertRaisesRegex(EnglishError, 'doesn\'t use "≤"'):
            tokenize(line.text, line, 0, len(line.text))
        versioned = "EnglishScript 1.25.\nIf 1 ≤ 2:\n  Say \"ok\".\n"
        from englishscript.lexer import read_source
        problems = []
        parsed = read_source(versioned, problems=problems)
        self.assertFalse(problems)
        self.assertIn("is", [token.text for token in parsed[1].tokens])

    def test_1_23_keeps_legacy_notation_and_1_25_enables_headerless_chapters(self):
        with self.assertRaisesRegex(EnglishError, 'doesn\'t use "≤"'):
            compile_source('''EnglishScript 1.23.
If 1 ≤ 2:
  Say "unexpected".
''')
        chapter = '''This chapter shares only check.
To check:
  If 1 ≤ 2:
    Say "from chapter".
'''
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "math.english").write_text(chapter, encoding="utf-8")
            program = compile_source('''EnglishScript 1.25.
Use the math chapter.
Check.
''', folder=folder)
            out = []
            program.run(out.append)
        self.assertEqual(out, ["from chapter"])


if __name__ == "__main__":
    unittest.main()
