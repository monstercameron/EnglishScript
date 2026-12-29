from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import _inventory
from .lexer import EnglishError

CHECK_LIMIT = 40


@dataclass(frozen=True)
class Edit:
    place: str
    sentence: str
    path: str | None = None
    line: int | None = None


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _block_end(lines, header):
    last = header
    for index in range(header + 1, len(lines)):
        if not lines[index].strip():
            continue
        if not lines[index].startswith((" ", "\t")):
            break
        last = index
    return last


def _position(lines, order, edit, line):
    header = line - 1
    while header < len(lines) - 1 and not lines[header].rstrip().endswith((":", ".")):
        header += 1
    body = next((lines[i] for i in range(header + 1, len(lines)) if lines[i].strip()), "")
    pad = " " * (_indent(body) or 2)
    if edit.place == "before":
        return line - 1, order, edit.sentence
    if edit.place == "after":
        return _block_end(lines, header) + 1, order, edit.sentence
    if edit.place == "body-end":
        return _block_end(lines, header) + 1, order, pad + edit.sentence
    index = header + 1
    if edit.place != "precondition":
        while index < len(lines) and lines[index].strip().startswith(
                ("This verb works only when", "This value works only when")):
            index += 1
    return index, order, pad + edit.sentence


def insert(text, line, edits):
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    planned = [_position(lines, order, edit, edit.line or line) for order, edit in enumerate(edits)]
    for index, _, sentence in sorted(planned, reverse=True):
        lines.insert(index, sentence)
    return newline.join(lines)


class Trial:
    def __init__(self, inventory, path, line, edits):
        self.folder = inventory.folder
        self.name = inventory.name
        self.source = inventory.source
        self.main = str(inventory.compiler.main.path or "")
        self.changed = {}
        grouped = {}
        for edit in edits:
            grouped.setdefault(edit.path or path, []).append(edit)
        for target, own in grouped.items():
            if self._chapter(target):
                text = Path(target).read_text(encoding="utf-8")
                self.changed[Path(target).resolve()] = insert(text, line, own)
            else:
                self.source = insert(self.source, line, own)

    def _chapter(self, target):
        return bool(target) and target != self.main and Path(target).is_file()

    def append(self, target, text):
        """Put these lines at the end of the file at this path, or of the program itself."""
        if not self._chapter(target):
            self.source = self.source.rstrip("\n") + "\n\n" + text
            return
        key = Path(target).resolve()
        old = self.changed.get(key)
        old = Path(target).read_text(encoding="utf-8") if old is None else old
        self.changed[key] = old.rstrip("\n") + "\n\n" + text

    def arguments(self):
        read = (lambda candidate: self.changed.get(Path(candidate).resolve())) if self.changed else None
        return {"folder": self.folder, "name": self.name, "read": read}

    def compile(self):
        try:
            return _inventory.outline(self.source, **self.arguments()), None
        except EnglishError as error:
            return None, error
        except RecursionError:
            return None, EnglishError("This program nests more deeply than I can follow.")

    def act_as(self, refused, who):
        newline = "\r\n" if "\r\n" in self.source else "\n"
        lines = self.source.replace("\r\n", "\n").split("\n")
        number = getattr(refused, "number", None)
        if not number or not 0 < number <= len(lines) or lines[number - 1] != refused.text:
            return None
        index = number - 1
        call = lines[index]
        pad = " " * _indent(call)
        end = index
        for later in range(index + 1, len(lines)):
            if not lines[later].strip():
                continue
            if _indent(lines[later]) <= len(pad):
                break
            end = later
        lines[index:end + 1] = [f"{pad}Acting as {who}:", *("  " + line for line in lines[index:end + 1])]
        self.source = newline.join(lines)
        return call

    def prove(self):
        try:
            return _inventory.load(self.source, **self.arguments()), None
        except EnglishError as error:
            return None, error.message
        except RecursionError:
            return None, "This program nests more deeply than I can follow."


class Checker:
    def __init__(self, inventory, detect, limit=CHECK_LIMIT):
        self.inventory = inventory
        self.detect = detect
        self.limit = limit
        self.seen = {}
        self.acting = {}

    def check_acting(self, key, path, line, edits, actor):
        cache = (path, line, tuple(edits), actor)
        if cache not in self.acting:
            self.acting[cache] = self._acting(path, line, edits, actor)
        keys, answer = self.acting[cache]
        return answer if answer is not None and key not in keys else None

    def _acting(self, path, line, edits, actor):
        setup, who = actor
        trial = Trial(self.inventory, path, line, edits)
        compiled, error = trial.compile()
        if compiled is not None or "must be called inside" not in error.message:
            return set(), None
        if setup:
            declared = edits[0].sentence
            trial.source = trial.source.replace(declared, f"{declared}\n{setup}", 1)
        compiled, error = trial.compile()
        changed = []
        while compiled is None and "must be called inside" in error.message and len(changed) < 10:
            call = trial.act_as(error.line, who)
            if call is None:
                break
            changed.append(call.strip())
            compiled, error = trial.compile()
        if compiled is None:
            return set(), None
        keys = {item["key"] for item in self.detect(compiled)}
        return keys, {"add_first": [setup] if setup else [], "put_inside": f"Acting as {who}:", "these_calls": changed}

    def check(self, key, path, line, edits):
        cache = (path, line, tuple(edits))
        if cache not in self.seen:
            if len(self.seen) >= self.limit:
                return {"checked": False, "compiles": None, "settles": None,
                        "note": f"Not tried: only the first {self.limit} sentences are compiled. Raise --limit."}
            compiled, message = Trial(self.inventory, path, line, edits).compile()
            keys = {item["key"] for item in self.detect(compiled)} if compiled is not None else set()
            self.seen[cache] = (compiled is not None, keys, message.message if message else None)
        compiles, keys, message = self.seen[cache]
        answer = {"checked": True, "compiles": compiles, "settles": compiles and key not in keys}
        if message:
            answer["note"] = message
        return answer
