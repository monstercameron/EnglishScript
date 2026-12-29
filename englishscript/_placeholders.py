from __future__ import annotations

from .lexer import EnglishError, chapter_of

SCHEMA = "englishscript.partial_check"
EXITS = {"complete": 0, "partial": 3, "failed": 1, "refused": 1}
WARNING = "Nothing was run, and this is not a release certificate."


def _values(compiler):
    return [value for _, value in compiler.workouts.every()]


def _verbs(compiler):
    found = {}
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", None) or [proc]:
            found[id(shape)] = shape
    return list(found.values())


def _key(line):
    return id(line.unit), line.number


def _subtree(line):
    yield line
    for child in line.children:
        yield from _subtree(child)


class _Owners:
    def __init__(self, compiler):
        self.defined = {}
        for owner in (*_verbs(compiler), *_values(compiler)):
            if owner.line is not None:
                for line in _subtree(owner.line):
                    self.defined[_key(line)] = owner
        self.blocks = {}
        for lines in getattr(compiler, "analogy_unit_lines", {}).values():
            for top in lines:
                for line in _subtree(top):
                    self.blocks.setdefault(_key(line), top)

    def of(self, line):
        if line is None:
            return None
        return self.defined.get(_key(line)) or self.blocks.get(_key(line), line)


def _name(owner, main=None):
    if not hasattr(owner, "params"):
        chapter = chapter_of(owner)
        file = main if chapter is None else chapter.file
        return f"{file}, line {owner.number}"
    said = owner.verb if hasattr(owner, "verb") else f"the {owner.name}"
    chapter = chapter_of(owner.line)
    return said if chapter is None else f"{said} (the {chapter.name} chapter)"


def _relies(compiler, owners):
    from ._undecided import targets

    edges = [(owners.of(line), callee) for callee, line in compiler.calls_made if line is not None]
    edges += [(caller, callee) for caller, callee, _, _ in compiler.passed_verbs.settle(compiler)]
    relies = {id(owner): {_name(owner)} for owner in compiler.unfinished}
    nodes = {id(owner): owner for owner in compiler.unfinished}
    changed = True
    while changed:
        changed = False
        for caller, callee in edges:
            needed = set().union(*(relies.get(id(one), set()) for one in targets(callee)))
            if not needed:
                continue
            nodes[id(caller)] = caller
            have = relies.setdefault(id(caller), set())
            if not needed <= have:
                have |= needed
                changed = True
    return relies, nodes


def _assumed(names):
    return [f"{name} keeps its promises, though its steps are not written" for name in sorted(names)]


def resting(compiler):
    """What a proof takes on trust while steps are unwritten: for the line of a result, and for a proved rule."""
    if not compiler.unfinished:
        return lambda line: [], []
    owners = _Owners(compiler)
    relies, _ = _relies(compiler, owners)
    changers = _assumed(_name(owner) for owner in compiler.unfinished if hasattr(owner, "verb"))
    return lambda line: _assumed(relies.get(id(owners.of(line)), ())), changers


def _text(line):
    return None if line is None else line.text.strip()


def _described(compiler, owner, used_by, main):
    verb = hasattr(owner, "verb")
    kind = owner.return_type if verb else owner.type
    promised = [line for _, line in (*owner.pre_clauses, *owner.post_clauses, *owner.fail_clauses)]
    changes = "nothing"
    if verb:
        changes = "not stated"
        if owner.changes_line is not None:
            changes = "nothing" if owner.changes_only == () else _text(owner.changes_line)
    stated = (owner.never_fails_line, getattr(owner, "changes_line", None), getattr(owner, "no_external_line", None))
    named = owner.verb if verb else owner.name
    intent = compiler.intents.get(named) or compiler.intents.get(f"the {named}")
    chapter = chapter_of(owner.line)
    return {
        "name": _name(owner),
        "symbol": named if chapter is None else f"{chapter.name}.{named}",
        "kind": "verb" if verb else "value",
        "file": main if chapter is None else chapter.file,
        "line": owner.line.number,
        "end_line": max(line.number for line in _subtree(owner.line)),
        "heading": _text(owner.line),
        "roles": [{"name": p.name, "type": compiler.describe(p.type), "linking_word": p.prep} for p in owner.params],
        "returns": None if kind is None else compiler.describe(kind),
        "promises": [_text(line) for line in (*promised, *(line for line in stated if line is not None))],
        "changes": changes,
        "never_fails": owner.never_fails_line is not None,
        "purpose": None if intent is None else intent.purpose,
        "used_by": used_by,
    }


def _check(line, status, message, names, main, sentence=None):
    chapter = None if line is None else chapter_of(line)
    basis = "independent" if not names else "conditional" if status == "holds" else "blocked"
    return {"file": main if chapter is None else chapter.file, "line": None if line is None else line.number,
            "sentence": sentence or _text(line), "status": status, "basis": basis, "relies_on": sorted(names),
            "message": None if status == "holds" else message}


def check(source, folder=None, name=None):
    """Prove what can be proved while some steps are unwritten, and say what each result rests on."""
    from .compiler import prove_source

    main = name or "the program"
    report = {"schema": SCHEMA, "version": 1, "file": main, "complete": False, "placeholders": [], "checks": []}
    try:
        results, proved_rules, compiler = prove_source(source, folder, name)
    except EnglishError as error:
        return {**report, "verdict": "refused", "error": error.render(main), "problems": [error.as_dict()]}
    owners = _Owners(compiler)
    relies, nodes = _relies(compiler, owners)
    unwritten = {id(owner): owner for owner in compiler.unfinished}
    for key, owner in unwritten.items():
        users = sorted(_name(node, main) for other, node in nodes.items()
                       if other != key and _name(owner) in relies[other])
        report["placeholders"].append(_described(compiler, owner, users, main))
    for result in results:
        owner = owners.of(result.line)
        if id(owner) in unwritten and result.rule_text is None:
            continue
        status = "unknown" if result.rule_text is not None and result.status == "holds" else result.status
        report["checks"].append(_check(result.line, status, result.message, relies.get(id(owner), set()), main))
    report["checks"] += _unsettled_effects(compiler, relies, main)
    changers = {_name(owner) for owner in unwritten.values() if hasattr(owner, "verb")}
    report["checks"] += [_check(None, "holds", None, changers, main, text) for text in proved_rules]
    report["checks"] += [_check(None, "unknown", "It can't be told for every change.", changers, main, text)
                         for text in compiler.unsettled_rules]
    if any(each["status"] != "holds" for each in report["checks"]):
        report["verdict"] = "failed"
    else:
        report["verdict"] = "partial" if unwritten else "complete"
    report["complete"] = report["verdict"] == "complete"
    return report


def _could(verb):
    from .compiler import EFFECT_CATEGORIES

    if verb.no_external_line is not None:
        return set(), False
    allowed = EFFECT_CATEGORIES if verb.may_effects is None else verb.may_effects
    return set(allowed) - set(verb.forbid_effects), True


def _ruled_out(bounds):
    from .compiler import EFFECT_CATEGORIES

    for category in EFFECT_CATEGORIES:
        if category in bounds.forbid_effects:
            yield category, *bounds.forbid_lines[category]
        elif bounds.may_effects is not None and category not in bounds.may_effects:
            line = next(iter(bounds.may_lines.values()), bounds.line)
            yield category, line, _text(line)
    if bounds.no_external_line is not None:
        yield "waits", bounds.no_external_line, _text(bounds.no_external_line)


def _unsettled_effects(compiler, relies, main):
    from .compiler import EFFECT_LABELS

    unwritten = {_name(owner): owner for owner in compiler.unfinished if hasattr(owner, "verb")}
    promises = [(shape, shape, None) for shape in _verbs(compiler)
                if (shape.unit is None or shape.unit.kind != "library") and shape.unfinished_line is None]
    promises += [(member, impl, impl.line) for _, _, member, impl, _, _ in compiler.contract_effect_checks]
    found = {}
    for bounds, subject, place in promises:
        reached = sorted(set(relies.get(id(subject), ())) & set(unwritten))
        for category, promised, sentence in _ruled_out(bounds):
            names = [name for name in reached if category in _could(unwritten[name])[0]
                     or category == "waits" and _could(unwritten[name])[1]]
            line = place or promised
            if names and line is not None:
                action = EFFECT_LABELS.get(category, "waits or runs concurrently")
                message = (f"Can't tell yet: {names[0]} has no steps, and nothing under its heading rules out "
                           f"that it {action}.")
                found.setdefault((id(line), sentence), _check(line, "unknown", message, names, main, sentence))
    return list(found.values())


def _counts(report):
    checks = report["checks"]
    return {
        "unwritten": len(report["placeholders"]),
        "independent": sum(c["basis"] == "independent" and c["status"] == "holds" for c in checks),
        "conditional": sum(c["basis"] == "conditional" for c in checks),
        "blocked": sum(c["basis"] == "blocked" for c in checks),
        "failed": sum(c["basis"] == "independent" and c["status"] != "holds" for c in checks),
    }


def _place(entry, main):
    if entry["line"] is None:
        return ""
    return f"line {entry['line']}: " if entry["file"] == main else f"{entry['file']}, line {entry['line']}: "


def written(report):
    if report["verdict"] == "refused":
        return report["error"]
    main = report["file"]
    heads = {"complete": "Complete: every step is written and every check holds.",
             "partial": "Partial check only. " + WARNING,
             "failed": "Not accepted. " + WARNING}
    out = [heads[report["verdict"]]]
    if report["placeholders"]:
        out += ["", "Steps still to be written:"]
        for each in report["placeholders"]:
            gives = "" if each["returns"] is None else f", which gives {each['returns']}"
            out.append(f"  {_place(each, main)}{each['name']}{gives}")
            out += [f"      promises: {sentence}" for sentence in each["promises"]]
            if each["kind"] == "verb" and each["changes"] == "not stated":
                out.append("      does not say what it changes, so anything may change")
            out.append(f"      used by: {', '.join(each['used_by']) or 'nothing yet'}")
    groups = (
        ("Holds on its own:", lambda c: c["basis"] == "independent" and c["status"] == "holds"),
        ("Holds only if the unwritten steps keep their promises:", lambda c: c["basis"] == "conditional"),
        ("Can't be settled from their promises:", lambda c: c["basis"] == "blocked"),
        ("Does not hold:", lambda c: c["basis"] == "independent" and c["status"] != "holds"),
    )
    for title, wanted in groups:
        found = [c for c in report["checks"] if wanted(c)]
        if not found:
            continue
        out += ["", title]
        for each in found:
            out.append(f"  {_place(each, main)}{each['sentence'] or ''}")
            if each["relies_on"]:
                out.append(f"      relies on: {', '.join(each['relies_on'])}")
            if each["message"]:
                out.append(f"      {each['message']}")
    out += ["", ", ".join(f"{count} {label}" for label, count in _counts(report).items()) + "."]
    return "\n".join(out)
