import unittest

from englishscript.compiler import compile_source, prove_source
from tests.test_group_size_conservation import grouped_source


class GroupProofCompositionTests(unittest.TestCase):
    def test_nonempty_membership_display_and_aggregate_compose(self):
        body = (
            "    In every case, the number of items in group's items is at least 1.\n"
            "    In every case, for every visit in group's items, the place of visit is group's key.\n"
            "    Say group's key.\n"
            "    Add the number of items in group's items to total count.\n"
        )
        source = grouped_source(("North", "South", "North", "West"), body)
        results, _, _ = prove_source(source)
        holds = [result for result in results if result.status == "holds"]
        self.assertEqual(len(holds), 3)
        self.assertTrue(any("at least 1" in result.line.text for result in holds if result.line))
        self.assertTrue(any("for every visit" in result.line.text for result in holds if result.line))
        aggregate = next(result for result in results if result.line and "total count is" in result.line.text)
        self.assertEqual(aggregate.status, "holds")

        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["North", "South", "West"])

    def test_mutating_members_before_accumulation_still_blocks_combined_proof(self):
        body = (
            "    Remove the first item from group's items.\n"
            "    In every case, the number of items in group's items is at least 1.\n"
            "    In every case, for every visit in group's items, the place of visit is group's key.\n"
            "    Add the number of items in group's items to total count.\n"
        )
        results, _, _ = prove_source(grouped_source(("North", "South"), body))
        aggregate = next(result for result in results if result.line and "total count is" in result.line.text)
        self.assertNotEqual(aggregate.status, "holds")
        membership = [result for result in results if result.line and "for every visit" in result.line.text]
        self.assertFalse(any(result.status == "holds" for result in membership))


if __name__ == "__main__":
    unittest.main()
