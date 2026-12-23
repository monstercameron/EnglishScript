import json
import unittest

from tests.test_red_panel import RED, RedPanel
from englishscript import compile_source

SETUP = """Use the foundation, battle, party, pack, pokedex and coach chapters.
Enlist "{ally}".
Confront "{foe}" at {level}.
"""


def run(source, ally="Charmander", foe="Pidgey", level=3):
    output = []
    compile_source(SETUP.format(ally=ally, foe=foe, level=level) + source, folder=RED).run(out=output.append)
    return output


def entries(dex):
    return f"""Say (the list of "{{creature}}" for each creature in Dex's {dex}) joined with ",".\n"""


class Pokedex(unittest.TestCase):
    def test_it_records_partners_wild_pokemon_and_trainers_pokemon(self):
        self.assertEqual(run("Challenge brock.\n" + entries("seen") + entries("caught"))[:2],
                         ["Charmander,Pidgey,Geodude", "Charmander"])

    def test_a_catch_is_recorded(self):
        self.assertEqual(run("Set Combat's seed to 200.\nCapture.\n" + entries("caught"))[0], "Charmander,Pidgey")

    def test_an_evolution_is_recorded_beside_the_first_form(self):
        self.assertEqual(run("""Add 6000 to Combat's ally's experience.
Set Combat's foe's health to 1.
Set Combat's foe's speed to 0.
Set Combat's seed to 0.
Fight.
""" + entries("caught"))[0], "Charmander,Charmeleon")


class Coach(unittest.TestCase):
    def advice(self, more="", **battle):
        return run(more + """Scheme and let the hint be the result.
If the hint is nothing:
  Say "nothing".
Otherwise:
  Say the hint's plan.
""", **battle)[0]

    def test_the_strongest_move_is_not_always_the_first_step(self):
        self.assertEqual(self.advice(), "start with Scratch")
        self.assertEqual(self.advice(ally="Bulbasaur", foe="Geodude", level=8), "start with Growl")

    def test_no_plan_is_given_when_none_survives(self):
        self.assertEqual(self.advice(foe="Onix", level=60), "nothing")

    def test_a_potion_is_part_of_the_plan_only_while_there_is_one(self):
        weak = "Set Combat's ally's health to 2.\n"
        self.assertEqual(self.advice(weak, foe="Rattata", level=6), "nothing")
        self.assertEqual(self.advice(weak + "Add 1 to Stock's potions.\n", foe="Rattata", level=6), "use a potion")

    def test_looking_ahead_changes_nothing(self):
        look = """Say "{Combat's ally's health} {Combat's foe's health} {Combat's seed} {Combat's turn} {Combat's message}".\n"""
        before, after = run(look + "Scheme and ignore the result.\n" + look)[:2]
        self.assertEqual(before, after)


class FieldNotes(RedPanel):
    def rows(self):
        return [thing.fields["words"] for thing in self.bridge.world.things["row"]
                if "leading" not in thing.marks and not thing.removed]

    def tip(self):
        return next(thing for thing in self.bridge.world.things["note"] if thing.name.endswith("Tip")).fields["wording"]

    async def test_the_notes_follow_a_battle_and_close_after_it(self):
        await self.start()
        self.assertEqual(self.page.text("Sightings"), "Seen 0 · Caught 0")
        guide = next(thing for thing in self.bridge.world.things["panel"] if thing.name == "Guide")
        self.assertIn("hidden", guide.marks)
        run_to = json.loads((RED / "replay-charmander.json").read_text(encoding="utf-8"))
        self.bridge.replay(json.dumps(run_to[:1488]))
        self.assertNotIn("hidden", guide.marks)
        self.assertEqual(self.page.text("Sightings"), "Seen 8 · Caught 1")
        self.assertEqual(self.tip(), "Best plan: start with Growl. On average luck, that puts Charmander ahead.")
        self.assertEqual({row[0]: row[1:4] for row in self.rows()},
                         {"Ember": ("fire", "×0.5", "6"), "Scratch": ("normal", "×0.5", "2"), "Growl": ("normal", "—", "0")})
        for action in run_to[1488:]:
            self.bridge.act(action)
        self.assertIn("hidden", guide.marks)


del RedPanel

if __name__ == "__main__":
    unittest.main()
