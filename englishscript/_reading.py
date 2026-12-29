"""How one sentence was read, phrase by phrase, or where its reading stopped and why."""
import json
import re
from pathlib import Path

from ._command_line import source_at
from ._diagnosis import revision
from ._languages.base import LanguageSourceMap
from ._observer import Observer, declaration, declared_binding, declared_role, observe, place
from .compiler import KEYWORDS, pluralize, reserved_meaning
from .lexer import own_words, sentence_on

FORMAT = "englishscript-reading"
VERSION = 1
MOST_ALTERNATIVES = 3
REFUSED_WHOLE = "The whole program was refused, so none of its sentences was read"
VAGUE = {"sentence_form", "value_needed", "value_order"}
ARTICLES = {"the", "a", "an", "all"}


def unit_of(type_):
    return re.sub(r"\bmoney\b", "USD", type_) if isinstance(type_, str) else type_


def written(line, start, end):
    """{"text", "line", "column", "width"} of a run of a sentence as its author wrote it, or None."""
    at = place(line, start, max(1, end - start))
    if at is None:
        return None
    text = line.text[start:end]
    if isinstance(line.source_map, LanguageSourceMap):
        text = (line.source_map.line_text(at[0]) or "")[at[1]:at[1] + at[2]]
    return {"text": text, "line": at[0], "column": at[1] + 1, "width": at[2]}


class Phrases:
    """The phrases of one line, from the nodes the readers left."""

    def __init__(self, compiler, line):
        self.compiler, self.line = compiler, line
        self.found = []

    def add(self, sort, start, end, type_=None, declared=None, **more):
        at = written(self.line, start, end)
        if at is None or end <= start:
            return None
        if any(old["start"] == start and old["end"] == end for old in self.found):
            return None
        entry = {**at, "as": sort, "type": type_, "unit": unit_of(type_), "declaration": declared, **more,
                 "start": start, "end": end}
        self.found.append(entry)
        return entry

    def walk(self, node, start=None):
        if node.line is not self.line or node.error is not None and node.kind != "verb" and not node.children:
            return
        begin = node.start if start is None else start
        declared = declaration(self.compiler, node.declaration) if node.declaration is not None else None
        if node.kind == "verb":
            self.verb(node, declared)
        elif node.kind in ("name", "pronoun", "property"):
            if node.error is None:
                self.add(node.kind, begin, node.end, node.type, declared, writes=getattr(node, "written", False))
        elif node.kind == "adjective":
            self.add("adjective", node.start, node.end, None, declared)
        elif node.kind == "type":
            self.add("type", node.start, node.end, node.name, declared)
        elif node.kind == "worked-out value":
            words = len(node.name.split())
            toks = [tok for tok in node.sentence.toks if tok.col >= node.start][:words]
            if toks and node.error is None:
                self.add(node.kind, begin, toks[-1].end, node.type, declared)
            self.roles(node)
        elif node.kind == "group" and node.error is None and declared is not None:
            names = {declared["name"].lower(), pluralize(declared["name"]).lower(),
                     getattr(node.declaration[1], "plural", "").lower()}
            nouns = [tok for tok in node.sentence.toks if tok.kind == "WORD" and node.start <= tok.col < node.end
                     and tok.low in names]
            if nouns:
                self.add("kind", nouns[-1].col, nouns[-1].end, f"group of {pluralize(declared['name'])}", declared)
        elif node.literal and node.error is None:
            self.add("literal", node.start, node.end, node.type)
        elif node.kind == "value" and node.error is None and node.children \
                and (node.children[0].start, node.children[-1].end) != (node.start, node.end) \
                and self.line.text[node.start:node.start + 1] in ('"', "\u201c"):
            self.add("text", node.start, node.end, node.type)
        inner = [child for child in node.children]
        for child in inner:
            if node.kind == "target":
                self.mark_written(child)
            gap = self.line.text[begin:child.start].strip().lower()
            only = len(inner) == 1 and child.end == node.end and gap in ARTICLES
            self.walk(child, begin if only else begin if len(inner) == 1 and child.start == node.start else None)

    @staticmethod
    def mark_written(node):
        while node.kind == "value" and node.children:
            node = node.children[-1]
        node.written = True

    def verb(self, node, declared):
        end = getattr(node, "verb_end", node.sentence.toks[0].end)
        self.add("verb", node.start, end, None, declared, usage=node.declaration[1].usage())
        self.roles(node)
        returns = getattr(node, "returns", None)
        if returns is not None and node.error is None:
            toks = [tok for tok in node.sentence.toks if tok.kind != "END" and tok.end <= node.end]
            if len(toks) > 1 and toks[-1].is_word("result") and toks[-2].is_word("the"):
                self.add("result", toks[-2].col, toks[-1].end, returns, declared,
                         refers_to=written(self.line, node.start, end))

    def roles(self, node):
        for role in node.roles:
            if role.link is not None:
                self.add("role link", role.link.col, role.link.end, None,
                         declared_role(self.compiler, role.callee, role.param),
                         role=role.param.name)

    def leftovers(self, lookups):
        """The words no reader explained: the names the sentence declares, the names it looked up on
        the way, and its own grammar words."""
        for what, name, of, line, col, width, more in self.compiler.defined:
            if line is self.line and col is not None and what != "reaction":
                declared = declared_here(self.compiler, what, name, of, line, col, width, more)
                self.add("declares", col, col + width, more["type"], declared)
        def taken(start, end):
            return any(entry["start"] < end and start < entry["end"] for entry in self.found)

        for (start, end), found in sorted(lookups.items(), key=lambda item: item[0][0] - item[0][1]):
            if not taken(start, end):
                declared = declaration(self.compiler, found)
                self.add(found[0], start, end, declared and declared["type"], declared)
        for tok in self.line.tokens:
            if tok.kind == "WORD" and not taken(tok.col, tok.end):
                known = tok.low not in KEYWORDS and self.compiler.defined_word(tok.low)
                self.add("not explained" if known else "grammar", tok.col, tok.end)

    def in_order(self):
        return sorted(self.found, key=lambda entry: (entry["start"], -entry["end"]))


def declared_here(compiler, what, name, of, line, col, width, more):
    from ._observer import _described
    roles = [(role["link"], role["name"], role["type"]) for role in more["roles"]] if "roles" in more else None
    return _described(what, name, line, col, width, of=of, type_=more["type"], roles=roles)


def _role_rows(compiler, line, nodes):
    rows = []
    for top in nodes:
        for node in top.nodes():
            for role in node.roles:
                if role.start is None:
                    continue
                rows.append({"role": role.param.name, "of": getattr(role.callee, "verb", None) or role.callee.name,
                             "link": None if role.link is None else written(line, role.link.col, role.link.end),
                             "value": written(line, role.start, role.end), "expected": role.want,
                             "expected_unit": unit_of(role.want), "supplied": role.type,
                             "supplied_unit": unit_of(role.type), "start": role.start, "end": role.end,
                             "declaration": declared_role(compiler, role.callee, role.param)})
    return rows


def _refusal(compiler, line, attempt, error):
    own = error.line is line or error.line is None
    col = error.col if own and error.col is not None else None
    found = {"message": error.message, "hint": error.hint, "code": error.key, "rule": error.rule,
             "at": None if col is None else written(line, col, col + max(1, error.width)),
             "read_so_far": own_words(line.text[line.indent:col].rstrip(), line.unit) if col is not None else "",
             "expected": None, "supplied": None, "blocked": [], "candidates": []}
    if attempt is not None:
        if attempt.misfit is not None:
            found["expected"] = unit_of(attempt.misfit["expected"])
            found["supplied"] = unit_of(attempt.misfit["supplied"])
        found["blocked"] = [{**(written(line, tok.col, tok.end) or {"text": tok.text}),
                             "why": f'"{tok.text}" has a meaning already: {reserved_meaning(tok.low)}'
                             if tok.kind == "WORD" else f'"{tok.text}" is not a word'} for tok in attempt.blocked]
        found["candidates"] = [declared_binding(compiler, binding) for binding in attempt.candidates]
        if attempt.usage is not None:
            found["usage"] = attempt.usage
    return found


def _alternatives(compiler, line, reading):
    """The other readings the compiler really tried, the one that got furthest first."""
    seen = {(None, reading.error.message)} if reading.error is not None else set()
    seen |= {(attempt.usage, attempt.error.message) for attempt in reading.attempts if attempt.error is reading.error}
    tried = []
    for attempt in reading.attempts:
        if attempt.error is reading.error or (attempt.usage, attempt.error.message) in seen:
            continue
        if attempt.usage is None and reading.error is None:
            continue
        seen.add((attempt.usage, attempt.error.message))
        tried.append(attempt)
    tried.sort(key=lambda attempt: (-(attempt.error.col or 0), attempt.error.key in VAGUE, attempt.usage is None))
    shown = []
    for attempt in tried[:MOST_ALTERNATIVES]:
        refusal = _refusal(compiler, line, attempt, attempt.error)
        shown.append({"hypothetical": True,
                      "reading": attempt.usage or f"as a {attempt.outer.kind}",
                      "words": written(line, attempt.outer.start, max(attempt.outer.end, attempt.outer.start + 1)),
                      "reason": refusal["message"], "at": refusal["at"], "expected": refusal["expected"],
                      "supplied": refusal["supplied"], "code": refusal["code"]})
    return {"shown": shown, "limit": MOST_ALTERNATIVES,
            "not_shown": len(tried) - len(shown) + reading.more_attempts}


def _strip(entries):
    return [{key: value for key, value in entry.items() if key not in ("start", "end")} for entry in entries]


def lines_of(line):
    """The lines of the text, as written, that a sentence stands on."""
    if line.source_map is None:
        return set(range(int(line.number), max(int(line.number), line.end_number or 0) + 1))
    if isinstance(line.source_map, LanguageSourceMap):
        origins = (line.original_at(tok.col) for tok in line.tokens if tok.kind != "END")
        return {origin.line for origin in origins if origin is not None}
    places = (place(line, tok.col, max(1, tok.end - tok.col)) for tok in line.tokens if tok.kind != "END")
    return {at[0] for at in places if at is not None}


def last_line(line):
    return max([*lines_of(line), 0, *(last_line(child) for child in line.children)])


def read_line(compiler, reading):
    """One Reading as data, without its position in a file."""
    line = reading.line
    phrases = Phrases(compiler, line)
    attempt = next((a for a in reading.attempts if a.error is reading.error), None)
    nodes = reading.nodes
    if reading.error is not None and attempt is not None and attempt.outer.kind != "sentence" \
            and not any(attempt.outer in list(node.nodes()) for node in nodes):
        nodes = [*nodes, attempt.outer]
    for node in nodes:
        phrases.walk(node)
    if reading.error is None:
        phrases.leftovers(reading.lookups)
    roles = _role_rows(compiler, line, nodes)
    for role in roles:
        if not any(entry["end"] == role["end"] and entry["start"] >= role["start"] and entry["type"] == role["supplied"]
                   for entry in phrases.found):
            phrases.add("value", role["start"], role["end"], role["supplied"])
    found = phrases.in_order()
    if reading.error is not None and reading.error.col is not None:
        found = [entry for entry in found if entry["start"] < reading.error.col + max(1, reading.error.width)]
    for role in roles:
        ends = [entry for entry in found if entry["end"] == role["end"] and entry["start"] >= role["start"]
                and entry["type"] == role["supplied"]]
        if ends:
            ends[0]["role"] = role["role"]
    return {"status": "read" if reading.error is None else "refused", "phrases": _strip(found),
            "roles": _strip(roles),
            "refusal": None if reading.error is None else _refusal(compiler, line, attempt, reading.error),
            "alternatives": _alternatives(compiler, line, reading)}


def _blocks(reading, observer):
    found = []
    parent = reading.parent
    while parent is not None:
        lines = lines_of(parent)
        found.append({"line": min(lines) if lines else None,
                      "sentence": parent.raw.strip() if parent.raw is not None else sentence_on(parent)})
        above = observer.readings.get(id(parent))
        parent = above.parent if above is not None else None
    return found


def _layout(source, line, problems):
    """A mistake of indentation about this line, with the sentence whose block it concerns."""
    rows = source.splitlines()
    for problem in problems:
        if problem.code not in ("empty_block", "stray_indent", "indent", "colon") or problem.file is not None:
            continue
        above = [n for n in range(1, problem.line) if rows[n - 1].strip() and not rows[n - 1].lstrip().startswith("#")]
        after = [n for n in range(problem.line + 1, len(rows) + 1)
                 if rows[n - 1].strip() and not rows[n - 1].lstrip().startswith("#")]
        opener = problem.line if problem.code in ("empty_block", "colon") else above[-1] if above else None
        about = {problem.line, *(after[:1] if problem.code in ("empty_block", "colon") else ())}
        if line not in about or opener is None:
            continue
        indent = len(rows[opener - 1]) - len(rows[opener - 1].lstrip(" "))
        return {"message": problem.message, "hint": problem.hint, "code": problem.code,
                "parent": {"line": opener, "sentence": rows[opener - 1].strip()},
                "expected_column": indent + 3 if problem.code in ("empty_block", "colon") else indent + 1}
    return None


def _stands(rows, entry):
    """Whether a phrase's words are written where it says, not only in a sentence read in their place."""
    row = rows[entry["line"] - 1] if 0 < entry["line"] <= len(rows) else ""
    start = entry["column"] - 1
    return row[start:start + entry["width"]].lower() == entry["text"].lower()


def read_at(source, line, column=None, folder=None, name=None, read=None, until=None):
    """How the sentence at a line (from 1) was read. Compiles; never runs anything."""
    rows = source.splitlines()
    text = rows[line - 1] if 0 < line <= len(rows) else ""
    result = {"format": FORMAT, "version": VERSION, "file": name, "revision": revision(source),
              "position": {"line": line, "column": column}, "sentence": text.strip(), "status": "not read",
              "reason": None, "phrases": [], "roles": [], "refusal": None, "layout": None, "blocks": [],
              "alternatives": {"shown": [], "limit": MOST_ALTERNATIVES, "not_shown": 0}, "at_cursor": None}
    if not text.strip() or text.lstrip().startswith("#"):
        result["reason"] = "There is no sentence on this line."
        return result
    main = []

    def near(row):
        return not main or line in lines_of(row) or row.source_map is not None

    observer = Observer(wanted=near)
    main.append(True)

    def stop(lines, i, after):
        if lines[i].source_map is not None:
            return False
        end = after if after is not None else i + 1
        return max(last_line(row) for row in lines[i:end]) >= line

    compiler, stopped = observe(source, folder, name, read, observer, stop, until)
    problems = compiler.lint.problems if compiler.lint is not None else []
    result["layout"] = _layout(source, line, problems)
    mine = [reading for reading in observer.order
            if reading.line.unit is compiler.main and not reading.line.library and line in lines_of(reading.line)
            and (reading.entered or reading.nodes)]
    if not mine:
        mine = [reading for reading in observer.order
                if reading.line.unit is compiler.main and not reading.line.library and int(reading.line.number) == line
                and not lines_of(reading.line) and (reading.entered or reading.nodes)]
        for reading in mine:
            reading.line.source_map, reading.line.raw = None, text
            reading.line.rewritten, reading.line.segments = True, []
    if not mine:
        own = next((p for p in problems if p.kind == "error" and p.file is None and p.line == line), None)
        later = [problem for problem, _ in compiler.lint.left_out] if compiler.lint is not None else []
        around = next((first for first in [*problems, *later] for lines in [compiler.lint.unchecked.get(id(first))]
                       if lines is not None and lines[0] <= line <= lines[1]), None)
        if own is not None:
            result.update(status="refused", refusal={
                "message": own.message, "hint": own.hint, "code": own.code, "rule": own.rule,
                "at": None if own.col is None else {"text": text[own.col:own.col + own.width], "line": line,
                                                    "column": own.col + 1, "width": own.width},
                "read_so_far": text[:own.col].strip() if own.col is not None else "", "expected": None,
                "supplied": None, "blocked": [], "candidates": []})
        elif around is not None:
            result["reason"] = f"The sentence on line {around.line} was refused, so its block was not read: {around.message}"
        elif not isinstance(stopped, str) and stopped is not None:
            result["reason"] = (f"{REFUSED_WHOLE}: {stopped.message}" if not observer.order else
                                f"The reading stopped before this line: {stopped.message}")
        else:
            result["reason"] = "No sentence reader reported on this line."
        return result
    parts = [read_line(compiler, reading) for reading in mine]
    refused = next((part for part in parts if part["status"] == "refused"), None)
    result.update(refused or parts[0])
    if len(parts) > 1:
        kept = []
        for part in parts:
            kept += [entry for entry in part["phrases"] if entry["line"] == line
                     and not any(old["column"] == entry["column"] and old["width"] == entry["width"] for old in kept)]
        result["phrases"] = sorted(kept, key=lambda entry: entry["column"])
        result["roles"] = [role for part in parts for role in part["roles"]]
    result["phrases"] = [entry for entry in result["phrases"] if _stands(rows, entry)]
    result["blocks"] = _blocks(mine[0], observer)
    if result["refusal"] is not None and compiler.lint is not None:
        result["refusal"]["may_come_from"] = [
            {"line": cause.line, "message": cause.message, "certainty": "likely" if sure else "tentative"}
            for problem, causes in compiler.lint.left_out if problem.line == line and problem.file is None
            for cause, how, sure, _ in causes if how != "same line"]
    if column is not None:
        inside = [(entry["width"], index) for index, entry in enumerate(result["phrases"])
                  if entry["line"] == line and entry["column"] <= column < entry["column"] + entry["width"]]
        result["at_cursor"] = min(inside)[1] if inside else None
    return result


SAYS = {"verb": "calls", "literal": "is a value", "value": "is a value", "kind of problem": "names a kind of problem", "name": "is", "pronoun": "refers to", "property": "is",
        "worked-out value": "is worked out by", "result": "refers to this call", "kind": "names the kind",
        "adjective": "asks whether it is", "type": "names a type", "declares": "is declared here"}


def _where(declared):
    if declared is None:
        return ""
    if declared["library"]:
        return f"the {declared['library']} library"
    place_ = f"line {declared['line']}" if declared["line"] else "a line that was rewritten"
    return f"{declared['file']}, {place_}" if declared["file"] else place_


def describe(result):
    lines = [result["sentence"] or f"Line {result['position']['line']}"]
    shown = [entry for entry in result["phrases"] if entry["as"] not in ("grammar", "text")]
    width = max((len(entry["text"]) for entry in shown), default=0)
    for entry in shown:
        declared = entry["declaration"]
        if entry["as"] == "verb":
            said = f"calls “{declared['sentence'].rstrip(':') if declared['sentence'] else entry['usage']}”"
        elif entry["as"] == "role link":
            said = f"links the {entry['role']}"
        elif entry["as"] == "not explained":
            said = "was read, but no reader said how"
        elif entry.get("role"):
            said = f"supplies {entry['role']}"
        elif entry.get("writes"):
            said = "receives the answer" if any(e["as"] == "result" for e in shown) else "is changed"
        else:
            said = SAYS[entry["as"]]
            if declared is not None and entry["as"] in ("name", "pronoun", "property", "worked-out value", "adjective"):
                of = f" of {declared['of']}" if declared["of"] else ""
                said += f" the {declared['what']} “{declared['name']}”{of}"
        parts = [said, entry["unit"] or "", _where(declared) if entry["as"] not in ("declares",) else ""]
        lines.append(f"{entry['text']:<{width}}  " + " · ".join(part for part in parts if part))
    refusal = result["refusal"]
    if refusal is not None:
        lines.append(f"Read so far: {refusal['read_so_far'] or 'nothing'}")
        at = f" at “{refusal['at']['text']}”" if refusal["at"] else ""
        lines.append(f"Stopped{at}: {refusal['message']}")
        if refusal["expected"]:
            lines.append(f"  expected {refusal['expected']}, supplied {refusal['supplied']}")
        lines += [f"  {item['why']}" for item in refusal["blocked"]]
        lines += [f"  could mean the {item['name']} ({_where(item)})" for item in refusal["candidates"]]
        lines += [f"  {'This comes' if item['certainty'] == 'likely' else 'This may come'} from line {item['line']}: "
                  f"{item['message']}" for item in refusal.get("may_come_from", ())]
    others = result["alternatives"]
    for item in others["shown"]:
        lines.append(f"Also tried {item['reading']}: {item['reason']}")
    if others["not_shown"]:
        lines.append(f"{others['not_shown']} more were tried; {others['limit']} is the most shown.")
    if result["layout"] is not None:
        parent = result["layout"]["parent"]
        lines.append(f"Layout: {result['layout']['message']} Its block belongs to line {parent['line']}: {parent['sentence']}")
    if result["blocks"]:
        lines.append(f"Inside line {result['blocks'][0]['line']}: {result['blocks'][0]['sentence']}")
    if result["reason"]:
        lines.append(result["reason"])
    return "\n".join(lines)


def cli(path, where, as_json, answer=read_at, say=describe):
    found = source_at(path, where)
    if isinstance(found, int):
        return found
    source, (line, column) = found
    result = answer(source, line, column, Path(path).parent, str(path))
    print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else say(result))
    return 0
