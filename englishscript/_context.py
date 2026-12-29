"""What a declaration reads, changes, calls and sets off, and what can do the same to it.

Built from the compiler's record of each sentence, without proofs, so the program is never run. A part that
can't be followed makes the result incomplete and is listed in `gaps`."""

import bisect
import json
import re
from pathlib import Path

from . import _dependencies as dependencies
from .lexer import EnglishError

FORMAT = "englishscript.context"
VERSION = 1
DIRECTIONS = ("forward", "reverse", "both")
DEPTH = 40

FORWARD = {
    "writes": "changes", "reads": "is read by", "calls": "calls", "gives": "gives its answer to",
    "triggers": "triggers", "checks": "is checked by", "promises": "carries the promise", "may call": "may call",
}
REVERSE = {
    "writes": "is changed by", "reads": "reads", "calls": "is called by", "gives": "uses the answer of",
    "triggers": "is triggered by", "checks": "checks", "promises": "is promised by", "may call": "may be called by",
}


class Declaration:
    def __init__(self, sort, name, line, summary=None, roles=(), owner=None, shown=None):
        self.sort, self.name, self.line, self.summary = sort, name, line, summary
        self.roles, self.owner = tuple(roles), owner
        self.shown = shown or name
        self.identity = None


def _plain(name):
    return re.sub("\x00\\d*", "", str(name))


def _words(text):
    return " ".join(_plain(text).split())


def _sentence(line):
    return _words(line.text).rstrip(".:").strip()


def _reads_its_target(key, line):
    """Whether "Set X to ..." reads X: naming X to set it is noted as a read too."""
    text = line.text.strip().lower()
    if not text.startswith("set ") or " to " not in text or key[0] not in ("field", "mark", "var"):
        return True
    name = key[1].name if key[0] == "var" else key[2]
    return _words(name).lower() in text.split(" to ", 1)[1]


def _private(c):
    return (any(kind.private_fields or c.forgettable_fields(name) for name, kind in c.kinds.items())
            or any(binding.protected for binding in c.globals.names.values()))


class Graph:
    def __init__(self, program):
        self.c = program.compiler
        self.records = self.c.dependencies
        self.records.link(self.c)
        self.nodes, self.edges, self.gaps = {}, {}, []
        self.hidden = _private(self.c)
        self.declarations = []
        self.by_summary, self.by_line, self.roots, self.starts = {}, {}, {}, {}
        self._declare()
        self._own_lines()
        self._facts()
        self._calls()
        self._uses()
        self._triggers()
        self._providers()
        self._rules()
        self._claims()
        self._gaps()

    def _unit(self, line):
        unit = getattr(line, "unit", None)
        if unit is None or unit.kind == "program":
            return "program"
        if unit.kind == "library":
            return f"library:{unit.name}"
        file = str(unit.file or unit.name)
        return "chapter:" + file.removesuffix(".english")

    def _where(self, line):
        if line is None:
            return None
        unit = getattr(line, "unit", None)
        file = getattr(unit, "file", None) or getattr(unit, "name", None) or self.c.main.file
        return {"file": file, "line": line.number, "column": line.indent + 1}

    def _type(self, given):
        kind = self.c.kinds.get(given)
        return kind.word if kind is not None else _words(self.c.type_text(given))

    def _said(self, text):
        if not self.hidden:
            return text
        return re.sub(r'"[^"]*"', '"(private)"', re.sub(r"\$?\b\d[\d,.]*%?", "(private)", text))

    def _add(self, identity, sort, name, line):
        self.nodes.setdefault(identity, {"id": identity, "sort": sort, "name": name, "at": self._where(line)})
        return identity

    def _declaration(self, sort, name, line, summary=None, roles=(), owner=None, shown=None):
        found = Declaration(sort, name, line, summary, roles, owner, shown)
        self.declarations.append(found)
        if summary is not None:
            self.by_summary[summary] = found
        return found

    def _sentence_declaration(self, sort, line, summary, owner):
        said = self._said(_sentence(line))
        self._declaration(sort, said.lower(), line, summary, owner=owner, shown=said)

    def _declare(self):
        c = self.c
        for _, proc in c.procs.every():
            for shape in proc.shapes:
                if shape.line is None:
                    continue
                sort = "contract verb" if shape.is_contract_stub else "verb"
                self._declaration(sort, _words(shape.verb), shape.line, shape.summary,
                                  ((p.prep or "_", self._type(p.type)) for p in shape.params), shape)
        for _, workout in c.workouts.every():
            if workout.line is not None:
                self._declaration("value", _words(workout.name), workout.line, workout.summary,
                                  ((p.prep or "_", self._type(p.type)) for p in workout.params), workout)
        seen = set()
        for kind in c.kinds.values():
            for name, adjective in kind.adjectives.items():
                effects = adjective.effects
                if effects is None or adjective.line is None or id(adjective) in seen or name.startswith("\0"):
                    continue
                seen.add(id(adjective))
                self._declaration("adjective", f"{kind.word}.{_words(name)}", adjective.line, effects.summary,
                                  owner=adjective, shown=f"whether the {kind.word} is {_words(name)}")
        for effects, line in self.records.reactions:
            self._sentence_declaration("reaction", line, effects.summary, effects)
        for kind in c.kinds.values():
            for rule in (*kind.rules, *kind.history_rules):
                if rule.line is not None:
                    self._sentence_declaration("rule", rule.line, None, (kind.name, rule))
            for prop, line in kind.kept.items():
                if line is not None and isinstance(prop, str):
                    self._sentence_declaration("rule", line, None, (kind.name, prop))
        for rule in c.unique_rules:
            self._sentence_declaration("rule", rule.line, None, (rule.kind, rule))
        counted = {}
        for found in sorted(self.declarations, key=lambda each: (self._unit(each.line), each.line.number)):
            roles = f"({','.join(f'{prep}:{kind}' for prep, kind in found.roles)})" if found.roles else ""
            identity = f"{self._unit(found.line)}/{found.sort}/{found.name}{roles}"
            counted[identity] = counted.get(identity, 0) + 1
            found.identity = identity if counted[identity] == 1 else f"{identity}#{counted[identity]}"
            self._add(found.identity, found.sort, found.shown, found.line)

    def _own_lines(self):
        for found in sorted(self.declarations, key=lambda each: each.line.indent):
            waiting = [found.line]
            while waiting:
                line = waiting.pop()
                self.by_line[id(line)] = found
                waiting.extend(line.children)

    def _sentences(self, line):
        """Where each top-level sentence of the file `line` is in starts, with its words."""
        unit = self._unit(line)
        if unit not in self.roots:
            own = getattr(line, "unit", None)
            if unit == "program":
                text = self.c.main.source
            else:
                path = getattr(own, "path", None)
                text = Path(path).read_text(encoding="utf-8") if path and Path(path).is_file() else ""
            self.roots[unit] = [(number, said.strip()) for number, said in enumerate(text.splitlines(), 1)
                                if said[:1].strip() and not said.startswith("#")]
        return unit, self.roots[unit]

    def _owner(self, line):
        """The declaration whose block `line` is in, or else the top-level sentence it is part of."""
        found = self.by_line.get(id(line))
        if found is not None:
            return found.identity
        unit, sentences = self._sentences(line)
        at = bisect.bisect_right(sentences, line.number, key=lambda each: each[0]) - 1
        number, text = sentences[at] if at >= 0 else (line.number, line.text.strip())
        if (unit, number) not in self.starts:
            said = self._said(_words(text).rstrip(".:"))
            identity = f"{unit}/start/{said.lower()}"
            twin = sum(1 for other in self.starts.values() if other.split("#")[0] == identity)
            if twin:
                identity += f"#{twin + 1}"
            self.starts[unit, number] = identity
            where = self._where(line)
            self.nodes[identity] = {"id": identity, "sort": "start", "name": said,
                                    "at": {**where, "line": number, "column": 1}}
        return self.starts[unit, number]

    def _edge(self, source, target, kind, line, certain=True, reason=None):
        if source is None or target is None or source == target:
            return
        edge = {"from": source, "to": target, "type": kind, "certain": certain, "at": self._where(line)}
        if reason:
            edge["reason"] = reason
        self.edges.setdefault((source, target, kind), edge)

    def _gap(self, reason, line, identity=None):
        gap = {"declaration": identity, "reason": self._said(reason), "at": self._where(line)}
        if gap not in self.gaps:
            self.gaps.append(gap)

    def _declaring(self, kind, name, table):
        while True:
            parent = self.c.kinds[kind].parent
            if parent is None or name not in getattr(self.c.kinds[parent], table):
                return self.c.kinds[kind]
            kind = parent

    def _property(self, kind, name, line=None):
        if kind not in self.c.kinds:
            return None
        declaring = self._declaring(kind, name, "fields")
        unit = self._unit(declaring.line)
        return self._add(f"{unit}/property/{declaring.word}.{_words(name)}", "property",
                         f"the {declaring.word}'s {_words(name)}", declaring.line)

    def _state(self, place):
        """The nodes a place of the compiler's record stands for."""
        sort = "field" if place[0] == "generic" else place[0]
        if sort == "field":
            kind, name = place[1], place[2]
            if kind not in self.c.kinds:
                return []
            names = list(self.c.kinds[kind].fields) if name == "*" else [name]
            return [self._property(kind, each) for each in names]
        if sort == "mark":
            kind, name = place[1], place[2]
            if kind not in self.c.kinds or str(name).startswith("\0"):
                return []
            declaring = self._declaring(kind, name, "adjectives")
            identity = f"{self._unit(declaring.line)}/adjective/{declaring.word}.{_words(name)}"
            return [self._add(identity, "adjective", f"whether the {declaring.word} is {_words(name)}", None)]
        if sort == "things":
            kind = self.c.kinds.get(place[1])
            if kind is None or kind.line is None:
                return []
            return [self._add(f"{self._unit(kind.line)}/kind/{kind.word}", "kind", f"which {kind.plural} there are",
                              kind.line)]
        if sort == "var":
            binding = self.c.globals.names.get(place[2].lower()) or self.c.globals.names.get(place[2])
            if binding is None and all(each.slot != place[1] for each in self.c.globals.names.values()):
                return []
            return [self._add(f"program/name/{_words(place[2])}", "name", _words(place[2]), None)]
        if sort == "answer":
            found = self.by_summary.get(place[1])
            return [found.identity] if found else []
        return []

    def _facts(self):
        """What each sentence itself read and changed, not what the verbs it calls did."""
        written = {(id(line), key[:3]) for how, key, line in self.records.touched if how is not None and line is not None}
        for how, key, line in self.records.touched:
            if line is None:
                continue
            if how is None and (id(line), key[:3]) in written and not _reads_its_target(key, line):
                continue
            if key[0] == "library":
                if how is None:
                    continue
                said = _words(" ".join(str(part) for part in key[1:2]))
                nodes = [self._add(f"program/outside/{said}", "outside", said, None)]
            else:
                place = dependencies.place_of(key)
                nodes = self._state(place) if place is not None else []
            for node in nodes:
                found = self.by_line.get(id(line))
                owner = self._owner(line)
                if how is None:
                    self._edge(node, owner, "checks" if found is not None and found.sort == "rule" else "reads", line)
                else:
                    self._edge(owner, node, "writes", line)

    def _calls(self):
        performed = {summary for summary, _, _ in self.records.performs.values()}
        made = [(summary, self.records.lines.get(key)) for summary, keys in self.records.sites.items()
                if summary not in performed for key in keys]
        made += [(callee.summary, line) for callee, line in self.c.calls_made]
        for summary, line in made:
            if line is None:
                continue
            owner = self._owner(line)
            callee = self.by_summary.get(summary)
            if callee is None:
                self._gap(f"line {line.number} calls something with no declaration that can be followed", line, owner)
            else:
                self._call(owner, callee, line)
        for caller, given, _, line in self.c.passed_verbs.settle(self.c):
            callee = self.by_summary.get(given.summary)
            if callee is None or line is None:
                continue
            doubt = "it is given that verb there" if hasattr(caller, "version_of") else None
            self._call(self._owner(line), callee, line, doubt)

    def _call(self, owner, callee, line, doubt=None):
        if callee.sort in ("value", "adjective"):
            self._edge(callee.identity, owner, "gives", line, not doubt, doubt)
        else:
            self._edge(owner, callee.identity, "calls", line, not doubt, doubt)

    def _uses(self):
        for target, sources in self.records.edges.items():
            if target[0] in ("answer", "runs", "fails", "ends", "stops", "param"):
                continue
            for source, (line, read_line) in sources.items():
                where = read_line or line
                if source[0] != "answer" or where is None:
                    continue
                for node in self._state(source):
                    self._edge(node, self._owner(where), "gives", where)

    def _triggers(self):
        for effects, line in self.records.reactions:
            reaction = self.by_line[id(line)]
            for source in self.records.edges.get(("runs", effects.summary), {}):
                if source[0] in ("field", "mark", "things", "var", "answer"):
                    for node in self._state(source):
                        self._edge(node, reaction.identity, "triggers", line)

    def _providers(self):
        for summary in list(self.records.roles):
            contract = self.by_summary.get(summary)
            for implementation in summary.stands_for:
                found = self.by_summary.get(implementation)
                if contract is not None and found is not None:
                    self._edge(contract.identity, found.identity, "may call", found.line, False,
                               "it runs when that provider is the one in use")

    def _performs(self):
        """A verb held as a value is performed: any that can be there may be the one."""
        for summary, line, _ in self.records.performs.values():
            owner = self._owner(line)
            for each in summary.stands_for:
                found = self.by_summary.get(each)
                if found is not None:
                    self._edge(owner, found.identity, "may call", line, False, "it may be the verb performed there")
            self._gap(f"line {line.number} performs a verb held as a value, and which one is not followed", line, owner)

    def _rules(self):
        for found in self.declarations:
            if found.sort != "rule":
                continue
            kind, rule = found.owner
            if isinstance(rule, str):
                self._edge(found.identity, self._property(kind, rule), "writes", found.line)
                continue
            props = getattr(rule, "props", None)
            if props is None:
                props = (rule.prop,)
            for prop in props:
                if isinstance(prop, str) and prop in self.c.kinds[kind].fields:
                    self._edge(self._property(kind, prop), found.identity, "checks", found.line)

    def _claim(self, line, owner):
        identity = f"{self._unit(line)}/claim/{self._said(_sentence(line).lower())}"
        taken = self.nodes.get(identity)
        if taken is not None and taken["at"] != self._where(line):
            identity += f"#{line.number}"
        self._add(identity, "claim", self._said(_sentence(line)), line)
        found = None if owner is None else self.by_summary.get(owner.summary)
        if found is not None:
            self._edge(found.identity, identity, "promises", line)
        return identity

    def _claims(self):
        for owner, *_, line in self.c.depends_only_rules:
            self._claim(line, owner)
        for owner, subject, _, line in self.records.rules:
            claim = self._claim(line, owner)
            for place in dependencies._subject_places(self.c, owner, subject, line):
                for node in self._state(place):
                    self._edge(node, claim, "checks", line)
        for rule in self.records.paired:
            self._claim(rule.line, rule.owner)

    def _gaps(self):
        self._performs()
        for sources in self.records.edges.values():
            for source in sources:
                if source[0] != "unknown" or "timing" in source[2]:
                    continue
                line = self.records.lines.get(source[1])
                if line is not None:
                    self._gap(f"line {line.number} uses {source[2]}", line, self._owner(line))
        called = {edge["to"] for edge in self.edges.values() if edge["type"] in ("calls", "may call")}
        for found in self.declarations:
            if found.summary in self.records.opaque:
                self._gap(f'"{_sentence(found.line)}" does something that is not recorded', found.line, found.identity)
            if getattr(found.owner, "unfinished_line", None) is not None:
                line = found.owner.unfinished_line
                self._gap(f"line {line.number} is a step still to be written", line, found.identity)
            unit = getattr(found.line, "unit", None)
            if found.identity in called and unit is not None and unit.kind == "library":
                self._gap(f'what the library does for "{found.name}" is not followed', found.line, found.identity)
            if found.sort == "contract verb" and found.identity in called and not found.summary.stands_for:
                self._gap(f'no provider of "{found.name}" is in the program', found.line, found.identity)
        if None in self.records.opaque:
            self._gap("a sentence outside every verb does something that is not recorded", None)

    def at_line(self, number):
        """The declaration of the file being run whose block holds that line."""
        held = [found for found in self.declarations
                if self._unit(found.line) == "program" and found.line.number <= number
                and number <= _last(found.line)]
        return [max(held, key=lambda each: each.line.number).identity] if held else []

    def find(self, asked):
        """The nodes `asked` names: an identity, or the name of one thing."""
        if asked in self.nodes:
            return [asked]
        wanted = " ".join(self._said(asked).lower().replace("’", "'").split()).strip('."')
        bare = re.sub(r"^(the|a|an) ", "", wanted)
        dotted = bare.replace("'s ", ".")
        found = [identity for identity, node in self.nodes.items()
                 if node["name"].lower().rstrip(".") in (wanted, bare)
                 or identity.split("/", 2)[2].lower() in (wanted, bare, dotted)]
        if not found:
            found = [identity for identity, node in self.nodes.items()
                     if node["sort"] in ("adjective", "property")
                     and identity.split("/", 2)[2].lower().partition(".")[2] == bare]
        return sorted([each for each in found if self.nodes[each]["sort"] != "start"] or found)


def _last(line):
    return max((_last(child) for child in line.children), default=line.number)


def _walk(edges, starts, reverse, depth):
    """Breadth first from `starts`: the edges crossed, how far each node is, and whether the depth cut it short."""
    step = {}
    for edge in edges:
        step.setdefault(edge["to" if reverse else "from"], []).append(edge)
    distance = {start: 0 for start in starts}
    waiting, crossed, cut = list(starts), [], False
    for node in waiting:
        for edge in sorted(step.get(node, ()), key=lambda e: (e["from" if reverse else "to"], e["type"])):
            other = edge["from" if reverse else "to"]
            if distance[node] >= depth:
                cut = cut or other not in distance
                continue
            crossed.append(edge)
            if other not in distance:
                distance[other] = distance[node] + 1
                waiting.append(other)
    return crossed, distance, cut


def _groups(edges):
    """The sets of nodes that each affect all the others."""
    step = {}
    for edge in edges:
        step.setdefault(edge["from"], set()).add(edge["to"])
        step.setdefault(edge["to"], set())
    index, low, stack, on, found = {}, {}, [], set(), []
    for root in sorted(step):
        if root in index:
            continue
        work = [(root, iter(sorted(step[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        while work:
            node, rest = work[-1]
            other = next(rest, None)
            if other is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while not group or group[-1] != node:
                        group.append(stack.pop())
                        on.discard(group[-1])
                    if len(group) > 1:
                        found.append(sorted(group))
            elif other not in index:
                index[other] = low[other] = len(index)
                stack.append(other)
                on.add(other)
                work.append((other, iter(sorted(step[other]))))
            elif other in on:
                low[node] = min(low[node], index[other])
    return sorted(found)


def _changes(declared, earlier):
    before = set(earlier.get("declarations", ()))
    return {"removed": sorted(before - set(declared)), "added": sorted(set(declared) - before)}


def _known_as(c, asked):
    bare = re.sub(r"^(the|a|an) ", "", asked.strip().strip('."').lower())
    words = [(what, written, of) for what, written, of, line, *_ in c.defined if not line.library]
    for what, written, of in words:
        if written.lower() != bare:
            continue
        kind = written if what == "kind" else of
        example = next((named for sort, named, owner in words if sort == "property" and owner == kind), None)
        ask = f'as "{_a(kind)}\'s {example}", or about ' if example else "or about "
        if what == "thing":
            return f'"{written}" is {_a(of)}. Ask about one of its properties, {ask}a verb that changes it.'
        if what == "kind":
            return f'"{written}" is a kind of thing. Ask about one of its properties, {ask}a verb that changes one.'
        if what == "adjective":
            return (f'"{written}" is kept on each {of} and has no rule of its own, so there is nothing to follow. '
                    f"Ask about a verb that sets it.")
        if what in ("property", "worked-out property"):
            return f'Nothing reads or changes {_a(of)}\'s {written}.'
    return None


def _a(word):
    return f"{'an' if word[0].lower() in 'aeiou' else 'a'} {word}"


def context(source, asked, folder=None, name=None, read=None, direction="both", depth=DEPTH, since=None,
            line=None):
    """The versioned result for one declaration, the same for the command line and the editor."""
    from .compiler import compile_source

    if direction not in DIRECTIONS:
        raise ValueError(f'the direction is one of {", ".join(DIRECTIONS)}, not "{direction}"')
    if depth < 1:
        raise ValueError("the depth is at least 1")
    graph = Graph(compile_source(source, folder=folder, name=name, read=read, prove=False, unfinished=True))
    declared = sorted(found.identity for found in graph.declarations)
    changes = None if since is None else _changes(declared, since)
    if asked is None and line is not None:
        starts = graph.at_line(line)
        if not starts:
            raise ValueError(f"Nothing is declared at line {line}.")
    else:
        starts = graph.find(asked)
    if not starts:
        gone = changes and [each for each in changes["removed"] if asked.lower() in each.lower()]
        if gone:
            raise ValueError(f'"{asked}" was removed or renamed: {", ".join(gone)} is no longer declared.')
        known = _known_as(graph.c, asked)
        if known:
            raise ValueError(known)
        raise ValueError(f'Nothing in this program is called "{asked}". Name a verb, a worked-out value, an '
                         'adjective, a property as "a claim\'s status", or give an identity.')
    if len(starts) > 1:
        raise ValueError(f'"{asked}" names {len(starts)} things. Ask for one by its identity: {", ".join(starts)}')
    edges = list(graph.edges.values())
    ways = {"forward": (False,), "reverse": (True,), "both": (False, True)}[direction]
    crossed, reached, cut = {}, set(starts), False
    for reverse in ways:
        walked, distance, short = _walk(edges, starts, reverse, depth)
        crossed.update({(e["from"], e["to"], e["type"]): e for e in walked})
        reached.update(distance)
        cut = cut or short
    gaps = list(graph.gaps)
    if cut:
        gaps.append({"declaration": None, "reason": f"the walk stopped {depth} steps out", "at": None})
    result = {
        "format": FORMAT, "version": VERSION, "complete": not gaps, "gaps": gaps,
        "start": starts[0], "direction": direction, "depth": depth,
        "nodes": [graph.nodes[each] for each in sorted(reached)],
        "edges": [crossed[key] for key in sorted(crossed)],
        "groups": _groups(crossed.values()),
        "declarations": declared,
    }
    if changes is not None:
        result["changes"] = changes
    return result


def _tree(result, reverse):
    names = {node["id"]: node["name"] for node in result["nodes"]}
    step = {}
    for edge in result["edges"]:
        step.setdefault(edge["to" if reverse else "from"], []).append(edge)
    words = REVERSE if reverse else FORWARD
    lines, shown = [], {result["start"]}

    def walk(node, deep, out):
        for edge in sorted(step.get(node, ()), key=lambda e: (e["type"], e["from" if reverse else "to"])):
            other = edge["from" if reverse else "to"]
            at = edge["at"]
            file = f", {at['file']}" if at and at["file"] is not None else ""
            where = f"  (line {at['line']}{file})" if at else ""
            doubt = "" if edge["certain"] else f", if {edge['reason']}"
            again = ", shown above" if other in shown else ""
            out.append(f"{'  ' * deep}{words[edge['type']]} {names[other]}{where}{doubt}{again}")
            if other not in shown:
                shown.add(other)
                walk(other, deep + 1, out)

    walk(result["start"], 1, lines)
    return lines


def written(result):
    start = next(node for node in result["nodes"] if node["id"] == result["start"])
    out = [f"{start['name']}  [{start['id']}]"]
    headings = (("forward", False, "What it sets off:"), ("reverse", True, "What can set it off or feed it:"))
    for way, reverse, heading in headings:
        if result["direction"] in (way, "both"):
            found = _tree(result, reverse)
            out += ["", heading, *(found or ["  nothing that is recorded"])]
    if result["groups"]:
        out += ["", "These affect one another:", *("  " + ", ".join(group) for group in result["groups"])]
    for change, names in result.get("changes", {}).items():
        if names:
            out += ["", f"{change.capitalize()} since the earlier result:", *("  " + each for each in names)]
    if result["gaps"]:
        out += ["", "INCOMPLETE. There may be more than is shown:",
                *("  " + gap["reason"] for gap in result["gaps"])]
    return "\n".join(out)


def command(source, asked, *, folder=None, name=None, direction="both", depth=None, since=None, as_json=False):
    """What `--context` prints and the code it exits with."""
    try:
        earlier = None
        if since is not None:
            with open(since, encoding="utf-8") as file:
                earlier = json.load(file)
        result = context(source, asked, folder=folder, name=name, direction=direction,
                         depth=DEPTH if depth is None else depth, since=earlier)
    except EnglishError as error:
        return "\n" + error.render(name), 1
    except (OSError, ValueError) as error:
        return str(error), 2
    return (json.dumps(result, ensure_ascii=False, indent=2) if as_json else written(result)), 0
