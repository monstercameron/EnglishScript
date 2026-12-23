import unittest
import tempfile
from pathlib import Path

from englishscript import EnglishError, compile_source, lint
from englishscript._equations import lower_with_map
from englishscript.lexer import read_source


class EquationTests(unittest.TestCase):
    def test_equations_require_existing_math_version_opt_in(self):
        self.assertIsNone(lower_with_map("f(x) = x².\n"))
        self.assertIsNone(lower_with_map("EnglishScript 1.24.\nf(x) = x².\n"))
        self.assertIsNone(lower_with_map("EnglishScript 1.25.\nSay 4.\n"))

    def test_version_header_follows_lexer_comment_and_inheritance_rules(self):
        local = "# Intro\n\nenglishscript 1.25.\nf(x) = x².\n"
        self.assertIn("To work out the f", lower_with_map(local).text)
        local_old = "# Intro\nEnglishScript 1.24.\nf(x) = x².\n"
        self.assertIsNone(lower_with_map(local_old, math_symbols=True))

    def test_equation_lowers_to_a_pure_worked_out_value(self):
        source = """EnglishScript 1.25.
f: ℚ → ℚ.
f(x) = x² + 3x - 5.
Say f(10).
"""
        mapped = lower_with_map(source)
        self.assertIn("To work out the f (number) of an x (number):", mapped.text)
        self.assertIn("The answer is x² + 3x - 5.", mapped.text)
        self.assertIn("Say the f of 10.", mapped.text)
        problems = []
        self.assertTrue(read_source(mapped.text, problems=problems))
        self.assertEqual(problems, [])
        output = []
        compile_source(mapped.text).run(output.append)
        self.assertEqual(output, ["125"])

    def test_piecewise_lowers_to_if_and_otherwise_workout(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 otherwise.
Let shipment be an order whose total is $60.
Say the shipping cost of shipment.
"""
        lowered = lower_with_map(source).text
        self.assertIn("To work out the shipping cost (money) of an order (order):", lowered)
        self.assertIn("If the order's total is at least $50:", lowered)
        self.assertIn("Otherwise:", lowered)
        self.assertIn("The answer is $5.", lowered)
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$0"])

    def test_multiple_piecewise_guards_keep_first_match_and_map_each_row(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 when its total ≥ $20.
  $8 otherwise.
Let shipment be an order whose total is $30.
Say the shipping cost of shipment.
"""
        mapped = lower_with_map(source)
        self.assertIn("  Otherwise:\n    If the order's total is at least $20:", mapped.text)
        self.assertIn("    Otherwise:\n      The answer is $8.", mapped.text)
        for snippet, source_line in (("    If the order's total is at least $20:", 5),
                                     ("      The answer is $8.", 6)):
            offset = mapped.text.index(snippet)
            origin = mapped.locate(offset, len(snippet))
            self.assertEqual(origin.line, source_line)
            self.assertEqual(origin.width, len(source.splitlines()[source_line - 1]))
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$5"])

    def test_public_compiler_and_linter_use_the_equation_front_end(self):
        source = '''EnglishScript 1.25.
f(x) = x² + 3x - 5.
Say f(10).
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["125"])
        self.assertFalse([problem for problem in lint(source) if problem.kind == "error"])

    def test_headerless_chapter_can_inherit_the_math_opt_in(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "math.english").write_text("f(x) = x².\n", encoding="utf-8")
            source = "EnglishScript 1.25.\nUse the math chapter.\nSay the f of 10.\n"
            output = []
            compile_source(source, folder).run(output.append)
            self.assertEqual(output, ["100"])

    def test_explicit_older_chapter_header_overrides_inherited_opt_in(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "math.english").write_text(
                "EnglishScript 1.24.\nf(x) = x².\n", encoding="utf-8")
            source = "EnglishScript 1.25.\nUse the math chapter.\n"
            with self.assertRaisesRegex(EnglishError, "no function calls"):
                compile_source(source, folder)

    def test_strings_comments_and_nested_lines_are_not_rewritten(self):
        source = '''EnglishScript 1.25.
f(x) = x².
Say "f(x) = x².".
# f(x) = x².
To keep a value:
  f(x) = x².
'''
        lowered = lower_with_map(source).text
        self.assertIn('Say "f(x) = x².".', lowered)
        self.assertIn("# f(x) = x².", lowered)
        self.assertIn("  f(x) = x².", lowered)

    def said(self, body):
        output = []
        compile_source("EnglishScript 1.41.\n" + body).run(output.append)
        return output

    def refused(self, body):
        with self.assertRaises(EnglishError) as caught:
            self.said(body)
        return caught.exception.message

    def test_brackets_group_and_calls_can_nest(self):
        self.assertEqual(self.said("""f(x) = (x + 1)².
g(x) = 2f(x) - f(x - 1).
Say g(2).
To show a size (number):
  Say f(f(the size)) / 2.
Show 1.
"""), ["14", "12.5"])

    def test_a_call_in_a_fill_in_is_worked_out(self):
        self.assertEqual(self.said('area(w, h) = w * h.\nSay "area(2, 3) is {area(1 + 1, 3)}".\n'),
                         ["area(2, 3) is 6"])

    def test_a_signature_checks_what_an_approximate_equation_gives(self):
        self.assertEqual(self.said("""sigmoid: ℝ → (0, 1).
sigmoid(x) = 1 / (1 + e⁻ˣ).
Say sigmoid(0).
"""), ["0.5"])
        self.assertEqual(self.refused("""grow: ℝ → (0, 1).
grow(x) = 2 / (1 + e^(-x)).
Say grow(3).
"""), "grow gave a value outside (0, 1).")

    def test_a_signature_checks_exact_values(self):
        self.assertEqual(self.said("half: ℕ → [0, 2].\nhalf(x) = x / 2.\nSay half(3).\n"), ["1.5"])
        self.assertIn("does not fit", self.refused("half: ℕ → [0, 2].\nhalf(x) = x / 2.\nSay half(1.5).\n"))
        self.assertIn("does not fit a [0, 2]", self.refused("half: ℕ → [0, 2].\nhalf(x) = x / 2.\nSay half(5).\n"))

    def test_roots_and_powers_work_in_ordinary_sentences(self):
        self.assertEqual(self.said("""Let p be 1.
Let q be -3.
Let r be 2.
Let the discriminant be q² - 4 * p * r.
If the discriminant ≥ 0 and p ≠ 0:
  Say (-q + √the discriminant) / (2p).
  Say (-q - √the discriminant) / (2p).
Say (q + 1)³ + 10² + p⁻¹.
"""), ["2.0", "1.0", "93"])

    def test_a_number_is_not_called_and_unknown_functions_are_named(self):
        self.assertEqual(self.refused("f(x, y) = x(y + 1).\n"), "x is a number, not a function.")
        self.assertIn('"zed" is not a function', self.refused("f(x) = zed(x).\n"))
        self.assertIn('"people" is not a set of numbers', self.refused("f: people → ℚ.\nf(x) = x.\n"))

    def test_generated_lines_map_back_to_surface_equation(self):
        source = "EnglishScript 1.25.\nf(x) = x².\n"
        mapped = lower_with_map(source)
        generated = "To work out the f (number) of an x (number):"
        offset = mapped.text.index(generated)
        origin = mapped.locate(offset, len(generated))
        self.assertEqual(origin.line, 2)
        self.assertTrue(origin.synthetic)

    def test_equation_call_in_a_string_is_left_alone(self):
        source = '''EnglishScript 1.25.
f(x) = x².
Say "f(10)".
'''
        mapped = lower_with_map(source)
        self.assertIn('Say "f(10)".', mapped.text)

    def test_superscript_implicit_product_becomes_explicit(self):
        mapped = lower_with_map("EnglishScript 1.25.\nf(x) = 3x².\n")
        output = []
        compile_source(mapped.text + "Say the f of 2.\n").run(output.append)
        self.assertEqual(output, ["12"])


if __name__ == "__main__":
    unittest.main()
