import unittest
from unittest.mock import patch

from englishscript import EnglishError, _group_loops, compile_source
from englishscript.compiler import prove_source


def group_program(claim):
    return f'''Use structured English.
A visit is a record with a place (text) and a region (text).
When the program starts:
  Let logbook be an empty list of visits.
  Let first visit be a visit whose place is "North" and whose region is "East".
  Let second visit be a visit whose place is "South" and whose region is "West".
  Add first visit to logbook.
  Add second visit to logbook.
  For each group of logbook grouped by place:
    {claim}
    Say group's key.
'''


class GroupKeyProofTests(unittest.TestCase):
    statement = "In every case, for every visit in group's items, the place of visit is group's key."

    def test_each_group_member_has_the_grouping_key(self):
        source = group_program(self.statement)

        program = compile_source(source)
        output = []
        program.run(out=output.append)
        results, _, compiler = prove_source(source)
        claim = next(result for result in results if result.line and "for every visit" in result.line.text)

        self.assertEqual(len(compiler.group_loop_specs), 1)
        self.assertEqual(claim.status, "holds")
        self.assertEqual(output, ["North", "South"])

    def test_claim_about_a_different_field_is_not_proved(self):
        source = group_program(
            "In every case, for every visit in group's items, the region of visit is group's key."
        )

        results, _, _ = prove_source(source)

        self.assertFalse(any(
            result.status == "holds" and result.line and "for every visit" in result.line.text
            for result in results
        ))
        with self.assertRaisesRegex(EnglishError, "can't tell what holds inside or after this loop"):
            compile_source(source)

    def test_changed_lowering_field_cannot_reuse_group_key_proof(self):
        source = group_program(self.statement)
        original_lower = _group_loops.lower

        def group_by_region(source_text, declarations="", group_witnesses=None, namespace=""):
            lowered = original_lower(source_text, declarations, group_witnesses, namespace)
            spec = group_witnesses[0]
            key_name = spec.generated_names[4]
            record_name = spec.generated_names[3]
            assignment = f"Let {key_name} be the {record_name}'s {spec.field}."
            changed = f"Let {key_name} be the {record_name}'s region."
            self.assertIn(assignment, lowered)
            return lowered.replace(assignment, changed, 1)

        with patch.object(_group_loops, "lower", side_effect=group_by_region):
            results, _, _ = prove_source(source)

        self.assertFalse(any(
            result.status == "holds" and result.line and "for every visit" in result.line.text
            for result in results
        ))


if __name__ == "__main__":
    unittest.main()
