"""Every feature works inside every other one, or is refused for a reason that is listed here.

A new refusal, a listed one that has gone, a wrong value, a crash and a hang all fail. `python -m tests.mixing
--show OUTER INNER` prints a program and what it does, and `--triples` tries three features at a time. The other tests
take a small sample; `--check` with again, agree, chapter, example, private or beside goes through every program.

REFUSALS has the message, the outer features and the inner ones. OPEN has faults that are known and not fixed yet, by
their number in the list of findings: take a line out when it is fixed. DEEPER has refusals that only three features
together can meet. LATER has what is given later: a kept value at the end of the turn, and a reaction that asks a model
once the reply has come.
"""

import itertools
import re
import unittest
from concurrent.futures import ProcessPoolExecutor

from tests.mixing import (CHECKS, FEATURES, SAFE, SECRETS, SENDING, START, compiled, every, result_of, sampled,
                          under_seeds)


BLOCKS = ("if, otherwise, try, recovery, step, one change, at the same time, race, every, wait, for each, repeat, while, "
          "depending on, decided question, open question, allowance, generator, verb, passed verb, held verb, reaction")
WAITING = "wait, every, at the same time, race, each at the same time"

REFUSALS = (
    (r"You cannot store private data \(.* private code\) in .*not marked private or confidential\.",
     BLOCKS + ", each at the same time, suppose, look ahead, kept value, record, relation, undecided way, paired, estimate, dependency rule",
     "private value"),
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
    (r"Two strands of this loop could clash over (\"[a-z ']+\"|what a verb it is given does): ", "each at the same time",
     BLOCKS + ", dated property, relation, undecided way, kept value, paired, dependency rule"),
    (r'Inside "(Suppose|Imagine|Look ahead):", a program may not contact the web, write files, wait,',
     "suppose, imagine, look ahead", WAITING),
    (r'Inside "(Suppose|Imagine):" nothing is real, but the steps for an open question would act on the real world',
     "suppose, imagine", "undecided way, open question"),
    (r'Inside "Look ahead:", options and rules must be pure .* without model', "look ahead", "opinion"),
    (r"Two strands of this loop could clash over which things there are: ", "each at the same time", "estimate"),
    (r'Inside "(Suppose|Imagine|Look ahead):", a program may not contact the web, write files, wait,',
     "suppose, imagine, look ahead", "sandbox"),
    (r"Cannot adapt an imagined value to reality inside an imaginary world\.", "imagine", "imagine, forecast, comparison"),
    (r'This sentence names ".*" but may be put back while a question is open',
     "variable, returning verb, opinion, approximate, known value, list, record, chapter verb, estimate, forecast, comparison, forecasting verb, sandbox",
     "undecided way"),
    (r"The active allowance cannot call a listener without a declared execution profile\.", "allowance", "opinion"),
    (r"A fill-in can't contain quotes", "opinion", "map, comparison"),
)

UNRECORDED = ("generator, passed verb, look ahead, contract provider, approximate, known value, forecast, "
              "comparison, forecasting verb, sandbox")
OPEN = (
    (412, r"I can't tell whether the [a-z]+ crate's load depends on the [a-z]+ rack's depth: ", UNRECORDED,
     "dependency rule"),
    (412, r"I can't tell whether the [a-z]+ crate's load depends on the [a-z]+ rack's depth: ", "dependency rule",
     UNRECORDED + ", worked-out verb value"),
    (413, r'The blue crate\'s load depends on the blue rack\'s depth, .* line \d+ "Try:" makes', "try", "dependency rule"),
)

DEEPER = (
    r"This sentence changes real state because of an imagined value",
    r"This reaction waits and could meet an open question",
    r'".*" changes real state here because of an imagined value: ',
    r"Cannot adapt an imagined value under an imagined condition\.",
    r'Verb ".*" waits while running, and a reversible step cannot wait\.',
    r"Outside effect \(model\) directly inside a reversible step cannot be undone",
    r"This step can set off the reaction on line \d+, which asks a model on line \d+ and has no compensation\.",
    r"This step changes a historical value, and that can't be undone\.",
    r'Inside "Together as one change:", (it uses .*, which|a change can trigger a reaction .* that) (waits|asks a model)',
    r'Inside "Look ahead:", options and rules cannot call a (model|verb or workout that asks a model) or judge\.',
    r'Inside "Look ahead:" nothing is real, but the steps for an open question would act on the real world',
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
    """Whether two of these features refuse each other as the program runs, where a Try, a Look ahead or a race goes on without."""
    refused = any(pair in messages for pair in itertools.combinations(names, 2))
    return refused and ("try" in names and detail == "wrong: the Try failed"
                        or {"look ahead", "race"} & {*names} and kind == "wrong" and detail == ["0"])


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

    def test_every_feature_in_the_cases_of_an_example(self):
        for name in FEATURES:
            with self.subTest(name):
                self.assertEqual(result_of((name,), table=True), ("runs", ""))
        self.faults_of("example", 25)

    def faults_of(self, check, size=40):
        self.assertEqual([(names, fault) for names in sampled(size) if (fault := CHECKS[check](names))], [])

    def test_a_program_does_the_same_every_time(self):
        self.faults_of("again")
        self.assertEqual(under_seeds(sampled(40)), [])

    def test_the_compiler_the_linter_and_the_command_agree(self):
        self.faults_of("agree")

    def test_definitions_can_stand_in_a_chapter(self):
        self.faults_of("chapter")

    def test_a_private_number_cannot_be_told_from_outside(self):
        for how in ("private change", "wait", "caught failure"):
            with self.subTest(how):
                compiled("EnglishScript 1.41.\n" + START + "\n".join((SAFE.replace("SECRET", "3"), SECRETS[how], *SENDING)))
        self.faults_of("private", 25)

    def test_features_that_have_nothing_to_do_with_each_other(self):
        rule, unrecorded = "dependency rule", {*UNRECORDED.split(", ")}
        programs = [*sampled(150), *((name, rule) for name in FEATURES), *((rule, name) for name in FEATURES)]
        faults = [(names, fault) for names in programs if (fault := CHECKS["beside"](names))
                  and not ("I can't tell whether" in fault and rule in names and unrecorded & {*names})]
        self.assertEqual(faults, [])

    def test_the_lists_name_only_features(self):
        self.assertLessEqual({name for pair in (*expected(), *LATER) for name in pair}, set(FEATURES))


if __name__ == "__main__":
    unittest.main()
