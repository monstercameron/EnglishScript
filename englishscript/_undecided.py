"""Undecided questions: a yes-or-no a program may ask before its author has settled it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from . import _marks
from .lexer import EnglishError, Token

HEADER = "It is undecided whether:"
UNTIL = "Until decided:"
DECIDED = ("it", "is", "decided", "that")
KIND = "open question"
MET = "an open question"
ASKED_MEANWHILE = ('The steps under "Until decided:" may not ask an open question.',
                   "Say what happens until then without asking whether it is so.")
OUTWARD = {"web": "contacts the web", "files": "reads or writes files"}
WAIT = "wait"
LOOPS = ("repeat", "while", "as")
REACTION_STAND_INS = ("whenever", "whenever_async")


@dataclass(eq=False)
class Question:
    words: tuple
    said: str
    line: object
    unit: object
    decided: bool = False
    slot: object = None
    until: object = None
    how: bool = False
    ways: tuple = ()
    name: tuple = ()
    roles: tuple = ()
    chosen: int = None
    pick: object = None
    workout: object = None
    run: object = None

    @property
    def title(self):
        return ("how to work out " if self.how else "whether ") + self.said


@dataclass(eq=False)
class Until:
    steps: list
    kinds: list
    line: object
    names: tuple = ()
    summary: object = None


@dataclass(eq=False)
class Turn:
    line: object
    names: frozenset = frozenset()
    sym: object = None
    until: bool = False
    round_of: bool = False
    summary: object = None
    writes: frozenset = frozenset()
    changed: bool = False


@dataclass(eq=False)
class Reason:
    """Why an open question is met at a place, and what is asked or used there."""
    owner: object
    marks: object
    line: object
    question: object = None
    target: object = None


@dataclass
class State:
    questions: list = field(default_factory=list)
    owners: dict = field(default_factory=dict)
    asks: dict = field(default_factory=dict)
    calls: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)
    units: list = field(default_factory=list)
    top: object = None
    startup: set = field(default_factory=set)
    tried: set = field(default_factory=set)
    asked_lines: set = field(default_factory=set)
    hows: dict = field(default_factory=dict)
    deciding: list = field(default_factory=list)
    decisions: list = field(default_factory=list)
    hypothetical: list = field(default_factory=list)
    private_calls: list = field(default_factory=list)
    shielded: set = field(default_factory=set)
    reasons: list = field(default_factory=list)
    apart: list = field(default_factory=list)


def words_of(tokens):
    return tuple(token.low if token.kind == "WORD" else token.text for token in tokens if token.kind != "END")


def written(line):
    return line.text.strip()[:-1]


def spot(line):
    """Where a sentence stands. A sentence written on one line is compiled from a copy of its line."""
    return id(line.unit), line.number


def bases(word):
    found = {word}
    if word == "has":
        found = {"have"}
    elif word.endswith("ies"):
        found |= {word[:-3] + "y", word[:-1]}
    elif word.endswith("es"):
        found |= {word[:-2], word[:-1]}
    elif word.endswith("s"):
        found.add(word[:-1])
    return found


def negations(words):
    found = set()
    for at, word in enumerate(words):
        head, tail = words[:at], words[at + 1:]
        if word in ("is", "are", "may", "will", "must", "should", "would", "could", "was", "were"):
            found.add(head + (word, "not") + tail)
        if word == "can":
            found.add(head + ("cannot",) + tail)
        found.add(head + ("do", "not", word) + tail)
        for base in bases(word):
            found.add(head + ("does", "not", base) + tail)
            found.add(head + ("do", "not", base) + tail)
    return found


def opposite(one, other):
    return other in negations(one) or one in negations(other)


def clashes(one, other):
    return one == other or opposite(one, other)


def state_of(c):
    found = getattr(c, "undecided", None)
    if found is None:
        found = c.undecided = State()
    return found


def prepare(c, lines):
    from . import _ways

    if any(line.text.strip() == HEADER or words_of(line.tokens)[:4] == DECIDED or _ways.is_header(line)
           for line in lines):
        _ways.prepare(c, state_of(c), lines)
        note_shielded(c.undecided, lines)


def visible(c, question):
    return question.unit is c.unit or question.unit in c.unit.uses


def starting(c, lines):
    state = getattr(c, "undecided", None)
    if state is not None:
        state.startup.update(id(line) for line in lines)
        for line in lines:
            note_tried(state, line)


def still_open(c):
    state = getattr(c, "undecided", None)
    return [{"file": question.unit.file, "line": question.line.number,
             "question": question.title if question.how else question.said}
            for question in (state.questions if state is not None else ()) if not question.decided]


def declaration_ahead(line):
    from . import _ways

    if not line.tokens or not line.tokens[0].is_word("it", "until"):
        return False
    text = line.text.strip()
    return (text in (HEADER, UNTIL, _ways.UNTIL) or words_of(line.tokens)[:4] == DECIDED
            or _ways.is_header(line))


def past(lines, i):
    from . import _ways

    after = lines[i + 1].text.strip() if i + 1 < len(lines) else ""
    if lines[i].text.strip() == HEADER and after == UNTIL:
        return i + 2
    if _ways.is_header(lines[i]):
        return i + 2 if after == _ways.UNTIL else i + 1
    return None


def refuse(c, line, message, hint=None, teach="undecided"):
    raise EnglishError(message, line, line.indent, max(1, len(line.text.strip())), hint=hint, teach=teach)


def declaration(c, lines, i):
    line = lines[i]
    c.line = line
    text = line.text.strip()
    from . import _ways

    if text == UNTIL:
        refuse(c, line, '"Until decided:" has to come straight after an "It is undecided whether:" block.')
    if text == _ways.UNTIL:
        refuse(c, line, f'"{text}" has to come straight after an "It is undecided how to ..." block.')
    if _ways.is_header(line):
        return _ways.declaration(c, state_of(c), lines, i)
    if c.scope is not c.globals:
        refuse(c, line, "A question is declared or decided at the top level.")
    state = state_of(c)
    if _ways.is_pick(line) and any(q.pick is line for q in state.questions):
        return i + 1
    if text != HEADER:
        decide(c, state, line)
        return i + 1
    if not line.children:
        refuse(c, line, '"It is undecided whether:" needs the questions indented under it, one to a line.')
    if i + 1 >= len(lines) or lines[i + 1].text.strip() != UNTIL:
        refuse(c, line, 'An undecided question needs to say what happens meanwhile: write "Until decided:" '
                        "straight after this block.")
    until_line = lines[i + 1]
    if not until_line.children:
        refuse(c, until_line, '"Until decided:" needs the steps indented under it.')
    opened = []
    for child in line.children:
        if words_of(child.tokens)[:4] == DECIDED:
            decide(c, state, child)
        else:
            opened.append(add(c, state, child, words_of(child.tokens), written(child), False))
    until = compile_until(c, state, until_line)
    for question in opened:
        question.until = until
    return i + 2


def decide(c, state, line):
    words = words_of(line.tokens)[4:]
    if line.terminator != "." or line.children or not words:
        refuse(c, line, 'Write "It is decided that <the question>." on one line.')
    start = line.tokens[4].col
    add(c, state, line, words, line.text.rstrip()[start:-1], True)


def add(c, state, line, words, said, decided):
    if line.terminator != "." or line.children:
        refuse(c, line, "Each question is one sentence on its own line, ending with a period.")
    if len(words) < 2:
        refuse(c, line, "A question needs at least two words, such as \"weekends count\".")
    if any(word in ("and", "or") for word in words):
        refuse(c, line, 'A question asks one thing, so it cannot contain "and" or "or".', "Write two questions.")
    for other in state.questions:
        if not clashes(other.words, words) or not visible(c, other):
            continue
        where = f"line {other.line.number}" if other.unit is c.unit else f"line {other.line.number} of {other.unit.file}"
        here = f"line {line.number}"
        if other.decided and decided:
            refuse(c, line, f'This question is decided twice: on {where} and on {here}.', "Keep one of the two.")
        if other.decided or decided:
            first, second = (where, here) if decided else (here, where)
            refuse(c, line, f'This question is undecided on {first} and decided on {second}.',
                   "Take the undecided line out, or the deciding one.")
        refuse(c, line, f'This question is asked twice: on {where} and on {here}.', "Keep one of the two.")
    if words[0] not in c.names:
        said = said[0].lower() + said[1:]
    question = Question(words, said, line, c.unit, decided, slot=f"\0undecided {len(state.questions)}")
    state.questions.append(question)
    c.note(f'"{said}" is decided' if decided else f'"{said}" is an undecided question')
    return question


def kinds_spoken_of(c, lines):
    phrases = {phrase: kind for phrase, (kind, plural, *_) in c.nouns.items() if not plural and kind in c.kinds}
    if not phrases:
        return []
    spoken = re.compile(r"\b(the|each|let) (" + "|".join(
        re.escape(phrase) for phrase in sorted(phrases, key=len, reverse=True)) + r")(?![\w-])", re.IGNORECASE)
    found, taken = {}, set()

    def walk(line):
        for word, phrase in spoken.findall(line.text):
            if word.lower() == "the":
                found.setdefault(phrase.lower(), phrases.get(phrase.lower()))
            else:
                taken.add(phrase.lower())
        for child in line.children:
            walk(child)

    for line in lines:
        walk(line)
    return [(phrase, kind) for phrase, kind in found.items()
            if kind and phrase not in taken and c.globals.find(phrase) is None]


def compile_until(c, state, line, roles=None):
    from .compiler import Binding, Scope

    scope = Scope(c.globals)
    kinds = kinds_spoken_of(c, line.children)
    if roles is None:
        roles = kinds
    else:
        for phrase, _ in kinds:
            if phrase not in [name for name, _ in roles]:
                refuse(c, line, f"These steps speak of the {phrase}, but what is worked out is about "
                                f"{' and '.join('the ' + name for name, _ in roles) or 'nothing in particular'}.")
    for phrase, kind in roles:
        scope.names[phrase] = Binding(phrase, kind, focus=kind in c.kinds)
    summary = _marks.Summary()
    summary.timing = True
    unit = Turn(line, until=True, summary=summary)
    c.dependencies.declare(summary, "Until decided", ())
    state.owners[id(unit)] = unit
    state.units.append(unit)
    saved, state.top = state.top, unit
    present = c.present
    try:
        with c.flow.under(_marks.Marks(via=frozenset((summary,)), deps=frozenset((("runs", summary),)))):
            steps = c.block(line.children, scope)
    finally:
        state.top = saved
        c.present = present
    return Until(steps, kinds, line, tuple(phrase for phrase, _ in roles), summary)


def steps_summary(c):
    """What the steps under "Until decided" are recorded as, while they are compiled."""
    state = getattr(c, "undecided", None)
    top = None if state is None or c.verb is not None or c.workout is not None else state.top
    return top.summary if top is not None and top.until and c.current_reaction_effects is None else None


def meets(found):
    """The place that stands for whether an open question is met in a verb, value, reaction or sentence."""
    return ("asks", getattr(found, "summary", None) or found)


def handed(c, summary, arguments):
    """A verb or value is used here. If it meets an open question, so does this, for these reasons, and what
    follows is reached only where it does not."""
    state = getattr(c, "undecided", None)
    if state is None or c.flow.frame is None or spot(c.line) in state.tried:
        return
    marks = c.flow.condition()
    for _, value in arguments:
        marks = marks | value.marks
    state.reasons.append(Reason(owner(c, state), marks, c.line, target=summary))
    c.flow.frame.left |= _marks.Marks(deps=frozenset((("asks", summary),)))


def asked_for(c, state, marks, line, question):
    if spot(line) in state.tried:
        return
    found = owner(c, state)
    state.reasons.append(Reason(found, marks, line, question=question))
    if found is not None and c.flow.frame is not None:
        c.flow.frame.left |= _marks.Marks(deps=frozenset((meets(found),)))


def forget_meeting(frame):
    """Whatever comes after this is reached whether or not an open question was met."""
    if frame is not None:
        frame.left = replace(frame.left, deps=frozenset(place for place in frame.left.deps if place[0] != "asks"))


def after_try(c, line, frame):
    state = getattr(c, "undecided", None)
    if state is not None and any(spot(child) in state.shielded for child in line.children):
        forget_meeting(frame)


def looks_bare(c, line):
    state = getattr(c, "undecided", None)
    if state is None or line.terminator != "." or line.children or not line.tokens:
        return
    words = words_of(line.tokens)
    for question in state.questions:
        if question.how or not clashes(question.words, words) or not visible(c, question):
            continue
        said = line.text.strip()[:-1]
        said = said[0].lower() + said[1:]
        if question.decided:
            refuse(c, line, f"These words are the question already decided on line {question.line.number}.",
                   "Take this sentence out.")
        refuse(c, line, f"These words are the question declared on line {question.line.number}. To decide it, "
                        f'write "It is decided that {said}." in place of that line.')


def only_asked_with_if(c, s):
    state = getattr(c, "undecided", None)
    if state is None:
        return
    words = words_of(s.toks[s.i:])
    for question in state.questions:
        if not question.how and visible(c, question) and words[:len(question.words)] == question.words:
            s.fail('An open question can only be the whole condition of an "If".', s.peek(),
                   hint=f"Write: If {question.said}:", teach="undecided")


def asking(c, s):
    state = getattr(c, "undecided", None)
    if state is None:
        return None
    words = words_of(s.toks[s.i:])
    seen = [q for q in state.questions if not q.how and visible(c, q)]
    found = None
    for question in seen:
        if question.words == words:
            found = (question, True)
        elif opposite(question.words, words):
            if not question.decided:
                s.fail(f'Ask an open question in its own words: "If {question.said}:", and write what happens '
                       'if not under "Otherwise:".', s.peek(), teach="undecided")
            found = found or (question, False)
    if found is None:
        for question in seen:
            size = len(question.words)
            whole = (words[:1] == ("not",) and words[1:] == question.words
                     or words[size:size + 1] in (("and",), ("or",)) and words[:size] == question.words
                     or words[-size - 1:-size] in (("and",), ("or",)) and words[-size:] == question.words)
            if whole:
                s.fail('A question is the whole condition: it is not joined with "and", "or" or "not".', s.peek(),
                       hint='Put one "If" inside another, or use "Otherwise:".', teach="undecided")
        return None
    question, answer = found
    ordinary(c, s, question)
    while not s.at_end():
        s.next()
    assumed = getattr(c, "assumed_answers", None) or {}
    if not question.decided and question.words in assumed:
        return constant(question.said, assumed[question.words])
    if question.decided:
        return constant(question.said, answer)
    met = open_question(c, state, s.line, question)
    may_fail_here(c, s)
    return met


def not_a_loop(c, s):
    state = getattr(c, "undecided", None)
    words = words_of(s.toks[s.i:])
    for question in state.questions if state else ():
        if not question.how and visible(c, question) and (question.words == words or opposite(question.words, words)):
            s.fail(f'An open question can\'t govern a loop, since no round can decide it. Ask it once, with '
                   f'"If {question.said}:".', s.peek(), teach="undecided")


def may_fail_here(c, s):
    from . import _policy_syntax as policy

    policy.check_pc_sink(c, s, "the steps for an open question")
    c.record_oracle_dep()
    private, source, at = policy.current_pc_protected(c)
    if private:
        policy.mark_try_protected(c, source, at)
    deps = policy.current_pc_integrity_deps(c)
    if any(deps):
        c.e5_failure_deps.append((c.workout or c.verb, deps, s.line))
    level, source, at = policy.current_pc_integrity(c)
    if level == "opinion":
        policy.mark_try_opinion(c, source, at)
        if c.verb is not None:
            c.verb.may_fail_from_opinion = True


def ordinary(c, s, question):
    from .compiler import Sentence

    trial = Sentence(s.line, s.toks)
    trial.i = s.i
    notes, present = len(c.notes), c.present
    try:
        c.condition(trial)
        read = trial.at_end()
    except EnglishError:
        read = False
    finally:
        del c.notes[notes:]
        c.present = present
    if read:
        s.fail(f'"{question.said}" reads two ways here: as the question on line {question.line.number} and as an '
               "ordinary condition.", s.peek(), hint="Give the question other words.", teach="undecided")


def constant(said, answer):
    from .compiler import Expr
    from .prover import SConst

    expr = Expr("truth", lambda env: answer)
    expr.text = said
    expr.sym = SConst(answer, "yes or no")
    return expr


def in_view(c, state, line, question):
    from .compiler import Sentence

    view = []
    for phrase, kind in question.until.kinds:
        tokens = [Token("WORD", word, line.indent) for word in ("the", *phrase.split())]
        sentence = Sentence(line, tokens + [Token("END", "", line.indent)])
        notes = len(c.notes)
        try:
            found = c.expr(sentence)
            fits = found.type == kind or c.is_subkind(found.type, kind)
        except EnglishError:
            fits = False
        finally:
            del c.notes[notes:]
        if not fits:
            refuse(c, line, f'The steps under "Until decided:" (line {question.until.line.number}) speak of the '
                            f"{phrase}, but no one {phrase} is in view where this asks whether {question.said}.",
                   f"Ask it inside an action that is about a {phrase}.")
        view.append((phrase, found.fn))
    return view


def unsettled(slot, said):
    from .prover import SCmp, SConst, SVar

    return SCmp("==", SVar(slot, said, "yes or no"), SConst(True, "yes or no"))


def open_question(c, state, line, question):
    from .compiler import Expr

    where = state.top
    if c.verb is None and c.workout is None and where is not None and where.until:
        refuse(c, line, *ASKED_MEANWHILE)
    if question.until is None:
        refuse(c, line, *ASKED_MEANWHILE)
    view = in_view(c, state, line, question)
    until, said = question.until, question.said
    record(c, state, state.asks, (line.number, 0, said, line))
    asked_for(c, state, c.flow.here, line, question)
    state.asked_lines.add(spot(line))

    def met(env):
        error = EnglishError(f"It is undecided whether {said}.", line, stage="run", recoverable=True,
                             teach="undecided", problem=KIND)
        error.undecided = (question, until, {phrase: fn(env) for phrase, fn in view})
        raise error

    expr = Expr("truth", met)
    expr.text = said
    expr.sym = unsettled(question.slot, f"answer to whether {said}")
    return expr


def owner(c, state):
    return c.verb or c.workout or c.current_reaction_effects or state.top


def note_shielded(state, lines):
    for at, line in enumerate(lines):
        if words_of(line.tokens)[:1] != ("try",):
            continue
        for handler in lines[at + 1:]:
            words = words_of(handler.tokens)
            if words[:3] != ("if", "that", "fails") and words[:2] != ("either", "way"):
                break
            if "open" in words and "question" in words:
                state.shielded.update(within(line))
                break
    for line in lines:
        note_shielded(state, line.children)


def within(line):
    for child in line.children:
        yield spot(child)
        yield from within(child)


def catches(tests, error):
    if tests is None:
        return getattr(error, "problem", None) != KIND
    return any(test(error) for test in tests)


def note_tried(state, line, looking=False, inside=False):
    if inside:
        state.tried.add(spot(line))
    first = words_of(line.tokens)[:2]
    looking = looking or first[:1] == ("look",)
    inside = inside or looking and (first[:1] == ("option",) or first == ("each", "step"))
    for child in line.children:
        note_tried(state, child, looking, inside)


def waited(c, line, step):
    """While a sentence waits, other work goes on."""
    state = getattr(c, "undecided", None)
    if state is not None and not line.children and getattr(step, "waits", None) is not None:
        record(c, state, state.effects, (line.number, 0, WAIT, line))


def record(c, state, table, item):
    found = owner(c, state)
    if table is not state.effects and spot(item[-1]) in state.tried:
        return
    if table is not state.effects and c.strand_scope is not None and not c.counterfactual_stack:
        state.apart.append((None if table is state.asks else item[1], item[-1]))
    if table is not state.effects and c.counterfactual_stack:
        state.hypothetical.append((c.counterfactual_stack[-1], None if table is state.asks else item[1], item[-1]))
    if found is None:
        return
    state.owners[id(found)] = found
    table.setdefault(id(found), []).append(item)


def called(c, target, line):
    c.calls_made.append((target, line))
    state = getattr(c, "undecided", None)
    if state is None or line is None:
        return
    from . import _policy_syntax as policy

    for decision in state.deciding:
        decision.calls.append(target)
    if policy.current_pc_protected(c)[0]:
        state.private_calls.append((target, line))
    record(c, state, state.calls, (line.number, target, line))


def effect(c, category, line):
    state = getattr(c, "undecided", None)
    if state is None:
        return
    for decision in state.deciding:
        decision.effects.append(category)
    if category in OUTWARD:
        record(c, state, state.effects, (line.number, 0, category, line))


def reads(c, line):
    state = getattr(c, "undecided", None)
    if state is not None:
        for decision in state.deciding:
            decision.effects.append("outside information")


def after_if(c, lines, step):
    state = getattr(c, "undecided", None)
    if state is None or step is None or not any(spot(line) in state.asked_lines for line in lines):
        return
    if spot(lines[0]) in state.shielded:
        return
    from .prover import SMayFail, SSeq

    step.sym = SSeq((SMayFail(MET, lines[0]), step.sym))


def begin(c, line):
    state = getattr(c, "undecided", None)
    if state is not None and line.indent == 0:
        note_tried(state, line)
    if state is None or not (line.indent == 0 and c.scope is c.globals or id(line) in state.startup):
        return None
    unit = Turn(line, frozenset(c.scope.names))
    state.owners[id(unit)] = unit
    saved, state.top = state.top, unit
    return saved, unit


def end(c, token, step):
    if token is None:
        return step
    saved, unit = token
    state = c.undecided
    state.top = saved
    if step is None or not state.questions:
        return step
    note_changes(c, unit)
    unit.names = frozenset(c.scope.names) - unit.names
    state.units.append(unit)
    return boundary(c, state, unit, step, turn=True)


def note_changes(c, unit):
    """What a sentence or round that is put back whole has changed, and that what follows it is reached anyway."""
    frame = c.flow.frame
    unit.writes, unit.changed = frozenset(frame.writes), frame.changed
    forget_meeting(frame)


class Rounds:
    def __init__(self, c, line):
        self.c, self.line = c, line
        self.state = getattr(c, "undecided", None)
        self.unit = None

    def __enter__(self):
        c, state = self.c, self.state
        if (state is not None and state.questions and state.top is not None and state.top.line is self.line
                and c.verb is None and c.workout is None and c.current_reaction_effects is None):
            self.unit = Turn(self.line, round_of=True)
            state.owners[id(self.unit)] = self.unit
            self.saved, state.top = state.top, self.unit
        return self

    def __exit__(self, *problem):
        if self.unit is not None:
            self.state.top = self.saved
            note_changes(self.c, self.unit)

    def wrap(self, body):
        if self.unit is None:
            return body
        run = self.c.run_block

        def one_round(env):
            run(body, env)
        one_round.sym = sequence(body)
        one_round.leaves = self.c.leaves(body)
        one_round.answers = self.c.answers(body)
        one_round.line = self.line
        if any(getattr(step, "waits", None) is not None for step in body):
            from .compiler import carry_out

            async def waiting(env):
                await carry_out(body, env)
            one_round.waits = waiting
        self.state.units.append(self.unit)
        return (boundary(self.c, self.state, self.unit, one_round, turn=False),)


def sequence(steps):
    from .prover import SSeq

    return SSeq(tuple(getattr(step, "sym", None) for step in steps))


def referred(world, error, question, view):
    from .runtime import Thing

    record = {
        "question": f"It is undecided {question.title}.",
        "file": question.unit.file,
        "declared_line": question.line.number,
        "asked_line": error.line.number if error.line is not None else None,
        "about": {name: value.name if isinstance(value, Thing) else str(value) for name, value in view.items()},
        "reason": "the program asked",
    }
    record.update(getattr(error, "why", {}))
    world.referrals = [*getattr(world, "referrals", ()), record]


def put_back(world, env, restore, error):
    met = getattr(error, "undecided", None)
    if met is None:
        raise error
    restore()
    world.changed = False
    question, until, view = met
    from .runtime import Env, Thing

    inner = Env(env.world.globals)
    for phrase, value in view.items():
        if isinstance(value, Thing) and not any(value is other for other in world.things.get(value.kind, ())):
            raise EnglishError(
                f"It is undecided {question.title}, and the {phrase} it was asked about was made by the "
                "sentence that was put back, so there is none left to act on.", error.line, stage="run",
                hint=f"Make the {phrase} in an earlier sentence.", teach="undecided")
        inner.vars[phrase] = value
    referred(world, error, question, view)
    return until, inner


async def carry_reaction(c, world, frame, body):
    from .compiler import carry_out

    state = getattr(c, "undecided", None)
    if state is None or not state.questions:
        await carry_out(body, frame)
        return
    restore = world.snapshot(frame)
    try:
        await carry_out(body, frame)
    except EnglishError as error:
        until, inner = put_back(world, frame, restore, error)
        await carry_out(until.steps, inner)


def boundary(c, state, unit, step, *, turn):
    unit.sym = sequence((step,))
    run = c.run_block

    def settle(world):
        if turn and (world.settlers or world.keepers or world.pending_swaps):
            world.settle(unit.line)

    def carried(env):
        world = env.world
        restore = world.snapshot(env)
        try:
            step(env)
            settle(world)
        except EnglishError as error:
            until, inner = put_back(world, env, restore, error)
            run(until.steps, inner)

    carried.__dict__.update(step.__dict__)
    carried.sym = unit.sym
    meanwhile = [s for q in state.questions if q.until is not None for s in q.until.steps]
    inside = getattr(step, "waits", None)
    if inside is not None or any(getattr(s, "waits", None) is not None for s in meanwhile):
        from .compiler import carry_out

        async def waiting(env):
            world = env.world
            restore = world.snapshot(env)
            try:
                if inside is None:
                    step(env)
                else:
                    await inside(env)
                settle(world)
            except EnglishError as error:
                until, inner = put_back(world, env, restore, error)
                await carry_out(until.steps, inner)
        carried.waits = waiting
    return carried


def targets(found):
    return (found, getattr(found, "version_of", found))


def uses(c, state, shielding=False):
    """(who uses it, what is used) for every verb and value, without those whose open questions a "Try" handles."""
    edges = [(caller, callee) for caller, callee, _, _ in c.passed_verbs.settle(c)]
    edges += [(state.owners[key], one) for key, items in state.calls.items() for _, callee, line in items
              if not (shielding and spot(line) in state.shielded) for one in as_used(c, callee, line)]
    return edges


def as_used(c, callee, line):
    """What is used here, and the version of it that this call makes by the verbs it hands over."""
    version = c.passed_verbs.version(callee, line)
    return (callee,) if version is callee else (callee, version)


def met_by(c, target, line, ids):
    return any(id(one) in ids for used in as_used(c, target, line) for one in targets(used))


def conditions_on_ways(c, state):
    """A condition is tried under every way, so all that it reads decides whether they disagree about it."""
    from ._ways import reaches

    if not state.decisions:
        return []
    hows = who_asks(c, state, among={q.said for q in state.questions if q.how and not q.decided})
    return [Reason(decision.owner, decision.marks, decision.line) for decision in state.decisions
            if decision.owner is not None and any(reaches(callee, hows) for callee in decision.calls)]


class Meetings:
    """Where open questions are met, why, and which steps under "Until decided" are then carried out."""

    def __init__(self, c, state):
        self.c, self.state = c, state
        self.used = {}
        for caller, callee in uses(c, state, shielding=True):
            for one in targets(callee):
                self.used.setdefault(id(caller), []).append(one)
        self.reacting = [found for found in state.owners.values() if getattr(found, "verb", None) in REACTION_STAND_INS]
        self.open = who_asks(c, state, shielding=True)
        self.reasons = {}
        for reason in state.reasons:
            question = reason.question
            if reason.owner is not None and spot(reason.line) not in state.shielded \
                    and (question is None or not question.decided):
                self.reasons.setdefault(id(reason.owner), []).append(reason)
        self.compared = conditions_on_ways(c, state)
        for reason in self.compared:
            if spot(reason.line) not in state.shielded:
                self.reasons.setdefault(id(reason.owner), []).append(reason)
        self.owners = [found for found in state.owners.values()
                       if any(id(one) in self.open for one in (found, *c.passed_verbs.versions(found)))]
        self.asking = {id(getattr(found, "summary", None)) for found in self.owners}
        self.asking.update(id(summary) for summary, _, _ in c.dependencies.performs.values())

    def roots(self):
        """The sentences, rounds and reactions that are put back, each with the steps that may then be carried out."""
        waking = [found for found in self.reacting if id(found) in self.open]
        for unit in [*self.state.units, *waking]:
            if getattr(unit, "until", False):
                continue
            sets_off = waking if isinstance(unit, Turn) and unit.sym is not None \
                and may_set_off(self.c, self.state, unit) else []
            if id(unit) in self.open or sets_off:
                found = self.reached(unit, sets_off)
                until = list(dict.fromkeys(
                    reason.question.until for one in found for reason in self.reasons.get(id(one), ())
                    if reason.question is not None and reason.question.until is not None))
                yield unit, found, until

    def reached(self, unit, sets_off=()):
        found, waiting = [], [unit, *sets_off]
        while waiting:
            one = waiting.pop()
            if not any(one is other for other in found):
                found.append(one)
                waiting.extend(each for each in self.used.get(id(one), ()) if id(each) in self.open)
                waiting.extend(each for each in (*targets(one)[1:], *self.c.passed_verbs.versions(one))
                               if each is not one)
        return found

    def marks(self, found):
        """What decided that a question was met, of the values read where it is asked and handed to what asks it."""
        marks = _marks.CLEAN
        for one in found:
            for reason in self.reasons.get(id(one), ()):
                if reason.target is None or id(reason.target) in self.asking:
                    marks = marks | reason.marks
        return marks


def spread_marks(c, state):
    """The steps under "Until decided" are carried out, and the asking sentence is put back, because of whatever
    decided that the question was met."""
    meetings = Meetings(c, state)
    for unit, found, until in meetings.roots():
        marks = replace(meetings.marks(found), deps=frozenset(), opinion=frozenset())
        if not marks:
            continue
        for each in until:
            each.summary.marks = each.summary.marks | marks
        if getattr(unit, "changed", False) or any(
                place[0] != "var" or place[1] in c.globals.names
                for _, place, _ in written_by(c.dependencies, bodies_put_back(c, state, unit))):
            c.flow.reaches_real_state(marks, unit.line, "is put back, with what it changed,")


def written_by(records, bodies):
    """(body, place, the line that writes it) for every place that one of these bodies writes."""
    bodies = {id(body) for body in bodies if body is not None}
    for target, sources in list(records.edges.items()):
        if target[0] == "by" and id(target[1]) in bodies:
            yield target[1], target[2], next((line for line, _ in sources.values() if line is not None), None)


def claim_opinions(c):
    """What the steps under "Until decided" set is set by an opinion, if one decided that a question was met."""
    state = getattr(c, "undecided", None)
    if state is None or not state.reasons:
        return
    meetings, records = Meetings(c, state), c.dependencies
    for _, found, until in meetings.roots():
        marks = meetings.marks(found)
        whose = set(_marks.opinions(marks))
        for place in marks.deps:
            if place[0] == "field" and place[1:3] in c.opinion_fields:
                whose.add(c.opinion_fields[place[1:3]][0])
            elif place[0] == "var" and place[1] in c.opinion_globals:
                whose.add(c.opinion_globals[place[1]][0])
        if not whose:
            continue
        for each in until:
            for _, place, line in written_by(records, records.bodies_after(each.summary)):
                if place[0] == "field" and line is not None:
                    field = frozenset((place[1:3],))
                    c.flow.claims.append((_marks.Marks(opinion=frozenset(whose)), field, field, line))


def join(c):
    """Record why the steps under "Until decided" are carried out, and that what the asking sentence changed stays
    changed only where no open question was met."""
    state = getattr(c, "undecided", None)
    if state is None or not state.reasons:
        return
    records, meetings = c.dependencies, Meetings(c, state)
    for reason in state.reasons:
        if reason.owner is None:
            continue
        if reason.question is None:
            if spot(reason.line) not in state.shielded:
                records.edge(meets(reason.owner), ("asks", reason.target), reason.line)
        elif not reason.question.decided:
            records.rests_on(meets(reason.owner), reason.marks.deps, reason.line)
    for summary in list(records.roles):
        for impl in summary.stands_for:
            records.edge(("asks", summary), ("asks", impl), None)
    for reason in meetings.compared:
        records.rests_on(meets(reason.owner), reason.marks.deps, reason.line)
    put_back_with, then = [], []
    for unit, found, until in meetings.roots():
        bodies = bodies_put_back(c, state, unit)
        for body in bodies:
            records.edge(meets(unit), ("asks", body), unit.line)
        put_back_with.append((unit, {*unit.writes} if isinstance(unit, Turn) else set(), bodies))
        for each in until:
            records.edge(("runs", each.summary), meets(unit), unit.line)
    for unit, places, bodies in put_back_with:
        places |= {place for _, place, _ in written_by(records, bodies)}
        for place in places:
            for target in (place, *((("field-of", place[1]),) if place[0] == "things" else ())):
                records.edge(target, meets(unit), unit.line)
    for found in meetings.owners:
        summary = getattr(found, "summary", None)
        if summary is None or getattr(found, "until", False):
            continue
        line = getattr(found, "line", None)
        until = {reason.question.until for one in meetings.reached(found) for reason in meetings.reasons.get(id(one), ())
                 if reason.question is not None and reason.question.until is not None}
        for body, place, _ in written_by(records, records.bodies_after(summary)):
            records.edge(("by", body, place), meets(found), line)
        for each in until:
            for _, place, _ in written_by(records, records.bodies_after(each.summary)):
                records.edge(("by", summary, place), meets(found), line)
            then.append((summary, each.summary))
    for summary, each in then:
        records.calls.setdefault(summary, {})[each] = True


def bodies_put_back(c, state, unit):
    """Every body whose changes are put back with this sentence, round or reaction."""
    records = c.dependencies
    if not isinstance(unit, Turn):
        return records.bodies_after(unit.summary)
    started = {one.summary for _, callee, _ in state.calls.get(id(unit), ()) for one in targets(callee)
               if getattr(one, "summary", None) is not None}
    written = records.recomputed(place[:3] for place in unit.writes if place[0] in ("field", "var", "mark", "things"))
    for effects, _ in records.reactions:
        if records.sets_off(written, effects.summary):
            started |= {target[1] for target, sources in records.edges.items()
                        if target[0] in ("by", "asks") and ("runs", effects.summary) in sources}
    return set().union(*map(records.bodies_after, started))


def who_asks(c, state, said=None, among=None, shielding=False):
    among = {said} if said is not None else among
    asking_ids = {key for key, items in state.asks.items()
                  if (among is None or any(item[2] in among for item in items))
                  and not (shielding and all(spot(item[-1]) in state.shielded for item in items))}
    edges = uses(c, state, shielding)
    changed = True
    while changed:
        changed = False
        for caller, callee in edges:
            if any(id(one) in asking_ids for one in targets(callee)):
                if id(caller) not in asking_ids:
                    asking_ids.add(id(caller))
                    changed = True
    return asking_ids


def outward(found):
    effects = getattr(found, "actual_effects", None) or getattr(found, "direct_effects", None) or {}
    return [category for category in OUTWARD if category in effects]


def loops_within(line, skip):
    spans = []

    def last(at):
        return max([at.number, *(last(child) for child in at.children)])

    def walk(at, top):
        first = words_of(at.tokens)[:2]
        if at.children and not (top and skip) and first and (first[0] in LOOPS or first == ("for", "each")):
            spans.append((at.number, last(at)))
        for child in at.children:
            walk(child, False)

    if line is not None and hasattr(line, "children"):
        walk(line, True)
    return spans


def check_order(c, state, key, way, asking_ids, open_ids):
    """Refuse an outside effect that comes before an open question, for one way in which this verb is run, and a
    wait before one that no "Try" handles (`open_ids`)."""
    passed, found = c.passed_verbs, state.owners[key]
    given = getattr(way, "given_verbs", {})
    asked = list(state.asks.get(key, ()))
    calls = [(passed.version(callee, line, given), line) for _, callee, line in state.calls.get(key, ())]
    performs = passed.performs(way)
    unknown = {id(line) for line, verbs in performs if verbs is None}
    known = {id(line) for line, _ in performs} - unknown
    calls += [(verb, line) for line, verbs in performs for verb in verbs or () if spot(line) not in state.tried]
    done = [item for item in state.effects.get(key, ()) if id(item[-1]) not in known
            and (item[2] != WAIT or c.has_detached_work)]
    for callee, line in calls:
        if any(id(one) in asking_ids for one in targets(callee)):
            asked.append((line.number, 0, None, line))
        done.extend((line.number, 1, category, line) for category in outward(callee))
        if c.has_detached_work and any(getattr(step, "waits", None) for step in getattr(callee, "body", None) or ()):
            done.append((line.number, 1, WAIT, line))
    if not asked or not done:
        return
    spans = loops_within(getattr(found, "line", None), getattr(found, "round_of", False))
    for number, order, category, line in done:
        for at, at_order, _, asked_line in asked:
            again = any(start <= number <= stop and start <= at <= stop for start, stop in spans)
            if (number, order) < (at, at_order) or again:
                if category == WAIT:
                    if key not in open_ids and id(way) not in open_ids or spot(asked_line) in state.shielded:
                        continue
                    refuse(c, line, f"This can wait before an open question is met (line {asked_line.number}), and "
                                    "what other work did while it waited could not be told apart from what has to be "
                                    "put back.", "Ask the question first, then do the waiting.")
                does = "runs a verb that isn't known here" if id(line) in unknown else OUTWARD[category]
                refuse(c, line, f"This {does} before an open question is met (line "
                                f"{asked_line.number}), and that could not be put back.",
                       "Ask the question first, and do this after it.")


def may_set_off(c, state, unit):
    """Whether carrying this sentence out could set off a reaction."""
    if state.calls.get(id(unit)):
        return True
    quiet = {"SNoop", "SMayFail", "SOutput"} | (set() if c.nonlocal_reactions else {"SCreate"})
    waiting = [unit.sym]
    while waiting:
        step = waiting.pop()
        kind = type(step).__name__
        if kind == "SSeq":
            waiting.extend(step.steps)
        elif kind == "SAssign" and step.target_kind == "var" and not c.nonlocal_reactions:
            continue
        elif kind not in quiet:
            return True
    return False


def finish(c):
    state = getattr(c, "undecided", None)
    if state is None or all(q.decided for q in state.questions):
        return
    from . import _ways

    _ways.finish(c, state)
    asking_ids = who_asks(c, state)
    refuse_hypotheticals(c, state, asking_ids)
    refuse_private(c, state, asking_ids)
    refuse_never_fails(c, state)
    refuse_apart(c, state)
    reactions = [effects for _, effects in c.reaction_effects] + list(c.keeper_effects) + list(c.settled_effects)
    asking_lines = {id(owner.line) for owner in state.owners.values()
                    if getattr(owner, "verb", None) in REACTION_STAND_INS and id(owner) in asking_ids}

    def asks(effects):
        return id(effects) in asking_ids or id(getattr(effects, "line", None)) in asking_lines

    reacting = bool(asking_lines) or any(map(asks, reactions))
    for effects in reactions:
        if asks(effects) and getattr(effects, "waiting_line", None) is not None:
            refuse(c, effects.waiting_line, "This reaction waits and could meet an open question, and what others "
                                            "did while it waited could not be told apart from what has to be put "
                                            "back.", "Ask in a reaction that does not wait, then do the waiting.")
    for unit in state.units:
        if unit.until and id(unit) in asking_ids:
            refuse(c, unit.line, *ASKED_MEANWHILE)
    open_ids = who_asks(c, state, shielding=True)
    for key in list(state.owners):
        for way in c.passed_verbs.ways_run(c, state.owners[key]):
            if key in asking_ids or id(way) in asking_ids:
                check_order(c, state, key, way, asking_ids, open_ids)
    if asking_ids:
        for effects in reactions:
            found = set(outward_direct(effects))
            for proc, line in getattr(effects, "called_procs", ()):
                found.update(outward(c.passed_verbs.version(proc, line)))
            for workout, _ in getattr(effects, "called_workouts", ()):
                found.update(outward(workout))
            if found:
                line = getattr(effects, "line", None) or next(iter(effects.direct_effects.values()), None)
                category = sorted(found)[0]
                if line is not None:
                    refuse(c, line, f"This reaction {OUTWARD[category]} and could be set off before an open "
                                    "question is met, and that could not be put back.",
                           "Do it in a sentence of its own, after the question has been asked.")
    from .prover import SIf, SSeq, rename_sym_roles

    putting_back = {}
    for at, unit in enumerate(state.units):
        if unit.until or not (id(unit) in asking_ids or reacting and may_set_off(c, state, unit)):
            continue
        if unit.names:
            name = sorted(unit.names)[0]
            refuse(c, unit.line, f'This sentence names "{name}" but may be put back while a question is open, so '
                                 "later sentences could not rely on the name.",
                   f'Say the value where it is needed, without "{unit.line.text.split()[0]}", or do this inside a '
                   "verb and call the verb in a sentence of its own.", teach="held")
        meanwhile = tuple(
            rename_sym_roles(getattr(step, "sym", None),
                             {phrase: f"\0open {at} {number} {phrase}" for phrase in q.until.names})
            for number, q in enumerate(state.questions) if q.until is not None for step in q.until.steps)
        inside = SSeq(unit.sym.steps)
        branch = ((unsettled(f"\0meanwhile {at}", f"putting back of line {unit.line.number}"), meanwhile),)
        putting_back[unit] = SIf(branch, (inside,), unit.line)
    spread_marks(c, state)
    for unit, step in putting_back.items():
        object.__setattr__(unit.sym, "steps", (step,))


def refuse_hypotheticals(c, state, asking_ids):
    for block, target, line in state.hypothetical:
        if target is None or met_by(c, target, line, asking_ids):
            refuse(c, line, f'Inside "{block.kind_label}" nothing is real, but the steps for an open question would '
                            "act on the real world, so this cannot wait for a decision there.",
                   "Decide the question, or ask it outside the block.")


def refuse_private(c, state, asking_ids):
    for target, line in state.private_calls:
        if met_by(c, target, line, asking_ids):
            refuse(c, line, "Whether this is used depends on private information, and the steps for an open question "
                            "would reveal it.", "Do this whatever the private value is, or decide the question.")


def refuse_apart(c, state):
    """Work that goes on by itself is part of no sentence that could be put back."""
    ids = who_asks(c, state, shielding=True)
    for target, line in state.apart:
        if spot(line) not in state.shielded and (target is None or met_by(c, target, line, ids)):
            refuse(c, line, 'This can meet an open question in work that goes on by itself, such as "Meanwhile:", and '
                            "then there is no sentence to put back.",
                   'Ask it in a sentence of the program, or catch it: "If that fails because of an open question:".')


def refuse_never_fails(c, state):
    ids = who_asks(c, state, shielding=True)
    for key in ids:
        found = state.owners.get(key)
        line = getattr(found, "never_fails_line", None)
        if line is not None:
            refuse(c, line, "This can meet an open question, so it cannot be promised never to fail.",
                   'Decide the question, or catch it: "If that fails because of an open question:".')


def left_to_steps(c):
    """Whether calling this verb can end in the steps under "Until decided", which its promises don't cover."""
    state = getattr(c, "undecided", None)
    if state is None or all(q.decided for q in state.questions):
        return lambda proc: False
    ids = who_asks(c, state, shielding=True)
    return lambda proc: any(id(one) in ids for one in (*targets(proc), *c.passed_verbs.versions(proc)))


def outward_direct(effects):
    return [category for category in OUTWARD if category in getattr(effects, "direct_effects", {})]


def at_event(world, error):
    met = getattr(error, "undecided", None)
    if met is None:
        return False
    question, until, view = met
    from .runtime import Env, _EndProgram

    referred(world, error, question, view)

    inner = Env(world.globals)
    inner.vars.update(view)
    restore = world.snapshot(world.globals)
    try:
        for step in until.steps:
            step(inner)
        if world.settlers or world.keepers:
            world.changed = True
            world.settle()
    except _EndProgram:
        world.ended = True
    except BaseException:
        restore()
        raise
    return True


def fails_with(source, folder, name, read, answers, line):
    from .compiler import Compiler, no_digit_limit

    try:
        with no_digit_limit():
            trial = Compiler(folder, name, read)
            trial.assumed_answers = answers
            steps = trial.program(trial.read_main(source))
        trial.check_promises(steps)
    except EnglishError as error:
        return error.line is not None and line is not None and error.line.number == line.number
    return False


def explain(error, c, source, folder, name, read):
    state = getattr(c, "undecided", None)
    if state is None or error.line is None:
        return
    notes = []
    for question in [q for q in state.questions if not q.decided and not q.how][:4]:
        yes, no = (fails_with(source, folder, name, read, {question.words: answer}, error.line)
                   for answer in (True, False))
        if yes != no:
            notes.append(f"This breaks if the answer to whether {question.said} is {'yes' if yes else 'no'}.")
    if notes:
        error.hint = " ".join([*notes, error.hint or ""]).strip()
