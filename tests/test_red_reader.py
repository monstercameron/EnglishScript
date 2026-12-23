import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import lint
from englishscript.libraries import page

RED = Path(__file__).resolve().parents[1] / "docs" / "red"


class RedReader(unittest.IsolatedAsyncioTestCase):
    async def open(self, chapters, memory=None):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.addCleanup(os.chdir, os.getcwd())
        shutil.copy(RED / "reader.english", folder)
        (folder / "chapters.json").write_text(json.dumps(list(chapters)), encoding="utf-8")
        for name, text in chapters.items():
            if text is not None:
                (folder / name).write_text(text, encoding="utf-8")
        self.sent = []
        js = types.SimpleNamespace(redReader=self.sent.append)
        spec = importlib.util.spec_from_file_location("reader_bridge", RED / "bridge.py")
        self.bridge = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"js": js}):
            spec.loader.exec_module(self.bridge)
        await self.bridge.open_reader(str(folder), json.dumps(memory or {}))
        self.reader = self.bridge.reader

    def field(self, name, field="wording"):
        return page.element(self.reader, name).thing.fields[field]

    def shown(self, name):
        return "hidden" not in page.element(self.reader, name).thing.marks

    def code(self):
        return [patch for text in self.sent for patch in json.loads(text) if patch[0] == "code"][-1]

    def things(self, kind):
        return {binding.thing.name: binding for binding in page._state(self.reader)["bound"].values()
                if binding.thing.kind == kind}

    def press(self, name):
        node = self.things("button")[name].node
        self.bridge.answer_reader(json.dumps({"event": "pressed", "id": node.id}))

    def pick(self, name):
        option = self.things("option")[name]
        menu = page.element(self.reader, "Picker").node
        self.bridge.answer_reader(json.dumps({"event": "picked", "id": menu.id, "value": str(option.thing.serial)}))

    def test_it_is_free_of_lint(self):
        self.assertEqual([problem.render() for problem in lint((RED / "reader.english").read_text(encoding="utf-8"), folder=RED)], [])

    async def test_the_chapters_are_the_manifest_and_the_page_chapters(self):
        await self.open({"main.english": "Say 1.\n", "town_map.english": "Say 2.\n"})
        options = [binding.thing for binding in page._state(self.reader)["bound"].values() if binding.thing.kind == "option"]
        self.assertEqual([option.fields["wording"] for option in options],
                         ["Main · main.english", "Town Map · town_map.english", "Panel · panel.english",
                          "Field Notes · field_notes.english", "Coach · coach.english",
                          "Reader · reader.english", "Companion Model · companion_model.english"])
        tabs = [binding.thing for binding in page._state(self.reader)["bound"].values() if binding.thing.kind == "button"
                and binding.thing.fields.get("panel") is self.reader.named["featured"]]
        self.assertEqual([(tab.name, tab.fields["label"]) for tab in tabs],
                         [("main.english", "Main"), ("coach.english", "Coach"), ("companion_model.english", "Dialogue AI")])
        self.assertEqual(self.field("Current"), "Main · main.english")
        self.assertIn("chosen", self.things("button")["main.english"].thing.marks)

    async def test_a_tab_or_the_menu_shows_its_chapter_and_marks_it(self):
        await self.open({"main.english": "Say 1.\n", "maps.english": 'Map "<b>"\n'})
        self.press("maps.english")
        self.assertEqual(self.field("Current"), "Maps · maps.english")
        self.assertEqual(self.code()[3], [[["text", "Map "], ["string", '"<b>"'], ["text", "\n"]]])
        self.assertEqual([name for name in ("main.english", "maps.english")
                          if "chosen" in self.things("button")[name].thing.marks], ["maps.english"])
        picked = [binding.thing.name for binding in page._state(self.reader)["bound"].values()
                  if "picked" in binding.thing.marks]
        self.assertEqual(picked, ["maps.english"])
        self.pick("main.english")
        self.assertEqual(self.field("Current"), "Main · main.english")
        self.assertEqual(self.field("Listing", "caption"), "Main, main.english")

    async def test_a_long_chapter_is_read_a_page_at_a_time(self):
        long = "".join(f"line {number}\n" for number in range(1, 302))
        await self.open({"main.english": long})
        self.assertEqual(self.field("Span"), "Lines 1–150 of 301")
        self.assertEqual((self.shown("Pages"), self.shown("Earlier"), self.shown("Later")), (True, False, True))
        combined = self.field("Listing")
        self.press("Later")
        self.assertEqual((self.field("Span"), self.field("Listing", "first line")), ("Lines 151–300 of 301", 151))
        self.assertEqual(self.code()[2], 151)
        combined += self.field("Listing")
        self.press("Later")
        self.assertEqual(self.field("Span"), "Lines 301–301 of 301")
        self.assertFalse(self.shown("Later"))
        combined += self.field("Listing")
        self.assertEqual(combined, long)
        self.press("Earlier")
        self.assertEqual(self.field("Span"), "Lines 151–300 of 301")

    async def test_a_short_chapter_has_no_pages_to_turn(self):
        await self.open({"main.english": "Say 1.\n"})
        self.assertFalse(self.shown("Pages"))

    async def test_a_chapter_that_cannot_be_read_says_so(self):
        await self.open({"main.english": "Say 1.\n", "maps.english": None})
        self.press("maps.english")
        self.assertEqual(self.field("Trouble"), "Could not read maps.english.")
        self.assertEqual(self.field("Listing"), "")
        self.press("main.english")
        self.assertEqual(self.field("Trouble"), "")

    async def test_the_chapter_last_read_is_remembered(self):
        await self.open({"main.english": "Say 1.\n", "maps.english": "Say 2.\n"})
        self.press("maps.english")
        keeps = [patch for text in self.sent for patch in json.loads(text) if patch[0] == "keep"]
        self.assertEqual(keeps[-1], ["keep", "red source chapter", "maps.english"])
        await self.open({"main.english": "Say 1.\n", "maps.english": "Say 2.\n"}, {"red source chapter": "maps.english"})
        self.assertEqual(self.field("Current"), "Maps · maps.english")

    async def test_the_language_s_words_are_picked_out(self):
        source = ('The base stats are health and speed, in that order:\n  "Nidoran" has 46 and 50.\n'
                  'Depending on the mood:\n  For each knight in the knights:\n    Ask the model about it.\n'
                  'A mood is one of sleepy or happy.\n')
        await self.open({"main.english": source})
        lines = self.code()[3]
        keywords = [[text for style, text in line if style == "keyword"] for line in lines]
        self.assertEqual(keywords, [["The", "are", "and", "in that order"], ["has", "and"],
                                    ["Depending on", "the"], ["For each", "the"],
                                    ["Ask the model", "about"], ["is", "one of", "or"]])
        self.assertEqual("".join(text for line in lines for style, text in line), source)
