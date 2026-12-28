"""What is in scope at a place in a program, what the compiler knows there, and what may not be done there.

The compiler's own state is copied out when it reaches the place. Nothing is run."""
from ._diagnosis import OutOfTime, revision
from ._observer import Observer, declaration, declared_binding, observe
from ._reading import REFUSED_WHOLE, cli as position_cli, declared_here, lines_of, unit_of
from ._trials import STAND_IN
from .compiler import is_opt, pluralize
from .lexer import EnglishError, own_words, sentence_on

FORMAT = "englishscript-scope"
VERSION = 1
GUARDS = {"if", "otherwise", "while", "for", "repeat", "whenever", "wait"}
MOST_NAMES = 200


def _indent(text):
    return len(text) - len(text.lstrip(" "))


def _is_sentence(text):
    return bool(text.strip()) and not text.lstrip().startswith("#")


def indent_at(rows, line, column=None):
    """How deep a sentence written on this line (from 1) would stand."""
    row = rows[line - 1] if line <= len(rows) else ""
    if row.strip():
        return _indent(row)
    before = next((text for text in reversed(rows[:line - 1]) if _is_sentence(text)), None)
    after = next((text for text in rows[line:] if _is_sentence(text)), None)
    if before is None:
        return 0
    least = _indent(after) if after is not None else 0
    choices = set()
    if before.split("#")[0].rstrip().endswith(":"):
        choices.add(least if least > _indent(before) else _indent(before) + 2)
    depth = _indent(before)
    choices.add(depth)
    for text in reversed(rows[:line - 1]):
        if _is_sentence(text) and _indent(text) < depth:
            depth = _indent(text)
            choices.add(depth)
    allowed = {depth for depth in choices if depth >= least} or {max(choices)}
    wanted = column - 1 if column is not None else len(row) if row else max(allowed)
    return max((depth for depth in allowed if depth <= wanted), default=min(allowed))


class Shot:
    """The compiler's state as data, copied out each time it reaches the place."""

    def __init__(self, wanted):
        self.wanted = wanted
        self.bindings = None
        self.facts = None
        self.names = self.restrictions = self.aliases = None
        self.names_not_shown = 0

    def __call__(self, compiler, line, reading):
        if compiler.unit is not compiler.main or line.library or not self.wanted(line):
            return
        facts = {key: _fact(compiler, key, cause) for key, cause in compiler.observer.facts.items()}
        facts = {key: fact for key, fact in facts.items() if fact is not None}
        first = self.facts is None
        self.facts = facts if first else {key: fact for key, fact in self.facts.items() if key in facts}
        visible = {}
        for name, binding in compiler.scope.visible().items():
            visible.setdefault(_own_name(compiler, name), binding)
        visible.pop(None, None)
        self.bindings = [{**_binding(compiler, binding), "name": name} for name, binding in visible.items()]
        self.keys = [("var", binding.slot) for binding in visible.values()]
        self.names, self.names_not_shown = _names(compiler)
        self.aliases = _aliases(compiler)
        self.restrictions = _restrictions(compiler)


def _own_name(compiler, name):
    """The author's name for a variable, or None for one that the author can't say."""
    said = compiler.stand_ins.get(name, name)
    return None if name.startswith("\0") or said != name and "'s " not in said else said


def _sentence_of(line):
    lines = lines_of(line)
    return {"line": min(lines) if lines else None,
            "sentence": line.raw.strip() if line.raw is not None else sentence_on(line)}


def _said(compiler, key):
    """The words for a place whose value a fact is about, or None."""
    if key[0] == "var":
        binding = next((b for b in compiler.scope.visible().values() if b.slot == key[1]), None)
        return None if binding is None else _own_name(compiler, binding.name)
    if key[0] == "thing":
        return next((entry[0] for _, entry in compiler.names.items() if entry.slot == key[1]), None)
    if key[0] == "field" and isinstance(key[1], tuple) and isinstance(key[2], str) and "\0" not in key[2]:
        owner = _said(compiler, key[1])
        return None if owner is None else f"{owner}'s {key[2]}"
    return None


def _fact(compiler, key, cause):
    sort, about = ("present", key) if key[0] not in ("some", "is_kind", "variant") else (key[0], key[1])
    said = _said(compiler, about)
    if said is None:
        return None
    if sort == "present":
        text = "present"
    elif sort == "some":
        text = "not empty"
    else:
        text = f"is {compiler.word_of(key[2]) if sort == 'is_kind' else key[2]}"
    first = cause.tokens[0].low if cause is not None and cause.tokens and cause.tokens[0].kind == "WORD" else None
    works = cause is not None and "only when" in cause.text.lower() and first == "this"
    certainty = "assumed" if works else "checked on this path" if first in GUARDS else "inferred"
    return {"about": said, "fact": text, "certainty": certainty, "because": None if cause is None else _sentence_of(cause)}


def _binding(compiler, binding):
    type_ = compiler.type_text(binding.type)
    top = compiler.globals.names.get(binding.slot) is binding
    found = {"name": binding.name, "type": type_, "unit": unit_of(type_), "certainty": "declared",
             "optional": bool(is_opt(binding.type)), "present": None, "because": None,
             "declaration": declared_binding(compiler, binding), "constant": bool(binding.fixed),
             "hypothetical": bool(binding.imagined), "private": bool(binding.protected),
             "opinion": binding.integrity == "opinion", "writes": "allowed"}
    imagining = [block for block in compiler.counterfactual_stack]
    if binding.fixed:
        found["writes"] = "refused: it is made with always"
    elif compiler.workout is not None and top:
        found["writes"] = "refused: working something out changes nothing outside"
    elif imagining and id(binding) in imagining[-1].outer_binding_ids:
        found["writes"] = "changes an imagined copy only"
    return found


def _entry(what, name, declared, **more):
    return {"what": what, "name": name, "said_as": more.pop("said_as", name), "declaration": declared, **more}


def _library(value):
    unit = getattr(value, "unit", None)
    return unit is not None and unit.kind == "library"


def _callables(compiler, said=lambda name: name, only=None):
    found = []
    for key, proc in list(compiler.procs.items()):
        for shape in proc.shapes:
            if not _library(shape) and (only is None or shape.unit is only):
                later = bool(shape._prescanned) and compiler.verb is None and compiler.workout is None
                found.append(_entry("verb", shape.verb, declaration(compiler, ("verb", shape)), usage=shape.usage(),
                                    said_as=said(shape.verb), usable=not later and compiler.workout is None,
                                    why="Its definition comes later." if later else
                                    "Working something out uses no verbs." if compiler.workout is not None else None))
    for key, workout in list(compiler.workouts.items()):
        if not _library(workout) and (only is None or workout.unit is only):
            found.append(_entry("worked-out value", workout.name, declaration(compiler, ("worked-out value", workout)),
                                said_as=said(workout.name), type=compiler.type_text(workout.type), usable=True, why=None))
    return found


def _things_and_kinds(compiler, said=lambda name: name, only=None):
    found = []
    for key, entry in list(compiler.names.items()):
        if not _library(entry) and (only is None or entry.unit is only):
            found.append(_entry("thing", entry[0], declaration(compiler, ("thing", entry.slot, entry[1])),
                                said_as=said(entry[0]), type=compiler.type_text(entry[1]), usable=True, why=None))
    for kind in compiler.listed_kinds():
        if not _library(kind) and compiler.can_see(kind.unit, kind.word) and (only is None or kind.unit is only):
            found.append(_entry("kind", kind.word, declaration(compiler, ("kind", kind)), said_as=said(kind.word),
                                usable=True, why=None))
    return found


def _names(compiler):
    found = _things_and_kinds(compiler) + _callables(compiler)
    for alias, unit in compiler.unit.aliases.items():
        before, compiler.qual_unit = compiler.qual_unit, unit
        try:
            word = alias[:1].upper() + alias[1:]
            own = _things_and_kinds(compiler, lambda name: f"{word}'s {name}", unit)
            own += _callables(compiler, lambda name: f"In {word}, {name}", unit)
        finally:
            compiler.qual_unit = before
        own += [_entry("variable", binding.name, declared_binding(compiler, binding), said_as=f"{word}'s {binding.name}",
                       type=unit_of(compiler.type_text(binding.type)), usable=True, why=None)
                for binding in compiler.globals.names.values()
                if binding.unit is unit and unit.shares_name(binding.name) and not binding.name.startswith("\0")]
        for entry in own:
            if entry["what"] == "worked-out value":
                entry["said_as"] = f"{word}'s {entry['name']}"
        found += own
    return found[:MOST_NAMES], max(0, len(found) - MOST_NAMES)


def _aliases(compiler):
    unit = compiler.unit
    aliased = {id(other): alias for alias, other in unit.aliases.items()}
    found = []
    for other in [*unit.uses, *(u for u in unit.aliases.values() if u not in unit.uses)]:
        if other.kind != "chapter":
            continue
        line = next((said for (_, key), said in unit.used.items() if compiler.chapters.get(key) is other), None)
        found.append({"chapter": other.name, "alias": aliased.get(id(other)), "file": other.file,
                      "because": _sentence_of(line) if line is not None else None})
    return sorted(found, key=lambda entry: entry["chapter"] or "")


def _restriction(what, line, text, **more):
    return {"what": what, "text": text, "because": None if line is None else _sentence_of(line), **more}


def _restrictions(compiler):
    found = []
    for block in compiler.counterfactual_stack:
        active = sorted(compiler._active_abilities())
        found.append(_restriction(
            "imagined", block.line, "Changes here are made to a copy of the world, which is thrown away when the block ends."
            if not block.is_consider else "Changes here are tried on a copy; only the possibility that is chosen is carried out."))
        found.append(_restriction(
            "imagined effects", block.line, "A model, the web, waiting and other effects outside the program are refused here"
            + (f", except what is mocked: {', '.join(active)}." if active else " unless they are mocked."), mocked=active))
    owner = compiler.workout
    if owner is not None:
        found.append(_restriction("pure", owner.line, "Working something out can use other worked-out values, but it "
                                  "changes nothing outside this block and uses no verbs."))
    elif compiler.defining:
        found.append(_restriction("pure", compiler.line, "A definition changes nothing."))
    verb = compiler.verb
    if verb is not None:
        if verb.changes_line is not None:
            targets = "" if verb.changes_only else " Nothing at all is listed."
            found.append(_restriction("changes only", verb.changes_line, "This verb may change only what it lists." + targets))
        if verb.no_external_line is not None:
            found.append(_restriction("no outside effects", verb.no_external_line, "This verb has no effect outside the program."))
        if verb.forbid_effects:
            found.append(_restriction("effects refused", verb.line, "This verb never uses: "
                                      + ", ".join(sorted(verb.forbid_effects)) + "."))
        if verb.may_effects is not None:
            found.append(_restriction("effects allowed", verb.line, "This verb uses at most: "
                                      + (", ".join(sorted(verb.may_effects)) or "nothing") + "."))
    return found


def _shifted(value, line):
    """The answer with the line numbers of the text as it was before the stand-in was put in."""
    if isinstance(value, list):
        return [_shifted(item, line) for item in value]
    if isinstance(value, dict):
        found = {key: _shifted(item, line) for key, item in value.items()}
        if isinstance(value.get("line"), int) and not value.get("file") and value["line"] > line:
            found["line"] = value["line"] - 1
        return found
    return value


def _gaps(compiler, line, shift):
    """What the compiler could not learn before this place: refused sentences, and chapters it has not got."""
    found = []
    if compiler.lint is None:
        return found
    hidden = {}
    for name, problems in compiler.lint.hidden_by.items():
        for problem in problems:
            hidden.setdefault(id(problem), []).append(" ".join(name))
    for problem in compiler.lint.problems:
        number = problem.line - 1 if shift and problem.line > line else problem.line
        if problem.kind != "error" or number > line or shift and problem.line == line:
            continue
        lines = compiler.lint.unchecked.get(id(problem))
        if lines is not None and shift:
            lines = tuple(row - 1 if row > line else row for row in lines)
        first = problem.sentence.split()[:1]
        chapter = bool(first) and first[0].lower() == "use"
        found.append({"what": "missing chapter or library" if chapter else "refused sentence", "line": number,
                      "file": problem.file, "message": problem.message, "unknown_names": sorted(hidden.get(id(problem), ())),
                      "unread_lines": None if lines is None else {"from": lines[0], "to": lines[1]}})
    return found


def _proposed(compiler, header, line):
    """The names a "Wish for changes:" block has proposed above this line."""
    found = []
    first = min(lines_of(header), default=0)
    for what, name, of, at, col, width, more in compiler.defined:
        rows = lines_of(at) if at is not None and not at.library and at.unit is compiler.main else ()
        if rows and first < min(rows) < line and what == "variable":
            type_ = more["type"]
            found.append({"name": name, "type": type_, "unit": unit_of(type_), "certainty": "declared",
                          "optional": False, "present": None, "because": None,
                          "declaration": declared_here(compiler, what, name, of, at, col, width, more),
                          "constant": False, "hypothetical": True, "private": False, "opinion": False,
                          "writes": "a proposal only: the value it is for keeps its own value"})
    return found


def scope_at(source, line, column=None, folder=None, name=None, read=None, until=None):
    """What may be named and what is known just before a line (from 1). Compiles; never runs anything."""
    rows = source.split("\n")
    line = max(1, min(line, len(rows)))
    indent = indent_at(rows, line, column)
    result = {"format": FORMAT, "version": VERSION, "file": name, "revision": revision(source),
              "position": {"line": line, "column": column}, "indent": indent, "status": "unavailable", "reason": None,
              "inside": [], "restrictions": [], "bindings": [], "facts": [], "names": [], "names_not_shown": 0,
              "chapters": [], "gaps": [], "untrusted": None}
    try:
        return _look(result, source, rows, line, indent, folder, name, read, until)
    except OutOfTime:
        return {**result, "reason": "This could not be worked out in the time allowed."}


def _look(result, source, rows, line, indent, folder, name, read, until):
    planted = "\n".join([*rows[:line - 1], " " * indent + STAND_IN, *rows[line - 1:]])
    shot = Shot(lambda row: line in lines_of(row) and row.text.strip() == STAND_IN)

    def past(number):
        return lambda lines, i, after: lines[i].source_map is None and max(
            lines[i].number, lines[i].end_number or 0, *(child.number for child in _all(lines[i]))) >= number

    observer = Observer(wanted=lambda row: False, snapshot=shot)
    compiler, _ = observe(planted, folder, name, read, observer, past(line), until)
    result["inside"] = _around(rows, line, indent)
    if shot.bindings is not None:
        result["status"] = "known"
        result["gaps"] = _gaps(compiler, line, True)
        return _filled(result, shot, lambda value: _shifted(value, line))
    whole = Observer(wanted=lambda row: False, snapshot=lambda *_: None)
    compiler, stopped = observe(source, folder, name, read, whole, None, until)
    if not whole.order and isinstance(stopped, EnglishError):
        return {**result, "reason": f"{REFUSED_WHOLE}: {stopped.message}"}
    entered = [reading for reading in whole.order if reading.entered and reading.line.unit is compiler.main
               and not reading.line.library and min(lines_of(reading.line), default=line + 1) <= line]
    around = [item["line"] for item in result["inside"]]
    chosen = max((reading for reading in entered if min(lines_of(reading.line)) in around or not around or
                  min(lines_of(reading.line)) <= around[0]),
                 key=lambda reading: min(lines_of(reading.line)), default=None)
    result["gaps"] = _gaps(compiler, line, False)
    if chosen is None:
        return {**result, "reason": "No sentence before this place could be read."}
    number = min(lines_of(chosen.line))
    shot = Shot(lambda row: number in lines_of(row))
    compiler, _ = observe(source, folder, name, read, Observer(wanted=lambda row: False, snapshot=shot), None, until)
    if shot.bindings is None:
        return {**result, "reason": "No sentence before this place could be read."}
    if chosen.error is None and chosen.line.tokens[0].is_word("wish"):
        result["status"] = "known"
        shot.restrictions.append(_restriction(
            "proposal", chosen.line, "Only Propose and Require may stand here. A proposal changes no stored value."))
        shot.bindings += _proposed(compiler, chosen.line, line)
        shot.keys += [None] * (len(shot.bindings) - len(shot.keys))
        return _filled(result, shot, lambda value: value)
    result["status"] = "last reliable"
    if chosen.error is not None:
        why = f"Line {number} was refused, so what follows it is not known: {chosen.error.message}"
    else:
        why = f"The block of line {number} takes sentences of its own form, so this is what held before it."
    result.update(reason=why, untrusted={"from": number, "to": max(line, number)})
    return _filled(result, shot, lambda value: value)


def _all(line):
    for child in line.children:
        yield child
        yield from _all(child)


def _around(rows, line, indent):
    found = []
    depth = indent
    for number in range(line - 1, 0, -1):
        text = rows[number - 1]
        if _is_sentence(text) and _indent(text) < depth:
            depth = _indent(text)
            found.append({"line": number, "sentence": text.strip()})
    return found


def _filled(result, shot, shifted):
    facts = {key: shifted(fact) for key, fact in shot.facts.items()}
    bindings = []
    for key, binding in zip(shot.keys, shot.bindings):
        binding = shifted(binding)
        if binding["optional"]:
            fact = facts.get(key)
            binding["present"] = "present" if fact is not None else "may be nothing"
            binding["certainty"] = fact["certainty"] if fact is not None else "unknown"
            binding["because"] = fact["because"] if fact is not None else None
        bindings.append(binding)
    result.update(bindings=bindings, facts=list(facts.values()), names=shifted(shot.names),
                  names_not_shown=shot.names_not_shown, chapters=shifted(shot.aliases),
                  restrictions=shifted(shot.restrictions))
    return result


def describe(result):
    lines = []
    if result["inside"]:
        first = result["inside"][0]
        lines.append(f"Inside line {first['line']}: {first['sentence']}")
    else:
        lines.append("At the top level")
    if result["reason"]:
        lines.append(result["reason"])
    width = max((len(binding["name"]) for binding in result["bindings"]), default=0)
    for binding in result["bindings"]:
        parts = [binding["unit"] or binding["type"]]
        if binding["present"] is not None:
            because = binding["because"]
            parts.append(binding["present"] + (f" because of line {because['line']}" if because and because["line"] else ""))
        parts += [word for word in ("hypothetical", "private", "opinion") if binding[word]]
        if binding["writes"] != "allowed":
            parts.append(f"writing it {binding['writes']}" if binding["writes"].startswith("changes")
                         else binding["writes"] if binding["writes"].startswith("a proposal")
                         else f"writing it is {binding['writes']}")
        declared = binding["declaration"]
        if declared["line"]:
            parts.append(f"{declared['file']}, line {declared['line']}" if declared["file"] else f"line {declared['line']}")
        lines.append(f"  {binding['name']:<{width}}  " + " · ".join(parts))
    own = {binding["name"] for binding in result["bindings"]}
    for fact in result["facts"]:
        if fact["about"] not in own or fact["fact"] != "present":
            because = f" because of line {fact['because']['line']}" if fact["because"] and fact["because"]["line"] else ""
            lines.append(f"  {fact['about']}: {fact['fact']} ({fact['certainty']}){because}")
    counts = {}
    for entry in result["names"]:
        counts.setdefault(entry["what"], []).append(entry["said_as"])
    for what, names in counts.items():
        lines.append(f"  {pluralize(what)}: {', '.join(dict.fromkeys(names))}")
    for item in result["restrictions"]:
        because = f" (line {item['because']['line']})" if item["because"] and item["because"]["line"] else ""
        lines.append(item["text"] + because)
    for gap in result["gaps"]:
        names = f" Not known because of it: {', '.join(gap['unknown_names'])}." if gap["unknown_names"] else ""
        lines.append(f"Gap: {gap['what']} on line {gap['line']}. {gap['message']}{names}")
    return "\n".join(lines)


def cli(path, where, as_json):
    return position_cli(path, where, as_json, scope_at, describe)
