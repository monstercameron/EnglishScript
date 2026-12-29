"""--diff OLD NEW --change CHANGE: is NEW an acceptable successor of OLD?

OLD and CHANGE are trusted. NEW is only ever judged, and whatever can't be settled is not accepted.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
import hashlib
from pathlib import Path
import re

from . import _maintenance
from ._change_compare import Claim, Finding, answering, case_for, clash, read_version, relate
from ._examples import heading as _named_example
from ._intent import _goal_heading
from ._sections import (
    Sentence, divide, flat as _flat, moved_sentences, outline as _outline, place as _place,
    project_files as _project_files, promise_lines as _promise_lines, read_alike, written as _written,
)
from ._memory import incident_changes, replay_incident
from .describe import _dropped_promises, _params_signature, compute_ast_sha256
from .lexer import EnglishError, read_source
from .prover import SBool, SCmp, SVar

SAME = "Keep everything else the same"
SAME_WORDS = ("keep", "everything", "else", "the", "same")
PRIVACY_WORDS = {"private", "confidential", "secret", "forgettable", "permanent", "reveal", "reveals", "depends"}
HOST = re.compile(r"https?://([^/\s\"'?#]+)", re.IGNORECASE)
CHECKED = "checked statically"
UNKNOWN = "unestablished"
PERSON = "needs a person"
REVIEWED = "reviewed by a person"


@dataclass
class Row:
    requirement: str
    source: str
    line: int | None
    status: str
    evidence: str
    detail: str = ""
    witness: dict | None = None
    topic: str = ""


@dataclass
class Part:
    """One `Change how ...:` block."""
    target: tuple
    line: object
    title: str
    allowed: list = field(default_factory=list)
    conditions: list = field(default_factory=list)
    open_everywhere: bool = False
    further: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    offers: dict = field(default_factory=dict)
    old: object = None


@dataclass
class Request:
    parts: list
    retired: list
    lists: object = None


def _plain(line):
    return line.text.strip()


# --------------------------------------------------------------- the request


def read_request(source, old_compiler):
    lines = read_source(source, unit=old_compiler.main)
    parts, retired = [], []
    if lines and _maintenance.about_the_lists(lines[0]):
        if len(lines) > 1:
            raise EnglishError("A change to what an assistant may do is checked by itself.", lines[1], teach="intent",
                               hint="Put the other changes in a change file of their own.")
        written = getattr(old_compiler, "maintenance", None)
        if written is None or written.label != _maintenance.about_the_lists(lines[0]):
            raise EnglishError("The earlier version has no such list.", lines[0], teach="intent")
        return Request([], [], lines[0])
    for line in lines:
        if _retired(line):
            retired.append(line)
            continue
        target = _maintenance.changed_part(line)
        if target is None or line.terminator != ":":
            raise EnglishError(
                "A change file says what may differ.", line, teach="intent",
                hint='Start with "Change how to work out the refund:" or "Change how to check out:", '
                     "using the program's own names.")
        if any(part.target == target for part in parts):
            raise EnglishError("This change is already described above.", line, teach="intent",
                               hint="Add the sentence to the first list.")
        parts.append(_read_part(line, target, old_compiler))
    if not parts:
        raise EnglishError("This change file asks for nothing.", lines[0] if lines else None, teach="intent",
                           hint='Start with "Change how to work out the <value>:".')
    return Request(parts, retired)


def _retired(line):
    tokens = [token for token in line.tokens if token.kind != "END"]
    return (len(tokens) == 6 and [token.low for token in tokens[:2]] == ["the", "example"]
            and tokens[2].kind == "STRING" and [token.low for token in tokens[3:]] == ["no", "longer", "applies"])


def _read_part(line, target, compiler):
    part = Part(target, line, _plain(line).rstrip(":"))
    part.old = _maintenance.find_part(compiler, target, line)
    if not line.children:
        raise EnglishError("Say what may differ, or that everything stays the same.", line, teach="intent",
                           hint=f'Write "{SAME}." below it to ask for new steps with the same results.')
    for child in line.children:
        words = _maintenance.words_of(child)
        if words == SAME_WORDS and not child.children:
            continue
        if words == ("in", "particular") and child.terminator == ":":
            for further in child.children:
                claim = _read_claim(compiler, part, further)
                if claim is not None:
                    part.further.append((further, claim[0]))
            continue
        claim = _read_claim(compiler, part, child)
        if claim is None:
            continue
        part.allowed.append((child, claim[0]))
        if claim[1] is None:
            part.open_everywhere = True
        else:
            part.conditions.append(claim[1])
    return part


def _read_claim(compiler, part, line):
    """(the claim, when it applies or None for always), or None for a note."""
    from ._intent import CONDITION_STARTS, _is_condition

    if line.children:
        raise EnglishError("Say this in one sentence.", line, teach="intent",
                           hint='A requirement that applies in some cases is written "If <condition>, <condition>."')
    words = _maintenance.words_of(line)
    if words[:5] == _maintenance.PERSON:
        part.notes.append(line)
        return None
    if not (_is_condition(line) or words[0] in CONDITION_STARTS):
        part.notes.append(line)
        part.offers[id(line)] = _offers(compiler, part, line)
        return None
    try:
        return _exact_claim(compiler, part, line)
    except EnglishError as error:
        person = 'Start it with "a person should check that" if only a person can tell.'
        offers = _offers(compiler, part, line)
        hints = [error.hint, f"This can be checked: {_either(offers)}" if offers else None, person]
        error.hint = "\n".join(filter(None, hints))
        raise


def _either(offers):
    return " Or: ".join(f'"{offer}"' for offer in offers)


def _offers(compiler, part, line):
    from ._change_wording import suggest

    def readable(offer):
        try:
            _exact_claim(compiler, part, read_source(offer, unit=compiler.main)[0])
        except EnglishError:
            return False
        return True

    return suggest(compiler, part.old, _plain(line), readable) if answering(part.old) is not None else []


def _exact_claim(compiler, part, line):
    from .compiler import Binding, Scope, Sentence as Stream

    answer = answering(part.old)
    kind, name = part.target or (None, None)
    if kind == "value" and _mentions(line, [name]) and all(param.name != name for param in part.old.params):
        raise EnglishError(f'"The {name}" could be the new one or the earlier one here.', line, teach="intent",
                           hint='Say "the answer" for the new one and "the old answer" for the earlier one.')
    saved = compiler.scope, compiler.line
    compiler.scope, compiler.line = Scope(compiler.globals), line
    try:
        for param in part.old.params:
            compiler.scope.names[param.name] = Binding(param.name, param.type, let=True)
        if answer is not None:
            for name in ("answer", "old answer"):
                compiler.scope.names[name] = Binding(name, answer.type, let=True)
        stream = Stream(line)
        compiler.needs_block(stream, False)
        when = then = None
        if stream.at_word("if"):
            stream.next()
            start = compiler.condition(stream)
            stream.expect_punct(",")
            when = Claim("", start.sym, start.fn)
            rest = compiler.condition(stream)
            then = Claim("", rest.sym, rest.fn)
            stream = Stream(line)
        condition = compiler.promise_condition(stream)
        compiler.end(stream)
    finally:
        compiler.scope, compiler.line = saved
    return Claim(_plain(line), condition.sym, condition.fn, when,
                 then or Claim("", condition.sym, condition.fn)), when


def _the_rest(part):
    """Where nothing is allowed to differ, the answer is the old answer."""
    type_ = answering(part.old).type
    same = SCmp("==", SVar("answer", "answer", type_), SVar("old answer", "old answer", type_))
    conditions = tuple(part.conditions)
    symbol = same
    if conditions:
        symbol = None if any(when.sym is None for when in conditions) else SBool(
            "or", (*(when.sym for when in conditions), same))

    def holds(env):
        return any(when.holds(env) for when in conditions) or env.get("answer") == env.get("old answer")

    return Claim(f"{SAME}.", symbol, holds)


# --------------------------------------------------------------- the programs


class Program:
    """One version, divided into what it teaches and every other sentence it says."""

    def __init__(self, version):
        self.version, compiler = version, version.compiler
        self.compiler = compiler
        self.definitions, self.sentences, _ = divide(compiler)
        self.obligations = self._obligations()

    def meanings(self):
        """What every sentence outside the definitions comes down to, with how often."""
        compiler = self.compiler
        found = [step for step in compiler.main_steps_sym if step is not None and type(step).__name__ != "SNoop"]
        found += [body for _, body, _ in getattr(compiler, "reactions_sym", ())]
        found += [body for body, _ in getattr(compiler, "settled_sym", ())]
        for kind in compiler.kinds.values():
            found += [rule.sym for rule in (*kind.rules, *kind.history_rules)]
            found += [adjective.sym for _, adjective in kind.adjectives.every()]
        found += [rule.cond_sym for rules in compiler.authority_rules.values() for rule in rules]
        return Counter(repr(_outline(each)) for each in found)

    def _obligations(self):
        """(unit, line number) of each rule and permission: what sort of sentence it is and the rule itself."""
        found = {}

        def add(line, topic, text=None):
            if line is not None:
                found[id(getattr(line, "unit", None)), _place(line)] = (topic, text)

        for kind in self.compiler.kinds.values():
            for rule in (*kind.rules, *kind.history_rules):
                add(rule.line, "requirement", rule.text)
        for rule in self.compiler.unique_rules:
            add(rule.line, "requirement")
        for rules in self.compiler.authority_rules.values():
            for rule in rules:
                add(rule.line, "permission")
        return found

    def topic(self, line):
        """(what sort of obligation this sentence is or "", the text of the rule it states)."""
        words = _maintenance.words_of(line)
        if words[:2] == ("for", "example") or _named_example(line):
            return "example", None
        known = self.obligations.get((id(line.unit), line.number))
        if known is not None:
            return known
        if _maintenance._heading(line) is not None:
            return "boundaries", None
        if words[:1] == ("assume",):
            return "assumption", None
        if words[:1] in (("only",), ("nobody",)) or words[:2] == ("no", "model"):
            return "permission", None
        if PRIVACY_WORDS & {word for inner in _flat(line) for word in _maintenance.words_of(inner)}:
            return "privacy", None
        if words[:2] == ("a", "successful") or words[-2:] == ("must", "never"):
            return "promise", None
        return "", None

    def results_at(self, line):
        return [result for result in self.version.results if result.line is not None
                and _place(result.line) == line.number and _unit_of(result.line) == _unit_of(line)]

    def example_at(self, line):
        file = _unit_of(line) or None
        if _named_example(line):
            return self.version.named_examples.get((file, _place(line)), [])
        return [example for example in self.version.examples if example.line == line.number and example.file == file]


def _unit_of(line):
    unit = getattr(line, "unit", None)
    return "" if unit is None or unit.kind != "chapter" else (unit.file or unit.name)


def _mentions(line, names):
    """Which of these names a sentence uses, by its words."""
    found = set()
    for inner in _flat(line):
        tokens = [token for token in inner.tokens if token.kind != "END"]
        lows = [token.low if token.kind == "WORD" else None for token in tokens]
        for name in names:
            words = name.split()
            for at in range(len(lows) - len(words) + 1):
                if lows[at:at + len(words)] == words and (at == 0 or tokens[at - 1].kind != "POS"):
                    found.add(name)
                    break
    return found


# --------------------------------------------------------------- the assessment


class Assessment:
    def __init__(self, old, new, request, samples, seed):
        self.old, self.new, self.request = old, new, request
        self.samples, self.seed = samples, seed
        self.rows = []
        self.boundaries = _maintenance.collect(sentence.line for sentence in old.sentences if not sentence.unit)
        self.requested = {self._key(old, part.old): part for part in request.parts}
        shared = old.definitions.keys() & new.definitions.keys()
        self.rewritten = {key for key in shared if old.definitions[key].text != new.definitions[key].text}
        self.added = new.definitions.keys() - old.definitions.keys()
        self.reread = {key for key in shared - self.rewritten if not self._read_alike(key)}
        self.moved = self._moved_names()

    @staticmethod
    def _key(program, item):
        for key, definition in program.definitions.items():
            if definition.item is item:
                return key
        raise EnglishError("I can't find the steps of what this file changes.", item.line, teach="intent")

    def _read_alike(self, key):
        return read_alike(self.old.definitions[key], self.new.definitions[key])

    def _unmoved(self, key):
        return (key not in self.rewritten and key not in self.reread
                and self.old.definitions[key].name not in self.moved)

    def _moved_names(self):
        """name -> why its meaning may move: what was rewritten, and whatever is worked out from it."""
        reasons = {self.old.definitions[key].name: self.old.definitions[key].name
                   for key in (*self.rewritten, *self.reread)}
        while True:
            grown = dict(reasons)
            for definition in self.old.definitions.values():
                used = _mentions(definition.line, reasons) - {definition.name}
                if used and definition.name not in grown:
                    grown[definition.name] = min(used)
            for kind in self.old.compiler.kinds.values():
                for _, adjective in kind.adjectives.every():
                    if adjective.line is not None and adjective.name not in grown:
                        used = _mentions(adjective.line, reasons)
                        if used:
                            grown[adjective.name] = min(used)
            if len(grown) == len(reasons):
                return reasons
            reasons = grown

    def say(self, requirement, source, line, status, evidence, detail="", witness=None, topic=""):
        number = line if isinstance(line, int) or line is None else line.number
        self.rows.append(Row(requirement, source, number, status, evidence, detail, witness, topic))

    def found(self, requirement, source, line, finding, topic=""):
        self.say(requirement, source, line, finding.status, finding.evidence, finding.detail, finding.witness, topic)

    def run(self):
        self.what_was_asked()
        self.definitions()
        self.sentences()
        self.examples()
        self.whole_program()
        self.incidents()
        self.wording()
        self.limits()
        return self.rows

    def incidents(self):
        """Run the answers recorded for each incident through both versions."""
        paths = _incident_paths(self.old.compiler)
        self.replayed = {"recorded": len(paths), "replayed": 0}
        if not paths:
            return
        missed = []
        for path in paths:
            runs = [_replayed(version, path) for version in (self.old.version, self.new.version)]
            problem = next((f"{path}: {run['detail']}" for run in runs if run["status"] != "replayed"), None)
            if problem is None and runs[0]["recording"] != runs[1]["recording"]:
                problem = f"{path}: the two versions have different recordings of it."
            if problem is not None:
                missed.append(problem)
                continue
            self.replayed["replayed"] += 1
            changed = incident_changes(*runs)
            if changed:
                self.say(f"A person should compare how the incident {path} goes.", "every change", None, "note", PERSON,
                         f"The old version {changed['before']}. The new version {changed['after']}.", topic="incident")
        done = self.replayed["replayed"]
        self.say("Every recorded incident is replayed.", "every change", None, "undecided" if missed else "met",
                 f"replayed on {done} of {len(paths)} cases", " ".join(missed), topic="incident")

    def wording(self):
        """A text that a rewritten definition says and did not say before is for a person to read."""
        for key in sorted(self.rewritten, key=str):
            old, new = self.old.definitions[key], self.new.definitions[key]
            before, after = _texts(old), _texts(new)
            gone, come = list((before - after).elements()), list((after - before).elements())
            if come or gone:
                said = [f"{name} {', '.join(chr(34) + text + chr(34) for text in texts)}"
                        for name, texts in (("It said", gone), ("It says", come)) if texts]
                self.say(f"A person should read the changed wording of {self._called(old)}.", "every change", new.line,
                         "note", PERSON, ". ".join(said) + ".", topic="wording")

    # what the change file asks for

    def what_was_asked(self):
        for key, part in self.requested.items():
            changed = self.new.definitions.get(key)
            claims = [(line, claim, "change file") for line, claim in part.allowed]
            if answering(part.old) is not None and not part.open_everywhere:
                claims.append((part.line, _the_rest(part), "change file"))
            claims += [(line, claim, "change file") for line, claim in part.further]
            if changed is None:
                self.say(f"{part.title}.", "change file", part.line, "broken", CHECKED,
                         f"The new version doesn't teach {self._called(self.old.definitions[key])} any more.")
            elif answering(part.old) is None or answering(changed.item) is None:
                if self.old.definitions[key].text != changed.text:
                    self.say(f"{part.title}.", "change file", part.line, "undecided", UNKNOWN,
                             "It does more than give an answer, so its old and new results can't be compared.")
                for line, claim, source in claims:
                    self.say(claim.text, source, line, "undecided", UNKNOWN, "Its results can't be compared.")
            else:
                same = {}
                self._sound(part)
                if self._unmoved(key):
                    kept = Finding("met", CHECKED, "Its sentences are the same, and so is everything they use.")
                    same = {None: kept, f"{SAME}.": kept}
                known = {**relate(self.old.version, self.new.version, answering(part.old), answering(changed.item),
                                  [claim for _, claim, _ in claims if claim.text not in same],
                                  samples=self.samples, seed=self.seed, domain=not same), **same}
                self.found(self._domain(self.old.definitions[key]), "every change", part.line, known[None],
                           "requirement")
                for line, claim, source in claims:
                    others = line is not part.line and _mentions(line, self.moved) - {one.name for one in part.old.params}
                    if others:
                        self.say(claim.text, source, line, "undecided", UNKNOWN,
                                 f'It is measured against "{min(others)}", which may give something else now.')
                    else:
                        self.found(claim.text, source, line, known[claim.text])
            for line in part.notes:
                offers = part.offers.get(id(line))
                self.say(_plain(line), "change file", line, "note", PERSON,
                         "This can't be checked, so it allows nothing."
                         + (f" This can be checked, if it is what you mean: {_either(offers)}" if offers else ""))

    def _sound(self, part):
        """The request itself: each case it names can happen, and no two of its sentences contradict each other."""
        old, claims = answering(part.old), [*part.allowed, *part.further]
        for line, claim in claims:
            happens = claim.when is None or case_for(self.old.version, old, claim.when, samples=self.samples, seed=self.seed)
            if happens is not True:
                self.say(f"There is a case for: {_plain(line)}", "change file", line,
                         "broken" if happens is False else "undecided", "proved" if happens is False else UNKNOWN,
                         "No input that the earlier version answers fits its condition, so it asks for nothing."
                         if happens is False else "No input that fits its condition was found.")
        for at, (line, claim) in enumerate(claims):
            for other_line, other in claims[at + 1:]:
                shown = clash(self.old.version, old, claim, other)
                first, second = line, other_line
                if shown is None:
                    shown, first, second = clash(self.old.version, old, other, claim), other_line, line
                if shown is not None:
                    self.say(f"Lines {line.number} and {other_line.number} can both be followed.", "change file",
                             other_line, "broken", "counterexample",
                             f'Line {first.number} says "{_plain(first)}" {shown}, and line {second.number} says '
                             f'"{_plain(second)}", which doesn\'t allow that.')

    @staticmethod
    def _called(definition):
        return f'"the {definition.name}"' if definition.kind == "value" else f'"{definition.name}"'

    def _domain(self, definition):
        return f"{self._called(definition).capitalize()} answers exactly the inputs it answered before."

    # what the program teaches

    def definitions(self):
        for key, old in self.old.definitions.items():
            new = self.new.definitions.get(key)
            if new is None:
                self._gone(old)
            elif key in self.rewritten:
                self._rewritten(key, old, new)
            else:
                self._untouched(key, old, new)
        for key in sorted(self.added, key=lambda key: self.new.definitions[key].line.number):
            self._added(self.new.definitions[key])

    def _gone(self, old):
        elsewhere = [new for new in self.new.definitions.values() if new.kind == old.kind and new.name == old.name]
        detail = (f"It is now in {elsewhere[0].unit or 'the main file'}, which no change file can ask for."
                  if elsewhere and elsewhere[0].unit != old.unit else
                  "It is taught with other inputs now." if elsewhere else
                  "It is no longer taught. A new name is a new thing, whatever its steps are.")
        self.say(f"{self._called(old).capitalize()} stays.", "earlier version", old.line, "broken", CHECKED, detail)
        for line in _promise_lines(old):
            self.say(_plain(line), "earlier version", line, "broken", CHECKED, f"It went with {self._called(old)}.",
                     topic="promise")

    def _rewritten(self, key, old, new):
        if key not in self.requested:
            title = f"{self._called(old).capitalize()} stays the same."
            before, after = answering(old.item), answering(new.item)
            if before is None or after is None:
                self.say(title, "every change", new.line, "undecided", UNKNOWN,
                         "Its steps differ, and it does more than give an answer, so its results can't be compared.")
            else:
                probe = Part((), old.line, "", old=old.item)
                same = _the_rest(probe)
                known = relate(self.old.version, self.new.version, before, after, [same], samples=self.samples,
                               seed=self.seed)
                worst = max((known[None], known[same.text]), key=lambda one: _WORSE.index(one.status))
                self.found(title, "every change", new.line, worst)
        self._kept_promises(old, new)
        self._reach(old, new)

    def _kept_promises(self, old, new):
        left = Counter(_written(line) for line in _flat(new.line))
        places = {}
        for line in _flat(new.line):
            places.setdefault(_written(line), []).append(line)
        dropped = None
        for line in _promise_lines(old):
            text = _written(line)
            topic = "requirement" if "works only when" in _plain(line).lower() else "promise"
            if not left[text]:
                if dropped is None:
                    dropped = self._still_true(old, new)
                again = dropped.get(_plain(line))
                detail = "The new version doesn't say this any more."
                if again == "holds":
                    detail += " Its new steps still keep it, so putting the sentence back is enough."
                self.say(_plain(line), "earlier version", line, "broken", CHECKED, detail, topic=topic)
                continue
            left[text] -= 1
            self._promise(line, places[text].pop(0), topic, old)
        for line in _flat(old.line):
            if _maintenance.words_of(line)[:2] == ("for", "example"):
                text = _written(line)
                match = places.get(text)
                self._example(line, match.pop(0) if match else None)
        for each in moved_sentences(*([Sentence(one.unit, line, _written(line)) for line in _said_besides_steps(one)]
                                      for one in (old, new))):
            self.say(f"{self._called(old).capitalize()} keeps its promises, conditions and examples in the same order.",
                     "earlier version", each["old_line"], "broken", CHECKED,
                     f'Of two that don\'t hold, the first one written is the one told. Here "{each["old"]}" and '
                     f'"{each["new"]}" changed places.', topic="promise")

    def _still_true(self, old, new):
        if _params_signature(old.item.params) != _params_signature(new.item.params):
            return {}
        verify = "verify_workout" if old.kind == "value" else "verify_procedure"
        try:
            found = _dropped_promises(self.new.compiler, old.item, new.item, verify)
        except EnglishError:
            return {}
        return {text: result["status"] for text, result in found.items()}

    def _promise(self, old_line, new_line, topic, old):
        moved = _mentions(old_line, self.moved) - {old.name}
        if moved:
            name = min(moved)
            self.say(_plain(old_line), "earlier version", old_line, "undecided", UNKNOWN,
                     f'It is measured against "{name}", which may give something else now.', topic=topic)
            return
        self._proof(_plain(old_line), old_line, new_line, topic)

    def _proof(self, text, old_line, new_line, topic, rule=None):
        before, after = self.old.results_at(old_line), self.new.results_at(new_line)
        if rule is not None:
            proved = rule in self.new.version.proved_rules
            if rule in self.old.version.proved_rules and not proved:
                self.say(text, "earlier version", old_line, "broken", CHECKED,
                         "It was proved before. Now it is only checked while the program runs.", topic=topic)
                return
            if not after:
                self.say(text, "earlier version", old_line, "met", "proved" if proved else CHECKED,
                         "" if proved else "The same sentence, still checked while the program runs.", topic=topic)
                return
        wrong = next((result for status in ("fails", "unknown") for result in after if result.status == status), None)
        if wrong is not None:
            status = "broken" if wrong.status == "fails" else "undecided"
            self.say(text, "earlier version", old_line, status,
                     "counterexample" if wrong.counterexample else UNKNOWN, wrong.message, topic=topic)
        elif any("never reached" in result.message for result in after) and not any(
                "never reached" in result.message for result in before):
            self.say(text, "earlier version", old_line, "broken", CHECKED,
                     "Nothing reaches this promise any more, so it says nothing.", topic=topic)
        elif before and not after:
            self.say(text, "earlier version", old_line, "undecided", UNKNOWN,
                     "It was proved before, and the new version gives no proof of it.", topic=topic)
        else:
            self.say(text, "earlier version", old_line, "met", "proved" if after else CHECKED, topic=topic)

    def _reach(self, old, new):
        """What the new steps touch that the old ones did not."""
        before, after = old.item, new.item
        for name, value, words in (
                ("actual_effects", set, "uses {}"), ("written_fields_set", set, "changes {}"),
                ("written_globals_set", set, "changes {}")):
            for extra in sorted(map(str, value(getattr(after, name, ())) - value(getattr(before, name, ())))):
                shown = extra
                for each in getattr(after, name, ()):
                    if str(each) == extra and isinstance(each, tuple):
                        shown = "'s ".join(map(str, each[:2]))
                self.say(f"{self._called(old).capitalize()} reaches nothing new.", "every change", new.line, "broken",
                         CHECKED, f"It now {words.format(shown)}{self._through(new, name, extra)}.",
                         topic="service" if name == "actual_effects" else "permission")
        for name, words in (("actual_reads_external", "reads something outside the program"),
                            ("actual_asks_user", "asks a person"), ("actual_waits", "waits"),
                            ("actual_ends", "can end the program")):
            if getattr(after, name, None) and not getattr(before, name, None):
                self.say(f"{self._called(old).capitalize()} reaches nothing new.", "every change", new.line, "broken",
                         CHECKED, f"It now {words}.", topic="service")
        if getattr(before, "needs_actor", False) and not getattr(after, "needs_actor", False):
            self.say(f"{self._called(old).capitalize()} needs someone to act.", "earlier version", new.line, "broken",
                     CHECKED, "It can now be used without saying who acts.", topic="permission")

    def _through(self, start, kind, reached):
        """The calls that lead from a definition to what it reaches, when other definitions are on the way."""
        others = {one.name: one for one in self.new.definitions.values()
                  if reached in map(str, getattr(one.item, kind, ()))}
        waiting, seen = [(start,)], {start.name}
        while waiting:
            path = waiting.pop(0)
            following = sorted(_mentions(path[-1].line, others.keys() - seen))
            if not following and len(path) > 1:
                return ": " + ", then ".join(
                    f"{self._called(one)} ({one.unit + ', ' if one.unit else ''}line {one.line.number})" for one in path)
            seen.update(following)
            waiting += [(*path, others[name]) for name in following]
        return ""

    def _untouched(self, key, old, new):
        name = f"{self._called(old).capitalize()} stays the same."
        if key in self.reread:
            self.say(name, "every change", new.line, "undecided", UNKNOWN,
                     "Its sentences are the same, but the new version reads them differently.")
        elif key not in self.requested:
            if old.name in self.moved:
                self.say(name, "every change", new.line, "met", CHECKED,
                         f'Its sentences are the same. What it gives follows "{self.moved[old.name]}".')
            else:
                self.say(name, "every change", new.line, "met", CHECKED)
        pairs = dict(zip(map(id, _flat(old.line)), _flat(new.line)))
        for line in _promise_lines(old):
            topic = "requirement" if "works only when" in _plain(line).lower() else "promise"
            self._promise(line, pairs[id(line)], topic, old)
        for line in _flat(old.line):
            if _maintenance.words_of(line)[:2] == ("for", "example"):
                self._example(line, pairs[id(line)])

    def _added(self, new):
        users = self._users(new)
        name = f"{self._called(new).capitalize()} is new."
        asked = {self.old.definitions[key].name for key in self.requested}
        if users & asked and answering(new.item) is not None:
            self.say(name, "every change", new.line, "met", CHECKED,
                     f'It only gives an answer, and "{min(users & asked)}" uses it.')
        else:
            why = ("It does more than give an answer." if answering(new.item) is None
                   else "Nothing the change file names uses it.")
            self.say(name, "every change", new.line, "broken", CHECKED, f"The change file doesn't ask for it. {why}",
                     topic="service" if getattr(new.item, "actual_effects", None) else "")

    def _users(self, new):
        """The names of everything rewritten that needs this new definition, directly or not."""
        changed = [self.new.definitions[key] for key in (*self.rewritten, *self.added)]
        found, waiting = set(), [new.name]
        while waiting:
            name = waiting.pop()
            for definition in changed:
                if definition.name not in found and definition.name != name and _mentions(definition.line, [name]):
                    found.add(definition.name)
                    waiting.append(definition.name)
        return found

    # every other sentence

    def sentences(self):
        old, new = self.old.sentences, self.new.sentences
        if self.request.lists is not None:
            old, new = self._lists(old, new)
        self.examples_to_check, self.new_examples = [], []
        same = 0
        matcher = SequenceMatcher(None, [(one.unit, one.text) for one in old], [(one.unit, one.text) for one in new],
                                  autojunk=False)
        for how, start, stop, begin, end in matcher.get_opcodes():
            if how == "equal":
                for before, after in zip(old[start:stop], new[begin:end]):
                    same += self._kept(before, after)
                continue
            for before in old[start:stop]:
                topic, _ = self.old.topic(before.line)
                if topic == "example" and (not before.line.children or _named_example(before.line)):
                    self.examples_to_check.append((before.line, None))
                    continue
                again = any(one.text == before.text for one in new)
                self.say(_plain(before.line), "earlier version", before.line, "broken", CHECKED,
                         "It has moved to another place." if again else "The new version doesn't say this any more.",
                         topic=topic)
            for after in new[begin:end]:
                topic, _ = self.new.topic(after.line)
                if topic == "example" and (not after.line.children or _named_example(after.line)):
                    self.new_examples.append(after.line)
                    continue
                if any(one.text == after.text for one in old):
                    continue
                self.say(_plain(after.line), "every change", after.line, "broken", CHECKED,
                         "This is new, and the change file doesn't ask for it.", topic=topic)
        if self.added and self.old.meanings() - self.new.meanings():
            self.say("Every other sentence is read as before.", "every change", None, "undecided", UNKNOWN,
                     "A new name makes the new version read some of them differently.")
        if same:
            follow = sorted({name for sentence in old if not self.old.topic(sentence.line)[0]
                             for name in _mentions(sentence.line, self.moved)})
            also = f" What some of them do follows {', '.join(follow)}." if follow else ""
            self.say(f"Every other sentence stays the same ({same}).", "every change", None, "met", CHECKED,
                     "The same sentences in the same order." + also)

    def _lists(self, old, new):
        """Leave a requested change of the maintenance lists to a person. The sentences that are not in the lists."""
        entries, rest = [], []
        for program, sentences in ((self.old, old), (self.new, new)):
            mine = [each for each in sentences if program.topic(each.line)[0] == "boundaries"]
            entries.append([(_plain(each.line), _plain(child), child) for each in mine for child in each.line.children])
            rest.append([each for each in sentences if not any(each is other for other in mine)])
        before, after = ([entry[:2] for entry in side] for side in entries)
        for side, others, source, words in ((entries[0], after, "earlier version", "is taken out of"),
                                            (entries[1], before, "new version", "is new under")):
            for heading, text, line in side:
                if (heading, text) not in others:
                    self.say(f"A person should decide about the list: {text}", source, line, "note", PERSON,
                             f'It {words} "{heading}"')
        if before == after:
            self.say(f"{_plain(self.request.lists)}", "change file", self.request.lists, "broken", CHECKED,
                     "The lists are the same as before.")
        return rest

    def _kept(self, before, after):
        """Give an obligation its own row. True for a sentence that is only counted."""
        topic, rule = self.old.topic(before.line)
        if topic == "example":
            self.examples_to_check.append((before.line, after.line))
            return False
        if topic in ("requirement", "permission", "privacy", "promise"):
            goal = _goal_heading(before.line)
            moved = _mentions(before.line, self.moved) - ({goal[1]} if goal else set())
            if moved:
                self.say(_plain(before.line), "earlier version", before.line, "undecided", UNKNOWN,
                         f'It is measured against "{min(moved)}", which may give something else now.', topic=topic)
                return False
            self._proof(_plain(before.line), before.line, after.line, topic, rule)
            for old_child, new_child in zip(before.line.children, after.line.children):
                for text in dict.fromkeys(_plain(result.line) for result in self.new.results_at(new_child)):
                    self._proof(text, old_child, new_child, topic)
            return False
        return True

    # examples

    def examples(self):
        old_examples = [line for line, _ in self.examples_to_check]
        retired = set()
        for asked in self.request.retired:
            called = asked.tokens[2].value
            matching = [line for line in old_examples if _named_example(line) and line.tokens[1].value == called]
            if not matching:
                wanted = read_source(f"For example, {called.rstrip('.')}.")[0]
                matching = [line for line in old_examples if _written(line) == _written(wanted)]
            if not matching:
                raise EnglishError("The earlier version has no such example.", asked, teach="example")
            retired.update(map(id, matching))
        for old_line, new_line in self.examples_to_check:
            if new_line is None and id(old_line) in retired:
                self.say(_plain(old_line), "change file", old_line, "met", CHECKED, "The change file retires it.",
                         topic="example")
            else:
                self._example(old_line, new_line)
        for line in self.new_examples:
            allowed = self.boundaries is None or any(entry.topic == "examples" for entry in self.boundaries.may)
            if not allowed:
                self.say(_plain(line), "boundaries", line, "broken", CHECKED,
                         "The boundaries don't allow new examples.", topic="example")
                continue
            runs = self.new.example_at(line)
            if not runs and self.new.version.run_problem is not None:
                self.say(_plain(line), "new version", line, "undecided", UNKNOWN,
                         f"The new version wasn't run to its end: {self.new.version.run_problem}", topic="example")
                continue
            self._ran(_plain(line), "new version", line, runs, True)

    def _example(self, old_line, new_line):
        text = _plain(old_line)
        if new_line is None:
            self.say(text, "earlier version", old_line, "broken", CHECKED,
                     "The new version doesn't have this example. If the change makes it wrong, the change file has to "
                     "say that it no longer applies.", topic="example")
            return
        self._ran(text, "earlier version", old_line, self.new.example_at(new_line), bool(self.old.example_at(old_line)))

    def _ran(self, text, source, line, runs, expected):
        failed = next((run for run in runs if not run.held), None)
        if failed is not None:
            self.say(text, source, line, "broken", "counterexample", failed.fact or "It doesn't hold.", topic="example")
        elif runs:
            self.say(text, source, line, "met", f"tested on {len(runs)} sample{'s' if len(runs) > 1 else ''}",
                     topic="example")
        elif self.new.version.run_problem is not None and not (self.rewritten or self.reread or self.added):
            self.say(text, source, line, "met", CHECKED,
                     f"Nothing taught differs. Neither version was run: {self.new.version.run_problem}", topic="example")
        elif self.new.version.run_problem is not None:
            self.say(text, source, line, "undecided", UNKNOWN,
                     f"The new version wasn't run to its end: {self.new.version.run_problem}", topic="example")
        elif expected:
            self.say(text, source, line, "broken", CHECKED, "The program never gets to this example.", topic="example")
        else:
            self.say(text, source, line, "met", CHECKED, "The program doesn't get to it, as before.", topic="example")

    # the program as a whole

    def whole_program(self):
        old, new = self.old, self.new
        shown = {(row.requirement, row.detail) for row in self.rows}
        known = Counter((result.status, _plain(result.line)) for result in old.version.results
                        if result.status != "holds" and result.line is not None)
        for result in new.version.results:
            if result.status == "holds" or any(result.message == detail for _, detail in shown):
                continue
            text = _plain(result.line) if result.line is not None else "Every promise of the program holds."
            if known[result.status, text]:
                known[result.status, text] -= 1
                continue
            status = "broken" if result.status == "fails" else "undecided"
            self.say(text, "new version", _place(result.line) if result.line is not None else None, status,
                     "counterexample" if result.counterexample else UNKNOWN, result.message, topic="promise")
        self._ledger("releases", [(entry["name"], entry["reason"]) for entry in _releases(old)],
                     [(entry["name"], entry["reason"]) for entry in _releases(new)])
        self._ledger("assumptions", _assumptions(old), _assumptions(new))
        if new.version.run_problem is not None and old.version.run_problem is None:
            self.say("The program runs to its end.", "earlier version", None, "broken", "counterexample",
                     new.version.run_problem)
        self._project()
        hosts = self._hosts(new) - self._hosts(old)
        effects = [definition for key, definition in new.definitions.items()
                   if key in self.rewritten and "web" in definition.item.actual_effects
                   and "web" in old.definitions[key].item.actual_effects]
        if hosts:
            self.say("No new outside service is used.", "every change", None, "broken", CHECKED,
                     f"The new version names {', '.join(sorted(hosts))}.", topic="service")
        elif effects:
            self.say("No new outside service is used.", "every change", effects[0].line, "undecided", UNKNOWN,
                     f"{self._called(effects[0]).capitalize()} contacts the web with new steps.", topic="service")
        elif not any(row.topic == "service" for row in self.rows):
            self.say("No new outside service is used.", "every change", None, "met", CHECKED, topic="service")

    def _project(self):
        """Settings, permissions and data that live beside the program."""
        beside = [_project_files(program.compiler) for program in (self.old, self.new)]
        if beside == [None, None]:
            return
        self.say("The project file and its resources stay the same.", "every change", None,
                 "met" if beside[0] == beside[1] else "broken", CHECKED,
                 "" if beside[0] == beside[1] else "The change file doesn't ask for this.")

    @staticmethod
    def _hosts(program):
        lines = [sentence.line for sentence in program.sentences]
        lines += [definition.line for definition in program.definitions.values()]
        return {host.lower() for line in lines for inner in _flat(line) for token in inner.tokens
                if token.kind == "STRING" for host in HOST.findall(str(token.value))}

    def _ledger(self, what, old, new):
        said = {"releases": ("Nothing more is made public", "is now made public"),
                "assumptions": ("Nothing more is taken for granted", "is now taken for granted")}[what]
        extra = list((Counter(new) - Counter(old)).elements())
        for each in extra:
            shown = each[0] if isinstance(each, tuple) else each
            self.say(f"{said[0]}.", "every change", None, "broken", CHECKED, f'"{shown}" {said[1]}.',
                     topic="privacy" if what == "releases" else "requirement")
        if not extra and new:
            self.say(f"{said[0]}.", "every change", None, "met", CHECKED,
                     topic="privacy" if what == "releases" else "requirement")

    # the maintainer's boundaries, which only the earlier version can state

    def limits(self):
        if self.boundaries is None:
            return
        granted = {}
        for entry in self.boundaries.may:
            if entry.topic == "change":
                granted[self._key(self.old, _maintenance.find_part(self.old.compiler, entry.target, entry.line))] = entry
            elif entry.topic is None and self.added:
                self.say(f"Maintenance may {entry.text}.", "boundaries", entry.line, "note", PERSON,
                         "This can't be checked, so it allows nothing.")
        for key in sorted({*self.requested, *self.rewritten}, key=str):
            definition = self.old.definitions[key]
            title = f"Maintenance may change how {self._called(definition)} works."
            if key in granted:
                self.say(title, "boundaries", granted[key].line, "met", CHECKED)
            else:
                self.say(title, "boundaries", self.boundaries.line, "broken", CHECKED,
                         "It isn't listed in what an assistant may do.")
        for entry in self.boundaries.never:
            title = f"Maintenance may never {entry.text}."
            if entry.topic is None:
                self.say(title, "boundaries", entry.line, "note", PERSON)
            elif entry.topic == "change":
                key = self._key(self.old, _maintenance.find_part(self.old.compiler, entry.target, entry.line))
                touched = key in self.requested or key in self.rewritten or key not in self.new.definitions
                self.say(title, "boundaries", entry.line, "broken" if touched else "met", CHECKED)
            elif entry.topic == "permission":
                self._permission(title, entry)
            else:
                self._gathered(title, entry, [row for row in self.rows if row.topic == entry.topic])

    def _permission(self, title, entry):
        verbs = [verb for verb in self.old.compiler.authority_rules
                 if (entry.target + " ").startswith(verb + " ")]
        if not verbs:
            self.say(title, "boundaries", entry.line, "note", PERSON,
                     "No permission in the earlier version is about this.")
            return
        self._gathered(title, entry, [row for row in self.rows if row.topic == "permission"])

    def _gathered(self, title, entry, rows):
        worst = max(rows, key=lambda row: _WORSE.index(row.status), default=None)
        if worst is None or worst.status == "met":
            self.say(title, "boundaries", entry.line, "met", CHECKED,
                     f"Each is listed above ({len(rows)})." if rows else "There are none.")
        else:
            self.say(title, "boundaries", entry.line, worst.status, worst.evidence,
                     f"See: {worst.requirement}")


_WORSE = ("met", "note", "undecided", "broken")


def _releases(program):
    from .describe import _normalize_declassification
    return [_normalize_declassification(entry, "") for entry in getattr(program.compiler, "declassifications", ())]


def _incident_paths(compiler):
    kept = [getattr(compiler, "rule_metadata", None) or {}, *getattr(compiler, "rule_metadata_by_unit", {}).values()]
    return sorted({record["verified_by"] for metadata in kept for record in metadata.values()
                   if record.get("verified_by")})


def _replayed(version, path):
    if version.folder is None:
        return {"status": "missing", "detail": "The program has no folder to look for it in."}
    run = replay_incident(version.source, version.folder, version.name, path)
    recording = Path(version.folder, path)
    return {**run, "recording": recording.read_bytes() if run["status"] == "replayed" else None}


def _said_besides_steps(definition):
    """The promises, conditions and examples of a definition, in the order they are written."""
    promises = {id(line) for line in _promise_lines(definition)}
    return [line for line in _flat(definition.line)
            if id(line) in promises or _maintenance.words_of(line)[:2] == ("for", "example")]


def _texts(definition):
    return Counter(token.value for line in _flat(definition.line) if _maintenance.words_of(line)[:2] != ("for", "example")
                   for token in line.tokens if token.kind == "STRING")


def _assumptions(program):
    return sorted({str(each) for result in program.version.results for each in result.assumptions})


def _from(origin, action, *args, **options):
    """Say which of the three files a problem is in."""
    try:
        return action(*args, **options)
    except EnglishError as error:
        error.origin = origin
        raise


def assess(old_source, new_source, change_source, pin, *, old_folder=None, new_folder=None, old_name=None,
           new_name=None, maintaining=None, reviewed=None, samples=500, seed=0):
    from ._chapter_pin import parse_pin

    old_version = _from("old", read_version, old_source, old_folder, old_name)
    actual = "sha256:" + compute_ast_sha256(old_source, folder=old_folder, program=old_version.compiler)
    wanted = None if pin is None else parse_pin(pin)
    if wanted != actual:
        said = ("A change is checked against a pinned earlier version." if pin is None else
                'A baseline pin is "sha256:" followed by exactly 64 hexadecimal digits.' if wanted is None else
                f"The earlier version does not match its pin ({wanted}).")
        error = EnglishError(said, teach="pin",
                             hint=f"As it is now, its pin is {actual}. Use that only if you have reviewed it.")
        error.origin = "old"
        raise error
    if maintaining is not None:
        _from("old", _known_maintainer, old_version.compiler, maintaining)
    request = _from("change", read_request, change_source, old_version.compiler)
    new_version = _from("new", read_version, new_source, new_folder, new_name)
    old, new = _from("old", Program, old_version), _from("new", Program, new_version)
    assessment = Assessment(old, new, request, samples, seed)
    rows = _from("change", assessment.run)
    new_pin = "sha256:" + compute_ast_sha256(new_source, folder=new_folder, program=new_version.compiler)
    review = _review_code(actual, new_pin, change_source, rows)
    seen = reviewed is not None and reviewed.strip().lower() == review
    for row in rows if seen else ():
        if row.status == "note":
            row.status, row.evidence = "met", REVIEWED
    counts = Counter(row.status for row in rows)
    verdict = ("rejected" if counts["broken"] else "undecided" if counts["undecided"] else
               "awaiting review" if counts["note"] else "accepted")
    return {
        "format": 1,
        "verdict": verdict,
        "baseline_pin": actual,
        "new_ast_sha256": new_pin,
        "review": {"code": review, "given": reviewed is not None, "matches": seen},
        "incidents": assessment.replayed,
        "counts": {status: counts[status] for status in ("met", "broken", "undecided", "note")},
        "requirements": [{"id": name, **asdict(row), "next": NEXT[row.status]}
                         for name, row in zip(_row_names(rows), rows)],
        "seed": seed,
        "samples": samples,
    }


def _known_maintainer(compiler, wanted):
    written = getattr(compiler, "maintenance", None)
    if written is None or written.label != " ".join(wanted.lower().split()):
        raise EnglishError(f'The earlier version has no list for an assistant maintaining "{wanted}".', teach="intent",
                           hint=None if written is None else f'It has one for "{written.label}".')


def _row_names(rows):
    """A name for each requirement that stays the same from one report to the next."""
    seen, names = Counter(), []
    for row in rows:
        name = hashlib.sha256(f"{row.source}\n{row.requirement}".encode()).hexdigest()[:12]
        seen[name] += 1
        names.append(name if seen[name] == 1 else f"{name}-{seen[name]}")
    return names


def _review_code(old_pin, new_pin, change_source, rows):
    from . import __version__

    asked = [f"{row.requirement}\n{row.detail}" for row in rows if row.status == "note"]
    return hashlib.sha256("\n".join((__version__, old_pin, new_pin, change_source, *asked)).encode()).hexdigest()[:16]


NEXT = {
    "met": None,
    "broken": "Correct the new version, or have the change file ask for this.",
    "undecided": "Give evidence for this, or simplify the new steps until it can be proved.",
    "note": "Have a person decide.",
}
HEADINGS = (("broken", "Not kept"), ("undecided", "Not settled"), ("note", "For a person to check"), ("met", "Kept"))
EXITS = {"accepted": 0, "rejected": 1, "undecided": 3, "awaiting review": 4}


def format_assessment(report):
    counts = report["counts"]
    notes = counts["note"]
    head = {"accepted": "Accepted", "rejected": "Rejected", "undecided": "Not accepted: something isn't settled",
            "awaiting review": "Not accepted yet"}
    first = head[report["verdict"]]
    if notes:
        first += f", with {notes} {'point' if notes == 1 else 'points'} for a person to check"
    out = [f"{first}.", f"Compared with the earlier version pinned to {report['baseline_pin']}."]
    if report["review"]["given"] and not report["review"]["matches"]:
        out.append("The review code given is for something else, so it settles nothing here.")
    if report["verdict"] == "awaiting review":
        out.append(f"When a person has checked them, run this again with --accept {report['review']['code']}. "
                   "Any later change makes that code out of date.")
    for status, heading in HEADINGS:
        rows = [row for row in report["requirements"] if row["status"] == status]
        if not rows:
            continue
        out += ["", f"{heading} ({len(rows)}):"]
        for row in rows:
            where = row["source"] + (f", line {row['line']}" if row["line"] is not None else "")
            out.append(f"  {row['requirement']}")
            out.append(f"    {where}: {row['evidence']}." + (f" {row['detail']}" if row["detail"] else ""))
    return "\n".join(out)
