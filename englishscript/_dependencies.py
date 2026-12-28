"""What each thing in a program is worked out from, and the sentence that does it.

A place is a tuple: ("field", kind, property), ("var", slot, name), ("mark", kind, adjective),
("things", kind), ("answer", summary), ("param", summary, role), ("runs", summary), ("fails", summary),
("by", summary, place) for what one body writes, or ("imagined",) and ("opinion", whose)."""

from collections import deque

from . import _marks
from .lexer import EnglishError

STATE = ("field", "var", "mark", "things")
IMAGINED = ("imagined",)


def depends_on(*places):
    return _marks.Marks(deps=frozenset(places))


def place_of(key):
    """The place a compiler's read or change key stands for, or None for one kept inside a body."""
    if key[0] in ("field", "mark"):
        return (key[0], key[1], key[2])
    if key[0] == "things":
        return ("things", key[1])
    if key[0] == "var" and key[1] is not None:
        return ("var", key[1].slot, key[1].name)
    return None


class Records:
    def __init__(self):
        self.edges = {}
        self.roles = {}
        self.named = {}
        self.calls = {}
        self.taken = []
        self.rules = []

    def edge(self, target, source, line, read_line=None):
        if target != source:
            self.edges.setdefault(target, {}).setdefault(source, (line, read_line))

    def declare(self, summary, name, roles):
        self.named[summary] = name
        self.roles[summary] = list(roles)

    def defines(self, summary, name, sources, line):
        """A definition of one sentence, such as an adjective: its answer is what it reads."""
        self.declare(summary, name, ())
        for source in sources:
            self.edge(("answer", summary), source, line)

    def written(self, flow, frame, line, owner, sources):
        for place in frame.writes:
            targets = [place]
            if place[0] == "things":
                targets += [("field-of", place[1])]
            if owner is not None and place[0] in STATE:
                targets.append(("by", owner, place))
            for source in sources:
                if frame.confirmed and source[0] == "opinion":
                    continue
                for target in targets:
                    self.edge(target, source, line, flow.origin_of(source))

    def call(self, caller, callee, arguments, pc, line):
        if caller is not None:
            self.calls.setdefault(caller, set()).add(callee)
        self.roles.setdefault(callee, [role for role, _ in arguments])
        for role, sources in arguments:
            for source in (*sources, *pc):
                self.edge(("param", callee, role), source, line)
        for source in pc:
            self.edge(("runs", callee), source, line)
        if caller is not None:
            self.edge(("fails", caller), ("fails", callee), line)

    def take(self, summary):
        if summary not in self.taken:
            self.taken.append(summary)

    def perform(self, arguments, pc, line):
        for sources in arguments:
            for source in (*sources, *pc):
                self.edge(("indirect-argument",), source, line)
        for source in pc:
            self.edge(("indirect-runs",), source, line)

    def link(self):
        """Join what is only known once every body is compiled: providers, verbs as values, plain definitions."""
        for summary in list(self.roles):
            for impl in summary.stands_for:
                self.edge(("answer", summary), ("answer", impl), None)
                self.edge(("runs", impl), ("runs", summary), None)
                self.edge(("fails", summary), ("fails", impl), None)
                self.calls.setdefault(summary, set()).add(impl)
                for role, other in zip(self.roles.get(summary, ()), self.roles.get(impl, ())):
                    self.edge(("param", impl, other), ("param", summary, role), None)
        for summary in self.taken:
            self.edge(("indirect-answer",), ("answer", summary), None)
            self.edge(("runs", summary), ("indirect-runs",), None)
            for role in self.roles.get(summary, ()):
                self.edge(("param", summary, role), ("indirect-argument",), None)

    def sources_of(self, place):
        yield from self.edges.get(place, {}).items()
        if place[0] == "field":
            yield from self.edges.get(("field-of", place[1]), {}).items()

    def search(self, starts, wanted, through_state=True):
        """The shortest way from one of `starts` back to a place that is `wanted`, or None."""
        came_from = {start: None for start in starts}
        waiting = deque(starts)
        while waiting:
            place = waiting.popleft()
            for source, where in sorted(self.sources_of(place), key=lambda item: repr(item[0][:1] + item[0][2:])):
                if source in came_from:
                    continue
                came_from[source] = (place, where)
                if wanted(source):
                    steps, at = [], source
                    while came_from[at] is not None:
                        towards, where = came_from[at]
                        steps.append((towards, at, where))
                        at = towards
                    return source, steps[::-1]
                if through_state or source[0] not in STATE:
                    waiting.append(source)
        return None

    def reached_by(self, summary):
        seen, waiting = [], [summary]
        while waiting:
            each = waiting.pop()
            if each not in seen:
                seen.append(each)
                waiting.extend(self.calls.get(each, ()))
        return seen

    def describe(self, place):
        sort = place[0]
        if sort == "mark":
            return f"whether the {place[1]} is {place[2]}"
        if sort == "field":
            return f"{place[1]}'s {'name' if place[2] == '*' else place[2]}"
        if sort == "var":
            return f'"{place[2]}"'
        if sort == "things":
            return f"which {place[1]} things there are"
        if sort == "imagined":
            return "an imagined outcome"
        if sort == "opinion":
            return f"an unconfirmed opinion ({place[1]})"
        if sort == "param":
            return f'the {place[2]} given to "{self.named.get(place[1], "a verb")}"'
        if sort == "answer":
            return f'the answer of "{self.named.get(place[1], "a definition")}"'
        if sort == "runs":
            return f'whether "{self.named.get(place[1], "a reaction")}" runs'
        if sort == "fails":
            return f'whether "{self.named.get(place[1], "a verb")}" fails'
        if sort == "by":
            return self.describe(place[2])
        return "what a verb used as a value is given or answers"

    def path(self, steps, lines):
        told = []
        for target, source, (line, read_line) in steps:
            if line is None:
                continue
            said = f'line {line.number} "{line.text.strip()}"'
            if read_line is not None and read_line is not line:
                said += f', reached through line {read_line.number} "{read_line.text.strip()}",'
            told.append(f"{said} makes {self.describe(target)} depend on {self.describe(source)}")
        return "; ".join(told)


def watched(c, triggers, summary, line):
    """Why a reaction runs at all: what its triggers watch."""
    records = c.dependencies
    records.declare(summary, line.text.strip().rstrip(":"), ())
    for K, _, adjective, _, _, _ in triggers:
        if adjective.mark and adjective.mark.startswith("\0change:"):
            places = [("field", *each[:2]) for each in adjective.field_deps if isinstance(each, tuple)]
        elif adjective.effects is not None:
            places = [("answer", adjective.effects.summary)]
        else:
            places = [("mark", each, adjective.name) for each in _family(c, K.name)]
        for place in places:
            records.edge(("runs", summary), place, line)
    return depends_on(("runs", summary))


def statement(c, s):
    from .prover import SNoop
    parse_never_depends(c, s, None)
    step = lambda env: None
    step.sym = SNoop()
    return step


def never_depends_ahead(s):
    words = [t.low for t in s.toks]
    return any(words[i:i + 4] == ["must", "never", "depend", "on"] for i in range(1, len(words) - 3))


def _phrase(tokens):
    words = " ".join(t.low for t in tokens).replace(" 's ", "'s ").split()
    while words and words[0] in ("the", "a", "an"):
        words = words[1:]
    return " ".join(words)


def _things(s):
    """The same list that "depends only on" takes: parts joined by commas and "and"."""
    found = []
    while not s.at_end():
        part = []
        while not s.at_end() and not s.peek().is_punct(",") and not s.at_word("and"):
            part.append(s.next())
        if not part:
            break
        found.append(_phrase(part))
        if s.eat_punct(","):
            s.eat_word("and")
        elif not s.eat_word("and"):
            break
    return found


def parse_never_depends(c, s, owner):
    subject = []
    while not s.at_end() and not s.at_words("must", "never", "depend", "on"):
        subject.append(s.next())
    for _ in range(4):
        s.next()
    forbidden = _things(s)
    block = not forbidden and s.line.terminator == ":"
    c.needs_block(s, block)
    if block:
        from .compiler import Sentence
        for child in s.line.children:
            item = Sentence(child)
            forbidden.extend(_things(item))
            c.end(item)
    else:
        c.end(s)
    if not forbidden or not subject:
        s.fail('Name what it is and then what it must never depend on, such as "A loan\'s status must never '
               'depend on the applicant\'s nickname.".', s.toks[0], teach="privacy")
    c.dependencies.rules.append((owner, _phrase(subject), tuple(forbidden), s.line))


def _kind_named(c, word):
    return next((name for name, K in c.kinds.items() if K.word.lower() == word or name == word), None)


def _family(c, kind):
    return [other for other in c.kinds if c.is_subkind(other, kind) or c.is_subkind(kind, other)]


def _property_places(c, phrase, owner, sorts=("field", "mark")):
    if "'s " not in phrase:
        return None
    head, prop = phrase.rsplit("'s ", 1)
    kind = _kind_named(c, head)
    if kind is None and owner is not None:
        kind = next((p.type for p in owner.params if p.name.lower() == head and p.type in c.kinds), None)
    if kind is None:
        return None
    family = _family(c, kind)
    if prop == "name":
        return [("field", each, name) for each in family for name in ("name", "*")]
    if not any(prop in c.kinds[each].fields or prop in c.kinds[each].marks for each in family
               if hasattr(c.kinds[each], "marks")) and not any(prop in c.kinds[each].fields for each in family):
        return None
    return [(sort, each, prop) for each in family for sort in sorts]


def _definition_places(c, phrase, records):
    return [("answer", summary) for summary, name in records.named.items() if name.lower() == phrase]


def _subject_places(c, owner, subject, line):
    records = c.dependencies
    if owner is not None and subject in ("answer", "this value", "this verb"):
        return [("answer", owner.summary)]
    words = subject.split()
    if words[0] == "whether" and "is" in words:
        at = words.index("is")
        kind = _kind_named(c, _strip(words[1:at]))
        adjective = " ".join(words[at + 1:])
        if kind is not None:
            found = [("mark", each, adjective) for each in _family(c, kind) if ("mark", each, adjective) in records.edges]
            found += [("field", each, adjective) for each in _family(c, kind) if ("field", each, adjective) in records.edges]
            return found + _definition_places(c, adjective, records)
    found = _property_places(c, subject, owner) or _definition_places(c, subject, records)
    if not found:
        found = [("var", b.slot, b.name) for b in c.globals.names.values() if b.name.lower() == subject]
    return found


def _strip(words):
    while words and words[0] in ("the", "a", "an"):
        words = words[1:]
    return " ".join(words)


def _wanted(c, owner, thing):
    if thing == "imagined outcome":
        return lambda place: place == IMAGINED
    if thing == "unconfirmed opinion":
        return lambda place: place[0] == "opinion"
    if owner is not None:
        role = next((p for p in owner.params if p.name.lower() == thing), None)
        if role is not None:
            return lambda place: place == ("param", owner.summary, role.name)
    places = _property_places(c, thing, owner)
    if places is None:
        places = [("var", b.slot, b.name) for b in c.globals.names.values() if b.name.lower() == thing]
    if not places:
        return None
    return lambda place: place in places


def _problem(message, line):
    return EnglishError(message, line, line.indent, max(1, len(line.text.strip())), teach="privacy")


def never_depends_findings(c):
    records = c.dependencies
    for owner, subject, forbidden, line in records.rules:
        said = subject if subject.startswith("whether") else f"the {subject}"
        starts = _subject_places(c, owner, subject, line)
        if not starts and subject.split()[0] != "whether" and _property_places(c, subject, owner) is None:
            yield _problem(f'I don\'t know what "{said}" is here, so I can\'t check what it depends on.', line)
            continue
        for thing in forbidden:
            wanted = _wanted(c, owner, thing)
            if wanted is None:
                yield _problem(f'I don\'t know what "{thing}" is, so I can\'t check that {said} never depends on it.',
                               line)
                continue
            found = records.search(starts, wanted)
            if found is None:
                continue
            source, steps = found
            yield _problem(
                f'{said[0].upper()}{said[1:]} depends on {records.describe(source)}, which it "must never depend on": '
                f"{records.path(steps, line)}.", line)


def only_depends_findings(c):
    """What "depends only on" forbids but its own body never reads: it came through a helper."""
    records = c.dependencies
    for owner, is_workout, target_kind, target_desc, allowed, line in c.depends_only_rules:
        subject = _strip(target_desc.lower().replace(" 's ", "'s ").split())
        if target_kind == "answer" or subject in ("this value", "this verb"):
            starts = [("answer", owner.summary)]
        else:
            places = _property_places(c, subject, owner)
            if places is None:
                yield _problem(f'I don\'t know what "{target_desc}" is here, so I can\'t check what it depends on. '
                               'Write "The answer depends only on ..." or name a property.', line)
                continue
            starts = [("by", each, place) for each in records.reached_by(owner.summary) for place in places]
        permitted, names, whole = set(), set(), set()
        for thing in allowed:
            thing = _strip(thing.split())
            names.add(thing)
            permitted.update(_property_places(c, thing, owner) or ())
            for role in owner.params:
                if role.name.lower() == thing and role.type in c.kinds:
                    whole.update(_family(c, role.type))

        def unlisted(place):
            if place[0] not in STATE or place in permitted:
                return False
            if place[0] == "var":
                return place[2].lower() not in names
            return place[1] not in whole

        found = records.search(starts, unlisted, through_state=False)
        if found:
            source, steps = found
            yield _problem(
                f'{target_desc[0].upper()}{target_desc[1:]} also depends on {records.describe(source)}, which is not '
                f'listed in "depends only on": {records.path(steps, line)}.', line)


def check(c, lint=None):
    c.dependencies.link()
    findings = [*never_depends_findings(c)]
    if lint is None or not any("depends only on" in problem.message for problem in lint.problems):
        findings += only_depends_findings(c)
    for error in findings:
        if lint is None:
            raise error
        lint.add(error, "error")
