import unittest

from englishscript import compile_source


class RecourseBoundsTests(unittest.TestCase):
    def test_affine_recourse_respects_refinement_bounds_and_rechecks_witness(self):
        source = '''EnglishScript 1.13.
A count is a whole number between 0 and 10.
An order has a first (count) and a second (count).
A decision is one of approved or declined.
To decide an order, giving (decision):
  If the order's first + the order's second is at most 10:
    The answer is declined.
  The answer is approved.
There is an order called Purchase whose first is 10 and whose second is 0.
Decide Purchase and let verdict be the result.
Explain what would have to change in Purchase's first and Purchase's second for verdict to be approved and let fix be the explanation.
Say fix's summary.
Say Purchase's first.
Say Purchase's second.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["Increase Purchase's second by at least 1.", "10", "0"])

    def test_nonlinear_recourse_still_refuses_without_claiming_a_witness(self):
        source = '''EnglishScript 1.13.
A box has a side (number).
A size is one of small or large.
To classify a box, giving (size):
  If the box's side * the box's side is more than 10:
    The answer is large.
  The answer is small.
There is a box called Crate whose side is 2.
Classify Crate and let verdict be the result.
Explain what would have to change in Crate's side for verdict to be large and let fix be the explanation.
Say fix's summary.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["I can't work out exact changes for this decision."])


if __name__ == "__main__":
    unittest.main()
