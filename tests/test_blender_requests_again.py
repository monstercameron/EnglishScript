"""A retry of an outer "Try:" asks again only for what was asked with the same values, however deep it was asked."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript._location_build import build_places
from englishscript._locations import SimulatedPlaces
from englishscript.compiler import compile_source

from tests.test_blender_request_numbers import BROWSER, FAILING

START = """A tally has a count (number).
A tally lives on the server.
There is a tally called Log whose count is 0.
Let the turn be 1.
To record a given (number):
  On the customer device:
    Try:
      On the server:
        Add the given to Log's count.
    If that fails because of a network outage:
      Say "lost {the given}".
"""
LATER = "Meanwhile:\n  Wait for 5 seconds.\n  Set the turn to 5.\n"
BACK = LATER + "  Wait for 4 seconds.\n  Set the turn to 1.\n"
TURN = ["Wait for 2 seconds.", "Record the turn.", "Wait for 2 seconds."]
CASES = {
    "the same request": (["Record 1."], "", "Say \"failed\".", None, ["failed", "1"]),
    "two alike": (["Record 1.", "Record 1."], "", "Say \"failed\".", None, ["failed", "2"]),
    "an inner Try that failed before it got there": (
        ["Record 1."], "", "Say \"failed\".", ["network outage"], ["lost 1", "failed", "1"]),
    "an inner Try that lost the reply": (
        ["Record 1."], "", "Say \"failed\".", ["lost reply"], ["lost 1", "failed", "1"]),
    "a value that changed": (TURN, LATER, "Say \"failed\".", None, ["failed", "6"]),
    "a value that changed and changed back": (TURN, BACK, "Say \"failed\".", None, ["failed", "6"]),
    "the same asked once it has failed": (["Record 1."], "", "Record 1.", None, ["2"]),
}
AGAIN = r"""
const w = boot(new Node_("div")), given = [1, 5, 5, 1];
const ask = value => w.runTry(() => w.crossPlace("server", "c1", { given: value }, { copy: "number" }), async () => {});
let attempt = 0;
const outer = w.runTry(async () => {
  await ask(given[attempt]);
  await ask(7);
  attempt += 1;
  throw new EsFailure("again", "again");
}, () => ask(7), void 0, 4);
outer.then(() => console.log(JSON.stringify({ log, asked: seen.length, kept: Object.keys(store).length })));
"""


def program(steps, meanwhile, handling):
    written = "".join(f"      {step}\n" for step in [*steps, 'Fail because "again".'])
    return (f"{START}To go:\n  On the customer device:\n    Try up to 3 times:\n{written}"
            f"    If that fails because of a network outage:\n      Say \"lost\".\n    If that fails:\n      {handling}\n"
            f"{meanwhile}Go.\nSay \"{{Log's count}}\".\n")


class RequestsAgain(unittest.TestCase):
    def test_programs(self):
        for name, (steps, meanwhile, handling, faults, expected) in CASES.items():
            with self.subTest(name):
                said = []
                compile_source(program(steps, meanwhile, handling)).run(
                    out=said.append, simulated=True, places=SimulatedPlaces(faults={"server": faults or []}))
                self.assertEqual(said, expected)

    @unittest.skipUnless(shutil.which("osascript"), "no JavaScript engine")
    def test_a_page_asks_the_same_way(self):
        script = build_places(FAILING).files["customer_device/web/app.js"]
        script = script.decode("utf-8") if isinstance(script, bytes) else script
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "page.js")
            path.write_text(BROWSER + re.sub(r"(?m)^export ", "", script) + AGAIN, encoding="utf-8")
            ran = subprocess.run(["osascript", "-l", "JavaScript", str(path)], capture_output=True, text=True, timeout=60)
        found = [line for line in ran.stderr.splitlines() if line.startswith("{")]
        self.assertTrue(found, ran.stderr)
        self.assertEqual(json.loads(found[0]), {"log": 1 + 5 + 7 + 7, "asked": 9, "kept": 4})


if __name__ == "__main__":
    unittest.main()
