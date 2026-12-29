"""What to write instead of other words for doing things together, waiting and trying."""

import re

from .lexer import EnglishError, swap

OPENERS = {
    '"At the same time:"': (
        "do these together", "do these at the same time", "do together", "do all of these together", "together",
        "all together", "in parallel", "simultaneously", "concurrently", "all at once"),
    '"Meanwhile:"': ("in the background", "in background", "while that happens", "in the meantime"),
}
RACES = ("whichever finishes first", "whichever comes first", "whichever is first", "whichever ends first",
         "whoever finishes first", "race", "first of these")
AFTER_A_TRY = ("in any case", "in every case", "in all cases", "whatever happens", "no matter what", "always", "finally",
               "afterwards", "at the end", "regardless")
DONE = ("finished", "done", "over", "complete", "completed", "ready", "finish")


def _head(line):
    words = [token.low for token in line.tokens if token.kind not in ("END", "PUNCT")]
    return " ".join(words)


def opener(s):
    """(message, hint, rule, fix) for a block that opens with other words than its own, or None."""
    if s.line.terminator != ":":
        old = "whichever", "finishes", "first"
        return race_form(s, s.line.text[s.toks[0].col:s.toks[2].end]) if s.at_words(*old) else None
    said = _head(s.line)
    written = s.line.text.strip().rstrip(":")
    if said in RACES:
        return race_form(s, written)
    for right, others in OPENERS.items():
        if said in others:
            return f'No block opens with "{written}".', f"Write {right}.", "sentence_form", None
    if said in AFTER_A_TRY:
        return (f'No block opens with "{written}".', 'After a "Try:", what is done whether it failed or not goes under '
                                                     '"Either way:".', "try", None)
    return None


def reaction_hint(line, start):
    """The "Whenever" sentence for a block that opens with "Once ..." or "When ...", whose rest begins at `start`."""
    rest = line.text[start:].strip().rstrip(":").rstrip()
    if " becomes " not in rest and " has been " not in rest and " changes" not in rest:
        rest = rest.replace(" is ", " becomes ", 1)
    return f'Write "Whenever {rest}:". To react only the first time, write "Whenever {rest}, only the first time:".'


def lasting_opener(s):
    """The same for "After Smaug has been awake for 5 seconds:"."""
    if s.line.terminator == ":" and s.at_word("after") and any(
            a.is_word("has") and b.is_word("been") for a, b in zip(s.toks, s.toks[1:])):
        rest = s.line.text[s.toks[0].end:].strip().rstrip(":")
        return f'No sentence begins with "{s.toks[0].text}".', f'Write "Whenever {rest}:".', "reaction_form", None
    return None


def keep_form(c, s):
    """(message, hint, rule, fix) for "Keep Smaug awake.", which doesn't say when, or None."""
    named = c.match_words(s, c.names, 1) if s.at_word("keep") and s.line.terminator == "." else None
    if not named:
        return None
    last = 1 + named[1]
    adjective, end = s.peek(last), s.peek(last + 1)
    if end.kind != "END" or adjective.low not in c.kinds[c.names[named[0]][1]].adjectives:
        return None
    whose = s.line.text[s.peek(1).col:s.peek(last - 1).end]
    return ('"Keep" says when something is so, and it holds for the whole program.',
            f'At the left edge, write "Keep {whose} {adjective.text} when ...". To change it once, here, write '
            f'"Now {whose} is {adjective.text}."', "keep_form", None)


def keep_in_a_block(line):
    """What to write for a "Keep ... as ..." that stands inside a block."""
    hint = '"Keep" holds for the whole program, so it stands at the left edge, outside every block.'
    said = line.text.strip().rstrip(".")
    target, link, value = said.partition(" as ")
    if link:
        hint += f' To change it once, here, write "Set {target.partition(" ")[2]} to {value}."'
    return hint


def adjective_order(c, s, tok, kind):
    """(message, hint) for an adjective that this file defines further down, or in a circle, or None."""
    lines = getattr(c, "analogy_unit_lines", {}).get(c.unit, ())
    a_kind = c.describe(kind)
    form = re.compile(rf"{re.escape(a_kind)} (?:is (\w+) when (.*)|can be (\w+))", re.I)
    defined = {}
    for line in lines:
        found = form.match(line.text.strip()) if not line.indent else None
        if found:
            word, rest = (found[1] or found[3]).lower(), found[2] or ""
            defined.setdefault(word, (line.number, set(re.findall(r"\w+", rest.lower()))))
    here = next((word for word, (number, _) in defined.items() if number == s.line.number), None)
    word = tok.low
    if word not in defined or defined[word][0] < s.line.number:
        return None
    if word == here:
        return (f'"{tok.text}" can\'t be worked out from itself.',
                f'Say what makes {a_kind} {word} without the word "{word}".')
    seen, waiting = set(), [word]
    while waiting:
        at = waiting.pop()
        if at not in seen:
            seen.add(at)
            waiting += defined[at][1] & defined.keys()
    if here in seen:
        return (f'"{here.capitalize()}" is worked out from "{word}" here, and "{word}", on line {defined[word][0]}, '
                f'leads back to "{here}", so neither can be worked out first.',
                f'Say what makes {a_kind} {word} without the word "{here}", or the other way round.')
    return (f'"{tok.text}" is defined further down, on line {defined[word][0]}.',
            "Move that sentence above this one.")


def imagined_first(s):
    """Refuse "Suppose Smaug is awake:", which puts what is imagined on the opening line."""
    said = s.line.text[s.peek().col:].strip().rstrip(":").rstrip()
    subject, link, state = said.partition(" is ")
    if link:
        imagined = f"Set {subject} to {state}." if "'s " in subject else f"Now {said}."
    else:
        imagined = "..."
    s.fail('"Suppose:" opens a block, and what is imagined goes under it.', s.peek(),
           hint=f'Write it as the first sentence of the block:\n    Suppose:\n      {imagined}', teach="counterfactual")


def race_form(s, written):
    """The same for a block whose first sentence to succeed wins."""
    block = s.line.terminator == ":"
    return (f'No block opens with "{written}". The first sentence to succeed wins, and one that fails is out.',
            'Write "Whichever succeeds first:". To take the first result even if it is a failure, catch the failure in '
            "each sentence:\n    Whichever succeeds first:\n      Try:\n        ...\n      If that fails, ...\n"
            "      Try:\n        ...\n      If that fails, ...",
            "sentence_form", swap(s.line, s.toks[0].col, s.toks[-1].col, "Whichever succeeds first") if block else None)


def after_a_try(line):
    """The hint for a block after a "Try:" that means "Either way:", or None."""
    if line.terminator == ":" and _head(line) in AFTER_A_TRY:
        return f'Write "Either way:" instead of "{line.text.strip()}".'
    return None


def wait_form(s):
    """Refuse other ways to say how long, or for what, to wait."""
    ahead = 1 if s.at_word("for") else 0
    if s.peek(ahead).kind == "END":
        s.fail("This doesn't say how long to wait, or for what.", s.peek(),
               hint='For example: "Wait for 3 seconds." or "Wait until Smaug is awake."', teach="wait_form")
    if any(s.peek(ahead).is_word(first) and s.peek(ahead + 1).is_word(second) for first, second in (("up", "to"), ("at", "most"))):
        s.fail('"Wait" has no limit of its own.', s.peek(),
               hint='Put the wait in a block with a time limit:\n    Try within 5 seconds:\n      Wait until ...\n'
                    "    If that fails because of a timeout:\n      ...", teach="try")


def time_to_wait(c, s):
    """The length of time in "Wait for <time>."."""
    start = s.peek()
    with_for = s.eat_word("for")
    try:
        value = c.time_expr(s, "Wait for")
    except EnglishError:
        _wait_for_something(s, start)
        raise
    if s.at_word("to"):
        _wait_for_something(s, start)
    if not with_for:
        s.fail('A wait says "for" before the time.', start, hint=f'Write "Wait for {value.text}."',
               teach="wait_form", fix=swap(s.line, start.col, start.col, "for "))
    return value


def _wait_for_something(s, start):
    """Refuse "Wait for Smaug to wake up."."""
    if start.is_word("for") and any(token.is_word("to") and not before.is_word("rounded", "raised")
                                    for before, token in zip(s.toks, s.toks[1:])):
        named = s.toks[-2 if s.toks[-1].kind == "END" else -1].is_word("finish", "end", "stop")
        s.fail('"Wait for ... to ..." isn\'t a sentence. A wait for something says what is true when it is over.', start,
               hint='For work with a name, put the name in quotes: "Wait for "the lullaby" to finish."' if named else
               'For example: "Wait until Smaug is awake."', teach="time")


def not_a_time_to_wait(c, s, value):
    """Refuse "Wait for 3." and "Wait for Nib."."""
    if value.literal and c.base_prim(value.type) == "number":
        unit = "second" if value.fn(None) == 1 else "seconds"
        s.fail_span(f'"Wait for {value.text}." doesn\'t say {value.text} of what.', value.span,
                    hint=f'Write the unit too: "Wait for {value.text} {unit}."', teach="time")
    kind = c.kinds.get(value.type.removesuffix("?")) if isinstance(value.type, str) else None
    if kind is not None:
        state = f"{value.text} is {next(iter(kind.adjectives))}" if kind.adjectives else "Smaug is awake"
        s.fail_span(f"{value.text[:1].upper()}{value.text[1:]} is {c.describe(value.type)}, not a length of time.", value.span,
                    hint=f'To wait until something is true, write it out, as in "Wait until {state}." '
                         'To wait for a while, say how long: "Wait for 3 seconds."', teach="time")


def wait_for_work(s):
    """Refuse "Wait until all are finished.", which names no condition."""
    words = [token for token in s.toks[s.i:] if token.kind == "WORD"]
    if len(words) > 1 and words[0].is_word("all", "everything", "everyone", "both", "they") and words[-1].is_word(*DONE):
        s.fail(f'"{s.line.text[words[0].col:words[-1].end]}" isn\'t a condition.', words[0],
               hint='The sentence after "At the same time:" starts only when everything in that block has finished, so it '
                    'needs no wait. For work that goes on by itself, give it a name, as in "Meanwhile, as "the lullaby":", '
                    'and write "Wait for "the lullaby" to finish.".', teach="strands")


def try_form(s):
    """Refuse other ways to say how often, or for how long, to try."""
    if s.at_word("for"):
        rest = s.line.text[s.peek().end:].strip().rstrip(":")
        rest = rest.removeprefix("up to ").removeprefix("at most ")
        s.fail('A time limit follows "Try within".', s.peek(), hint=f'Write "Try within {rest}:".', teach="try")
    if s.peek().kind == "NUMBER" and s.peek(1).is_word("times", "time"):
        s.fail('How often to try follows "Try up to".', s.peek(), hint=f'Write "Try up to {s.peek().text} times:".', teach="try")


def reason_in_quotes(s, start):
    """How to write the words from `start` to the end of the sentence as a reason."""
    said = s.line.text[start:].strip().rstrip(".")
    return None if '"' in said or len(said.split()) < 3 else f'Put the reason in quotes: "{said}".'
