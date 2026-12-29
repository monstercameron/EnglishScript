"""A page built with --build-web keeps the rules a run keeps: a press that breaks one changes nothing and says so."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript._location_build import build_places
from englishscript.lexer import EnglishError
from englishscript.web_targets import build_web_app

JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
ENGINE = shutil.which("node") or (str(JSC) if JSC.exists() else None)
TOP = '''Use the page library.
A missing move is a kind of problem.
A dragon has a hoard (number), a mate (dragon, if any) and some gems (list of LIMIT).
A dragon can be shut.
A dragon can be old.
RULE
A wyrm is a kind of dragon.
A cave has a lord (dragon), a guest (dragon, if any) and some guards (list of dragons).
There is a dragon called Smaug whose hoard is 5.
There is a wyrm called Fafnir whose hoard is 5.
There is a dragon called Nib whose hoard is 6.
There is a cave called Pit whose lord is Smaug and whose guest is Fafnir.
There is a heading called Board whose wording is "".
To rob a dragon:
  Subtract 8 from the dragon's hoard.
There is a button called Go whose label is "Go".
There is a button called Mend whose label is "Mend".
Whenever Mend is pressed:
  Add 1 to Nib's hoard.
Whenever Go is pressed:
'''
NEVER = "A dragon's hoard is never less than 0."
ROB = "Subtract 8 from Smaug's hoard."
DRIVE = '''
const show = typeof print === "function" ? print : console.log;
class Part {
  constructor(tag) { Object.assign(this, { tag, children: [], parentNode: null, textContent: "", kept: {}, heard: {} }); }
  get firstChild() { return this.children[0] || null; }
  setAttribute(name, value) { this.kept[name] = value; }
  removeAttribute(name) { delete this.kept[name]; }
  addEventListener(name, answer) { this.heard[name] = answer; }
  querySelector() { return null; }
  insertBefore(part, before) { part.remove(); part.parentNode = this; this.children.splice(before ? this.children.indexOf(before) : this.children.length, 0, part); }
  appendChild(part) { this.insertBefore(part, null); }
  removeChild(part) { part.remove(); }
  remove() { if (this.parentNode) this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1); this.parentNode = null; }
}
const root = new Part("main");
globalThis.document = { createElement: (tag) => new Part(tag), getElementById: () => null };
(async () => {
  const world = boot(root), seen = [];
  for (const name of PRESSED) {
    await world.domNodes.get(world.resolveTarget(name).serial).heard.click();
    for (let turn = 0; turn < 50; turn++) await null;
    seen.push(root.children.filter((part) => part.kept.role === "alert").map((part) => part.textContent).join());
  }
  const number = (value) => value && value.n !== undefined ? Number(value.n) / Number(value.d) : value;
  const things = {};
  for (const thing of world.things.values()) if (!thing.removed) things[thing.name] = number(thing.fields.hoard) ?? thing.fields.wording ?? null;
  show(JSON.stringify([seen, things]));
})().catch((problem) => show(JSON.stringify("failed: " + problem + problem.stack)));
'''


def written(steps, rule=NEVER, limit="numbers"):
    body = "".join(f"  {line}\n" for line in steps.splitlines())
    return TOP.replace("RULE", rule).replace("LIMIT", limit) + body


def pressed(script, names=("go", "mend")):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "page.js")
        path.write_text(re.sub(r"(?m)^export ", "", script) + DRIVE.replace("PRESSED", json.dumps(names)), encoding="utf-8")
        ran = subprocess.run([ENGINE, str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
    return json.loads(ran.stdout)


def in_a_run(source, names=("Go", "Mend")):
    world = compile_source(source).run(out=lambda *_: None, simulated=True)
    seen = []
    for name in names:
        button = world.named[name.lower()]
        try:
            world.event(lambda button=button: button.marks.add("pressed"))
            seen.append("")
        except EnglishError as error:
            seen.append(error.message)
        button.marks.discard("pressed")
    things = [thing for kind in ("dragon", "cave", "heading", "button") for thing in world.things.get(kind, ())]
    kept = {thing.name: thing.fields.get("hoard", thing.fields.get("wording")) for thing in things}
    return [seen, {name: value if isinstance(value, str) or value is None else float(value) for name, value in kept.items()}]


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class RulesOnAPage(unittest.TestCase):
    def agrees(self, message, steps, **top):
        source = written(steps, **top)
        there = pressed(build_web_app(source).files["app.js"].decode())
        self.assertEqual(there, in_a_run(source))
        self.assertEqual(there[0], [message, ""])
        return there[1]

    def test_a_broken_rule_undoes_the_press_and_the_next_press_works(self):
        told = f'That would break a rule: "{NEVER}"'
        for steps in (ROB, f"Add 1 to Fafnir's hoard.\n{ROB}\nSet Smaug's hoard to 3.", "Rob Fafnir.",
                      f"Together as one change:\n  Add 1 to Fafnir's hoard.\n  {ROB}\n  Add 9 to Smaug's hoard.",
                      "Transfer 2 from Smaug's hoard to Fafnir's hoard.\nTransfer 8 from Fafnir's hoard to Smaug's hoard.",
                      f"Try:\n  {ROB}\nIf that fails:\n  Fail again.", f"Try:\n  {ROB}\nEither way:\n  Add 1 to Fafnir's hoard.",
                      f"Let cub be a new dragon whose hoard is 1.\nRemove Nib.\n{ROB}"):
            with self.subTest(steps):
                things = self.agrees(told, steps)
                self.assertEqual((things["Smaug"], things["Fafnir"], things["Nib"], len(things)), (5, 5, 7, 7))

    def test_a_try_recovers(self):
        for steps in (ROB, "Rob Smaug.", "Transfer 8 from Smaug's hoard to Fafnir's hoard.", "Remove Smaug.",
                      "Let cub be a new dragon whose hoard is -1.", f"Remove Fafnir.\n  {ROB}"):
            for problem in ("a broken rule or a refused removal", ""):
                with self.subTest(steps, problem=problem):
                    caught = f" because of {problem}" if problem else ""
                    things = self.agrees("", f"Try:\n  Add 1 to Nib's hoard.\n  {steps}\nIf that fails{caught}:\n"
                                             "  Set Board's wording to \"kept\".")
                    self.assertEqual((things["Smaug"], things["Fafnir"], things["Nib"], things["Board"]), (5, 5, 7, "kept"))

    def test_a_value_that_must_be_there(self):
        take = "Add 1 to Fafnir's hoard.\nLet pal be {}'s mate or else fail because {}.\nAdd 2 to Fafnir's hoard."
        self.assertEqual(5, self.agrees("no mate", take.format("Nib", '"no mate"'))["Fafnir"])
        self.assertEqual(8, self.agrees("", "Set Nib's mate to Smaug.\n" + take.format("Nib", '"no mate"'))["Fafnir"])
        for why in ('"no mate"', "of a missing move", 'of a missing move, saying "gone"'):
            tried = "Try:\n  " + take.format("Nib", why).replace("\n", "\n  ")
            for caught in ("", " because of a missing move") if "missing" in why else ("",):
                with self.subTest(why, caught=caught):
                    self.assertEqual("kept", self.agrees("", f"{tried}\nIf that fails{caught}:\n  Set Board's wording to \"kept\".")["Board"])

    def test_each_kind_of_rule(self):
        broken = 'That would break a rule: "{}"'
        for rule, steps in (("A wyrm's hoard is never more than 9.", "Set Fafnir's hoard to 10."),
                            ("A dragon's mate is never the dragon.", "Set Smaug's mate to Nib.\nSet Nib's mate to Nib."),
                            ("A dragon's hoard is always between 0 and 9.", "Add 5 to Nib's hoard."),
                            ("A dragon's hoard is always a whole number.", "Add 0.5 to Nib's hoard.")):
            with self.subTest(rule):
                rules = rule if "wyrm" not in rule else ""
                source = written(steps, rule=rules)
                if not rules:
                    source = source.replace("A wyrm is a kind of dragon.\n", f"A wyrm is a kind of dragon.\n{rule}\n")
                there = pressed(build_web_app(source).files["app.js"].decode())
                self.assertEqual(there, in_a_run(source))
                self.assertEqual(there[0], [broken.format(rule), ""])
        self.agrees('That would break a rule: "A dragon\'s gems can contain at most 1 item."',
                    "Add 1 to Nib's gems.\nAdd 2 to Nib's gems.", limit="at most 1 numbers")

    def test_a_kept_value_that_breaks_a_rule(self):
        source = written("Add 3 to Nib's hoard.", rule="A dragon's hoard is never more than 8.")
        source = source.replace("There is a heading", "Keep Smaug's hoard as Nib's hoard - 0.\nThere is a heading", 1)
        there = pressed(build_web_app(source).files["app.js"].decode())
        self.assertEqual(there, in_a_run(source))
        self.assertEqual((there[0][0], there[1]["Nib"]), ('That would break a rule: "A dragon\'s hoard is never more than 8."', 7))

    def test_new_things_and_removed_things(self):
        self.agrees(f'dragon 4 would break a rule: "{NEVER}"', "Let cub be a new dragon whose hoard is 2.\n"
                    "Let pup be a new dragon whose hoard is -2.")
        self.agrees("I can't remove Smaug while Pit's lord still points at it.", "Add 1 to Fafnir's hoard.\nRemove Smaug.")
        self.agrees("Fafnir has been removed, so it can't be used any more.",
                    "Let gone be Fafnir.\nRemove Fafnir.\nAdd 1 to gone's hoard.")
        things = self.agrees("", "Add Fafnir to Pit's guards.\nAdd Nib to Pit's guards.\nRemove Fafnir.\n"
                             "If Pit's guest is nothing, set Board's wording to \"{the number of items in Pit's guards}\".\n"
                             "Let cub be a new dragon whose hoard is 2.")
        self.assertEqual((things["Board"], things["dragon 3"]), ("1", 2))

    def test_what_a_failure_says(self):
        self.agrees("A missing move.", "Add 1 to Nib's hoard.\nFail because of a missing move.")
        self.agrees("Nib has 7.", "Add 1 to Nib's hoard.\nFail because \"Nib has {Nib's hoard}.\".")

    def test_a_page_of_a_place(self):
        source = '''Use the page library.
A clerk has a desk (number).
A clerk's desk is never more than 7.
A clerk lives on the server.
A cart has a hoard (number).
A cart's hoard is never less than 0.
A cart lives on the customer device.
There is a clerk called Bob whose desk is 2.
There is a cart called Van whose hoard is 5.
There is a button called Go whose label is "Go".
To ring up:
  Let seen be 0.
  On the customer device:
    Subtract 8 from Van's hoard.
    Try:
      On the server:
        Add 1 to Bob's desk.
        Set seen to 1.
    If that fails because of a network outage:
      Add 1 to Van's hoard.
Whenever Go is pressed:
  Ring up.
'''
        script = build_places(source, peer_urls={"server": "http://served"}).files["customer_device/web/app.js"].decode()
        self.assertNotIn("clerk's desk", script)
        self.assertEqual(pressed(script, ["go"]),
                         [['That would break a rule: "A cart\'s hoard is never less than 0."'], {"Van": 5, "Go": None}])


class RulesAPageCannotCheck(unittest.TestCase):
    def refused(self, rule, steps, limit="numbers"):
        with self.assertRaisesRegex(EnglishError, "can't check this rule yet, so a press could break it: \"") as caught:
            build_web_app(written(steps, rule=rule, limit=limit))
        return caught.exception.message

    def test_they_are_refused_by_name(self):
        for rule, steps in (("A dragon's hoard may never increase.", ROB),
                            ("Once a dragon is shut, its hoard may never decrease.", "Now Smaug is shut."),
                            ("A dragon may never become shut before it is old.", "Now Smaug is shut.")):
            with self.subTest(rule):
                self.assertIn(rule.rstrip("."), self.refused(rule, steps))
        self.refused("", "Add 1 to Smaug's gems.", limit="distinct numbers")

    def test_no_two_alike(self):
        source = written(ROB, rule="No two dragons may have the same hoard.").replace("Fafnir whose hoard is 5", "Fafnir whose hoard is 4")
        with self.assertRaisesRegex(EnglishError, 'could break it: "No two dragons may have the same hoard"'):
            build_web_app(source)

    def test_a_rule_that_no_press_can_break_is_no_hindrance(self):
        source = written("Set Board's wording to \"x\".", rule="A cup has a size (number).\nA cup's size may never increase.")
        self.assertIn("app.js", build_web_app(source).files)

    def test_parts_of_a_thing(self):
        source = '''Use the page library.
A box is a kind of panel.
Inside each box:
  There is a button called Rob whose label is "Rob".
There is a box called Pit.
There is a note called Slip whose wording is "x".
There is a button called Go whose label is "Go".
Whenever Go is pressed:
  STEP
'''
        for step in ("Remove Pit.", "Let spare be a new box."):
            with self.subTest(step), self.assertRaisesRegex(EnglishError, "can't make or remove a box yet"):
                build_web_app(source.replace("STEP", step))
        self.assertIn("app.js", build_web_app(source.replace("STEP", "Remove Slip.")).files)


if __name__ == "__main__":
    unittest.main()
