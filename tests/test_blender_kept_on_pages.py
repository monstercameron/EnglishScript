"""A page built with --build-web keeps the values and adjectives of "Keep" in step, as a run does."""

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.lexer import EnglishError
from englishscript.web_targets import build_web_app

JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
ENGINE = shutil.which("node") or (str(JSC) if JSC.exists() else None)
PAGE = '''Use the page library.
There is a heading called Banner whose wording is "".
A crate has some goods (list of text), a weight (number), a size (number) and a word (text).
A crate can be full.
A crate can be checked.
There is a crate called Pine whose weight is 1, whose size is 0 and whose word is "".
There is a crate called Oak whose weight is 1, whose size is 0 and whose word is "".
%s
There is a button called Change whose label is "Go".
There is a button called Show whose label is "Show".
Whenever Change is pressed:
  %s
Whenever Show is pressed:
  %s
'''
SIZES = 'Set Banner\'s wording to "{Pine\'s size} {Oak\'s size}".'
FULL = 'If Pine is full, set Banner\'s wording to "full".\n  Otherwise, set Banner\'s wording to "not full".'
HEAVY, FILLED = "Set Pine's weight to 5.", 'Add "a" to Pine\'s goods.'
CASES = {
    "Keep each crate's size as the number of items in its goods.": (FILLED, SIZES, "1 0"),
    "Keep each crate's size as its weight * 2.": (HEAVY, SIZES, "10 2"),
    "Keep each crate's size as the crate's weight * 2.": (HEAVY, SIZES, "10 2"),
    "Keep Pine's size as Pine's weight * 2.": (HEAVY, SIZES, "10 0"),
    "Keep Oak's size as Pine's weight + 1.": (HEAVY, SIZES, "0 6"),
    "Keep each crate full when its weight is more than 2.": (HEAVY, FULL, "full"),
    "Keep each crate full when it is checked.": ("Now Pine is checked.", FULL, "full"),
    "Keep each crate full unless its weight is less than 2.": (HEAVY, FULL, "full"),
    "Keep Pine full when Pine's weight + 1 is 6.": (HEAVY, FULL, "full"),
    "Keep Pine full when the number of items in Pine's goods is at least 1.": (FILLED, FULL, "full"),
    "Keep Pine full when Pine's weight is 5 and Oak's weight is 1.": (HEAVY, FULL, "full"),
    "Keep Pine full when Pine is not checked.": ("Now Pine is checked.", FULL, "not full"),
    'Keep Pine full when Pine\'s word is "salt and rye".': ('Set Pine\'s word to "salt and rye".', FULL, "full"),
}
PRESS = '''
const show = typeof print === "function" ? print : console.log;
(async () => {
  const world = boot();
  for (const name of ["change", "show"]) {
    const button = world.resolveTarget(name);
    await world.event(() => world.act(button, "pressed", () => world.setMark(button, "pressed", true)));
  }
  show(world.getField(world.resolveTarget("banner"), "wording"));
})().catch((problem) => show("failed: " + problem));
'''


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class KeptOnPages(unittest.TestCase):
    def test_programs(self):
        for keep, (change, show, expected) in CASES.items():
            with self.subTest(keep), tempfile.TemporaryDirectory() as folder:
                page = build_web_app(PAGE % (keep, change, show)).files["app.js"].decode()
                script = Path(folder, "page.js")
                script.write_text(re.sub(r"(?m)^export ", "", page) + PRESS)
                ran = subprocess.run([ENGINE, str(script)], capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual((ran.stdout.strip(), ran.stderr), (expected, ""))


class WhatAPageWouldDrop(unittest.TestCase):
    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message):
            build_web_app(source)

    def test_a_reaction_to_what_the_program_changes(self):
        for watched in ("a crate's weight changes", "Pine's weight changes", "a crate becomes full", "Pine becomes full"):
            with self.subTest(watched):
                reaction = f"Whenever {watched}:\n  Set Oak's size to 9."
                self.refused(PAGE % (reaction, HEAVY, SIZES), "only when a person presses")

    def test_a_settled_block(self):
        self.refused(PAGE % ("Whenever everything has settled:\n  Set Oak's size to Pine's weight + 4.", HEAVY, SIZES),
                     "doesn't carry out")

    def test_the_parts_of_a_thing(self):
        row = '''Use the page library.
A counter is a kind of panel.
A counter has a count (number).
Inside each counter:
  There is a note called Display whose wording is "".
  There is a button called Ping whose label is "Ping".
%sThere is a counter called One whose count is 0.
'''
        self.refused(row % "  Whenever Ping is pressed:\n    Add 1 to its count.\n", "outside every")
        self.refused(row % '  Keep Display\'s wording as "{its count}".\n', "the parts of something")

    def test_a_page_with_nothing_to_press_shows_what_the_run_did(self):
        shown = build_web_app('''A crate has a weight (number).
There is a crate called Pine whose weight is 1.
Whenever a crate's weight changes:
  Say "now {the crate's weight}".
Set Pine's weight to 5.
''').files["index.html"].decode()
        self.assertIn("now 5", shown)


if __name__ == "__main__":
    unittest.main()
