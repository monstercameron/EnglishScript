import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source


class AdaptNumericProjectionTests(unittest.TestCase):
    def test_record_projection_finds_closest_real_plan_and_preserves_inert_fields(self):
        source = '''EnglishScript 1.29.
A budget plan is a record with a label (text), a marketing spend (USD) and a staffing spend (USD).
A department has a budget (USD) and a plan (budget plan).
There is a department called Ops whose budget is $100 and whose plan is a budget plan whose label is "initial" and whose marketing spend is $0 and whose staffing spend is $0.
Imagine ideal (budget plan):
  The answer is a budget plan whose label is "Q3" and whose marketing spend is $80 and whose staffing spend is $50.
Adapt ideal to reality and let actual be the result where:
  actual's marketing spend + actual's staffing spend is at most Ops's budget.
  actual's marketing spend is at most $60.
  actual's staffing spend is at least $40.
Set Ops's plan to actual.
Say "{Ops's plan's label}: marketing={Ops's plan's marketing spend}, staffing={Ops's plan's staffing spend}".
'''
        output = []
        program = compile_source(source)
        world = program.run(out=output.append)
        self.assertEqual(output, ["Q3: marketing=$60, staffing=$40"])
        plan = world.named["ops"].fields["plan"]
        self.assertEqual(plan.field("marketing spend"), Fraction(60))
        self.assertEqual(plan.field("staffing spend"), Fraction(40))
        self.assertEqual(plan.field("label"), "Q3")
        self.assertEqual(len(program.compiler.adaptations), 1)
        self.assertEqual(program.compiler.adaptations[0]["result"], "actual")

    def test_scalar_projection_keeps_feasible_value_and_clamps_infeasible_value(self):
        source = '''EnglishScript 1.29.
Imagine low (USD):
  The answer is $5.
Imagine inside (USD):
  The answer is $55.
Imagine high (USD):
  The answer is $150.
Adapt low to reality and let real low be the result where:
  real low is between $20 and $100.
Adapt inside to reality and let real inside be the result where:
  real inside is between $20 and $100.
Adapt high to reality and let real high be the result where:
  real high is between $20 and $100.
Say "{real low}, {real inside}, {real high}".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["$20, $55, $100"])

    def test_projection_into_refined_whole_number_rounds_to_closest_integer_in_range(self):
        source = '''EnglishScript 1.29.
An age is a whole number between 0 and 150.
A person has an age (age).
There is a person called Alice whose age is 30.
Imagine fractional (number):
  The answer is 42.6.
Imagine overflow (number):
  The answer is 175.
Adapt fractional to reality as (age) and let rounded be the result where:
  rounded is at least 18.
Adapt overflow to reality as (age) and let clamped be the result where:
  clamped is at least 18.
  clamped is at most 120.
Set Alice's age to rounded.
Say "{Alice's age}, {clamped}".
In every case, clamped is at most 120.
In every case, rounded is at least 18.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["43, 120"])
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds"])

    def test_record_with_refined_whole_fields_projects_with_integer_solver(self):
        source = '''EnglishScript 1.29.
A headcount is a whole number between 1 and 10.
A team plan is a record with an engineers (headcount) and a designers (headcount).
Imagine ideal (team plan):
  The answer is a team plan whose engineers is 8 and whose designers is 5.
Adapt ideal to reality and let actual be the result where:
  actual's engineers + actual's designers is at most 10.
  actual's designers is at least 4.
  actual's engineers is at most 6.
Say "{actual's engineers}, {actual's designers}".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["6, 4"])

    def test_infeasible_adaptation_is_recoverable_and_never_proved_infallible(self):
        source = '''EnglishScript 1.29.
Imagine ideal (USD):
  The answer is $80.
Try:
  Adapt ideal to reality and let actual be the result where:
    actual is at least $90.
    actual is at most $50.
If that fails:
  Say "no feasible real plan".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["no feasible real plan"])

        infallible = '''EnglishScript 1.29.
To plan:
  This verb never fails.
  Imagine ideal (USD):
    The answer is $80.
  Adapt ideal to reality and let actual be the result where:
    actual is at least $90.
    actual is at most $50.
'''
        results, _, _ = prove_source(infallible)
        self.assertTrue(results)
        self.assertTrue(all(result.status != "holds" for result in results))

    def test_adapt_rejects_nonlinear_and_non_imagined_inputs(self):
        nonlinear = '''EnglishScript 1.29.
Imagine ideal (number):
  The answer is 10.
Adapt ideal to reality and let actual be the result where:
  actual * actual is at most 100.
'''
        with self.assertRaises(EnglishError):
            compile_source(nonlinear)

        real_source = '''EnglishScript 1.29.
Let plan be 10.
Adapt plan to reality and let actual be the result where:
  actual is at most 5.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(real_source)
        self.assertEqual(caught.exception.key, "evidence")


class ImaginedIsolationHardeningTests(unittest.TestCase):
    def test_adapt_inside_imagine_is_refused(self):
        source = '''EnglishScript 1.29.
Imagine outer (number):
  Imagine inner (number):
    The answer is 4.
  Adapt inner to reality using inner and let escaped be the result.
  The answer is escaped.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "counterfactual")

    def test_adapt_under_imagined_condition_is_refused(self):
        source = '''EnglishScript 1.29.
Imagine guess (number):
  The answer is 4.
If guess is 4:
  Adapt guess to reality using 9 and let escaped be the result.
  Say escaped.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")

    def test_imagined_value_cannot_appear_in_adapt_where_constraints(self):
        source = '''EnglishScript 1.29.
Imagine guess (number):
  The answer is 8.
Imagine fake cap (number):
  The answer is 5.
Adapt guess to reality and let actual be the result where:
  actual is at most fake cap.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")

    def test_imagined_value_cannot_escape_through_record_transitive_helper_or_authority(self):
        cases = (
            '''EnglishScript 1.29.
A budget plan is a record with a spend (USD).
A board has a plan (budget plan).
There is a board called North whose plan is a budget plan whose spend is $10.
Imagine amount (USD):
  The answer is $500.
Let wrapped be a budget plan whose spend is amount.
Set North's plan to wrapped.
''',
            '''EnglishScript 1.29.
A box has a size (number).
There is a box called Parcel whose size is 1.
To inner a n (number):
  Set Parcel's size to n.
To outer a n (number):
  Inner n.
Imagine guess (number):
  The answer is 7.
Outer guess.
''',
            '''EnglishScript 1.29.
A manager is a kind of thing.
A box has a size (number).
There is a manager called Boss.
There is a box called Parcel whose size is 1.
To adjust:
  Set Parcel's size to 5.
Only a manager may adjust.
Imagine ok (yes or no):
  The answer is yes.
If ok is yes:
  Acting as Boss:
    Adjust.
''',
            '''EnglishScript 1.41.
A confirmed cache called Limits maps text to number.
Imagine guess (number):
  The answer is 42.
Save confirmed guess for "cap" in Limits.
''',
        )
        for source in cases:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_projected_real_value_still_requires_real_actor_authority(self):
        source = '''EnglishScript 1.29.
A manager is a kind of thing.
A guest is a kind of thing.
A box has a size (number).
There is a guest called Bob.
There is a box called Parcel whose size is 1.
To adjust by an amount (number):
  Set Parcel's size to amount.
Only a manager may adjust.
Imagine proposal (number):
  The answer is 99.
Adapt proposal to reality and let actual be the result where:
  actual is between 1 and 10.
Acting as Bob:
  Adjust by actual.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "unauthorized_action")

    def test_a_field_numbers_cannot_check_stays_imagined(self):
        source = """EnglishScript 1.41.
A plan is a record with a cost (USD) and an approved (yes or no).
Imagine ideal (plan):
  The answer is a plan whose cost is $130 and whose approved is yes.
Adapt ideal to reality and let actual be the result where:
  actual's cost is at most $100.
"""
        with self.assertRaisesRegex(EnglishError, "would stay imagined"):
            compile_source(source)

    def test_an_imagined_value_cannot_escape_through_a_calculation_or_a_loop(self):
        start = """EnglishScript 1.41.
A shop has a budget (number).
There is a shop called Main whose budget is 100.
Imagine wanted (number):
  The answer is 130.
Imagine guesses (list of numbers):
  The answer is a list of 1, 2 and 3.
To work out the double (number) of a size (number):
  The answer is the size * 2.
"""
        for ending in (
            "Set Main's budget to the double of wanted.\n",
            "Repeat wanted times:\n  Add 1 to Main's budget.\n",
            "For each guess in guesses:\n  Set Main's budget to 5.\n",
            "Let n be 0.\nWhile n is less than wanted:\n  Add 1 to n.\n",
        ):
            with self.subTest(ending=ending), self.assertRaisesRegex(EnglishError, "imagined"):
                compile_source(start + ending)


if __name__ == "__main__":
    unittest.main()
