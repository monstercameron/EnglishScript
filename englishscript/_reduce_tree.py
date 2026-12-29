from __future__ import annotations

import re

_QUOTED = re.compile(r'"(?:[^"]|"")*"')
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.]*\w)")
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_DEFINES = (
    re.compile(r"(?:An?|The|One) ((?:\w[\w-]* ){0,3}?\w[\w-]*) (?:has|is|are|can|works|behaves|holds)\b", re.I),
    re.compile(r"There (?:is|are) (?:an? |two |three )?(?:new )?[\w -]+? called ([^,.]+?)(?: whose| with|,|\.|$)", re.I),
    re.compile(r"Let (?:the )?([\w' -]+?) (?:\(|be\b)", re.I),
    re.compile(r"Imagine (?:an? )?([\w -]+?) (?:\(|be\b|is\b|as\b)", re.I),
    re.compile(r"To ([\w-]+)", re.I),
    re.compile(r"(?:Policy for |Workflow for )(?:whether |the )?([\w -]+?) (?:of|for|whether)\b", re.I),
    re.compile(r"The ([\w -]+?) of (?:an?|the)\b", re.I),
    re.compile(r"Whether ([\w -]+?)[:,(]", re.I),
)
_FIELD = re.compile(r"\b(?:an?|optional|private|permanent|unique) ((?:(?!(?:an?|has|by|to|from|with|for|of|in) )[\w-]+ ){1,3})\(", re.I)
_PLAIN = frozenset("a an the of is are be to and or not with from by as in on at it its for has have was were set let say add "
                   "if when whenever otherwise try do each every there called whose this that number text list new one no "
                   "nothing answer whether result reply problem example use changes becomes more less than".split())


class Node:
    __slots__ = ("id", "file", "text", "indent", "children")

    def __init__(self, id_, file, text, indent, children=()):
        self.id, self.file, self.text, self.indent = id_, file, text, indent
        self.children = list(children)

    def copy(self, children=None, text=None, indent=None):
        return Node(self.id, self.file, self.text if text is None else text,
                    self.indent if indent is None else indent, self.children if children is None else children)

    def every(self):
        yield self
        for child in self.children:
            yield from child.every()


def words(text):
    return {word.casefold().removesuffix("s") for word in _WORD.findall(text.replace("'s", " "))} - _PLAIN


def parse(file, source, first):
    root = Node(None, file, "", -1)
    stack = [root]
    for offset, raw in enumerate(source.splitlines()):
        blank = not raw.strip() or raw.lstrip().startswith("#")
        indent = len(raw) - len(raw.lstrip())
        node = Node(first + offset, file, raw.strip(), indent)
        if blank:
            node.text = raw.strip()
            stack[-1].children.append(node)
            continue
        while stack[-1].indent >= indent:
            stack.pop()
        stack[-1].children.append(node)
        stack.append(node)
    return root.children


class Program:
    def __init__(self, files, others=None):
        self.files = files
        self.others = dict(others or {})

    @classmethod
    def read(cls, sources, others=None):
        files, origins, first = {}, {}, 1
        for file, source in sources.items():
            files[file] = parse(file, source, first)
            for number, text in enumerate(source.splitlines(), 1):
                origins[first] = (file, number, text)
                first += 1
        return cls(files, others), origins

    def every(self):
        for nodes in self.files.values():
            for node in nodes:
                yield from node.every()

    def lines(self, file):
        return [node for top in self.files[file] for node in top.every()]

    def render(self):
        return {file: "".join(" " * node.indent * bool(node.text) + node.text + "\n" for node in self.lines(file))
                for file in self.files}

    def at(self, position):
        if position is None or position["file"] not in self.files:
            return None
        lines = self.lines(position["file"])
        return lines[position["line"] - 1].id if 0 < position["line"] <= len(lines) else None

    def rebuilt(self, change, others=None):
        def visit(nodes):
            result = []
            for node in nodes:
                result.extend(change(node, visit))
            return result
        return Program({file: visit(nodes) for file, nodes in self.files.items()},
                       self.others if others is None else others)

    def without(self, ids):
        return self.rebuilt(lambda node, visit: [] if node.id in ids else [node.copy(visit(node.children))])

    def unwrapped(self, id_):
        def change(node, visit):
            if node.id != id_:
                return [node.copy(visit(node.children))]
            return [_shifted(child, node.indent - child.indent) for child in node.children]
        return self.rebuilt(change)

    def rewritten(self, rewrite):
        return self.rebuilt(lambda node, visit: [node.copy(visit(node.children), rewrite(node))])

    def without_files(self, names):
        return Program({file: nodes for file, nodes in self.files.items() if file not in names},
                       {file: data for file, data in self.others.items() if file not in names})

    def parents(self):
        found = {}

        def visit(nodes, above):
            for node in nodes:
                found[node.id] = above
                visit(node.children, (*above, node.id))
        for nodes in self.files.values():
            visit(nodes, ())
        return found

    def size(self):
        return sum(1 for node in self.every() if node.text and not node.text.startswith("#"))


def _shifted(node, by):
    return node.copy([_shifted(child, by) for child in node.children], indent=max(0, node.indent + by))


def defined(node):
    names = set()
    bare = _QUOTED.sub('""', node.text)
    for pattern in _DEFINES:
        match = pattern.match(bare)
        if match:
            names |= words(match[1])
    for match in _FIELD.finditer(bare):
        names |= words(match[1])
    return names


def fields(program):
    found = set()
    for node in program.every():
        bare = _QUOTED.sub('""', node.text)
        for match in _FIELD.finditer(bare):
            found |= words(match[1])
        match = _DEFINES[2].match(bare)
        if match:
            found |= words(match[1])
    return found


def needed(program, wanted):
    tops = [top for nodes in program.files.values() for top in nodes]
    names = {id(top): set().union(*(defined(node) for node in top.every())) for top in tops}
    said = {id(top): set().union(*(words(node.text) for node in top.every())) for top in tops}
    keep = {id(top) for top in tops
            if any(node.id in wanted for node in top.every()) or re.match(r"(?:Use|EnglishScript)\b", top.text)}
    seen = set()
    while True:
        asked = set().union(*(said[key] for key in keep)) - seen if keep else set()
        if not asked:
            break
        seen |= asked
        keep |= {id(top) for top in tops if names[id(top)] & asked}
    return {node.id for top in tops if id(top) not in keep for node in top.every()}


def related(program, anchor, anchor_text):
    known = fields(program)
    parents = program.parents()
    nodes = {node.id: node for node in program.every()}
    tops = {id_: nodes[(*above, id_)[0]] for id_, above in parents.items()}
    skipped = re.compile(r"(?:Say|For example|Expect|#|Example)\b", re.I)
    asked = words(anchor_text)
    chosen = asked & known or asked & set().union(set(), *(defined(node) for node in nodes.values()))
    kept = set()
    while True:
        found = {id_ for id_, node in nodes.items() if words(_QUOTED.sub('""', node.text)) & chosen
                 and not skipped.match(node.text)
                 and (tops[id_] is tops.get(anchor) or not re.match("Example\\b", tops[id_].text, re.I))}
        if found == kept:
            return kept
        kept = found
        for id_ in found:
            for each in (id_, *parents[id_]):
                chosen |= words(_QUOTED.sub('""', nodes[each].text)) & known
            verb = re.match(r"To ([\w-]+)", tops[id_].text, re.I)
            if verb:
                chosen |= words(verb[1])


def literals(program, fixed):
    found = {}
    for node in program.every():
        if node.id in fixed or re.match(r"(?:EnglishScript|Use)\b", node.text) or node.text.startswith("#"):
            continue
        for match in _QUOTED.finditer(node.text):
            if len(match[0]) > 3 and "{" not in match[0]:
                found.setdefault(match[0], len(match[0]))
        for match in _NUMBER.finditer(_QUOTED.sub(lambda text: "\0" * len(text[0]), node.text)):
            if match[0] not in ("0", "1"):
                found.setdefault(match[0], 0)
    return sorted(found, key=lambda text: (-found[text], text))


def with_literal(program, old, new, fixed):
    pattern = re.compile(re.escape(old)) if old.startswith('"') else re.compile(rf"(?<![\w.,]){re.escape(old)}(?![\w,]|\.\d)")

    def rewrite(node):
        if node.id in fixed:
            return node.text
        if old.startswith('"'):
            return pattern.sub(lambda match: new, node.text)
        pieces, last = [], 0
        for match in _QUOTED.finditer(node.text):
            pieces += [pattern.sub(new, node.text[last:match.start()]), match[0]]
            last = match.end()
        return "".join([*pieces, pattern.sub(new, node.text[last:])])
    return program.rewritten(rewrite)
