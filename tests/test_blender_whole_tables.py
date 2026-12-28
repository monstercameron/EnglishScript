import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.compiler import prove_source

CROPS = '''A crop is one of tomato, basil or cactus.
A house is one of warm or cold.
The thirsts give a lowest (number) and a dose (number) for a plant (crop):
  tomato gives 40 and 30.
  basil gives 50 and 20.
  cactus gives 10 and 10.
'''
HEATS = '''The heats give a degree (number) for a plant (crop) at a house (house):
  tomato at warm gives 24.
  tomato at cold gives 18.
  basil at warm gives 22.
  basil at cold gives 17.
  cactus at warm gives 30.
  cactus at cold gives 15.
'''
BEDS = '''A bed has a crop (crop) and a moisture (number).
There is a bed called North whose crop is basil and whose moisture is 12.
A bed is dry when its moisture is less than the lowest of the thirsts for its crop.
'''
FERN = CROPS.replace("tomato, basil or cactus", "tomato, basil, cactus or fern")


def said(source, **options):
    out = []
    compile_source(source, **options).run(out=out.append)
    return out


class WholeTables(unittest.TestCase):
    def refused(self, source, *parts, **options):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source, **options)
        for part in parts:
            self.assertIn(part, caught.exception.render())
        return caught.exception

    def test_a_definition_a_loop_and_a_rule_use_it_without_a_check(self):
        source = CROPS + HEATS + BEDS + ('For each dry bed:\n  Say "{the dose of the thirsts for the bed\'s crop}".\n'
                                         'Let houses be a list of warm, cold.\nFor each house in houses:\n'
                                         "  Say the degree of the heats for North's crop at the house.\n"
                                         "Let row be the thirsts for North's crop.\nSay row's dose.\n"
                                         "In every case, the dose of the thirsts for North's crop is at least 10.\n"
                                         'Example "dry":\n  Expect North to be dry.\n')
        self.assertEqual(said(source), ["20", "22", "17", "20"])
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds"])
        self.assertFalse(compile_source(source).test_report().failed)

    def test_a_check_that_was_written_is_still_allowed(self):
        source = CROPS + ('Let plan be the thirsts for cactus.\nIf plan is not nothing:\n  Say plan\'s dose.\n'
                          "Say the dose of the thirsts for basil or else 0.\n"
                          "Say the plan's lowest or else 0.\n")
        self.assertEqual(said(source), ["10", "20", "10"])

    def test_a_missing_row_is_named_at_the_table(self):
        error = self.refused(FERN + BEDS, 'The table "thirsts" has no row for fern', "on line 9")
        self.assertEqual(error.line.number, 3)
        self.refused(CROPS + HEATS.replace("  basil at cold gives 17.\n", "") + BEDS
                     + "Say the degree of the heats for basil at cold + 1.\n", "no row for basil at cold")

    def test_a_missing_row_that_is_checked_for_is_fine(self):
        source = FERN + ('To look after a plant (crop):\n  Let row be the thirsts for the plant.\n'
                         '  If row is nothing:\n    Fail because "no row".\n  Say row\'s dose.\n'
                         'Try:\n  Look after fern.\nIf that fails:\n  Say "{the problem}"\n'
                         "Say the dose of the thirsts for fern or else 0.\n")
        self.assertEqual(said(source), ["no row", "0"])

    def test_a_table_with_few_rows_is_refused_where_it_is_used(self):
        sparse = CROPS.replace("  basil gives 50 and 20.\n  cactus gives 10 and 10.\n", "")
        error = self.refused(sparse + BEDS, "may be nothing")
        self.assertEqual(error.line.number, 7)

    def test_across_chapters(self):
        with tempfile.TemporaryDirectory() as folder:
            def chapter(crops):
                Path(folder, "garden.english").write_text(crops, encoding="utf-8")
            use = 'Use the garden chapter.\n' + BEDS + "Say the dose of the thirsts for North's crop.\n"
            chapter(CROPS)
            self.assertEqual(said(use, folder=Path(folder)), ["20"])
            chapter(FERN)
            error = self.refused(use, "no row for fern", "garden.english", folder=Path(folder))
            self.assertEqual(error.line.number, 3)


if __name__ == "__main__":
    unittest.main()
