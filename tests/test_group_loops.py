import unittest

from englishscript import EnglishError, compile_source
from englishscript._group_loops import lower


class GroupLoopLoweringTests(unittest.TestCase):
    def test_groups_records_in_first_seen_order_and_builds_a_map(self):
        source = '''
A visit is a record with a place (text), a label (text).
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North" and whose label is "N1".
Let second visit be a visit whose place is "South" and whose label is "S1".
Let third visit be a visit whose place is "North" and whose label is "N2".
Add first visit to logbook.
Add second visit to logbook.
Add third visit to logbook.
Let counts be an empty map from text to number.
Let summary be an empty list of text.
For each group of logbook grouped by place:
  Let place be group's key.
  Let members be group's items.
  Set the entry for place in counts to the number of items in group's items.
  Let labels be an empty list of text.
  For each member in members:
    Add the member's label to labels.
  Say place.
  Say labels joined with ",".
Say the entry for "North" in counts or else 0.
Say the entry for "South" in counts or else 0.
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["North", "N1,N2", "South", "S1", "2", "1"])

    def test_empty_source_makes_no_groups(self):
        source = '''
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let counts be an empty map from text to number.
For each group of logbook grouped by place:
  Set the entry for group's key in counts to the number of items in group's items.
Say the number of entries in counts.
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["0"])

    def test_source_without_group_loop_is_unchanged(self):
        source = 'Let count be 3.\nSay count.\n'
        self.assertEqual(lower(source), source)

    def test_group_source_with_an_article_keeps_its_declared_item_type(self):
        source = '''Use structured English.
A delivery is a record with a destination (text).
When the program starts:
  Let manifest be an empty list of deliveries.
  Let parcel be a delivery whose destination is "Leeds".
  Add parcel to manifest.
  For each batch of the manifest grouped by destination:
    For each member in batch's items:
      Say member's destination.
'''
        program = compile_source(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["Leeds"])
        witness, = program.compiler.group_loop_specs
        self.assertEqual(witness.source_kind, "delivery")
        self.assertIn("list of deliveries", " ".join(witness.source_prelude))

    def test_unknown_aggregate_source_reports_the_authored_source(self):
        source = '''For each group of an undeclared source grouped by destination:
  Say the total cost of the group's items.
'''
        with self.assertRaisesRegex(EnglishError, 'for groups of "an undeclared source"') as error:
            lower(source)
        self.assertNotIn("esgroup", str(error.exception))


if __name__ == "__main__":
    unittest.main()
