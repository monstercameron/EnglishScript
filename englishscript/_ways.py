"""Undecided ways of working something out: every way is tried, and only a disagreement waits."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace

from . import _undecided as undecided
from ._marks import CLEAN, used
from .lexer import EnglishError, Line, Token

HEADER = ("it", "is", "undecided", "how", "to", "work", "out", "the")
UNTIL = "Until decided, if they disagree:"
PICKED = ("worked", "out", "by")
BOUND = 64
CHOOSING = ContextVar("englishscript_choosing", default=None)
FORM = 'Write each way as "By <name>, use <value>." or as "By <name>:" with its steps under it.'
PROMISES = 'Above the ways, only "This value works only when ..." and "By the end, ..." can be promised.'


def is_header(line):
    return bool(line.tokens) and line.tokens[0].is_word("it") and undecided.words_of(line.tokens)[:8] == HEADER


def is_pick(line):
    words = undecided.words_of(line.tokens)
    return words[:4] == undecided.DECIDED and picked_at(words[4:]) is not None


def picked_at(words):
    for at in range(1, len(words) - 2):
        if words[at:at + 3] == PICKED and words[at - 1] in ("is", "are"):
            return at
    return None


def is_promise(line):
    words = undecided.words_of(line.tokens)
    return line.terminator != ":" and way_name(line)[0] is None and (
        words[:3] == ("by", "the", "end") or words[:5] == ("this", "value", "works", "only", "when"))


def way_lines(line):
    children = list(line.children)
    while children and is_promise(children[0]):
        del children[0]
    return children


def way_name(line):
    words = undecided.words_of(line.tokens)
    if words[:1] != ("by",):
        return None, 0
    if line.terminator == ":":
        return " ".join(words[1:]), len(line.tokens)
    for at, token in enumerate(line.tokens):
        if token.kind == "PUNCT" and token.text == ",":
            after = line.tokens[at + 1:at + 2]
            if after and after[0].is_word("use"):
                return " ".join(words[1:at]), at + 2
    return None, 0


def title_words(line):
    words = undecided.words_of(line.tokens)[7:]
    if "(" not in words or ")" not in words:
        return None, None
    return words[1:words.index("(")], words[words.index(")") + 1:]


def said_of(line):
    start = line.tokens[7].col
    text = line.text.rstrip()[start:-1]
    opening, closing = text.find(" ("), text.find(")")
    return text if opening < 0 else text[:opening] + text[closing + 1:]


def prepare(c, state, lines):
    for line in lines:
        if not is_header(line):
            continue
        name, roles = title_words(line)
        if not name:
            undecided.refuse(c, line, 'Write "It is undecided how to work out the <name> (<type>) of a <kind>:" '
                                      "with the ways under it.")
        names = []
        for child in way_lines(line):
            if is_promise(child):
                undecided.refuse(c, child, "Promises go above the ways.")
            way = way_name(child)[0]
            if not way:
                words = undecided.words_of(child.tokens)
                undecided.refuse(c, child, PROMISES if words[:1] in (("this",), ("on",), ("each",)) else FORM)
            if way in names:
                undecided.refuse(c, child, f'Two ways are called "{way}".', "Give each way its own name.")
            names.append(way)
        if len(names) < 2:
            undecided.refuse(c, line, "An undecided way of working something out needs at least two ways under it.",
                             FORM)
        question = undecided.Question(("how", *name), said_of(line), line, c.unit, how=True, ways=tuple(names),
                                      name=name, roles=roles, slot=f"\0undecided {len(state.questions)}")
        state.questions.append(question)
        state.hows[id(line)] = question
    for line in lines:
        if is_pick(line):
            pick(c, state, line)


def pick(c, state, line):
    words = undecided.words_of(line.tokens)[4:]
    at = picked_at(words)
    subject, way = words[:at - 1], " ".join(words[at + 3:])
    asked = [q for q in state.questions if q.how and undecided.visible(c, q)]
    if not asked:
        return
    found = next((q for q in asked if subject in (("the", *q.name), ("the", *q.name, *q.roles))), None)
    if found is None or found.unit is not c.unit:
        lines = " or ".join(f'"It is decided that {q.said} {verb_of(q)} worked out by {q.ways[0]}."' for q in asked)
        undecided.refuse(c, line, "Nothing undecided here goes by that name. In the file that asks, write "
                                  f"{lines}")
    if way not in found.ways:
        undecided.refuse(c, line, f'There is no way called "{way}" for {found.said}. The ways are: '
                                  f"{', '.join(found.ways)}.")
    if found.chosen is not None:
        undecided.refuse(c, line, f"This question is decided twice: on line {found.pick.number} and on line "
                                  f"{line.number}.", "Keep one of the two.")
    found.chosen = found.ways.index(way)
    found.decided = True
    found.pick = line


def verb_of(question):
    return "are" if question.name[-1].endswith("s") else "is"


def declaration(c, state, lines, i):
    line = lines[i]
    question = state.hows.get(id(line))
    if question is None or c.scope is not c.globals:
        undecided.refuse(c, line, "A question is declared or decided at the top level.")
    until_line = lines[i + 1] if i + 1 < len(lines) else None
    text = until_line.text.strip() if until_line is not None else ""
    if text == undecided.UNTIL:
        undecided.refuse(c, until_line, f'After the ways to work something out, write "{UNTIL}".')
    if text != UNTIL:
        until_line = None
        if question.chosen is None:
            undecided.refuse(c, line, "An undecided question needs to say what happens meanwhile: write "
                                      f'"{UNTIL}" straight after this block.')
    elif not until_line.children:
        undecided.refuse(c, until_line, f'"{UNTIL}" needs the steps indented under it.')
    from .compiler import Sentence

    sentence = Sentence(line)
    sentence.i = 5
    c.define_workout(sentence)
    c.note(f"{question.title} has {len(question.ways)} ways" if question.chosen is None
           else f"{question.said} is worked out by {question.ways[question.chosen]}")
    if until_line is None:
        return i + 1
    roles = [(param.name, param.type) for param in question.workout.params]
    question.until = undecided.compile_until(c, state, until_line, roles)
    return i + 2


def answer_line(child, at):
    col = child.tokens[at - 1].col
    words = [Token("WORD", word, col) for word in ("The", "answer", "is")]
    return Line(child.number, child.text, child.indent, [*words, *child.tokens[at:]], ".", [], child.library,
                child.unit)


def ways(c, line, w, scope):
    from .compiler import Scope

    state = c.undecided
    question = state.hows[id(line)]
    question.workout = w
    bodies = []
    for child in c.parse_contracts(line.children, scope, w, is_workout=True):
        _, at = way_name(child)
        steps = child.children if child.terminator == ":" else [answer_line(child, at)]
        body = c.body_of(w, w.name, Scope(scope), steps)
        if not c.answers(body):
            undecided.refuse(c, child, "Every path through a way must end with an answer.")
        bodies.append(body)
    if question.chosen is None:
        undecided.record(c, state, state.asks, (line.number, 0, question.said, line))
        read = [(sort, w.summary) for sort in ("runs", "answer", "fails")]
        read += [("param", w.summary, param.name) for param in w.params]
        state.reasons.append(undecided.Reason(w, replace(used(w.summary), deps=frozenset(read)), line, question))
    assumed = getattr(c, "assumed_answers", None) or {}
    pick = question.chosen if question.chosen is not None else assumed.get(question.words)
    question.run = runner(c, question, w, bodies, line)
    if pick is None:
        w.open_ways = tuple((f"If the {' '.join(question.name)} is worked out by {name}",
                             tuple(getattr(st, "sym", None) for st in body), question.slot, index)
                            for index, (name, body) in enumerate(zip(question.ways, bodies)))
    step = dispatcher(c, question, bodies, pick)
    step.answers = step.leaves = True
    step.line = line
    return [step], tuple(getattr(st, "sym", None) for st in bodies[pick or 0])


def runner(c, question, w, bodies, line):
    run = c.run_block

    def way(index, env):
        from .compiler import _Answer

        try:
            run(bodies[index], env)
        except _Answer as answer:
            return answer.value
        raise EnglishError(f'"The {w.name}" finished without an answer.', line, stage="run", teach="answer_paths")

    return way


def dispatcher(c, question, bodies, pick):
    run = c.run_block
    params = lambda: [param.name for param in question.workout.params]

    def step(env):
        from .compiler import _Answer

        if pick is not None:
            run(bodies[pick], env)
            return
        choosing = CHOOSING.get()
        if choosing is not None:
            run(bodies[choosing.way(question, env)], env)
            return
        found = compare(question, env)
        if agreed(found):
            raise _Answer(found[0][1])
        first = found[0][2]
        if first is not None and all(problem is not None and problem.message == first.message
                                     for _, _, problem in found):
            raise first
        raise disagreement(question, {name: env.vars.get(name) for name in params()}, None,
                           {"reason": "the ways give different values: " + told(question, found),
                            "values": {way: shown(value, question) if problem is None else problem.message
                                       for way, value, problem in found}})

    return step


def compare(question, env):
    found = []
    for index, name in enumerate(question.ways):
        try:
            found.append((name, question.run(index, env), None))
        except EnglishError as error:
            found.append((name, None, error))
    return found


def agreed(found):
    return all(problem is None for _, _, problem in found) and all(value == found[0][1] for _, value, _ in found)


def shown(value, question):
    from ._question_cases import shown as written

    return written(value, question.workout.type)


def told(question, found):
    return ", ".join(f"by {name} {shown(value, question)}" if problem is None
                     else f"by {name} it fails ({problem.message.rstrip('.')})" for name, value, problem in found)


def disagreement(question, view, line, why):
    error = EnglishError(f"It is undecided {question.title}, and {why['reason']}.", line, stage="run",
                         recoverable=True, teach="undecided", problem=undecided.KIND)
    error.undecided = (question, question.until, view)
    error.why = why
    return error


class Choosing:
    def __init__(self, trail):
        self.trail = trail
        self.calls = []

    def way(self, question, env):
        self.calls.append((question, env))
        for found, index in self.trail:
            if found is question:
                return index
        self.trail.append([question, 0])
        return 0

    def picked(self):
        return " and ".join(f"by {question.ways[index]}" for question, index in self.trail)


@contextmanager
def forced(c, under):
    """Run with the way that a failing case was found under."""
    if under is None:
        yield
        return
    _, _, slot, index = under
    question = next(one for one in c.undecided.questions if one.slot == slot)
    token = CHOOSING.set(Choosing([[question, index]]))
    try:
        yield
    finally:
        CHOOSING.reset(token)


def every_way(inner, env, line):
    trail, calls, tried = [], [], []
    while True:
        choosing = Choosing(trail)
        token = CHOOSING.set(choosing)
        try:
            held, problem = inner(env), None
        except EnglishError as error:
            held, problem = None, error
        finally:
            CHOOSING.reset(token)
        if not choosing.calls and not tried:
            if problem is not None:
                raise problem
            return held
        calls.extend(choosing.calls)
        tried.append((choosing.picked(), held, problem, dict(map(tuple, trail))))
        while trail and trail[-1][1] == len(trail[-1][0].ways) - 1:
            trail.pop()
        if not trail:
            break
        if len(tried) >= BOUND:
            question, frame = calls[0]
            raise disagreement(question, roles_in(question, frame), line,
                               {"reason": f"there are more than {BOUND} combinations of ways to compare"})
        trail[-1][1] += 1
    outcomes = [(held, None if problem is None else problem.message) for _, held, problem, _ in tried]
    if all(outcome == outcomes[0] for outcome in outcomes):
        if tried[0][2] is not None:
            raise tried[0][2]
        return tried[0][1]
    question, others = responsible(calls, tried, outcomes)
    frame = next(frame for asked, frame in calls if asked is question)
    token = CHOOSING.set(Choosing([[other, index] for other, index in others.items()]))
    try:
        found = compare(question, frame)
    finally:
        CHOOSING.reset(token)
    holds = {way: ("yes" if held else "no") if problem is None else problem.message
             for way, held, problem, _ in tried}
    reason = "the condition on line {} comes out differently: {}".format(
        line.number, ", ".join(f"{said} {way}" for way, said in holds.items()))
    raise disagreement(question, roles_in(question, frame), line,
                       {"reason": reason, "holds": holds,
                        "values": {way: shown(value, question) if problem is None else problem.message
                                   for way, value, problem in found}})


def responsible(calls, tried, outcomes):
    for at, (_, _, _, one) in enumerate(tried):
        for later, (_, _, _, other) in enumerate(tried[at + 1:], at + 1):
            changed = [question for question in one if question in other and one[question] != other[question]]
            if len(changed) == 1 and outcomes[at] != outcomes[later]:
                return changed[0], {question: index for question, index in one.items() if question is not changed[0]}
    return calls[0][0], {}


def roles_in(question, frame):
    return {param.name: frame.vars.get(param.name) for param in question.workout.params}


@dataclass(eq=False)
class Decision:
    line: object
    protected: bool = False
    effects: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    owner: object = None
    marks: object = CLEAN


class Deciding:
    def __init__(self, c, line):
        self.c = c
        self.state = getattr(c, "undecided", None)
        self.line = line
        self.found = Decision(line) if self.state is not None and self.state.hows else None

    def __enter__(self):
        if self.found is not None:
            self.state.deciding.append(self.found)
        return self

    def __exit__(self, *problem):
        if self.found is not None:
            self.state.deciding.pop()

    def wrap(self, result):
        if self.found is None or result.fn is None:
            return result
        self.found.protected = bool(result.protected)
        self.found.owner, self.found.marks = undecided.owner(self.c, self.state), result.marks
        self.state.decisions.append(self.found)
        inner, line = result.fn, self.line

        def held(env):
            if CHOOSING.get() is not None:
                return inner(env)
            return every_way(inner, env, line)

        result.fn = held
        return result


def reaches(found, ids):
    seen, waiting = set(), [found]
    while waiting:
        used = waiting.pop()
        for one in undecided.targets(used):
            if id(one) in ids:
                return True
            if id(one) not in seen:
                seen.add(id(one))
    return False


def impure(found):
    return bool(getattr(found, "actual_effects", None) or getattr(found, "direct_effects", None)
                or getattr(found, "actual_reads_external", None) or getattr(found, "direct_reads_external", None))


def finish(c, state):
    opened = [q for q in state.questions if q.how and not q.decided and q.workout is not None]
    if not opened:
        return
    ids =undecided.who_asks(c, state, among={q.said for q in opened})
    for question in opened:
        w = question.workout
        if impure(w) or w.returns_protected:
            what = "private information" if w.returns_protected else "anything outside the program"
            undecided.refuse(c, question.line, f"Every way is tried, so none may use {what}, such as a file, the web, "
                                               "a model or chance." if not w.returns_protected else
                             "The ways may not read private information: whether they disagree would reveal it.")
        if w.protected_oracle or w.private_promise:
            undecided.refuse(c, w.pre_line or w.post_line, "While the ways are undecided, a promise about them "
                                                           "may not read private information.")
        for _, target, info, line, _ in c.privacy_call_sites:
            if target is w and any(item[0] for item in info.values()):
                undecided.refuse(c, line, f"Private information is given to {question.said}, and whether its ways "
                                          "disagree would reveal it.")
    for decision in state.decisions:
        if not any(reaches(callee, ids) for callee in decision.calls):
            continue
        if decision.effects or any(impure(callee) for callee in decision.calls):
            undecided.refuse(c, decision.line, "This condition is tried once for each way, so it may not use a file, "
                                               "the web, a model or chance.", "Work that out in an earlier sentence.")
        if decision.protected:
            undecided.refuse(c, decision.line, "This condition is private, and whether the ways disagree about it "
                                               "would reveal it.")
    for effects in c.keeper_effects:
        if id(effects) in ids:
            undecided.refuse(c, effects.line or opened[0].line, "This keeps something in step with a value that "
                                                               "depends on what is undecided.",
                             'Set it with an "If" inside an action instead.')
    for _, effects, adjectives in c.reaction_integrity_records:
        for adjective in adjectives:
            if adjective.effects is not None and id(adjective.effects) in ids:
                undecided.refuse(c, effects.line, f'This watches "{adjective.name}", which depends on what is '
                                                  "undecided, so it cannot tell when to react.",
                                 'Ask with an "If" inside an action instead.')
