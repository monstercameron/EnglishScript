import unittest
from pathlib import Path

from englishscript import compile_file, lint
from englishscript.libraries import page

ROOT = Path(__file__).resolve().parent.parent


class PlaygroundPositions(unittest.TestCase):
    def test_playground_reports_unicode_and_emoji_character_positions(self):
        world = compile_file(ROOT / "site" / "main.english").run(out=lambda *_: None)
        page.navigate(world, "/playground")
        for sample in ('Say "é" then dragon.', 'Say "😀" then dragon.'):
            problems = lint(sample)
            self.assertTrue(problems)
            page.type_in(world, "Play Editor", sample)
            page.press(world, "Play Check Button")
            report = page.element(world, "Play Output").node.textContent
            self.assertIn("dragon", report)
            self.assertIn("^", report)


if __name__ == "__main__":
    unittest.main()
