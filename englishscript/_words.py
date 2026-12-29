from ._articles import article_for
from ._outline import _stored_names
from ._relationships import _RELATION
from .linter import _written_at, chapter_file

LOCAL = ("role", "loop name", "plural of a kind")
HANDED_ON = ("kind", "thing", "variable", "verb", "worked-out value", "set of choices")


def program_words(compiler, source, main_file):
    own = source.splitlines()
    owners = {("thing", entry.slot): entry[0] for _, entry in compiler.names.every()}
    shapes = {}
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            shapes[id(shape.line)] = shape
    reactions = {id(effects.line): effects for _, effects in compiler.reaction_effects}
    units = {unit.file: unit for unit in compiler.chapters.values() if unit is not compiler.main}
    found = []
    for what, written, of, line, col, width, more in compiler.defined:
        if written in compiler.stand_ins or more["library"] or more["scope"] is not None or what in LOCAL:
            continue
        chapter = chapter_file(line)
        entry = {"name": written, "what": what, "of": of, "type": more["type"], "file": chapter or main_file,
                 "line": _written_at(line, col, width, written, own)[0]}
        shares = units[chapter].shares if chapter in units else None
        if shares is not None and what in HANDED_ON:
            entry["shared"] = written.casefold() in {str(name).casefold() for name in shares}
        shape = shapes.get(id(line))
        if what == "verb" and shape is not None:
            entry["usage"] = shape.usage()
            effects = getattr(shape, "effects", None)
        else:
            effects = reactions.get(id(line)) if what == "reaction" else None
        if effects:
            entry["changes"] = _stored_names(compiler, owners, (key for key, _, _ in effects.changes))
            heard = []
            compiler.with_reactions(effects, heard)
            entry["sets_off"] = list(dict.fromkeys(
                each.line.text.strip().rstrip(":").strip() for each in heard if not each.line.library))
        if entry not in found:
            found.append(entry)
    return found + _relationships(compiler, main_file)


def _relationships(compiler, main_file):
    found = []
    for unit in dict.fromkeys([compiler.main, *compiler.chapters.values()]):
        if getattr(unit, "kind", None) == "library":
            continue
        for number, row in enumerate((getattr(unit, "source", None) or "").splitlines(), 1):
            match = _RELATION.fullmatch(row.strip())
            if match:
                found.append({"name": row.strip().partition(" when ")[0], "what": "relationship",
                              "of": match["object"], "type": None,
                              "file": main_file if unit is compiler.main else unit.file, "line": number})
    return found


def _a(word):
    return f"{article_for(word.split(' ')[0]) or ('an' if word[0].lower() in 'aeiou' else 'a')} {word}"


def _called(entry):
    what, of = entry["what"], entry["of"]
    if what == "thing" and of:
        return _a(of)
    said = "value" if what == "variable" else what
    said = _a(said)
    if of and what in ("property", "worked-out property", "adjective"):
        said += f" of {_a(of)}"
    if of and what == "choice":
        said += f" of {of}"
    if entry["type"] and what in ("property", "worked-out property", "variable", "worked-out value"):
        said += f", {entry['type']}"
    return said


def word_lines(words):
    lines = []
    for entry in words:
        said = f"- `{entry['name']}`: {_called(entry)}"
        if "usage" in entry:
            said += f", written `{entry['usage']}`"
        closed = "; only that chapter can use it" if entry.get("shared") is False else ""
        said += f" ({entry['file']}, line {entry['line']}{closed})"
        if "changes" in entry:
            said += f". Changes: {', '.join(entry['changes'])}." if entry["changes"] else ". Changes nothing that is kept."
        if entry.get("sets_off"):
            said += f" Can set off: {', '.join(f'`{each}`' for each in entry['sets_off'])}."
        lines.append(said)
    return lines
