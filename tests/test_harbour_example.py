import asyncio
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.libraries import page

SOURCE = (Path(__file__).parents[1] / "examples" / "web_harbour.english").read_text(encoding="utf-8")
SHIPS = '''Welcome "Gull" as fish at 4.
Welcome "Heron" as coal at 9.
Welcome "Plover" as medicine at 5.
'''
FIXED = SOURCE.replace("Sight sails.\nSight sails.\nSight sails.\n", SHIPS).replace("    Sight sails.\n", "    Set arrivals to 0.\n")


def seen(world, name):
    return page.element(world, name).node.textContent


class HarbourTests(unittest.TestCase):
    def setUp(self):
        self.world = compile_source(FIXED).run(out=lambda *_: None)

    def card(self, kind, title):
        owner = kind.split()[0]
        return next(card.name for card in self.world.things[kind] if card.fields[owner].fields["title"] == title)

    def moor(self, ship, berth):
        page.press(self.world, self.card("ship card", ship) + "'s Choose")
        page.press(self.world, self.card("berth card", berth) + "'s Moor Here")
        return seen(self.world, "Notice")

    def test_the_ships_wait_and_the_harbour_master_looks_ahead(self):
        self.assertEqual(seen(self.world, "Status"), "Hour 0. $0 earned. The tide adds 2 m.")
        self.assertIn("Harbour master: use the ", seen(self.world, "Advice"))
        self.assertTrue(page.element(self.world, self.card("berth card", "Quay") + "'s Moor Here").node.disabled)

    def test_the_rules_of_the_port_answer_a_mooring(self):
        self.assertEqual(self.moor("Heron", "Quay"), "The water is too low there now.")
        self.assertEqual(self.moor("Gull", "Quay"), "Gull is moored at Quay.")
        self.assertIn("Gull", seen(self.world, self.card("berth card", "Quay") + "'s Lying"))
        self.assertEqual(self.moor("Heron", "Deep Dock"), "A ship is lying in the way to Deep Dock.")
        self.assertEqual(self.moor("Plover", "Middle Dock"), "Plover is moored at Middle Dock.")

    def test_time_brings_the_tide_the_fees_and_the_end_of_patience(self):
        self.moor("Gull", "Quay")
        for _ in range(2):
            page.press(self.world, "Next Hour")
        self.assertEqual(seen(self.world, "Status"), "Hour 2. $80 earned. The tide adds 4 m.")
        for _ in range(7):
            page.press(self.world, "Next Hour")
        self.assertEqual(len(self.world.things["ship card"]), 0)

    def test_time_can_run_by_itself(self):
        program = compile_source(FIXED.replace("Every 2 seconds", "Every 0.01 seconds"))

        async def scenario():
            world = await program.run_async(out=lambda *_: None)
            page.toggle(world, "Running")
            for _ in range(300):
                if "Hour 3." in seen(world, "Status"):
                    break
                await asyncio.sleep(0.01)
            page.toggle(world, "Running", False)
            await asyncio.sleep(0.05)
            return world

        world = asyncio.run(scenario())
        self.assertIn("Hour 3.", seen(world, "Status"))

    def test_the_real_page_starts_with_three_ships(self):
        world = compile_source(SOURCE).run(out=lambda *_: None)
        self.assertEqual(len(world.things["ship card"]), 3)


if __name__ == "__main__":
    unittest.main()
