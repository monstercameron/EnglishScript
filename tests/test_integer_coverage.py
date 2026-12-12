import unittest

from englishscript import EnglishError, compile_source


class IntegerCoverageTests(unittest.TestCase):
    def test_adjacent_whole_number_ranges_cover_the_integer_domain(self):
        source = """EnglishScript 1.25.
A count is a whole number.
A order is a record with a total (count).
The shipping cost of an order is:
  $0 when its total ≤ 1.
  $5 when its total ≥ 2.
Let the lower shipment be an order whose total is 1.
Let the upper shipment be an order whose total is 2.
Say the shipping cost of the lower shipment.
Say the shipping cost of the upper shipment.
"""
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$0", "$5"])

    def test_integer_gap_is_still_rejected(self):
        source = """EnglishScript 1.25.
A count is a whole number.
A order is a record with a total (count).
The shipping cost of an order is:
  $0 when its total ≤ 1.
  $5 when its total ≥ 3.
"""
        with self.assertRaisesRegex(EnglishError, "Not every path through this block reaches an answer"):
            compile_source(source)

    def test_overlapping_integer_ranges_keep_first_match_order(self):
        source = """EnglishScript 1.25.
A count is a whole number.
A order is a record with a total (count).
The shipping cost of an order is:
  $0 when its total ≥ 2.
  $5 when its total ≥ 1.
  $8 otherwise.
Let the upper shipment be an order whose total is 2.
Let the lower shipment be an order whose total is 1.
Say the shipping cost of the upper shipment.
Say the shipping cost of the lower shipment.
"""
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["$0", "$5"])


if __name__ == "__main__":
    unittest.main()
