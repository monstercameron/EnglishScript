import unittest

from englishscript import EnglishError, compile_source
from englishscript.compiler import prove_source


def group_program(body):
    return f'''Use structured English.
A visit is a record with a place (text).
When the program starts:
  Let logbook be an empty list of visits.
  Let first visit be a visit whose place is "North".
  Add first visit to logbook.
  For each group of logbook grouped by place:
{body}
'''


def conservation_program(group_body):
    return f'''Use structured English.
A visit is a record with a place (text).
When the program starts:
  Let logbook be an empty list of visits.
  Let first visit be a visit whose place is "North".
  Let second visit be a visit whose place is "South".
  Add first visit to logbook.
  Add second visit to logbook.
  Let total count be 0.
  For each group of logbook grouped by place:
{group_body}
  In every case, total count is the number of items in logbook.
'''


class GroupProofTests(unittest.TestCase):
    def test_group_specs_do_not_create_standalone_proof_results(self):
        results, _, compiler = prove_source(group_program("    Say group's key.\n"))

        self.assertEqual(len(compiler.group_loop_specs), 1)
        self.assertEqual(results, [])

    def test_group_membership_promise_is_proved_from_checked_lowering(self):
        source = group_program(
            "    In every case, the number of items in group's items is at least 1.\n"
            "    Say group's key.\n"
        )

        program = compile_source(source)
        output = []
        program.run(out=output.append)
        results, _, compiler = prove_source(source)

        self.assertEqual(len(compiler.group_loop_specs), 1)
        self.assertEqual(output, ["North"])
        claim = next(result for result in results if result.line and "In every case" in result.line.text)
        self.assertEqual(claim.status, "holds")

    def test_pure_local_and_display_after_nonempty_promise_compile(self):
        source = group_program(
            "    In every case, the number of items in group's items is at least 1.\n"
            "    Let group label be group's key.\n"
            "    Say group label.\n"
        )

        program = compile_source(source)
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["North"])

    def test_mutation_after_nonempty_promise_keeps_loop_unknown(self):
        source = group_program(
            "    In every case, the number of items in group's items is at least 1.\n"
            "    Remove the first item from group's items.\n"
        )

        with self.assertRaisesRegex(EnglishError, 'I can.t tell what holds inside or after this loop'):
            compile_source(source)

    def test_group_name_imitation_without_a_group_spec_is_not_proved(self):
        source = '''Use structured English.
Let esgroup1items be an empty list of numbers.
Let keys be an empty list of numbers.
For each esgroup1key in keys:
  In every case, the number of items in esgroup1items is at least 1.
'''

        results, _, compiler = prove_source(source)

        self.assertEqual(compiler.group_loop_specs, ())
        self.assertFalse(any(result.status == "holds" for result in results))

    def test_mutating_group_items_before_the_promise_is_not_proved(self):
        source = group_program(
            "    Remove the first item from group's items.\n"
            "    In every case, the number of items in group's items is at least 1.\n"
        )

        results, _, _ = prove_source(source)

        self.assertFalse(any(
            result.status == "holds" and result.line and "In every case" in result.line.text
            for result in results
        ))

    def test_entry_promise_is_proved_before_later_group_mutation(self):
        source = group_program(
            "    In every case, the number of items in group's items is at least 1.\n"
            "    Remove the first item from group's items.\n"
        )

        results, _, _ = prove_source(source)

        claim = next(result for result in results if result.line and "In every case" in result.line.text)
        self.assertEqual(claim.status, "holds")
        self.assertTrue(any(result.status == "unknown" for result in results))

    def test_branch_containing_group_membership_promise_is_not_proved(self):
        source = group_program(
            "    If group's key is \"North\":\n"
            "      In every case, the number of items in group's items is at least 1.\n"
        )

        results, _, _ = prove_source(source)

        self.assertFalse(any(
            result.status == "holds" and result.line and "In every case" in result.line.text
            for result in results
        ))

    def test_unmodified_group_sizes_prove_conservation(self):
        source = conservation_program(
            "    Add the number of items in group's items to total count.\n"
        )

        results, _, _ = prove_source(source)

        claim = next(result for result in results if result.line and "total count is" in result.line.text)
        self.assertEqual(claim.status, "holds")

    def test_nonconserving_group_aggregate_is_not_proved(self):
        source = conservation_program("    Add 1 to total count.\n")

        results, _, _ = prove_source(source)

        claim = next(result for result in results if result.line and "total count is" in result.line.text)
        self.assertEqual(claim.status, "unknown")

    def test_mutating_group_membership_blocks_conservation_proof(self):
        source = conservation_program(
            "    Remove the first item from group's items.\n"
            "    Add the number of items in group's items to total count.\n"
        )

        results, _, _ = prove_source(source)

        claim = next(result for result in results if result.line and "total count is" in result.line.text)
        self.assertNotEqual(claim.status, "holds")

    def test_call_result_written_to_group_items_blocks_nonempty_proof(self):
        source = '''Use structured English.
A visit is a record with a place (text).
To empty a bucket (list of visits), giving (list of visits):
  The answer is an empty list of visits.
When the program starts:
  Let logbook be an empty list of visits.
  Let first visit be a visit whose place is "North".
  Add first visit to logbook.
  For each group of logbook grouped by place:
    Empty group's items and let group's items be the result.
    In every case, the number of items in group's items is at least 1.
'''

        results, _, _ = prove_source(source)

        self.assertFalse(any(
            result.status == "holds" and result.line and "In every case" in result.line.text
            for result in results
        ))


if __name__ == "__main__":
    unittest.main()
