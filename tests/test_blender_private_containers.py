"""Containers changed under a private check, then read into public state: each program compiles with a public
condition in its place, and is refused, or says the same whatever the private value is."""

import itertools
import re
import unittest
import zlib

from englishscript import EnglishError, compile_source

HEAD = '''Use the random library.
A pet has a private weight (number) and an age (number).
A pet can be tame.
A lobby has a count (number).
A toy has an age (number).
A toy can be tame.
A crate is a record with some mates (list of KIND).
There is a lobby called Front whose count is 0.
There is a pet called Rex whose weight is WEIGHT and whose age is 3.
There is a pet called Tom whose weight is 5 and whose age is 4.
Now Tom is tame.
There is a toy called Dot whose age is 3.
There is a toy called Tim whose age is 4.
Now Tim is tame.
'''
PRIVATE = "If Rex's weight is more than 5:\n"
PUBLIC = "If Rex's age is more than 2:\n"
TAIL = "Say Front's count.\n"


def make(type_, empty, fill, spare, items, changes, rows=None):
    return {"type": type_, "empty": empty, "fill": fill, "spare": spare, "items": items, "changes": changes,
            "rows": rows}


LIST_CHANGES = {
    "set": "Set item 1 of X to Tom.", "add": "Add Tom to X.", "remove": "Remove Rex from X.",
    "take": "Remove the first item from X.", "sort": "Set X to X in reverse order of age.", "shuffle": "Shuffle X.",
    "empty": "Set X to an empty list of pets.", "replace": "Set X to a list of Tom.", "add each": "Add each of spare to X.",
}
CONTAINERS = {
    "list": make("list of pets", "an empty list of pets", "Set X to a list of Rex and Tom.",
                 "Let spare be a list of Tom.", "X", LIST_CHANGES),
    "set": make("set of pets", "an empty set of pets", "Set X to a set of Rex and Tom.", "Let spare be a set of Tom.", "X",
                {"add": "Add Tom to X.", "remove": "Remove Rex from X.", "empty": "Set X to an empty set of pets.",
                 "replace": "Set X to a set of Tom.", "sort": "Set X to X in reverse order of age.", "set": "Set X to spare."}),
    "queue": make("queue of pets", "an empty queue of pets",
                  "Add Rex to the back of X.\nAdd Tom to the back of X.", "Let spare be an empty queue of pets.", "X",
                  {"add": "Add Tom to the back of X.", "take": "Take the first of X as gone.",
                   "remove": "Remove Rex from X.", "empty": "Set X to an empty queue of pets.", "replace": "Set X to spare."}),
    "map values": make("map from number to pet", "an empty map from number to pet",
                       "Set the entry for 1 in X to Rex.\nSet the entry for 2 in X to Tom.",
                       "Let spare be an empty map from number to pet.\nSet the entry for 7 in spare to Tom.",
                       "(the values of X)",
                       {"set": "Set the entry for 1 in X to Tom.", "add": "Set the entry for 3 in X to Tom.",
                        "remove": "Remove the entry for 1 from X.", "empty": "Set X to an empty map from number to pet.",
                        "replace": "Set X to spare."}),
    "map keys": make("map from pet to number", "an empty map from pet to number", "Set the entry for Rex in X to 1.",
                     "Let spare be an empty map from pet to number.\nSet the entry for Tom in spare to 2.",
                     "(the keys of X)",
                     {"set": "Set the entry for Rex in X to 2.", "add": "Set the entry for Tom in X to 1.",
                      "remove": "Remove the entry for Rex from X.", "empty": "Set X to an empty map from pet to number.",
                      "replace": "Set X to spare."}),
    "list of lists": make("list of lists of pets", "an empty list of lists of pets",
                          "Let row be a list of Rex.\nAdd row to X.", "Let spare be a list of Tom.", None,
                          {"add": "Add spare to X.", "set": "Set item 1 of X to spare.", "remove": "Remove item 1 from X.",
                           "empty": "Set X to an empty list of lists of pets."}, rows="X"),
    "map of lists": make("map from number to list of pets", "an empty map from number to list of pets",
                         "Let row be a list of Rex.\nSet the entry for 1 in X to row.", "Let spare be a list of Tom.", None,
                         {"add": "Add Tom to the entry for 1 in X.", "set": "Set the entry for 1 in X to spare.",
                          "new entry": "Set the entry for 2 in X to spare.", "remove": "Remove the entry for 1 from X.",
                          "take": "Remove Rex from the entry for 1 in X.",
                          "empty": "Set X to an empty map from number to list of pets."}, rows="(the values of X)"),
    "record": make("crate", "a crate whose mates are a list of Rex", "Set X to a crate whose mates are a list of Rex.",
                   "Let spare be a crate whose mates are a list of Tom.", "X's mates",
                   {"set": "Set X to a crate whose mates are a list of Tom.",
                    "copy": "Set X to a copy of X whose mates are spare's mates.", "replace": "Set X to spare.",
                    "empty": "Set X to a crate whose mates are an empty list of pets."}),
}
READS = {
    "loop": "For each p in I:\n  Add p's age to Front's count.",
    "count": "Set Front's count to the number of items in I.",
    "first": "Let one be the first of I.\nIf one is not nothing:\n  Set Front's count to one's age.",
    "last": "Let one be the last of I.\nIf one is not nothing:\n  Set Front's count to one's age.",
    "item": "Let one be item 2 of I.\nIf one is not nothing:\n  Set Front's count to one's age.",
    "pick": "Pick from I and let one be the result.\nIf one is not nothing:\n  Set Front's count to one's age.",
    "where": "Set Front's count to the number of items in (I where each q's age is 3).",
    "whose": "Set Front's count to the number of items in (I whose age is 3).",
    "that is": "Set Front's count to the number of items in (I that are tame).",
    "empty": "If I is empty:\n  Set Front's count to 1.",
    "member": "If Tom is in I:\n  Set Front's count to 1.",
    "every": "If for every q in I, q's age is 4:\n  Set Front's count to 1.",
    "no": "If for no q in I, q's age is 4:\n  Set Front's count to 1.",
    "at least one": "If for at least one q in I, q's age is 4:\n  Set Front's count to 1.",
    "total": "Set Front's count to the total of (the age of each pet in I).",
    "sorted": "Let line be I in order of age.\nSet Front's count to the number of items in line.",
    "largest": "Set Front's count to the largest of (the age of each pet in I) or else 0.",
    "average": "Set Front's count to the average of (the age of each pet in I) or else 0.",
    "ages": "Let line be the age of each pet in I.\nSet Front's count to the number of items in line.",
    "unique": "Set Front's count to the number of items in (the unique items of I).",
    "slice": "Set Front's count to the number of items in (items 2 to 5 of I).",
    "first ones": "Set Front's count to the number of items in (the first 5 of I).",
    "last ones": "Set Front's count to the number of items in (the last 5 of I).",
    "reversed loop": "For each p in (I in reverse order of age):\n  Add p's age to Front's count.",
    "at loop": "For each p at spot in I:\n  Add spot to Front's count.",
    "where loop": "For each p in (I where each q's age is 3):\n  Add p's age to Front's count.",
    "text": "Let words be \"{I}\".\nSet Front's count to the length of words.",
    "copy": "Let line be I.\nSet Front's count to the number of items in line.",
    "given back": "To work out the picked (list of pets):\n  The answer is I.\nSet Front's count to the number of items in the picked.",
    "worked out": "To work out the size (number):\n  The answer is the number of items in I.\nSet Front's count to the size.",
    "role": "To tally a roll (list of pets):\n  Set Front's count to the number of items in the roll.\nTally I.",
    "strand": "Meanwhile:\n  Set Front's count to the number of items in I.\nWait for 2 seconds.",
    "worker": 'Supervise worker "w" with up to 1 restart in 10 seconds, waiting 1 second between attempts:\n'
              "  Set Front's count to the number of items in I.\nWait for 2 seconds.",
    "kept": "Keep Front's count as the number of items in I.",
    "undecided": "It is undecided how to work out the size (number) of a lobby:\n"
                 "  By one, use the number of items in I.\n  By two, use the number of items in I.\n"
                 "Until decided, if they disagree:\n  Say \"differ\".\nSet Front's count to the size of Front.",
    "after wait": "Meanwhile:\n  Wait for 2 seconds.\nWait for 1 second.\nSet Front's count to the number of items in I.",
}
ROW_READS = {
    "rows": "Set Front's count to the number of items in R.",
    "rows empty": "If R is empty:\n  Set Front's count to 1.",
    "nested loop": "For each inner in R:\n  For each p in inner:\n    Add p's age to Front's count.",
    "nested count": "For each inner in R:\n  Add the number of items in inner to Front's count.",
    "first row": "Let inner be the first of R.\nIf inner is not nothing:\n  Set Front's count to the number of items in inner.",
    "rows after wait": "Meanwhile:\n  Wait for 2 seconds.\nWait for 1 second.\nSet Front's count to the number of items in R.",
}
OPTIONAL = {
    "changes": {"set": "Set X to Tom.", "remove": "Set X to nothing."},
    "reads": {
        "there": "If X is not nothing:\n  Set Front's count to 1.",
        "missing": "If X is nothing:\n  Set Front's count to 1.",
        "value": "If X is not nothing:\n  Set Front's count to X's age.",
        "or else": "Let one be X or else Tom.\nSet Front's count to one's age.",
        "is": "If X is Tom:\n  Set Front's count to 1.",
        "into list": "Let line be an empty list of pets.\nIf X is not nothing:\n  Add X to line.\n"
                     "Set Front's count to the number of items in line.",
    },
}


def placed(text, name):
    return re.sub(r"\bX\b", name, text)


def as_toys(text):
    for old, new in (("pets", "toys"), ("Rex", "Dot"), ("Tom", "Tim"), (" pet)", " toy)"), ("to pet", "to toy"),
                     ("from pet", "from toy"), ("each pet in", "each toy in"), ("(pet, if any)", "(toy, if any)")):
        text = text.replace(old, new)
    return text


def as_numbers(text):
    for old, new in (("lists of pets", "lists of numbers"), ("list of pets", "list of numbers"),
                     ("set of pets", "set of numbers"), ("queue of pets", "queue of numbers"),
                     ("to pet", "to number"), ("from pet", "from number"), ("(pet, if any)", "(number, if any)"),
                     ("the age of each pet in ", ""), ("'s age", ""), (" of age", " "), ("Rex", "3"), ("Tom", "4")):
        text = text.replace(old, new)
    return re.sub(r" in (reverse )?order (?=[.)\n:]|$)", lambda m: f" in {m[1] or ''}order", text)


def programs():
    for element, turned in (("pet", str), ("toy", as_toys), ("number", as_numbers)):
        for name, setup, change, reading in shapes():
            yield (f"{element} | {name}", [turned(line) for line in setup], turned(change), turned(reading),
                   {"pet": "pets", "toy": "toys", "number": "numbers"}[element])


def shapes():
    for (kind, spec), place in itertools.product(CONTAINERS.items(), ("variable", "property")):
        name = "box" if place == "variable" else "S's box"
        setup = [f"Let box be {spec['empty']}."] if place == "variable" else \
            [f"A shelf has a box ({spec['type']}).", f"There is a shelf called S whose box is {spec['empty']}."]
        setup += [placed(spec["fill"], name), spec["spare"]]
        if spec["items"] is None:
            reads = {read: text.replace("R", placed(spec["rows"], name)) if False else
                     re.sub(r"\bR\b", lambda _: placed(spec["rows"], name), text) for read, text in ROW_READS.items()}
        else:
            items = placed(spec["items"], name)
            reads = {read: re.sub(r"\bI\b", lambda _, i=items: i, text) for read, text in READS.items()}
        for (change, sentence), (read, reading) in itertools.product(spec["changes"].items(), reads.items()):
            yield f"{kind} | {place} | {change} | {read}", setup, placed(sentence, name), reading
        for change in ("add", "remove"):
            if change in spec["changes"]:
                verb = f"To alter:\n  {placed(spec['changes'][change], name)}"
                for read, reading in reads.items():
                    yield f"{kind} | {place} | {change} by verb | {read}", [*setup, verb], "Alter.", reading
    for place in ("variable", "property"):
        name = "box" if place == "variable" else "S's box"
        setup = ["Let box (pet, if any) be Rex."] if place == "variable" else \
            ["A shelf has a box (pet, if any).", "There is a shelf called S whose box is Rex."]
        for (change, sentence), (read, reading) in itertools.product(OPTIONAL["changes"].items(), OPTIONAL["reads"].items()):
            yield f"optional | {place} | {change} | {read}", setup, placed(sentence, name), placed(reading, name)


def source(setup, change, reading, condition, weight, kinds="pets"):
    body = "".join(f"  {line}\n" for line in change.split("\n"))
    return HEAD.replace("WEIGHT", weight).replace("KIND", kinds) + "\n".join(setup) + "\n" + condition + body + reading + "\n" + TAIL


def compiled(text):
    try:
        return compile_source(text, prove=False), ""
    except EnglishError as error:
        return None, error.message
    except Exception as error:
        return None, f"CRASH {type(error).__name__}: {error}"


def said(program):
    out = []
    try:
        program.run(out=out.append, simulated=True, seed=3)
    except Exception as error:
        out.append(f"stopped: {type(error).__name__}")
    return out


def judge(setup, change, reading, kinds):
    program, why = compiled(source(setup, change, reading, PUBLIC, "1", kinds))
    if program is None:
        return "invalid", why
    low, why = compiled(source(setup, change, reading, PRIVATE, "1", kinds))
    if low is None:
        return "refused", why
    high, _ = compiled(source(setup, change, reading, PRIVATE, "9", kinds))
    one, two = said(low), said(high)
    return ("LEAK" if one != two else "accepted"), f"{one} / {two}"


FOUND = (
    "pet | list | variable | add | total", "pet | queue | variable | remove | average",
    "pet | map values | property | empty | total", "pet | map keys | variable | replace | ages",
    "pet | set | property | remove | loop", "pet | set | property | replace | at loop",
    "number | map of lists | variable | add | nested count", "toy | map of lists | variable | take | nested loop",
)
EVERY = 9


class PrivateContainers(unittest.TestCase):
    def check(self, chosen):
        leaks, valid = [], 0
        for name, setup, change, reading, kinds in chosen:
            verdict, detail = judge(setup, change, reading, kinds)
            valid += verdict != "invalid"
            if verdict == "LEAK":
                leaks.append(f"{name}: {detail}")
        self.assertEqual(leaks, [])
        return valid

    def test_the_ways_found_to_leak(self):
        chosen = [each for each in programs() if each[0] in FOUND]
        self.assertEqual(sorted(each[0] for each in chosen), sorted(FOUND))
        for name, setup, change, reading, kinds in chosen:
            with self.subTest(name):
                low, high = (compiled(source(setup, change, reading, PRIVATE, weight, kinds))[0] for weight in "19")
                if low is not None:
                    self.assertEqual(said(low), said(high))

    def test_a_sample_of_containers_changes_and_reads(self):
        chosen = [each for each in programs() if zlib.crc32(each[0].encode()) % EVERY == 0]
        self.assertGreater(self.check(chosen), len(chosen) / 3)


if __name__ == "__main__":
    unittest.main()
