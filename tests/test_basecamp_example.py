import asyncio
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.libraries import page

SOURCE = (Path(__file__).parents[1] / "examples" / "web_basecamp.english").read_text(encoding="utf-8")


def seen(world, name):
    return page.element(world, name).node.textContent


def pack(world, line):
    page.type_in(world, "Entry", line)
    page.press(world, "Pack")


class BasecampTests(unittest.TestCase):
    def setUp(self):
        self.world = compile_source(SOURCE).run(out=lambda *_: None)

    def status(self):
        return seen(self.world, "Status")

    def test_things_are_packed_and_refused_with_a_reason(self):
        pack(self.world, "Rain jacket $45 1kg")
        self.assertEqual(seen(self.world, "Notice"), "Packed.")
        self.assertEqual(self.status(), "1 packed, 1 of 12 kg, $45 of $400. We are planning.")
        for line, reason in (
            ("Boat $90 20kg", "Boat is too heavy: 11 kg left. Leave something behind first."),
            ("Rope $500 1kg", "Rope costs too much: $355 left."),
            ("a tent", "Write it like: Tent $120 3kg"),
        ):
            pack(self.world, line)
            self.assertEqual(seen(self.world, "Notice"), reason)
        self.assertIn("1 packed", self.status())

    def test_food_is_planned_within_the_room_left_and_taken_back(self):
        pack(self.world, "Tent $120 3kg")
        pack(self.world, "Stove $60 2kg")
        page.press(self.world, "Plan Food")
        self.assertIn("4 packed, 11.9 of 12 kg, $285 of $400", self.status())
        page.press(self.world, "Take Back")
        self.assertIn("2 packed, 5 of 12 kg, $180 of $400", self.status())
        page.press(self.world, "Take Back")
        page.press(self.world, "Take Back")
        self.assertIn("0 packed, 0 of 12 kg, $0 of $400", self.status())
        self.assertTrue(page.element(self.world, "Take Back").node.disabled)

    def test_the_walk_goes_on_by_itself_and_ends_at_home(self):
        program = compile_source(SOURCE.replace("Every 1 second", "Every 0.01 seconds"))

        async def scenario():
            world = await program.run_async(out=lambda *_: None)
            pack(world, "Tent $120 3kg")
            page.press(world, "Departure")
            self.assertIn("We are walking.", seen(world, "Status"))
            self.assertTrue(page.element(world, "Take Back").node.disabled)
            for _ in range(200):
                if "home" in seen(world, "Status"):
                    break
                await asyncio.sleep(0.01)
            return world

        world = asyncio.run(scenario())
        self.assertIn("We are home.", seen(world, "Status"))
        self.assertEqual(seen(world, "Progress"), "30 of 30 km")


if __name__ == "__main__":
    unittest.main()
