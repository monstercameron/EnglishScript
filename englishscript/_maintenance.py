"""What someone maintaining a program may change and may never change."""
from __future__ import annotations

from dataclasses import dataclass, field

from .lexer import EnglishError

FORM = 'Write: "An assistant maintaining checkout may:", then "It may never:", each with its list below it.'
ADDS = {
    ("add", "examples"): "examples",
}
NEVER = {
    ("remove", "an", "existing", "promise"): "promise",
    ("weaken", "an", "existing", "requirement"): "requirement",
    ("introduce", "a", "new", "external", "service"): "service",
}
CHANGE_WHO = ("change", "who", "may")
PERSON = ("a", "person", "should", "check", "that")


@dataclass(frozen=True)
class Entry:
    text: str
    line: object
    topic: str | None
    target: object = None


@dataclass
class Boundaries:
    label: str
    line: object
    may: list = field(default_factory=list)
    never: list = field(default_factory=list)


def words_of(line):
    return tuple(token.low for token in line.tokens if token.kind != "END")


def _heading(line):
    """("may", what is maintained) or ("never", None) for the start of a list."""
    words = words_of(line)
    if line.terminator != ":" or any(token.kind not in ("WORD", "END") for token in line.tokens):
        return None
    if words == ("it", "may", "never"):
        return "never", None
    if len(words) > 4 and words[0] in ("a", "an") and words[2] == "maintaining" and words[-1] == "may":
        return "may", " ".join(words[3:-1])
    return None


def about_the_lists(line):
    """"checkout" for "Change what an assistant maintaining checkout may do.", or None."""
    words = words_of(line)
    if words[:2] == ("change", "what") and words[4:5] == ("maintaining",) and words[-2:] == ("may", "do"):
        return " ".join(words[5:-2]) or None
    return None


def ahead(sentence):
    return _heading(sentence.line) is not None


def changed_part(line):
    """("value", name) for "change how to work out the refund", ("verb", words) for "change how to check out"."""
    words = words_of(line)
    if words[:2] != ("change", "how"):
        return None
    if words[2:6] == ("to", "work", "out", "the") and len(words) > 6:
        return "value", " ".join(words[6:])
    if words[2:3] == ("to",) and len(words) > 3:
        return "verb", " ".join(words[3:])
    if words[2:3] == ("the",) and words[-3:] == ("is", "worked", "out") and len(words) > 6:
        raise EnglishError("A change to a worked-out value is written another way.", line, teach="intent",
                           hint=f'Write: "{line.text.strip().split()[0]} how to work out the {" ".join(words[3:-3])}".')
    return None


def _entry(line, allowed):
    if line.children:
        raise EnglishError("Each thing in this list is one sentence.", line, teach="intent")
    words, text = words_of(line), line.text.strip().rstrip(".")
    part = changed_part(line)
    if part is not None:
        return Entry(text, line, "change", part)
    if allowed:
        return Entry(text, line, ADDS.get(words))
    if words[:3] == CHANGE_WHO and len(words) > 3:
        return Entry(text, line, "permission", " ".join(words[3:]))
    return Entry(text, line, NEVER.get(words))


def collect(lines):
    """The boundaries these top-level lines state, or None."""
    found = None
    for line in lines:
        heading = _heading(line)
        if heading is None:
            continue
        kind, label = heading
        if not line.children:
            raise EnglishError("This list is empty.", line, hint=FORM, teach="intent")
        if kind == "may":
            if found is not None:
                raise EnglishError("The boundaries of whoever maintains this are already written.", line,
                                   hint="Add the sentence to the first list.", teach="intent")
            found = Boundaries(label, line, may=[_entry(child, True) for child in line.children])
        elif found is None or found.never:
            raise EnglishError('"It may never:" follows the list of what someone maintaining this may do.', line,
                               hint=FORM, teach="intent")
        else:
            found.never = [_entry(child, False) for child in line.children]
    return found


def statement(compiler, sentence):
    from ._intent import _nothing_to_do

    line = sentence.line
    if compiler.scope is not compiler.globals:
        sentence.fail("These lists belong at the top level.", teach="top_level")
    if compiler.unit is not compiler.main:
        sentence.fail("These lists belong in the program's own file, not in a chapter.", teach="top_level")
    kind, label = _heading(line)
    if kind == "may":
        if getattr(compiler, "maintenance", None) is not None:
            sentence.fail("The boundaries of whoever maintains this are already written.",
                          hint="Add the sentence to the first list.", teach="intent")
        compiler.maintenance = collect([line])
        entries = compiler.maintenance.may
    else:
        written = getattr(compiler, "maintenance", None)
        if written is None or written.never:
            sentence.fail('"It may never:" follows the list of what someone maintaining this may do.', hint=FORM,
                          teach="intent")
        entries = written.never = [_entry(child, False) for child in line.children]
        if not entries:
            sentence.fail("This list is empty.", hint=FORM, teach="intent")
    for entry in entries:
        compiler.line = entry.line
        if entry.topic is None:
            compiler.note("this allows nothing, because it can't be checked" if kind == "may"
                          else "only a person can check this")
    compiler.line = line
    return _nothing_to_do()


def own_items(compiler):
    """Every worked-out value and verb the program's own files teach."""
    values = [("value", item) for _, item in compiler.workouts.every()]
    verbs = {id(shape): ("verb", shape) for _, proc in compiler.procs.every() for shape in proc.shapes}
    return [(kind, item) for kind, item in (*values, *verbs.values())
            if item.unit is not None and item.unit.kind != "library" and not getattr(item.line, "library", None)]


def _said(line):
    """The words of "To check out an order (order):" that follow "to", without what is in brackets."""
    words, depth = [], 0
    for token in line.tokens:
        if token.kind == "PUNCT" and token.text in "()":
            depth += 1 if token.text == "(" else -1
        elif token.kind == "PUNCT" and token.text == "," and not depth:
            break
        elif token.kind != "END" and not depth:
            words.append(token.low)
    return " ".join(words[1:])


def find_part(compiler, part, line):
    kind, words = part
    items = [item for found, item in own_items(compiler) if found == kind]
    if kind == "value":
        matching = [item for item in items if item.name == words]
    else:
        matching = [item for item in items if _said(item.line) == words] or [
            item for item in items if item.verb == words]
    if len(matching) == 1:
        return matching[0]
    shown = f'"the {words}"' if kind == "value" else f'"to {words}"'
    if matching:
        raise EnglishError(f"This program teaches {shown} in {len(matching)} ways, so I can't tell which is meant.",
                           line, teach="intent")
    known = sorted({f'"the {item.name}"' if kind == "value" else f'"to {_said(item.line)}"' for item in items})
    raise EnglishError(f"This program doesn't say {shown}.", line,
                       hint=f"It says {', '.join(known[:6])}." if known else None, teach="intent")


def finish(compiler):
    written = getattr(compiler, "maintenance", None)
    if written is None:
        return
    for entry in (*written.may, *written.never):
        if entry.topic == "change":
            find_part(compiler, entry.target, entry.line)
