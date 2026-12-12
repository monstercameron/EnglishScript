import unittest

from englishscript import compile_source
from englishscript._position_forms import lower


class PositionForms(unittest.TestCase):
    def test_indexed_position_loop_projects_value_and_original_position(self):
        source = """Let names be a list of "Ada", "Bela", and "Cy".
Let seen be an empty list of text.
For each entry in names with their positions:
  Add "{entry's position}:{entry's value}" to seen.
Say seen joined with ",".
"""
        output = []
        compile_source(lower(source)).run(out=output.append)
        self.assertEqual(output, ["1:Ada,2:Bela,3:Cy"])

    def test_positioned_collection_retains_source_index_after_filter(self):
        source = """A ledger has some amounts (list of numbers).
There is a ledger called Quarterly.
Add 10 to Quarterly's amounts.
Add 0 to Quarterly's amounts.
Add 30 to Quarterly's amounts.
Let the entries be Quarterly's amounts with their positions.
Let the eligible entries be the entries where its value is more than 0.
Let the first eligible entry be the first of the eligible entries.
Say "{the first eligible entry's position}:{the first eligible entry's value}".
"""
        output = []
        compile_source(lower(source)).run(out=output.append)
        self.assertEqual(output, ["1:10"])

        source = source.replace("Add 10 to Quarterly's amounts.\n", "Add 0 to Quarterly's amounts.\n")
        output = []
        compile_source(lower(source)).run(out=output.append)
        self.assertEqual(output, ["3:30"])

    def test_explicit_element_type_is_available_for_inference_free_sources(self):
        source = """Let names be a list of "Mina", "Ren".
Let the slots be names with their positions (text).
Let the last slot be the last of the slots.
Say "{the last slot's position}:{the last slot's value}".
"""
        output = []
        compile_source(lower(source)).run(out=output.append)
        self.assertEqual(output, ["2:Ren"])

    def test_sibling_declarations_infer_bounded_distinct_property_type(self):
        declarations = """A reviewer has a score (number).
A review has some reviewers (list of reviewers).
There is a reviewer called Mina whose score is 0.
There is a reviewer called Ren whose score is 8.
There is a review called Quarterly.
Add Mina to Quarterly's reviewers.
Add Ren to Quarterly's reviewers.
"""
        type_evidence = "A review has some reviewers (list of at most 6 distinct reviewers).\n"
        source = """Let the entries be Quarterly's reviewers with their positions.
Let the eligible entries be the entries where its value's score is more than 0.
Let the first eligible entry be the first of the eligible entries.
Say "{the first eligible entry's position}:{the first eligible entry's value's score}".
"""
        lowered = lower(source, declarations=type_evidence)
        self.assertNotIn("A review has", lowered)
        self.assertIn("list of positioned entries of reviewer", lowered)
        output = []
        compile_source(declarations + lowered).run(out=output.append)
        self.assertEqual(output, ["2:8"])


if __name__ == "__main__":
    unittest.main()
