import re
import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._layer_forms import Expansion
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
        with self.assertRaisesRegex(EnglishError, "can't follow every item in that collection"):
            compile_source(source)

    def test_changed_lowering_field_cannot_reuse_group_key_proof(self):
        source = group_program(self.statement)
        original_parse = Expansion.parse
        altered = []

        def group_by_region(expansion, texts, trigger):
            changed = [re.sub(r"(Let esgroup\d+key be the esgroup\d+record's )\w+\.", r"\1region.", text)
                       for text in texts]
            altered.extend(text for text in changed if text not in texts)
            return original_parse(expansion, changed, trigger)

        with patch.object(Expansion, "parse", group_by_region):
            results, _, _ = prove_source(source)

        self.assertTrue(altered)
        self.assertFalse(any(
            result.status == "holds" and result.line and "for every visit" in result.line.text
            for result in results
        ))


if __name__ == "__main__":
    unittest.main()
