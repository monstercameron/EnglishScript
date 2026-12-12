import unittest

from englishscript import compile_source
from englishscript._range_rows import lower
from englishscript.lexer import EnglishError


class RangeRowLoweringTests(unittest.TestCase):
    def test_unpartitioned_pairs_reject_a_shared_endpoint(self):
        source = '''Use structured English.
An assignment is a record with a reviewer (text) and a band (closed range of number).
The assignments are a list of assignments indexed by reviewer.
Each entry reads "{reviewer} reviews {band} cents":
  "Mina" reviews 0 through 50000 cents.
  "Ren" reviews 50001 through 200000 cents.
For every pair called earlier and later in the assignments:
  Expect the earlier's band not to overlap the later's band.
'''
        compile_source(source)
        with self.assertRaisesRegex(EnglishError, "Mina.*Ren.*overlap at 50000"):
            compile_source(source.replace("50001", "50000"))
        with self.assertRaises(EnglishError):
            compile_source(source.replace("the later's band", "the later's total"))

    def test_generic_rows_lower_to_records_list_and_index(self):
        source = '''This chapter shares only band.
A band is a record with:
  A label (text) and an interval (closed range of number).
The bands are a list of band indexed by label.
Each entry reads "{label} covers {interval}":
  "small" covers 1 through 3.
  "large" covers 5 through 8.
Let found be the bands for "small".
Say found's label.
Let matching be the bands where its label is "small".
Say the number of items in matching.
'''
        lowered = lower(source)
        self.assertIn("A numeric span is a record", lowered)
        self.assertIn("This chapter shares only band.", lowered)
        self.assertLess(lowered.index("This chapter shares only band."), lowered.index("A numeric span is a record"))
        self.assertIn("Add stored_bands_1 to rows_bands.", lowered)
        self.assertIn('Let found be the entry for "small" in indexed_bands.', lowered)
        self.assertIn('Let matching be rows_bands where its label is "small".', lowered)
        said = []
        compile_source(lowered).run(said.append)
        self.assertEqual(said, ["small", "1"])

    def test_closed_range_membership_includes_both_endpoints(self):
        source = '''A band is a record with:
  A label (text) and an interval (closed range of number).
The bands are a list of band indexed by label.
Each entry reads "{label} covers {interval}":
  "only" covers 1 through 3.
Let chosen be the bands for "only" or else (a band whose label is "none" and whose interval is (a numeric span whose lower endpoint is 0 and whose upper endpoint is 0)).
If 3 is in chosen's interval:
  Say "true".
'''
        lowered = lower(source)
        self.assertIn("3 is at most chosen's interval's upper endpoint", lowered)
        said = []
        compile_source(lowered).run(said.append)
        self.assertEqual(said, ["true"])

    def test_range_type_uses_declared_singular_kind_after_prefix_types(self):
        source = '''This chapter shares only rack.
A rack coordinate is a whole number between 0 and 100.
A rack is a record with:
  A label (text) and a band (closed range of rack coordinates).
The racks are a list of racks indexed by label.
Each entry reads "{label} spans {band}":
  "upper" spans 4 through 7.
'''
        lowered = lower(source)
        coordinate = lowered.index("A rack coordinate is")
        span = lowered.index("A rack coordinate span is")
        record = lowered.index("A rack is a record")
        self.assertLess(coordinate, span)
        self.assertLess(span, record)
        self.assertNotIn("closed range of rack coordinates", lowered)
        compile_source(lowered)

    def test_pairwise_overlap_is_rejected_before_compilation(self):
        source = '''An assignment is a record with:
  An identity (text), a group (text) and a band (closed range of number).
The assignments are a list of assignment indexed by identity.
Each entry reads "{identity} in {group} uses {band}":
  "shift one" in "north" uses 1 through 3.
  "shift two" in "north" uses 3 through 5.
For every pair called first assignment and second assignment in assignments:
  If the first assignment's group is the second assignment's group:
    Expect the first assignment's band not to overlap the second assignment's band.
'''
        with self.assertRaises(EnglishError) as raised:
            lower(source)
        self.assertIn("ranges", raised.exception.message)

    def test_disjoint_pairs_lower_to_an_ordinary_compilable_program(self):
        source = '''An assignment is a record with:
  An identity (text), a group (text) and a band (closed range of number).
The assignments are a list of assignment indexed by identity.
Each entry reads "{identity} in {group} uses {band}":
  "shift one" in "north" uses 1 through 3.
  "shift two" in "north" uses 4 through 5.
For every pair called first assignment and second assignment in assignments:
  If the first assignment's group is the second assignment's group:
    Expect the first assignment's band not to overlap the second assignment's band.
Say "after the pair check".
'''
        lowered = lower(source)
        self.assertNotIn("For every pair", lowered)
        self.assertIn('Say "after the pair check".', lowered)
        compile_source(lowered)


if __name__ == "__main__":
    unittest.main()
