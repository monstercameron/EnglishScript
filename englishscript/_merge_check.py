"""check-merge BASE LEFT RIGHT [COMBINED]: do two changes that each work alone still work together?

BASE is trusted. Every promise and rule of BASE, and every one a side adds, is checked in all four versions,
whatever COMBINED says of it. Nothing is written beside the programs.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
import hashlib
from pathlib import Path
import tempfile

from ._change import (
    CHECKED, EXITS, NEXT, PERSON, REVIEWED, UNKNOWN, Assessment, Part, Program, Request, _exact_claim, _mentions,
    _plain, _the_rest, _unit_of,
)
from ._change_compare import (
    _nudge, _possible, _sample_value, _show, _shown_inputs, _SplitMixRng, _true_with, answering, read_version, relate,
)
from ._chapter_pin import parse_pin
from ._command_line import report_on_files
from ._sections import flat, moved_sentences, promise_lines, units_of
from .compiler import base as plain_type, join_words, no_digit_limit, prove_source, using_currencies
from .describe import _eval_workout_concrete, _params_signature, compute_ast_sha256
from .lexer import EnglishError, read_source
from .runtime import Thing

ORDER = ("base", "left", "right", "combined")
TITLES = {"base": "Base", "left": "Left only", "right": "Right only", "combined": "Both"}
LABELS = {
    "together": "Broken only when both changes are in",
    "left": "Broken by the left change alone",
    "right": "Broken by the right change alone",
    "both": "Broken by each change alone",
    "already": "Already broken in the base",
    "combining": "Not what either change says",
}


@dataclass
class Row:
    requirement: str
    status: str
    evidence: str
    detail: str = ""
    label: str | None = None
    case: dict | None = None
    places: list = field(default_factory=list)


@dataclass
class Tree:
    source: str
    folder: object
    name: str


# reading and combining


def _texts(tree):
    """{path inside the program's folder: text} for the program's file and each chapter it uses."""
    compiler = prove_source(tree.source, folder=tree.folder, name=tree.name)[2]
    if getattr(compiler, "project", None) is not None:
        raise EnglishError("I can't combine the files of a project by myself.", teach="chapter",
                           hint="Combine them, and give the combined version as the fourth file.")
    root, found = Path(tree.folder).resolve(), {}
    for unit in units_of(compiler):
        if unit is not compiler.main:
            found[Path(unit.path).resolve().relative_to(root).as_posix()] = unit.source
    return {"": tree.source, **found}


def _hunks(before, after):
    return [(start, stop, after[begin:end]) for how, start, stop, begin, end in
            SequenceMatcher(None, before, after, autojunk=False).get_opcodes() if how != "equal"]


def combine_text(before, left, right):
    """Both sides' edits of one text, or the first line where they overlap."""
    lines = before.splitlines()
    edits = sorted({(start, stop, tuple(new)) for side in (left, right)
                    for start, stop, new in _hunks(lines, side.splitlines())})
    out, at = [], 0
    for index, (start, stop, new) in enumerate(edits):
        following = edits[index + 1] if index + 1 < len(edits) else None
        if following and (following[0] < stop or following[0] == start):
            return None, start + 1
        out += [*lines[at:start], *new]
        at = stop
    return "\n".join([*out, *lines[at:]]) + "\n", None


def combine(base, left, right, folder):
    """Write what a clean merge of the text gives into a folder of its own."""
    trees = [_texts(tree) for tree in (base, left, right)]
    for path in sorted(set().union(*trees)):
        before, one, two = (tree.get(path) for tree in trees)
        if one == before or one == two:
            text = two
        elif two == before:
            text = one
        else:
            where = path or base.name
            if None in (before, one, two):
                raise EnglishError(f"Both changes add or remove {where}, so I can't combine them.", teach="chapter",
                                   hint="Combine them, and give the combined version as the fourth file.")
            text, line = combine_text(before, one, two)
            if text is None:
                raise EnglishError(f"Both changes edit {where} at line {line} of the base, so I can't combine them.",
                                   teach="chapter",
                                   hint="Combine them, and give the combined version as the fourth file.")
        if text is not None:
            target = Path(folder, path or base.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    return Tree(Path(folder, base.name).read_text(encoding="utf-8"), folder, base.name)


# running one input through every version


def _answer(version, item, args):
    """(whether it answered, the answer or why not)."""
    with no_digit_limit(), using_currencies(version.world.currencies):
        try:
            return _eval_workout_concrete(version.world, item, args)
        except EnglishError as error:
            return False, error.message
        except Exception as error:
            return False, f"{type(error).__name__}: {error}"


def _sentences(version):
    return tuple(sorted({token.value for unit in units_of(version.compiler) for line in read_source_of(unit)
                         for inner in flat(line) for token in inner.tokens if token.kind == "STRING"}))


def read_source_of(unit):
    from ._memory import read_with_reasons
    return read_with_reasons(unit.source, unit)[0]


class Inputs:
    """Inputs to try: round sums first, then the numbers and texts the programs mention, then anything."""

    def __init__(self, version, versions, seed):
        self.version, self.rng = version, _SplitMixRng(seed)
        self.numbers = tuple(sorted({each for one in versions for each in one.constants}))
        self.words = tuple(sorted({each for one in versions for each in _sentences(one)}))

    def make(self, params, turn):
        return {param.name: self._shape(_sample_value(self.version.compiler, param.type, self.rng), param.type, turn)
                for param in params}

    def _shape(self, value, type_, turn):
        plain = plain_type(type_)
        if isinstance(value, Thing):
            for name, inner in self.version.compiler.kinds[value.kind].fields.items():
                value.fields[name] = self._shape(value.fields.get(name), inner, turn)
            return value
        if value is None:
            return value
        if turn % 2 == 0 and (plain == "money" or plain in self.version.compiler.currencies):
            return type(value)(100)
        if plain == "text" and self.words and self.rng.randint(0, 1):
            return self.rng.choice(self.words)
        return _nudge(self.version, value, type_, self.numbers, self.rng)


# the check


class MergeCheck:
    def __init__(self, versions, samples, seed):
        self.versions = versions
        self.programs = {name: Program(version) for name, version in versions.items()}
        self.samples, self.seed = samples, seed
        self.rows, self.shown = [], set()
        nothing = Request([], [])
        self.changes = {side: Assessment(self.programs["base"], self.programs[side], nothing, samples, seed)
                        for side in ("left", "right")}
        self.onto = {side: Assessment(self.programs[side], self.programs["combined"], nothing, samples, seed)
                     for side in ("left", "right")}
        self.touched = {side: self._touched(side) for side in ("left", "right")}

    def run(self):
        self.pieces()
        self.promises()
        self.rules()
        self.examples()
        self.values()
        self.steps()
        return self.rows

    def say(self, requirement, status, evidence, detail="", **more):
        self.rows.append(Row(requirement, status, evidence, detail, **more))

    def _definition(self, name, key):
        return self.programs[name].definitions.get(key)

    @staticmethod
    def _called(definition):
        return Assessment._called(definition)

    def _keys(self):
        return sorted(set().union(*(program.definitions for program in self.programs.values())), key=str)

    # whether COMBINED is made of what the two sides wrote

    def pieces(self):
        for key in self._keys():
            before, left, right, both = (each.text if each else None
                                         for each in (self._definition(name, key) for name in ORDER))
            wanted = {right} if left == before else {left} if right == before else {left, right} if left == right else None
            if wanted is None or both in wanted:
                continue
            shown = next(self._definition(name, key) for name in ORDER if self._definition(name, key))
            what = "leaves it out" if both is None else "leaves a change out" if both == before else "says something else"
            self.say(f"{self._called(shown)} is as the changes leave it.", "broken", CHECKED,
                     f"The combined version {what}.", label="combining", places=self._places(key))
        counts = {name: Counter((each.unit, each.text) for each in program.sentences)
                  for name, program in self.programs.items()}
        texts = {(each.unit, each.text): each for program in self.programs.values() for each in program.sentences}
        for each, sentence in texts.items():
            before, left, right, both = (counts[name][each] for name in ORDER)
            wanted = max(before + (left - before) + (right - before), 0) if left != right else left
            if both != wanted:
                self.say(_plain(sentence.line), "broken", CHECKED,
                         "The combined version leaves it out." if both < wanted else
                         "Neither change says this." if not left and not right else
                         "The combined version says it, although a change takes it out.", label="combining",
                         places=[self._place(sentence.unit, sentence.line)])

        for side in ("left", "right"):
            for entry in self._moved(side):
                self.say(entry["old"], "broken", CHECKED, f"The combined version says it in another place among the sentences "
                         f"of the {side} version. Of two broken rules, a failure names the one written first.",
                         label="combining", places=[f"{side}: {entry['file'] or 'the main file'}, line {entry['old_line']}"])

    def _moved(self, side):
        """The sentences that `side` and the combined version both say in another order, unless the other side moved them."""
        one, both = self.programs[side].sentences, self.programs["combined"].sentences
        units = dict.fromkeys(each.unit for each in one)
        return [entry for unit in units for entry in moved_sentences(
            [each for each in one if each.unit == unit], [each for each in both if each.unit == unit])
            if not self._already_moved(unit)]

    def _already_moved(self, unit):
        base, left, right = ([each for each in self.programs[name].sentences if each.unit == unit]
                             for name in ("base", "left", "right"))
        return bool(moved_sentences(base, left) or moved_sentences(base, right))

    @staticmethod
    def _place(unit, line):
        return f"{unit or 'the main file'}, line {line.number}"

    def _places(self, key):
        """Where each side changed what this definition uses."""
        found = []
        for side in ("left", "right"):
            change = self.changes[side]
            start = self._definition(side, key) or self._definition("base", key)
            if start is None:
                continue
            names, waiting = {start.name}, [start]
            program = self.programs[side]
            while waiting:
                here = waiting.pop()
                fresh = _mentions(here.line, {each.name for each in program.definitions.values()} - names)
                names |= fresh
                waiting += [each for each in program.definitions.values() if each.name in fresh]
            for each_key in sorted((*change.rewritten, *change.added), key=str):
                definition = program.definitions[each_key]
                if definition.name in names:
                    found.append(f"{side}: {self._called(definition)}, {self._place(definition.unit, definition.line)}")
        return found

    # promises of what gives an answer

    def promises(self):
        for key in self._keys():
            owners = [name for name in ("base", "left", "right") if self._definition(name, key)]
            said = {}
            for name in owners:
                for line in promise_lines(self._definition(name, key)):
                    text = _plain(line)
                    if text.lower().startswith(("by the end", "on success")) and text not in said:
                        said[text] = (name, line)
            for text, (owner, line) in said.items():
                self._promise(key, text, owner, line)

    def _promise(self, key, text, owner, line):
        place = [f"{owner}: {self._place(self._definition(owner, key).unit, line)}"]
        if self._definition("combined", key) is None:
            gone = [side for side in ("left", "right") if self._definition(side, key) is None]
            self.say(text, "note", PERSON, f"The {gone[0]} change takes out "
                     f"{self._called(self._definition(owner, key))}, and this promise with it." if gone else
                     "The combined version leaves out what promises this.", places=place)
            return
        found = self._holds("combined", key, text)
        if found is None:
            self._by_proof(text, place, [name for name in ORDER if self._definition(name, key)])
            return
        if found.status == "met":
            self.say(text, "met", found.evidence, places=place)
            return
        results = {name: self._holds(name, key, text) for name in ("base", "left", "right") if self._definition(name, key)}
        case = self._case(key, text)
        if case is None and found.status != "broken":
            self.say(text, "undecided", found.evidence, found.detail, places=place)
            return
        wrong = {name for name, one in results.items() if one is not None and one.status == "broken"}
        wrong |= set() if case is None else set(case["broken"]) - {"combined"}
        self.shown.add(key)
        self.say(text, "broken", "counterexample", "" if case else found.detail, label=self._label(wrong), case=case,
                 places=[*place, *self._places(key)])

    @staticmethod
    def _label(wrong):
        return ("already" if "base" in wrong else "both" if {"left", "right"} <= wrong else
                "left" if "left" in wrong else "right" if "right" in wrong else "together")

    def _claim(self, name, key, text):
        definition = self._definition(name, key)
        if definition is None or answering(definition.item) is None:
            return None
        said = text.split(",", 1)[1].strip()
        said = f"{said[0].upper()}{said[1:]}"
        compiler = self.versions[name].compiler
        try:
            return _exact_claim(compiler, Part((), definition.line, "", old=definition.item),
                                read_source(said, unit=compiler.main)[0])[0]
        except EnglishError:
            return None

    def _holds(self, name, key, text):
        claim = self._claim(name, key, text)
        if claim is None:
            return None
        version, item = self.versions[name], answering(self._definition(name, key).item)
        return relate(version, version, item, item, [claim], samples=self.samples, seed=self.seed, domain=False)[claim.text]

    def _case(self, key, text=None):
        """An input that breaks a promise in the combined version, or where the changes meet, with every answer."""
        held = {name: self._definition(name, key) for name in ORDER}
        held = {name: each for name, each in held.items() if each is not None and answering(each.item) is not None}
        if "combined" not in held or any(_params_signature(each.item.params) != _params_signature(
                held["combined"].item.params) for each in held.values()):
            return None
        claims = {name: self._claim(name, key, text) for name in held} if text else {}
        params, best = held["combined"].item.params, None
        inputs = Inputs(self.versions["combined"], self.versions.values(), self.seed)
        for turn in range(self.samples):
            args = inputs.make(params, turn)
            if not all(_possible(self.versions["combined"], value) for value in args.values()):
                continue
            answers = {name: _answer(self.versions[name], answering(each.item), {
                param.name: value for param, value in zip(each.item.params, args.values())}) for name, each in held.items()}
            if not answers["combined"][0] and text:
                continue
            broken = [name for name, claim in claims.items() if claim is not None and answers[name][0]
                      and not self._true(name, held[name], claim, args, answers[name][1])]
            apart = [name for name in ("left", "right") if name in answers and answers[name] != answers.get("base")]
            if (text and "combined" not in broken) or (not text and len(apart) < 2 and not self._stray(answers)):
                continue
            rank = (len(broken) if text else 0, -len(apart), turn % 2, turn)
            if best is None or rank < best[0]:
                best = rank, self._told(held, args, answers, broken)
                if len(apart) == 2 and len(broken) <= 1 and turn % 2 == 0:
                    break
        return best and best[1]

    def _true(self, name, definition, claim, args, answer):
        named = {param.name: value for param, value in zip(definition.item.params, args.values())}
        try:
            return _true_with(self.versions[name], claim, named, answer=answer, old_answer=answer)
        except EnglishError:
            return True

    @staticmethod
    def _stray(answers):
        """Whether the combined answer is neither side's although only one side changes this case."""
        base, left, right, both = (answers.get(name) for name in ORDER)
        if None in (base, left, right):
            return False
        lost = base[0] and left[0] and right[0] and not both[0]
        return lost or left == base != both != right or right == base != both != left or left == right == base != both

    def _told(self, held, args, answers, broken):
        version, inputs = self.versions["combined"], {}
        for param in held["combined"].item.params:
            inputs.update(_shown_inputs(version, param.name, args[param.name], param.type))
        shown = {name: _show(self.versions[name], value, answering(held[name].item).type) if ok else
                 "refuses" if value == "outside precondition" else f"stops: {value}"
                 for name, (ok, value) in answers.items()}
        return {"inputs": inputs, "answers": shown, "broken": broken, "stray": self._stray(answers),
                "lost": not answers["combined"][0]}

    # promises of verbs, rules and goals, by the proofs of each version

    def _proved(self, name, text):
        version = self.versions[name]
        found = [result for result in version.results if result.line is not None and _plain(result.line) == text]
        if any(result.status == "fails" for result in found):
            return "broken", next(result.message for result in found if result.status == "fails")
        if any(result.status != "holds" for result in found):
            return "undecided", next(result.message for result in found if result.status != "holds")
        return ("met", "") if found or text in version.proved_rules else (None, "")

    def _by_proof(self, text, place, names, rule=None):
        found = {name: self._proved(name, text) for name in names}
        if rule is not None:
            found = {name: ("met", "") if status is None and rule in self.versions[name].proved_rules else (status, why)
                     for name, (status, why) in found.items()}
        status, why = found["combined"]
        if status == "met":
            self.say(text, "met", "proved", places=place)
        elif status == "broken":
            wrong = {name for name in names if name != "combined" and found[name][0] == "broken"}
            self.say(text, "broken", "counterexample", why, label=self._label(wrong), places=place)
        elif all(found[name][0] is None for name in names):
            self.say(text, "met", CHECKED, "The same sentence, checked while the program runs.", places=place)
        elif status is None and any(found[name][0] == "met" for name in names):
            self.say(text, "undecided", UNKNOWN, "It was proved before, and isn't proved for the combined version.",
                     places=place)
        else:
            self.say(text, "undecided", UNKNOWN, why or "No version gives a proof of it.", places=place)

    def rules(self):
        """Every rule, permission and goal that the base or a side states, on the combined version's steps."""
        wanted = {}
        for name in ("base", "left", "right"):
            for sentence in self.programs[name].sentences:
                topic, rule = self.programs[name].topic(sentence.line)
                if topic in ("requirement", "permission", "promise"):
                    wanted.setdefault((sentence.unit, sentence.text), (name, sentence, rule))
        kept = {(each.unit, each.text) for each in self.programs["combined"].sentences}
        gone = {key: value for key, value in wanted.items() if key not in kept}
        for (unit, _), (owner, sentence, rule) in wanted.items():
            if (unit, sentence.text) in gone:
                continue
            names = [name for name in ORDER if any(each.text == sentence.text for each in self.programs[name].sentences)]
            texts = [_plain(sentence.line)]
            texts += [text for name in names for text in self._goals(name, sentence) if text not in texts]
            for text in texts if len(texts) == 1 else texts[1:]:
                self._by_proof(text, [f"{owner}: {self._place(unit, sentence.line)}"], names, rule)
        for (unit, _), (owner, sentence, rule) in gone.items():
            if owner == "base":
                self._restored(unit, sentence, rule)

    def _goals(self, name, sentence):
        lines = [each.line for each in self.programs[name].sentences if each.text == sentence.text]
        return [_plain(result.line) for line in lines for child in line.children
                for result in self.programs[name].results_at(child)]

    def _restored(self, unit, sentence, rule):
        """The base's rule counts even when the combined version leaves it out."""
        text = _plain(sentence.line)
        place = [f"base: {self._place(unit, sentence.line)}"]
        version, again = self.versions["combined"], None
        said = "\n".join("  " * depth + _plain(line) for line, depth in _depths(sentence.line))
        problem = "It isn't in the program's own file." if unit else None
        if problem is None:
            try:
                again = read_version(f"{version.source.rstrip()}\n{said}\n", version.folder, version.name)
            except EnglishError as error:
                problem = error.message
        if problem is not None:
            self.say(text, "undecided", UNKNOWN, f"The combined version leaves it out, and it can't be put back to "
                     f"check it: {problem}", places=place)
            return
        lines = {_plain(line) for line in flat(sentence.line)}
        wrong = [each for each in again.results if each.status != "holds" and each.line is not None
                 and _plain(each.line) in lines]
        failed = next((each for each in wrong if each.status == "fails"), None)
        if failed is not None:
            self.say(text, "broken", "counterexample", f"The combined version leaves it out and doesn't keep it. "
                     f"{failed.message}", label="together", places=place)
        elif again.unfinished:
            self.say(text, "undecided", UNKNOWN, f"The combined version leaves it out, and it couldn't be run with it: "
                     f"{again.run_problem}", places=place)
        elif again.run_problem not in (None, version.run_problem):
            self.say(text, "broken", "observed", f"The combined version leaves it out, and with it the program stops: "
                     f"{again.run_problem}", label="together", places=place)
        elif wrong or rule is not None and rule not in again.proved_rules:
            self.say(text, "undecided", UNKNOWN, "The combined version leaves it out, and it isn't proved without it.",
                     places=place)

    # runs

    def examples(self):
        outcome = {name: {} for name in ORDER}
        for name, version in self.versions.items():
            for example in version.examples:
                known = outcome[name].setdefault((example.sentence, example.file), [])
                known.append(example)
        for (text, file), runs in outcome["combined"].items():
            failed = next((run for run in runs if not run.held), None)
            others = {name: outcome[name].get((text, file)) for name in ("base", "left", "right")}
            if failed is None:
                self.say(text, "met", f"observed in {len(runs)} run{'s' if len(runs) > 1 else ''}")
                continue
            wrong = {name for name, each in others.items() if each and any(not run.held for run in each)}
            self.say(text, "broken", "observed", failed.fact or "It doesn't hold.", label=self._label(wrong),
                     places=[f"{file or 'the main file'}, line {failed.line}"])
        problems = {name: version.run_problem for name, version in self.versions.items()}
        if self.versions["combined"].unfinished:
            self.say("The combined program runs to its end.", "undecided", UNKNOWN, problems["combined"])
        elif problems["combined"] is not None:
            wrong = {name for name in ("base", "left", "right") if problems[name] is not None}
            if wrong == {"base", "left", "right"} and len(set(problems.values())) == 1:
                self.say("The combined program runs to its end.", "undecided", UNKNOWN, problems["combined"])
            else:
                self.say("The combined program runs to its end.", "broken", "observed", problems["combined"],
                         label=self._label(wrong))

    # answers that both changes reach

    def values(self):
        for key in self._keys():
            here = {name: self._definition(name, key) for name in ORDER}
            if None in here.values() or any(answering(each.item) is None for each in here.values()) or key in self.shown:
                continue
            title = f"{self._called(here['combined'])} gives what the changes ask for."
            moved = {side: not self.changes[side]._unmoved(key) for side in ("left", "right")}
            if not any(moved.values()):
                continue
            quiet = next((side for side in ("left", "right") if not moved[side]), None) or next(
                (side for side in ("left", "right") if self._alike("base", side, key)[0] == "met"), None)
            if quiet is not None:
                other = "right" if quiet == "left" else "left"
                if self.onto[other]._unmoved(key):
                    self.say(title, "met", CHECKED, f"Only the {other} change reaches it.")
                    continue
                status, finding = self._alike(other, "combined", key)
                self.say(title, status, finding.evidence, finding.detail,
                         label="together" if status == "broken" else None,
                         places=self._places(key) if status == "broken" else [])
                continue
            case = self._case(key)
            if case is None:
                self.say(title, "undecided", f"tested on {self.samples} samples",
                         "Both changes reach it. No case was found where they meet, but that isn't proved.",
                         places=self._places(key))
            elif case["stray"]:
                self.say(title, "broken", "counterexample", "The combined version gives no answer here." if case["lost"]
                         else "Only one change reaches this case, yet the combined answer is not the one that change gives.", label="together", case=case, places=self._places(key))
            else:
                self.say(f"A person should decide what {self._called(here['combined'])} gives when both changes apply.",
                         "note", PERSON, "", case=case, places=self._places(key))

    def _alike(self, one, other, key):
        old, new = (answering(self._definition(name, key).item) for name in (one, other))
        same = _the_rest(Part((), None, "", old=self._definition(one, key).item))
        found = relate(self.versions[one], self.versions[other], old, new, [same], samples=self.samples, seed=self.seed)
        worst = max(found.values(), key=lambda each: ("met", "undecided", "broken").index(each.status))
        return worst.status, worst

    # whatever does more than answer

    def _touched(self, side):
        """The names a change may give another meaning: what it rewrites, what follows, and what those write."""
        change, program = self.changes[side], self.programs[side]
        names = set(change.moved) | {program.definitions[key].name for key in change.added}
        for definition in program.definitions.values():
            if definition.name in names:
                names |= {str(each[-1]) if isinstance(each, tuple) else str(each)
                          for kind in ("written_fields_set", "written_globals_set")
                          for each in getattr(definition.item, kind, ())}
        known = self._known_names(program)
        base = Counter(each.text for each in self.programs["base"].sentences)
        mine = Counter(each.text for each in program.sentences)
        for one in (*self.programs["base"].sentences, *program.sentences):
            if base[one.text] != mine[one.text] and self.programs[side].topic(one.line)[0] != "example":
                names |= _mentions(one.line, known)
        return names

    @staticmethod
    def _known_names(program):
        compiler = program.compiler
        names = {name for kind in compiler.kinds.values() for name in kind.fields}
        names |= {adjective.name for kind in compiler.kinds.values() for _, adjective in kind.adjectives.every()}
        names |= {str(name) for name in getattr(compiler.globals, "names", ())}
        return names | {each.name for each in program.definitions.values()}

    def steps(self):
        program = self.programs["combined"]
        shared = {side: self.touched[side] for side in ("left", "right")}
        nodes = [(self._called(each), each.name, each.unit, each.line) for each in program.definitions.values()
                 if answering(each.item) is None]
        nodes += [(f'"{_plain(each.line)}"', None, each.unit, each.line) for each in program.sentences
                  if program.topic(each.line)[0] in ("", "privacy")]
        kinds = {(_unit_of(kind.line), kind.line.number) for kind in program.compiler.kinds.values() if kind.line}
        named = {(each.unit, each.line.number) for each in program.sentences
                 if (each.unit, each.line.number) in kinds or _plain(each.line).lower().startswith(("there is", "there are"))}
        kept = {each.name for each in program.definitions.values()}
        found = 0
        for title, name, unit, line in nodes:
            starts = name is None and (unit, line.number) in named
            reach = {side: ({name} & names) | _mentions(line, names & kept if starts else names)
                     for side, names in shared.items()}
            if not reach["left"] or not reach["right"]:
                continue
            if reach["left"] == reach["right"] and len(reach["left"]) == 1 and name in reach["left"] \
                    and not all(name in self.changes[side].moved for side in ("left", "right")):
                continue
            found += 1
            self.say(f"The two changes don't affect each other in {title}.", "undecided", UNKNOWN,
                     f"The left change reaches it through {_quoted(reach['left'])}, and the right change through "
                     f"{_quoted(reach['right'])}. What its steps do together wasn't compared, so this can't be ruled out.",
                     places=[self._place(unit, line)])
        if not found:
            self.say("The two changes don't affect each other anywhere else.", "met", CHECKED,
                     "No other step uses something that both changes reach.")


def _quoted(names):
    return join_words([f'"{name}"' for name in sorted(names)])


def _depths(line, depth=0):
    yield line, depth
    for child in line.children:
        yield from _depths(child, depth + 1)


def check_merge(base, left, right, combined=None, pin=None, *, reviewed=None, samples=500, seed=0):
    """Compare four versions. `base`, `left`, `right` and `combined` are Trees."""
    with tempfile.TemporaryDirectory(prefix="englishscript-merge-") as folder:
        trees = {"base": base, "left": left, "right": right}
        versions = {}
        for name, tree in trees.items():
            versions[name] = _named(name, read_version, tree.source, tree.folder, tree.name)
        pins = {name: _pin(versions[name]) for name in versions}
        wanted = None if pin is None else parse_pin(pin)
        if wanted != pins["base"]:
            error = EnglishError("Changes are combined onto a pinned base." if pin is None else
                                 "The base does not match its pin.", teach="promise_unknown",
                                 hint=f"As it is now, its pin is {pins['base']}. Use that only if you have reviewed it.")
            error.origin = "base"
            raise error
        made = combined is None
        if made:
            combined = _named("combined", combine, base, left, right, folder)
        versions["combined"] = _named("combined", read_version, combined.source, combined.folder, combined.name)
        pins["combined"] = _pin(versions["combined"])
        rows = MergeCheck(versions, samples, seed).run()
    asked = [f"{row.requirement}\n{row.case}" for row in rows if row.status == "note"]
    code = hashlib.sha256("\n".join((*pins.values(), *asked)).encode()).hexdigest()[:16]
    seen = reviewed is not None and reviewed.strip().lower() == code
    for row in rows if seen else ():
        if row.status == "note":
            row.status, row.evidence = "met", REVIEWED
    counts = Counter(row.status for row in rows if row.label != "already")
    verdict = ("rejected" if counts["broken"] else "undecided" if counts["undecided"] else
               "awaiting review" if counts["note"] else "accepted")
    return {
        "format": 1,
        "verdict": verdict,
        "pins": pins,
        "combined_here": made,
        "review": {"code": code, "given": reviewed is not None, "matches": seen},
        "counts": {**{status: counts[status] for status in ("met", "broken", "undecided", "note")},
                   "already": sum(row.label == "already" for row in rows)},
        "findings": [{**asdict(row), "next": NEXT[row.status]} for row in rows],
        "seed": seed,
        "samples": samples,
    }


def _pin(version):
    return "sha256:" + compute_ast_sha256(version.source, folder=version.folder, program=version.compiler)


def _named(origin, action, *args):
    try:
        return action(*args)
    except EnglishError as error:
        error.origin = origin
        raise


FIRST = {
    "accepted": "The changes work together.",
    "undecided": "Not settled: these changes may affect each other.",
    "awaiting review": "Not settled yet: a person has to decide what happens where the changes meet.",
}


def format_merge(report):
    rows = report["findings"]
    broken = [row for row in rows if row["status"] == "broken"]
    out = [FIRST.get(report["verdict"]) or (
        "These changes conflict." if any(row["label"] == "together" for row in broken) else "The combined version is not right.")]
    if report["combined_here"]:
        out.append("The combined version is what merging the text gives.")
    if report["review"]["given"] and not report["review"]["matches"]:
        out.append("The review code given is for something else, so it settles nothing here.")
    if report["verdict"] == "awaiting review":
        out.append(f"When a person has decided, run this again with --accept {report['review']['code']}.")
    groups = [(title, [row for row in broken if row["label"] == label]) for label, title in LABELS.items()]
    groups += [("Can't be ruled out", [row for row in rows if row["status"] == "undecided"]),
               ("For a person to decide", [row for row in rows if row["status"] == "note"]),
               ("Holds for the combined version", [row for row in rows if row["status"] == "met"])]
    for title, some in groups:
        if some:
            out += ["", f"{title} ({len(some)}):"]
            for row in some:
                out += _told(row)
    return "\n".join(out)


def _told(row):
    out = [f"  {row['requirement']}"]
    if row["status"] == "met":
        return [f"  {row['requirement']} ({row['evidence']})"]
    if row["case"]:
        given = join_words([f"the {name} is {value}" for name, value in row["case"]["inputs"].items()])
        out.append(f"    {'These changes disagree when' if row['label'] == 'together' else 'When'} {given}." if given
                   else "    In every case.")
        width = max(len(TITLES[name]) for name in row["case"]["answers"]) + 2
        out += [f"      {TITLES[name] + ':':<{width}}{value}" for name, value in row["case"]["answers"].items()]
    if row["detail"]:
        out.append(f"    {row['evidence']}: {row['detail']}")
    out += [f"    {place}" for place in row["places"]]
    return out


def main(argv):
    parser = argparse.ArgumentParser(prog="python -m englishscript check-merge",
                                     description="Check whether two changes to a trusted version still work together.")
    parser.add_argument("base", metavar="BASE", help="the version both changes started from")
    parser.add_argument("left", metavar="LEFT", help="one change")
    parser.add_argument("right", metavar="RIGHT", help="the other change")
    parser.add_argument("combined", metavar="COMBINED", nargs="?", help="both changes, if they are already merged")
    parser.add_argument("--baseline-pin", metavar="SHA256", help="require BASE and its chapters to match this pin")
    parser.add_argument("--samples", type=int, default=500, metavar="N", help="how many inputs to compare on (500)")
    parser.add_argument("--seed", type=int, default=0, help="the seed for those inputs")
    parser.add_argument("--accept", metavar="CODE", help="a person has checked the report that gave this code")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.samples < 1:
        parser.error("--samples must be a positive whole number")
    paths = {name: getattr(args, name) for name in ORDER if getattr(args, name) is not None}

    def check(sources):
        trees = {name: Tree(source, str(Path(paths[name]).parent), Path(paths[name]).name) for name, source in sources.items()}
        return check_merge(**trees, pin=args.baseline_pin, samples=args.samples, seed=args.seed, reviewed=args.accept)

    return report_on_files(paths, check, format_merge, EXITS, args.json)


__all__ = ["EXITS", "Tree", "check_merge", "combine_text", "format_merge", "main"]
