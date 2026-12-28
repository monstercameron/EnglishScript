import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

HEADER = "Use structured English.\n"


def said(source):
    heard = []
    compile_source(source).run(heard.append)
    return heard


class RangeRowTests(unittest.TestCase):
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

    def test_rows_make_a_list_and_an_index_with_or_without_the_header(self):
        source = '''This chapter shares only band.
A band is a record with:
  A label (text) and an interval (closed range of number).
The bands are a list of band indexed by label.
Each entry reads "{label} covers {interval}":
  "small" covers 1 through 3.
  "large" covers 5 through 8.
Let found be the bands for "small" or else (a band whose label is "none" and whose interval is (a numeric span whose lower endpoint is 0 and whose upper endpoint is 0)).
Say found's label.
Let matching be the bands where its label is "small".
Say the number of items in matching.
If 3 is in found's interval:
  Say "both ends count".
'''
        for program in (source, HEADER + source):
            self.assertEqual(said(program), ["small", "1", "both ends count"])
        split = source.replace('"large" covers', '"large"\n  covers')
        self.assertEqual(said(split), ["small", "1", "both ends count"])

    def test_range_type_uses_declared_singular_kind_after_prefix_types(self):
        source = '''This chapter shares only rack.
A rack coordinate is a whole number between 0 and 100.
A rack is a record with:
  A label (text) and a band (closed range of rack coordinates).
The racks are a list of racks indexed by label.
Each entry reads "{label} spans {band}":
  "upper" spans 4 through 7.
Say the number of items in (the racks where its label is "upper").
'''
        for program in (source, HEADER + source):
            self.assertEqual(said(program), ["1"])

    def test_bad_tables_are_refused_on_the_offending_line(self):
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
        self.assertEqual(said(source), ["after the pair check"])
        for old, new, message, line in (
            ("uses 4 through 5", "uses 3 through 5", "overlap at 3", 7),
            ("uses 4 through 5", "uses 5 through 4", "start at or before", 6),
            ("uses 4 through 5", "takes 4 through 5", "does not match their pattern", 6),
            ('"shift two"', '"shift one"', "duplicate keys", 6),
            ("uses 4 through 5", "uses 4", "first through last", 6),
        ):
            with self.subTest(new), self.assertRaisesRegex(EnglishError, message) as raised:
                compile_source(source.replace(old, new, 1))
            self.assertEqual(raised.exception.line.number, line)


if __name__ == "__main__":
    unittest.main()
