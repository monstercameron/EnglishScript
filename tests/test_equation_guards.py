import unittest

from englishscript import EnglishError, compile_source, prove_source


class EquationGuardTests(unittest.TestCase):
    def test_proved_full_range_needs_no_otherwise_and_runs_at_boundary(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total < $50.
  $5 when its total ≥ $50.
Let the cheaper shipment be an order whose total is $49.99.
Let the boundary shipment be an order whose total is $50.
Say the shipping cost of the cheaper shipment.
Say the shipping cost of the boundary shipment.
"""
        program = compile_source(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["$0", "$5"])

    def test_ordered_overlapping_ranges_keep_first_match(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 when its total ≥ $20.
  $8 otherwise.
Let the expensive shipment be an order whose total is $60.
Let the modest shipment be an order whose total is $30.
Say the shipping cost of the expensive shipment.
Say the shipping cost of the modest shipment.
"""
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$0", "$5"])

    def test_a_fully_shadowed_range_is_rejected(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 when its total ≥ $20.
  $6 when its total ≥ $40.
  $8 otherwise.
"""
        with self.assertRaisesRegex(EnglishError, "piecewise row is never reached"):
            compile_source(source)

    def test_a_full_numeric_partition_does_not_assume_an_optional_field_exists(self):
        source = """EnglishScript 1.25.
A order is a record with a total (money, if any).
The shipping cost of an order is:
  $0 when its total < $50.
  $5 when its total ≥ $50.
"""
        with self.assertRaisesRegex(EnglishError, "may be nothing"):
            compile_source(source)

    def test_compiled_guard_refines_a_proved_return_range(self):
        source = """A parcel has a total (money).
To work out the shipping cost (money) of a parcel (parcel):
  By the end, the answer is between $0 and $5.
  If the parcel's total is less than $50:
    The answer is $5.
  Otherwise:
    The answer is $0.
Let the shipment be a new parcel whose total is $75.
Say the shipping cost of the shipment.
"""
        results, _, _ = prove_source(source)
        self.assertTrue(results, "expected the return-range proof obligation")
        self.assertTrue(all(result.status == "holds" for result in results), results)
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$0"])


if __name__ == "__main__":
    unittest.main()
