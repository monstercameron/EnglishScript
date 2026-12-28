"""Each kind of state against each way of putting the world back: a failed "Try", a failed "Try" that waited,
"Together as one change", "Undo" and a served request that fails. In every cell the change is first shown to
happen, then made under the mechanism, and the whole world is compared with how it was before.

The same changes are then made in a "Try" that waits, and compared with the program that does not wait."""

import re
import unittest
from fractions import Fraction

from englishscript import _held_state, compile_source, runtime
from englishscript._location_build import PlaceServerState
from englishscript.lexer import EnglishError
from englishscript.runtime import Thing

SKIPPED = set(_held_state.STAYS + _held_state.MACHINERY + ("indexes", "program", "project", "folder", "rules"))
OPAQUE = ("Compiler", "Program", "Proc", "Workout", "World", "Line", "Unit", "Kind", "Binding", "Effects")


def canon(value, path=()):
    if isinstance(value, (type(None), bool, int, str, float, Fraction, bytes)):
        return value
    if isinstance(value, Thing):
        return ("thing", value.kind, value.name, value.serial)
    if id(value) in path:
        return "cycle"
    if type(value).__name__ in ("ESSet", "ESMap", "RealValue"):
        return (type(value).__name__, repr(value))
    if len(path) > 12 or type(value).__name__ in OPAQUE or callable(value):
        return (type(value).__name__, id(value))
    path = (*path, id(value))
    if isinstance(value, dict):
        pairs = ((repr(canon(key, path)), canon(each, path)) for key, each in value.items()
                 if not (isinstance(each, (dict, list, tuple, set)) and not each))
        return ("dict", tuple(sorted(pairs, key=lambda pair: pair[0])))
    if isinstance(value, (list, tuple)):
        return tuple(canon(each, path) for each in value)
    if isinstance(value, (set, frozenset)):
        return ("set", tuple(sorted(repr(canon(each, path)) for each in value)))
    held = getattr(value, "__dict__", None)
    if held is None and hasattr(type(value), "__slots__"):
        held = {name: getattr(value, name, None) for name in type(value).__slots__}
    return (type(value).__name__, canon(held, path)) if held is not None else repr(value)


def things_in(world):
    return canon({kind: [(thing.name, thing.serial, thing.removed, sorted(thing.marks), canon(thing.fields))
                         for thing in items] for kind, items in world.things.items() if items})


def picture(world):
    found = {name: canon(value) for name, value in vars(world).items() if name not in SKIPPED}
    found["things"] = things_in(world)
    found["globals"] = canon(world.globals.vars)
    found["charges"] = canon({key: amount for key, amount in world.charges.items() if amount})
    return {name: value for name, value in found.items() if value not in (("dict", ()), (), ("set", ()))}


def differ(before, after):
    return {name for name in set(before) | set(after) if before.get(name) != after.get(name)}


def indented(text, by="  "):
    return "".join(by + line + "\n" for line in text.rstrip("\n").split("\n"))


def state(change, before="", probe="", wrap="", inline=False):
    return {"change": "".join(line + "\n" for line in change), "before": before, "probe": probe, "wrap": wrap,
            "inline": inline}


DIAL = "A dial has a reading (number).\nA dial can be lit.\nThere is a dial called Gauge whose reading is 1.\n"
ORDER = ("An order has a total (number).\nAn order can be shipped.\nAn order can be cancelled.\n"
         "There is an order called First whose total is 20.\n")
TANK = ("Use the dynamics library.\nA tank has a level (approximate length) and a flow (approximate speed).\n"
        "Continuously for each tank:\n  Its level changes at its flow.\n"
        "There is a tank called T whose level is 0 metres and whose flow is 1 metre per second.\n")
PARTY = ('A party has a title (text).\nThere is a party called Store whose title is "Shop".\n'
         'There is a party called Alice whose title is "Alice".\nThere is a party called Helper whose title is "Help".\n'
         'To purchase an amount (money):\n  This verb spends the amount.\n  Say "bought".\n')
CHANCE = "Use the random library.\nSeed randomness with 4.\n"
HORSES = ("A horse has a speed (number).\nA saddle has an owner (horse).\nThere is a horse called Rex whose speed is 1.\n"
          "There is a horse called Bess whose speed is 1.\nThere is a saddle called Plain whose owner is Rex.\n")
PAY = ("A worker has a historical salary (money).\nThere is a worker called Alice whose salary is $0.\n"
       'Set Alice\'s salary to $80, effective on the date "2025-01-01", recorded on the date "2025-01-01".\n')
DOGS = ("An animal has a weight (number).\nAn animal can be awake.\nA dog is a kind of animal.\n"
        "A puppy is a kind of dog.\nThere is a puppy called Rex whose weight is 10.\n")
COUNTED = 'Say "{the number of puppies} {the number of dogs} {the number of animals}".\n'
CARDS = ("Use the page library.\nAn item has a title (text).\nThere is an item called First whose title is \"first\".\n"
         "There is a panel called Box.\nA line is a kind of card.\nA line has an item (item).\n"
         "Inside Box:\n  Keep a line for each item:\n    item is the item.\n    wording is the item's title.\n")
BAG = 'A bag has some goods ({} of text).\nThere is a bag called Sack.\nAdd "a" to Sack\'s goods.\n'

STATES = {
    "property": state(["Add 5 to Gauge's reading."], DIAL),
    "mark": state(["Now Gauge is lit."], DIAL),
    "list property": state(['Add "b" to Sack\'s goods.', 'Remove "a" from Sack\'s goods.'], BAG.format("list")),
    "set property": state(['Add "b" to Sack\'s goods.'], BAG.format("set")),
    "map property": state(['Set the entry for "b" in Book\'s totals to 2.'],
                          "A tome has some totals (map from text to number).\nThere is a tome called Book.\n"),
    "list variable": state(['Remove "a" from names.', 'Add "a" to names.'],
                           'Let names be an empty list of text.\nAdd "a" to names.\nAdd "b" to names.\n',
                           "Say the first of names.\n"),
    "set variable": state(['Add "b" to tags.'], 'Let tags be an empty set of text.\nAdd "a" to tags.\n',
                          "Say the number of items in tags.\n"),
    "map variable": state(['Set the entry for "a" in totals to 2.'],
                          'Let totals be an empty map from text to number.\nSet the entry for "a" in totals to 1.\n',
                          'Say the entry for "a" in totals or else 0.\n'),
    "queue": state(['Add "Bo" to the back of waiting.', "Take the first of waiting as person."],
                   'Let waiting be an empty queue of text.\nAdd "Ada" to the back of waiting.\n',
                   "Say the first of waiting.\n"),
    "public variable": state(["Add 1 to tally."], "Let tally be 0.\n"),
    "unique value": state(['Set T1\'s code to "A3".'],
                          "A ticket has a code (text).\nNo two tickets may have the same code.\n"
                          'There is a ticket called T1 whose code is "A1".\n'),
    "made thing": state(["Let extra be a new dial whose reading is 3."], DIAL, "Say the number of dials.\n"),
    "removed thing": state(["Remove Gauge."], DIAL, "Say the number of dials.\n"),
    "made and removed": state(["Let extra be a new dial whose reading is 3.",
                               "Let other be a new dial whose reading is 4.", "Remove extra."], DIAL,
                              "Say the number of dials.\n"),
    "everything inside": state(["Remove Rex and everything inside it."], HORSES,
                               "Say the number of horses.\nSay the number of saddles.\n"),
    "thing property": state(["Set Plain's owner to Bess."], HORSES,
                            "Say the number of saddles whose owner is Rex.\n"),
    "history rule": state(["Add 5 to First's total."], ORDER + "An order's total may never decrease.\n"),
    "once rule": state(["Now First is shipped."], ORDER + "Once an order is shipped, it may never become cancelled.\n"),
    "event rule": state(["Now First is shipped."],
                        ORDER + "An order may never become cancelled before it is shipped.\n"),
    "append-only list": state(["Add First to Ledger's entries."],
                              "An entry has a permanent sequence (number).\n"
                              "A tome has some entries (append-only list of entries, unique by sequence).\n"
                              "There is an entry called First whose sequence is 1.\nThere is a tome called Ledger.\n",
                              "Say the number of items in Ledger's entries.\n"),
    "lifecycle": state(["If R's status is draft:", "  Set R's status to submitted."],
                       "A request status is one of draft, submitted, or shipped.\nA request status begins as draft.\n"
                       "A request status may move from draft to submitted.\n"
                       "A request status may move from submitted to shipped.\n"
                       "A request has a status (request status).\nThere is a request called R.\n",
                       "Say R's status.\n"),
    "allowance": state(["Reserve $5."], "To reserve an amount (money):\n  This verb spends the amount.\n",
                       wrap="Within an allowance of $50:"),
    "grant": state(["Authorize Helper on behalf of Alice to purchase up to $50."],
                   PARTY + "Only a party may purchase.\n"),
    "revoked grant": state(["Revoke Helper's authorization from Alice to purchase."],
                           PARTY + "Only a party may purchase.\n"
                           "Authorize Helper on behalf of Alice to purchase up to $50.\n"),
    "approximate value": state(["Set T's level to 5 metres."], TANK),
    "dynamics time": state(["Simulate every tank for 5 seconds with a step of 0.1 seconds."], TANK),
    "kept value": state(["Add 5 to Gauge's reading."],
                        "A dial has a reading (number) and a level (number).\nKeep each dial's level as its reading * 2.\n"
                        "There is a dial called Gauge whose reading is 1 and whose level is 2.\n",
                        "Say Gauge's level.\n"),
    "kept adjective": state(["Now Milk is done."],
                            "A card is a kind of thing.\nA card can be open.\nA card can be done.\n"
                            "There is a card called Milk.\nKeep each card open when the card is not done.\n",
                            "Say whether (Milk is open).\n"),
    "kept list": state(['There is a new item whose title is "second".'], CARDS, "Say the number of lines.\n"),
    "kept list item removed": state(["Remove First."], CARDS, "Say the number of lines.\n"),
    "settled block": state(["Add 5 to Gauge's reading."],
                           DIAL + "Let settles be 0.\nWhenever everything has settled:\n"
                           "  If Gauge's reading is more than 1 and settles is less than 1:\n    Add 1 to settles.\n",
                           "Say settles.\n"),
    "reaction": state(["Now Gauge is lit."],
                      DIAL + "Let glows be 0.\nWhenever a dial becomes lit:\n  Add 1 to glows.\n", "Say glows.\n"),
    "random draw": state(["Draw a whole number from 1 to 100 and let x be the result."], CHANCE),
    "random seed": state(["Seed randomness with 9."], CHANCE),
    "shuffle": state(["Shuffle cards."],
                     CHANCE + "Let cards be an empty list of numbers.\nAdd 1 to cards.\nAdd 2 to cards.\n"
                     "Add 3 to cards.\nAdd 4 to cards.\n"),
    "relationship": state(["Set Rin's supervisor to Kim."],
                          "A clinician has a supervisor (clinician, if any).\n"
                          "A junior (clinician) reports to a senior (clinician) when:\n"
                          "  the junior's supervisor is the senior.\n"
                          "There is a clinician called Lin.\nThere is a clinician called Kim.\n"
                          "There is a clinician called Rin whose supervisor is Lin.\n",
                          "Say whether Rin reports to Lin.\n"),
    "events": state(['Record a visit with identity "v2", event time "2026-01-02T10:00:00Z", sequence 2, guest "Alex".'],
                    "A visit event is called visited with guest (text).\nThe visit history is complete.\n"
                    'Record a visit with identity "v1", event time "2026-01-01T10:00:00Z", sequence 1, guest "Alex".\n',
                    'Say how many visit occurrences match guest "Alex".\n'),
    "belief": state(["According to Alice, Gauge is lit."], DIAL + PARTY),
    "obligation": state(["Record that Store owes Alice a delivery within 30 seconds."], PARTY),
    "historical": state(['Set Alice\'s salary to $95, effective on the date "2025-02-01", '
                         'recorded on the date "2025-02-01".'], PAY,
                        "Say the number of items in the history of Alice's salary.\n"),
    "correction": state(['Correct Alice\'s salary to $90, effective on the date "2025-01-01", '
                         'recorded on the date "2025-01-15", by "Payroll".'], PAY, "Say Alice's salary.\n"),
    "forgotten value": state(["Forget Ada's note."],
                             "A person has a forgettable note (text, if any).\n"
                             'There is a person called Ada whose note is "x".\n'),
    "narrow kind add": state(["Add 5 to Rex's weight."], DOGS, "Say Rex's weight.\n"),
    "narrow kind set": state(["Set Rex's weight to 30."], DOGS, "Say Rex's weight.\n"),
    "narrow kind now": state(["Now Rex is awake."], DOGS, "Say whether (Rex is awake).\n"),
    "narrow kind no longer": state(["Now Rex is not awake."], DOGS + "Now Rex is awake.\n",
                                   "Say whether (Rex is awake).\n"),
    "narrow kind make": state(["There is a new puppy whose weight is 3."], DOGS, COUNTED),
    "narrow kind remove": state(["Remove Rex."], DOGS, COUNTED),
    "list of things": state(["Add First to Home's guests."],
                            'A pet has a title (text).\nThere is a pet called First whose title is "first".\n'
                            "A kennel has some guests (list of pets).\nThere is a kennel called Home.\n",
                            "Say the number of items in Home's guests.\n"),
    "revision": state(["Install summer rates."],
                      "To calculate discount for a purchase (money), giving (money):\n  This verb may be rewritten.\n"
                      "  This verb works only when the purchase is at least $0.\n  This verb changes nothing.\n"
                      "  This verb produces no external effects.\n  This verb never fails.\n"
                      "  By the end, the answer is at least $0.\n  The answer is 10% of the purchase.\n"
                      "A revision called summer rates for calculate discount:\n  The answer is 5% of the purchase.\n"
                      "To show the discount:\n  Calculate discount for $100 and let shown be the result.\n"
                      "  Say shown.\n", "Show the discount.\n", inline=True),
    "live upgrade": state(["Install tier field."],
                          "An account has a balance (money).\nThere is an account called Main whose balance is $150.\n"
                          "A revision called tier field for account:\n"
                          '  Add a tier (text) starting as "vip" when its balance is at least $100, otherwise "standard".\n',
                          inline=True),
    "snapshot restore": state(["Restore the world to base."],
                              DIAL + "Let base be a snapshot of the world.\nSet Gauge's reading to 2.\n",
                              "Say Gauge's reading.\n", inline=True),
}

FAILED = "If that fails:\n  Add 0 to mishaps.\n"


def body(each):
    return each["change"] if each["inline"] else "Disturb.\n"


def header(each):
    verb = "" if each["inline"] else "To disturb:\n" + indented(each["change"])
    return "Use structured English.\nLet mishaps be 0.\n" + each["before"] + verb


def tried(change):
    return "Try:\n" + indented(change + 'Fail because "no".') + FAILED


WRAPPED = {
    "try": tried,
    "waiting try": lambda change: ("Meanwhile:\n  Wait 9 seconds.\nTry:\n"
                                   + indented(change + 'Wait 1 second.\nFail because "no".') + FAILED),
    "together": lambda change: "Try:\n  Together as one change:\n" + indented(change + 'Fail because "no".', "    ")
    + FAILED,
    "undo": lambda change: 'Do as a step called "outer":\n' + indented(change) + 'Undo the step called "outer".\n',
}


def around(each, change):
    """Run the change, with the world pictured just before and just after it."""
    rest = 'Say "before".\n' + each["probe"] + 'Say "middle".\n' + change + 'Say "after".\n' + each["probe"] + 'Say "end".\n'
    if each["wrap"]:
        rest = each["wrap"] + "\n" + indented(rest)
    program = compile_source(header(each) + rest)
    said, worlds, pictures = [], [], {}

    def out(text):
        said.append(text)
        if text in ("before", "after"):
            pictures[text] = picture(worlds[0])

    made = runtime.World.__init__

    def noted(world, *args, **kwargs):
        made(world, *args, **kwargs)
        worlds.append(world)

    runtime.World.__init__ = noted
    try:
        program.run(out=out, simulated=True, seed=1)
    finally:
        runtime.World.__init__ = made
    start, middle, after, end = (said.index(word) for word in ("before", "middle", "after", "end"))
    return pictures["before"], pictures["after"], said[start + 1:middle], said[after + 1:end]


class Encoded:
    def encode(self, outputs):
        return outputs


def served(each, fail):
    """Carry the change out as a served place carries out one request."""
    lines = body(each) + ('Fail because "no".\n' if fail else "")
    program = compile_source(header(each) + "To serve:\n" + indented(lines))
    world = program.run(out=lambda text: None, simulated=True, seed=1)
    place = PlaceServerState.__new__(PlaceServerState)
    place.world, place.compiler, place.state_path = world, program.compiler, None
    place.idempotency_store, place.execution_counts = {}, {}
    place.crossings = {"x": ({"inputs": [], "outputs": []}, place._find_handler("serve"), None, Encoded())}
    before = picture(world)
    try:
        place._carry_out_whole("x", "key", {})
    except Exception:
        if not fail:
            raise
    return before, picture(world)


DRAWN = {"random_seed", "rng_state"}
NUMBERED = {"grants_made"}
UNDONE_KEEPS = {
    "random draw": DRAWN,
    "random seed": DRAWN,
    "shuffle": DRAWN,
    "made thing": NUMBERED,
    "made and removed": NUMBERED,
    "kept list": {"made"},
    "belief": {"belief_clock"},
    "settled block": {"globals"},
}
FORGOTTEN = {"things", "forgotten_fields"}
TOP_LEVEL = "belong at the top level"
NOT_UNDONE = "that can't be undone"
REFUSED = {
    ("history rule", "undo"): "may never decrease",
    ("append-only list", "undo"): "must keep every item",
    ("lifecycle", "undo"): "may not move from submitted to draft",
    ("grant", "undo"): NOT_UNDONE,
    ("revoked grant", "undo"): NOT_UNDONE,
    ("events", "undo"): NOT_UNDONE,
    ("obligation", "undo"): NOT_UNDONE,
    ("historical", "undo"): NOT_UNDONE,
    ("correction", "undo"): NOT_UNDONE,
    ("forgotten value", "undo"): "something was forgotten",
    ("belief", "waiting try"): "cannot be recorded in a Try that may suspend",
    ("snapshot restore", "request"): "changes only",
    **{(name, mechanism): TOP_LEVEL for name in ("revision", "live upgrade")
       for mechanism in ("try", "waiting try", "together", "request")},
    **{(name, "undo"): "cannot be undone" for name in ("revision", "live upgrade")},
}
CELLS = tuple(WRAPPED) + ("request",)


def plainly(value):
    """The same value with the numbers of generated names and the addresses of objects left out."""
    if isinstance(value, tuple):
        if len(value) == 4 and value[0] == "thing":
            return ("thing", value[1], re.sub(r" \d+$", "", value[2]))
        if len(value) == 2 and value[0] in ("ReferenceType", "'world_id'"):
            return value[0]
        return tuple(plainly(each) for each in value)
    return re.sub("0x[0-9a-f]+|\x00\\d+|\\\\x00\\d+", "", value) if isinstance(value, str) else value


def outcome(each, rest):
    """What the program leaves behind and says: the things, the variables and the lines."""
    if each["wrap"]:
        rest = each["wrap"] + "\n" + indented(rest)
    out = []
    world = compile_source(header(each) + rest).run(out=out.append, simulated=True, seed=1)
    things = sorted(repr((kind, re.sub(r" \d+$", "", thing.name), thing.removed, sorted(thing.marks),
                          plainly(canon(thing.fields))))
                    for kind, items in world.things.items() for thing in items)
    return things, plainly(canon(world.globals.vars)), [line for line in out if line.strip()]


def compared(each):
    """For each way of waiting, the program that waits and the one that should end the same."""
    change, end = body(each), "Wait 20 seconds.\n" + each["probe"]
    idle = "Meanwhile:\n  Wait 9 seconds.\n"
    other = "Meanwhile:\n  Wait 0.5 seconds.\n" + indented(change)
    wait, fail = "Wait 1 second.\n", 'Fail because "no".\n'

    def block(*lines):
        return "Try:\n" + indented("".join(lines)) + "If that fails:\n  Say the problem.\n" + end

    yield "wait after", idle + block(change, wait), idle + block(change)
    yield "wait, fail", idle + block(change, wait, fail), idle + block(fail)
    yield "wait before and after", idle + block(wait, change, wait, wait), idle + block(change)
    yield "others too", other + block(change, wait), other + block(change)
    yield "others too, fail", other + block(change, wait, fail), other + block(fail)


NEVER_WAITS = ("revision", "live upgrade", "belief")
CLASHES = "could clash over"
REFUSES_TWICE = ("removed thing", "everything inside", "narrow kind remove", "kept list item removed")
ENDS_OTHERWISE = {
    ("forgotten value", "wait, fail"),
    ("obligation", "wait before and after"),
    ("shuffle", "others too"),
    ("reaction", "others too"),
    ("append-only list", "others too"),
    *((name, "others too") for name in REFUSES_TWICE),
    ("snapshot restore", "others too"),
    ("snapshot restore", "others too, fail"),
}


class Waiting(unittest.TestCase):
    maxDiff = None

    def test_a_try_that_waits_ends_as_one_that_does_not(self):
        for name, each in STATES.items():
            if name in NEVER_WAITS:
                continue
            for case, waits, plain in compared(each):
                if (name, case) in ENDS_OTHERWISE:
                    continue
                with self.subTest(state=name, case=case):
                    if name in ("queue", "dynamics time") and case == "others too":
                        self.assertIn(CLASHES, "".join(outcome(each, waits)[2]))
                        if name == "dynamics time":
                            self.assertIn("T's level", "".join(outcome(each, waits)[2]))
                    else:
                        self.assertEqual(outcome(each, waits), outcome(each, plain))


class PutBack(unittest.TestCase):
    maxDiff = None

    def cell(self, name, mechanism):
        each = STATES[name]
        if mechanism == "request":
            before, after = served(each, False)
            self.assertTrue(differ(before, after), "the change did not happen")
            before, after = served(each, True)
            return differ(before, after)
        control = around(each, body(each))
        self.assertTrue(differ(control[0], control[1]) or control[2] != control[3], "the change did not happen")
        before, after, was, now = around(each, WRAPPED[mechanism](body(each)))
        if mechanism == "undo":
            return differ(before, after) - {"undo_steps"}
        self.assertEqual(now, was)
        return differ(before, after)

    def left_behind(self, name, mechanism):
        left = self.cell(name, mechanism)
        if mechanism == "undo":
            return left - UNDONE_KEEPS.get(name, set())
        if name == "forgotten value":
            return left - FORGOTTEN
        return left - NUMBERED if name == "grant" or name == "revoked grant" else left

    def test_every_state_under_every_mechanism(self):
        for name, each in STATES.items():
            for mechanism in CELLS:
                if mechanism == "request" and each["wrap"]:
                    continue
                with self.subTest(state=name, mechanism=mechanism):
                    refusal = REFUSED.get((name, mechanism))
                    if refusal is None:
                        self.assertEqual(self.left_behind(name, mechanism), set())
                    else:
                        with self.assertRaisesRegex(EnglishError, refusal):
                            self.cell(name, mechanism)


if __name__ == "__main__":
    unittest.main()
