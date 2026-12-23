import asyncio
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.libraries import page

SOURCE = (Path(__file__).parents[1] / "examples" / "web_skylark.english").read_text(encoding="utf-8")
FAST = (
    SOURCE
    .replace("Every 1 second", "Every 0.01 seconds")
    .replace("Every 0.1 seconds", "Every 0.02 seconds")
)


def seen(world, name):
    return page.element(world, name).node.textContent


def table_rows(world, name):
    body = page.element(world, name).parts["body"]
    return [[cell.textContent for cell in row.children] for row in body.children]


class SkylarkTests(unittest.TestCase):
    def setUp(self):
        page.STORE.pop("skylark-best", None)
        self.addCleanup(page.STORE.pop, "skylark-best", None)
        self.world = compile_source(SOURCE).run(out=lambda *_: None)

    def test_the_page_starts_with_a_forecast(self):
        self.assertEqual(seen(self.world, "Weather"), "Wind 4 m/s. Record 0 m.")
        self.assertEqual(seen(self.world, "Officer"), "Range officer: clear to launch. Expect about 83 m.")
        self.assertFalse(page.element(self.world, "Launch").node.disabled)

    def test_strong_wind_is_refused_with_the_policy_reason(self):
        today = self.world.things["field day"][0]
        today.fields["wind"] = 13
        page.slide(self.world, "Powder", 4)
        self.assertEqual(
            seen(self.world, "Officer"),
            "Range officer: The wind is too strong. Wait for it to drop.",
        )
        self.assertTrue(page.element(self.world, "Launch").node.disabled)

        today.fields["wind"] = 10
        page.slide(self.world, "Powder", 7)
        self.assertEqual(
            seen(self.world, "Officer"),
            "Range officer: That much powder needs a calmer day.",
        )
        self.assertTrue(page.element(self.world, "Launch").node.disabled)

    def test_a_flight_lands_and_logs_a_row_with_its_medal(self):
        program = compile_source(FAST)

        async def scenario():
            world = await program.run_async(out=lambda *_: None)
            page.press(world, "Launch")
            page.type_in(world, "Flight Entry", "Dawn One")
            page.press(world, "Fire")
            for _ in range(1000):
                if world.things.get("flight"):
                    break
                await asyncio.sleep(0.002)
            return world

        world = asyncio.run(scenario())
        self.assertEqual(seen(world, "Notice"), "Dawn One reached 83 m, a bronze flight.")
        self.assertIn(["Dawn One", "4", "4 m/s", "83 m", "bronze"], table_rows(world, "Log Table"))
        self.assertEqual(seen(world, "Best"), "Record: 83 m.")

    def test_routes_show_the_matching_view(self):
        self.assertFalse(page.element(self.world, "Launch View").node.hidden)
        self.assertTrue(page.element(self.world, "Log View").node.hidden)
        page.navigate(self.world, "/log")
        self.assertTrue(page.element(self.world, "Launch View").node.hidden)
        self.assertFalse(page.element(self.world, "Log View").node.hidden)
        page.navigate(self.world, "/")
        self.assertFalse(page.element(self.world, "Launch View").node.hidden)
        self.assertTrue(page.element(self.world, "Log View").node.hidden)

    def test_every_rule_is_proved_with_nothing_unknown(self):
        results, proved_rules, _ = prove_source(SOURCE)
        self.assertEqual([r for r in results if r.status != "holds"], [])
        self.assertEqual([r for r in results if r.rule_text is not None], [])
        self.assertIn("A field day's record may never decrease.", proved_rules)
        self.assertGreaterEqual(len(proved_rules), 10)


if __name__ == "__main__":
    unittest.main()
