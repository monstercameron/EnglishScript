"""Every feature works inside every other one, or is refused for a reason that is listed here.

A new refusal, a listed one that has gone, a wrong value, a crash and a hang all fail. `python -m tests.mixing
--show OUTER INNER` prints a program and what it does, and `--triples` tries three features at a time.

REFUSALS has the message, the outer features and the inner ones. OPEN has faults that are known and not fixed yet, by
their number in the list of findings: take a line out when it is fixed. DEEPER has refusals that only three features
together can meet; the last, about the square root, is part of finding 154. LATER has what is given later: a kept value at the end of the turn, and a reaction that asks a model
once the reply has come.
"""

import itertools
import re
import unittest
from concurrent.futures import ProcessPoolExecutor

from tests.mixing import FEATURES, every, result_of


BLOCKS = ("if, otherwise, try, recovery, step, one change, at the same time, every, wait, for each, repeat, while, "
          "depending on, decided question, allowance, generator, verb, passed verb, held verb, reaction")
WAITING = "wait, every, at the same time, each at the same time"

REFUSALS = (
    (r"You cannot store private data \(.* private code\) in .*not marked private or confidential\.",
     BLOCKS + ", each at the same time, suppose, look ahead, kept value, record, relation, undecided way", "private value"),
    (r"You cannot send private data \(.* private code\) to a model\.", "opinion", "private value"),
    (r"Sending to a failure message runs only when the private check .* would reveal private information\.",
     "text, dated property, queue, find", "private value"),
    (r"A reversible step cannot wait or pause while running", "step", WAITING),
    (r"A reversible step cannot ask, because the answer takes time", "step", "opinion"),
    (r"A step can't be done inside another step\.", "step", "step"),
    (r"This step records an event or makes an obligation, and that can't be undone\.", "step", "dated property"),
    (r'Inside "Together as one change:", you cannot wait or start concurrent strands', "one change", WAITING),
    (r'Inside "Together as one change:", you cannot perform an external action: line \d+ asks a model\.', "one change", "opinion"),
    (r'A reaction is carried out at once, so ".*" can\'t be used inside one\.', "reaction", WAITING),
    (r'Two strands of this loop could clash over ("[a-z ]+"|what a verb it is given does): ', "each at the same time",
     BLOCKS + ", dated property, relation, undecided way, kept value"),
    (r'Inside "(Suppose|Imagine|Look ahead):", a program may not contact the web, write files, wait,',
     "suppose, imagine, look ahead", WAITING),
    (r'Inside "(Suppose|Imagine):" nothing is real, but the steps for an open question would act on the real world',
     "suppose, imagine", "undecided way"),
    (r'Inside "Look ahead:", options and rules must be pure .* without model', "look ahead", "opinion"),
    (r"Cannot adapt an imagined value to reality inside an imaginary world\.", "imagine", "imagine"),
    (r'This sentence names ".*" but may be put back while a question is open',
     "variable, returning verb, opinion, approximate, known value, list, record, chapter verb", "undecided way"),
    (r"The active allowance cannot call a listener without a declared execution profile\.", "allowance", "opinion"),
    (r"A fill-in can't contain quotes", "opinion", "map"),
)

OPEN = (
    (150, r'More than one is meant here, so write "trays"\.', "known value", BLOCKS),
    (151, r'"Otherwise" has to come straight after an "If" block\.', "otherwise", "dated property"),
    (151, r'A "Try:" block needs an "If that fails:"', "recovery", "dated property"),
    (152, r"Historical property names collide across their generated logs\.", "dated property", "dated property"),
    (153, r'Inside "Look ahead:", a program cannot read external sources\.', "look ahead", "dated property"),
    (154, r"A bracket was opened but not closed", "dated property", "approximate"),
    (154, r"A bracket was opened but not closed", "approximate", "dated property"),
)

DEEPER = (
    r"This sentence changes real state because of an imagined value",
    r'".*" changes real state here because of an imagined value: ',
    r"Cannot adapt an imagined value under an imagined condition\.",
    r'Verb ".*" waits while running, and a reversible step cannot wait\.',
    r"Outside effect \(model\) directly inside a reversible step cannot be undone",
    r"This step can set off the reaction on line \d+, which asks a model on line \d+ and has no compensation\.",
    r"This step changes a historical value, and that can't be undone\.",
    r'Inside "Together as one change:", (it uses .*, which|a change can trigger a reaction .* that) (waits|asks a model)',
    r'Inside "Look ahead:", options and rules cannot call a (model|verb or workout that asks a model) or judge\.',
    r'Inside "Look ahead:" nothing is real, but the steps for an open question would act on the real world',
    r'Nothing has a property called "square root"\.',
)

LATER = {(outer, "kept value"): "0" for outer in (BLOCKS + ", imagine, look ahead").split(", ")}
LATER["reaction", "opinion"] = "0"
LATER["suppose", "kept value"] = "wrong inside the Suppose"


def given_later(names, kind, detail):
    """Whether this result of any number of features is one that comes from such a value."""
    waits = {"opinion", *WAITING.split(", ")}
    late = "kept value" in names[1:] or "reaction" in names and waits & set(names[names.index("reaction") + 1:])
    return bool(late) and (kind == "wrong" or kind == "refused" and detail.startswith("wrong"))


def stopped_while_running(names, kind, detail, messages):
    """Whether two of these features refuse each other as the program runs, where a Try or a Look ahead goes on without."""
    refused = any(pair in messages for pair in itertools.combinations(names, 2))
    return refused and ("try" in names and detail == "wrong: the Try failed"
                        or "look ahead" in names and kind == "wrong" and detail == ["0"])


def expected():
    found = {}
    for message, outers, inners in (*REFUSALS, *(entry[1:] for entry in OPEN)):
        for outer in outers.split(", "):
            for inner in inners.split(", "):
                if (outer, inner) in found:
                    raise ValueError(f"{outer} > {inner} is listed twice")
                found[outer, inner] = message
    return found


def fault_in(names, kind, detail, messages):
    """What is wrong with this result, or None."""
    if names in LATER:
        fits = kind == "wrong" and detail == [LATER[names]] or kind == "refused" and detail == LATER[names]
        return None if fits else f"{kind}, {detail}, where the value was given later before"
    if names in messages:
        if kind == "refused" and re.search(messages[names], detail):
            return None
        return f"{kind}, {detail}, where it was refused before with {messages[names]}"
    return None if kind == "runs" else f"{kind}: {detail}"


class MixingTests(unittest.TestCase):
    def test_every_feature_alone_and_inside_every_other(self):
        messages = expected()
        programs = [*every(1), *every(2)]
        with ProcessPoolExecutor(2) as pool:
            results = pool.map(result_of, programs, chunksize=25)
            faults = [f"{' > '.join(names)}: {fault}" for names, (kind, detail) in zip(programs, results)
                      if (fault := fault_in(names, kind, detail, messages))]
        self.assertEqual(faults, [], "\n" + "\n".join(faults))

    def test_the_lists_name_only_features(self):
        self.assertLessEqual({name for pair in (*expected(), *LATER) for name in pair}, set(FEATURES))


if __name__ == "__main__":
    unittest.main()
