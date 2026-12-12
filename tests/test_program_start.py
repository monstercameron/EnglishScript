import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source


class ProgramStartTests(unittest.TestCase):
    def test_entry_start_runs_after_top_level_setup_but_import_start_does_not(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            sales = folder / "sales"
            sales.mkdir()
            (sales / "billing.english").write_text(
                'Use structured English.\n'
                'When the program starts:\n'
                '  Say "billing started".\n',
                encoding="utf-8",
            )
            entry = folder / "entry.english"
            entry.write_text(
                'Use structured English.\n'
                'From Sales, use Billing.\n'
                'Say "setup before".\n'
                'When the program starts:\n'
                '  Say "entry started".\n'
                'Say "setup after".\n',
                encoding="utf-8",
            )

            output = []
            compile_file(entry).run(out=output.append)

            self.assertEqual(output, ["setup before", "setup after", "entry started"])

    def test_entry_start_runs_when_file_is_selected_directly(self):
        with tempfile.TemporaryDirectory() as temporary:
            entry = Path(temporary) / "entry.english"
            entry.write_text(
                'Use structured English.\n'
                'When the program starts:\n'
                '  Say "direct entry".\n',
                encoding="utf-8",
            )

            output = []
            compile_file(entry).run(out=output.append)

            self.assertEqual(output, ["direct entry"])

    def test_example_can_observe_startup_state(self):
        program = compile_source('''Use structured English.
Let startup count be 0.
When the program starts:
  Add 1 to startup count.
Example "Startup ran":
  Expect startup count to be 1.
''')

        self.assertEqual(program.test(), [])
        outcomes = {title: [case.held for case in cases]
                    for (_, title), cases in program.test_examples().items()}
        self.assertEqual(outcomes, {"Startup ran": [True]})

    def test_startup_block_must_be_nonempty_top_level_and_unique(self):
        invalid = (
            'When the program starts:\n',
            'To begin:\n  When the program starts:\n    Say "nested".\n',
            'When the program starts:\n  Say "first".\n'
            'When the program starts:\n  Say "second".\n',
        )
        for source in invalid:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source('Use structured English.\n' + source)


if __name__ == "__main__":
    unittest.main()
