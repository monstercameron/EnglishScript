"""Where the work of a proof goes, and where it stopped.

One unit of work is one sentence visited with one possible state. The counts depend on the program, the compiler and
the settings alone. Times depend on the computer, so they are kept apart from the counts."""
from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from .lexer import sentence_on

VERSION = 1
UNIT = "one sentence visited with one possible state"
_current = ContextVar("proof_profile", default=None)


def current_profile():
    return _current.get()


@contextmanager
def profiling(limit=None):
    """Count the work of every proof made meanwhile, and stop it soundly at this many units."""
    from ._proof_cache import no_kept_proofs

    profile = Profile(limit)
    token = _current.set(profile)
    try:
        with no_kept_proofs():
            yield profile
    finally:
        _current.reset(token)


@dataclass
class Sentence:
    """The work done at one sentence, in one part of the proof."""

    line: object
    visits: int = 0
    incoming: int = 0
    outgoing: int = 0
    inside: int = 0
    most: int = 0
    solver_checks: int = 0
    impossible: int = 0
    unfinished: int = 0

    @property
    def growth(self):
        return max(0, self.outgoing - self.incoming)


@dataclass
class Part:
    """One part of the proof: the top level, a verb, a worked-out value, the reactions, or what is left."""

    what: str
    name: str = None
    line: object = None
    state: str = "not started"
    seconds: float = 0.0
    sentences: dict = field(default_factory=dict)
    apart: Sentence = field(default_factory=lambda: Sentence(None))

    @property
    def units(self):
        return sum(sentence.incoming for sentence in self.sentences.values())

    def every(self):
        return (*self.sentences.values(), self.apart)


class Profile:
    def __init__(self, limit=None):
        self.limit = limit
        self.units = 0
        self.stopped_at = None
        self.stopped_in = None
        self.parts = []
        self.proved = None
        self._part = None
        self._open = []

    @property
    def is_stopped(self):
        return self.stopped_in is not None

    @property
    def stopped_because(self):
        return f"the work limit of {self.limit} was reached"

    def _now(self):
        if self._part is None:
            if not self.parts or self.parts[-1].what != "elsewhere":
                self.parts.append(Part("elsewhere", state="done"))
            return self.parts[-1]
        return self._part

    @contextmanager
    def part(self, what, name, line):
        outer, self._part = self._part, Part(what, name, line)
        part = self._part
        self.parts.append(part)
        began = time.process_time()
        part.state = "in progress"
        try:
            yield
        finally:
            part.seconds = time.process_time() - began
            self._part = outer
            if part.state == "in progress":
                part.state = "stopped" if self.stopped_in is part else "done"

    def enter(self, line, states):
        """Count these visits, or say that they would go past the limit."""
        part = self._now()
        if self.is_stopped or self.limit is not None and self.units + states > self.limit:
            if not self.is_stopped:
                self.stopped_in, self.stopped_at = part, line
            elif self.stopped_in is not part and part.state == "in progress":
                part.state = "not started"
            return False
        self.units += states
        sentence = part.sentences.setdefault(id(line), Sentence(line))
        sentence.visits += 1
        sentence.incoming += states
        sentence.most = max(sentence.most, states)
        self._open.append([sentence, self.units])
        return True

    def leave(self, states):
        sentence, before = self._open.pop()
        sentence.inside += self.units - before
        if states is None:
            sentence.unfinished += 1
        else:
            sentence.outgoing += states
            sentence.most = max(sentence.most, states)

    def without_advice(self, results):
        """What is unsettled only because the work stopped needs more work, not another promise."""
        for result in results:
            if self.is_stopped and result.status == "unknown" and self.stopped_because in result.message:
                result.hint = "Raise the work limit, or leave it out."
        return results

    def solved(self, found):
        sentence = self._open[-1][0] if self._open else self._now().apart
        sentence.solver_checks += 1
        sentence.impossible += not found


def _place(line, name):
    if line is None:
        return None
    unit = getattr(line, "unit", None)
    file = getattr(line, "library", None) or getattr(unit, "file", None) or name
    return {"file": str(file) if file is not None else None, "line": line.number, "sentence": sentence_on(line)}


def _counts(sentences):
    sentences = list(sentences)
    return {"units": sum(one.incoming for one in sentences), "outgoing": sum(one.outgoing for one in sentences),
            "growth": sum(one.growth for one in sentences),
            "solver_checks": sum(one.solver_checks for one in sentences),
            "impossible_paths": sum(one.impossible for one in sentences),
            "most_states": max((one.most for one in sentences), default=0)}


def report(profile, results, unsettled_rules, name=None):
    """The profile as data. Everything but `timing` is the same for the same program, compiler and settings."""
    sentences = []
    for part in profile.parts:
        for one in part.sentences.values():
            sentences.append({"part": part.what, "of": part.name, "at": _place(one.line, name), "visits": one.visits,
                              "incoming_states": one.incoming, "outgoing_states": one.outgoing, "growth": one.growth,
                              "units": one.incoming, "units_with_what_is_inside": one.incoming + one.inside,
                              "most_states": one.most, "solver_checks": one.solver_checks,
                              "impossible_paths": one.impossible, "unfinished_visits": one.unfinished})
    sentences.sort(key=lambda one: (-one["units"], -one["growth"], str(one["at"] and one["at"]["file"]),
                                    one["at"]["line"] if one["at"] else 0, one["part"], str(one["of"])))
    open_ones = [one for one in results if one.status == "unknown" and one.rule_text is None]
    return {
        "report": "proof-profile",
        "version": VERSION,
        "program": name,
        "unit_of_work": UNIT,
        "work_limit": profile.limit,
        "stopped": None if not profile.is_stopped else {
            "at": _place(profile.stopped_at, name), "part": profile.stopped_in.what, "of": profile.stopped_in.name},
        "totals": _counts(one for part in profile.parts for one in part.every()),
        "parts": [{"part": part.what, "of": part.name, "at": _place(part.line, name), "state": part.state,
                   **_counts(part.every())} for part in profile.parts],
        "sentences": sentences,
        "promises": {status: sum(one.status == status for one in results if one.rule_text is None)
                     for status in ("holds", "fails", "unknown")},
        "not_settled": [_place(one.line, name) for one in open_ones],
        "rules_not_settled": list(unsettled_rules),
        "timing": {"seconds": round(sum(part.seconds for part in profile.parts), 3),
                   "parts": [round(part.seconds, 3) for part in profile.parts]},
    }


def _number(count, noun):
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _title(one):
    name = f'"{one["of"]}"' if one["of"] else {"top level": "The top level", "reactions": "Reactions and kept values",
                                               "examples": "The examples", "elsewhere": "Contracts and laws"}.get(one["part"], one["part"])
    where = f', {one["at"]["file"] + " " if one["at"]["file"] else ""}line {one["at"]["line"]}' if one["at"] else ""
    return name + where


def render(told, most=10):
    """The report as sentences for a person."""
    totals = told["totals"]
    out = [f"Work: {_number(totals['units'], 'unit')}, each {told['unit_of_work']}. "
           f"{_number(totals['solver_checks'], 'solver check')}, {_number(totals['impossible_paths'], 'impossible path')}.", ""]
    busy = sorted((part for part in told["parts"] if part["units"]), key=lambda part: -part["units"])
    for part in busy[:most]:
        out.append(f"{_title(part)}: {_number(part['units'], 'unit')}, at most {_number(part['most_states'], 'state')} at once.")
    costly = [one for one in told["sentences"] if one["at"]][:most]
    if costly:
        out += ["", "The sentences that cost the most:"]
        for one in costly:
            out.append(f"  {one['at']['file'] or 'line'} {one['at']['line']}: {_number(one['incoming_states'], 'incoming state')}, "
                       f"{one['outgoing_states']} outgoing: {one['at']['sentence']}")
    growing = max(told["sentences"], key=lambda one: one["growth"], default=None)
    if growing is not None and growing["growth"] and growing["at"]:
        out += ["", f"The largest increase, from {growing['incoming_states']} to "
                    f"{_number(growing['outgoing_states'], 'state')}, comes from line {growing['at']['line']}: "
                    f"{growing['at']['sentence']}"]
    if told["stopped"]:
        at = told["stopped"]["at"]
        where = f" at line {at['line']} ({at['sentence']})" if at else ""
        waiting = [part for part in told["parts"] if part["state"] == "not started"]
        left = len(told["not_settled"]) + len(told["rules_not_settled"])
        out += ["", f"The work limit of {told['work_limit']} was reached{where}. "
                    f"{left} {'promise or rule is' if left == 1 else 'promises and rules are'} left unsettled. {_number(len(waiting), 'part')} of the proof did not start."]
    return "\n".join(out)
