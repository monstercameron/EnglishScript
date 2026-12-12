import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile


class CumulativeSpendBoundTests(unittest.TestCase):
    def test_fixed_repetition_and_straight_line_charges_fit_and_run(self):
        source = '''To charge one dollar:
  This verb spends $1.
Within an allowance of $3:
  Charge one dollar.
  Repeat 2 times:
    Charge one dollar.
Say "ran".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["ran"])

    def test_fixed_repetition_over_budget_is_rejected_before_run(self):
        source = '''To charge one dollar:
  This verb spends $1.
Within an allowance of $2.99:
  Repeat 3 times:
    Charge one dollar.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("declared charges total $3.00", caught.exception.message)

    def test_dynamic_repetition_runs_when_runtime_allowance_covers_it(self):
        source = '''An allowance called Monthly AI has a limit of $1.
Let requests be a list of "Review" and "Review again".
Try:
  Within an allowance of $0.02 from Monthly AI:
    For each request in requests:
      Ask the model request and let response (text) be the reply.
  Say "completed".
If that fails because of an exhausted allowance:
  Say "routed".
'''

        class Model:
            f4_profile = ExecutionProfile(500, 500, Fraction(10), Fraction(10))

            def __init__(self):
                self.calls = 0

            def __call__(self, *_args):
                self.calls += 1
                return "ok"

        model = Model()
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["completed"])
        self.assertEqual(model.calls, 2)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 50))

    def test_dynamic_repetition_overrun_is_refused_by_runtime(self):
        source = '''An allowance called Monthly AI has a limit of $1.
Let requests be a list of "Review" and "Review again".
Try:
  Within an allowance of $0.019 from Monthly AI:
    For each request in requests:
      Ask the model request and let response (text) be the reply.
  Say "completed".
If that fails because of an exhausted allowance:
  Say "routed".
'''

        class Model:
            f4_profile = ExecutionProfile(500, 500, Fraction(10), Fraction(10))

            def __init__(self):
                self.calls = 0

            def __call__(self, *_args):
                self.calls += 1
                return "ok"

        model = Model()
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 100))

    def test_nested_calls_are_included_in_the_cumulative_bound(self):
        source = '''To record service charge:
  This verb spends $1.
To record package cost:
  This verb spends $2.
  Record service charge.
Within an allowance of $2.99:
  Record package cost.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("declared charges total $3.00", caught.exception.message)

if __name__ == "__main__":
    unittest.main()
