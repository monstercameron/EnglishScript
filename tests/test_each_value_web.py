import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.web_targets import build_web_app


SOURCE = '''EnglishScript 1.25.
Use the page library.
There is a heading called Page whose wording is "Start".
Let scores be a list of 1, 2, 2 and 3.
At "/":
  Set Page's wording to "Home".
At "/results":
  Let doubled be {x * 2 for x ∈ scores}.
  Let high be {x for x ∈ {y for y ∈ scores} | x > 1}.
  Let squares be Σ (x * x for x ∈ scores | x > 1).
  Let grown be ∏ (x + 1 for x ∈ scores).
  Set Page's wording to "{the number of items in doubled} {the number of items in high} {squares} {grown}".
'''


class EachValueWebTests(unittest.TestCase):
    def test_a_browser_build_gathers_the_same_values(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node.js is not installed")
        with tempfile.TemporaryDirectory() as folder:
            module = Path(folder) / "app.mjs"
            module.write_bytes(build_web_app(SOURCE).files["app.js"])
            run = subprocess.run(
                [node, "--input-type=module", "-e", (
                    "import {pathToFileURL} from 'node:url';"
                    "const app=await import(pathToFileURL(process.argv[1]));"
                    "const world=app.boot();"
                    "await world.navigate('/results', false);"
                    "console.log(world.getField(world.resolveTarget('page'),'wording'));"
                ), str(module)],
                capture_output=True, text=True, timeout=30,
            )
        self.assertEqual((run.stdout.strip(), run.stderr), ("3 2 17 72", ""))


if __name__ == "__main__":
    unittest.main()
