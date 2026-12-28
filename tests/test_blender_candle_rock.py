"""examples/candle_rock.english, its page and the chapters they share.

The five evenings were worked out by hand: the fares, the oil, the gale after a red sky and the two forecasts.
"""
import os
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.libraries import page

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
LOG = ["1 calm 9 $13", "2 gale 6 $26", "3 calm 3 $39", "4 calm 0 $39", "5 gale 9 $39"]

FIRST = """Evening 1, 2026-06-19. Morning: calm. Sky: red.
Ines climbs the stair with match 1.
Ines climbs the stair with match 2.
La luz de Candle Rock está encendida.
The log is too short to say what a red sky brings. Ines guesses 10%.
Nell has 2 bags, and is told $6.
Eight o'clock. Sam has 1 bag, and is told $7.
Nell steps aboard, and still pays $6.
Last Boat may go.
Ines sends Puffin out.
Nobody here can say how the letter sounds.
Sailing is worth $60, staying $5.
The box holds $13.
Buenas noches desde Candle Rock.""".splitlines()

LATER = {
    2: ["The bell and the swell disagree, so Last Boat waits for Ines.", "The box holds $26."],
    3: ["Last Boat may go.", "The box holds $39."],
    4: ["The log says a red sky brings a gale 50% of the time.", "Sailing is worth -$8, staying $5.",
        "Tom rings the bell, but only a keeper can call Puffin back.", "Three bells: Puffin comes back.",
        "The box holds $39."],
    5: ["A boat fills the oil tank.", "The log says a red sky brings a gale 67% of the time.",
        "Sailing is worth -$36.90, staying $5.", "Three bells: Puffin comes back.", "The box holds $39."],
}


class CandleRock(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)

    def evening(self):
        path, said = EXAMPLES / "candle_rock.english", []
        compile_source(path.read_text(encoding="utf-8"), folder=EXAMPLES, name=str(path)).run(
            said.append, simulated=True, seed=1)
        return said

    def test_each_run_is_the_next_evening(self):
        self.assertEqual(self.evening(), FIRST)
        for number, lines in LATER.items():
            said = self.evening()
            with self.subTest(evening=number):
                self.assertEqual([line for line in said if line in lines], lines)
        self.assertEqual(Path("candle_rock.log").read_text(encoding="utf-8").splitlines(), LOG)

    def test_a_wet_line_of_the_log_is_left_out(self):
        Path("candle_rock.log").write_text(LOG[0] + "\n2 ga\n", encoding="utf-8")
        said = self.evening()
        self.assertEqual(said[0], "A line of the log is too wet to read.")
        self.assertTrue(said[1].startswith("Evening 2,"))

    def test_every_check_holds(self):
        path = EXAMPLES / "candle_rock" / "checks.english"
        found = compile_source(path.read_text(encoding="utf-8"), folder=path.parent, name=str(path)).test_examples()
        self.assertEqual(len(found), 16)
        for title, outcomes in found.items():
            with self.subTest(title):
                self.assertTrue(outcomes)
                self.assertEqual([outcome.sentence for outcome in outcomes if not outcome.held], [])


class CandleRockOnAPage(unittest.TestCase):
    def open(self):
        return compile_source((EXAMPLES / "web_candle_rock.english").read_text(encoding="utf-8"),
                              folder=EXAMPLES).run(out=lambda text="": None)

    def press(self, world, *names):
        for name in names:
            page.press(world, page.element(world, name).thing)

    def test_the_log_is_there_on_the_next_visit(self):
        page.STORE.clear()
        self.addCleanup(page.STORE.clear)
        world = self.open()
        self.press(world, "Match", "Ticket", "Order")
        self.assertIn("Ines sends Puffin out.", page.sketch(world))
        self.press(world, "Toms Rope")
        self.assertIn("Only a keeper can call Puffin back.", page.sketch(world))
        self.press(world, "Ines Rope")
        self.assertIn("Three bells: Puffin comes back.", page.sketch(world))
        self.press(world, "Good Night")
        self.assertEqual(page.STORE, {"candle rock log": "1 calm 9 $5\n"})
        self.assertIn("Evening 2, 2026-06-20. Morning: gale. Sky: gray.\nOil: 9 cans.\nThe box holds $5.",
                      page.sketch(self.open()))

    def test_a_foggy_evening_waits_until_ines_orders_again(self):
        page.STORE.clear()
        page.STORE["candle rock log"] = "1 calm 9 $5\n"
        self.addCleanup(page.STORE.clear)
        world = self.open()
        self.press(world, "Order")
        self.assertNotIn("Ines sends Puffin out.", page.sketch(world))
        self.press(world, "Order")
        self.assertIn("Ines sends Puffin out.", page.sketch(world))


if __name__ == "__main__":
    unittest.main()
