import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main


class AnErrorNamesItsOwnFile(unittest.TestCase):
    def test_whichever_of_the_two_it_is_in(self):
        with tempfile.TemporaryDirectory() as folder:
            good, bad = Path(folder, "good.english"), Path(folder, "bad.english")
            good.write_text("Let x be 1.\nSay x.\n")
            bad.write_text("Say 1.\nSay y.\n")
            for tool in ("--diff", "--connect"):
                for pair in ((good, bad), (bad, good)):
                    with self.subTest(tool, first=pair[0].name):
                        said = io.StringIO()
                        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                            self.assertEqual(main([tool, *map(str, pair)]), 1)
                        self.assertIn("bad.english, line 2", said.getvalue())
                        self.assertNotIn("good.english", said.getvalue())


if __name__ == "__main__":
    unittest.main()
