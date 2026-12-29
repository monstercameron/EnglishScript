"""examples/night_market.english and the chapters of its book, end to end.

What the program says was worked out by hand from the fees, the gusts and the forecast.
"""
import unittest
from pathlib import Path

from englishscript import compile_source

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"

SAID = """Friday.
The purse holds $33.
The lantern at Copper Pot blows out.
The lantern at Honey Cart blows out.
The Tin Whistles stop playing: they can't read the notes.
The Tin Whistles strike up again.
Copper Pot is lit again.
Honey Cart is lit again.
Twelve dollars buys 24 tokens.
After nine, twelve dollars buys 36 tokens: 3 strips and some loose.
The ribbon goes to Bright Moth.
The green umbrella is handed over.
Its owner turns up. Ask at Copper Pot.
The green umbrella is asked for back.
The brown satchel waits for the warden.
Saturday.
Old Tom was wrong about 2026-06-19: the wind was 31.
Copper Pot gets half its fee back.
Honey Cart gets half its fee back.
The purse holds $24.
The lantern at Copper Pot blows out.
The lantern at Honey Cart blows out.
The Tin Whistles stop playing: they can't read the notes.
Another gust would leave 2 stalls lit.
For tonight: the arcade plan.
4 stalls are lit.
Copper Pot banks its stove.
Bright Moth counts its wicks.
Honey Cart covers its shelves.
Paper Boat covers its shelves.
The brown satchel goes to its finder.""".splitlines()


class NightMarket(unittest.TestCase):
    def test_it_tells_the_two_evenings(self):
        path, said, asked = EXAMPLES / "night_market.english", [], []
        compile_source(path.read_text(encoding="utf-8"), folder=EXAMPLES, name=str(path)).run(
            out=lambda text="": said.append(str(text)), ask=lambda question: asked.append(question) or "yes")
        self.assertEqual(said, SAID)
        self.assertEqual(asked, ["May the finder keep the brown satchel?"])

    def test_every_example_holds(self):
        for path, count in ((EXAMPLES / "night_market.english", 1), (EXAMPLES / "night_market" / "checks.english", 13)):
            found = compile_source(path.read_text(encoding="utf-8"), folder=path.parent, name=str(path)).test_examples()
            self.assertEqual(len(found), count)
            for title, outcomes in found.items():
                with self.subTest(title):
                    self.assertTrue(outcomes)
                    self.assertEqual([outcome.sentence for outcome in outcomes if not outcome.held], [])


if __name__ == "__main__":
    unittest.main()
