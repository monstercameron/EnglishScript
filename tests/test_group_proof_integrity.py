import unittest
from dataclasses import replace
from unittest.mock import patch

from englishscript import _group_loops
from englishscript.compiler import Compiler, prove_source


def grouped_source():
    return '''Use structured English.
A visit is a record with a place (text).
When the program starts:
  Let logbook be an empty list of visits.
  Let first visit be a visit whose place is "North".
  Add first visit to logbook.
  For each group of logbook grouped by place:
    In every case, the number of items in group's items is at least 1.
'''


def has_holding_group_claim(results):
    return any(
        result.status == "holds"
        and result.line is not None
        and "number of items in" in result.line.text
        for result in results
    )


class GroupProofAdversarialTests(unittest.TestCase):
    def test_changed_group_key_lowering_does_not_reuse_stale_witness(self):
        original_lower = _group_loops.lower

        def alter_key(source, declarations="", group_witnesses=None, namespace=""):
            lowered = original_lower(source, declarations, group_witnesses, namespace)
            spec = group_witnesses[0]
            key_name = spec.generated_names[4]
            record_name = spec.generated_names[3]
            original_assignment = f"Let {key_name} be the {record_name}'s {spec.field}."
            changed_assignment = f'Let {key_name} be "North".'
            self.assertIn(original_assignment, lowered)
            return lowered.replace(original_assignment, changed_assignment, 1)

        with patch.object(_group_loops, "lower", side_effect=alter_key):
            results, _, _ = prove_source(grouped_source())

        self.assertFalse(has_holding_group_claim(results))

    def test_foreign_unit_metadata_collision_does_not_authorize_group_proof(self):
        original_check = Compiler.check_promises

        def collide_unit(compiler, steps, *args, **kwargs):
            specs = compiler.group_loop_specs
            self.assertEqual(len(specs), 1)
            compiler.group_loop_specs = (replace(specs[0], unit=object()),)
            return original_check(compiler, steps, *args, **kwargs)

        with patch.object(Compiler, "check_promises", collide_unit):
            results, _, _ = prove_source(grouped_source())

        self.assertFalse(has_holding_group_claim(results))

    def test_altered_key_metadata_does_not_reuse_stale_witness(self):
        original_check = Compiler.check_promises

        def alter_key_metadata(compiler, steps, *args, **kwargs):
            specs = compiler.group_loop_specs
            self.assertEqual(len(specs), 1)
            spec = specs[0]
            key_name = spec.generated_names[4]
            record_name = spec.generated_names[3]
            original_assignment = f"Let {key_name} be the {record_name}'s {spec.field}."
            changed_assignment = f'Let {key_name} be "North".'
            changed_body = tuple(text.replace(original_assignment, changed_assignment)
                                 for text in spec.source_loop_body)
            self.assertNotEqual(changed_body, spec.source_loop_body)
            compiler.group_loop_specs = (replace(spec, source_loop_body=changed_body),)
            return original_check(compiler, steps, *args, **kwargs)

        with patch.object(Compiler, "check_promises", alter_key_metadata):
            results, _, _ = prove_source(grouped_source())

        self.assertFalse(has_holding_group_claim(results))


if __name__ == "__main__":
    unittest.main()
