import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript._completion import complete
from englishscript.__main__ import main
from tests.test_blender_thing_tables import HEIST
from tests.test_server import Editor

HEADING = "There are goblins"
ROW = "Nib has 0"
MEANS = 'reads as "There is a goblin called Nib whose loot is 0 and whose nap duration is 3 seconds."'


class ToolsOnATable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "goblins.english"
        self.path.write_text(HEIST, encoding="utf-8")

    def command(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = main([str(self.path), *args])
        self.assertEqual(status, 0, out.getvalue())
        return out.getvalue()

    def number_of(self, text):
        return str(next(n for n, line in enumerate(HEIST.splitlines(), 1) if text in line))

    def test_read_at_reads_the_heading_and_a_row(self):
        heading = self.command("--read-at", self.number_of(HEADING))
        self.assertRegex(heading, r"loot\s+is the property “loot” of goblin")
        self.assertNotIn("no reader said how", heading)
        row = self.command("--read-at", self.number_of(ROW))
        self.assertRegex(row, r"Nib\s+is declared here")
        self.assertRegex(row, r"3 seconds\s+is a value · time")

    def test_explain_says_what_a_row_means(self):
        self.assertIn(MEANS, self.command("--explain"))

    def test_hover_on_the_heading_and_on_a_row(self):
        editor = Editor()
        uri = editor.open(HEIST, self.path.as_uri())
        for needle, inside, said in ((HEADING, 11, "**goblin**: a kind"), ("loot and a nap", 1, "**loot**: a property"),
                                     (ROW, 1, "How this sentence was read")):
            found = editor.request("textDocument/hover", editor.place(uri, needle, inside))
            self.assertIn(said, found["contents"]["value"], needle)

    def test_completion_on_the_heading_and_on_a_row(self):
        editor = Editor()
        uri = editor.open(HEIST, self.path.as_uri())
        for needle, inside in (("There are goblins with", 10), ("with a loot", 7), (ROW, 8)):
            found = editor.request("textDocument/completion", editor.place(uri, needle, inside))
            self.assertIn("loot", [entry["label"] for entry in found], needle)
        row = self.number_of(ROW)
        half_written = HEIST.replace("  Nib has 0 and 3 seconds.\n", "  Nib has \n")
        self.assertIsNone(complete(half_written, int(row)).get("error"))
        after = HEIST + "Say Nib's \n"
        found = complete(after, after.count("\n"))
        self.assertEqual({entry["text"] for entry in found["suggestions"] if entry["kind"] == "name"},
                         {"name", "loot", "nap duration", "friend"})


if __name__ == "__main__":
    unittest.main()
