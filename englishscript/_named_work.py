"""Work that goes on by itself under a name: Meanwhile, as "the lullaby": ... , Wait for "the lullaby" to finish.
and Stop "the lullaby"."""

from . import _policy_syntax
from .lexer import EnglishError


class Work:
    """One run of the work of a name."""

    def __init__(self, name):
        self.name, self.strand, self.finished, self.failure, self.earlier = name, None, False, None, None

    @property
    def running(self):
        return self.strand is not None and not self.strand.done


def works_of(world):
    if getattr(world, "named_works", None) is None:
        world.named_works = {}
    return world.named_works


def problem(message, line, hint=None):
    return EnglishError(message, line, stage="run", recoverable=True, teach="strand_place", hint=hint)


def started_here(s):
    return s.peek(1).is_punct(",") and s.peek(2).is_word("as")


def name_of(c, s):
    """(the name as a value, the name if it is written out)"""
    token = s.peek()
    if token.kind != "STRING":
        s.fail('The name of the work goes in quotes, as in "Meanwhile, as "the lullaby":".', token, teach="sentence_form")
    value = c.expr(s)
    if value.protected:
        s.fail_span("The name of work can't hold private data.", value.span, teach="privacy")
    return value, value.fn(None) if value.literal else None


def public_only(c, s, name, doing):
    _policy_syntax.check_pc_mutation(c, s, False, f'the work called "{name or "..."}"', verb_word=doing)


def header(c, s):
    """What follows "Meanwhile" and names its work."""
    s.next()
    s.next()
    value, name = name_of(c, s)
    public_only(c, s, name, "Starting")
    if name is None or name in c.named_works or c.loops or c.verb is not None:
        c.awaited_works.append((name, s.line))
    c.named_works.setdefault(name, s.line)
    c.work_starts.append((name, _place(c), c.verb))
    c.flow.may_fail()
    return value, name


def begin(world, name, line):
    """Room for a new run of the work called `name`."""
    works = works_of(world)
    earlier = works.get(name)
    if earlier is not None and earlier.running:
        raise problem(f'The work called "{name}" is still going on, so it can\'t be started again yet.', line,
                      f'First write "Stop "{name}"." or "Wait for "{name}" to finish.".')
    work = Work(name)
    work.earlier = earlier
    works[name] = work
    return work


def never_started(world, strand):
    """What started this strand is put back, so its name is what it was."""
    works = getattr(world, "named_works", None) or {}
    for name, work in list(works.items()):
        if work.strand is strand:
            if work.earlier is None:
                del works[name]
            else:
                works[name] = work.earlier


async def carried_out(work, body, frame):
    try:
        await body(frame)
    except EnglishError as error:
        work.failure = error
        raise
    work.finished = True


def found(world, name, line):
    work = works_of(world).get(name)
    if work is None:
        raise problem(f'The work called "{name}" has not been started.', line)
    return work


def holds_up(strand, current, seen=None):
    """Whether `strand` can't end before `current` goes on: it waits for it, in one step or more."""
    seen = set() if seen is None else seen
    if strand is current:
        return True
    if strand.done or strand.limits or strand.wait is None or id(strand) in seen:
        return False
    seen.add(id(strand))
    kind, on = strand.wait[0], strand.wait[1]
    if kind == "until" and getattr(on, "work", None) is not None:
        return holds_up(on.work.strand, current, seen)
    if kind == "join":
        return any(holds_up(child, current, seen) for child in on)
    if kind == "race":
        going = [child for child in on.strands if not child.done]
        return bool(going) and all(holds_up(child, current, seen) for child in going)
    return False


def contains(strand, current):
    """Whether `current` is part of this work, which waits for it."""
    if strand is current:
        return True
    kind = strand.wait[0] if strand.wait is not None else None
    children = strand.wait[1] if kind in ("join", "join_any") else strand.wait[1].strands if kind == "race" else ()
    return any(contains(child, current) for child in children)


def mentioned(c, s, doing):
    token = s.peek()
    value, name = name_of(c, s)
    if name is not None and name == c.this_work:
        if doing == "Stopping":
            s.fail(f'This is the work called "{name}". It ends itself with "Stop.".', token, teach="strand_place")
        s.fail(f'The work called "{name}" can\'t wait for itself to finish.', token, teach="strand_place")
    c.work_mentions.append((name, token, s, _place(c), c.verb))
    c.flow.may_fail()
    return value, name


def wait_for(c, s):
    """Wait for "<name>" to finish."""
    from .runtime import Pause

    line = s.line
    s.next()
    value, name = mentioned(c, s, "Waiting")
    s.expect_word("to", hint='For example: "Wait for "the lullaby" to finish."', teach="sentence_form")
    s.expect_word("finish", hint='For example: "Wait for "the lullaby" to finish."', teach="sentence_form")
    c.end(s)
    c.awaited_works.append((name, line))

    async def waiting(env):
        world = env.world
        world.keep_before_waiting(line)
        named = value.fn(env)
        work = found(world, named, line)
        if work.running:
            if not world.strands.current.limits and holds_up(work.strand, world.strands.current):
                raise problem(f'The work called "{named}" can\'t finish while this waits for it: each would wait for the other.',
                              line)

            def over():
                return not work.running
            over.work = work
            await Pause(("until", over, line))
        if work.failure is not None:
            raise problem(f'The work called "{named}" failed, so it didn\'t finish: {work.failure.message}', line)
        if not work.finished:
            raise problem(f'The work called "{named}" was stopped before it finished.', line)
    return waiting


def stop(c, s):
    """Stop "<name>"."""
    from .prover import SOpaque, SPause

    line = s.line
    s.next()
    value, name = mentioned(c, s, "Stopping")
    c.end(s)
    public_only(c, s, name, "Stopping")
    if c.counterfactual_stack:
        s.fail('Inside "Suppose:", nothing really happens, so work that is going on can\'t be stopped.', s.toks[0],
               hint="Leave it out, and write only what is different after it.", teach="strand_place")
    if c.trying or c.in_whichever:
        s.fail(f'"Stop" can\'t end other work inside {chr(34) + "Try" + chr(34) if c.trying else "a race"}: work that has '
               "been stopped can't be put back when this fails.", s.toks[0], hint="Stop it before or after the block.",
               teach="strand_place")
    c.affects("set", ("library", "work"))
    c.record_wait(line)
    c.forget_after_verb()
    c.work_stops[id(c.current_reaction_effects or c.verb)] = line

    def step(env):
        world = env.world
        named = value.fn(env)
        work = found(world, named, line)
        if not work.running:
            return
        if contains(work.strand, world.strands.current):
            raise problem(f'The work called "{named}" ends itself with "Stop.", not by its name.', line)
        world.strands.abandon(work.strand)

    step.line = line
    step.sym = SOpaque(f'"Stop" for work', line, loop=SPause('"Stop"', line, (), None, None))
    return step


def _refuse(c, error):
    if c.lint is None:
        raise error
    c.lint.add(error, "error")


def _error(message, line, token=None, hint=None, teach="strand_place"):
    start, width = (token.col, token.end - token.col) if token else (line.indent, max(1, len(line.text.strip())))
    return EnglishError(message, line, start, width, hint=hint, teach=teach)


def _place(c):
    stack = getattr(c, "location_stack", None)
    return stack[-1] if stack else None


def _check_places(c):
    """Refuse to wait for work that goes on in another place, which only that place can tell has ended."""
    from . import _locations

    if not getattr(c, "location_specs", None):
        return
    callers = _locations._called_from(c)

    def places(place, verb):
        return {place} if place else callers.get(_locations._spot(verb.line), {None}) if verb is not None and verb.line else {None}

    for name, token, s, place, verb in c.work_mentions:
        here = places(place, verb)
        there = set().union(*(places(*start[1:]) for start in c.work_starts if start[0] == name))
        if name is not None and here and there and None not in here | there and not here & there:
            _refuse(c, _error(f'The work called "{name}" goes on at the {min(there)}, so the {min(here)} can\'t tell when it ends.',
                              s.line, token, hint=f'Write this sentence on the {min(there)}.', teach="place_values"))


def check(c):
    """Refuse a name that no work has, and work stopped where stopping it may have to be put back."""
    from . import _private_flow

    for name, token, s, *_ in c.work_mentions:
        if name is not None and None not in c.named_works and name not in c.named_works:
            _refuse(c, _error(f'No work is called "{name}".', s.line, token,
                              hint=f'Name it where it starts: "Meanwhile, as "{name}":".'))
    _check_places(c)
    for attempt in c.attempts if c.work_stops else ():
        if attempt.question and not attempt.is_race:
            continue
        ran = _private_flow.reached(c, attempt.tried.changes, attempt.tried_calls)[1]
        line = next((c.work_stops[id(item)] for item in ran if id(item) in c.work_stops), None)
        if line is not None:
            _refuse(c, _error(f"This block may be put back, but line {line.number} stops other work, which can't be.",
                              attempt.line, hint="Stop it before or after the block."))


def _runs_of(c, name):
    return [line for each, lines in c.work_lines.items() if name is None or each in (None, name) for line in lines]


def check_private(c):
    """Refuse to wait for work whose length private data decides, or to start it again, which fails while it goes on."""
    for name, line in c.awaited_works:
        for start in _runs_of(c, name):
            inside = {id(each) for each in _all_lines(start)}
            why = next((moment.why for moment in c.timing.moments if moment.why and id(moment.line) in inside), None)
            if why is not None:
                _refuse(c, _error(f"This tells whether the work has ended, which would reveal private data: {why}.", line,
                                  teach="privacy"))
                break


def _all_lines(line):
    for child in line.children:
        yield child
        yield from _all_lines(child)
