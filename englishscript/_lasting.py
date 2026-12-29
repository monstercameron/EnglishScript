"""Reactions to how long something has lasted ("Whenever Smaug has been asleep for 5 seconds:"), and reactions
carried out only once (", only the first time")."""

from . import _running_place
from .runtime import Pause, Strands

USAGE = 'For example: "Whenever Smaug has been asleep for 5 seconds:".'


def begins(s):
    """Eats "has" of "has been". "been" is left where "becomes" would stand."""
    if s.at_words("has", "not", "been"):
        s.fail('"has not been" can be read two ways: it stopped being so for that long, or it never was so for that long.',
               s.peek(), hint='Name the opposite, as in "A dragon is asleep when it is not awake.", and write '
               '"Whenever Smaug has been asleep for 5 seconds:".', teach="reaction_form")
    if not s.at_words("has", "been"):
        return False
    s.next()
    return True


def length(c, s, word, momentary):
    """After "has been <adjective>": "for <time>"."""
    if momentary:
        s.fail(f'"{word}" is over at once, so nothing is {word} for a time.', s.toks[s.i - 1],
               hint=f'Write "becomes {word}".', teach="reaction_form")
    if not s.eat_word("for"):
        s.fail(f'After "has been {word}" comes "for" and a time.', s.peek(),
               hint=f'{USAGE}\nTo react as soon as it is so, write "becomes {word}".', teach="reaction_form")
    time = c.time_expr(s, f"has been {word} for")
    if time.literal and time.fn(None) <= 0:
        s.fail_span("Something lasts for a time above 0.", time.span,
                    hint=f'To react as soon as it is so, write "becomes {word}".', teach="reaction_form")
    c.real_wait(s.line, time)
    return time


def check_triggers(s, start, triggers, in_component, named, route):
    if len(triggers) > 1:
        s.fail('"has been ... for ..." stands alone: with "or" it is not clear whether one time runs on into the other.',
               start, hint="Define one adjective that covers both, or write two reactions.", teach="reaction_form")
    if in_component or route or named:
        where = ('inside "Inside each ...:"' if in_component else "on a page's address" if route else
                 'on a reaction with "called"')
        s.fail(f'"has been ... for ..." can\'t be written {where}.', start, teach="reaction_form")


def refuse_stillness(s):
    s.fail('"has been ... for ..." already says how long, so it takes no "after ... of stillness".', s.toks[s.i - 1],
           teach="reaction_form")


class FirstTime:
    """Remembers, for each thing, that the reaction has been carried out. A time that is put back doesn't count."""

    def __init__(self, uid):
        self.rule = f"first:{uid}"

    def over(self, world, thing):
        return (self.rule, thing.serial) in world.past

    def mark(self, world, thing):
        world.past[self.rule, thing.serial] = True


def first_time(c, s, triggers, in_component, named):
    """"only the first time", or "only the first time for each <kind>"."""
    start = s.peek()
    for _ in range(4):
        s.next()
    if in_component or named:
        where = 'inside "Inside each ...:"' if in_component else 'on a reaction with "called"'
        s.fail(f'"only the first time" can\'t be written {where}.', start, teach="reaction_form")
    if s.at_words("for", "each"):
        for _ in range(2):
            s.next()
        tok = s.peek()
        K = c.read_kind(s)
        if any(thing is not None or kind.name != K.name for kind, thing, *_ in triggers):
            s.fail(f'"for each {K.word}" goes with a reaction to "{_article(K.word)}".', tok,
                   hint=f'For example: "Whenever {_article(K.word)} becomes ..., only the first time for each {K.word}:".',
                   teach="reaction_form")
    elif any(thing is None for _, thing, *_ in triggers):
        word = triggers[0][0].word
        s.fail(f'"only the first time" can be read two ways here: once for each {word}, or once in all.', start,
               hint=f'For once each, write "only the first time for each {word}". For once in all, name one {word}, or '
                    "keep an adjective that says it is done and test it underneath.", teach="reaction_form")
    elif len({thing for _, thing, *_ in triggers}) > 1:
        s.fail('"only the first time" can be read two ways here: once for each of them, or once in all.', start,
               hint="Write a reaction for each of them.", teach="reaction_form")
    return FirstTime(c.uid())


def refuse_stopping(s, start):
    s.fail('A reaction carried out "only the first time" has no earlier run to stop.', start,
           hint='Leave out "stopping any earlier run".', teach="reaction_form")


def _article(word):
    from .compiler import article
    return article(word)


def counter(uid, time, fits, first, stopping, line, said, carry):
    """What a change to the thing does: begin counting when it comes to fit, and give up the count when it stops."""

    def turned(world, thing, frame):
        now = world.noted(fits, thing)
        if world.hold is None:
            turn(world, thing, frame, now)
        else:
            world.hold.later.append(world.as_set_off(lambda: turn(world, thing, frame, now)))

    def turn(world, thing, frame, now):
        key = uid, thing.serial
        if not now:
            world.lasting.pop(key, None)
            if world.strands is not None:
                world.strands.wake_async()
            return
        count = world.lasting[key] = object()
        if first is not None and first.over(world, thing):
            return
        if world.strands is None:
            world.strands = Strands(world, False, True)
            world.strands.shared = True
        strands, began = world.strands, world.strands.now()
        run = {"strand": None, "running": True}

        def still():
            return world.lasting.get(key) is count and not thing.removed

        async def counting():
            length_ = time(frame)
            if length_ > 0:
                await Pause(("while", began + length_, still))
            if not still():
                if world.lasting.get(key) is count:
                    del world.lasting[key]
                return
            if not world.noted(fits, thing) or first is not None and first.over(world, thing):
                return
            if first is not None:
                first.mark(world, thing)
            if stopping:
                earlier = world.reaction_strands.get(key)
                if earlier is not None:
                    strands.abandon(earlier["strand"])
                world.reaction_strands[key] = run
            if world.trace is not None:
                world.traced(line, f"{thing.name} {said}")
            try:
                await carry(world, frame)
            finally:
                if world.reaction_strands.get(key) is run:
                    del world.reaction_strands[key]

        run["strand"] = strands.set_off(counting(), alone=False, detached=True, undoes=True)
        strands.wake_async()

    return turned


def changed(world, reaction, thing):
    with _running_place.at(world, getattr(reaction.effects, "home", None)):
        reaction.run(world, thing)


def follow(world):
    """Begin a count for what fits without having come to fit, such as a thing made so, and end one that has nothing left
    to count."""
    if world.hold is not None:
        return
    for reaction in list(world.reactions):
        if reaction.lasts is None:
            continue
        one = None if reaction.thing is None else world.named.get(reaction.thing)
        items = world.things.get(reaction.kind, ()) if reaction.thing is None else () if one is None else (one,)
        for thing in list(items):
            if not thing.removed and world.noted(reaction.test, thing) != ((reaction.lasts, thing.serial) in world.lasting):
                changed(world, reaction, thing)
