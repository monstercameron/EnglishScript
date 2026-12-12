import unittest
from pathlib import Path

from englishscript import compile_file
from englishscript.libraries import page


ROOT = Path(__file__).resolve().parent.parent


def select_option(world, wording):
    option = next(
        item for item in world.things.get("option", ())
        if not item.removed and item.fields.get("wording") == wording
    )
    page.pick(world, option)


def open_lab():
    program = compile_file(ROOT / "site" / "main.english")
    world = program.run(out=lambda *_: None)
    page.navigate(world, "/playground")
    select_option(world, "Live Discount Revision Lab")
    return world


class RevisionLaboratoryTests(unittest.TestCase):
    def setUp(self):
        self.old_store = dict(page.STORE)
        page.STORE.clear()

    def tearDown(self):
        page.STORE.clear()
        page.STORE.update(self.old_store)

    def test_playground_bundles_candidate_fixtures_outside_passing_examples(self):
        import sys
        from unittest.mock import patch
        with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
            import build_site

        self.assertTrue(any(example[0] == "revision_lab" for example in build_site.EXAMPLES))
        example_ids = {example[0] for example in build_site.EXAMPLES}
        self.assertNotIn("aggressive", example_ids)
        self.assertNotIn("negative", example_ids)
        self.assertNotIn("fixed", example_ids)
        sources = build_site.site_extra_files()
        for fixture in (
            "site/revision_lab/rejected/aggressive.english",
            "site/revision_lab/rejected/negative.english",
            "site/revision_lab/rejected/fixed.english",
        ):
            with self.subTest(fixture=fixture):
                self.assertIn(fixture, sources)
                self.assertEqual(sources[fixture], (ROOT / fixture).read_text(encoding="utf-8").replace("\r\n", "\n"))

    def test_live_lab_runs_two_proved_rewrites_and_restores_the_original(self):
        world = open_lab()
        page.press(world, "Play Run Button")

        output = page.element(world, "Play Output").node.textContent
        self.assertEqual(page.element(world, "Play Status").node.textContent, "ok")
        self.assertIn("The summer rates are active as revision 2.", output)
        self.assertIn("On a $600 purchase, the summer discount is $120.", output)
        self.assertIn("The capped rates are active as revision 3.", output)
        self.assertIn("On a $600 purchase, the capped discount is $50.", output)
        self.assertIn("After restoration, the active revision is 1.", output)
        self.assertIn("After restoration, the discount on a $600 purchase is $60.", output)

    def test_each_rejected_candidate_runs_through_the_real_compiler(self):
        candidates = (
            ("Try a 30% discount", "the answer is $0.3"),
            ("Try a negative discount", "the answer is -$5"),
            ("Try a fixed $50 discount", "the answer is $50"),
        )
        for label, witness in candidates:
            with self.subTest(candidate=label):
                world = open_lab()
                select_option(world, label)
                page.press(world, "Play Candidate Run Button")

                output = page.element(world, "Play Output").node.textContent
                source = page.element(world, "Play Editor").node.value
                self.assertEqual(page.element(world, "Play Status").node.textContent, "refused")
                self.assertIn("This doesn't hold by the end in every case", output)
                self.assertIn(witness, output)
                self.assertIn("A revision called playground candidate", source)
                self.assertIn(source_fragment(label), source)

    def test_candidate_body_is_editable_and_the_visible_source_is_the_program_that_runs(self):
        world = open_lab()
        select_option(world, "Try a 30% discount")
        page.type_in(world, "Candidate Draft", "  The answer is 15% of the purchase.")
        page.press(world, "Play Candidate Run Button")

        output = page.element(world, "Play Output").node.textContent
        source = page.element(world, "Play Editor").node.value
        self.assertEqual(page.element(world, "Play Status").node.textContent, "ok")
        self.assertIn("With revision 4, the discount on $600 is $90.", output)
        self.assertIn("After restoring, revision 1 gives a discount of $60 on $600.", output)
        self.assertIn("  The answer is 15% of the purchase.", source)
        self.assertTrue(source.rstrip().endswith(
            'Say "After restoring, revision {the later revision} gives a discount of {the later discount} on $600."'
        ))


def source_fragment(label):
    return {
        "Try a 30% discount": "The answer is 30% of the purchase.",
        "Try a negative discount": "The answer is -$5.",
        "Try a fixed $50 discount": "The answer is $50.",
    }[label]


if __name__ == "__main__":
    unittest.main()
