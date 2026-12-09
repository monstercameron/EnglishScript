import base64
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import compile_file
from englishscript.libraries import page

RED = Path(__file__).resolve().parents[1] / "docs" / "red"
PANEL = compile_file(RED / "panel.english")


class Page:
    """What the page host would show, folded from the patches the worker sends."""

    def __init__(self):
        self.names = {}
        self.attributes = {}
        self.members = {}
        self.frames = []
        self.messages = 0

    def receive(self, text):
        self.messages += 1
        for operation, *rest in json.loads(text):
            if operation == "attr" and rest[1] == "data-name":
                self.names[rest[2]] = rest[0]
            elif operation == "attr":
                self.attributes.setdefault(rest[0], {})[rest[1]] = rest[2]
            elif operation == "unattr":
                self.attributes.get(rest[0], {}).pop(rest[1], None)
            elif operation == "set":
                self.members.setdefault(rest[0], {})[rest[1]] = rest[2]
            elif operation == "frame":
                self.frames.append(base64.b64decode(rest[3]))

    def text(self, name):
        return self.members.get(self.names[name], {}).get("textContent", "")

    def attribute(self, name, attribute):
        return self.attributes.get(self.names[name], {}).get(attribute)

    def press(self, name):
        return json.dumps({"event": "pressed", "id": self.names[name]})


class RedPanel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.page = Page()
        self.states = []
        self.ready = []
        js = types.SimpleNamespace(redPage=self.page.receive, redState=lambda state: self.states.append(json.loads(state)),
                                   redReady=lambda: self.ready.append(True), redError=self.fail,
                                   redSound=lambda commands: None)
        spec = importlib.util.spec_from_file_location("panel_bridge", RED / "bridge.py")
        self.bridge = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"js": js}):
            spec.loader.exec_module(self.bridge)

    async def start(self, stage="connecting", version="same"):
        with patch.object(self.bridge, "compile_file", return_value=PANEL):
            await self.bridge.start(stage, version)
        self.journey = self.bridge.world.named["journey"]

    def change(self, thing, **fields):
        fields = {name.replace("_", " "): value for name, value in fields.items()}
        self.bridge.world.event(lambda: self.bridge.world.named[thing].fields.update(fields))
        self.bridge.show()

    async def test_the_first_page_already_says_how_the_game_began(self):
        for stage, curtain, connection in (("connecting", "Preparing your adventure…", "Connecting to the game…"),
                                           ("restoring", "Continuing your adventure…", "Restoring your adventure…")):
            with self.subTest(stage):
                self.page = Page()
                self.bridge.js.redPage = self.page.receive
                await self.start(stage)
                self.assertEqual(self.page.messages, 1)
                self.assertEqual(self.page.text("Curtain"), curtain)
                self.assertEqual(self.page.text("Connection"), connection)
                self.assertEqual(self.page.text("Display"), "LIVE")
                self.assertEqual(len(self.page.frames), 1)
                self.assertTrue(self.ready)

    async def test_the_log_follows_the_journey(self):
        await self.start()
        self.assertEqual([self.page.text(name) for name in ("Location", "Goal", "Partner", "Award", "Narration")],
                         ["—", "—", "—", "Not yet earned", ""])
        self.assertEqual(self.page.attribute("Screen", "aria-label"), "Game screen. Opening. ")
        self.change("journey", place="Pewter Gym", objective="Beat Brock", starter="Squirtle", badge=1,
                    message="BROCK: I'm BROCK!")
        self.assertEqual([self.page.text(name) for name in ("Location", "Goal", "Partner", "Award", "Narration")],
                         ["Pewter Gym", "Beat Brock", "Squirtle", "Boulder Badge earned", "BROCK: I'm BROCK!"])
        self.assertEqual(self.page.attribute("Screen", "aria-label"), "Game screen. Pewter Gym. BROCK: I'm BROCK!")

    async def test_only_the_story_and_the_connection_are_read_out_as_they_change(self):
        await self.start("choosing", "changed")
        for name in ("Location", "Goal", "Partner", "Award", "Tune", "Display", "Curtain"):
            with self.subTest(name):
                self.assertIsNone(self.page.attribute(name, "role"))
        for name in ("Narration", "Connection", "Question"):
            with self.subTest(name):
                self.assertEqual(self.page.attribute(name, "role"), "status")

    async def test_the_soundtrack_is_named_for_every_piece_the_game_plays(self):
        await self.start()
        titles = {"intro duel": "Opening duel", "opening": "Title theme", "oak speech": "Professor Oak",
                  "pallet": "Pallet Town", "lab": "Oak’s lab", "route": "Routes 1 & 2", "route west": "Route 22",
                  "city": "Viridian & Pewter City", "center": "Pokémon Center", "forest": "Viridian Forest",
                  "gym": "Pokémon Gym", "wild": "Wild Pokémon battle", "trainer": "Trainer battle",
                  "leader": "Gym Leader battle", "": ""}
        for music, title in titles.items():
            with self.subTest(music):
                self.change("score", music=music)
                self.assertEqual(self.page.text("Tune"), title)

    async def test_the_log_waits_while_a_save_is_replayed(self):
        await self.start("restoring")
        self.bridge.replay(json.dumps(["tick", "a", "a", "a"]))
        shown = self.page.text("Narration")
        self.assertEqual(shown, self.journey.fields["message"])
        self.change("controls", rendering=0)
        self.change("journey", message="NOT SHOWN")
        self.assertEqual(self.page.text("Narration"), shown)
        self.change("controls", rendering=1)
        self.assertEqual(self.page.text("Narration"), "NOT SHOWN")

    async def test_the_status_line_says_whether_progress_is_saved(self):
        await self.start()
        for saving, watching, connection in ((True, False, "Playing · progress saved in this browser"),
                                             (False, False, "Playing · browser save unavailable"),
                                             (True, True, "Loading the Boulder Badge run…")):
            with self.subTest(saving=saving, watching=watching):
                self.bridge.play(saving, watching)
                self.assertEqual(self.page.text("Connection"), connection)
                self.assertEqual(self.page.text("Curtain"), "")
        self.assertEqual(len(self.states), 1)

    async def test_a_changed_save_asks_before_it_is_continued(self):
        for version, question in (("changed", "The game has changed since this save was made."),
                                  ("older", "This save is from an older version of the game and may not match it.")):
            with self.subTest(version):
                await self.start("choosing", version)
                self.assertTrue(self.page.text("Question").startswith(question))
                self.assertTrue(self.page.text("Question").endswith("Continuing may put you somewhere unexpected or stop the game."))
                self.assertEqual(self.page.text("Continuer"), "Continue anyway")
                self.assertEqual(self.page.text("Restarter"), "Start fresh")
                self.assertEqual(self.page.text("Connection"), "Choose whether to continue your saved adventure.")
                self.assertEqual(self.page.text("Curtain"), "")

    async def test_continuing_restores_the_save_once(self):
        await self.start("choosing", "changed")
        self.assertEqual(self.bridge.answer(self.page.press("Continuer")), "restoring")
        self.assertEqual(self.page.text("Curtain"), "Continuing your adventure…")
        self.assertEqual(self.page.text("Connection"), "Restoring your adventure…")
        self.assertEqual(self.bridge.answer(self.page.press("Continuer")), "")
        self.assertEqual(self.bridge.answer(self.page.press("Restarter")), "")

    async def test_starting_fresh_puts_the_save_aside(self):
        await self.start("choosing", "changed")
        self.assertEqual(self.bridge.answer(self.page.press("Restarter")), "connecting")
        self.assertEqual(self.page.text("Curtain"), "Preparing your adventure…")
        self.assertEqual(self.page.text("Connection"), "Connecting to the game…")

    async def test_the_buttons_ask_nothing_once_play_has_begun(self):
        await self.start()
        self.bridge.play(True, False)
        self.assertEqual(self.bridge.answer(self.page.press("Continuer")), "")
        self.assertEqual(self.page.text("Connection"), "Playing · progress saved in this browser")


class RedPanelScreen(unittest.IsolatedAsyncioTestCase):
    async def test_the_screen_on_the_page_is_byte_for_byte_the_remote_canvas(self):
        actions = json.loads((RED / "replay.json").read_text(encoding="utf-8"))[:40]

        async def frames_through_canvas():
            frames = []

            def on_world(world):
                page.use_remote_canvas(world, lambda serial, name, width, height, pixels: frames.append(bytes(pixels)))

            world = await compile_file(RED / "main.english").run_async(out=lambda text="": None, on_world=on_world)
            page.sync(world)
            for action in actions:
                world.event(lambda: world.named["controls"].fields.__setitem__("action", action))
                page.sync(world)
            return frames

        async def frames_through_page():
            shown = Page()
            spec = importlib.util.spec_from_file_location("screen_bridge", RED / "bridge.py")
            bridge = importlib.util.module_from_spec(spec)
            js = types.SimpleNamespace(redPage=shown.receive, redState=lambda state: None, redReady=lambda: None,
                                       redError=self.fail, redSound=lambda commands: None)
            with patch.dict(sys.modules, {"js": js}):
                spec.loader.exec_module(bridge)
            with patch.object(bridge, "compile_file", return_value=PANEL):
                await bridge.start()
            for action in actions:
                bridge.act(action)
            return shown.frames

        self.assertEqual(await frames_through_page(), await frames_through_canvas())


if __name__ == "__main__":
    unittest.main()
