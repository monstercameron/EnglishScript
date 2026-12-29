"""What the compiler's own readers did with each sentence, recorded while they read it.

Only an ObservedCompiler records. The ordinary Compiler runs none of this."""
import re

from ._diagnosis import OutOfTime
from ._languages.base import LanguageSourceMap
from .compiler import Compiler, Sentence, base, is_opt
from .lexer import EnglishError, own_words, sentence_on
from .linter import _lint, chapter_file
from .runtime import no_digit_limit

MOST_ATTEMPTS = 60
CALLS = ("verb", "worked-out value")


class Enough(BaseException):
    pass


class Node:
    """A run of words one reader took, with what it read inside it."""

    def __init__(self, kind, sentence, start):
        self.kind, self.sentence, self.start = kind, sentence, start
        self.line = sentence.line
        self.end = start
        self.children = []
        self.shelf = []
        self.roles = []
        self.type = self.declaration = self.error = None
        self.name = None
        self.literal = self.written = False

    def nodes(self):
        yield self
        for child in self.children:
            yield from child.nodes()


class Role:
    def __init__(self, callee, param, link):
        self.callee, self.param, self.link = callee, param, link
        self.start = self.end = self.type = None


class Attempt:
    """A reading that a reader began and gave up, and why."""

    def __init__(self, node, error, usage=None, misfit=None, blocked=(), candidates=()):
        self.node, self.error, self.usage, self.misfit = node, error, usage, misfit
        self.outer = node
        self.calls = [node] if node.kind in CALLS else []
        self.blocked, self.candidates = blocked, candidates


class Reading:
    def __init__(self, line, parent, depth):
        self.line, self.parent, self.depth = line, parent, depth
        self.nodes = []
        self.attempts = []
        self.more_attempts = 0
        self.error = None
        self.lookups = {}
        self.entered = False


class WatchedSentence(Sentence):
    def __new__(cls, *args, **more):
        return Sentence(*args, **more)

    @property
    def i(self):
        return self.__dict__["i"]

    @i.setter
    def i(self, to):
        before = self.__dict__["i"]
        self.__dict__["i"] = to
        if to < before:
            self.observer.rewound(self, self.toks[to].col)
        elif to > before + 1:
            self.observer.jumped(self, self.toks[before].col, self.toks[to - 1].end)


class Observer:
    def __init__(self, wanted=None, snapshot=None):
        self.wanted, self.snapshot = wanted, snapshot
        self.readings = {}
        self.order = []
        self.open = []
        self.sentences = []
        self.misfit = self.describing = None
        self.origins = {}
        self.kept = []
        self.facts, self.arms, self.done = {}, {}, None

    def reading(self, line):
        found = self.readings.get(id(line))
        if found is None:
            found = Reading(line, self.sentences[-1] if self.sentences and self.sentences[-1] is not line else None,
                            len(self.sentences))
            self.readings[id(line)] = found
            self.order.append(found)
        return found

    def wants(self, line):
        return self.wanted is None or self.wanted(line)

    def watch(self, sentence):
        if type(sentence) is Sentence:
            sentence.observer = self
            sentence.__class__ = WatchedSentence

    def rewound(self, sentence, col):
        if not self.open:
            return
        top = self.open[-1]
        dropped = [node for node in top.children if node.sentence is sentence and node.start >= col]
        if dropped:
            top.shelf.append(dropped)
            top.children = [node for node in top.children if node not in dropped]
        top.roles = [role for role in top.roles if role.start is None or role.start < col]

    def jumped(self, sentence, start, end):
        if not self.open or not self.open[-1].shelf:
            return
        top = self.open[-1]
        for batch in top.shelf:
            if batch[0].sentence is sentence and batch[0].start >= start and batch[-1].end == end:
                top.children += [node for node in batch if node.error is None]
                top.shelf.clear()
                return

    def attempt(self, found):
        reading = self.reading(found.node.line)
        for other in reading.attempts:
            if other.error is found.error:
                other.outer = found.node
                if found.node.kind in CALLS:
                    other.calls.append(found.node)
                return
        if len(reading.attempts) < MOST_ATTEMPTS:
            reading.attempts.append(found)
        else:
            reading.more_attempts += 1


class ObservedCompiler(Compiler):
    def __init__(self, folder=None, name=None, read=None, observer=None, until=None):
        super().__init__(folder, name, read)
        self.observer = observer or Observer()
        self.until = until

    def reads(self, kind, s, work, start=None, **more):
        observer = self.observer
        if not observer.open or not observer.wants(s.line):
            return work()
        observer.watch(s)
        node = Node(kind, s, s.peek().col if start is None else start)
        for key, value in more.items():
            setattr(node, key, value)
        observer.open.append(node)
        try:
            value = work()
        except EnglishError as error:
            observer.open.pop()
            node.error = error
            node.end = max([node.start, *(child.end for child in node.children)])
            observer.open[-1].children.append(node)
            observer.attempt(Attempt(node, error, misfit=self.misfit_of(error)))
            raise
        except BaseException:
            observer.open.pop()
            raise
        observer.open.pop()
        node.end = s.prev_end(node.start)
        node.children = [child for child in node.children if child.error is None and child.end <= node.end]
        type_ = getattr(value, "type", None)
        if isinstance(type_, str):
            node.type = "condition" if type_ == "truth" else self.type_text(type_)
        node.literal = bool(getattr(value, "literal", False)) and not node.children
        observer.open[-1].children.append(node)
        return value

    def misfit_of(self, error):
        found = self.observer.misfit
        if found is None or error.key != "fit":
            return None
        have, want = found
        if self.describe(have) not in error.message and self.describe(want) not in error.message:
            return None
        return {"expected": self.type_text(want), "supplied": self.type_text(have)}

    # Sentences

    def sentence(self, lines, i):
        observer = self.observer
        if self.until is not None:
            from time import monotonic
            if monotonic() > self.until:
                raise OutOfTime
        line = lines[i]
        reading = observer.reading(line)
        reading.nodes, reading.error, reading.entered = [], None, True
        reading.attempts, reading.more_attempts, reading.lookups = [], 0, {}
        if observer.snapshot is not None:
            self.trace_facts(line)
            observer.snapshot(self, line, reading)
            observer.arms[id(line)] = lines[i + 1:]
        facts = observer.facts
        root = Node("sentence", Sentence(line), line.indent)
        observer.open.append(root)
        observer.sentences.append(line)
        scope = self.scope
        after = i + 1
        try:
            after, step = super().sentence(lines, i)
            return after, step
        except EnglishError as error:
            reading.error = error
            if not any(attempt.error is error for attempt in reading.attempts):
                reading.attempts.append(Attempt(root, error, misfit=self.misfit_of(error)))
            raise
        finally:
            observer.sentences.pop()
            observer.open.pop()
            observer.done, observer.facts = line, facts
            self.credit(scope, line)
            for beside in lines[i + 1:after]:
                observer.reading(beside)
            for node in root.children:
                found = observer.reading(node.line)
                if node.line is line or not any(node is other for other in found.nodes):
                    found.nodes.append(node)

    def trace_facts(self, line):
        """Remember the sentence after which, or inside which, each fact of `present` began to hold."""
        observer = self.observer
        inside = observer.sentences[-1] if observer.sentences else None
        beside = observer.done
        if inside is not None and beside is not None and not any(
                beside in arm.children and line in arm.children for arm in (inside, *observer.arms.get(id(inside), ()))):
            beside = None
        cause = beside if beside is not None else inside
        if beside is None and inside is not None:
            cause = next((arm for arm in observer.arms.get(id(inside), ())
                          if line in arm.children and any(tok.is_word("if") for tok in arm.tokens)), inside)
        observer.facts = {key: observer.facts.get(key, cause) for key in self.present}

    def check_promises(self, steps, linting=False, check_rules=False):
        """Nothing is proved: a proof says nothing about how a sentence was read."""
        return []

    def block(self, lines, scope=None):
        if scope is not None and scope is not self.globals and self.observer.sentences:
            self.credit(scope, self.observer.sentences[-1])
        return super().block(lines, scope)

    def credit(self, scope, line):
        for binding in scope.names.values():
            if id(binding) not in self.observer.origins:
                self.observer.origins[id(binding)] = line
                self.observer.kept.append(binding)

    # Readers

    def expr(self, s):
        return self.reads("value", s, lambda: super(ObservedCompiler, self).expr(s))

    def primary(self, s, dangling_ok=False, keep=False):
        return self.reads("value", s, lambda: super(ObservedCompiler, self).primary(s, dangling_ok, keep))

    def condition(self, s):
        return self.reads("condition", s, lambda: super(ObservedCompiler, self).condition(s))

    def cond_atom(self, s):
        def work():
            found = super(ObservedCompiler, self).cond_atom(s)
            self.adjectives_in(s, getattr(getattr(found, "subject", None), "type", None), start)
            return found
        start = s.peek().col
        return self.reads("condition", s, work)

    def collection(self, s, plural, value_start=None):
        def work():
            found = super(ObservedCompiler, self).collection(s, plural, value_start)
            if self.observer.open and found.kind in self.kinds:
                self.observer.open[-1].declaration = ("kind", self.kinds[found.kind])
                self.adjectives_in(s, found.kind, start)
            return found
        start = s.peek().col
        return self.reads("group", s, work)

    def tail(self, s, left):
        start = s.peek().col
        found = super().tail(s, left)
        self.adjectives_in(s, left.type, start)
        return found

    def found_words(self, s, offset, found, declaration):
        """Remember that a lookup matched these words. It explains them only if the sentence is then read."""
        observer = self.observer
        if found and observer.open and observer.wants(s.line):
            first, last = s.peek(offset), s.peek(offset + found[1] - 1)
            observer.reading(s.line).lookups[first.col, last.end] = declaration

    def described_by(self, kind, work):
        before, self.observer.describing = self.observer.describing, kind
        try:
            return work()
        finally:
            self.observer.describing = before

    def whose_parts(self, s, K, at, columns=None):
        return self.described_by(K, lambda: super(ObservedCompiler, self).whose_parts(s, K, at, columns))

    def read_record_whose(self, s, K, require_all=True):
        return self.described_by(K, lambda: super(ObservedCompiler, self).read_record_whose(s, K, require_all))

    def match_words(self, s, names, offset=0):
        found = super().match_words(s, names, offset)
        kind = self.observer.describing
        if found and kind is not None and found[0] in kind.fields and s.i + offset > 0 \
                and s.toks[s.i + offset - 1].text.lower() in ("whose", "and", ","):
            self.found_words(s, offset, found, ("property", found[0], kind.name))
        return found

    def match_member(self, s, kind, offset=0):
        found = super().match_member(s, kind, offset)
        if found:
            self.found_words(s, offset, found, ("property", found[0], base(kind)))
        return found

    def match_noun(self, s, offset=0, singular_only=False, plural_only=False):
        found = super().match_noun(s, offset, singular_only=singular_only, plural_only=plural_only)
        if found:
            self.found_words(s, offset, found, ("kind", self.kinds[found[2]]))
        return found

    def adjectives_in(self, s, kind, start):
        observer = self.observer
        kind = base(kind) if isinstance(kind, str) else None
        if kind not in self.kinds or not observer.open or not observer.wants(s.line):
            return
        top = observer.open[-1]
        taken = [(node.start, node.end) for node in top.children if node.kind != "condition"]
        for tok in s.toks:
            if tok.kind != "WORD" or tok.col < start or tok.end > s.prev_end(start):
                continue
            adjective = self.kinds[kind].adjectives.get(tok.low)
            if adjective is None or any(a <= tok.col < b for a, b in taken):
                continue
            node = Node("adjective", s, tok.col)
            node.end, node.declaration, node.name = tok.end, ("adjective", adjective, kind), tok.low
            if not any(other.start == node.start and other.kind == "adjective"
                       for child in top.children for other in child.nodes()):
                top.children.append(node)

    def variable(self, s, match):
        binding = self.scope.find(match[0])
        if binding is not None:
            self.origin(binding)
        return self.reads("name", s, lambda: super(ObservedCompiler, self).variable(s, match),
                          declaration=("binding", binding), name=match[0])

    def bare_name(self, s):
        def work():
            value = super(ObservedCompiler, self).bare_name(s)
            key = value.key
            if self.observer.open:
                top = self.observer.open[-1]
                same = next((node for node in top.children if node.kind == "name" and node.start == top.start), None)
                said = " ".join(tok.low for tok in s.toks[first:s.i])
                if isinstance(key, tuple) and len(key) == 2 and key[0] == "thing":
                    top.declaration = ("thing", key[1], base(value.type))
                elif same is not None:
                    top.declaration = same.declaration
                elif said in self.choice_words:
                    top.declaration = ("choice", said)
            return value
        first = s.i
        return self.reads("name", s, work)

    def pronoun(self, s, tok):
        candidates = [binding for binding in self.scope.visible().values() if binding.focus]
        for binding in candidates:
            self.origin(binding)

        def work():
            value = super(ObservedCompiler, self).pronoun(s, tok)
            if self.observer.open:
                self.observer.open[-1].declaration = ("binding", value.verb_binding)
            return value
        try:
            return self.reads("pronoun", s, work, start=tok.col)
        except EnglishError as error:
            for attempt in self.observer.reading(s.line).attempts:
                if attempt.error is error:
                    attempt.candidates = tuple(candidates)
            raise

    def member(self, s, owner, match, start=None):
        return self.reads("property", s, lambda: super(ObservedCompiler, self).member(s, owner, match, start),
                          declaration=("property", match[0], base(owner.type)), name=match[0])

    def use_workout(self, s, match, workout=None, owner=None):
        found = workout if workout is not None else self.workouts[match[0]]
        return self.reads("worked-out value", s,
                          lambda: super(ObservedCompiler, self).use_workout(s, match, workout, owner),
                          declaration=("worked-out value", found), name=match[0])

    def read_type_spec(self, s, also=None, allow_opt=False):
        def work():
            found = super(ObservedCompiler, self).read_type_spec(s, also, allow_opt)
            if self.observer.open and isinstance(found, str):
                top = self.observer.open[-1]
                top.name = self.type_text(found)
                if base(found) in self.kinds:
                    top.declaration = ("kind", self.kinds[base(found)])
            return found
        return self.reads("type", s, work)

    def target(self, s, replaced=False):
        return self.reads("target", s, lambda: super(ObservedCompiler, self).target(s, replaced), written=True)

    def call_shape(self, s, vtok, proc):
        verb_end = s.prev_end(vtok.end)
        try:
            step = self.reads("verb", s, lambda: super(ObservedCompiler, self).call_shape(s, vtok, proc),
                              start=vtok.col, declaration=("verb", proc), name=proc.verb)
        except EnglishError as error:
            for attempt in self.observer.reading(s.line).attempts:
                if attempt.error is error:
                    attempt.usage = proc.usage()
                    attempt.node.verb_end = verb_end
            raise
        if self.observer.open and self.observer.open[-1].children:
            node = self.observer.open[-1].children[-1]
            if node.kind == "verb":
                node.verb_end = verb_end
                node.returns = self.type_text(proc.return_type) if proc.return_type is not None else None
        return step

    def fills_role(self, s, callee, param, value=None):
        observer = self.observer
        if not observer.open or not observer.wants(s.line):
            return
        roles = observer.open[-1].roles
        if value is None:
            before = s.toks[s.i - 1] if s.i > 0 else None
            link = before if param.prep and before is not None and before.is_word(param.prep) else None
            roles.append(Role(callee, param, link))
            return
        role = next((role for role in reversed(roles) if role.param is param), None)
        if role is None:
            role = Role(callee, param, None)
            roles.append(role)
        role.start, role.end = value.span
        role.type = self.type_text(value.type)
        role.want = self.type_text(param.type)

    def check_new_name(self, s, toks, what):
        try:
            super().check_new_name(s, toks, what)
        except EnglishError as error:
            from .compiler import KEYWORDS
            observer = self.observer
            if observer.open and observer.wants(s.line):
                node = Node("new name", s, toks[0].col)
                node.end, node.error, node.name = toks[-1].end, error, " ".join(tok.text for tok in toks)
                blocked = tuple(tok for tok in toks if tok.kind != "WORD" or tok.low in KEYWORDS)
                observer.attempt(Attempt(node, error, blocked=blocked))
            raise

    def fits(self, have, want):
        found = super().fits(have, want)
        if not found:
            self.observer.misfit = (have, want)
        return found

    # Declarations

    def origin(self, binding):
        line = self.observer.origins.get(id(binding))
        if line is None and self.observer.sentences:
            line = self.observer.sentences[-1]
            self.observer.origins[id(binding)] = line
            self.observer.kept.append(binding)
        return line


def place(line, col, width=1):
    """(line, column, width) of the text as written, or None for words the compiler was given in other words."""
    if line.source_map is not None:
        if isinstance(line.source_map, LanguageSourceMap):
            offsets = line.source_offsets[col:col + max(1, width)]
            if not offsets or None in offsets or offsets[-1] - offsets[0] != len(offsets) - 1:
                return None
            found = line.source_map.locate_whole(offsets[0], len(offsets))
            return None if found is None else (found.line, found.column, found.width)
        found = line.original_at(col, width)
        return None if found is None or found.synthetic else (found.line, found.column, found.width)
    number, _, column, wide = line.physical_at(col, width)
    return int(number), column, wide


def edges(line, col):
    """(line, first column, last column) of the word at col as written; in a sentence of its own words, col alone."""
    if isinstance(line.source_map, LanguageSourceMap):
        found = line.original_at(col)
        return None if found is None else (found.line, found.column, found.column + max(1, found.width) - 1)
    at = place(line, col)
    return None if at is None else (at[0], at[1], at[1])


def _defined(compiler, line, name, whats=None, of=None):
    for what, written, owner, where, col, width, more in compiler.defined:
        if where is line and written.lower() == name.lower() and (whats is None or what in whats) \
                and (of is None or owner in of):
            return what, written, owner, col, width, more
    return None


def _anywhere(compiler, name, whats, unit=None, of=None):
    found = None
    for what, written, owner, line, col, width, more in compiler.defined:
        if what in whats and written.lower() == name.lower() and (of is None or owner in of) \
                and (unit is None or getattr(line, "unit", None) in (None, unit)):
            found = what, written, owner, line, col, width, more
    return found


def _words_in(line, name):
    wanted = name.lower().split()
    low = [tok.low if tok.kind == "WORD" else None for tok in line.tokens]
    for k in range(len(low)):
        if low[k:k + len(wanted)] == wanted:
            return line.tokens[k].col, line.tokens[k + len(wanted) - 1].end - line.tokens[k].col
    return None, None


def _described(what, name, line, col, width, *, of=None, type_=None, roles=None, within=None):
    library = getattr(line, "library", None) if line is not None else None
    file = chapter_file(line) if line is not None else None
    owner = f"{of}/" if of else ""
    ident = f"{f'library {library}' if library else file or 'program'}#{f'{within}/' if within else ''}{what}:{owner}{name}"
    if roles is not None:
        ident += "(" + ", ".join(" ".join(part for part in (link, role_type) if part) for link, _, role_type in roles) + ")"
    found = {"id": ident, "what": what, "name": name, "of": of, "type": type_, "file": file, "library": library,
             "line": None, "column": None, "width": None, "sentence": None}
    if line is not None and library is None:
        at = place(line, line.indent if col is None else col, width or 1)
        found["sentence"] = line.raw.strip() if line.raw is not None else sentence_on(line)
        found["name"], found["id"] = own_words(name, line.unit), own_words(ident, line.unit)
        if at is not None:
            found["line"] = at[0]
            if col is not None:
                found["column"], found["width"] = at[1] + 1, at[2]
        else:
            origin = line.original_at(None) if line.source_map is not None else None
            found["line"] = origin.line if origin is not None else None
    return found


def _signature(compiler, callee):
    return [(param.prep, param.name, compiler.type_text(param.type)) for param in callee.params]


def _callable(compiler, callee):
    verb = hasattr(callee, "verb")
    name = callee.verb if verb else callee.name
    what = "verb" if verb else "worked-out value"
    entry = _defined(compiler, callee.line, name, (what,)) if callee.line is not None else None
    col, width = (entry[3], entry[4]) if entry else _words_in(callee.line, name) if callee.line is not None else (None, None)
    gives = callee.return_type if verb else callee.type
    return _described(what, name, callee.line, col, width, roles=_signature(compiler, callee),
                      type_=None if gives is None else compiler.type_text(gives))


def declared_role(compiler, callee, param):
    owner = _callable(compiler, callee)
    col, width = param.at if param.at else _words_in(callee.line, param.name) if callee.line is not None else (None, None)
    return _described("role", param.name, callee.line, col, width, type_=compiler.type_text(param.type),
                      within=owner["id"].partition("#")[2])


def declared_binding(compiler, binding, line=None):
    line = line or compiler.origin(binding)
    entry = _defined(compiler, line, binding.name) if line is not None else None
    if entry is None and line is not None:
        inner = next((child for child in line.children if _defined(compiler, child, binding.name, ("variable",))), None)
        if inner is not None:
            line, entry = inner, _defined(compiler, inner, binding.name, ("variable",))
    what = entry[0] if entry else "variable" if binding.let or binding.fixed else "thing in view"
    col, width = (entry[3], entry[4]) if entry else _words_in(line, binding.name) if line is not None else (None, None)
    within = None
    if binding.slot not in compiler.globals.names or compiler.globals.names[binding.slot] is not binding:
        heads = [other for other in compiler.defined if other[3] is line and other[0] in ("verb", "worked-out value")]
        within = f"{heads[0][0]}:{heads[0][1]}" if heads else line.text.strip() if line is not None else None
    return _described(what, binding.name, line, col, width, type_=compiler.type_text(binding.type), within=within)


def declaration(compiler, found):
    """The declaration a reader resolved a name to, or None."""
    if found is None:
        return None
    sort = found[0]
    if sort == "binding":
        return declared_binding(compiler, found[1]) if found[1] is not None else None
    if sort in ("verb", "worked-out value"):
        return _callable(compiler, found[1])
    if sort == "kind":
        kind = found[1]
        entry = _anywhere(compiler, kind.word, ("kind", "record", "set of choices", "contract"), kind.unit)
        if entry is None:
            return _described("kind", kind.word, None, None, None)
        return _described(entry[0], kind.word, entry[3], entry[4], entry[5])
    if sort == "thing":
        entry = next((named for named in dict(compiler.names.items()).values() if named.slot == found[1]), None)
        name = entry[0] if entry is not None else found[1]
        where = _anywhere(compiler, name, ("thing",), entry.unit if entry is not None else None)
        type_ = compiler.type_text(found[2])
        if where is None:
            return _described("thing", name, None, None, None, type_=type_)
        return _described("thing", name, where[3], where[4], where[5], type_=type_)
    if sort == "choice":
        where = _anywhere(compiler, found[1], ("choice",))
        if where is None:
            return None
        return _described("choice", where[1], where[3], where[4], where[5], of=where[2], type_=where[2])
    if sort in ("property", "adjective"):
        name = found[1] if sort == "property" else found[1].name
        kinds = [found[2], *compiler.ancestors(found[2])] if found[2] in compiler.kinds else []
        words = {compiler.kinds[kind].word for kind in kinds if kind in compiler.kinds}
        whats = ("property", "worked-out property") if sort == "property" else ("adjective",)
        where = _anywhere(compiler, name, whats, of=words)
        owner = compiler.kinds[found[2]].word if found[2] in compiler.kinds else None
        if where is None:
            return _described(sort, name, None, None, None, of=owner)
        type_ = where[6].get("type") if isinstance(where[6], dict) else None
        return _described(where[0], where[1], where[3], where[4], where[5], of=where[2], type_=type_)
    return None


def observe(source, folder=None, name=None, read=None, observer=None, stop=None, until=None):
    """(the ObservedCompiler, what stopped it: None, "enough" or an EnglishError)."""
    compiler = ObservedCompiler(folder, name, read, observer, until)
    if stop is not None:
        original = compiler.sentence

        reached = False

        def sentence(lines, i):
            nonlocal reached
            outermost = not compiler.observer.sentences and compiler.unit is compiler.main
            if reached and outermost and lines[i].thing_row is None:
                raise Enough
            after = None
            try:
                after, step = original(lines, i)
                return after, step
            finally:
                reached = reached or outermost and stop(lines, i, after)
        compiler.sentence = sentence
    try:
        with no_digit_limit():
            _lint(source, folder, name, read, compiler)
    except Enough:
        return compiler, "enough"
    except EnglishError as error:
        return compiler, error
    return compiler, None


def optional(type_):
    return is_opt(type_)
