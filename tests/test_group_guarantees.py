import unittest
import tempfile
from pathlib import Path

from englishscript import compile_source
from englishscript._group_loops import lower


class GroupGuaranteesTests(unittest.TestCase):
    def test_source_expression_is_evaluated_once_before_grouping(self):
        source = '''Use structured English.
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let the selected visits be logbook.
For each group of the selected visits grouped by place:
  Say group's key.
'''
        lowered = lower(source)
        self.assertEqual(lowered.count("Let esgroup1values be the selected visits."), 1)
        self.assertIn("Let esgroup1values be the selected visits.", lowered)
        self.assertIn("For each esgroup1record in esgroup1values:", lowered)
        self.assertIn("Let esgroup1groups be an empty map from text to list of visits.", lowered)

    def test_mutating_one_group_does_not_change_another_group(self):
        source = '''Use structured English.
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North".
Let second visit be a visit whose place is "South".
Add first visit to logbook.
Add second visit to logbook.
For each group of logbook grouped by place:
  If group's key is "North":
    Remove the first item from group's items.
  Say "{group's key}:{the number of items in group's items}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["North:0", "South:1"])

    def test_group_membership_is_captured_before_group_bodies_run(self):
        source = '''Use structured English.
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North".
Let second visit be a visit whose place is "South".
Add first visit to logbook.
Add second visit to logbook.
For each group of logbook grouped by place:
  Remove the first item from logbook.
  Say "{group's key}:{the number of items in group's items}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["North:1", "South:1"])

    def test_each_group_is_nonempty_and_group_sizes_conserve_the_source(self):
        source = '''Use structured English.
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North".
Let second visit be a visit whose place is "North".
Let third visit be a visit whose place is "South".
Add first visit to logbook.
Add second visit to logbook.
Add third visit to logbook.
Let total be 0.
For each group of logbook grouped by place:
  Let group size be the number of items in group's items.
  If group size is less than 1:
    Say "empty group".
  Add group size to total.
Say "{total}:{the number of items in logbook}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["3:3"])

    def test_generated_bindings_do_not_capture_authored_names(self):
        source = '''Use structured English.
A visit is a record with a place (text).
Let logbook be an empty list of visits.
Let esgroupunit1groups be "authored value".
For each group of logbook grouped by place:
  Say group's key.
'''
        program = compile_source(source)
        witness, = program.compiler.group_loop_specs
        self.assertEqual(witness.source_text, "For each group of logbook grouped by place:")
        self.assertEqual(witness.source_line, 5)
        self.assertNotIn("esgroupunit1groups", witness.generated_names)
        self.assertIs(witness.unit, program.compiler.main)

    def test_specs_with_matching_loop_lines_keep_their_unit_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for chapter, kind, source_name in (
                ("first", "first visit", "first logbook"),
                ("second", "second visit", "second logbook"),
            ):
                chapter_path = root / "groups" / f"{chapter}.english"
                chapter_path.parent.mkdir(parents=True, exist_ok=True)
                chapter_path.write_text(
                    f'''Use structured English.
A {kind} is a record with a place (text).
Let {source_name} be an empty list of {kind}s.
For each group of {source_name} grouped by place:
  Say group's key.
''',
                    encoding="utf-8",
                )
            program = compile_source(
                "Use structured English.\nFrom Groups, use First and Second.\n",
                folder=root,
                name="main.english",
            )
        first, second = program.compiler.group_loop_specs
        self.assertIsNot(first.unit, second.unit)
        self.assertEqual(first.source_line, second.source_line)
        self.assertEqual(first.group_loop_line, second.group_loop_line)
        self.assertNotEqual(first.group_loop_header, second.group_loop_header)


if __name__ == "__main__":
    unittest.main()
