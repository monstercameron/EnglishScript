"""Problems grouped under the sentences that cause them, and a checked preview of what an edit would change."""
import difflib
import hashlib
import json
import os
import pickle
import re
import select
import signal
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

from .compiler import Compiler, join_words
from .linter import examine

FORMAT = "englishscript-diagnostics"
VERSION = 1
PREVIEW_SECONDS = 10.0
MOST_PREVIEWS = 3


class OutOfTime(BaseException):
    pass


class BoundedCompiler(Compiler):
    """The ordinary compiler, given up between two sentences once its time is over."""

    def __init__(self, folder=None, name=None, read=None, until=None, promises=True):
        super().__init__(folder, name, read)
        self.until = until
        self.promises = promises
        self.unchecked_promises = False

    def sentence(self, lines, i):
        if self.until is not None and time.monotonic() > self.until:
            raise OutOfTime
        return super().sentence(lines, i)

    def check_promises(self, steps, linting=False, check_rules=False):
        if not self.promises and self.has_promises:
            self.unchecked_promises = True
            return []
        return super().check_promises(steps, linting, check_rules)


def revision(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def within(seconds, work):
    """What `work(until, alone)` gives, or None when it takes longer than `seconds`."""
    until = time.monotonic() + seconds
    if not hasattr(os, "fork") or threading.active_count() != 1:
        try:
            return work(until, False)
        except OutOfTime:
            return None
    sys.stdout.flush()
    sys.stderr.flush()
    read_end, write_end = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(read_end)
            data = pickle.dumps(work(until, True))
            while data:
                data = data[os.write(write_end, data):]
        except BaseException:
            os._exit(1)
        os._exit(0)
    os.close(write_end)
    data = bytearray()
    try:
        while True:
            ready, _, _ = select.select([read_end], [], [], max(0.0, until - time.monotonic()))
            if not ready:
                os.kill(pid, signal.SIGKILL)
                return None
            chunk = os.read(read_end, 65536)
            if not chunk:
                break
            data += chunk
    finally:
        os.close(read_end)
        _, status = os.waitpid(pid, 0)
    if status != 0 or not data:
        raise ValueError("the check stopped before it finished")
    return pickle.loads(bytes(data))


def _entry(problem, number, prefix="p"):
    found = problem.as_dict()
    found.update(id=f"{prefix}{number}", code=problem.code or problem.category)
    return found


def _why(how, name, cause):
    if how == "refused name":
        return f'It uses "{name}", which line {cause["line"]} was to define.'
    if how == "unread file":
        return f"It uses a word that the file named on line {cause['line']} may define."
    return "It is about the same line."


def group(source, folder=None, name=None, read=None, compiler=None):
    """The linter's problems, unchanged, with the later errors it left out and what each may come from."""
    problems, compiler = examine(source, folder, name, read, compiler)
    collector = compiler.lint if compiler is not None else None
    entries = [_entry(problem, number) for number, problem in enumerate(problems, 1)]
    ids = {id(problem): entry for problem, entry in zip(problems, entries)}
    left_out = []
    causes = {}
    for problem, found in (collector.left_out if collector is not None else ()):
        entry = _entry(problem, len(left_out) + 1, "later-")
        ids[id(problem)] = entry
        left_out.append(entry)
        causes[entry["id"]] = found
    unchecked = {ids[problem]["id"]: {"from": lines[0], "to": lines[1]}
                 for problem, lines in (collector.unchecked.items() if collector is not None else ()) if problem in ids}
    dependents = defaultdict(list)
    for entry in left_out:
        for root, certain, why in _roots(entry["id"], causes, ids):
            dependents[root].append({"id": entry["id"], "certainty": "likely" if certain else "tentative", "why": why,
                                     "unchecked_lines": unchecked.get(entry["id"])})
    groups = []
    for entry in entries:
        groups.append({"root": entry["id"], "dependents": dependents[entry["id"]],
                       "unchecked_lines": unchecked.get(entry["id"])})
    groups.sort(key=lambda item: next(e["kind"] != "error" for e in entries if e["id"] == item["root"]))
    placed = {dependent["id"] for item in groups for dependent in item["dependents"]}
    return {"format": FORMAT, "version": VERSION, "file": name, "revision": revision(source), "problems": entries,
            "left_out": left_out, "groups": groups,
            "ungrouped": [entry["id"] for entry in left_out if entry["id"] not in placed],
            "finished": compiler is not None,
            "exit_status": int(any(entry["kind"] == "error" for entry in entries))}


def _roots(start, causes, ids):
    """[(the id of a problem in the flat list, is that likely?, why)] for one that was left out."""
    found = {}
    waiting = [(start, True, None)]
    seen = set()
    while waiting:
        at, certain, why = waiting.pop()
        if at in seen:
            continue
        seen.add(at)
        for cause, how, sure, name in causes.get(at, ()):
            entry = ids.get(id(cause))
            if entry is None:
                continue
            reason = why or _why(how, name, entry)
            if entry["id"] in causes:
                waiting.append((entry["id"], certain and sure, reason))
            else:
                before = found.get(entry["id"])
                found[entry["id"]] = (bool(before and before[0]) or certain and sure, before[1] if before else reason)
    if len(found) > 1:
        return [(root, False, why) for root, (_, why) in found.items()]
    return [(root, certain, why) for root, (certain, why) in found.items()]


def _line_map(before, after):
    old, new = before.splitlines(), after.splitlines()
    if len(old) == len(new):
        return {number: number for number in range(1, len(old) + 1)}
    found = {}
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for what, a, b, c, d in matcher.get_opcodes():
        if what == "equal" or what == "replace" and b - a == d - c:
            found.update({a + k + 1: c + k + 1 for k in range(b - a)})
    return found


def _said(text, phrases):
    for phrase in phrases:
        text = re.sub(r"(?<!\w)" + r"\s+".join(map(re.escape, phrase.split())) + r"(?!\w)", "\0", text, flags=re.I)
    return re.sub(r"\bline \d+", "line", text)


def compare(before, after, line_map=None, phrases=()):
    """Which problems an edit resolves, leaves and brings: matched by what they say and where, not by line number."""
    maps = line_map or {}

    def said(entry):
        return entry["file"], entry["code"], entry["kind"], _said(entry["message"], phrases)

    waiting = list(after)
    pairs = {}

    def match(fits):
        by_file = defaultdict(list)
        for other in waiting:
            by_file[other["file"], other["kind"]].append(other)
        for index, entry in enumerate(before):
            if index in pairs:
                continue
            candidates = by_file[entry["file"], entry["kind"]]
            found = next((other for other in candidates if fits(entry, other)), None)
            if found is not None:
                pairs[index] = found
                candidates.remove(found)
        waiting[:] = [entry for entries in by_file.values() for entry in entries]

    def same_place(entry, other):
        mapped = maps.get(entry["file"])
        return other["line"] == (entry["line"] if mapped is None else mapped.get(entry["line"]))

    def same_sentence(entry, other):
        return _said(entry["sentence"], phrases).strip() == _said(other["sentence"], phrases).strip()

    match(lambda entry, other: said(entry) == said(other) and same_place(entry, other))
    match(lambda entry, other: said(entry) == said(other) and same_sentence(entry, other))
    match(lambda entry, other: entry["col"] == other["col"] and entry["sentence"] == other["sentence"]
          and same_place(entry, other))
    found = {"resolved": [entry for index, entry in enumerate(before) if index not in pairs],
             "remaining": [{**pairs[index], "was_line": entry["line"], "was_message": entry["message"]}
                           for index, entry in enumerate(before) if index in pairs],
             "introduced": waiting}
    for entries in found.values():
        entries.sort(key=lambda entry: (entry["file"] or "", entry["line"], entry["col"] or 0))
    return found


def _key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def _survey(source, folder, name, read, until, promises, chapters=()):
    """Every problem of a program and of each chapter it uses, each chapter read as a file of its own."""
    found, files, waiting, skipped = [], {}, [(None, source, folder, name)], False
    waiting += [(path, None, where, str(path)) for path, where in chapters]
    seen = {_key(Path(folder or ".") / Path(name).name)} if name else set()
    while waiting:
        path, text, where, called = waiting.pop(0)
        if path is not None:
            if _key(path) in seen:
                continue
            seen.add(_key(path))
            text = read(path) if read is not None else None
            if text is None:
                try:
                    text = Path(path).read_text(encoding="utf-8")
                except (OSError, UnicodeError):
                    continue
        if time.monotonic() > until:
            raise OutOfTime
        compiler = BoundedCompiler(where, called, read, until, promises)
        grouped = group(text, where, called, read, compiler)
        skipped = skipped or compiler.unchecked_promises
        own = None if path is None else str(path)
        files[own] = text
        entries = grouped["problems"] + grouped["left_out"]
        units = [unit for unit in compiler.chapters.values() if unit is not compiler.main and unit.path is not None]
        surveyed = {unit.file for unit in units}
        found += [{**entry, "file": own if entry["file"] is None else entry["file"]} for entry in entries
                  if entry["file"] not in surveyed and (path is None or entry["code"] != "unused")]
        waiting += [(unit.path, None, unit.folder, str(unit.path)) for unit in units]
    return found, files, [(path, Path(path).parent) for path in files if path is not None], skipped


def preview(source, changed, folder=None, name=None, read=None, seconds=PREVIEW_SECONDS, phrases=(), expected=None):
    """What replacing texts would do to the problems of a program and its chapters. Writes no file.

    `changed` maps None (the program) or a chapter's path to its new text. `expected` is the
    revision of the program the edit was made for."""
    began = time.monotonic()
    result = {"status": "unavailable", "reason": None, "revision": revision(source), "limit_seconds": seconds,
              "resolved": [], "remaining": [], "introduced": [], "not_checked": []}
    if expected is not None and expected != result["revision"]:
        return {**result, "status": "stale", "reason": "The text has changed since this edit was planned."}
    texts = {_key(path): text for path, text in changed.items() if path is not None}

    def new_read(path):
        if _key(path) in texts:
            return texts[_key(path)]
        return read(path) if read is not None else None

    def work(until, alone):
        before, old, chapters, skipped = _survey(source, folder, name, read, until, alone)
        after, new, _, also = _survey(changed.get(None, source), folder, name, new_read, until, alone, chapters)
        maps = {file: _line_map(text, new[file]) for file, text in old.items() if file in new}
        return compare(before, after, maps, phrases), skipped or also

    try:
        found = within(seconds, work)
    except (OSError, ValueError, pickle.PickleError) as error:
        return {**result, "reason": f"The preview could not be made: {error}"}
    result["seconds"] = round(time.monotonic() - began, 3)
    if found is None:
        return {**result, "reason": f"Checking the edit did not finish in {seconds:g} seconds."}
    delta, promises_skipped = found
    result.update(delta, status="checked")
    if promises_skipped:
        result.update(status="partly checked", not_checked=["promises"],
                      reason="Promises were not proved for this preview.")
    return result


def summary(result):
    if result["status"] not in ("checked", "partly checked"):
        return result["reason"]
    counts = [sum(entry["kind"] == "error" for entry in result[part]) for part in ("resolved", "remaining", "introduced")]

    def errors(count, singular, plural):
        return f"{count} {singular if count == 1 else plural}"

    text = " · ".join((errors(counts[0], "error resolves", "errors resolve"),
                       errors(counts[1], "error remains", "errors remain"),
                       errors(counts[2], "new error", "new errors")))
    warnings = sum(entry["kind"] == "warning" for entry in result["introduced"])
    if warnings:
        text += " · " + errors(warnings, "new suggestion", "new suggestions")
    return text + (f" ({result['reason']})" if result["reason"] else "")


def with_fix(source, fix):
    rows = source.splitlines(keepends=True)
    row = rows[fix["line"] - 1]
    ending = row[len(row.rstrip("\r\n")):]
    return "".join([*rows[:fix["line"] - 1], fix["text"] + ending, *rows[fix["line"]:]])


def add_previews(report, source, folder=None, name=None, read=None, seconds=PREVIEW_SECONDS):
    """Preview the certain corrections of the first few roots, inside one limit of time for them all."""
    entries = {entry["id"]: entry for entry in report["problems"]}
    until = time.monotonic() + seconds
    made = 0
    for item in report["groups"]:
        entry = entries[item["root"]]
        item["preview"] = None
        if entry["kind"] != "error" or entry["fix"] is None or entry["file"] is not None:
            continue
        edit = {"file": None, "line": entry["fix"]["line"], "text": entry["fix"]["text"]}
        left = until - time.monotonic()
        if made >= MOST_PREVIEWS or left <= 0:
            result = {"status": "unavailable", "reason": "The limit of previews for one report was reached."}
        else:
            made += 1
            result = preview(source, {None: with_fix(source, entry["fix"])}, folder, name, read, left,
                             expected=report["revision"])
        item["preview"] = {"edit": edit, **result}
    return report


def render(report, filename=None):
    entries = {entry["id"]: entry for entry in report["problems"] + report["left_out"]}
    if not report["problems"]:
        return "Nothing to mend: every sentence reads one way."
    lines = []
    heading = None
    for item in report["groups"]:
        root = entries[item["root"]]
        wanted = "Start here" if root["kind"] == "error" else "Suggestions"
        if wanted != heading:
            lines += ([""] if lines else []) + [wanted]
            heading = wanted
        where = f"{root['file']}, line {root['line']}" if root["file"] else f"{root['line']:>4}"
        lines.append(f"{where}  {root['message']}")
        if root["hint"]:
            lines += [f"      {text}" for text in root["hint"].split("\n")]
        for certainty, said in (("likely", "depend on this sentence"), ("tentative", "may depend on this sentence")):
            some = [entries[d["id"]] for d in item["dependents"] if d["certainty"] == certainty]
            if some:
                places = join_words([str(entry["line"]) for entry in some])
                places = ("line " if len(some) == 1 else "lines ") + places
                noun = "later error" if len(some) == 1 else "later errors"
                verb = said.replace("depend", "depends", 1) if len(some) == 1 and certainty == "likely" else said
                lines.append(f"      {len(some)} {noun} {verb} ({places}).")
        unchecked = item["unchecked_lines"]
        if unchecked is not None:
            first, last = unchecked["from"], unchecked["to"]
            lines.append(f"      Line {first} was not checked." if first == last
                         else f"      Lines {first} to {last} were not checked.")
        if item.get("preview"):
            lines.append(f"      Preview: {item['preview']['edit']['text'].strip()}")
            lines.append(f"        {summary(item['preview'])}")
    return "\n".join(lines)


def cli(path, source, folder, as_json, seconds=PREVIEW_SECONDS, style_items=()):
    report = add_previews(group(source, folder, path), source, folder, path, seconds=seconds)
    if as_json:
        print(json.dumps({**report, "style": list(style_items)}, ensure_ascii=False, indent=2))
    else:
        print(render(report, path))
        for item in style_items:
            print(f"{item['line']:>4}  [notation style] {item['message']}")
    return report["exit_status"]
