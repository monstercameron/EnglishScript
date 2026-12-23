import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, run_source


class MathDomainTests(unittest.TestCase):
    def test_newer_headers_preserve_real_assignment_and_rounding(self):
        from englishscript._real import RealValue
        for header in ("1.24", "1.25", "1.35", "1.36"):
            for name in (("real",) if header == "1.24" else ("real", "Real", "ℝ")):
                with self.subTest(header=header, name=name):
                    source = f"""EnglishScript {header}.
Let estimate ({name}) be 1.
Set estimate to 5.
Say estimate rounded to 2 decimal places.
"""
                    out = []
                    world = run_source(source, out=out.append)
                    self.assertEqual(out, ["5"])
                    self.assertIsInstance(world.globals.vars["estimate"], RealValue)

    def test_domain_aliases_lower_to_whole_and_exact_refinements(self):
        world = compile_source("""EnglishScript 1.35.
Let positive count (ℕ) be 2.
Let count including zero (Nat0) be 0.
Let signed count (Int) be -3.
Let exact ratio (ℚ) be 1 / 3.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["positive count"], 2)
        self.assertEqual(world.globals.vars["count including zero"], 0)
        self.assertEqual(world.globals.vars["signed count"], -3)
        self.assertEqual(world.globals.vars["exact ratio"], Fraction(1, 3))

    def test_natural_domain_rejects_zero_and_fractional_values(self):
        for value in ("0", "1.5"):
            with self.subTest(value=value), self.assertRaises(EnglishError):
                compile_source(f"EnglishScript 1.35.\nLet count (ℕ) be {value}.\n")


    def test_zero_based_natural_and_percent_interval(self):
        world = compile_source("""EnglishScript 1.35.
Let count (ℕ₀) be 0.
Let discount ([0%, 100%]) be 25%.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["count"], 0)
        self.assertEqual(world.globals.vars["discount"], Fraction(1, 4))
        with self.assertRaises(EnglishError):
            compile_source("EnglishScript 1.35.\nLet count (ℕ₀) be -1.\n")

    def test_interval_annotation_runs_and_checks_both_endpoints(self):
        source = """EnglishScript 1.35.
Let p ([0, 1]) be 1.
Let q ((0, 1]) be 0.5.
"""
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["p"], Fraction(1))
        self.assertEqual(world.globals.vars["q"], Fraction(1, 2))
        for value, interval in (("-0.1", "[0, 1]"), ("1", "(0, 1)")):
            with self.subTest(value=value, interval=interval), self.assertRaises(EnglishError):
                compile_source(f"EnglishScript 1.35.\nLet p ({interval}) be {value}.\n")


    def test_open_infinite_endpoints_form_an_unbounded_interval(self):
        world = compile_source("""EnglishScript 1.35.
Let quantity ((-∞, ∞)) be 7.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["quantity"], 7)


    def test_inline_interval_declaration_uses_the_same_refinement(self):
        world = compile_source("""EnglishScript 1.35.
Let p in (0, 1] be 0.5.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["p"], Fraction(1, 2))
        with self.assertRaises(EnglishError):
            compile_source("""EnglishScript 1.35.
Let p in (0, 1] be 0.
""")

    def test_named_interval_refinement_is_a_reusable_type(self):
        source = """EnglishScript 1.35.
A probability belongs to [0, 1].
Let p (probability) be 0.75.
"""
        world = compile_source(source).run(lambda _: None)
        self.assertEqual(world.globals.vars["p"], Fraction(3, 4))
        with self.assertRaises(EnglishError):
            compile_source(source.replace("0.75", "2"))


    def test_assignment_rechecks_a_named_interval_at_runtime(self):
        world = compile_source("""EnglishScript 1.35.
A probability belongs to [0, 1].
Let p (probability) be 0.5.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["p"], Fraction(1, 2))
        with self.assertRaises(EnglishError):
            run_source("""EnglishScript 1.35.
A probability belongs to [0, 1].
Let p (probability) be 0.5.
Set p to 2.
""", out=lambda _: None)

    def test_interval_rejects_empty_and_mixed_exact_types(self):
        with self.assertRaisesRegex(EnglishError, "contains no values"):
            compile_source("EnglishScript 1.35.\nLet p ([2, 1]) be 1.\n")
        with self.assertRaisesRegex(EnglishError, "same exact type"):
            compile_source("EnglishScript 1.35.\nLet p ([0%, 1]) be 0.5.\n")

    def test_real_domain_stays_approximate_and_cannot_be_money(self):
        world = compile_source("""EnglishScript 1.35.
Let x (ℝ) be 0.5 as a real.
""").run(lambda _: None)
        self.assertIn("x", world.globals.vars)
        with self.assertRaises(EnglishError):
            compile_source("""EnglishScript 1.35.
A balance has an amount (money).
Let b (ℝ≥0) be $1.
""")


    def test_nonnegative_real_is_contextual_and_rejects_negative_values(self):
        for spelling in ("ℝ≥0", "Real>=0"):
            source = f"EnglishScript 1.35.\nLet x ({spelling}) be 0 as a real.\n"
            compile_source(source).run(lambda _: None)
            with self.subTest(spelling=spelling), self.assertRaises(EnglishError):
                compile_source(f"EnglishScript 1.35.\nLet x ({spelling}) be -1 as a real.\n").run(lambda _: None)

    def test_currency_intervals_remain_exact_money(self):
        world = compile_source("""EnglishScript 1.35.
Let price ([$0, $100]) be $10.
""").run(lambda _: None)
        self.assertEqual(world.globals.vars["price"], Fraction(10))
        with self.assertRaises(EnglishError):
            compile_source("""EnglishScript 1.35.
Let price ([$0, $100]) be $101.
""")
        with self.assertRaises(EnglishError):
            compile_source("""EnglishScript 1.35.
Let price ([$0, €100]) be $10.
""")

    def test_unversioned_source_keeps_bracket_diagnostic(self):
        with self.assertRaises(EnglishError):
            compile_source("Let p ([0, 1]) be 0.5.\n")


if __name__ == "__main__":
    unittest.main()
