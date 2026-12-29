"""An "On <place>:" in a verb crosses when the verb is used at another place, as it does where it stands in place."""

import json
import tempfile
import unittest
from pathlib import Path

from englishscript._location_build import HttpPlaces, PlaceServerState, build_places
from englishscript._locations import SimulatedPlaces
from englishscript.compiler import Compiler, compile_file, compile_source
from englishscript.lexer import EnglishError, read_source

THINGS = """A tally has a count (number).
A tally lives on the server.
A lamp has a glow (number).
A lamp lives on the customer device.
There is a tally called Log whose count is 0.
There is a lamp called Desk whose glow is 0.
"""
RECORD = """To record a given (number):
  On the server:
    Add the given to Log's count.
"""
SHOWN = "Say \"{Log's count}\".\n"


def tried(steps, indent="  "):
    written = "".join(f"{indent}  {step}\n" for step in steps)
    return (f"{indent}Try:\n{written}{indent}If that fails because of a network outage:\n{indent}  Say \"lost\".\n"
            f"{indent}If that fails:\n{indent}  Say \"failed\".\n")


def at(place, *steps, verb="go"):
    return f"To {verb}:\n  On the {place}:\n" + tried(steps, "    ")


def device(*steps, verb="go"):
    return at("customer device", *steps, verb=verb)


FAIL = 'Fail because "later".'
DEVICE = ("customer device", "server")
ONE_PLACE = {
    "a verb": (RECORD + device("Record 1.", FAIL) + "Go.\n", ["failed"], 1, [DEVICE]),
    "a verb used by a verb": (
        RECORD + "To pass on a given (number):\n  Record the given.\n" + device("Pass on 2.") + "Go.\n", [], 2, [DEVICE]),
    "its own Try": (
        "To record a given (number):\n" + tried(["On the server:", "  Add the given to Log's count."])
        + "To go:\n  On the customer device:\n    Record 1.\nGo.\n", [], 1, [DEVICE]),
    "an answer": (
        "To record a given (number), giving (number):\n  Let kept be 0.\n  On the server:\n"
        "    Add the given to Log's count.\n    Set kept to Log's count.\n  The answer is kept.\n"
        + device("Record 3 and let got be the result.", 'Say "got {got}".') + "Go.\n", ["got 3"], 3, [DEVICE]),
    "there and back": (
        "To record a given (number):\n  On the server:\n    Add the given to Log's count.\n  On the customer device:\n"
        "    Add 1 to Desk's glow.\n" + device("Record 1.") + "Go.\n", [], 1, [DEVICE]),
    "itself again": (
        "To count a given (number):\n  If the given is more than 0:\n    On the server:\n      Add 1 to Log's count.\n"
        "    Count the given - 1.\n" + device("Count 3.") + "Go.\n", [], 3, [DEVICE] * 3),
    "at the same time": (
        RECORD + device("At the same time:", "  Record 1.", "  Record 2.") + "Go.\n", [], 3, [DEVICE] * 2),
    "a given verb": (
        RECORD + "To employ an act (verb taking (number)):\n  Perform the act with 4.\n"
        + device("Employ the verb record.", FAIL) + "Go.\n", ["failed"], 4, [DEVICE]),
    "a verb in a reaction": (
        RECORD + "Whenever a lamp's glow changes:\n" + tried(["Record 1."])
        + "To go:\n  On the customer device:\n    Add 1 to Desk's glow.\nGo.\nWait for 1 second.\n", [], 1, [DEVICE]),
}
WHOLE = {
    "in a reaction": (
        "Whenever a lamp's glow changes:\n" + tried(["On the server:", "  Add 1 to Log's count."])
        + "To go:\n  On the customer device:\n    Add 1 to Desk's glow.\nGo.\nWait for 1 second.\n", [], 1, [DEVICE]),
    "outside every place too": (
        RECORD + device("Record 1.", FAIL) + "Go.\nRecord 5.\n", ["failed"], 6, [DEVICE]),
    "from two places": (
        RECORD + device("Record 1.") + at("warehouse", "Record 10.", verb="stock") + "Go.\nStock.\n", [], 11,
        [DEVICE, ("warehouse", "server")]),
    "there already": (
        RECORD + "To tidy:\n  On the server:\n    Record 100.\n" + device("Record 1.", "Tidy.") + "Go.\n", [], 101,
        [DEVICE] * 2),
}
UNTRIED = {
    "a verb": RECORD + "To go:\n  On the customer device:\n    Record 1.\nGo.\n",
    "a verb used by a verb": RECORD + "To pass on a given (number):\n  Record the given.\n"
                                      "To go:\n  On the customer device:\n    Pass on 1.\nGo.\n",
    "a given verb": RECORD + "To employ an act (verb taking (number)):\n  On the customer device:\n"
                             "    Perform the act with 4.\nEmploy the verb record.\n",
    "in a reaction": "Whenever a lamp's glow changes:\n  On the server:\n    Add 1 to Log's count.\n",
    "a verb in a reaction": RECORD + "Whenever a lamp's glow changes:\n  Record 1.\n",
}


def carried_out(source, faults=None):
    places, said = SimulatedPlaces(faults=faults), []
    compile_source(source).run(out=said.append, simulated=True, places=places)
    return said, places.messages


class Straight(HttpPlaces):
    def __init__(self, servers):
        super().__init__({})
        self.servers = servers

    def cross(self, world, compiler, frame, key, request, run_local_body=None):
        reply, _, _ = self.servers[frame.to_place].handle_crossing(
            frame.crossing_id, key, json.loads(json.dumps(request)))
        return json.loads(json.dumps(reply))


class FarVerbTests(unittest.TestCase):
    def test_a_verb_crosses_from_where_it_is_used(self):
        for name, (program, said, count, ways) in {**ONE_PLACE, **WHOLE}.items():
            with self.subTest(name):
                told, messages = carried_out(THINGS + program + SHOWN)
                self.assertEqual(told, [*said, str(count)])
                self.assertEqual([(each["from"], each["to"]) for each in messages], ways)

    def test_a_built_program_does_the_same(self):
        for name, (program, said, count, _) in ONE_PLACE.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                for file, data in build_places(THINGS + program).files.items():
                    path = Path(folder, file)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                server, told = PlaceServerState(Path(folder), "server"), []
                source = Path(folder, "customer_device", "program.english").read_text()
                compile_source(source).run(out=told.append, simulated=True, places=Straight({"server": server}))
                self.assertEqual(told, said)
                log = next(thing for things in server.world.things.values() for thing in things if thing.name == "Log")
                self.assertEqual(log.fields["count"], count)

    def test_a_lost_message(self):
        program = THINGS + RECORD + device("Record 1.") + "Go.\n" + SHOWN
        self.assertEqual(carried_out(program, {"server": ["network outage"]})[0], ["lost", "0"])
        self.assertEqual(carried_out(program, {"server": ["lost reply"]})[0], ["lost", "1"])
        again = program.replace("Try:", "Try up to 3 times:")
        self.assertEqual(carried_out(again, {"server": ["lost reply"] * 2})[0], ["1"])

    def test_a_crossing_needs_a_try(self):
        for name, program in UNTRIED.items():
            with self.subTest(name), self.assertRaisesRegex(EnglishError, "can fail because of a network outage"):
                compile_source(THINGS + program)

    def test_the_refusal_shows_what_to_write(self):
        inside = "To go:\n  On the customer device:\n    On the server:\n      Add 1 to Log's count.\nGo.\n"
        for name, program in {**UNTRIED, "a block in a block": inside}.items():
            with self.subTest(name):
                source = THINGS + program
                with self.assertRaises(EnglishError) as refused:
                    compile_source(source)
                first, *shown = refused.exception.hint.split("\n")
                self.assertEqual(first, "Write:")
                lines, at = source.splitlines(), refused.exception.line.number - 1
                indent = lines[at][:len(lines[at]) - len(lines[at].lstrip())]
                end = at + 1
                while end < len(lines) and lines[end].startswith(indent + " "):
                    end += 1
                followed = [*lines[:at], *(indent + each[2:] for each in shown), *lines[end:]]
                compile_source("\n".join(followed) + "\n").run(out=[].append, simulated=True)

    def test_a_program_that_cannot_be_read_ahead(self):
        lines = read_source(THINGS + RECORD + device("Record 1.") + "Go.\n")
        with self.assertRaisesRegex(EnglishError, "only tell that after reading the whole program") as refused:
            Compiler(Path("."), "main", None).program(lines)
        self.assertEqual(refused.exception.hint, "Run the whole program from its file.")

    def test_a_verb_of_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "books.english").write_text(
                "This chapter shares only record, tally, lamp, log and desk.\n" + THINGS + RECORD)
            main = Path(folder, "main.english")
            main.write_text("Use the books chapter.\n" + device("Record 1.", FAIL) + "Go.\n" + SHOWN)
            said = []
            compile_file(main).run(out=said.append, simulated=True)
            self.assertEqual(said, ["failed", "1"])


if __name__ == "__main__":
    unittest.main()
