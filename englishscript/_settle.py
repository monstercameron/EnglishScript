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


def insert(text, line, edits):
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    header = line - 1
    while header < len(lines) - 1 and not lines[header].rstrip().endswith((":", ".")):
        header += 1
    start = line - 1
    body = next((lines[i] for i in range(header + 1, len(lines)) if lines[i].strip()), "")
    pad = " " * (_indent(body) or 2)
    planned = []
    for order, edit in enumerate(edits):
        if edit.place == "before":
            planned.append((start, order, edit.sentence))
        elif edit.place == "after":
            planned.append((_block_end(lines, header) + 1, order, edit.sentence))
        elif edit.place == "body-end":
            planned.append((_block_end(lines, header) + 1, order, pad + edit.sentence))
        elif edit.place == "following":
            planned.append((header + 1, order, edit.sentence))
        else:
            index = header + 1
            if edit.place != "precondition":
                while index < len(lines) and lines[index].strip().startswith(
                        ("This verb works only when", "This value works only when")):
                    index += 1
            planned.append((index, order, pad + edit.sentence))
    for index, _, sentence in sorted(planned, reverse=True):
        lines.insert(index, sentence)
    return newline.join(lines)


class Trial:
    def __init__(self, inventory, path, line, edits):
        self.folder = inventory.folder
        self.name = inventory.name
        self.source = inventory.source
        self.read = None
        main = str(inventory.compiler.main.path or "")
        if path and path != main and Path(path).is_file():
            changed = insert(Path(path).read_text(encoding="utf-8"), line, edits)
            target = Path(path).resolve()
            self.read = lambda candidate: changed if Path(candidate).resolve() == target else None
        else:
            self.source = insert(self.source, line, edits)

    def arguments(self):
        return {"folder": self.folder, "name": self.name, "read": self.read}

    def compile(self):
        try:
            return _inventory.outline(self.source, **self.arguments()), None
        except EnglishError as error:
            return None, error.message
        except RecursionError:
            return None, "This program nests more deeply than I can follow."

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

    def check(self, key, path, line, edits):
        cache = (path, line, tuple(edits))
        if cache not in self.seen:
            if len(self.seen) >= self.limit:
                return {"checked": False, "compiles": None, "settles": None,
                        "note": f"Not tried: only the first {self.limit} sentences are compiled. Raise --limit."}
            compiled, message = Trial(self.inventory, path, line, edits).compile()
            keys = {item["key"] for item in self.detect(compiled)} if compiled is not None else set()
            self.seen[cache] = (compiled is not None, keys, message)
        compiles, keys, message = self.seen[cache]
        answer = {"checked": True, "compiles": compiles, "settles": compiles and key not in keys}
        if message:
            answer["note"] = message
        return answer
