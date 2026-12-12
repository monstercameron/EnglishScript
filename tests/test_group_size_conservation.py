import unittest

from englishscript.compiler import prove_source


def grouped_source(records=(), body="    Add the number of items in group's items to total count.\n", after=""):
    setup = ""
    names = ("first visit", "second visit", "third visit", "fourth visit", "fifth visit")
    for name, place in zip(names, records):
        setup += f'  Let {name} be a visit whose place is "{place}".\n'
        setup += f"  Add {name} to logbook.\n"
    return (
        "Use structured English.\n"
        "A visit is a record with a place (text).\n"
        "When the program starts:\n"
        "  Let logbook be an empty list of visits.\n"
        + setup
        + "  Let total count be 0.\n"
        + "  For each group of logbook grouped by place:\n"
        + body
        + after
        + "  In every case, total count is the number of items in logbook.\n"
    )


def count_claim(source):
    results, _, _ = prove_source(source)
    return next(result for result in results if result.line and "total count is" in result.line.text)


class GroupSizeConservationTests(unittest.TestCase):
    def test_empty_source_proves_zero_group_count(self):
        self.assertEqual(count_claim(grouped_source()).status, "holds")

    def test_duplicate_group_keys_prove_all_items_are_counted(self):
        claim = count_claim(grouped_source(("North", "North", "South", "North")))
        self.assertEqual(claim.status, "holds")

    def test_mutating_group_members_before_count_blocks_proof(self):
        body = (
            "    Remove the first item from group's items.\n"
            "    Add the number of items in group's items to total count.\n"
        )
        self.assertNotEqual(count_claim(grouped_source(("North", "North"), body)).status, "holds")

    def test_mutating_source_after_grouping_blocks_final_equality(self):
        after = "  Remove the first item from logbook.\n"
        self.assertNotEqual(count_claim(grouped_source(("North", "South"), after=after)).status, "holds")


if __name__ == "__main__":
    unittest.main()
