"""A checked repair for a name the compiler refused because of a word that already has a meaning.

The plan holds the exact places to change. Nothing is written until the author applies it."""
import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from . import rename as renaming
from ._command_line import source_at
from ._diagnosis import OutOfTime, _said, preview, revision, summary
from ._observer import Observer, observe
from ._reading import lines_of, read_line, written
from .compiler import KEYWORDS, reserved_meaning
from .rename import Edit, RenameRefused, apply_edits

FORMAT = "englishscript-name-repair"
VERSION = 1
REPAIR_SECONDS = 20.0
MOST_ROUNDS = 12
MOST_TRIALS = 40


@dataclass(frozen=True)
class Place:
    line: int
    start: int
    end: int
    text: str
    quoted: bool
    declares: bool


class Withheld(Exception):
    pass


class Look:
    """How every sentence of one version of the text was read."""

    def __init__(self, repair, source):
        self.repair = repair
        self.compiler, _ = observe(source, repair.folder, repair.name, repair.read, Observer(), None, repair.until)
        self.by_line = {}
        for reading in self.compiler.observer.order:
            line = reading.line
            if line.unit is self.compiler.main and not line.library and (reading.entered or reading.nodes):
                for number in lines_of(line):
                    self.by_line.setdefault(number - 1, []).append(reading)
        self.said = {}

    def entered(self, line):
        return line in self.by_line

    def refused(self, line):
        return any(reading.error is not None for reading in self.by_line.get(line, ()))

    def errors(self, line):
        return [reading.error for reading in self.by_line.get(line, ()) if reading.error is not None]

    def phrases(self, line):
        if line not in self.said:
            self.said[line] = [entry for reading in self.by_line.get(line, ())
                               for entry in read_line(self.compiler, reading)["phrases"]]
        return self.said[line]

    def means(self, line, start, end, declared):
        """Is what stands at this place read as the name declared at (line, column)?"""
        for entry in self.phrases(line):
            at = entry["declaration"]
            if (at is not None and entry["line"] == line + 1 and entry["column"] - 1 <= start
                    and entry["column"] - 1 + entry["width"] == end and at["file"] is None and at["library"] is None
                    and (at["line"], at["column"]) == declared):
                return True
        return False

    def meaning(self, line):
        return [(entry["text"].lower(), entry["as"], (entry["declaration"] or {}).get("id"))
                for entry in self.phrases(line)]


def refused_name(source, line, folder=None, name=None, read=None, until=None):
    """(the refused name at a declaration on this line (from 1), None) or (None, why there is none)."""
    observer = Observer(wanted=lambda row: line in lines_of(row) or row.source_map is not None)

    def stop(lines, i, after):
        return lines[i].source_map is None and max(lines_of(lines[i]), default=0) >= line

    compiler, _ = observe(source, folder, name, read, observer, stop, until)
    for reading in observer.order:
        if reading.error is None or line not in lines_of(reading.line) or reading.line.unit is not compiler.main:
            continue
        for attempt in reading.attempts:
            if attempt.error is not reading.error or attempt.node.kind != "new name" or not attempt.blocked:
                continue
            node, row = attempt.node, reading.line
            at = written(row, node.start, node.end)
            blocked = [written(row, tok.col, tok.end) for tok in attempt.blocked]
            if at is None or None in blocked:
                return None, "That sentence was rewritten before it was read, so its name has no exact place."
            before = [tok for tok in row.tokens if tok.end <= node.start and tok.kind != "END"]
            after = next((tok for tok in row.tokens if tok.col >= node.end), None)
            if before and before[-1].is_word("the"):
                before.pop()
            if not before or not before[-1].is_word("let") or after is None or not (
                    after.is_word("be") or after.text == "("):
                return None, "It is not certain where that name begins and ends, so write the sentence again by hand."
            return {"at": at, "blocked": [{**item, "why": reserved_meaning(item["text"].lower())} for item in blocked],
                    "error": reading.error}, None
    return None, f"Line {line} declares no name that was refused for a word with a meaning of its own."


def suggestion(text):
    """The name without its reserved words, or None. It is a spelling that is allowed, not a meaning."""
    kept = [word for word in text.split() if word.lower() not in KEYWORDS]
    return " ".join(kept) or None


class Repair:
    def __init__(self, source, line, folder, name, read, until):
        self.source, self.line, self.folder, self.name, self.read, self.until = source, line, folder, name, read, until
        self.layout = renaming.Reading(source)
        self.trials = 0

    def look(self, edits):
        self.trials += 1
        if self.trials > MOST_TRIALS:
            raise Withheld("There were too many ways to read the later sentences.")
        return Look(self, apply_edits(self.source, edits))

    def places(self, words):
        """Every place that spells the name, in program text and in the fill-ins of quoted text."""
        found = []
        for row in self.layout.lines:
            toks = row.tokens
            for k in range(len(toks) - len(words) + 1):
                run = toks[k:k + len(words)]
                if any(tok.kind != "word" or tok.group != run[0].group for tok in run) \
                        or tuple(tok.low for tok in run) != words:
                    continue
                before = [tok for tok in toks[:k] if tok.group == run[0].group]
                after = toks[k + len(words)] if k + len(words) < len(toks) else None
                if before and before[-1].is_word("the"):
                    before.pop()
                opens = after is not None and after.text == "("
                declares = bool(before) and (before[-1].is_word("let") and (opens or after is not None and after.is_word("be"))
                                             or before[-1].is_word("a", "an") and opens)
                found.append(Place(row.number, run[0].start, run[-1].end, row.raw[run[0].start:run[-1].end],
                                   run[0].group != 0, declares))
        return found

    def scope(self, place):
        """(first line, last line) of the block a declaration belongs to."""
        row = self.layout.lines[place.line]
        if row.parent is None:
            return (place.line, row.last) if row.low(0) in ("to", "a", "an") else (0, len(self.layout.lines) - 1)
        return row.parent, self.layout.lines[row.parent].last

    def shifted(self, edits, place):
        """Where a place of the old text stands once the edits are made: (start, end)."""
        start = place.start
        for edit in edits:
            if edit.line == place.line and edit.end <= place.start:
                start += len(edit.text) - (edit.end - edit.start)
        return start, start + len(self.new)

    def edit(self, place):
        return Edit(place.line, place.start, place.end, renaming.recase(place.text, self.old, self.new))

    def settle(self, declaration, places):
        """The later places that can only be the repaired name, and why each other one was left."""
        edits, left, waiting = [self.edit(declaration)], [], list(places)
        declared = (declaration.line + 1, declaration.start + 1)
        look = self.look(edits)
        problem = next(iter(look.errors(declaration.line)), None)
        if problem is not None:
            raise Withheld(f'With this name, line {declaration.line + 1} is still refused: {problem.message}')
        for _ in range(MOST_ROUNDS):
            by_line = {}
            for place in waiting:
                by_line.setdefault(place.line, []).append(place)
            tried = []
            for line, here in by_line.items():
                if not look.entered(line):
                    continue
                waiting = [place for place in waiting if place.line != line]
                if look.refused(line):
                    tried.append(here)
                else:
                    left += [(place, "This sentence is read as it is written, without the refused name.") for place in here]
            if not tried:
                break
            trial = edits + [self.edit(place) for here in tried for place in here]
            look = self.look(trial)
            sure = [here for here in tried
                    if all(look.means(p.line, *self.shifted(trial, p), declared) for p in here)
                    and (len(here) == 1 or not look.refused(here[0].line))]
            for here in tried:
                if here in sure and (len(here) == 1 or not self.other_ways(edits, here, declared)):
                    edits += [self.edit(place) for place in here]
                    continue
                kept = [] if here in sure and len(here) == 1 else self.one_way(edits, here, declared)
                edits += [self.edit(place) for place in kept]
                left += [(place, "The compiler could not confirm that this is the repaired name.")
                         for place in here if place not in kept]
            look = self.look(edits)
        left += [(place, "The block this stands in could not be read.") for place in waiting]
        return edits, left, look

    def ways(self, edits, here, declared):
        """Each choice of these places that lets their sentence be read, with the name meant at each."""
        for chosen in renaming._subsets(here):
            trial = edits + [self.edit(place) for place in chosen]
            look = self.look(trial)
            if not look.refused(here[0].line) and look.entered(here[0].line) and all(
                    look.means(p.line, *self.shifted(trial, p), declared) for p in chosen):
                yield list(chosen)

    def other_ways(self, edits, here, declared):
        ways = [way for way in self.ways(edits, here, declared) if len(way) < len(here)]
        if ways:
            raise Withheld(f"Line {here[0].line + 1} can be read in more than one way after the repair, "
                           "so change that sentence by hand.")
        return False

    def one_way(self, edits, here, declared):
        ways = list(self.ways(edits, here, declared)) if len(here) > 1 else []
        if len(ways) > 1:
            raise Withheld(f"Line {here[0].line + 1} can be read in more than one way after the repair, "
                           "so change that sentence by hand.")
        return ways[0] if ways else []

    def unchanged(self, before, after, edits):
        """Every sentence that was read before, and was not edited, still means the same."""
        touched = {edit.line for edit in edits}
        for line in before.by_line:
            if line in touched or before.refused(line):
                continue
            if after.refused(line) or before.meaning(line) != after.meaning(line):
                raise Withheld(f"The new name would change how line {line + 1} is read.")


def _spot(place, new=None):
    found = {"line": place.line + 1, "column": place.start + 1, "width": place.end - place.start, "old": place.text}
    return found if new is None else {**found, "new": new}


def plan_repair(source, line, new=None, folder=None, name=None, read=None, seconds=REPAIR_SECONDS):
    """A plan to give the refused name declared on a line (from 1) another name. Writes nothing."""
    began = time.monotonic()
    until = began + seconds
    result = {"format": FORMAT, "version": VERSION, "file": name, "revision": revision(source), "status": "unavailable",
              "reason": None, "declaration": None, "diagnostic": None, "blocked": [], "candidate": new,
              "candidate_from": "author" if new else None, "edits": [], "left": [], "preview": None,
              "result_revision": None, "automatic": False}
    try:
        found, why = refused_name(source, line, folder, name, read, until)
        if found is None:
            return {**result, "reason": why}
        at, error = found["at"], found["error"]
        result.update(declaration=at, blocked=found["blocked"], diagnostic={
            "line": at["line"], "code": error.key, "message": error.message, "rule": error.rule})
        candidate = new or suggestion(at["text"])
        if candidate is None:
            return {**result, "status": "needs a name", "reason": "Every word of this name has a meaning already. "
                                                                 "Enter another name."}
        result.update(candidate=candidate, candidate_from="author" if new else "suggestion")
        repair = Repair(source, line, folder, name, read, until)
        try:
            _plan(repair, at, candidate, result)
        except (Withheld, RenameRefused) as refused:
            return {**result, "status": "withheld", "reason": str(refused)}
    except OutOfTime:
        return {**result, "status": "withheld", "reason": f"The repair could not be checked in {seconds:g} seconds."}
    changed = apply_edits(source, repair.edits)
    delta = preview(source, {None: changed}, folder, name, read, max(0.1, until - time.monotonic()),
                    phrases=[at["text"], result["candidate"]], expected=result["revision"])
    result.update(preview=delta, result_revision=revision(changed))
    if delta["status"] != "checked":
        return {**result, "status": "withheld", "reason": delta["reason"]}
    if delta["introduced"]:
        _set_uncovered_apart(repair, delta, until)
    if delta["introduced"]:
        first = delta["introduced"][0]
        where = f"{first['file']}, line {first['line']}" if first["file"] else f"line {first['line']}"
        return {**result, "status": "withheld",
                "reason": f"The repair would bring a new problem, on {where}: {first['message']}"}
    return {**result, "status": "ready"}


def _set_uncovered_apart(repair, delta, until):
    """Move the problems that any new name would bring to light from "introduced" to "uncovered"."""
    unrelated = "qzname"
    while unrelated in repair.source.lower():
        unrelated += "z"
    changed = apply_edits(repair.source, [replace(edit, text=unrelated) for edit in repair.edits])
    other = preview(repair.source, {None: changed}, repair.folder, repair.name, repair.read,
                    max(0.1, until - time.monotonic()), phrases=[repair.old, unrelated])
    if other["status"] != "checked":
        return

    def told(entry, name):
        return entry["file"], entry["line"], entry["kind"], entry["code"], _said(entry["message"], [name])

    anyway = Counter(told(entry, unrelated) for entry in other["introduced"])
    introduced, uncovered = [], []
    for entry in delta["introduced"]:
        key = told(entry, repair.new)
        (uncovered if anyway[key] > 0 else introduced).append(entry)
        anyway[key] -= 1
    delta.update(introduced=introduced, uncovered=uncovered)


def _plan(repair, at, candidate, result):
    words = renaming._name_words(candidate, "new")
    repair.old, repair.new = at["text"], " ".join(words)
    result["candidate"] = repair.new
    key = tuple(word.lower() for word in words)
    renaming.refuse_reserved(words, repair.new, renaming.reserved_words())
    reading, others = renaming.read_program(repair.source, repair.folder, repair.name, repair.read)
    old_key = tuple(repair.old.lower().split())
    vocabulary = renaming.whole_vocabulary(reading, others)
    renaming.refuse_taken(key, repair.new, vocabulary)
    renaming.refuse_taken(tuple(renaming.pluralize(repair.new).lower().split()), renaming.pluralize(repair.new), {
        words: found for words, found in vocabulary.items() if found[0].what in ("kind", "plural")})
    every = repair.places(old_key)
    declaration = next((place for place in every
                        if (place.line + 1, place.start + 1) == (at["line"], at["column"])), None)
    if declaration is None:
        raise Withheld("The declaration could not be found again in the text.")
    scope = repair.scope(declaration)
    others = [(place, repair.scope(place)) for place in every if place.declares and place != declaration]
    twin = next((place for place, where in others if where == scope), None)
    if twin is not None:
        raise Withheld(f'"{repair.old}" is declared on line {declaration.line + 1} and again on line {twin.line + 1}, '
                       "so a later use could mean either. Give one of them another name by hand first.")
    mine, left = [], []
    for place in every:
        if place == declaration:
            continue
        inside = scope[0] <= place.line <= scope[1] and (place.line, place.start) > (declaration.line, declaration.start)
        nearer = any(where[0] <= place.line <= where[1] and scope[0] <= where[0] and where[1] <= scope[1]
                     for _, where in others)
        if not inside or nearer or place.declares:
            left.append((place, "This stands in another scope."))
        else:
            mine.append(place)
    before = Look(repair, repair.source)
    edits, unsure, after = repair.settle(declaration, mine)
    repair.unchanged(before, after, edits)
    repair.edits = sorted(edits, key=lambda edit: (edit.line, edit.start))
    where = {(place.line, place.start): place for place in every}
    result["edits"] = [_spot(where[edit.line, edit.start], edit.text) for edit in repair.edits]
    result["left"] = [{**_spot(place), "why": why}
                      for place, why in sorted(left + unsure, key=lambda item: (item[0].line, item[0].start))]


def apply_plan(source, plan):
    """The text with a plan's edits made. RenameRefused if the plan is not for exactly this text."""
    if not isinstance(plan, dict) or plan.get("format") != FORMAT or plan.get("version") != VERSION:
        raise RenameRefused(f"That is not a plan of the form {FORMAT}, version {VERSION}.")
    if plan.get("status") != "ready":
        raise RenameRefused(f"That plan is not ready to apply: {plan.get('reason') or plan.get('status')}")
    if plan.get("revision") != revision(source):
        raise RenameRefused("The text has changed since this plan was made, so make a new one.")
    rows = source.splitlines()
    try:
        edits = [Edit(item["line"] - 1, item["column"] - 1, item["column"] - 1 + item["width"], item["new"])
                 for item in plan["edits"]]
        fits = all(0 <= edit.line < len(rows) and rows[edit.line][edit.start:edit.end] == item["old"]
                   for edit, item in zip(edits, plan["edits"]))
        changed = apply_edits(source, edits) if fits else None
    except (KeyError, TypeError, IndexError):
        changed = None
    if changed is None or revision(changed) != plan.get("result_revision"):
        raise RenameRefused("The plan's edits are not the ones that were checked, so make a new one.")
    return changed


def describe(plan):
    if plan["declaration"] is None:
        return plan["reason"]
    lines = [f"“{item['text']}” has a meaning already: {item['why']}. It cannot be part of this name."
             for item in plan["blocked"]]
    if plan["candidate"] is not None:
        said = "Try" if plan["candidate_from"] == "suggestion" else "With"
        lines.append(f"{said} “{plan['candidate']}”" + (" or enter another name." if said == "Try" else ":"))
    if plan["edits"]:
        count = len(plan["edits"])
        lines.append(f"{count} {'replacement' if count == 1 else 'replacements'} in this scope")
        lines += [f"  {item['line']}:{item['column']}  {item['old']} → {item['new']}" for item in plan["edits"]]
    lines += [f"  {item['line']}:{item['column']}  {item['old']} is left: {item['why']}" for item in plan["left"]]
    if plan["preview"] is not None:
        lines.append(summary(plan["preview"]))
        for entry in plan["preview"].get("uncovered", ()):
            where = f"{entry['file']}, line {entry['line']}" if entry["file"] else f"line {entry['line']}"
            lines.append(f"This was there already, on {where}: {entry['message']}")
    if plan["status"] != "ready":
        lines.append(f"Not offered: {plan['reason']}" if plan["status"] == "withheld" else plan["reason"])
    elif plan["candidate_from"] == "suggestion":
        lines.append("This shows that the name can be read, not that it says what you mean.")
    return "\n".join(lines)


def _source(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def cli(path, where, new, as_json):
    found = source_at(path, where)
    if isinstance(found, int):
        return found
    plan = plan_repair(_source(path), found[1][0], new, Path(path).parent, str(path))
    print(json.dumps(plan, ensure_ascii=False, indent=2) if as_json else describe(plan))
    return 0 if plan["status"] == "ready" else 1


def apply_cli(path, plan_path):
    try:
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8-sig"))
        changed = apply_plan(_source(path), plan)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(changed)
    except RenameRefused as refused:
        print(f"Refused: {refused}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"I couldn't apply {plan_path}: {getattr(error, 'strerror', None) or error}.", file=sys.stderr)
        return 1
    count = len(plan["edits"])
    print(f"Changed {count} {'place' if count == 1 else 'places'} in {path}.")
    return 0
