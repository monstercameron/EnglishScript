"""The EnglishScript compiler.

One pass over the sentences does three jobs at once:

  * parses each sentence against the vocabulary defined so far,
  * checks it (every noun, pronoun, adjective and verb must resolve to exactly
    one meaning, and every value has a type),
  * and turns it into a Python closure.

Nothing runs until the whole program has compiled, so every "I can't read
this sentence" error is reported before the first line executes.

Along the way the compiler keeps notes on how it resolved anything the writer
left implicit ("its" -> the dragon). `--explain` prints those notes.

Types are plain strings: "number", "money", "text", "percent", "yes or no",
the name of a kind, "list of <one of those>", or any of those followed by "?"
for a value that may be nothing. The word `nothing` on its own has the type
"nothing", and a condition has the type "truth", which cannot be stored.

A `Try:` block undoes what it changed when a problem arises. Problems that may
be recovered from are raised as `EnglishError(..., recoverable=True)`; faults in
the program itself (an example that does not hold, a loop that runs away) are
not, and always end the program.
"""
from __future__ import annotations

import asyncio
import difflib
import importlib
import inspect
import itertools
import math
import os
import pkgutil
import re
import sys
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
from dataclasses import dataclass, field
from fractions import Fraction

from . import libraries
from .libraries import _web_syntax as web_syntax
from .imports import import_parts
from .prover import (
    SAbs, SAdj, SAnswer, SAsk, SAssign, SAugAssign, SBetween, SBin, SBool, SCall, SCmp, SConst, SCreate, SFail,
    SField, SIf, SIn, SIsKind, SIsNone, SJudge, SLoop, SLoopCtrl, SMinMax, SMutate, SNeg, SNoop, SNot, SOldField,
    SOldVar, SOpaque, SOrElse, SPromise, SRecord, SRecordCopy, SRemove, SReturn, SSeq, SSetAdj, STry, SUnknown,
    SVar, SWhether, SWorkout, Verifier,
)
from .lexer import (
    PROBLEM_KINDS, PROBLEM_NAMES, PROBLEMS_SET_ASIDE, QUESTION_WORDS, RULES, EnglishError, Token, chapter_of, read_source, swap, tokenize,
)
from .runtime import (
    EMPTY_MAP, EMPTY_SET, RECURSION_LIMIT, ESMap, ESSet, Env, Example, HeldChanges, Limit, Pause, Race, Reaction,
    RecordValue, Strands, TaggedValue, Thing, World, _EndProgram, _NeedAnswer, _Signal, alive, chance_of, clamp_value,
    date_add_days, date_diff_days, date_weekday, expected, fmt, found_in, from_json_text, is_capital, is_small,
    no_digit_limit, parse_date, pattern_match, pattern_matches, pattern_replaced, power, read_file, read_image,
    read_match, read_model_reply, read_number, read_reply, remainder, rounded, said, shortened, split_lines,
    square_root, thing_state, to_json_text, today_date, unique_items, value_state, verdict_of, write_file,
)

BASE_TYPES = ("number", "money", "text", "percent")
POSSESSIVES = ("its", "their")
PRONOUNS = ("it", "they", "them")
PREPOSITIONS = {
    "with", "to", "from", "against", "for", "by", "on", "at", "into", "onto",
    "about", "over", "under", "as", "through", "toward", "towards", "upon",
}
ROLE_WORDS = PREPOSITIONS | {"of"}  # what may introduce a role of a worked-out value
BUILTIN_VERBS = (
    "let", "set", "add", "subtract", "multiply", "divide", "say", "if", "for",
    "repeat", "while", "there", "stop", "skip", "end",
)
KEYWORDS = PREPOSITIONS | set(BUILTIN_VERBS) | set(BASE_TYPES) | set(POSSESSIVES) | set(PRONOUNS) | {
    "a", "an", "the", "of", "is", "are", "not", "and", "or", "otherwise", "each",
    "be", "called", "whose", "when", "has", "never", "always", "than", "less",
    "more", "greater", "least", "most", "plus", "minus", "times", "divided",
    "divisible", "all", "example", "name", "nothing", "any", "else", "answer",
    "yes", "no", "now", "whether", "can", "in", "new", "remove", "ask", "write",
    "try", "fail", "reply", "problem", "list", "items", "use", "whenever", "becomes",
}
YES_NO = "yes or no"
SHARED = "\0choice"
LIST = "list of "
SET = "set of "
MAP = "map from "
MAP_SEP = "\0to\0"
DATE = "date"
LIST_PLURALS = {"numbers": "number", "money": "money", "text": "text", "percentages": "percent", "dates": "date"}
ASKABLE = ("text", "number", "money", "percent", YES_NO)
TOGETHER = ("at", "the", "same", "time")
TIME_UNITS = {
    "millisecond": Fraction(1, 1000), "milliseconds": Fraction(1, 1000),
    "second": 1, "seconds": 1, "minute": 60, "minutes": 60, "hour": 3600, "hours": 3600,
}
PROBLEM = "\0problem"  # the hidden variable that holds "the problem"
PROBLEM_ERROR = "\0problem error"  # ... and the EnglishError itself, for its kind and for "Fail again."
CHANCE = "\0chance"
MATCHER = "\0matcher"
# Words that start a sentence in other programming languages or in loose
# English, and what EnglishScript says instead (see Compiler.start_advice).
BORROWED = {
    **dict.fromkeys(("print", "println", "printf", "puts", "show", "display", "output", "echo", "log",
                     "tell", "console"), "say"),
    "else": "else",
    **dict.fromkeys(("elif", "elsif", "elseif"), "elif"),
    "return": "return",
    **dict.fromkeys(("delete", "destroy", "del", "free"), "remove"),
    **dict.fromkeys(("create", "make", "new"), "new"),
    **dict.fromkeys(("define", "def", "function", "func", "fn", "procedure", "method", "sub"), "define"),
    **dict.fromkeys(("var", "const", "constant", "final", "int", "float", "double", "string", "str",
                     "bool", "boolean", "auto", "dim"), "variable"),
    **dict.fromkeys(("increase", "increment", "inc"), "increase"),
    **dict.fromkeys(("decrease", "decrement", "dec"), "decrease"),
    **dict.fromkeys(("input", "read", "get", "prompt", "scan", "readline"), "ask"),
    **dict.fromkeys(("import", "include", "require", "using"), "use"),
    **dict.fromkeys(("loop", "foreach", "do"), "loop"),
    **dict.fromkeys(("endif", "endwhile", "endfor", "fi", "done", "wend"), "end"),
    "break": "break",
    **dict.fromkeys(("continue", "next"), "continue"),
    **dict.fromkeys(("exit", "quit"), "exit"),
}
ARTICLES_AT_START = ("the", "a", "an")
# Values from other languages, and what EnglishScript writes instead.
VALUE_WORDS = {
    "true": '"yes" for a yes-or-no value', "false": '"no" for a yes-or-no value',
    **dict.fromkeys(("null", "none", "nil", "undefined"), '"nothing" for a missing value'),
}
# What a reserved word already means, for a name that tries to use it.
def reserved_meaning(word):
    if word in BASE_TYPES:
        return "it is the name of a kind of value"
    if word in ("yes", "no"):
        return "it is a yes-or-no value"
    if word in ("a", "an", "the"):
        return "it is an article"
    if word in POSSESSIVES or word in PRONOUNS:
        return "it is a pronoun"
    if word in BUILTIN_VERBS or word in ("now", "remove", "ask", "write", "try", "fail", "use", "whenever"):
        return "it starts sentences of EnglishScript's own"
    if word in PREPOSITIONS:
        return "it links the roles of verbs"
    return "sentences are built with it"


# A word to use instead of a reserved one in a name, when one comes to mind.
INSTEAD = {
    "number": "count", "money": "cash", "text": "wording", "percent": "rate", "name": "title",
    "answer": "result", "problem": "trouble", "reply": "response", "list": "collection", "items": "pieces",
    "example": "sample", "new": "fresh", "end": "finish", "all": "whole", "each": "every", "nothing": "none",
}
# Words for comparing that EnglishScript writes another way, after "is".
BIGGER = ("bigger", "larger", "greater", "higher", "longer", "older", "heavier", "above", "over")
SMALLER = ("smaller", "lower", "fewer", "less", "shorter", "younger", "lighter", "below", "under")
# Words that may stand in front of a sentence in loose English, but add nothing.
FILLERS = ("please", "then", "next", "also", "so", "and", "just", "kindly", "finally", "first")
MATCH_WORDS = 12  # the most words a name may have and still be found
# Plurals not formed by the rule, for the hint that says how to state one.
IRREGULAR = {
    "mouse": "mice", "goose": "geese", "man": "men", "woman": "women", "child": "children", "person": "people",
    "foot": "feet", "tooth": "teeth", "ox": "oxen", "cactus": "cacti", "leaf": "leaves", "knife": "knives",
    "wife": "wives", "life": "lives", "wolf": "wolves", "half": "halves", "elf": "elves", "shelf": "shelves",
    "thief": "thieves", "calf": "calves", "loaf": "loaves", "potato": "potatoes", "hero": "heroes",
    "tomato": "tomatoes", "louse": "lice", "die": "dice", "fungus": "fungi", "criterion": "criteria",
}
LOOP_LIMIT = 1_000_000
CALL_LIMIT = 2_000
SYNTAX_MAJOR = 0
SYNTAX_MINOR = 1
WHENEVER_LINE = re.compile(r"^[ ]*whenever\b", re.I | re.M)  # a "Whenever" in a library's SOURCE
NONE = frozenset()
CASE_TYPES = ("text", "number", "money", "percent")  # what a case may test, besides a set of choices
PATTERN_COUNT = 10_000  # the most a counted piece of a pattern may count
TEXT_OF = ("length", "words", "lines", "letters")  # "the words of <text>", and the rest
PATTERN_WAYS = 100  # the most ways a search may follow at once: about 2 seconds for 100,000 characters
# The pieces of one character inside "looks like": the words, and the test of one character.
CHARACTERS = {
    "capital letter": is_capital, "small letter": is_small, "line break": "\n".__eq__,
    "quote mark": frozenset('"“”').__contains__, "letter": str.isalpha,
    "digit": frozenset("0123456789").__contains__, "space": frozenset(" \t").__contains__,
    "character": lambda char: True,
}


def article(word):
    return ("an " if word[0].lower() in "aeiou" else "a ") + word


def pluralize(word):
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    return word + "s"


def join_words(items, last="and"):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {last} " + items[-1]


def is_opt(type_):
    return type_.endswith("?")


def base(type_):
    return type_[:-1] if type_.endswith("?") else type_


def opt(type_):
    return type_ if type_.endswith("?") or type_ == "nothing" else type_ + "?"


def is_list(type_):
    return base(type_).startswith(LIST)


def item_type(type_):
    return base(type_)[len(LIST):]


def is_set(type_):
    return base(type_).startswith(SET)


def set_item_type(type_):
    return base(type_)[len(SET):]


def is_map(type_):
    return base(type_).startswith(MAP)


def make_map_type(key_type, val_type):
    return f"{MAP}{key_type}{MAP_SEP}{val_type}"


def map_types(type_):
    body = base(type_)[len(MAP):]
    key_t, val_t = body.split(MAP_SEP, 1)
    return key_t, val_t


def is_hashable_type(type_):
    if is_opt(type_) or is_list(type_) or is_set(type_) or is_map(type_):
        return False
    return type_ not in ("nothing", SHARED)


def where(line):
    """Where a definition was made, for messages: a line of the program, or a library."""
    if line.library:
        return f"in the {line.library} library"
    unit = getattr(line, "unit", None)
    if unit is not None and unit.kind == "chapter":
        return f"in {unit.title}, line {line.number}"
    return f"line {line.number}"


def block_span(lines):
    """(the first line's number, the last line's number) of a block and everything in it, or None."""
    if not lines:
        return None
    last = lines[-1]
    while getattr(last, "children", None):
        last = last.children[-1]
    return (lines[0].number, last.number)


def text_ways(text):
    """The most places inside a quoted text that a search can be at once: one for each start of the
    text that is also the end of what has been read, as in "aaa", where every start is."""
    border, depth = [0] * len(text), [0] * len(text)
    for k in range(1, len(text)):
        b = border[k - 1]
        while b and text[k] != text[b]:
            b = border[b - 1]
        border[k] = b + 1 if text[k] == text[b] else b
    for k in range(1, len(text)):
        depth[k] = 1 + depth[border[k - 1]]
    return 1 + max(depth, default=0)


def full_stop(sentence):
    """End a suggested sentence with a period, unless it already ends with "..."."""
    return sentence if sentence.endswith("...") else sentence + "."


def cap(text):
    """Capitalise the first letter, for a message that opens with a quoted phrase."""
    return text[:1].upper() + text[1:]


# ---------------------------------------------------------------- spelling


def distance(a, b):
    """How many letters must change to turn one word into the other, without
    regard to capitals: a letter put in, taken out or replaced, or two
    neighbouring letters swapped, each count as one."""
    a, b = a.lower(), b.lower()
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 3  # more than any limit below
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            row[j] = min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[-2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def close_words(word, candidates):
    """The candidates spelt nearly like `word`: one letter off for a word of up to
    four letters, two for a longer one. In the candidates' order, without repeats."""
    if len(word) < 3:
        return []  # one change turns a word of one or two letters into almost any other
    limit = 1 if len(word) <= 4 else 2
    found, seen = [], set()
    for candidate in candidates:
        key = candidate.lower()
        if key in seen:
            continue
        seen.add(key)
        if 0 < distance(word, candidate) <= limit:
            found.append(candidate)
    return found


def some_of(words, near=None, most=8):
    """At most eight of `words`, without repeats; when there are more, the ones
    spelt most like `near`."""
    unique = list(dict.fromkeys(w for w in words if w))
    if len(unique) <= most:
        return unique
    if near is None:
        return unique[:most]
    ranked = sorted(unique, key=lambda w: (-difflib.SequenceMatcher(None, near.lower(), w.lower()).ratio(),
                                           unique.index(w)))
    keep = set(ranked[:most])
    return [w for w in unique if w in keep]


# ------------------------------------------------------------ leaving early


# _Signal (not an error: how Stop, Skip and The answer is leave a block) and
# _EndProgram live in runtime, because world.event must recognise the end.


class _StopVerb(_Signal):
    pass


class _StopLoop(_Signal):
    def __init__(self, loop):
        self.loop = loop


class _SkipRound(_Signal):
    def __init__(self, loop):
        self.loop = loop


class _Answer(_Signal):
    def __init__(self, value):
        self.value = value


# ---------------------------------------------------------------- libraries

DONE_BY_LIBRARY = ("is", "done", "by", "the", "library")
_MISMATCH = object()  # what from_library gives for a value of the wrong type


def call_library(lib, fn, world, roles):
    """Call a library's Python function. A problem it reports (EnglishError)
    and the signals for leaving early pass through; anything else it raises is
    a fault in the library, which ends the program."""
    try:
        return fn(world, **roles)
    except EnglishError as error:
        error.stage = "run"  # whatever the library wrote, it happened while running
        if error.problem is None and (error.key not in PROBLEM_KINDS or error.key == "fail"):
            error.problem = "library problem"
        raise
    except _Signal:
        raise
    except Exception as error:  # noqa: BLE001 - a library's own fault, reported in English
        raise EnglishError(
            f"The {lib} library failed: {type(error).__name__}: {error}", stage="run",
            hint=f"This is a fault in the {lib} library, not in your program.", teach="library_run",
        ) from None


# ------------------------------------------------------------ asking a model

MODEL_TRIES = 3  # a reply that can't be read is asked for again, being told why, up to two more times
MODEL_FAULT = "This is a fault in what is connected as the model, not in your program."


@contextmanager
def listener_errors():
    try:
        yield
    except EnglishError as error:
        error.stage = "run"
        if error.problem is None and error.key in ("fail", "sentence_form"):
            error.teach("bad_reply")
        elif error.problem is None and error.key not in PROBLEM_KINDS:
            error.problem = "bad reply"
        else:
            error.teach(error.key)
        raise
    except _Signal:
        raise
    except Exception as error:
        raise EnglishError(f"The model failed: {type(error).__name__}: {error}", stage="run", hint=MODEL_FAULT,
                           teach="model_fault") from None


def call_listener(fn, *args):
    with listener_errors():
        reply = fn(*args)
    if inspect.isawaitable(reply):
        if inspect.iscoroutine(reply):
            reply.close()
        raise EnglishError("A question asked in a reaction or a library's verb can't wait for its answer.",
                           stage="run", teach="strand_place",
                           hint='Ask it in a "Meanwhile:" block, or in a sentence of the program or of a verb.')
    return reply


def timed_call(fn, now, *args):
    """Call a listener, telling one that keeps times (models.Transcript) the time on the run's clock."""
    if getattr(fn, "timed", False):
        return fn(*args, clock=now)
    return fn(*args)


async def listened(fn, *args):
    """What a listener answers, waited for: other strands go on meanwhile."""
    with listener_errors():
        return await Pause(("ask", lambda now: timed_call(fn, now, *args)))


async def awaited(fn, env):
    """fn(env), waiting first for every answer it needs (runtime._NeedAnswer)."""
    world = env.world
    while True:
        world.awaiting = True
        try:
            return fn(env)
        except _NeedAnswer as need:
            fetch = need.fetch
        finally:
            world.awaiting = False
        await fetch()


async def strand_of(step, env):
    waits = getattr(step, "waits", None)
    if waits is None:
        step(env)
    else:
        await waits(env)


async def join(strands, works):
    """Carry out each work as a strand, in the order given, and wait for all of them. A problem in
    one abandons the rest, and is the problem of the whole."""
    current = strands.current
    children = []
    for work in works:
        child = strands.begin(work, alone=False)
        child.hold, child.limits = current.hold, list(current.limits)
        children.append(child)
    if not children:
        return
    await Pause(("join", children))
    failed = next((child for child in children if child.failure is not None), None)
    if failed is not None:
        for child in children:
            strands.abandon(child)
        raise failed.failure


async def racer(world, race, step, env):
    """One strand of "Whichever finishes first": if it finishes first, its held changes are applied,
    and the others are abandoned."""
    await strand_of(step, env)
    strands = world.strands
    strand = strands.current
    hold, strand.hold, world.hold = strand.hold, None, None
    if race.winner is not None:
        hold.put_outside()
        return
    hold.commit()
    race.winner = strand
    for other in race.strands:
        if other is not strand:
            strands.abandon(other)


async def round_of(body, env, loop):
    """One round of a loop that may wait: False once the loop is to stop."""
    try:
        await carry_out(body, env)
    except _SkipRound as signal:
        if signal.loop != loop:
            raise
    except _StopLoop as signal:
        if signal.loop != loop:
            raise
        return False
    return True


async def carry_out(steps, env):
    for step in steps:
        waits = getattr(step, "waits", None)
        if waits is None:
            step(env)
        else:
            await waits(env)


def may_wait(steps):
    return any(getattr(step, "waits", None) is not None for step in steps)


def asking(fn):
    """The waiting form of a sentence that may ask: carried out again once each answer has come."""
    fn.waits = lambda env: awaited(fn, env)
    return fn


def cannot_wait(env):
    raise EnglishError("This can't wait here: a reaction and a library's verb are carried out at once.",
                       stage="run", teach="strand_place",
                       hint='To start work that waits, put it in a "Meanwhile:" block.')


def no_model():
    return EnglishError("No model is listening.", stage="run", recoverable=True, teach="no_model",
                        hint='Connect one with "--model", or ask a person instead inside "If that fails:".')


def bad_judgement(wanted, result):
    gave = "nothing" if result is None else f'"{shortened(repr(result))}"'
    return EnglishError(f"The model's judgement could not be used: {wanted}, and it gave {gave}.", stage="run",
                        recoverable=True, teach="bad_reply")


class ModelRequest:
    def __init__(self, asked, about, shape):
        self.matcher = shape.get(MATCHER)
        self.shape = {key: value for key, value in shape.items() if key != MATCHER}
        self.key = ("model", asked, about, shape["type"], tuple(shape["choices"] or ()),
                    shape["items"], shape["optional"]) + ((self.matcher[2],) if self.matcher else ())
        self.complaint = None
        self.attempts = 0

    def arguments(self):
        self.attempts += 1
        return dict(self.shape, choices=list(self.shape["choices"]) if self.shape["choices"] else None), self.complaint

    def read(self, reply):
        if reply is None:
            raise EnglishError("The model gave no reply: it refused to answer, or its answer was cut short.",
                               stage="run", recoverable=True, teach="bad_reply")
        if not isinstance(reply, str):
            gave = {bool: "true or false", int: "a number", float: "a number", list: "a list",
                    dict: "a JSON object"}.get(type(reply), "something else")
            raise EnglishError(f"The model failed: it gave back {gave}, not text.",
                               stage="run", hint=MODEL_FAULT, teach="model_fault")
        if self.matcher and self.shape["type"] == "list":
            read, value = read_model_reply(reply, self.shape)
            if read:
                items = [read_match(item, False, *self.matcher[:2]) for item in value]
                wrong = next((item for item in items if not item[0]), None)
                read, value = (False, wrong[1]) if wrong else (True, tuple(item[1] for item in items))
        elif self.matcher:
            read, value = read_match(reply, self.shape["optional"], *self.matcher[:2])
        else:
            read, value = read_model_reply(reply, self.shape)
        if read:
            return True, value
        if self.attempts == MODEL_TRIES:
            raise EnglishError(f'The model\'s reply could not be read as {expected(self.shape)}: "{shortened(reply)}"',
                               stage="run", recoverable=True, teach="bad_reply")
        if self.matcher:
            self.complaint = f'I could not read "{shortened(value)}". It should look like {self.shape["pattern"]}.'
        else:
            self.complaint = (f'I could not read "{shortened(value)}": the reply has to be {expected(self.shape)}, '
                              "and nothing else.")
        return False, None


def ask_model(world, asked, about, shape):
    request = ModelRequest(asked, about, shape)
    if request.key in world.answers:
        return world.answers[request.key]
    if world.awaiting:
        raise _NeedAnswer(lambda: model_answer(world, request, asked, about))
    while True:
        fresh, complaint = request.arguments()
        read, value = request.read(call_listener(world.model, asked, about, fresh, complaint))
        if read:
            world.answers[request.key] = value
            return value


async def model_answer(world, request, asked, about):
    while True:
        fresh, complaint = request.arguments()
        reply = await listened(world.model, asked, about, fresh, complaint)
        read, value = request.read(reply)
        if read:
            world.answers[request.key] = value
            return


def person_reply(world, prompt):
    """A person's reply to `prompt`, or None once input has ended. While waiting is allowed, the
    reply is waited for, and kept for the sentence carried out again (World.given)."""
    if world.awaiting:
        key = ("ask", world.strands.current)
        if key in world.given:
            return world.given.pop(key)
        raise _NeedAnswer(lambda: person_answer(world, prompt, key))
    try:
        return world.ask(prompt)
    except EOFError:
        return None


async def person_answer(world, prompt, key):
    try:
        reply = await Pause(("ask", lambda now: world.ask(prompt)))
    except EOFError:
        reply = None
    world.given[key] = reply


def web_timeout(world):
    limit = 30.0
    if world.strands is not None and world.strands.current is not None:
        now = world.strands.now()
        deadlines = [item.deadline for item in world.strands.current.limits if item.deadline is not None]
        if deadlines:
            remaining = min(deadlines) - now
            if remaining <= 0:
                raise EnglishError("The request took too long.", stage="run", recoverable=True, problem="timeout",
                                   teach="timeout")
            limit = min(limit, remaining)
    return limit


def web_handler(world):
    handler = world.web
    if handler is None:
        raise EnglishError("The web is not open to this program.", stage="run", recoverable=True, problem="no web",
                           teach="no_web")
    from .libraries import web as web_lib
    if isinstance(handler, web_lib.WebTranscript):
        return web_lib.transcript_handler(handler)
    return handler


def web_call(world, method, url, body=None, content_type=None):
    handler = web_handler(world)
    if world.awaiting:
        key = ("web", world.strands.current)
        if key in world.given:
            reply = world.given.pop(key)
            if isinstance(reply, BaseException):
                raise reply
            return reply
        raise _NeedAnswer(lambda: web_answer(world, handler, method, url, body, content_type, key))
    timeout = web_timeout(world)
    reply = handler(method, url, body, content_type, timeout)
    if inspect.isawaitable(reply):
        if inspect.iscoroutine(reply):
            reply.close()
        raise EnglishError("A web request in a reaction or a library's verb can't wait for its answer.",
                           stage="run", teach="strand_place",
                           hint='Put it in a "Meanwhile:" block, or in a sentence of the program or of a verb.')
    if isinstance(reply, BaseException):
        raise reply
    return reply


async def web_answer(world, handler, method, url, body, content_type, key):
    timeout = web_timeout(world)

    def invoke(now):
        if getattr(handler, "timed", False):
            return handler(method, url, body, content_type, timeout, clock=now)
        if world.strands.loop is not None and not world.strands.simulated and getattr(handler, "blocking", False):
            return asyncio.to_thread(handler, method, url, body, content_type, timeout)
        return handler(method, url, body, content_type, timeout)

    reply = await Pause(("ask", invoke))
    world.given[key] = reply


def judge_request(asked, about, cset, scale=False):
    """One judgement, as the `judges` listener is given it (Program.run): a chance when
    `cset` is None; otherwise a verdict, or a grade when `scale` is true."""
    if cset is None:
        return {"question": asked, "state": about, "choices": None, "meanings": None, "scale": False}
    meanings = {display: cset.meanings[choice] for choice, display in zip(cset.choices, cset.displays)
                if choice in cset.meanings}
    return {"question": asked, "state": about, "choices": list(cset.displays), "meanings": meanings,
            "scale": bool(scale)}


def judge_key(request):
    """What a judgement is kept under in World.answers."""
    kind = "chance" if request["choices"] is None else "grade" if request["scale"] else "verdict"
    return ("judge", request["question"], request["state"], tuple(request["choices"] or ()),
            tuple(sorted((request["meanings"] or {}).items())), kind)


def fresh_request(request):
    """A copy for a listener, which may change what it is given."""
    return dict(request, choices=None if request["choices"] is None else list(request["choices"]),
                meanings=None if request["meanings"] is None else dict(request["meanings"]))


def judgement_of(result, request):
    """(the value, the likelihood of a verdict or grade) from what a judge gave for `request`,
    or a problem, "a bad reply", if it can't be used."""
    if request["choices"] is None:
        chance = chance_of(result)
        if chance is None:
            raise bad_judgement("a chance is a number from 0 to 1", result)
        return chance, None
    choices = request["choices"]
    chances = verdict_of(result, choices)
    if chances is None:
        raise bad_judgement(f"a verdict gives a chance from 0 to 1 to each of {join_words(choices)}, and to nothing "
                            "else", result)
    if request["scale"]:
        # A grade: the choices numbered 0, 1, 2 ... in the order written, the mean of those numbers
        # weighted by the chances, and the choice nearest it (a mean halfway goes to the higher one).
        total = sum(chances.values())
        if total == 0:
            raise bad_judgement("a grade needs a chance of more than 0 for at least one choice", result)
        mean = sum(number * chances[choice] for number, choice in enumerate(choices)) / total
        best = choices[min(len(choices) - 1, (mean + Fraction(1, 2)).__floor__())]
        return best, chances[best]
    best = choices[0]
    for choice in choices[1:]:
        if chances[choice] > chances[best]:  # a tie goes to the choice written first
            best = choice
    return best, chances[best]


def judges_answers(world, requests):
    """Put several judgements to world.judges at once: what it gave for each, in order."""
    return judged(call_listener(world.judges, [fresh_request(request) for request in requests]), requests)


def judged(results, requests):
    if not isinstance(results, (list, tuple)) or len(results) != len(requests):
        got = f"{len(results)} answers" if isinstance(results, (list, tuple)) else type(results).__name__
        raise EnglishError(f"The model failed: it was asked {len(requests)} questions at once and gave back {got}.",
                           stage="run", hint=MODEL_FAULT, teach="model_fault")
    return list(results)


def judgement_group(steps):
    """Consecutive judgements about one state (Compiler.group_judgements), as one step. With a
    `judges` listener, those not answered before in this run are put to it at once; otherwise
    each sentence is carried out by itself, in order. Either way, each gets the answer it
    would have got alone, and a problem is a problem at its own sentence, after the ones
    before it have kept their answers."""
    first = steps[0]

    def step(env):
        world = env.world
        if world.judges is None or getattr(world.judges, "sequential", False):
            for one in steps:
                one(env)
            return
        if world.trace is not None:
            world.traced(first.line)
        requests, failed = [], None
        for one in steps:
            try:
                requests.append(one.judging["prepare"](env))
            except EnglishError as error:
                if error.line is None:
                    error.line = one.line
                failed = error
                break
        keys = [judge_key(request) for request in requests]
        asking = [k for k, key in enumerate(keys) if key not in world.answers and key not in keys[:k]
                  and key not in world.given]
        given = {}
        if asking and world.awaiting:
            raise _NeedAnswer(lambda: group_answers(world, [requests[k] for k in asking], [keys[k] for k in asking],
                                                    [steps[k].line for k in asking]))
        if asking:
            try:
                given = dict(zip(asking, judges_answers(world, [requests[k] for k in asking])))
            except EnglishError as error:
                if error.line is None:
                    error.line = first.line
                raise
        for k, key in enumerate(keys):
            one = steps[k]
            if k and world.trace is not None:
                world.traced(one.line)
            if key not in world.answers and key in world.given:
                raise world.given.pop(key)
            if key not in world.answers:
                try:
                    world.answers[key] = judgement_of(given[k], requests[k])
                except EnglishError as error:
                    error.line = one.line
                    raise
            one.judging["finish"](env, world.answers[key])
        if failed is not None:
            if world.trace is not None and len(requests) > 0:
                world.traced(steps[len(requests)].line)
            raise failed
    step.line, step.answers, step.leaves, step.judging = first.line, False, False, None
    step.group = steps  # for tests and tools: the sentences put together
    step.sym = SSeq(tuple(getattr(one, "sym", None) for one in steps))
    if may_wait(steps):
        asking(step)
    return step


async def group_answers(world, requests, keys, lines):
    """The judgements of a group, put to world.judges at once and waited for. A judgement that
    can't be used is kept as its problem, raised when its own sentence is carried out again."""
    results = judged(await listened(world.judges, [fresh_request(request) for request in requests]), requests)
    for result, request, key, line in zip(results, requests, keys, lines):
        try:
            world.answers[key] = judgement_of(result, request)
        except EnglishError as error:
            error.line = line
            world.given[key] = error


def ask_judge(world, asked, about, cset, scale=False):
    """Ask for one judgement (World.judge, or else World.judges with one question; one of them
    is there). Returns (the value, the likelihood of a verdict or grade). The same judgement
    is asked for once in a run (World.answers)."""
    request = judge_request(asked, about, cset, scale)
    key = judge_key(request)
    if key in world.answers:
        return world.answers[key]
    if world.awaiting:
        raise _NeedAnswer(lambda: judge_answer(world, request, key, scale))
    if world.judge is not None and not (scale and world.judges is not None):
        fresh = fresh_request(request)
        result = call_listener(world.judge, fresh["question"], fresh["state"], fresh["choices"], fresh["meanings"])
    else:
        result = judges_answers(world, [request])[0]
    found = world.answers[key] = judgement_of(result, request)
    return found


async def judge_answer(world, request, key, scale):
    if world.judge is not None and not (scale and world.judges is not None):
        fresh = fresh_request(request)
        result = await listened(world.judge, fresh["question"], fresh["state"], fresh["choices"], fresh["meanings"])
    else:
        result = judged(await listened(world.judges, [fresh_request(request)]), [request])[0]
    world.answers[key] = judgement_of(result, request)


def from_library(value, type_, choice_sets=None):
    """A value a library gave back, as the language holds it, or _MISMATCH."""
    if value is None:
        return None if is_opt(type_) else _MISMATCH
    type_ = base(type_)
    if is_list(type_):
        if not isinstance(value, (tuple, list)):
            return _MISMATCH
        items = tuple(from_library(item, item_type(type_), choice_sets) for item in value)
        return _MISMATCH if any(item is _MISMATCH for item in items) else items
    if choice_sets and type_ in choice_sets:
        choices = choice_sets[type_]
        if isinstance(value, str) and value.lower() in choices.choices:
            return choices.displays[choices.choices.index(value.lower())]
        return _MISMATCH
    if type_ == "text":
        return value if isinstance(value, str) else _MISMATCH
    if type_ == YES_NO:
        return value if isinstance(value, bool) else _MISMATCH
    if type_ in ("number", "money", "percent"):
        if isinstance(value, bool):
            return _MISMATCH
        if isinstance(value, (int, Fraction)):
            return Fraction(value)
        if isinstance(value, float) and math.isfinite(value):
            return Fraction(repr(value))  # the shortest repr, so 0.1 is exactly 1/10
        return _MISMATCH
    # A kind: a thing of that kind that is still in the world.
    if isinstance(value, Thing) and value.kind == type_ and not value.removed:
        return value
    return _MISMATCH


# --------------------------------------------------------------- vocabulary


class Unit:
    """One file of a program: the program itself, a chapter, or a library.

    Every definition remembers the unit it was made in. A name can be said in
    a file if it was defined there, or in a unit the file uses directly that
    shares it (Compiler.can_see).
    """

    def __init__(self, kind, name=None, folder=None, path=None, file=None):
        self.kind = kind  # "program", "chapter" or "library"
        self.name = name  # "calendar", "roman numerals", "paint"; None for the program
        self.folder = Path(folder) if folder is not None else None  # where its chapters are looked for
        self.path = path  # the file, resolved, if there is one
        self.file = file  # how messages name its file: "almanac/calendar.english"
        self.shares = None  # None: everything it defines; otherwise the set of names it shares
        self.share_at = {}  # shared name -> (line, column, width), where it is listed
        self.uses = set()  # the units this file uses directly
        self.aliases = {}  # alias (lower case) -> Unit for "Use the <name> chapter as <Alias>."
        self.aliased = False
        self.used = {}  # what this file has said "Use" for -> the Line that says it
        self.used_at = None  # the first Line, in another file, that used it
        self.first = None  # its first sentence (the "shares" sentence must be it)
        Unit.made += 1
        self.number = Unit.made  # tells apart the private names of two files while running

    made = 0

    def shares_name(self, name):
        """Does this file share `name`? A file with no "shares" sentence shares everything."""
        return self.shares is None or name in self.shares

    def shared_list(self):
        """The names it shares, as they are written in its "shares" sentence."""
        return join_words(entry[3] for entry in self.share_at.values())

    @property
    def title(self):
        if self.kind == "chapter":
            return f"the {self.name} chapter"
        if self.kind == "library":
            return f"the {self.name} library"
        return "the program"

    def __repr__(self):
        return f"<{self.title}>"


class View(Mapping):
    """A registry as one file sees it.

    A name a file does not share is private to that file, and another file may
    give the same word a meaning of its own; so `all` keeps, for each key, every
    file's meaning, in the order made. Only what the file being compiled may say
    shows through, and the rules for names (Compiler.name_clash) make sure that
    at most one meaning of a key is ever in view in one file."""

    def __init__(self, visible, added=None, owner=None):
        self.all = {}  # key -> [value, ...]
        self.visible = visible  # (key, value) -> bool
        self.added = added  # called with each new key, to index its words
        # value -> (the file that made it, the name it is shared under, if it is)
        self.owner = owner or (lambda key, value: (value.unit, key))

    def _find(self, key):
        for value in self.all.get(key, ()):
            if self.visible(key, value):
                return value
        return _MISSING

    def __contains__(self, key):
        return self._find(key) is not _MISSING

    def __getitem__(self, key):
        value = self._find(key)
        if value is _MISSING:
            raise KeyError(key)
        return value

    def __iter__(self):
        return (key for key, values in list(self.all.items())
                if any(self.visible(key, value) for value in values))

    def __len__(self):
        return sum(1 for _ in self)

    def __setitem__(self, key, value):
        """Give `key` a meaning: in place of the one in view, if there is one."""
        values = self.all.get(key)
        if values is None:
            if self.added is not None:
                self.added(key, self)
            values = self.all[key] = []
        for k, old in enumerate(values):
            if self.visible(key, old):
                values[k] = value
                return
        values.append(value)

    def add(self, key, value):
        if key not in self.all and self.added is not None:
            self.added(key, self)
        self.all.setdefault(key, []).append(value)

    def anywhere(self, key):
        """Every file's meaning of `key`, in the order made."""
        return list(self.all.get(key, ()))

    def first(self, key):
        """The first meaning of `key` made in any file, or None."""
        values = self.all.get(key)
        return values[0] if values else None

    def elsewhere(self, key):
        """For a message about a key this file may not say: the meaning another file
        shares, if one does (another file's private one can never be said), or the first."""
        values = self.all.get(key, ())
        for value in values:
            owner, name = self.owner(key, value)
            if owner is None or owner.shares_name(name):
                return value
        return values[0] if values else None

    def every(self):
        """(key, value) for every meaning in every file."""
        return [(key, value) for key, values in self.all.items() for value in values]

    def clash(self, key, unit, shared_as=None):
        found = self._find(key)
        if found is not _MISSING:
            return found
        aliased_owners = set(unit.aliases.values()) if unit is not None else set()
        if unit is None or (not unit.aliased and unit.shares_name(shared_as or key)):
            for value in self.all.get(key, ()):
                owner, name = self.owner(key, value)
                if owner is not unit and owner not in aliased_owners and (
                        owner is None or (not owner.aliased and owner.shares_name(name))):
                    return value
        return None


_MISSING = object()


class Named(tuple):
    """What a thing's name stands for: (as written, its kind), with the file that
    made it and the key it is kept under while running (World.named)."""

    def __new__(cls, display, kind, unit=None, slot=None):
        entry = super().__new__(cls, (display, kind))
        entry.unit, entry.slot = unit, slot
        return entry


class NameSet(set):
    """A set of names whose words are indexed as they are added (see Compiler.defined_word)."""

    def __init__(self, names, added):
        super().__init__()
        self.added = added
        self.update(names)

    def add(self, name):
        if name not in self:
            self.added(name, None)
        super().add(name)

    def update(self, names):
        for name in names:
            self.add(name)


@dataclass
class Kind:
    name: str
    plural: str
    line: object
    fields: dict = field(default_factory=dict)  # name -> type
    props: dict = field(default_factory=dict)  # name -> Prop (a View, from define_kind)
    adjectives: dict = field(default_factory=dict)  # name -> Adj (a View, from define_kind)
    rules: list = field(default_factory=list)  # [Rule]
    kept: dict = field(default_factory=dict)  # property, or ("adjective", name) -> the "Keep each" Line
    plural_used: bool = False  # has a sentence used its plural? (then it can't be stated another way)
    unit: object = None  # the file that described it
    word: str = None  # the word it is written with: `name` is its key, which differs for a private kind
    starts: dict = field(default_factory=dict)
    plural_fields: set = field(default_factory=set)
    parent: str = None
    children: list = field(default_factory=list)
    extended: object = None
    has_own: bool = True
    started: object = None
    made: object = None
    made_by: object = None
    components: list = field(default_factory=list)
    is_record: bool = False
    _prescanned: bool = False

    def __post_init__(self):
        if self.word is None:
            self.word = self.name


@dataclass
class Prop:
    name: str
    type: str
    fn: object  # (world, thing) -> value
    source: str
    unit: object = None
    sym: object = None
    owner_kind: object = None


@dataclass
class Adj:
    name: str
    fn: object  # (world, thing) -> bool
    source: str
    stored: bool = False  # made with "can be", and changed with "Now"
    local: bool = True  # does it read only its own thing's stored properties? (for reactions)
    used: bool = False  # for the linter's "never used"
    unit: object = None
    line: object = None  # where it was defined
    mark: str = None  # a stored adjective: what Thing.marks holds for it (its name, unless it is private)
    roles: list = None
    sym: object = None
    owner_kind: object = None

    def __post_init__(self):
        if self.mark is None:
            self.mark = self.name


@dataclass
class ChoiceSet:
    """A type with a fixed set of values: "A mood is one of sleepy, grumpy or content."."""
    name: str  # its key, which is its type
    word: str  # as written
    choices: list  # the choices, in lower case, in order
    unit: object = None
    line: object = None
    displays: list = None  # the choices as written, in order (what a value of the set holds)
    meanings: dict = field(default_factory=dict)  # choice (lower case) -> its meaning for the judge (section 7.8)
    payloads: dict = field(default_factory=dict)  # choice (lower case) -> {field_name: type_}
    plural: str = None
    plural_fields: dict = field(default_factory=dict)
    _prescanned: bool = False

    def __post_init__(self):
        if self.plural is None:
            self.plural = pluralize(self.word)


@dataclass
class Rule:
    fn: object  # (world, thing) -> bool, True when the rule holds
    text: str
    prop: object = None
    sym: object = None
    owner_kind: object = None
    props: tuple = ()
    line: object = None


@dataclass
class Param:
    name: str
    type: str
    prep: object  # None for the direct object
    at: tuple = None  # (column, width) of its name, for the linter
    by_kind: bool = False  # called by its kind ("To greet a dragon:"), with no name of its own

    def slot(self):
        return f"<{article(self.name)}>"


@dataclass
class Proc:
    verb: str
    params: list
    line: object
    body: list = None
    used: bool = False  # by a sentence outside its own block
    unit: object = None
    shapes: list = None  # every shape of this verb, the first being the one registered (define_procedure)
    pre_sym: object = None
    pre_line: object = None
    pre_clauses: tuple = ()
    post_sym: object = None
    post_line: object = None
    post_clauses: tuple = ()
    changes_only: object = None
    changes_line: object = None
    sym_body: tuple = ()
    return_type: str = None
    _prescanned: bool = False

    def __post_init__(self):
        if self.shapes is None:
            self.shapes = [self]

    def prepositions(self):
        """What tells this shape from another: its linking words, with None for a direct object."""
        return frozenset(p.prep for p in self.params)

    def usage(self):
        parts = [self.verb.capitalize()]
        for p in self.params:
            parts.append(p.slot() if p.prep is None else f"{p.prep} {p.slot()}")
        return " ".join(parts) + "."


@dataclass
class Workout:
    name: str
    type: str
    params: list
    line: object
    body: list = None
    used: bool = False  # by a sentence outside its own block
    unit: object = None
    asks: bool = False  # is it one question to a model ("To work out ..., ask the model ...")?
    pre_sym: object = None
    pre_line: object = None
    pre_clauses: tuple = ()
    post_sym: object = None
    post_line: object = None
    post_clauses: tuple = ()
    sym_body: tuple = ()
    _prescanned: bool = False

    def usage(self):
        return " ".join([f"the {self.name}"] + [f"{p.prep} {p.slot()}" for p in self.params])


@dataclass
class Pattern:
    name: str
    plural: str
    program: list  # the steps that match it (Compiler.pattern_program)
    pieces: object  # the pieces, for another pattern that uses this one
    kind: str  # the key of the kind of its matches, whose properties are its named parts
    parts: list  # [(name, type)]
    unit: object = None
    looks: str = ""  # its pieces as written, without the names of its parts
    ways: int = 1  # the most characters a search may have to follow at once (Compiler.pattern_ways)


@dataclass
class ProblemKind:
    name: str
    article: str
    unit: object
    slot: str

    @property
    def said(self):
        return f"{self.article} {self.name}"


class Case:
    """One case of "Depending on" or "Choose the answer by": its options, each a value for each
    subject; the (subject, pattern) whose match it names, if any; and its "when", if it has one."""

    def __init__(self, options, found, line):
        self.options, self.found, self.line = options, found, line
        self.condition, self.known, self.run = None, NONE, None
        self.tests = [[self.test(value) for value in option] for option, _ in options]

    @staticmethod
    def test(value):
        kind = value[0]
        if kind == "anything":
            return lambda v: True
        if kind == "is":
            return lambda v, x=value[1]: (v.tag if isinstance(v, TaggedValue) else v) == x
        if kind == "range":
            return lambda v, low=value[1], high=value[2]: low <= v <= high
        if kind == "pattern":
            return lambda v, program=value[2]: pattern_match(program, v, 0, True, True) is not None
        op, n = value[1], value[2]
        return {"<": lambda v: v < n, "<=": lambda v: v <= n, ">": lambda v: v > n, ">=": lambda v: v >= n}[op]

    def holds(self, values, env):
        """The variables of the case's block if it takes these values, or None."""
        for tests in self.tests:
            if len(tests) == 1:
                taken = tests[0](values[0])
            elif len(tests) == 2:
                taken = tests[0](values[0]) and tests[1](values[1])
            else:
                taken = all(test(v) for test, v in zip(tests, values))
            if taken:
                if self.found is None and self.condition is None:
                    return env
                inner = Env(env)
                if self.found is not None:
                    k, pattern = self.found
                    text = values[k]
                    inner.vars[pattern.name] = found_in(text, pattern_match(pattern.program, text, 0, True, True),
                                                        pattern.parts)
                if self.condition is None or self.condition(inner):
                    return inner
        return None

    @property
    def plain(self):
        """Is it taken by one value of one subject, or by one of several values, and nothing more?"""
        return self.found is None and self.condition is None and all(
            len(option) == 1 and option[0][0] == "is" for option, _ in self.options)


def case_finder(cases):
    """fn(values, env) -> (the first case that takes the values, the variables of its block),
    or (None, env). Cases that each name plain values of one subject are found by their value."""
    if cases and all(case.plain for case in cases):
        table = {}
        for case in cases:
            for option, _ in case.options:
                table.setdefault(option[0][1], case)
        return lambda values, env: (table.get(values[0].tag if isinstance(values[0], TaggedValue) else values[0]), env)

    def find(values, env):
        for case in cases:
            inner = case.holds(values, env)
            if inner is not None:
                return case, inner
        return None, env
    return find


@dataclass
class FactTable:
    name: str
    kind: str
    rows: dict
    unit: object
    threshold: bool = False
    keys: list = None


@dataclass(frozen=True)
class FactRow:
    name: str
    values: tuple
    removed: bool = False

    def __str__(self):
        return self.name


@dataclass
class Coll:
    kind: str
    fn: object  # env -> [Thing]


class Binding:
    __slots__ = ("name", "type", "focus", "let", "fixed", "reads", "unit", "slot")

    def __init__(self, name, type_, focus=False, let=False, fixed=False, slot=None):
        self.name = name
        self.type = type_
        self.focus = focus  # can a pronoun refer to it?
        self.let = let  # can it be changed with Set/Add/...?
        self.fixed = fixed  # made with "always"
        self.reads = 0  # how many sentences read it, for the linter
        self.unit = None  # for a top-level variable: the file that made it
        # Where its value is kept while running (Env.vars): the name, except for a variable
        # private to a file (another file may have one of its own), and for the thing a
        # definition is about, which is kept under its kind's key.
        self.slot = name if slot is None else slot


class Scope:
    """The names of a block, keyed by where their values are kept (Binding.slot,
    which is the name itself but for a top-level variable private to a file)."""

    def __init__(self, parent=None):
        self.parent = parent
        self.names = {}
        self.shown = None  # for the top level: binding -> may this file say it?
        self.own = None  # for the top level: name -> the slot of this file's private variable of that name

    def find(self, name):
        scope = self
        while scope is not None:
            b = scope.names.get(name)
            if b is not None and (scope.shown is None or scope.shown(b)):
                return b
            if scope.own is not None:
                own = scope.own(name)  # a private variable of the file being compiled, kept under its own slot
                b = scope.names.get(own) if own != name else None
                if b is not None:
                    return b
            scope = scope.parent
        return None

    def visible(self):
        """name -> Binding, for every name that may be said here."""
        seen, scope = {}, self
        while scope is not None:
            for b in scope.names.values():
                if scope.shown is None or scope.shown(b):
                    seen.setdefault(b.name, b)
            scope = scope.parent
        return seen


class Effects:
    """What sentences read and change, for section 12.7, rule 2. A key is ("var", binding),
    ("field", kind, property, owner), ("mark", kind, adjective, owner), ("things", kind) or
    ("library", name); "*" stands for any property or adjective, and the owner is a named
    thing's key, "own" for the thing of a strand of "For each ... at the same time", or None
    for a thing that could be any."""

    def __init__(self, boundary=None):
        self.boundary = boundary  # the scope whose variables, and those inside it, belong to the sentences
        self.reads = []  # [(key, line)]
        self.changes = []  # [(key, "add" or "set", line)]

    def merge(self, other, line, tags=None):
        def retag(key):
            if tags is not None and key[0] in ("field", "mark") and isinstance(key[3], tuple) and key[3][0] == "role":
                return (key[0], key[1], key[2], tags.get(key[3][1]))
            return key
        self.reads += [(retag(key), line) for key, _ in other.reads]
        self.changes += [(retag(key), how, line) for key, how, _ in other.changes]

    def split(self, lines):
        """These effects divided among the sentences that start at `lines`, by where each was noted."""
        parts = [Effects() for _ in lines]
        numbers = [line.number for line in lines]

        def part(line):
            k = 0
            while k + 1 < len(numbers) and numbers[k + 1] <= line.number:
                k += 1
            return parts[k]
        for key, line in self.reads:
            part(line).reads.append((key, line))
        for key, how, line in self.changes:
            part(line).changes.append((key, how, line))
        return parts


def same_place(a, b, own_differs):
    """Could keys a and b be the same variable, property, adjective, group or library?"""
    if a[0] != b[0]:
        return a[0] in ("field", "mark") and b[0] in ("field", "mark") and "*" in (a[2], b[2]) \
            and a[1] == b[1] and same_owner(a[3], b[3], own_differs)
    if a[0] == "var":
        return a[1] is b[1]
    if a[0] in ("things", "library"):
        return a[1] == b[1]
    return a[1] == b[1] and (a[2] == b[2] or "*" in (a[2], b[2])) and same_owner(a[3], b[3], own_differs)


def same_owner(a, b, own_differs):
    if a is None or b is None:
        return True
    if (isinstance(a, tuple) and a[0] == "role") or (isinstance(b, tuple) and b[0] == "role"):
        return True
    if a == "own" and b == "own":
        return not own_differs
    return a == b


class Expr:
    """A compiled value or condition.

    `key` identifies where the value lives (a variable, a named thing, or a
    stored property reached from one), so the compiler can remember that it
    has been checked for nothing. A condition carries `nt` and `nf`: the keys
    known to be present when it turns out true, and when it turns out false.
    """

    __slots__ = ("type", "fn", "text", "span", "target", "literal", "subject",
                 "key", "declared", "check", "nt", "nf", "equal", "choices", "bound", "matched", "sym")

    def __init__(self, type_, fn, literal=False):
        self.type = type_
        self.fn = fn
        self.text = ""
        self.span = (0, 0)
        self.target = None
        self.literal = literal
        self.subject = None
        self.key = None
        self.declared = type_
        self.check = None
        self.nt = NONE
        self.nf = NONE
        self.equal = None  # for "<left> is <right>": (left, right), so a group may use an index
        self.choices = None
        self.bound = None
        self.matched = None
        self.sym = None


class Sentence:
    """A cursor over one sentence's tokens."""

    def __init__(self, line, tokens=None):
        self.line = line
        self.toks = tokens if tokens is not None else line.tokens
        self.i = 0

    def peek(self, k=0):
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def next(self):
        tok = self.toks[self.i]
        if tok.kind != "END":
            self.i += 1
        return tok

    def at_end(self):
        return self.peek().kind == "END"

    def at_word(self, *words):
        return self.peek().is_word(*words)

    def at_words(self, *seq):
        return all(self.peek(k).is_word(w) for k, w in enumerate(seq))

    def eat_word(self, *words):
        return self.next() if self.at_word(*words) else None

    def eat_punct(self, *marks):
        return self.next() if self.peek().is_punct(*marks) else None

    def next_whose(self):
        """Does a separator introduce another property of the thing being made?"""
        k = int(self.peek().is_punct(","))
        if self.peek(k).is_word("and"):
            k += 1
        return k > 0 and self.peek(k).is_word("whose")

    def expect_word(self, word, message=None, hint=None, teach="sentence_form"):
        """Read the fixed word `word` of a sentence form, or refuse the sentence.
        A near spelling of it, or "are" for "is", is refused with the correction."""
        if self.eat_word(word):
            return
        tok = self.peek()
        if tok.kind == "WORD":
            if word == "is" and tok.is_word("are"):
                self.fail(f'After one thing, write "is", not "{tok.text}".', tok, hint=hint, teach="is_are",
                          fix=self.replace(tok, "is"))
            if close_words(tok.text, [word]) and tok.low not in KEYWORDS:
                self.fail(f'I don\'t know the word "{tok.text}". Did you mean "{word}"?', tok, hint=hint,
                          teach=teach, category="spelling", fix=self.replace(tok, word))
        before = self.toks[self.i - 1].text if self.i > 0 else None
        where = f'After "{before}" comes' if before and self.toks[self.i - 1].kind == "WORD" else "This needs"
        self.fail(message or f'{where} "{word}" here.', hint=hint, teach=teach)

    def expect_punct(self, mark):
        if not self.eat_punct(mark):
            if mark == ")":
                self.fail('A bracket was opened but not closed: a ")" is missing here.', teach="brackets")
            self.fail(f'This needs "{mark}" here.', teach="sentence_form")

    def prev_end(self, default):
        return self.toks[self.i - 1].end if self.i > 0 else default

    def replace(self, tok, new):
        """The line with the words of `tok` replaced by `new` (in the same case at the start)."""
        if tok.text[:1].isupper() and new[:1].islower():
            new = new[:1].upper() + new[1:]
        return swap(self.line, tok.col, tok.end, new)

    def fail(self, message, tok=None, hint=None, teach=None, fix=None, category=None):
        tok = tok or self.peek()
        raise EnglishError(message, self.line, tok.col, max(1, len(tok.text)), hint, teach=teach, fix=fix,
                           category=category)

    def fail_span(self, message, span, hint=None, teach=None, fix=None, category=None):
        raise EnglishError(message, self.line, span[0], max(1, span[1] - span[0]), hint, teach=teach, fix=fix,
                           category=category)


# ----------------------------------------------------------------- compiler


class Compiler:
    def __init__(self, folder=None, name=None, read=None):
        # `read(path)` gives the text of a chapter that is open and unsaved in an editor, or None
        # to read the file from the disk (compile_source and lint pass it on).
        self.read = read
        # The files of the program. A definition belongs to the file it is in, and the
        # registries below show a file only what it may say (see Unit and View).
        folder = Path(folder) if folder is not None else Path.cwd()
        path = Path(os.path.abspath(folder / Path(name).name)) if name else None
        # Messages name the program's file as they name a chapter's: by its name, not its path.
        self.main = Unit("program", Path(name).stem if name else None, folder, path, Path(name).name if name else None)
        self.unit = self.main  # the file being compiled
        self.chapters = {}  # the resolved path of a chapter's file -> its Unit
        self.reading = []  # the chapters being compiled, outermost first, to find circles
        self.library_units = {}  # library name -> its Unit
        self.word_index = {}  # word -> [(a name with that word, its registry or None)], for defined_word
        index = self.index_words
        self.kinds = {}
        root_kind = Kind("\0thing", "things", None, word="thing", has_own=False)
        root_kind.adjectives = View(lambda word, adj: False)
        root_kind.props = View(lambda word, prop: False)
        self.kinds["\0thing"] = root_kind
        self.nouns = View(lambda word, entry: self.kind_visible(entry[0]), index,  # word -> (kind's key, is_plural)
                          lambda word, entry: (self.kinds[entry[0]].unit, self.kinds[entry[0]].word))
        self.names = View(lambda key, entry: self.can_see(entry.unit, key), index)  # -> Named(display, kind)
        self.procs = View(lambda key, proc: self.can_see(proc.unit, key), index)
        # Sets of choices ("A mood is one of sleepy, grumpy or content."): the set's word -> its
        # ChoiceSet, and each choice -> Named(as written, the set's key).
        self.choice_sets = {}  # key -> ChoiceSet; the key is its type
        self.choice_names = View(lambda word, c: self.can_see(c.unit, word), index)
        self.choice_words = View(lambda key, entry: self.can_see(entry.unit, key), index)
        self.workouts = View(lambda key, w: self.can_see(w.unit, key), index)
        self.fact_tables = View(lambda key, t: self.can_see(t.unit, key), index)
        self.patterns = View(lambda key, entry: self.can_see(entry[0].unit, entry[0].name), index,
                             lambda key, entry: (entry[0].unit, entry[0].name))  # -> (Pattern, plural)
        self.match_kinds = {}  # the kinds of what patterns match -> their Pattern
        self.problem_kinds = View(lambda key, kind: self.can_see(kind.unit, key))
        self.keep_match = None  # (sentence, place) of a value that keeps a pattern's match as it is (as_text)
        self.failing = None
        self.filtering = 0
        self.filter_roles = []
        self.member_names = NameSet({"name"}, index)
        self.adjective_names = NameSet((), index)
        self.globals = Scope()
        self.judgement_reads = None  # slots referenced while compiling the current Judge's question and subject
        self.globals.shown = lambda b: b.unit is None or self.can_see(b.unit, b.name)
        self.globals.own = lambda name: self.slot(name, self.unit)
        self.scope = self.globals
        self.notes = []
        self.line = None
        self._uid = 0
        # Where the sentence being compiled sits.
        self.verb = None  # the verb whose block this is, if any
        self.workout = None  # the worked-out value whose block this is, if any
        self.defining = False  # inside an adjective, a property, a rule or a kept value (see fresh)
        self.span = None  # (first, last) line of the block being compiled; None at the top level
        self.loops = []  # loops around the sentence: [{"id", "noun"}]
        self.asking = False  # does the sentence being compiled ask a person or a model?
        self.timed = False  # does the program wait, or do things at once (section 12)?
        self.strands_started = False  # does it start strands: Meanwhile, At the same time, Whichever or Every?
        self.trying = 0  # how many Try blocks are around the sentence
        self.strand_scope = None  # the scope of the Meanwhile block being compiled
        self.effects = None  # Effects: what the sentences being compiled read and change (section 12.7, rule 2)
        self.reaction_effects = []  # (kind, Effects) of each reaction
        self.conflict_checks = []  # the checks of rule 2, made once every reaction is known
        self.recorders = []  # the Effects being noted, innermost last
        self.adding = False  # is the assignment being compiled an Add or a Subtract of a number?
        self.own_things = set()  # the slots of the things of "For each ... at the same time" loops
        self.asks = False  # does the program ask a person or a model anywhere?
        # For the linter (englishscript/linter.py). Without it, a refused sentence is raised.
        self.lint = None  # the linter's collector, which records problems and carries on
        self.declared = []  # (what, name, line, column, width, is it used?) for "never used"
        self.defined = []  # (what, name, of which kind or None, Line, column, width): englishscript.names
        self.libraries = {}  # name -> (module, the "Use" line), in the order they were used
        self.library = None  # (name, module) while a library's SOURCE is being compiled
        self.present = NONE  # keys known not to be nothing at this point
        # Does the program (or a library it uses) say "Whenever"? Then a reaction may
        # follow any sentence that changes things: such sentences are watched while
        # running, and checks for nothing don't survive them. Set by `program`.
        self.reactive = False
        self.rule_for = None  # the kind whose never/always rule is being compiled (see rule_refuses)
        self.probe = None  # with rule_for, while an adjective is defined: {"local": does it read only its thing?}
        # While a loop's block is compiled to find out what it changes, a check for
        # nothing that looks needless is let through (see loop_body).
        self.lenient = False
        self.lenient_used = False
        self.in_thing_whose = 0
        self.group_ended = None
        self.inside_stack = []
        self.inside_top = False
        self.comp_stack = []
        self.in_tag_compare = False
        self.web_names = {}
        self.in_whichever = 0
        self.has_promises = False
        self.in_by_the_end = False
        self.qual_unit = None
        self.in_works_only_when = False
        self.change_promises = []
        self.proof_results = []
        self.proved_rules = []
        self.fixed_syms = {}
        self.has_keeps_or_settled = False
        self.keep_and_settled_changes = []
        self.nonlocal_reactions = []
        self.reactions_sym = []
        self.keepers_sym = []
        self.settled_sym = []
        self.call_edges = []
        self.last_state_sym = None
        web_syntax.init_compiler_state(self)
        self.last_thing_adj_names = ()
        self.last_new_thing_sym = None
        self.made_at = {}  # the first word of a name -> (what, the name, its line): see not_an_adjective
        self.level = 0  # how many blocks deep the sentences being compiled are (Line.level, for the trace)
        self.kept_things = {}  # (a named thing's slot, property) -> the "Keep <thing>'s ..." Line

    # ------------------------------------------------------------- helpers

    def declare(self, what, name, line, at, used, of=None, **more):
        """Remember a name the program made, so the linter can say if it is never used.
        Only names of the main file: the other files are not its business."""
        self.defines({"value": "worked-out value"}.get(what, what), name, line, at[0], at[1], of, **more)
        if not line.library and getattr(line, "unit", None) in (None, self.main):
            self.declared.append((what, name, line, at[0], at[1], used))

    def defines(self, what, name, line, col, width, of=None, type_=None, roles=None, by_kind=False,
                span=False):
        """Remember where a name was defined, for the table of names (englishscript.names).
        `of` is the word of the kind an adjective or a property belongs to; `type_` its type,
        where it has one; `roles` a verb's or worked-out value's [(linking word, name, type)];
        `by_kind` says a role is called by its kind ("To greet a dragon:"); `span` is the
        (first, last) line of the block it belongs to, None for the top level, or False for
        the block being compiled. A library's word is kept with its library and no place."""
        more = {
            "type": None if type_ is None else self.type_text(type_),
            "by_kind": by_kind,
            "scope": self.span if span is False else span,
            "library": line.library or None,
        }
        if roles is not None:
            more["roles"] = [{"link": prep, "name": role, "type": self.type_text(t)} for prep, role, t in roles]
        if line.library:
            if more["scope"] is not None:
                return  # a name inside one of the library's blocks is not a word it brings
            col = width = None
        self.defined.append((what, name, of, line, col, width, more))

    def type_text(self, type_):
        """A type as it is written in brackets: "number", "dragon, if any", "list of text"."""
        if is_opt(type_):
            return self.type_text(base(type_)) + ", if any"
        if is_list(type_):
            return "list of " + self.plural_type(item_type(type_))
        if is_set(type_):
            return "set of " + self.plural_type(set_item_type(type_))
        if is_map(type_):
            kt, vt = map_types(type_)
            return f"map from {self.type_text(kt)} to {self.type_text(vt)}"
        if type_ in self.kinds:
            return self.kinds[type_].word
        if type_ in self.choice_sets:
            return self.choice_sets[type_].word
        return type_

    # Which names a file may say ----------------------------------------

    def can_see(self, unit, name):
        """May the file being compiled say `name`, defined in `unit`?"""
        if self.qual_unit is not None:
            if unit is self.qual_unit:
                return unit.shares is None or name in unit.shares
            return False
        here = self.unit
        if unit is None or unit is here:
            return True
        if unit not in here.uses:
            return False
        return unit.shares is None or name in unit.shares

    def kind_visible(self, kind):
        K = self.kinds.get(kind)
        if K is None:
            return False
        if self.can_see(K.unit, K.word):
            return True
        return self.qual_unit is None and any(
            u is K.unit and u.shares_name(K.word) for u in self.unit.aliases.values()
        )

    def kind_word(self, word):
        """The key of the kind this file may name with `word` (singular), or None."""
        noun = self.nouns.get(word)
        return noun[0] if noun is not None and not noun[1] else None

    def slot(self, name, unit):
        if unit is None:
            return name
        if unit.aliased or not unit.shares_name(name):
            return f"{name}\0{unit.number}"
        if any(b.slot == name and b.unit is not unit for b in self.globals.names.values()):
            return f"{name}\0{unit.number}"
        if any(entry.slot == name and entry.unit is not unit for _, entry in self.names.every()):
            return f"{name}\0{unit.number}"
        if any(pk.slot == name and pk.unit is not unit for _, pk in self.problem_kinds.every()):
            return f"{name}\0{unit.number}"
        return name

    def owners(self):
        """Every name defined anywhere in the program -> (the unit that defined it,
        the name it is shared under, what it is). A shared meaning comes before a
        private one, which another file can never say."""
        found = {}

        def shared(entry):
            return entry[0] is None or entry[0].shares_name(entry[1])

        def put(name, unit, shares_as, what):
            entry = (unit, shares_as, what)
            if name not in found or (shared(entry) and not shared(found[name])):
                found[name] = entry
        for kind, K in self.kinds.items():
            if kind.startswith("\0"):
                continue
            put(K.word, K.unit, K.word, "kind")
            put(K.plural, K.unit, K.word, "kind")
        for key, entry in self.names.every():
            put(key, entry.unit, key, "thing")
        for verb, proc in self.procs.every():
            put(verb, proc.unit, verb, "verb")
        for name, w in self.workouts.every():
            put(name, w.unit, name, "worked-out value")
        for name, table in self.fact_tables.every():
            put(name, table.unit, name, "fact table")
        for b in self.globals.names.values():
            if b.unit is not None:
                put(b.name, b.unit, b.name, "variable")
        for K in self.kinds.values():
            for name, prop in K.props.every():
                put(name, prop.unit, name, "property")
        return found

    def unseen(self, name, unit, shared, kind=None):
        """(message, hint) for a name that exists but may not be said in this file."""
        shown = f'"{name}"' if kind is None else f'"{name}" for {self.describe(kind)}'
        if unit in self.unit.uses:
            if unit.shares:
                hint = f"{cap(unit.title)} shares only {unit.shared_list()}."
            else:
                hint = f"{cap(unit.title)} shares nothing."
            return f"{shown} belongs to {unit.title}, which does not share it.", hint
        if unit.kind == "library":
            return (f"{shown} comes from {unit.title}, which this file does not use.",
                    f'Write "Use the {unit.name} library." first.')
        if unit.kind == "chapter":
            use = self.use_sentence(unit)
            if use is None:
                return (f"{shown} is in {unit.title}, which this file can't use.",
                        "A file can use the chapters beside it, and those of a book in its own folder or beside the program.")
            if unit.shares is not None and shared not in unit.shares:
                return (f"{shown} is in {unit.title}, which does not share it.",
                        f'{cap(unit.title)} shares only {unit.shared_list()}.' if unit.shares
                        else f"{cap(unit.title)} shares nothing.")
            return f"{shown} is in {unit.title}. Write \"{use}\" first.", None
        return f"{shown} is defined in {unit.title}, which this file does not use.", None

    def use_sentence(self, unit):
        """The sentence that would let this file use the chapter, or None if it can't."""
        here = self.unit.folder
        if here is None or unit.folder is None:
            return None
        if os.path.normcase(str(unit.folder)) == os.path.normcase(str(here)):
            return f"Use the {unit.name} chapter."
        main = self.main.folder
        if os.path.normcase(str(unit.folder.parent)) in (os.path.normcase(str(here)),
                                                         os.path.normcase(str(main)) if main else None):
            return f"Use the {unit.name} chapter of the {unit.folder.name.replace('_', ' ')} book."
        return None

    def hidden_here(self, s, offset=0):
        """If a name that exists in another file, but may not be said here, starts at
        the cursor, refuse it with a message that says why."""
        if not self.chapters and not self.library_units:
            return
        owners = self.owners()
        match = self.match_words(s, owners, offset)
        if not match:
            return
        name, count = match
        unit, shared, _ = owners[name]
        if self.can_see(unit, shared):
            return
        first, last = s.peek(offset), s.peek(offset + count - 1)
        message, hint = self.unseen(s.line.text[first.col:last.end], unit, shared)
        s.fail_span(message, (first.col, last.end), hint=hint)

    def hidden_adjective(self, s, tok, K):
        """Refuse an adjective of K that exists in another file but may not be said here."""
        adj = K.adjectives.first(tok.low) if tok.kind == "WORD" else None
        if adj is not None and not self.can_see(adj.unit, adj.name):
            message, hint = self.unseen(tok.low, adj.unit, adj.name, K.name)
            s.fail(message, tok, hint=hint)

    def elsewhere(self, unit):
        """' (in the calendar chapter)' when a name was defined in another file."""
        return "" if unit is None or unit is self.unit else f" (in {unit.title})"

    def note(self, text):
        if self.line.library or getattr(self.line, "unit", None) not in (None, self.main):
            return  # only the main file's sentences are explained
        entry = (self.line.number, text)
        if entry not in self.notes:
            self.notes.append(entry)

    def describe(self, type_):
        if type_ == "nothing":
            return "nothing"
        if type_ == SHARED:
            return "a choice of several sets"
        if is_opt(type_):
            return self.describe(base(type_)) + ", if any"
        if is_list(type_):
            return "a list of " + self.plural_type(item_type(type_))
        if is_set(type_):
            return "a set of " + self.plural_type(set_item_type(type_))
        if is_map(type_):
            kt, vt = map_types(type_)
            return f"a map from {self.type_text(kt)} to {self.type_text(vt)}"
        plain = {
            "number": "a plain number", "money": "money", "text": "text",
            "percent": "a percentage", "truth": "a yes-or-no answer", YES_NO: "a yes-or-no value",
            "time": "a length of time", "date": "a date",
        }
        if type_ in self.kinds and self.kind_visible(type_):
            return article(self.kinds[type_].word)  # a private kind's key also names its file
        if type_ in self.choice_sets:
            return article(self.choice_sets[type_].word)
        return plain.get(type_) or article(type_)

    def plural_type(self, type_):
        """How the items of a list are written after "list of"."""
        if is_list(type_):
            return "lists of " + self.plural_type(item_type(type_))
        if is_set(type_):
            return "sets of " + self.plural_type(set_item_type(type_))
        if is_map(type_):
            kt, vt = map_types(type_)
            return f"maps from {self.type_text(kt)} to {self.type_text(vt)}"
        for plural, singular in LIST_PLURALS.items():
            if singular == type_:
                return plural
        if type_ in self.choice_sets:
            return self.choice_sets[type_].plural
        return self.kinds[type_].plural

    def is_hashable(self, type_, _seen=None):
        if is_opt(type_):
            return self.is_hashable(base(type_), _seen)
        if type_ in ("number", "money", "text", "percent", YES_NO, "date"):
            return True
        if is_list(type_):
            return self.is_hashable(item_type(type_), _seen)
        if is_set(type_):
            return self.is_hashable(set_item_type(type_), _seen)
        if is_map(type_):
            return False
        seen = set() if _seen is None else _seen
        if type_ in seen:
            return True
        if type_ in self.choice_sets:
            seen = seen | {type_}
            cset = self.choice_sets[type_]
            for pfields in cset.payloads.values():
                for ft in pfields.values():
                    if not self.is_hashable(base(ft), seen):
                        return False
            return True
        if type_ in self.kinds:
            K = self.kinds[type_]
            if not K.is_record:
                return True
            seen = seen | {type_}
            for ft in K.fields.values():
                if not self.is_hashable(base(ft), seen):
                    return False
            return True
        return is_hashable_type(type_)

    def stamp(self, s, expr, start, end=None):
        end = s.prev_end(start) if end is None else end
        expr.span = (start, end)
        expr.text = s.line.text[start:end]
        return expr

    def end(self, s):
        if not s.at_end():
            rest = s.line.text[s.peek().col:s.toks[-1].col].strip() or s.peek().text
            s.fail(f'The sentence is complete before "{rest}", and I don\'t know what that part adds to it.',
                   hint="Take it out, or write it as a sentence of its own on the next line.", teach="sentence_form")

    def uid(self):
        self._uid += 1
        return self._uid

    def match_words(self, s, names, offset=0):
        """Longest of `names` (space-separated words, in lower case) found at the cursor.

        The words at the cursor are looked up, longest first, rather than every
        name tried in turn, so the cost does not grow with the vocabulary."""
        words = []
        while len(words) < MATCH_WORDS:
            tok = s.peek(offset + len(words))
            if tok.kind != "WORD":
                break
            words.append(tok.low)
        if not words:
            return None
        if not isinstance(names, (Mapping, set, frozenset)):
            names = set(names)
        for n in range(len(words), 0, -1):
            key = " ".join(words[:n])
            if key in names:
                return key, n
        return None

    def check_new_name(self, s, toks, what):
        for tok in toks:
            if tok.kind != "WORD":
                s.fail(f'This sentence needs {what} here, and "{tok.text}" is not a word.', tok, teach="names")
            if tok.low in KEYWORDS:
                other = INSTEAD.get(tok.low)
                hint = None
                if other and not self.defined_word(other):
                    hint = f'Choose another word, such as "{other}".'
                s.fail(f'The word "{tok.text}" already has a meaning in EnglishScript ({reserved_meaning(tok.low)}), '
                       f"so it can't be part of {what}.", tok, hint=hint, teach="reserved")
        if self.uses_web() and toks and toks[0].low == "web":
            s.fail('In a file that uses the web library, a name can\'t start with "web".', toks[0],
                   hint='Choose another name so "Ask the web" always means the web library.', teach="ambiguous_name")

    def kinds_hint(self, near=None):
        kinds = some_of(self.visible_kinds(), near)
        return ("Kinds so far: " + ", ".join(kinds) + ".") if kinds else "No kind has been described yet."

    def misspelt(self, s, tok, candidates, teach, fix_for=None):
        """If exactly one of `candidates` is spelt nearly like the word `tok`, refuse it
        as a spelling mistake, with the correction. Returns the close candidates."""
        if tok.kind != "WORD":
            return []
        close = close_words(tok.text, candidates)
        if len(close) == 1:
            word = close[0]
            s.fail(f'I don\'t know the word "{tok.text}". Did you mean "{word}"?', tok, teach=teach,
                   category="spelling", fix=s.replace(tok, fix_for(word) if fix_for else word))
        return close

    def need_kind(self, s, tok):
        key = self.kind_word(tok.low) if tok.kind == "WORD" else None
        if key is not None:
            return self.kinds[key]
        if tok.kind != "WORD":
            s.fail('This sentence needs a kind here, such as "dragon".', tok, hint=self.kinds_hint(),
                   teach="unknown_kind")
        self.hidden_word(s, tok)
        noun = self.nouns.get(tok.low)
        if noun and noun[1]:  # "There is a dragons ..."
            s.fail(f'After "a", write one: "{article(self.word_of(noun[0]))}", not "a {tok.text}".', tok,
                   teach="number_agreement", fix=s.replace(tok, self.word_of(noun[0])))
        self.misspelt(s, tok, self.visible_kinds(), "unknown_kind")
        s.fail(
            f"I don't know what {article(tok.text)} is.", tok,
            hint=f'Describe it first: "{article(tok.text).capitalize()} has ...".\n' + self.kinds_hint(tok.text),
            teach="unknown_kind",
        )

    def hidden_word(self, s, tok):
        """hidden_here, for a single word that has been read already."""
        if tok.kind == "WORD" and (self.chapters or self.library_units):
            owners = self.owners()
            if tok.low in owners:
                unit, shared, _ = owners[tok.low]
                if not self.can_see(unit, shared):
                    message, hint = self.unseen(tok.text, unit, shared)
                    s.fail(message, tok, hint=hint, teach="shared")

    def visible_kinds(self):
        return [K.word for kind, K in self.kinds.items() if kind != "\0thing" and self.kind_visible(kind)]

    def word_of(self, kind):
        """The word a kind is written with, from its key (they differ for a private kind)."""
        K = self.kinds.get(kind)
        return K.word if K is not None else kind

    def type_name(self, s, tok, also=None):
        """The type a word names: a plain type or a kind's key. `also` is (word, key) of
        the kind being described, which may be the type of its own properties."""
        if tok.kind == "WORD":
            if tok.low in BASE_TYPES:
                return tok.low
            key = self.kind_word(tok.low)
            if key is not None:
                return key
            if tok.low in self.choice_names:
                return self.choice_names[tok.low].name
            if also and tok.low == also[0]:
                return also[1]
            if tok.low == "time":
                return "time"
            if tok.low == "date":
                return "date"
            if tok.low == "thing":
                return "\0thing"
        self.hidden_word(s, tok)
        known = list(BASE_TYPES) + self.visible_kinds() + ([also[0]] if also and also[1] not in self.kinds else [])
        if tok.kind == "WORD" and tok.low in self.nouns and self.nouns[tok.low][1]:
            single = self.word_of(self.nouns[tok.low][0])
            s.fail(f'In brackets, a kind is written in the singular: "{single}", not "{tok.text}".', tok,
                   teach="number_agreement", fix=s.replace(tok, single))
        self.misspelt(s, tok, known, "types")
        s.fail(f'"{tok.text}" is not a type.', tok,
               hint="Types: " + ", ".join(known[:4] + ["yes or no", "list of ..."] + known[4:]) + ".", teach="types")

    def read_plural_item_type(self, s, intro, also=None):
        if s.at_words("lists", "of"):
            s.next()
            s.next()
            return LIST + self.read_plural_item_type(s, "lists of", also)
        if s.at_words("sets", "of"):
            s.next()
            s.next()
            item = self.read_plural_item_type(s, "sets of", also)
            if not self.is_hashable(item):
                s.fail("A set can only hold plain values, dates, hashable choices, records or things.", teach="types")
            return SET + item
        if s.at_words("maps", "from"):
            s.next()
            s.next()
            key_t = self.read_type_spec(s, also, allow_opt=False)
            if not self.is_hashable(key_t):
                s.fail(f"A map key cannot be {self.describe(key_t)}.", teach="types")
            s.expect_word("to", hint='For example: "(list of maps from text to number)".', teach="types")
            val_t = self.read_type_spec(s, also, allow_opt=False)
            if is_opt(val_t):
                s.fail('A map value type cannot use "if any": missing entries already give nothing.', teach="types")
            return make_map_type(key_t, val_t)
        plural = self.match_words(s, [key for key in self.patterns if self.patterns[key][1]])
        tok = s.next()
        if plural is not None:
            for _ in range(plural[1] - 1):
                s.next()
            return self.patterns[plural[0]][0].kind
        if tok.is_word(*LIST_PLURALS):
            return LIST_PLURALS[tok.low]
        if tok.is_word("things"):
            return "\0thing"
        if tok.kind == "WORD" and self.nouns.get(tok.low, (None, False))[1]:
            key = self.nouns[tok.low][0]
            self.kinds[key].plural_used = True
            return key
        if tok.kind == "WORD":
            for cset in self.choice_names.values():
                if cset.plural == tok.low:
                    return cset.name
        if also and len(also) > 2 and tok.is_word(also[2]):
            return also[1]
        self.hidden_word(s, tok)
        plurals = list(LIST_PLURALS) + [K.plural for k, K in self.kinds.items() if self.kind_visible(k)]
        if tok.kind == "WORD" and tok.low in self.nouns:
            s.fail(f'After "{intro}", write the plural: "{self.kinds[self.nouns[tok.low][0]].plural}".', tok,
                   teach="number_agreement", fix=s.replace(tok, self.kinds[self.nouns[tok.low][0]].plural))
        if tok.low in ("number", "percent", "percentage", "date"):
            pl = "numbers" if tok.low == "number" else "dates" if tok.low == "date" else "percentages"
            s.fail(f'After "{intro}", write the plural: "{pl}".', tok, teach="number_agreement",
                   fix=s.replace(tok, pl))
        self.misspelt(s, tok, plurals, "types")
        s.fail(
            f'I don\'t know what {article(intro)} "{tok.text}" is.', tok,
            hint=f'After "{intro}" comes a plural: ' + ", ".join(some_of(plurals, tok.text)) + ".",
            teach="types",
        )

    def read_type_spec(self, s, also=None, allow_opt=False):
        if s.at_words("yes", "or", "no"):
            for _ in range(3):
                s.next()
            type_ = YES_NO
        elif s.at_words("list", "of"):
            s.next()
            s.next()
            type_ = LIST + self.read_plural_item_type(s, "list of", also)
        elif s.at_words("set", "of"):
            s.next()
            s.next()
            item = self.read_plural_item_type(s, "set of", also)
            if not self.is_hashable(item):
                s.fail("A set can only hold plain values, dates, hashable choices or things.", teach="types")
            type_ = SET + item
        elif s.at_words("map", "from"):
            s.next()
            s.next()
            key_t = self.read_type_spec(s, also, allow_opt=False)
            if not self.is_hashable(key_t):
                s.fail(f"A map key cannot be {self.describe(key_t)}.", teach="types")
            s.expect_word("to", hint='For example: "(map from text to number)".', teach="types")
            val_t = self.read_type_spec(s, also, allow_opt=False)
            if is_opt(val_t):
                s.fail("A map value type cannot use \"if any\": missing entries already give nothing.", teach="types")
            type_ = make_map_type(key_t, val_t)
        elif self.pattern_ahead(s):
            pattern, count = self.pattern_ahead(s)
            for _ in range(count):
                s.next()
            type_ = pattern.kind
        elif s.peek().kind == "WORD" and s.peek().low in self.unit.aliases and s.peek(1).kind == "POS":
            alias_unit = self.unit.aliases[s.next().low]
            s.next()
            saved_qual = self.qual_unit
            self.qual_unit = alias_unit
            try:
                type_ = self.type_name(s, s.next(), also)
            finally:
                self.qual_unit = saved_qual
        else:
            type_ = self.type_name(s, s.next(), also)
        if allow_opt and s.eat_punct(","):
            if not (s.eat_word("if") and s.eat_word("any")):
                s.fail('After the comma in brackets comes "if any", as in "(dragon, if any)".', teach="types")
            type_ = opt(type_)
        return type_

    def bracket_type(self, s, also=None):
        """The inside of "(money)", "(dragon, if any)", "(yes or no)", "(list of text)",
        "(set of text)" or "(map from text to number)".

        The "(" is already read.
        """
        type_ = self.read_type_spec(s, also, allow_opt=True)
        s.expect_punct(")")
        return type_

    def ancestors(self, kind):
        chain = []
        cur = kind
        while cur is not None:
            chain.append(cur)
            K = self.kinds.get(cur)
            cur = K.parent if K is not None else None
        return tuple(chain)

    def is_subkind(self, have, want):
        if have == want:
            return True
        if want == "\0thing" and have in self.kinds and not self.kinds[have].is_record and not have.startswith("\0facts:"):
            return True
        if have in self.kinds and want in self.kinds:
            return want in self.ancestors(have)
        return False

    def is_momentary(self, kind, adj_word):
        words = {self.kinds[k].word for k in self.ancestors(kind) if k in self.kinds}
        return any(adj_word in getattr(module, "MOMENTARY", {}).get(w, ())
                   for module, _ in self.libraries.values() for w in words)

    def fits(self, have, want):
        if self.is_subkind(have, want):
            return True
        return is_opt(want) and (have == "nothing" or self.is_subkind(have, base(want)))

    def need(self, s, expr):
        """Refuse a value that may be nothing where a value is required."""
        if expr.type == SHARED:
            self.which_set(s, expr)
        if expr.type == "nothing":
            s.fail_span('"Nothing" can\'t be used as a value here.', expr.span,
                        hint='To test for it, write "is nothing" or "is not nothing".', teach="maybe_nothing")
        if is_opt(expr.type):
            check = expr.check or f"If {expr.text} is not nothing:"
            s.fail_span(
                f"{cap(expr.text)} may be nothing.", expr.span,
                hint=f'Check first with "{check}", or give a stand-in with "or else".', teach="maybe_nothing",
            )

    @contextmanager
    def fresh(self, verb=None, workout=None, chapter=False):
        saved = (self.verb, self.workout, self.loops, self.present, self.defining, self.inside_stack, self.inside_top, self.comp_stack)
        self.verb, self.workout, self.loops, self.present = verb, workout, [], NONE
        self.defining = verb is None and workout is None and not chapter
        self.inside_stack, self.inside_top, self.comp_stack = [], False, []
        try:
            yield
        finally:
            (self.verb, self.workout, self.loops, self.present, self.defining,
             self.inside_stack, self.inside_top, self.comp_stack) = saved

    def subject_scope(self, kind):
        """The scope of a definition about a thing of `kind` (its key): the thing is
        "the <kind>", written with the kind's word, and kept under the key."""
        word = self.kinds[kind].word
        scope = Scope(self.globals)
        scope.names[word] = Binding(word, kind, focus=True, slot=kind)
        return scope

    @staticmethod
    def subject_fn(kind, fn):
        """Wrap an env-closure so it can be asked about one particular thing."""
        def ask(world, thing):
            env = Env(world.globals)
            env.vars[kind] = thing
            return fn(env)
        return ask

    @staticmethod
    def roles_fn(kind, roles, fn):
        names = [role.name for role in roles]

        def ask(world, thing, values):
            env = Env(world.globals)
            env.vars[kind] = thing
            env.vars.update(zip(names, values))
            return fn(env)
        return ask

    # Remembering what has been checked for nothing ----------------------

    @staticmethod
    def mentions(key, what):
        if key[0] in ("is_kind", "variant"):
            key = key[1]
        while key is not None:
            if key[0] != "field":
                return key == what
            if what == ("field", key[2]):
                return True
            key = key[1]
        return False

    @staticmethod
    def merge_present(base_present, extra):
        if not extra:
            return base_present
        rebind = {k[1] for k in extra if k[0] == "variant"}
        if not rebind:
            return base_present | extra
        cleaned = frozenset(k for k in base_present if not (k[0] == "variant" and k[1] in rebind))
        return cleaned | extra

    def forget(self, what):
        self.present = frozenset(k for k in self.present if not self.mentions(k, what))

    def forget_after_verb(self):
        self.present = frozenset(
            k for k in self.present
            if (k[0] == "var" and k[1] not in self.globals.names)
            or (k[-1] == CHANCE and k[1][1] not in self.globals.names)
            or (k[0] in ("is_kind", "variant") and k[1][0] == "var" and k[1][1] not in self.globals.names)
        )

    @staticmethod
    def chance_key(key):
        """What stands in `present` while a variable holds a chance or a likelihood straight from a judge."""
        return ("field", key, CHANCE)

    def needless(self, expr):
        """Is a check for nothing to be let through, although the value is known to be
        there? Only while a loop's block is compiled leniently (see loop_body), and only
        for a value that may be nothing, known to be there from an earlier check."""
        if expr is None or not self.lenient or not is_opt(expr.declared):
            return False
        self.lenient_used = True
        return True

    def settle(self, expr):
        if expr.key is not None and is_opt(expr.type) and expr.key in self.present:
            expr.type = base(expr.type)
        if expr.key is not None and not is_opt(expr.type) and expr.type in self.kinds:
            for item in self.present:
                if item[0] == "is_kind" and item[1] == expr.key and self.is_subkind(item[2], expr.type):
                    expr.type = item[2]
        return expr

    # Properties ---------------------------------------------------------

    def getter(self, kind, name):
        """(type, fn(world, thing)) for a field, a defined property, or the name."""
        K = self.kinds[kind]
        if K.is_record:
            if name in K.fields and self.kind_visible(kind):
                return K.fields[name], (lambda world, rec: rec.field(name))
            if name in K.props:
                worked_out = K.props[name].fn
                return K.props[name].type, (lambda world, rec: worked_out(world, rec))
            return None
        if name in K.fields and self.kind_visible(kind):  # a kind's properties come with it
            return K.fields[name], (lambda world, thing: alive(thing).fields[name])
        if name in K.props:
            worked_out = K.props[name].fn
            return K.props[name].type, (lambda world, thing: worked_out(world, alive(thing)))
        if name == "name":
            return "text", (lambda world, thing: alive(thing).name)
        return None

    def member_list(self, kind):
        K = self.kinds[base(kind)]
        fields = list(K.fields) if self.kind_visible(K.name) else []
        return (fields if K.is_record else ["name"] + fields) + list(K.props)

    def match_member(self, s, kind, offset=0):
        return self.match_words(s, self.member_list(kind), offset)

    def no_member(self, s, kind, offset=0):
        kind = base(kind)
        tok = s.peek(offset)
        K = self.kinds[kind]
        hidden = self.match_words(s, list(K.fields) + list(K.props.all), offset)  # every file's
        if hidden and (self.chapters or self.library_units):
            name = hidden[0]
            prop = K.props.elsewhere(name)
            unit, shared = (prop.unit, name) if prop is not None else (K.unit, kind)
            if not self.can_see(unit, shared):
                message, hint = self.unseen(name if prop is not None else kind, unit, shared)
                if prop is None:
                    message = f'The properties of {self.describe(kind)} come with the kind. ' + message
                s.fail(message, tok, hint=hint, teach="shared")
        members = self.member_list(kind)
        self.misspelt(s, tok, members, "unknown_property")
        what = f'no "{tok.text}"' if tok.kind == "WORD" else "nothing by that description"
        s.fail(
            f"{self.describe(kind).capitalize()} has {what}.", tok,
            hint=f"{self.describe(kind).capitalize()} has: " + ", ".join(some_of(members, tok.text)) + ".",
            teach="unknown_property",
        )

    def member(self, s, owner, match, start=None):
        name, count = match
        at = s.peek().col
        for _ in range(count):
            s.next()
        self.rule_member(s, owner, name, (owner.span[0] if start is None else start, s.prev_end(at)))
        return self.stamp(s, self.member_expr(owner, name), owner.span[0] if start is None else start)

    def rule_member(self, s, owner, name, span):
        """Inside a rule, only the thing's own stored properties (and its name) may be read."""
        if self.rule_for is None:
            return
        if owner.key != ("var", self.rule_for):
            self.rule_refuses(s, span, f'a property of another thing ("{s.line.text[span[0]:span[1]]}")')
        if name != "name" and name not in self.kinds[self.rule_for].fields:
            self.rule_refuses(s, span, f'the worked-out property "{name}"',
                              hint="A worked-out property may read other things, which change without the rule "
                                   "being checked.")

    def member_expr(self, owner, name):
        kind = base(owner.type)
        type_, get = self.getter(kind, name)
        owner_fn = owner.fn
        maybe = is_opt(owner.type)
        if maybe:
            # A property of something that may be nothing may itself be nothing.
            def fn(env):
                thing = owner_fn(env)
                return None if thing is None else get(env.world, thing)
            expr = Expr(opt(type_), fn)
            expr.check = owner.check or f"If {owner.text} is not nothing:"
        else:
            expr = Expr(type_, lambda env: get(env.world, owner_fn(env)))
        K = self.kinds[kind]
        if not K.is_record:
            self.affects(None, ("field", kind, name if name in K.fields else "*", self.owner_tag(owner)))
        if name in K.fields:
            if K.is_record:
                expr.target = ("record_field", owner, name, K)
            else:
                expr.target = ("maybe", owner) if maybe else ("field", owner, name, K)
            if owner.key is not None:
                expr.key = ("field", owner.key, name)
            if not maybe and is_opt(type_):
                expr.check = f"If {owner.text} has {article(name)}:"
        elif name in K.props:
            expr.target = ("prop", K.props[name])
            self.note(f'"{name}" → {K.props[name].source}')
        if owner.sym is not None and not maybe:
            expr.sym = SField(owner.sym, name, expr.type)
        return self.settle(expr)

    def adjectives_hint(self, kind, near=None):
        names = some_of(self.kinds[kind].adjectives, near)
        if not names:
            return f"No adjective has been defined for {self.describe(kind)} yet."
        return f"Adjectives for {self.describe(kind)}: " + ", ".join(names) + "."

    def unknown_adjective(self, s, tok, kind, also=()):
        """Refuse a word that stands where an adjective of `kind` belongs. `also` are
        other words that could stand there (the names of things of that kind)."""
        self.hidden_adjective(s, tok, self.kinds[kind])
        self.misspelt(s, tok, list(self.kinds[kind].adjectives) + list(also), "unknown_adjective")
        hint = self.adjectives_hint(kind, tok.text)
        if tok.kind == "WORD" and tok.low not in KEYWORDS and not self.defined_word(tok.low):
            hint = f'Define it first: "{self.describe(kind).capitalize()} is {tok.text} when ...".\n' + hint
        s.fail(f'I don\'t know what "{tok.text}" means for {self.describe(kind)}.', tok, hint=hint,
               teach="unknown_adjective")

    # --------------------------------------------------------- expressions

    def expr(self, s):
        start = s.i
        left = self.sum(s)
        while s.at_words("or", "else") and not s.peek(2).is_word("fail"):
            left_end = s.i
            s.next()
            s.next()
            right_start = s.i
            right = self.sum(s)
            # "X or else 0 + 1" reads two ways: "or else" never stands beside + - * / unbracketed.
            for a, b in ((start, left_end), (right_start, s.i)):
                op = self.top_op(s, a, b)
                if op is not None:
                    self.or_else_mixed(s, start, left_end, right_start, s.i, op)
            left = self.or_else(s, left, right)
        if s.at_words("or", "else", "fail") and self.failing != (s, start):
            s.fail('"or else fail because" ends the whole value of "Let" or "Set", and stands nowhere else.', s.peek(2),
                   hint="Keep the value in a variable first: Let the entry be ... or else fail because \"...\".",
                   teach="must_succeed")
        return left

    def must_succeed(self, s, value):
        if not s.at_words("or", "else", "fail"):
            return value
        for _ in range(3):
            s.next()
        s.expect_word("because", hint='For example: or else fail because "the move is missing".',
                      teach="must_succeed")
        if not is_opt(value.type) and not self.needless(value):
            s.fail_span(f'{cap(value.text)} is never nothing here, so "or else fail" isn\'t needed.', value.span,
                        hint=f"Write just: {value.text}", teach="nothing_checks")
        vf, raise_it = value.fn, self.failure(s)

        def fn(env):
            found = vf(env)
            if found is None:
                raise raise_it(env)
            return found
        return self.stamp(s, Expr(base(value.type), fn), value.span[0])

    @staticmethod
    def top_op(s, a, b):
        """The first + - * / (or plus, minus, times, divided by) among s.toks[a:b] that is
        not inside brackets and not a minus sign in front of a value; or None."""
        depth = 0
        for k in range(a, b):
            tok = s.toks[k]
            if tok.is_punct("("):
                depth += 1
            elif tok.is_punct(")"):
                depth -= 1
            elif depth == 0 and k > a and (tok.is_punct("+", "-", "*", "/")
                                           or tok.is_word("plus", "minus", "times", "divided")):
                prev = s.toks[k - 1]
                if tok.is_punct("-") and (prev.kind == "PUNCT" and not prev.is_punct(")")):
                    continue  # a minus sign: "2 * -3"
                return k
        return None

    @staticmethod
    def rest_end(s, op):
        """Where the condition or value that `op` stands in ends: at the sentence's end,
        or at the bracket that closes the one it is in."""
        depth = 0
        for tok in s.toks:
            if tok.col <= op.col or tok.kind == "END":
                continue
            depth += tok.is_punct("(") - tok.is_punct(")")
            if depth < 0:
                return tok.col
        return s.toks[-1].col

    def whether_mixed(self, s, whether, first, op):
        """Refuse "whether A and B" with its two readings."""
        text = s.line.text
        a = text[first.col:op.col].strip()
        rest = text[op.end:self.rest_end(s, op)].strip()
        readings = (f"  (1) whether ({a} {op.text} {rest})\n"
                    f"  (2) (whether {a}) {op.text} {rest}")
        s.fail(f'"whether" followed by "{op.text}" can be read two ways:', op,
               hint=readings + "\nPut brackets round the condition that belongs to \"whether\".", teach="value_order")

    def or_else_mixed(self, s, start, left_end, right_start, end, op):
        """Refuse "X or else 0 + 1" with its two readings."""
        text, toks = s.line.text, s.toks

        def words(a, b):
            return text[toks[a].col:toks[b - 1].end].strip() if b > a else ""
        or_else = words(left_end, right_start)
        if op < left_end:  # "a + b or else c"
            a, b = words(start, op), words(op, left_end)
            readings = (f"  (1) ({a} {b}) {or_else} {words(right_start, end)}\n"
                        f"  (2) {a} {toks[op].text} ({words(op + 1, left_end)} {or_else} {words(right_start, end)})")
        else:  # "a or else b + c"
            first, rest = words(right_start, op), words(op, end)
            readings = (f"  (1) ({words(start, left_end)} {or_else} {first}) {rest}\n"
                        f"  (2) {words(start, left_end)} {or_else} ({words(right_start, end)})")
        s.fail(f'"{or_else}" beside "{toks[op].text}" can be read two ways:', toks[op],
               hint=readings + "\nPut brackets round the part that belongs together.", teach="value_order")

    def or_else(self, s, left, right):
        if not is_opt(left.type) and not self.needless(left):
            s.fail_span(f'{cap(left.text)} is never nothing here, so "or else" isn\'t needed.', left.span,
                        hint=f"Write just: {left.text}", teach="nothing_checks")
        want = base(left.type)
        right = self.settled(s, right, want)
        if base(right.type) != want:
            s.fail_span(
                f"{cap(left.text)} is {self.describe(want)}, but the stand-in {right.text} is {self.describe(right.type)}.",
                right.span, teach="fit",
            )
        lf, rf = left.fn, right.fn

        def fn(env):
            value = lf(env)
            return rf(env) if value is None else value
        out = Expr(right.type, fn)
        if left.sym is not None and right.sym is not None:
            out.sym = SOrElse(left.sym, right.sym, right.type)
        elif left.sym is not None or right.sym is not None:
            out.sym = self._opaque_sym(right.type, "this value can't be followed yet", left.sym, right.sym)
        return self.stamp(s, out, left.span[0], right.span[1])

    def sum(self, s):
        left = self.term(s)
        while True:
            tok = s.peek()
            if tok.is_punct("+") or tok.is_word("plus"):
                op = "+"
            elif tok.is_punct("-") or tok.is_word("minus"):
                op = "-"
            else:
                break
            s.next()
            left = self.arith(s, op, left, self.term(s))
        if s.at_words("clamped", "between"):
            s.next()
            s.next()
            low_e = self.sum(s)
            s.expect_word("and", hint='For example: "the score clamped between 0 and 100".', teach="rounding")
            high_e = self.sum(s)
            for side in (left, low_e, high_e):
                self.need(s, side)
            if left.type not in ("number", "money", "percent", "date") or low_e.type != left.type or high_e.type != left.type:
                s.fail_span(
                    f"Clamping needs matching numbers, money, percentages or dates: {left.text} is {self.describe(left.type)}, "
                    f"{low_e.text} is {self.describe(low_e.type)}, and {high_e.text} is {self.describe(high_e.type)}.",
                    (left.span[0], high_e.span[1]), teach="arith",
                )
            vf, lf, hf, ctype = left.fn, low_e.fn, high_e.fn, left.type
            out = Expr(left.type, lambda env, vf=vf, lf=lf, hf=hf, ct=ctype: clamp_value(vf(env), lf(env), hf(env), ct))
            if left.sym is not None and low_e.sym is not None and high_e.sym is not None:
                out.sym = SMinMax("min", SMinMax("max", left.sym, low_e.sym, left.type), high_e.sym, left.type)
            return self.stamp(s, out, left.span[0], high_e.span[1])
        return left

    def term(self, s):
        left = self.unary(s)
        while True:
            tok = s.peek()
            if tok.is_punct("*") or (tok.is_word("times") and s.peek(1).kind != "END"):
                op = "*"
                s.next()
            elif tok.is_punct("/"):
                op = "/"
                s.next()
            elif s.at_words("divided", "by"):
                op = "/"
                s.next()
                s.next()
            else:
                return left
            left = self.arith(s, op, left, self.unary(s))

    def unary(self, s):
        tok = s.peek()
        if tok.is_punct("-"):
            s.next()
            inner = self.unary(s)
            self.need(s, inner)
            if inner.type not in ("number", "money", "percent"):
                s.fail_span(f"I can't make {self.describe(inner.type)} negative: only a number, money or a "
                            "percentage can be.", inner.span, teach="arith")
            fn = inner.fn
            out = Expr(inner.type, lambda env: -fn(env))
            if inner.sym is not None:
                out.sym = SNeg(inner.sym, inner.type)
            return self.stamp(s, out, tok.col)
        expr = self.postfix(s, self.primary(s))
        if expr.type == "percent" and s.at_word("of"):
            s.next()
            amount = self.unary(s)
            self.need(s, amount)
            if amount.type not in ("number", "money"):
                s.fail_span(f"I can't take a percentage of {self.describe(amount.type)}: only of a number or money.",
                            amount.span, teach="percent")
            pf, bf = expr.fn, amount.fn
            out = Expr(amount.type, lambda env: pf(env) * bf(env))
            if expr.sym is not None and amount.sym is not None:
                out.sym = SBin("*", expr.sym, amount.sym, amount.type)
            expr = self.stamp(s, out, expr.span[0])
        return expr

    def need_text(self, s, expr, doing):
        self.need(s, expr)
        if expr.type != "text":
            s.fail_span(f"I can only {doing} text, but {expr.text} is {self.describe(expr.type)}.", expr.span,
                        teach="text_only")

    def postfix(self, s, expr):
        """'<text> in upper case', '<text> in lower case' and '<text> as a number'.

        They apply to the whole value before them, so "the length of the title
        in upper case" asks to upper-case a number, and is refused.
        """
        while True:
            if s.at_words("as", "before") and self.in_by_the_end:
                tok = s.peek()
                s.fail('Write "as it was" (not "as before") inside "By the end".', tok, teach="promise_form",
                       fix=swap(s.line, tok.col, s.peek(1).end, "as it was"))
            if s.at_words("as", "it", "was"):
                tok = s.peek()
                if not self.in_by_the_end:
                    s.fail('"as it was" can be written only inside "By the end".', tok, teach="promise_form")
                for _ in range(3):
                    s.next()
                if isinstance(expr.sym, SField) and expr.target is not None and expr.target[0] == "field":
                    if self.owner_tag(expr.target[1]) is None:
                        s.fail('"as it was" can only be used on a direct property of a role or named thing, not a chain.',
                               tok, teach="promise_form")
                    new = Expr(expr.type, expr.fn)
                    new.sym = SOldField(expr.sym.target, expr.sym.prop, expr.type)
                elif isinstance(expr.sym, SVar) and expr.target is not None and expr.target[0] == "var" and expr.sym.slot in self.globals.names:
                    new = Expr(expr.type, expr.fn)
                    new.sym = SOldVar(expr.sym.slot, expr.sym.name, expr.type)
                elif isinstance(expr.sym, SAnswer):
                    s.fail('"the answer" is produced at the end, so it has no earlier value for "as it was".',
                           tok, teach="promise_form")
                elif expr.target is not None and expr.target[0] == "prop":
                    s.fail(f'"{expr.text}" is a worked-out property; use "as it was" on stored properties instead.',
                           tok, teach="promise_form")
                elif isinstance(expr.sym, SVar) and expr.sym.slot not in self.globals.names:
                    where_txt = "while working this out" if self.workout is not None else "during the verb"
                    s.fail(f'"{expr.text}" never changes {where_txt}, so "as it was" isn\'t needed.',
                           tok, teach="promise_form")
                else:
                    s.fail('"as it was" comes straight after a stored property of a role or named thing, or a top-level variable.',
                           tok, teach="promise_form")
                expr = self.stamp(s, new, expr.span[0])
                continue
            if s.at_words("in", "upper", "case") or s.at_words("in", "lower", "case"):
                upper = s.peek(1).is_word("upper")
                self.need_text(s, expr, "change the case of")
                for _ in range(3):
                    s.next()
                new = Expr("text", self.case_fn(expr.fn, upper))
            elif s.at_words("joined", "with") and is_list(expr.type):
                self.need(s, expr)
                item = item_type(expr.type)
                if item not in ("text", "number", "money", "percent"):
                    s.fail_span(f"{cap(expr.text)} is {self.describe(expr.type)}, and only a list of text, numbers, "
                                "money or percentages can be joined into text yet.", expr.span, teach="list",
                                hint='Go through it with "For each" and fill each name into a text.')
                s.next()
                s.next()
                between = self.primary(s)
                self.need(s, between)
                if between.type != "text":
                    s.fail_span(f'"Joined with" takes text to put between the items, but {between.text} is '
                                f"{self.describe(between.type)}.", between.span, teach="text_only")
                lf, bf = expr.fn, between.fn
                new = Expr("text", lambda env, lf=lf, bf=bf, item=item:
                           bf(env).join(fmt(v, item) for v in lf(env)))
            elif s.at_word("rounded") and (s.at_words("rounded", "to", "the", "nearest")
                                           or s.at_words("rounded", "up", "to", "the", "nearest")
                                           or s.at_words("rounded", "down", "to", "the", "nearest")):
                said = s.next()
                how = "nearest"
                if s.at_word("up", "down"):
                    said = s.next()
                    how = said.low
                for _ in range(3):
                    s.next()
                one = s.peek()
                step = self.primary(s)
                self.need(s, expr)
                self.need(s, step)
                if expr.type not in ("number", "money", "percent") or step.type != expr.type:
                    s.fail_span(f"Rounding needs a number, money or a percentage, and a step of the same sort: "
                                f"{expr.text} is {self.describe(expr.type)}, and {step.text} is "
                                f"{self.describe(step.type)}.", (expr.span[0], step.span[1]), teach="arith")
                if expr.type == "number" and one.kind == "NUMBER" and one.value == 1 and s.prev_end(0) == one.end \
                        and self.linting(s.line):
                    words = s.line.text[expr.span[1]:said.end].strip()
                    to = s.toks[s.toks.index(said) + 1]
                    self.lint.warn(s.line, to.col, one.end - to.col,
                                   f'"{words}" alone rounds a number to a whole number, so "to the nearest 1" isn\'t '
                                   "needed.", None, "rounded_whole", swap(s.line, said.end, one.end, ""))
                vf, sf = expr.fn, step.fn
                new = Expr(expr.type, lambda env, vf=vf, sf=sf, how=how: rounded(vf(env), sf(env), how))
            elif s.at_word("rounded"):
                said = s.next()
                how = s.next().low if s.at_word("up", "down") else "nearest"
                self.need(s, expr)
                if expr.type in ("money", "percent"):
                    s.fail(f"{cap(expr.text)} is {self.describe(expr.type)}, so it is rounded to a step that has to "
                           "be said.", said, hint=f'For example: "{expr.text} {s.line.text[said.col:s.prev_end(0)]} '
                                                  f'to the nearest {"$1" if expr.type == "money" else "1%"}".',
                           teach="rounded_whole")
                if expr.type != "number":
                    s.fail_span(f"Rounding needs a number, but {expr.text} is {self.describe(expr.type)}.", expr.span,
                                teach="arith")
                vf = expr.fn
                new = Expr("number", lambda env, vf=vf, how=how: rounded(vf(env), Fraction(1), how))
            elif s.at_words("raised", "to", "the", "power", "of"):
                for _ in range(5):
                    s.next()
                exponent = self.primary(s)
                for side in (expr, exponent):
                    self.need(s, side)
                    if side.type != "number":
                        s.fail_span(f"A power is taken of plain numbers, but {side.text} is "
                                    f"{self.describe(side.type)}.", side.span, teach="arith")
                vf, ef = expr.fn, exponent.fn
                new = Expr("number", lambda env, vf=vf, ef=ef: power(vf(env), ef(env)))
            elif s.at_words("as", "a", "number") and base(expr.type) in self.choice_sets:
                for _ in range(3):
                    s.next()
                places = {display: Fraction(place)
                          for place, display in enumerate(self.choice_sets[base(expr.type)].displays, 1)}
                fn = expr.fn
                def as_num(env, fn=fn, places=places):
                    v = fn(env)
                    return places.get(v.tag if isinstance(v, TaggedValue) else v)
                new = Expr(opt("number") if is_opt(expr.type) else "number", as_num)
            elif s.at_word("as") and s.peek(1).is_word("a", "an") and self.pattern_ahead(s, 2):
                new = self.read_as_match(s, expr)
            elif s.at_word("as") and self.type_after_as(s):
                new = self.read_as(s, expr)
            elif s.at_words("days", "after") or s.at_words("days", "before") or s.at_words("day", "after") or s.at_words("day", "before"):
                sign = 1 if s.peek(1).is_word("after") else -1
                s.next()
                s.next()
                base_date = self.primary(s)
                self.need(s, expr)
                self.need(s, base_date)
                if expr.type != "number" or base_date.type != "date":
                    s.fail_span("Shifting a date needs a whole number of days and a date.", (expr.span[0], base_date.span[1]), teach="types")
                df, nf = base_date.fn, expr.fn
                new = Expr("date", lambda env, df=df, nf=nf, sign=sign: date_add_days(df(env), sign * nf(env)))
            elif s.at_words("from", "json", "as"):
                self.need_text(s, expr, "read from json")
                for _ in range(3):
                    s.next()
                s.eat_word("a", "an")
                if s.eat_punct("("):
                    want_t = self.read_type_spec(s, allow_opt=False)
                    s.expect_punct(")")
                else:
                    want_t = self.read_type_spec(s, allow_opt=False)
                spec, defs = self.json_type_spec_with_defs(s, want_t)
                tf = expr.fn
                new = Expr(opt(want_t), lambda env, tf=tf, spec=spec, defs=defs: from_json_text(tf(env), spec, defs))
            elif (s.at_words("in", "order") or s.at_words("in", "reverse", "order")) and (is_list(expr.type) or is_set(expr.type)):
                new = self.list_ordered(s, expr)
            elif s.at_words("split", "by") and base(expr.type) == "text":
                self.need_text(s, expr, "split")
                s.next()
                s.next()
                sep = self.primary(s)
                self.need_text(s, sep, "split by")
                tf, sf = expr.fn, sep.fn
                def split_fn(env, tf=tf, sf=sf):
                    delim = sf(env)
                    if delim == "":
                        raise EnglishError("Text can't be split by an empty separator.", stage="run",
                                           recoverable=True, teach="text_only")
                    return tuple(tf(env).split(delim))
                new = Expr(LIST + "text", split_fn)
            elif s.at_word("trimmed") and base(expr.type) == "text":
                self.need_text(s, expr, "trim")
                s.next()
                tf = expr.fn
                new = Expr("text", lambda env, tf=tf: tf(env).strip())
            elif s.at_words("with", "each"):
                new = self.replaced(s, expr)
            else:
                return expr
            expr = self.stamp(s, new, expr.span[0])

    def json_type_spec_with_defs(self, s, type_):
        defs = {}
        spec = self.json_type_spec(s, type_, defs)
        return spec, defs

    def json_type_spec(self, s, type_, defs=None):
        if is_opt(type_):
            return ("opt", self.json_type_spec(s, base(type_), defs))
        if type_ in ("text", "number", "money", "percent", YES_NO, "date"):
            return (type_,)
        if type_ in self.choice_sets:
            cs = self.choice_sets[type_]
            if getattr(cs, "payloads", None) and any(cs.payloads.values()):
                if defs is None:
                    s.fail(f'"{self.type_text(type_)}" has variants with properties, which cannot be read from plain json directly.', teach="types")
                ref_key = f"union:{cs.name}"
                if ref_key not in defs:
                    defs[ref_key] = None
                    variants = {}
                    for choice, display in zip(cs.choices, cs.displays):
                        pfields = cs.payloads.get(choice, {})
                        if pfields:
                            variants[display] = tuple((fn, self.json_type_spec(s, ft, defs)) for fn, ft in pfields.items())
                        else:
                            variants[display] = ()
                    defs[ref_key] = ("union", cs.name, variants)
                return ("ref", ref_key)
            return ("choice", tuple(cs.displays))
        if type_ in self.kinds and self.kinds[type_].is_record:
            if defs is None:
                s.fail(f'"{self.type_text(type_)}" cannot be read from plain json directly.', teach="types")
            K = self.kinds[type_]
            ref_key = f"record:{K.name}"
            if ref_key not in defs:
                defs[ref_key] = None
                fields = tuple((fn, self.json_type_spec(s, ft, defs)) for fn, ft in K.fields.items())
                defs[ref_key] = ("record", K.name, fields)
            return ("ref", ref_key)
        if is_list(type_):
            return ("list", self.json_type_spec(s, item_type(type_), defs))
        if is_set(type_):
            return ("set", self.json_type_spec(s, set_item_type(type_), defs))
        if is_map(type_):
            kt, vt = map_types(type_)
            return ("map", self.json_type_spec(s, kt, defs), self.json_type_spec(s, vt, defs))
        s.fail(
            f'"{self.type_text(type_)}" can\'t be read with "from json as".',
            hint="Use text, number, money, percent, yes or no, date, a choice set, a record, list, set or map.",
            teach="types",
        )

    def list_ordered(self, s, expr):
        self.need(s, expr)
        s.next()
        rev = s.eat_word("reverse")
        s.expect_word("order")
        item = set_item_type(expr.type) if is_set(expr.type) else item_type(expr.type)
        out_type = LIST + item
        lf = expr.fn
        if s.eat_word("of"):
            if item not in self.kinds:
                s.fail_span(f'"in order of" needs a list or set of things, not {self.describe(expr.type)}.', expr.span, teach="list")
            match = self.match_member(s, item)
            if not match:
                s.fail(f'I don\'t know that property of {article(self.kinds[item].word)}.', s.peek(), teach="unknown_property")
            fname, count = match
            for _ in range(count):
                s.next()
            K = self.kinds[item]
            if K.is_record:
                if fname in K.fields:
                    ftype = K.fields[fname]
                    getter = lambda env, t, f=fname: t.field(f)
                else:
                    prop = K.props[fname]
                    ftype = prop.type
                    getter = lambda env, t, p=prop: p.fn(env.world, t)
            elif fname == "name":
                ftype = "text"
                getter = lambda env, t: alive(t).name
            elif fname in K.fields:
                ftype = K.fields[fname]
                getter = lambda env, t, f=fname: alive(t).fields[f]
            else:
                prop = K.props[fname]
                ftype = prop.type
                getter = lambda env, t, p=prop: p.fn(env.world, alive(t))
            if base(ftype) not in ("number", "money", "percent", "time", "date", "text"):
                s.fail(f'"{fname}" is {self.describe(ftype)}, which cannot be ordered.', teach="compare_kinds")
            is_txt = base(ftype) == "text"
            def key_fn(env, thing):
                v = getter(env, thing)
                if v is None:
                    return (1, "")
                return (0, v.casefold() if is_txt else v)
            return Expr(out_type, lambda env, lf=lf, rev=rev: tuple(sorted(lf(env), key=lambda t: key_fn(env, t), reverse=rev)))
        if item not in ("number", "money", "percent", "time", "date", "text"):
            s.fail_span(f"Only lists or sets of numbers, money, percentages, times, dates or text can be put in order without a property.", expr.span, teach="list")
        if item == "text":
            return Expr(out_type, lambda env, lf=lf, rev=rev: tuple(sorted(lf(env), key=lambda v: v.casefold(), reverse=rev)))
        return Expr(out_type, lambda env, lf=lf, rev=rev: tuple(sorted(lf(env), reverse=rev)))

    def type_after_as(self, s, offset=0):
        """'as text', 'as money', 'as yes or no', 'as a number', 'as a percent', 'as a <set of choices>':
        (the type, how many words from "as"), or None. A pattern is read by read_as_match."""
        nxt = s.peek(offset + 1)
        if nxt.is_word("text", "money"):
            return nxt.low, 2
        if nxt.is_word("yes") and s.peek(offset + 2).is_word("or") and s.peek(offset + 3).is_word("no"):
            return YES_NO, 4
        if not nxt.is_word("a", "an"):
            return None
        word = s.peek(offset + 2)
        if word.is_word("number", "percent", "date"):
            return word.low, 3
        if word.kind == "WORD" and word.low in self.choice_names:
            return self.choice_names[word.low].name, 3
        return None

    def read_as(self, s, expr):
        """'<value> as <type>': a text read as a person's reply is, or nothing if it can't be; a number
        as money and money as a number, kept; a choice as its place and a place as its choice; and
        anything that can be said, as text."""
        start = s.next()
        want, count = self.type_after_as(s, -1)
        for _ in range(count - 1):
            s.next()
        span = (start.col, s.prev_end(start.col))
        written = s.line.text[span[0]:span[1]]
        self.need(s, expr)
        have, fn = expr.type, expr.fn
        if want == "text":
            if is_list(have):
                s.fail_span(f"{cap(expr.text)} is {self.describe(have)}, and a list can't be said as text yet.",
                            expr.span, hint='Join it first: "... joined with ", "".', teach="list")
            if have == "text":
                s.fail_span(f"{cap(expr.text)} is text already.", span, teach="conversion",
                            fix=swap(s.line, expr.span[1], span[1], ""))
            return Expr("text", lambda env: fmt(fn(env), have))
        if have == "text":
            if want == "date":
                return Expr(opt("date"), lambda env: parse_date(fn(env)))
            if want in self.choice_sets:
                displays = {choice: display for choice, display in
                            zip(self.choice_sets[want].choices, self.choice_sets[want].displays)}
                return Expr(opt(want), lambda env: displays.get(" ".join(fn(env).split()).lower()))
            return Expr(opt(want), lambda env: read_reply(fn(env), want))
        if {have, want} == {"number", "money"}:
            return Expr(want, fn)
        if have == "number" and want in self.choice_sets:
            displays = self.choice_sets[want].displays

            def chosen(env):
                place = fn(env)
                return displays[int(place) - 1] if place.denominator == 1 and 1 <= place <= len(displays) else None
            return Expr(opt(want), chosen)
        if have == want:
            s.fail_span(f"{cap(expr.text)} is {self.describe(have)} already.", span, teach="conversion",
                        fix=swap(s.line, expr.span[1], span[1], ""))
        roads = ("Text can be read as a number, money, a percent, yes or no, a choice or a pattern; a number "
                 "as money and money as a number; a choice as a number and a number as a choice; and anything "
                 "but a list as text.")
        if want == "percent" and have in ("number", "money"):
            roads = "Say which is meant with arithmetic: 5 * 1% is 5%, and 0.05 * 100% is 5%."
        elif have in self.kinds:
            roads = f"A thing is read only as text, which gives its name: {expr.text} as text."
        s.fail_span(f'{cap(expr.text)} is {self.describe(have)}, so it can\'t be read {written}.', span,
                    hint=roads, teach="conversion")

    def read_as_match(self, s, expr):
        """'<text> as a <pattern>': the match, if the whole text is one, or nothing."""
        self.need_text(s, expr, "read as a pattern")
        s.next()
        s.next()
        pattern, count = self.pattern_ahead(s)
        for _ in range(count):
            s.next()
        fn, program, parts = expr.fn, pattern.program, pattern.parts

        def matched(env):
            text = fn(env)
            match = pattern_match(program, text, 0, True, True)
            return None if match is None else found_in(text, match, parts)
        return Expr(opt(pattern.kind), matched)

    def replaced(self, s, expr):
        """'<text> with each <pattern> replaced by <text>': inside the replacement, "the <pattern>"
        is the match being replaced."""
        self.need_text(s, expr, "replace inside")
        s.next()
        s.next()
        pattern, program = self.pattern_used(s, "with each", article=False)
        s.expect_word("replaced", hint='For example: "the name with each "é" replaced by "e"".', teach="pattern_use")
        s.expect_word("by", hint='For example: "the name with each "é" replaced by "e"".', teach="pattern_use")
        saved = self.scope
        if pattern is not None:
            self.scope = Scope(saved)
            self.scope.names[pattern.name] = Binding(pattern.name, pattern.kind)
        try:
            value = self.primary(s)
        finally:
            self.scope = saved
        self.need(s, value)
        if value.type != "text":
            s.fail_span(f"What replaces a match is text, but {value.text} is {self.describe(value.type)}.", value.span,
                        hint="Bracket a longer replacement: replaced by (the filling for the placeholder).",
                        teach="pattern_use")
        tf, rf = expr.fn, value.fn
        name, parts = (pattern.name, pattern.parts) if pattern is not None else (None, [])

        def fn(env):
            text = tf(env)

            def replacement(match):
                inner = Env(env)
                inner.vars[name] = found_in(text, match, parts)
                return rf(inner)
            return pattern_replaced(program, text, replacement)
        return Expr("text", fn)

    @staticmethod
    def case_fn(fn, upper):
        if upper:
            return lambda env: fn(env).upper()
        return lambda env: fn(env).lower()

    def arith(self, s, op, left, right):
        self.need(s, left)
        self.need(s, right)
        lt, rt = left.type, right.type
        result = None
        if op in "+-":
            if lt == rt and lt in ("number", "money", "percent", "time"):
                result = lt
        elif op == "*":
            if lt == rt == "number":
                result = "number"
            elif {lt, rt} == {"money", "number"}:
                result = "money"
            elif {lt, rt} == {"percent", "number"}:
                result = "percent"
            elif {lt, rt} == {"time", "number"}:
                result = "time"
        else:
            if lt == rt and lt in ("number", "money", "percent", "time"):
                result = "number"
            elif lt in ("money", "percent", "time") and rt == "number":
                result = lt
        span = (min(left.span[0], right.span[0]), max(left.span[1], right.span[1]))
        if result is None:
            L, R = self.describe(lt), self.describe(rt)
            message = {
                "+": f"I can't add {R} to {L}.",
                "-": f"I can't subtract {R} from {L}.",
                "*": f"I can't multiply {L} by {R}.",
                "/": f"I can't divide {L} by {R}.",
            }[op]
            hint = None
            for side, other in ((left, right), (right, left)):
                if side.literal and side.type == "number" and other.type == "money" and op in "+-":
                    hint = f"If you meant money, write ${side.text}."
            s.fail_span(message, span, hint, teach="arith")
        lf, rf = left.fn, right.fn
        if op == "+":
            fn = lambda env: lf(env) + rf(env)
        elif op == "-":
            fn = lambda env: lf(env) - rf(env)
        elif op == "*":
            fn = lambda env: lf(env) * rf(env)
        else:
            zero = "$0" if right.type == "money" else "0"
            check = f"{right.text} was {zero}. Check it first: If {right.text} is not {zero}:"

            def fn(env):
                divisor = rf(env)
                if divisor == 0:
                    raise EnglishError("I can't divide by zero.", stage="run", recoverable=True, teach="zero",
                                       hint=check)
                return lf(env) / divisor
        out = Expr(result, fn)
        if left.sym is not None and right.sym is not None:
            out.sym = SBin(op, left.sym, right.sym, result)
        elif left.sym is not None or right.sym is not None:
            out.sym = self._opaque_sym(result, "this arithmetic can't be followed yet", left.sym, right.sym)
        return self.stamp(s, out, span[0], span[1])

    def _opaque_sym(self, type_, reason, *children):
        nested = tuple(c for c in children if c is not None)
        return SUnknown(type_, reason, nested) if nested else None

    def _is_pure_const_sym(self, sym):
        if isinstance(sym, SConst):
            return True
        if isinstance(sym, SVar):
            return sym.slot in self.fixed_syms
        if isinstance(sym, (SNeg, SAbs)):
            return self._is_pure_const_sym(sym.inner)
        if isinstance(sym, (SBin, SMinMax)):
            return self._is_pure_const_sym(sym.left) and self._is_pure_const_sym(sym.right)
        return False

    def in_brackets(self, s, read):
        """Inside brackets an 'and whose' belongs to the group there."""
        start = s.i
        s.next()
        outside = self.in_thing_whose
        self.in_thing_whose = 0
        try:
            value = read(s)
        finally:
            self.in_thing_whose = outside
        if value is None:  # looking for a bracketed group, but this is an ordinary value
            s.i = start
            return None
        s.expect_punct(")")
        return value

    def primary(self, s, dangling_ok=False, keep=False):
        tok = s.peek()
        start, first = tok.col, s.i
        if tok.kind == "NUMBER" and s.peek(1).kind == "WORD" and s.peek(1).low in TIME_UNITS:
            s.next()
            value = tok.value * TIME_UNITS[s.next().low]
            expr = Expr("time", lambda env: value, literal=True)
        elif tok.kind in ("NUMBER", "MONEY", "PERCENT"):
            s.next()
            value = tok.value
            expr = Expr(tok.kind.lower(), lambda env: value, literal=True)
            expr.sym = SConst(value, tok.kind.lower())
        elif tok.kind == "STRING":
            s.next()
            expr = self.template(s, tok)
            if expr.literal:
                expr.sym = SConst(expr.fn(None), "text")
        elif tok.is_punct("("):
            expr = self.in_brackets(s, self.bracket_expr)
        elif tok.is_word("today") and not self.match_words(s, self.scope.visible()) and not self.match_words(s, self.names):
            if self.rule_for is not None:
                self.rule_refuses(s, (tok.col, tok.end), '"today"', hint="A rule cannot depend on the calendar date.")
            s.next()
            expr = Expr("date", lambda env: today_date(env.world))
        elif tok.is_punct("-") and s.peek(1).kind in ("NUMBER", "MONEY", "PERCENT", "WORD", "PUNCT") \
                and not s.peek(1).is_punct("-"):
            # A minus sign in front of a single value, wherever a single value may stand: "the double of -3".
            s.next()
            inner = self.primary(s)
            self.need(s, inner)
            if inner.type not in ("number", "money", "percent"):
                s.fail_span(f"I can't make {self.describe(inner.type)} negative: only a number, money or a "
                            "percentage can be.", inner.span, teach="arith")
            fn = inner.fn
            expr = Expr(inner.type, lambda env: -fn(env))
            if inner.sym is not None:
                expr.sym = SNeg(inner.sym, inner.type)
        elif tok.kind == "WORD" and tok.low in self.unit.aliases and s.peek(1).kind == "POS":
            alias_unit = self.unit.aliases[tok.low]
            s.next()
            s.next()
            expr = self.qualified_primary(s, alias_unit, start)
        elif tok.kind == "WORD":
            if tok.low in POSSESSIVES:
                s.next()
                owner = self.stamp(s, self.pronoun(s, tok), start)
                match = self.match_member(s, owner.type)
                if not match:
                    self.no_member(s, owner.type)
                expr = self.member(s, owner, match)
            elif tok.low in PRONOUNS:
                s.next()
                expr = self.pronoun(s, tok)
            elif tok.low == "the":
                expr = self.the_phrase(s)
            elif tok.low == "nothing":
                s.next()
                expr = Expr("nothing", lambda env: None, literal=True)
                expr.sym = SConst(None, "nothing")
            elif tok.low in ("yes", "no"):
                s.next()
                truth = tok.low == "yes"
                expr = Expr(YES_NO, lambda env: truth, literal=True)
                expr.sym = SConst(truth, YES_NO)
            elif tok.low == "whether":
                s.next()
                first = s.peek()
                found = self.cond_atom(s)  # one comparison, or a bracketed condition
                if s.at_word("and", "or"):
                    bracketed = first.is_punct("(") and self.rest_end(s, first) == s.toks[s.i - 1].col
                    if not bracketed:
                        self.whether_mixed(s, tok, first, s.peek())
                cond = found.fn
                expr = Expr(YES_NO, lambda env: bool(cond(env)))
                if found.sym is not None:
                    expr.sym = SWhether(found.sym)
            elif s.at_words("a", "list", "of") or s.at_words("an", "empty", "list", "of"):
                s.fail("A list can be written out only as the whole value of \"Let\", \"Set\", a \"whose\" part or "
                       "\"The answer is\", so that its commas and \"and\" can't be taken for anything else.", tok,
                       hint='Make it first: "Let the scores be a list of 3, 8 and 5." Then use "the scores".',
                       teach="list")
            elif tok.low in ("a", "an") and s.peek(1).is_word("new"):
                s.fail(
                    'A new thing can only be made as the whole value of "Let", or with "There is a new ...".', tok,
                    hint='For example: "Let the chick be a new dragon whose age is 0."', teach="new_thing",
                )
            else:
                expr = None
                if tok.low in ("item", "letter") and not (self.match_words(s, self.names) or ("", 0))[1] > 1 \
                        and not (self.match_words(s, self.scope.visible()) or ("", 0))[1] > 1:
                    expr = self.list_item(s)
                elif tok.low in ("letters", "items") and not (self.match_words(s, self.names) or ("", 0))[1] > 1 \
                        and not (self.match_words(s, self.scope.visible()) or ("", 0))[1] > 1:
                    expr = self.slice_phrase(s)
                if expr is None:
                    expr = self.bare_name(s)
        else:
            self.no_value(s, tok)
        self.stamp(s, expr, start)
        while s.peek().kind == "POS":
            if base(expr.type) in self.choice_sets and self.choice_sets[base(expr.type)].payloads:
                cset = self.choice_sets[base(expr.type)]
                narrowed = None
                if expr.key is not None:
                    for item in self.present:
                        if isinstance(item, tuple) and len(item) == 4 and item[0] == "variant" and item[1] == expr.key and item[2] == cset.name:
                            narrowed = item[3]
                            break
                if narrowed is None:
                    s.fail_span(
                        f'{cap(expr.text)} is {self.describe(expr.type)}: narrow which variant it is first with "Depending on" or "If {expr.text} is ...:".',
                        expr.span, teach="case_form",
                    )
                pfields = cset.payloads.get(narrowed, {})
                match = self.match_words(s, list(pfields), 1)
                if not match:
                    ftok = s.peek(1)
                    known = ", ".join(pfields) if pfields else "no properties"
                    s.fail(f'Variant "{narrowed}" of {self.describe(cset.name)} has no "{ftok.text}" (it has {known}).',
                           ftok, teach="unknown_property")
                s.next()
                fname, count = match
                for _ in range(count):
                    s.next()
                ftype = pfields[fname]
                ofn = expr.fn
                expr = self.stamp(s, Expr(ftype, lambda env, ofn=ofn, fname=fname: ofn(env).field(fname)), start)
                continue
            if base(expr.type) not in self.kinds:
                s.fail_span(f"{cap(expr.text)} is {self.describe(expr.type)}, so it has no properties.", expr.span,
                            teach="props_of")
            match = self.match_member(s, expr.type, 1)
            if not match:
                if dangling_ok:
                    break
                self.no_member(s, expr.type, 1)
            s.next()
            expr = self.member(s, expr, match, start)
        if keep or (self.keep_match == (s, first) and (s.at_end() or s.at_words("or", "else", "fail"))):
            return expr
        return self.as_text(expr)

    def as_text(self, expr):
        """What a pattern matched, used as the text it matched: as the whole value of "Let" or the
        list of "For each", and before "'s", it stays a match, whose parts can be reached."""
        type_ = expr.type
        if (item_type(type_) if is_list(type_) else base(type_)) not in self.match_kinds:
            return expr
        text = Expr(LIST + "text" if is_list(type_) else ("text?" if is_opt(type_) else "text"), expr.fn)
        text.text, text.span, text.key, text.check = expr.text, expr.span, expr.key, expr.check
        text.matched = None if is_list(type_) else base(type_)
        return text

    def no_value(self, s, tok):
        """Refuse a sentence where a value belongs and there is none."""
        if tok.kind == "END":
            s.fail("The sentence stops too soon: it needs a value here to finish it.", tok,
                   hint="A value is a number, money, quoted text, or a name.", teach="value_needed")
        s.fail(f'This needs a value here, and "{tok.text}" is not one.', tok,
               hint="A value is a number, money, quoted text, or a name.", teach="value_needed")

    def read_binding(self, binding):
        binding.reads += 1
        if self.judgement_reads is not None:
            self.judgement_reads.add(binding.slot)

    def pronoun(self, s, tok):
        candidates = [b for b in self.scope.visible().values() if b.focus]
        if not candidates:
            s.fail(
                f'"{tok.text}" doesn\'t refer to anything here.', tok,
                hint='A pronoun needs one thing in view: use it inside "For each ...", "To ..." or a definition.',
                teach="pronoun",
            )
        if len(candidates) > 1:
            suffix = "" if tok.low in PRONOUNS else "'s"
            if suffix and s.peek().kind == "WORD":
                suffix += " " + s.peek().text
            readings = "\n".join(f"  ({k}) the {b.name}{suffix}" for k, b in enumerate(candidates, 1))
            s.fail(
                f'"{tok.text}" can be read {len(candidates) if len(candidates) > 2 else "two"} ways here:', tok,
                hint=f"{readings}\nSay which one, such as \"the {candidates[0].name}{suffix}\".", teach="pronoun",
            )
        b = candidates[0]
        self.read_binding(b)
        self.note(f'"{tok.text}" → the {b.name}')
        slot = b.slot
        expr = Expr(b.type, lambda env: env.get(slot))
        expr.key = ("var", slot)
        expr.sym = SVar(slot, b.name, b.type)
        return expr

    def variable(self, s, match):
        name, count = match
        start = s.peek().col
        for _ in range(count):
            s.next()
        b = self.scope.find(name)
        if self.rule_for is not None and b.slot != self.rule_for and not b.fixed:
            self.rule_refuses(s, (start, s.prev_end(start)), f'the variable "{name}"',
                              hint=f'Make it with "always" ("Let {name} always be ..."), or write the value itself.')
        self.read_binding(b)
        self.affects(None, ("var", b), b)
        slot = b.slot  # where the value is kept: the name, unless it is a private one of this file
        expr = Expr(b.type, lambda env: env.get(slot))
        expr.key = ("var", slot)
        expr.sym = SVar(slot, b.name, b.type)
        if b.let:
            expr.target = ("var", slot)
        elif b.fixed:
            expr.target = ("fixed", slot)
        return self.settle(expr)

    def bare_name(self, s):
        match = self.match_words(s, self.names)
        if match:
            key, count = match
            start = s.peek().col
            for _ in range(count):
                s.next()
            entry = self.names[key]
            self.rule_refuses(s, (start, s.prev_end(start)), f"another thing, {entry[0]}")
            slot = entry.slot
            expr = Expr(entry[1], lambda env: env.world.named[slot])
            expr.key = ("thing", slot)
            expr.sym = SConst(slot, entry[1])
            return expr
        match = self.match_words(s, self.choice_words)
        if match:
            key, count = match
            tok = s.peek()
            for _ in range(count):
                s.next()
            res = self.choice_value(key)
            if not self.in_tag_compare and res.type in self.choice_sets:
                cset = self.choice_sets[res.type]
                pfields = cset.payloads.get(key)
                if pfields:
                    display = res.fn(None)
                    missing = [f for f, t in pfields.items() if not is_opt(t)]
                    if missing:
                        s.fail(f'"{display}" needs {join_words(article(m) for m in missing)}.', tok,
                               hint=f'Write: {display} whose {missing[0]} is ...', teach="choices_form")
                    defaults = tuple((f, None) for f in pfields)
                    return Expr(res.type, lambda env, d=display, fs=defaults: TaggedValue(d, fs), literal=True)
            return res
        match = self.match_words(s, self.scope.visible())
        if match:
            return self.variable(s, match)
        self.unknown(s)

    def unknown(self, s, the=False):
        tok = s.peek()
        shown = f"the {tok.text}" if the else tok.text
        if tok.kind != "WORD":
            self.no_value(s, tok)
        self.hidden_here(s)
        if not the and tok.low in VALUE_WORDS:
            word = VALUE_WORDS[tok.low].split('"')[1]
            s.fail(f'EnglishScript has no "{tok.text}".', tok, hint=f"Write {VALUE_WORDS[tok.low]}.", teach="values",
                   fix=s.replace(tok, word))
        after = s.peek(1)
        if after.is_punct("(") and after.col == tok.end and not self.defined_word(tok.low):
            s.fail(f'EnglishScript has no function calls like "{tok.text}(...)".', tok,
                   hint='A worked-out value is a phrase, such as "the bounty for Smaug";\n'
                        'define one with "To work out the bounty (money) for a dragon:".', teach="call")
        noun = self.nouns.get(tok.low)
        if noun:
            kind = noun[0]
            named = [disp for disp, k in self.names.values() if k == kind]
            hint = f'Name one ({join_words(some_of(named), "or")}), or' if named else "You could"
            word = self.word_of(kind)
            s.fail(
                f'Which {word}? Nothing here says which one "{shown}" is.', tok,
                hint=f'{hint} go through them with "For each {word}:".', teach="the_noun",
            )
        variables = [n for n in self.scope.visible() if not n.startswith("\0")]
        if the:
            self.misspelt(s, tok, [n for n in variables + list(self.workouts) if " " not in n], "unknown_variable")
            if tok.low in self.member_names:
                s.fail(f'"{tok.text}" is a property, so it needs an owner, as in "the {tok.text} of ..." or '
                       f'"its {tok.text}".', tok, teach="unknown_property")
            name = []
            for word in s.toks[s.i:]:
                if word.kind != "WORD" or word.low in KEYWORDS:
                    break
                name.append(word.text)
            name = " ".join(name)
            start = "..."
            if s.toks[0].is_word("add", "subtract", "multiply", "divide"):
                start = "$0" if any(t.kind == "MONEY" for t in s.toks) else "0"
            hint = f"Make it first, with a sentence such as: Let the {name} be {start}."
            if variables:
                hint += "\nVariables in view: " + ", ".join(f"the {n}" for n in some_of(variables, tok.text)) + "."
            s.fail(f'I don\'t know "the {name}": no sentence before this one has made it.', tok,
                   hint=hint, teach="unknown_variable")
        things = [disp for disp, _ in self.names.values()]
        self.misspelt(s, tok, things + [n for n in variables if " " not in n], "unknown")
        if tok.low in self.member_names:
            s.fail(f'"{tok.text}" is a property, so it needs an owner, as in "...\'s {tok.text}" or '
                   f'"its {tok.text}".', tok, teach="unknown_property")
        if tok.low in self.adjective_names:
            s.fail(f'"{tok.text}" is an adjective, so it comes after "is", as in "If Smaug is {tok.text}:".', tok,
                   teach="value_needed")
        known = some_of(things, tok.text) + [f"the {n}" for n in some_of(variables, tok.text)]
        s.fail(
            f'I don\'t know what "{shown}" refers to.', tok,
            hint=("Names in view: " + ", ".join(known) + ".") if known else "Nothing has been given a name yet.",
            teach="unknown",
        )

    def the_phrase(self, s):
        the = s.next()
        if s.at_word("answer") and not s.peek(1).is_word("of"):
            ret_type = (
                self.workout.type if self.workout is not None else
                (self.verb.return_type if (self.verb is not None and self.verb.return_type is not None) else None)
            )
            if self.in_by_the_end and ret_type is not None:
                s.next()
                expr = Expr(ret_type, lambda env: None)
                expr.sym = SAnswer(ret_type)
                return expr
            if self.in_by_the_end and ret_type is None:
                s.fail('"the answer" belongs in "By the end" of a "To work out" value or a verb with ", giving (...)"; this verb has no answer.',
                       s.peek(), teach="promise_form")
            if (self.match_words(s, self.scope.visible()) is None
                    and self.match_words(s, self.names) is None
                    and self.match_words(s, self.workouts) is None):
                s.fail('"the answer" can only be used inside "By the end" of a "To work out" value.',
                       s.peek(), teach="promise_form")
        if self.rule_for is not None:
            # In a rule, "the" may start only a variable or "the <property> of ...".
            j = s.i
            while s.toks[j].kind == "WORD" and s.toks[j].low != "of":
                j += 1
            name = " ".join(t.low for t in s.toks[s.i:j])
            plain = self.match_words(s, self.scope.visible()) or (
                name in self.member_names and s.toks[j].is_word("of") and name not in self.workouts) or (
                s.peek().kind == "WORD" and s.peek().low not in KEYWORDS and not self.defined_word(s.peek().low)
                and not s.peek().is_word("length", "words", "lines", "first", "last", "total", "problem"))
            if not plain:
                self.rule_refuses(s, (the.col, s.toks[max(j - 1, s.i)].end), f'"{s.line.text[the.col:s.toks[max(j - 1, s.i)].end]}"',
                                  hint="A worked-out value, a count or a total reads other things.")
        if s.at_words("number", "of", "entries", "in"):
            for _ in range(4):
                s.next()
            mapping = self.primary(s)
            self.need(s, mapping)
            if not is_map(mapping.type):
                s.fail_span(f"{cap(mapping.text)} is {self.describe(mapping.type)}, not a map.", mapping.span, teach="types")
            mf = mapping.fn
            return Expr("number", lambda env: Fraction(len(mf(env))))
        if s.at_words("number", "of", "items", "in"):
            for _ in range(4):
                s.next()
            items = self.primary(s)
            self.need(s, items)
            if not (is_list(items.type) or is_set(items.type)):
                s.fail_span(f"{cap(items.text)} is {self.describe(items.type)}, not a list or a set.", items.span,
                            hint=f'To count a group of things, write "the number of" and the plural, '
                                 f'such as "the number of dragons".', teach="list")
            lf = items.fn
            return Expr("number", lambda env: Fraction(len(lf(env))))
        if s.at_words("number", "of"):
            s.next()
            s.next()
            coll = self.collection(s, plural=True, value_start=the.col)
            cf = coll.fn
            return Expr("number", lambda env: Fraction(len(cf(env))))
        extra = self.modern_the_phrase(s, the)
        if extra is not None:
            return extra
        found = self.list_phrase(s, the) or self.number_phrase(s, the) or self.choice_step(s)
        if found:
            return found
        table = self.match_words(s, self.fact_tables)
        if table and s.peek(table[1]).is_word("for"):
            name, count = table
            for _ in range(count + 1):
                s.next()
            if self.fact_tables[name].keys:
                return self.keyed_lookup(s, self.fact_tables[name])
            key = self.primary(s)
            self.need(s, key)
            if key.type != "text":
                s.fail_span(f"A fact table key must be text, but {key.text} is {self.describe(key.type)}.", key.span)
            lookup = self.fact_tables[name]
            kf = key.fn
            if lookup.threshold:
                s.expect_word("at", 'A threshold fact table lookup needs "at" and a number.')
                level = self.primary(s)
                self.need(s, level)
                if level.type != "number":
                    s.fail_span(f"A fact table threshold must be a number, but {level.text} is {self.describe(level.type)}.", level.span)
                lf = level.fn
                def find_row(env):
                    candidates = lookup.rows.get(kf(env), {})
                    limit = lf(env)
                    threshold = max((n for n in candidates if n <= limit), default=None)
                    return candidates.get(threshold)
                return Expr(opt(lookup.kind), find_row)
            return Expr(opt(lookup.kind), lambda env: lookup.rows.get(kf(env)))
        found = self.pattern_phrase(s)
        if found:
            return found
        found = self.file_phrase(s)
        if found:
            return found
        match = self.match_words(s, self.workouts)
        if match:
            return self.use_workout(s, match)
        found = self.letters_phrase(s) or self.text_of_phrase(s)
        if found:
            return found
        if s.at_word("problem"):
            problem = s.next()
            if not self.scope.find(PROBLEM):
                s.fail('"The problem" only means something inside an "If that fails:" block.', problem,
                       teach="place")
            expr = Expr("text", lambda env: env.get(PROBLEM))
            expr.key = ("var", PROBLEM)  # so that "the problem is a broken rule" can be told (tail)
            return expr
        tok = s.peek()
        singular_kind = tok.kind == "WORD" and tok.low in self.nouns and not self.nouns[tok.low][1]
        if singular_kind and s.peek(1).is_word("called"):
            return self.find_by_name(s)
        # "the <member> of <owner>"  and  "the total <member> of <group>"
        total = s.at_word("total")
        j = s.i + (1 if total else 0)
        words = []
        while s.toks[j].kind == "WORD" and s.toks[j].low != "of":
            words.append(s.toks[j].low)
            j += 1
        name = " ".join(words)
        if words and s.toks[j].is_word("of") and name in self.member_names:
            name_tok = s.toks[j - len(words)]
            s.i = j + 1
            if total:
                coll = self.collection(s, plural=True, value_start=the.col)
                found = self.getter(coll.kind, name)
                if not found:
                    s.fail(f'{self.describe(coll.kind).capitalize()} has no "{name}" to add up.', name_tok,
                           hint=f"{self.describe(coll.kind).capitalize()} has: "
                                + ", ".join(some_of(self.member_list(coll.kind), name)) + ".",
                           teach="unknown_property")
                type_, get = found
                if base(type_) not in ("number", "money"):
                    s.fail(f'I can\'t add up "{name}": it is {self.describe(type_)}, and only numbers and money '
                           "can be added up.", name_tok, teach="arith")
                cf = coll.fn

                def add_up(env):
                    values = (get(env.world, x) for x in cf(env))
                    return sum((v for v in values if v is not None), Fraction(0))
                return Expr(base(type_), add_up)
            # Decided by the owner alone: if it has a property of that name, this is the
            # property; otherwise, if a value of that name is in view, it is that value,
            # and the "of" belongs to what comes next.
            in_view = not total and name in self.scope.visible()
            mark = (len(self.notes), self.present)
            try:
                owner = self.primary(s, keep=True)
            except EnglishError:
                if not in_view:
                    raise
                owner = None
            has = owner is not None and base(owner.type) in self.kinds and self.getter(base(owner.type), name)
            if in_view and not has:
                s.i = j - len(words)  # the value "the <name>": see below
                del self.notes[mark[0]:]
                self.present = mark[1]
                return self.variable(s, self.match_words(s, self.scope.visible()))
            if in_view:
                text = s.line.text
                owner_text = text[s.toks[j + 1].col:s.prev_end(0)]
                readings = (f"  (1) {owner_text}'s {name}   (the property)\n"
                            f"  (2) (the {name}) of {owner_text}   (the value in view)")
                s.fail_span(f'"the {name} of {owner_text}" can be read two ways: "{name}" is a property of '
                            f'{self.describe(base(owner.type))}, and "the {name}" is also in view here:',
                            (the.col, s.prev_end(the.col)), hint=readings + "\nWrite the one you mean.",
                            teach="ambiguous_name")
            if base(owner.type) not in self.kinds:
                s.fail_span(f"{cap(owner.text)} is {self.describe(owner.type)}, so it has no {name}.", owner.span,
                            teach="props_of")
            if not self.getter(base(owner.type), name):
                kind = base(owner.type)
                s.fail(
                    f'{self.describe(kind).capitalize()} has no "{name}".', name_tok,
                    hint=f"{self.describe(kind).capitalize()} has: " + ", ".join(some_of(self.member_list(kind), name)) + ".",
                    teach="unknown_property",
                )
            self.rule_member(s, owner, name, (the.col, s.prev_end(the.col)))
            return self.stamp(s, self.member_expr(owner, name), the.col)
        match = self.match_words(s, self.scope.visible())
        if match:
            return self.variable(s, match)
        self.hidden_here(s)
        if words and s.toks[j].is_word("of") and not self.scope.find(words[0]) and words[0] not in self.nouns:
            single = [m for m in self.member_names if " " not in m] + [w for w in self.workouts if " " not in w]
            if len(words) == 1:
                self.misspelt(s, s.toks[j - 1], single, "unknown_property")
            s.fail(
                f'Nothing has a property called "{name}".', s.peek(),
                hint='Give a kind that property ("A dragon has ...") or define it ("The ... of a dragon is ...").',
                teach="unknown_property",
            )
        self.unknown(s, the=True)

    def pattern_phrase(self, s):
        """'the <pattern> in <text>': the first match, or nothing. 'the <patterns> in <text>': every match.
        Inside a replacement or a case, "the <pattern>" without "in" is the match (a variable)."""
        match = self.match_words(s, self.patterns)
        if not match:
            return None
        name, count = match
        pattern, plural = self.patterns[name]
        after = s.peek(count)
        case = after.is_word("in") and s.peek(count + 1).is_word("upper", "lower") and s.peek(count + 2).is_word("case")
        if not after.is_word("in") or case:
            if self.match_words(s, self.scope.visible()) or after.is_word("of") and name in TEXT_OF:
                return None
            s.fail(f'"the {name}" is a pattern: write "the {name} in" and the text to look in.', s.peek(),
                   hint=f'For example: "the {name} in the line".', teach="pattern_use")
        for _ in range(count + 1):
            s.next()
        text = self.primary(s)
        self.need_text(s, text, f"look for {pattern.plural} in")
        tf, program, parts = text.fn, pattern.program, pattern.parts

        def every(env):
            text = tf(env)
            return [found_in(text, match, parts) for match in pattern_matches(program, text)]

        def first(env):
            text = tf(env)
            match = pattern_match(program, text)
            return None if match is None else found_in(text, match, parts)
        return Expr(LIST + pattern.kind, every) if plural else Expr(opt(pattern.kind), first)

    def pattern_ahead(self, s, offset=0):
        """The pattern whose name, in the singular, starts at the cursor: (pattern, how many words), or None."""
        match = self.match_words(s, [key for key in self.patterns if not self.patterns[key][1]], offset)
        return (self.patterns[match[0]][0], match[1]) if match else None

    def pattern_used(self, s, doing, article=True):
        """A pattern where it is used: "a <pattern>" (or, after "with each", "<pattern>"), or a quoted
        text, which matches exactly itself. (the pattern or None, its regular expression)."""
        tok = s.peek()
        if tok.kind == "STRING":
            s.next()
            text = self.literal_text(s, tok, "A text used as a pattern")
            if not text:
                s.fail("An empty text can't be looked for: it is found everywhere.", tok, teach="pattern_use")
            return None, [("text", text), ("match", 0)]
        found = self.pattern_ahead(s, 1 if article else 0) if not article or s.at_word("a", "an") else None
        if found is None:
            hidden = self.match_words(s, self.patterns.all, 1 if article else 0)
            if hidden:
                pattern = self.patterns.elsewhere(hidden[0])[0]
                message, hint = self.unseen(pattern.name, pattern.unit, pattern.name)
                s.fail(message, s.peek(1 if article else 0), hint=hint, teach="shared")
            named = 'a pattern with "a" or "an"' if article else "a pattern"
            s.fail(f'After "{doing}" comes {named}, or a quoted text.', tok, teach="pattern_use")
        for _ in range(found[1] + (1 if article else 0)):
            s.next()
        return found[0], found[0].program

    def pattern_test(self, s, left, doing, how):
        """'<text> matches a <pattern>', and 'contains', 'starts with' and 'ends with' a pattern."""
        self.need_text(s, left, "match")
        _, program = self.pattern_used(s, doing)
        lf = left.fn
        anchored, at_end = {"whole": (True, True), "contains": (False, False), "starts with": (True, False),
                            "ends with": (False, True)}[how]
        cond = Expr("truth", lambda env: pattern_match(program, lf(env), 0, anchored, at_end) is not None)
        cond.subject = left
        return cond

    def use_workout(self, s, match, workout=None):
        """'the bounty for Smaug': a value worked out by a "To work out" block."""
        name, count = match
        if workout is None:
            for _ in range(count):
                s.next()
            w = self.workouts[name]
        else:
            w = workout
        if w._prescanned and self.verb is None and self.workout is None:
            s.fail(f'"the {w.name}" is defined later in this file ({where(w.line)}).',
                   s.toks[s.i - count], hint="Move this sentence after its definition.", teach="unknown_property")
        if self.in_by_the_end and self.workout is w:
            s.fail(f'"By the end" of "the {w.name}" can\'t use "the {w.name}" itself; write "the answer" instead.',
                   s.toks[s.i - count], teach="promise_form")
        if self.in_works_only_when and self.workout is w:
            s.fail(f'"This value works only when" of "the {w.name}" can\'t use "the {w.name}" itself.',
                   s.toks[s.i - count], teach="promise_form")
        if w.pre_line is not None and self.defining:
            s.fail(f'"The {w.name}" has a "works only when" promise, so it can\'t be used in an adjective, '
                   "worked-out property, rule or kept value.", s.toks[s.i - count],
                   hint='Use it inside a verb or at the top level where its condition can be shown.',
                   teach="promise_precondition")
        if self.workout is not w:
            w.used = True
        if w.asks:
            self.asking = True
        if w.asks and (self.workout is not None or self.defining):
            first = s.toks[s.i - count]
            s.fail(f'"The {w.name}" asks a model, and working something out can\'t ask anything: a worked-out value, '
                   "an adjective, a property, a rule or a kept value is worked out whenever it is needed.", first,
                   hint="Use it in a verb, or in a sentence of the program, and keep the answer with \"Let\".",
                   teach="working_out")
        by_prep = {p.prep: p for p in w.params}
        usage = "It goes: " + w.usage() + "."
        args = {}
        while s.peek().kind == "WORD" and s.peek().low in by_prep and by_prep[s.peek().low].name not in args:
            ptok = s.next()
            param = by_prep[ptok.low]
            if s.at_end():
                s.fail(f'After "{ptok.text}" comes {article(param.name)}.', hint=usage, teach="verb_roles")
            # one value; arithmetic in a role needs brackets. A group, where a list is wanted, is made a list.
            value = (self.group_as_list(s) if is_list(param.type) else None) or self.primary(s)
            value = self.settled(s, value, param.type)
            if not self.fits(value.type, param.type):
                if base(value.type) == base(param.type):
                    self.need(s, value)
                s.fail_span(
                    f'"The {w.name}" wants {article(param.name)} here, '
                    f"but {value.text} is {self.describe(value.type)}.", value.span, hint=usage, teach="fit",
                )
            args[param.name] = value
        missing = [p for p in w.params if p.name not in args]
        if missing:
            wanted = join_words(f"{p.prep} {article(p.name)}" for p in missing)
            s.fail(f'"The {w.name}" is missing something: {wanted}.', hint=usage, teach="verb_roles")
        if args:
            given = ", ".join(f"{n} = {v.text}" for n, v in args.items())
            self.note(f'"{w.name}" → worked out with {given}')
        if getattr(w, "effects", None) is not None:
            self.merge_effects(w.effects, args)
        fns = [(n, v.fn) for n, v in args.items()]

        def fn(env):
            world = env.world
            frame = Env(world.globals)
            for arg_name, arg_fn in fns:
                frame.vars[arg_name] = arg_fn(env)
            world.depth += 1
            try:
                if world.depth > CALL_LIMIT:
                    raise EnglishError(
                        f'"The {w.name}" keeps using itself; I stopped after {CALL_LIMIT} levels.', stage="run",
                        hint="Look for the case where it can give its answer without using itself.", teach="depth",
                    )
                for step in w.body:
                    step(frame)
            except _Answer as answer:
                return answer.value
            finally:
                world.depth -= 1
            raise EnglishError(f'"The {w.name}" finished without an answer.', stage="run", teach="answer_paths")
        expr = Expr(w.type, fn)
        expr.sym = SWorkout(w, tuple(args[p.name].sym for p in w.params), s.line)
        return expr

    @staticmethod
    def key_pattern(keys, slot):
        return " ".join((f"{prep} " if k else "") + slot(key) for k, (prep, key, _) in enumerate(keys))

    def keyed_lookup(self, s, table):
        usage = f"It goes: the {table.name} for {self.key_pattern(table.keys, article)}."
        fns = []
        for k, (prep, key, type_) in enumerate(table.keys):
            if k:
                s.expect_word(prep, hint=usage, teach="keyed_table")
            value = self.settled(s, self.primary(s), type_)
            self.need(s, value)
            if value.type != type_:
                s.fail_span(f'Here "the {table.name}" needs {article(key)}, which is {self.describe(type_)}, but '
                            f"{value.text} is {self.describe(value.type)}.", value.span, hint=usage, teach="fit")
            fns.append(value.fn)
        rows = table.rows
        return Expr(opt(table.kind), lambda env: rows.get(tuple(fn(env) for fn in fns)))

    # Text, files and finding things ---------------------------------------

    def no_group_for_list(self, s, want, lead):
        """Formerly refused a group where a list is wanted; a group is now made a list
        there (whole_value, group_as_list). Kept as a no-op for the places that call it."""
        return None

    def bracket_expr(self, s):
        rec = self.record_copy_expr(s) or self.record_expr(s)
        if rec is not None:
            return self.conditional_tail(s, rec)
        tagged = self.tagged_variant_expr(s)
        if tagged is not None:
            return self.conditional_tail(s, tagged)
        return self.conditional_tail(s, self.expr(s))

    def conditional_tail(self, s, value, want=None):
        if not s.at_word("if"):
            return value if want is None else self.settled(s, value, want)
        if_tok = s.next()
        cond = self.condition(s)
        if not (s.eat_punct(",") and s.eat_word("otherwise")):
            s.fail('An inline "if" value needs ", otherwise <value>" right after the condition.', if_tok,
                   hint='For example: Let the label be "Vellum" if dark is yes, otherwise "Candlelight".',
                   teach="value_order")
        if s.at_word("if"):
            s.fail("Put brackets round a nested inline condition.", s.peek(), teach="value_order")
        saved = self.present
        self.present = self.merge_present(saved, cond.nf)
        try:
            other = self.record_copy_expr(s) or self.record_expr(s) or self.tagged_variant_expr(s, want)
            if other is None:
                other = self.expr(s)
        finally:
            self.present = saved
        if s.at_word("if"):
            s.fail('Put brackets round a nested inline condition instead of chaining two inline "if" values.',
                   s.peek(), teach="value_order")
        if want is not None:
            value = self.settled(s, value, want)
            other = self.settled(s, other, want)
        elif value.type == "nothing" and other.type != "nothing":
            value = self.settled(s, value, opt(other.type))
        elif other.type == "nothing" and value.type != "nothing":
            other = self.settled(s, other, opt(value.type))
        if base(value.type) != base(other.type):
            if self.is_subkind(value.type, other.type):
                res_type = opt(other.type) if (is_opt(value.type) or is_opt(other.type)) else other.type
            elif self.is_subkind(other.type, value.type):
                res_type = opt(value.type) if (is_opt(value.type) or is_opt(other.type)) else value.type
            else:
                s.fail_span(
                    f"Both sides of an inline condition must have the same type, but {value.text} is "
                    f"{self.describe(value.type)} and {other.text} is {self.describe(other.type)}.",
                    (value.span[0], other.span[1]), teach="fit",
                )
        else:
            res_type = opt(base(value.type)) if (is_opt(value.type) or is_opt(other.type)) else base(value.type)
        cf, vf, of = cond.fn, value.fn, other.fn
        return self.stamp(s, Expr(res_type, lambda env, cf=cf, vf=vf, of=of: vf(env) if cf(env) else of(env)), value.span[0])

    def set_written(self, s):
        if s.eat_word("an"):
            s.next()
            s.next()
            s.next()
            item = self.read_plural_item_type(s, "an empty set of")
            if not self.is_hashable(item):
                s.fail("A set can only hold plain values, dates, hashable choices or things.", teach="types")
            return Expr(SET + item, lambda env: EMPTY_SET)
        s.next()
        s.next()
        s.next()
        first = self.expr(s)
        self.need(s, first)
        if not self.is_hashable(first.type):
            s.fail_span(f"A set cannot hold {self.describe(first.type)}.", first.span, teach="types")
        items = [first]
        while s.eat_punct(",") or s.at_word("and"):
            s.eat_word("and")
            nxt = self.expr(s)
            self.need(s, nxt)
            if nxt.type != first.type:
                s.fail_span(f"Every item in this set must be {self.describe(first.type)}, not {self.describe(nxt.type)}.",
                            nxt.span, teach="fit")
            items.append(nxt)
        fns = [x.fn for x in items]
        return Expr(SET + first.type, lambda env, fns=fns: ESSet(f(env) for f in fns))

    def map_written(self, s):
        s.next()
        s.next()
        s.next()
        s.next()
        key_t = self.read_type_spec(s, allow_opt=False)
        if not self.is_hashable(key_t):
            s.fail(f"A map key cannot be {self.describe(key_t)}.", teach="types")
        s.expect_word("to", hint='For example: "an empty map from text to number".', teach="types")
        val_t = self.read_type_spec(s, allow_opt=False)
        if is_opt(val_t):
            s.fail('A map value type cannot use "if any": missing entries already give nothing.', teach="types")
        return Expr(make_map_type(key_t, val_t), lambda env: EMPTY_MAP)

    def qualified_primary(self, s, alias_unit, start):
        saved_qual = self.qual_unit
        self.qual_unit = alias_unit
        lookup = None
        workout = None
        wo_m = None
        try:
            name_m = self.match_words(s, self.names)
            if name_m:
                name, count = name_m
                for _ in range(count):
                    s.next()
                entry = self.names[name]
                kind, slot = entry[1], entry.slot
                return self.stamp(s, Expr(kind, lambda env, sl=slot: env.world.named[sl]), start)
            var_by_name = {b.name: b for b in self.globals.names.values()
                           if self.can_see(b.unit, b.name)}
            var_m = self.match_words(s, var_by_name)
            if var_m:
                vname, count = var_m
                for _ in range(count):
                    s.next()
                b = var_by_name[vname]
                slot = b.slot
                ex = Expr(b.type, lambda env, sl=slot: env.world.globals.get(sl))
                ex.key = ("var", slot)
                return self.stamp(s, ex, start)
            tbl_m = self.match_words(s, self.fact_tables)
            if tbl_m and s.peek(tbl_m[1]).is_word("for"):
                tname, count = tbl_m
                for _ in range(count + 1):
                    s.next()
                lookup = self.fact_tables[tname]
            else:
                wo_m = self.match_words(s, self.workouts)
                if wo_m:
                    wname, count = wo_m
                    for _ in range(count):
                        s.next()
                    workout = self.workouts[wname]
                else:
                    s.fail(f'"{alias_unit.title}" does not share "{s.peek().text}".', s.peek(), teach="shared")
        finally:
            self.qual_unit = saved_qual
        if lookup is not None:
            if lookup.keys:
                return self.stamp(s, self.keyed_lookup(s, lookup), start)
            key = self.primary(s)
            self.need(s, key)
            kf = key.fn
            return self.stamp(s, Expr(opt(lookup.kind), lambda env, rows=lookup.rows, kf=kf: rows.get(kf(env))), start)
        return self.stamp(s, self.use_workout(s, wo_m, workout=workout), start)

    def tagged_variant_expr(self, s, want=None):
        match = self.match_words(s, self.choice_words)
        if not match or not s.peek(match[1]).is_word("whose"):
            return None
        word, count = match
        entries = self.choices_named(word)
        if want is not None:
            entries = [e for e in entries if e[1] == base(want)]
        matching = []
        for display, ckey in entries:
            cset = self.choice_sets.get(ckey)
            if cset and cset.payloads.get(word):
                matching.append((display, cset))
        if not matching:
            return None
        if len(matching) > 1:
            s.fail(f'"{word}" belongs to more than one choice set with properties.', s.peek(), teach="ambiguous_name")
        display, cset = matching[0]
        pfields = cset.payloads[word]
        start = s.peek().col
        for _ in range(count):
            s.next()
        given = {}
        plural_set = cset.plural_fields.get(word, set())
        while True:
            s.expect_word("whose", hint=f'Write: {display} whose <property> is ...', teach="choices_form")
            fmatch = self.match_words(s, list(pfields))
            if not fmatch:
                s.fail(f'Variant "{display}" has no property "{s.peek().text}".', s.peek(),
                       hint=f'Properties of "{display}": {", ".join(pfields)}.', teach="unknown_property")
            fname, fcount = fmatch
            for _ in range(fcount):
                s.next()
            if fname in given:
                s.fail(f'"{fname}" is given twice on "{display}".', s.toks[s.i - 1], teach="choices_form")
            if fname in plural_set:
                s.expect_word("are", "is", hint=f'Write: whose {fname} are ...', teach="choices_form")
            else:
                s.expect_word("is", hint=f'Write: whose {fname} is ...', teach="choices_form")
            ftype = pfields[fname]
            if self.nested_whose_ahead(s):
                s.fail(
                    'Put brackets round a nested "whose" value so it is clear which "whose" owns the next property.',
                    s.peek(), hint='For example: (literal whose value is 1)', teach="choices_form",
                )
            fval = self.expr(s)
            fval = self.settled(s, fval, ftype)
            if not self.fits(fval.type, ftype):
                if base(fval.type) == base(ftype):
                    self.need(s, fval)
                s.fail_span(f'"{fname}" of "{display}" is {self.describe(ftype)}, not {self.describe(fval.type)}.',
                            fval.span, teach="fit")
            given[fname] = fval.fn
            if s.at_words("and", "whose"):
                s.next()
                continue
            if s.peek().is_punct(",") and s.peek(1).is_word("whose"):
                s.next()
                continue
            break
        missing = [f for f, ft in pfields.items() if f not in given and not is_opt(ft)]
        if missing:
            s.fail(f'Variant "{display}" also needs {join_words(article(m) for m in missing)}.',
                   s.toks[s.i - 1], hint=f'Add: and whose {missing[0]} is ...', teach="choices_form")
        pairs = [(f, given.get(f, lambda env: None)) for f in pfields]
        return self.stamp(
            s,
            Expr(cset.name, lambda env, d=display, ps=pairs: TaggedValue(d, tuple((f, fn(env)) for f, fn in ps))),
            start,
        )

    def nested_whose_ahead(self, s):
        if s.peek().is_word("a", "an"):
            if s.peek(1).is_word("copy") and s.peek(2).is_word("of"):
                return True
            if s.peek(1).kind == "WORD" and s.peek(2).is_word("whose"):
                entry = self.nouns.get(s.peek(1).low)
                if entry is not None and not entry[1] and self.kinds[entry[0]].is_record:
                    return True
        m = self.match_words(s, self.choice_words)
        return bool(m and s.peek(m[1]).is_word("whose"))

    def record_expr(self, s):
        if not s.at_word("a", "an"):
            return None
        rtok = s.peek(1)
        if rtok.kind != "WORD" or not s.peek(2).is_word("whose"):
            return None
        entry = self.nouns.get(rtok.low)
        if entry is None or entry[1]:
            return None
        K = self.kinds.get(entry[0])
        if K is None or not K.is_record:
            return None
        if K._prescanned:
            s.fail(f'"{K.word}" is described later in this file, so it can\'t be made here.', rtok, teach="taken")
        start = s.next().col
        s.next()
        K.made = K.made or s.line
        given, syms = self.read_record_whose(s, K, require_all=True)
        pairs = [(f, given.get(f, lambda env: None)) for f in K.fields]
        expr = Expr(K.name, lambda env, kn=K.name, ps=pairs: RecordValue(kn, tuple((f, fn(env)) for f, fn in ps)))
        expr.sym = SRecord(K.name, tuple((f, syms.get(f, SConst(None, "nothing")), K.fields[f]) for f in K.fields))
        return self.stamp(s, expr, start)

    def record_copy_expr(self, s):
        if not s.at_words("a", "copy", "of"):
            return None
        start = s.next().col
        s.next()
        s.next()
        src = self.primary(s)
        self.need(s, src)
        K = self.kinds.get(src.type)
        if K is None or not K.is_record:
            s.fail_span(f'"a copy of" needs a record, not {self.describe(src.type)}.', src.span, teach="types")
        if not s.at_word("whose"):
            s.fail(f'"a copy of {src.text}" needs at least one "whose <property> is ..." change.', s.peek(),
                   hint=f'For example: a copy of {src.text} whose {next(iter(K.fields))} is ...', teach="kind_form")
        given, syms = self.read_record_whose(s, K, require_all=False)
        sf = src.fn
        updates = list(given.items())
        expr = Expr(K.name, lambda env, sf=sf, us=updates: sf(env).copy_with({f: fn(env) for f, fn in us}))
        if src.sym is not None:
            expr.sym = SRecordCopy(K.name, src.sym, tuple((f, syms.get(f), K.fields[f]) for f in given))
        return self.stamp(s, expr, start)

    def read_record_whose(self, s, K, require_all=True):
        given = {}
        syms = {}
        while True:
            s.expect_word("whose", hint=f'Write: a {K.word} whose <property> is ...', teach="kind_form")
            fmatch = self.match_words(s, list(K.fields))
            if not fmatch:
                s.fail(f'{cap(article(K.word))} has no property "{s.peek().text}".', s.peek(),
                       hint=f'Properties of {article(K.word)}: {", ".join(K.fields)}.', teach="unknown_property")
            fname, fcount = fmatch
            for _ in range(fcount):
                s.next()
            if fname in given:
                s.fail(f'"{fname}" is given twice on {article(K.word)}.', s.toks[s.i - 1], teach="kind_form")
            if fname in K.plural_fields:
                s.expect_word("are", "is", hint=f'Write: whose {fname} are ...', teach="kind_form")
            else:
                s.expect_word("is", hint=f'Write: whose {fname} is ...', teach="kind_form")
            ftype = K.fields[fname]
            if self.nested_whose_ahead(s):
                s.fail(
                    'Put brackets round a nested "whose" value so it is clear which "whose" owns the next property.',
                    s.peek(), hint=f'For example: (a {K.word} whose ...)', teach="kind_form",
                )
            self.in_thing_whose += 1
            try:
                if s.at_words("a", "list", "of") or s.at_words("an", "empty", "list", "of"):
                    fval = self.list_written(s)
                elif s.at_words("a", "set", "of") or s.at_words("an", "empty", "set", "of"):
                    fval = self.set_written(s)
                elif s.at_words("an", "empty", "map", "from"):
                    fval = self.map_written(s)
                else:
                    fval = self.expr(s)
            finally:
                self.in_thing_whose -= 1
            fval = self.settled(s, fval, ftype)
            if not self.fits(fval.type, ftype):
                if base(fval.type) == base(ftype):
                    self.need(s, fval)
                s.fail_span(f'"{fname}" of {article(K.word)} is {self.describe(ftype)}, not {self.describe(fval.type)}.',
                            fval.span, teach="fit")
            given[fname] = fval.fn
            syms[fname] = fval.sym
            if s.at_words("and", "whose"):
                s.next()
                continue
            if s.peek().is_punct(",") and s.peek(1).is_word("whose"):
                s.next()
                continue
            break
        if require_all:
            missing = [f for f, ft in K.fields.items() if f not in given and not is_opt(ft)]
            if missing:
                s.fail(f'{cap(article(K.word))} also needs {join_words(article(m) for m in missing)}.',
                       s.toks[s.i - 1], hint=f'Add: and whose {missing[0]} is ...', teach="kind_form")
        return given, syms

    def whole_value(self, s, want=None):
        """The whole value of "Let", "Set", a "whose" part or "The answer is": a list
        written out ("a list of 3, 8 and 5"), an empty list ("an empty list of numbers"),
        a set, an empty map, a record, a tagged variant, a group of things, an inline conditional, or any other expression."""
        start = s.peek().col
        if s.at_words("a", "list", "of") or s.at_words("an", "empty", "list", "of"):
            return self.stamp(s, self.list_written(s), start)
        if s.at_words("a", "set", "of") or s.at_words("an", "empty", "set", "of"):
            return self.stamp(s, self.set_written(s), start)
        if s.at_words("an", "empty", "map", "from"):
            return self.stamp(s, self.map_written(s), start)
        rec = self.record_copy_expr(s) or self.record_expr(s)
        if rec is not None:
            return self.conditional_tail(s, rec, want)
        tagged = self.tagged_variant_expr(s, want)
        if tagged is not None:
            return self.conditional_tail(s, tagged, want)
        self.choice_expected(s, want)
        if want is None or is_list(want):
            group = self.group_as_list(s)
            if group is not None:
                return group
        value = self.expr(s)
        return self.conditional_tail(s, value, want)

    def these_lines_end(self, s, at=None):
        """Does the sentence end with "these lines:" (at `at`, if given), where no name in view starts
        with "these", so that the words can't be read as a name?"""
        toks = s.toks
        k = len(toks) - 3 if at is None else at
        if s.line.terminator != ":" or k < 0 or k + 2 != len(toks) - 1:
            return False
        if not (toks[k].is_word("these") and toks[k + 1].is_word("lines")):
            return False
        return not any(self.match_words(s, view, k - s.i) for view in (self.scope.visible(), self.names,
                                                                         self.workouts))

    def these_lines(self, s):
        """these lines: with one quoted text on each line of its block, joined with line breaks."""
        start = s.next().col
        s.next()
        line, parts = s.line, []
        if not line.children:
            s.fail('"these lines:" needs its lines under it, each a quoted text, indented.', s.toks[s.i - 1],
                   teach="these_lines")
        for child in line.children:
            self.line = child
            sub = Sentence(child)
            tok = sub.next()
            if tok.kind != "STRING" or child.children:
                sub.fail('Each line under "these lines:" is one quoted text, such as "Answer kindly."', tok,
                         teach="these_lines")
            parts.append(self.template(sub, tok).fn)
            self.needs_block(sub, False)
            self.end(sub)
        self.line = line
        return self.stamp(s, Expr("text", lambda env: "\n".join(part(env) for part in parts)), start)

    def list_written(self, s):
        """'a list of <value>, <value> ... and <value>' or 'an empty list of <plural type>'."""
        if s.eat_word("an"):
            s.next()  # empty
            s.next()  # list
            s.next()  # of
            type_ = LIST + self.read_plural_item_type(s, "an empty list of")
            return Expr(type_, lambda env: ())
        s.next()  # a
        s.next()  # list
        s.next()  # of
        items = []
        while True:
            item = self.record_copy_expr(s) or self.record_expr(s) or self.tagged_variant_expr(s) or self.expr(s)
            self.need(s, item)
            if item.type not in BASE_TYPES and item.type != "date" and item.type not in self.kinds \
                    and item.type not in self.choice_sets and not is_list(item.type) \
                    and not is_set(item.type) and not is_map(item.type):
                s.fail_span(f"{cap(item.text)} is {self.describe(item.type)}. A list can hold numbers, money, "
                            "text, percentages, dates, choices, records, containers or things of one kind.",
                            item.span, teach="list")
            if items and item.type != items[0].type:
                s.fail_span(f"The items of a list are all of one kind: {items[0].text} is "
                            f"{self.describe(items[0].type)}, but {item.text} is {self.describe(item.type)}.",
                            item.span, teach="list")
            items.append(item)
            if self.in_thing_whose and s.next_whose():
                break
            if s.eat_punct(","):
                s.eat_word("and")  # "3, 8, and 5"
                continue
            if s.eat_word("and"):
                continue
            break
        fns = [item.fn for item in items]
        return Expr(LIST + items[0].type, lambda env: tuple(fn(env) for fn in fns))

    def group_as_list(self, s):
        """A group of things where a list is wanted ('all poor dragons', 'Smaug's
        treasures'): the list of the things in it when the value is worked out. None,
        and nothing read, if what follows is not a group."""
        start, mark = s.i, len(self.notes)
        tok = s.peek()
        if tok.is_punct("("):
            group = self.in_brackets(s, self.group_as_list)
            if group is not None:
                return self.stamp(s, group, tok.col)
        looks = self.group_head(s)
        if not looks and not any(t.kind == "POS" and self.noun_ahead(s, i + 1, plural_only=True)
                                 for i, t in enumerate(s.toks[s.i:])):
            return None
        col = tok.col
        try:
            coll = self.collection(s, plural=True, value_start=col)
        except EnglishError:
            if looks:
                raise
            s.i = start
            del self.notes[mark:]
            return None
        cf = coll.fn
        expr = self.stamp(s, Expr(LIST + coll.kind, lambda env: tuple(cf(env))), col)
        self.note(f'"{expr.text}" → a list of the {self.kinds[coll.kind].plural} in it at that moment')
        return expr

    def file_name(self, s):
        path = self.primary(s)
        self.need(s, path)
        if path.type != "text":
            s.fail_span(f"The name of a file is text, but {path.text} is {self.describe(path.type)}.", path.span,
                        hint='Put it in quotes, such as "notes.txt".', teach="fit")
        return path

    def file_phrase(self, s):
        """'the text of the file <text>', 'the lines of the file <text>', and 'the base64 of the file <text>'."""
        if self.uses_system() and s.at_words("base64", "of", "the", "file") and s.peek(4).kind != "END":
            for _ in range(4):
                s.next()
            pf = self.file_name(s).fn
            from .libraries import system as system_lib
            return Expr("text", lambda env, pf=pf, reader=system_lib.read_file_base64: reader(pf(env)))
        for word in ("text", "lines"):
            if s.at_words(word, "of", "the", "file") and s.peek(4).kind != "END":
                for _ in range(4):
                    s.next()
                pf = self.file_name(s).fn
                if word == "text":
                    return Expr("text", lambda env: read_file(pf(env)))
                return Expr(LIST + "text", lambda env: split_lines(read_file(pf(env))))
        return None

    def letters_phrase(self, s):
        """'the first <number> letters of <text>', and the same with "last"."""
        if not s.at_word("first", "last"):
            return None
        mark = (s.i, len(self.notes))
        first = s.next().is_word("first")
        try:
            count = self.unary(s)  # one value, or a minus sign and one value
        except EnglishError:
            count = None
        if count is None or not s.at_words("letters", "of"):
            s.i = mark[0]
            del self.notes[mark[1]:]
            return None
        s.next()
        s.next()
        text = self.primary(s)
        self.need(s, count)
        if count.type != "number":
            s.fail_span(f"I need a plain number of letters, but {count.text} is {self.describe(count.type)}.",
                        count.span, teach="fit")
        self.need_text(s, text, "take letters from")
        cf, tf = count.fn, text.fn
        shown = count.text

        def fn(env):
            n, value = cf(env), tf(env)
            if n < 0 or n.denominator != 1:
                raise EnglishError(f"I can't take {fmt(n, 'number')} letters of a text.", stage="run",
                                   recoverable=True, teach="count",
                                   hint=f"{cap(shown)} was {fmt(n, 'number')}, and only a whole number that is "
                                        "not negative can count letters.")
            n = int(n)
            if first:
                return value[:n]
            return value if n >= len(value) else value[len(value) - n:]
        return Expr("text", fn)

    def text_of_phrase(self, s):
        """'the length of <text>', 'the words of <text>', 'the lines of <text>'.

        These words are free for names, so the phrase is only taken when what
        follows is text: "the length of the bridge" may still be a property.
        """
        word = s.peek()
        if not (word.is_word(*TEXT_OF) and s.peek(1).is_word("of")):
            return None
        mark = (s.i, len(self.notes))
        s.next()
        s.next()
        value, error = None, None
        try:
            value = self.primary(s)
        except EnglishError as caught:
            error = caught
        if value is not None and base(value.type) == "text":
            if word.low == "letters" and "letters" in self.member_names:
                the = s.toks[mark[0] - 1]
                s.fail_span(f'"{s.line.text[the.col:s.prev_end(the.col)]}" can be read two ways: as the letters of '
                            'the text, or as a property called "letters".', (the.col, s.prev_end(the.col)),
                            hint='Rename that property, so that "the letters of" a text reads one way.',
                            teach="ambiguous_name")
            self.need(s, value)
            vf = value.fn
            if word.low == "length":
                return Expr("number", lambda env: Fraction(len(vf(env))))
            if word.low == "words":
                return Expr(LIST + "text", lambda env: tuple(vf(env).split()))
            if word.low == "letters":
                return Expr(LIST + "text", lambda env: tuple(vf(env)))
            return Expr(LIST + "text", lambda env: split_lines(vf(env)))
        s.i = mark[0]
        del self.notes[mark[1]:]
        if word.low in self.member_names or self.match_words(s, self.scope.visible()):
            return None  # a property or a variable of that name
        if error is not None:
            raise error
        s.fail_span(f'"The {word.low} of" needs text, but {value.text} is {self.describe(value.type)}.', value.span,
                    teach="text_only")

    def slice_phrase(self, s):
        word = s.peek().low
        mark = (s.i, len(self.notes))
        s.next()
        try:
            lo = self.expr(s)
            if not s.eat_word("to"):
                s.i = mark[0]
                del self.notes[mark[1]:]
                return None
            hi = self.expr(s)
            s.expect_word("of", hint=f'Write: "{word} 2 to 4 of ...".', teach="list")
            seq = self.primary(s)
        except EnglishError:
            if s.i == mark[0] + 1:
                s.i = mark[0]
                del self.notes[mark[1]:]
                return None
            raise
        self.need(s, lo)
        self.need(s, hi)
        self.need(s, seq)
        if lo.type != "number" or hi.type != "number":
            s.fail_span(f'"{word} ... to ... of" needs two numbers.', (lo.span[0], hi.span[1]), teach="count")
        if word == "letters":
            self.need_text(s, seq, "slice")
            lf, hf, sf = lo.fn, hi.fn, seq.fn
            def text_slice(env, lf=lf, hf=hf, sf=sf):
                a, b, val = lf(env), hf(env), sf(env)
                if a.denominator != 1 or a < 1 or b.denominator != 1 or b < 0:
                    raise EnglishError(f"The start and end positions must be whole numbers (start at least 1, end at least 0), not {fmt(a, 'number')} to {fmt(b, 'number')}.",
                                       stage="run", recoverable=True, teach="count")
                i, j = int(a), int(b)
                return "" if j < i else val[i - 1:j]
            return Expr("text", text_slice)
        if not is_list(seq.type):
            s.fail_span(f'"items ... to ... of" needs a list, not {self.describe(seq.type)}.', seq.span, teach="list")
        lf, hf, sf = lo.fn, hi.fn, seq.fn
        def list_slice(env, lf=lf, hf=hf, sf=sf):
            a, b, val = lf(env), hf(env), sf(env)
            if a.denominator != 1 or a < 1 or b.denominator != 1 or b < 0:
                raise EnglishError(f"The start and end positions must be whole numbers (start at least 1, end at least 0), not {fmt(a, 'number')} to {fmt(b, 'number')}.",
                                   stage="run", recoverable=True, teach="count")
            i, j = int(a), int(b)
            return () if j < i else val[i - 1:j]
        return Expr(seq.type, list_slice)

    def modern_the_phrase(self, s, the):
        start, mark = s.i, len(self.notes)
        if s.at_words("position", "of") and "position" not in self.workouts:
            s.next()
            s.next()
            try:
                needle = self.primary(s)
                if s.eat_word("in"):
                    hay = self.primary(s)
                else:
                    needle = hay = None
            except EnglishError:
                needle = hay = None
            if needle is not None and hay is not None:
                self.need(s, needle)
                self.need(s, hay)
                if base(hay.type) == "text":
                    self.need_text(s, needle, "find in text")
                    nf, hf = needle.fn, hay.fn
                    def find_text(env, nf=nf, hf=hf):
                        idx = hf(env).find(nf(env))
                        return None if idx < 0 else Fraction(idx + 1)
                    return Expr("number?", find_text)
                if is_list(hay.type):
                    it = item_type(hay.type)
                    if not self.fits(needle.type, it):
                        s.fail_span(f"{cap(hay.text)} holds {self.plural_type(it)}, not {self.describe(needle.type)}.",
                                    needle.span, teach="fit")
                    nf, hf, is_thing = needle.fn, hay.fn, (it in self.kinds and not self.kinds[it].is_record)
                    def find_list(env, nf=nf, hf=hf, is_thing=is_thing):
                        wanted = nf(env)
                        for idx, item in enumerate(hf(env), 1):
                            if (item is wanted) if is_thing else (item == wanted):
                                return Fraction(idx)
                        return None
                    return Expr("number?", find_list)
                s.fail_span(f'"the position of ... in ..." needs text or a list, not {self.describe(hay.type)}.',
                            hay.span, teach="list")
            s.i = start
            del self.notes[mark:]
        if s.at_words("character", "code", "of"):
            for _ in range(3):
                s.next()
            try:
                val = self.primary(s)
            except EnglishError:
                val = None
            if val is not None and base(val.type) == "text":
                self.need_text(s, val, "get the character code of")
                vf = val.fn
                def char_code(env, vf=vf):
                    ch = vf(env)
                    if len(ch) != 1:
                        raise EnglishError(f'"the character code of" needs one character, not text of length {len(ch)}.',
                                           stage="run", recoverable=True, teach="rounding")
                    return Fraction(ord(ch))
                return Expr("number", char_code)
            if "character code" in self.member_names or "character code" in self.workouts:
                s.i = start
                del self.notes[mark:]
            else:
                if val is not None:
                    self.need_text(s, val, "get the character code of")
                s.i = start
                del self.notes[mark:]
        if s.at_words("character", "for") and "character" not in self.workouts:
            s.next()
            s.next()
            try:
                val = self.primary(s)
            except EnglishError:
                val = None
            if val is not None and base(val.type) == "number":
                self.need(s, val)
                vf = val.fn
                def char_for(env, vf=vf):
                    n = vf(env)
                    if n.denominator != 1 or n < 0 or n > 0x10FFFF or 0xD800 <= int(n) <= 0xDFFF:
                        raise EnglishError(f"{fmt(n, 'number')} is not a valid Unicode character code.",
                                           stage="run", recoverable=True, teach="rounding")
                    return chr(int(n))
                return Expr("text", char_for)
            if val is not None and "character" not in self.member_names:
                s.fail_span(f'"the character for" needs a number, not {self.describe(val.type)}.', val.span, teach="fit")
            s.i = start
            del self.notes[mark:]
        if s.at_word("numerator", "denominator") and s.peek(1).is_word("of"):
            which = s.peek().low
            s.next()
            s.next()
            try:
                val = self.primary(s)
            except EnglishError:
                val = None
            if val is not None and base(val.type) == "number":
                self.need(s, val)
                vf = val.fn
                if which == "numerator":
                    return Expr("number", lambda env, vf=vf: Fraction(Fraction(vf(env)).numerator))
                return Expr("number", lambda env, vf=vf: Fraction(Fraction(vf(env)).denominator))
            s.i = start
            del self.notes[mark:]
        if s.at_words("greatest", "common", "divisor", "of") and "greatest common divisor" not in self.workouts:
            for _ in range(4):
                s.next()
            try:
                left = self.primary(s)
            except EnglishError:
                left = None
            if left is not None and s.at_word("and"):
                s.next()
                right = self.primary(s)
                self.need(s, left)
                self.need(s, right)
                if left.type != "number" or right.type != "number":
                    s.fail_span('"the greatest common divisor of" needs two numbers.', (left.span[0], right.span[1]), teach="arith")
                lf, rf = left.fn, right.fn
                def gcd_fn(env, lf=lf, rf=rf):
                    a, b = Fraction(lf(env)), Fraction(rf(env))
                    if a.denominator != 1 or b.denominator != 1:
                        raise EnglishError("The greatest common divisor needs whole numbers.", stage="run",
                                           recoverable=True, teach="rounding")
                    return Fraction(math.gcd(int(a), int(b)))
                return Expr("number", gcd_fn)
            if "greatest common divisor" in self.member_names:
                s.i = start
                del self.notes[mark:]
            else:
                if left is not None:
                    s.expect_word("and", hint='Write: "the greatest common divisor of 12 and 18".', teach="arith")
                s.i = start
                del self.notes[mark:]
        if s.at_word("date") and s.peek(1).kind == "STRING":
            s.next()
            tok = s.next()
            parsed = parse_date(tok.value)
            if parsed is None:
                s.fail(f'"{tok.value}" is not a valid calendar date.', tok,
                       hint='Write a date as YYYY-MM-DD, such as the date "2026-12-09".', teach="types")
            return Expr("date", lambda env, d=parsed: d, literal=True)
        if s.at_words("days", "from"):
            s.next()
            s.next()
            d1 = self.primary(s)
            s.expect_word("to", hint='For example: "the days from Start to End".', teach="types")
            d2 = self.primary(s)
            self.need(s, d1)
            self.need(s, d2)
            if d1.type != "date" or d2.type != "date":
                s.fail_span('"the days from ... to ..." needs two dates.', (d1.span[0], d2.span[1]), teach="types")
            f1, f2 = d1.fn, d2.fn
            return Expr("number", lambda env, f1=f1, f2=f2: date_diff_days(f1(env), f2(env)))
        if s.at_word("year", "month", "day", "weekday") and s.peek(1).is_word("of"):
            part = s.peek().low
            s.next()
            s.next()
            try:
                target = self.primary(s)
            except EnglishError:
                target = None
            if target is not None and base(target.type) == "date":
                self.need(s, target)
                df = target.fn
                if part == "year":
                    return Expr("number", lambda env, df=df: Fraction(df(env).year))
                if part == "month":
                    return Expr("number", lambda env, df=df: Fraction(df(env).month))
                if part == "day":
                    return Expr("number", lambda env, df=df: Fraction(df(env).day))
                return Expr("text", lambda env, df=df: date_weekday(df(env)))
            s.i = start
            del self.notes[mark:]
        if s.at_words("entry", "for"):
            s.next()
            s.next()
            key = self.primary(s)
            if s.eat_word("in"):
                mapping = self.primary(s)
                self.need(s, key)
                self.need(s, mapping)
                if not is_map(mapping.type):
                    s.fail_span(f'"the entry for ... in ..." needs a map, but {mapping.text} is {self.describe(mapping.type)}.',
                                mapping.span, teach="types")
                kt, vt = map_types(mapping.type)
                if not self.is_subkind(key.type, kt):
                    s.fail_span(f"{cap(mapping.text)} takes {self.type_text(kt)} keys, not {self.type_text(key.type)}.",
                                key.span, teach="fit")
                kf, mf = key.fn, mapping.fn
                res = Expr(opt(vt), lambda env, kf=kf, mf=mf: mf(env).get(kf(env)))
                if mapping.target is not None:
                    res.target = ("entry", mapping, key, vt)
                return res
            s.i = start
            del self.notes[mark:]
        if s.at_word("keys", "values") and s.peek(1).is_word("of"):
            which = s.peek().low
            s.next()
            s.next()
            try:
                mapping = self.primary(s)
            except EnglishError:
                mapping = None
            if mapping is not None and is_map(mapping.type):
                self.need(s, mapping)
                kt, vt = map_types(mapping.type)
                mf = mapping.fn
                if which == "keys":
                    return Expr(LIST + kt, lambda env, mf=mf: mf(env).keys())
                return Expr(LIST + vt, lambda env, mf=mf: mf(env).values())
            s.i = start
            del self.notes[mark:]
        if s.at_words("unique", "items", "of"):
            for _ in range(3):
                s.next()
            items = self.primary(s)
            self.need(s, items)
            if not is_list(items.type):
                s.fail_span(f'"the unique items of" needs a list, but {items.text} is {self.describe(items.type)}.',
                            items.span, teach="list")
            if not is_hashable_type(item_type(items.type)):
                s.fail_span(f"Items of {items.text} cannot be deduplicated.", items.span, teach="list")
            lf = items.fn
            return Expr(items.type, lambda env, lf=lf: unique_items(lf(env)))
        if s.at_words("json", "of"):
            s.next()
            s.next()
            val = self.primary(s)
            vf, vt = val.fn, val.type
            defs = {}
            try:
                spec = self.json_type_spec(s, vt, defs)
            except EnglishError:
                spec, defs = None, None
            return Expr("text", lambda env, vf=vf, vt=vt, sp=spec, df=defs: to_json_text(vf(env), vt, spec=sp, defs=df))
        if s.at_word("smallest", "largest", "average") and s.peek(1).is_word("of"):
            which = s.peek().low
            s.next()
            s.next()
            try:
                items = self.primary(s)
            except EnglishError:
                items = None
            if items is not None and is_list(items.type):
                self.need(s, items)
                it = item_type(items.type)
                allowed = ("number", "money", "percent") if which == "average" else ("number", "money", "percent", "time", "date")
                if it not in allowed:
                    s.fail_span(f'"the {which} of" needs a list of {", ".join(allowed)}, not {self.describe(items.type)}.',
                                items.span, teach="arith")
                lf = items.fn
                if which == "smallest":
                    def fn_min(env, lf=lf):
                        vals = lf(env)
                        return min(vals) if vals else None
                    return Expr(opt(it), fn_min)
                if which == "largest":
                    def fn_max(env, lf=lf):
                        vals = lf(env)
                        return max(vals) if vals else None
                    return Expr(opt(it), fn_max)
                def fn_avg(env, lf=lf):
                    vals = lf(env)
                    return (sum(vals, Fraction(0)) / len(vals)) if vals else None
                return Expr(opt(it), fn_avg)
            s.i = start
            del self.notes[mark:]
        j = s.i
        while j < len(s.toks) - 1 and s.toks[j].kind == "WORD" and not s.toks[j].is_word("of"):
            j += 1
        if j > s.i and s.toks[j].is_word("of") and s.toks[j + 1].is_word("each"):
            prop_name = " ".join(t.low for t in s.toks[s.i:j])
            k = j + 2
            while k < len(s.toks) - 1 and s.toks[k].kind == "WORD" and not s.toks[k].is_word("in"):
                k += 1
            if k > j + 2 and s.toks[k].is_word("in"):
                each_noun = " ".join(t.low for t in s.toks[j + 2:k])
                each_tok = s.toks[j + 2]
                s.i = k + 1
                items = self.primary(s)
                self.need(s, items)
                if not is_list(items.type) or item_type(items.type) not in self.kinds:
                    s.fail_span(f'"of each ... in ..." needs a list of things, not {self.describe(items.type)}.',
                                items.span, teach="list")
                kind = item_type(items.type)
                K = self.kinds[kind]
                anc_words = {self.kinds[a].word for a in self.ancestors(kind) if a in self.kinds} | {"item", "thing"}
                if each_noun not in anc_words:
                    s.fail(f'Each item in {items.text} is {article(K.word)}, not "{each_noun}".', each_tok,
                           hint=f'Write: "the {prop_name} of each {K.word} in {items.text}".', teach="fit")
                if K.is_record:
                    if prop_name in K.fields:
                        ptype = K.fields[prop_name]
                        getter = lambda env, t, f=prop_name: t.field(f)
                    elif prop_name in K.props:
                        prop = K.props[prop_name]
                        ptype = prop.type
                        getter = lambda env, t, p=prop: p.fn(env.world, t)
                    else:
                        s.fail(f'"{prop_name}" is not a property of {article(K.word)}.', s.toks[start], teach="unknown_property")
                elif prop_name == "name":
                    ptype = "text"
                    getter = lambda env, t: alive(t).name
                elif prop_name in K.fields:
                    ptype = K.fields[prop_name]
                    getter = lambda env, t, f=prop_name: alive(t).fields[f]
                elif prop_name in K.props:
                    prop = K.props[prop_name]
                    ptype = prop.type
                    getter = lambda env, t, p=prop: p.fn(env.world, alive(t))
                else:
                    s.fail(f'"{prop_name}" is not a property of {article(K.word)}.', s.toks[start], teach="unknown_property")
                if is_opt(ptype):
                    s.fail(f'"{prop_name}" may be nothing; project a non-optional property or loop with "For each".',
                           s.toks[start], teach="nothing_checks")
                lf = items.fn
                return Expr(LIST + ptype, lambda env, lf=lf, getter=getter: tuple(getter(env, t) for t in lf(env)))
            s.i = start
            del self.notes[mark:]
        return None

    def list_phrase(self, s, the):
        """'the first of <list>', 'the last of <list>', 'the total of <list>'. Told from
        'the first 3 letters of', 'the total worth of' and a property or worked-out value
        called "first", "last" or "total" by the "of" straight after the word, and by
        the value after "of" being a list. None, with nothing read, otherwise."""
        if not (s.at_word("first", "last", "total") and s.peek(1).is_word("of")):
            return None
        start, mark, word = s.i, len(self.notes), s.peek()
        s.next()
        s.next()
        try:
            items = self.primary(s)
        except EnglishError:
            items = None
        if items is None or not is_list(items.type):
            s.i = start
            del self.notes[mark:]
            return None
        self.need(s, items)
        other = None  # another reading of the same words: a worked-out value or property called so
        if word.low in self.workouts:
            other = f'the worked-out value "the {word.low}"'
        elif word.low in self.member_names:
            other = f'a property called "{word.low}"'
        if other is not None:
            text = s.line.text[the.col:s.prev_end(the.col)]
            s.fail_span(f'"{text}" can be read two ways: as the {word.low} item of the list, or as {other}.',
                        (the.col, s.prev_end(the.col)), hint="Rename that worked-out value or property, so that "
                        f'"the {word.low} of" a list reads one way.', teach="ambiguous_name")
        lf, item = items.fn, item_type(items.type)
        if word.low == "total":
            if item not in ("number", "money"):
                s.fail_span(f"Only numbers and money can be added up, but {items.text} is "
                            f"{self.describe(items.type)}.", items.span, teach="arith")
            return Expr(item, lambda env: sum(lf(env), Fraction(0)))
        if word.low == "first":
            return Expr(opt(item), lambda env: next(iter(lf(env)), None))
        return Expr(opt(item), lambda env: lf(env)[-1] if lf(env) else None)

    def choice_step(self, s):
        words = next((w for w in (("next", "choice", "after"), ("choice", "before")) if s.at_words(*w)), None)
        if words is None:
            return None
        for view in (self.scope.visible(), self.names, self.workouts):
            match = self.match_words(s, view)
            if match and match[1] >= 2:
                return None
        for _ in words:
            s.next()
        value = self.primary(s)
        if value.type == SHARED:
            self.need(s, value)
        if base(value.type) not in self.choice_sets:
            s.fail_span(f'"The {" ".join(words)}" steps through a set of choices, but {value.text} is '
                        f"{self.describe(value.type)}.", value.span, teach="next_choice")
        cset = self.choice_sets[base(value.type)]
        if cset.payloads:
            s.fail_span(f'"The {" ".join(words)}" only works on plain choice sets without payload properties.',
                        value.span, teach="next_choice")
        order = cset.displays
        step = 1 if words[0] == "next" else -1
        vf = value.fn

        def fn(env):
            choice = vf(env)
            place = -1 if choice is None else order.index(choice) + step
            return order[place] if 0 <= place < len(order) else None
        return Expr(opt(value.type), fn)

    NUMBER_PHRASES = (("remainder", "of"), ("square", "root", "of"), ("larger", "of"), ("smaller", "of"),
                      ("absolute", "value", "of"))

    def number_phrase(self, s, the):
        """'the remainder of <value> divided by <value>', 'the square root of <value>',
        'the larger of <value> and <value>', 'the smaller of ...', 'the absolute value of
        <value>'. Each <value> is a single value or a bracketed expression. Recognised by
        position: the words stay free for names, and when a worked-out value of the same
        name is in view the phrase is refused as having two readings. None, with nothing
        read, if the words are not one of these."""
        words = next((w for w in self.NUMBER_PHRASES if s.at_words(*w)), None)
        if words is None:
            return None
        start, mark = s.i, len(self.notes)
        name = " ".join(words[:-1])
        for _ in words:
            s.next()
        try:
            first = self.primary(s)
            second = None
            if name == "remainder":
                if not s.at_words("divided", "by"):
                    raise EnglishError("not this form")
                s.next()
                s.next()
                second = self.primary(s)
            elif name in ("larger", "smaller"):
                if not s.at_word("and"):
                    raise EnglishError("not this form")
                s.next()
                second = self.primary(s)
        except EnglishError:
            s.i = start
            del self.notes[mark:]
            return None
        if name in self.workouts:
            text = s.line.text[the.col:s.prev_end(the.col)]
            s.fail_span(f'"{text}" can be read two ways: as EnglishScript\'s own "the {name} of", or as the '
                        f'worked-out value "the {name}" of this program.', (the.col, s.prev_end(the.col)),
                        hint=f'Rename the worked-out value, so that "the {name} of" reads one way.',
                        teach="ambiguous_name")
        sides = [first] + ([second] if second is not None else [])
        for side in sides:
            self.need(s, side)
        ff = first.fn
        if name in ("larger", "smaller"):
            if first.type != second.type or first.type not in ("number", "money", "percent"):
                s.fail_span(f'"The {name} of" takes two numbers, two amounts of money or two percentages, but '
                            f"{first.text} is {self.describe(first.type)} and {second.text} is "
                            f"{self.describe(second.type)}.", (first.span[0], second.span[1]), teach="compare_kinds")
            sf, pick = second.fn, (max if name == "larger" else min)
            out = Expr(first.type, lambda env: pick(ff(env), sf(env)))
            if first.sym is not None and second.sym is not None:
                out.sym = SMinMax("max" if name == "larger" else "min", first.sym, second.sym, first.type)
            return out
        if name == "absolute value":
            if first.type not in ("number", "money", "percent"):
                s.fail_span(f"Only a number, money or a percentage has an absolute value, but {first.text} is "
                            f"{self.describe(first.type)}.", first.span, teach="arith")
            out = Expr(first.type, lambda env: abs(ff(env)))
            if first.sym is not None:
                out.sym = SAbs(first.sym, first.type)
            return out
        for side in sides:
            if side.type != "number":
                s.fail_span(f'"The {name} of" works on plain numbers, but {side.text} is '
                            f"{self.describe(side.type)}.", side.span, teach="arith")
        if name == "square root":
            return Expr("number", lambda env: square_root(ff(env)))
        sf = second.fn
        return Expr("number", lambda env: remainder(ff(env), sf(env)))

    def list_item(self, s):
        """'item <number> of <list>': the item, if there is one (numbered from 1).
        Returns the Expr, or None with nothing read if what follows is not this form.
        Its target lets "Set item <number> of <list> to ..." change it."""
        start, mark, col = s.i, len(self.notes), s.peek().col
        word = s.next().low  # item, or letter
        try:
            number = self.primary(s)
            if not s.at_word("of"):
                raise EnglishError("not an item")
            s.next()
            items = self.primary(s)
        except EnglishError:
            s.i = start
            del self.notes[mark:]
            return None
        if word == "letter":
            return self.text_letter(s, col, number, items)
        if not is_list(items.type):
            if self.scope.find("item") or "item" in self.names:
                s.i = start
                del self.notes[mark:]
                return None
            s.fail_span(f'"Item ... of" takes an item from a list, but {items.text} is '
                        f"{self.describe(items.type)}.", items.span, teach="list")
        self.need(s, number)
        self.need(s, items)
        if number.type != "number":
            s.fail_span(f"An item is found by its number, but {number.text} is {self.describe(number.type)}.",
                        number.span, teach="list")
        nf, lf = number.fn, items.fn

        def fn(env):
            values, n = lf(env), nf(env)
            if n.denominator != 1 or not 1 <= n <= len(values):
                return None
            return values[int(n) - 1]
        expr = self.stamp(s, Expr(opt(item_type(items.type)), fn), col)
        expr.check = f"If {expr.text} is not nothing:"
        if items.target is not None and items.target[0] in ("var", "field"):
            expr.target = ("item", items, number)
        return expr

    def text_letter(self, s, col, number, text):
        """'letter <number> of <text>': that letter, if there is one (numbered from 1)."""
        self.need(s, number)
        self.need(s, text)
        if base(text.type) != "text":
            s.fail_span(f'"Letter ... of" takes a letter from text, but {text.text} is {self.describe(text.type)}.',
                        text.span, teach="text_only")
        if number.type != "number":
            s.fail_span(f"A letter is found by its number, but {number.text} is {self.describe(number.type)}.",
                        number.span, teach="text_only")
        nf, tf = number.fn, text.fn

        def fn(env):
            value, n = tf(env), nf(env)
            if n.denominator != 1 or not 1 <= n <= len(value):
                return None
            return value[int(n) - 1]
        expr = self.stamp(s, Expr("text?", fn), col)
        expr.check = f"If {expr.text} is not nothing:"
        return expr

    def find_by_name(self, s):
        """'the dragon called "Smaug"': the first such thing with that name, ignoring capitals."""
        kind = self.nouns[s.next().low][0]
        s.next()  # called
        name = self.primary(s)
        self.need(s, name)
        if name.type != "text":
            s.fail_span(f"A name is text, but {name.text} is {self.describe(name.type)}.", name.span,
                        hint='Put the name in quotes, such as "Smaug".', teach="fit")
        nf = name.fn

        def fn(env):
            wanted = nf(env).lower()
            for thing in env.world.things.get(kind, []):
                if thing.name.lower() == wanted:
                    return thing
            return None
        return Expr(opt(kind), fn)

    def template(self, s, tok, encode_url=False):
        """A quoted text, with {expressions} filled in when it is said.

        Inside the quotes, "" is one quote, {{ and }} are braces, and
        {new line} is a line break.
        """
        raw, start = tok.text[1:-1], tok.col + 1  # the text as written, so columns line up
        parts, plain, i = [], [], 0
        escapes = {'""': '"', "{{": "{", "}}": "}"}
        while i < len(raw):
            pair = raw[i:i + 2]
            if pair in escapes:
                plain.append(escapes[pair])
                i += 2
                continue
            if raw[i] == "}":
                raise EnglishError('This "}" closes no fill-in.', s.line, start + i, 1,
                                   hint='To show a brace itself, write it twice: "}}".', teach="fill_in",
                                   fix=swap(s.line, start + i, start + i + 1, "}}"))
            if raw[i] != "{":
                plain.append(raw[i])
                i += 1
                continue
            k = raw.find("}", i)
            if k >= 0 and '"' in raw[i:k]:
                # The quote of a text inside a fill-in, written "" so as not to end the text, is still a quote.
                raise EnglishError(
                    "A fill-in can't contain quotes, not even doubled ones.", s.line, start + i + raw[i:k].index('"'), 1,
                    hint='Put the text in a variable first ("Let the word be ...") and fill in {the word}.',
                    teach="fill_in")
            if k < 0:
                if "}" in s.line.text[tok.end:]:
                    # The brace is closed after a quote: the quote inside the fill-in ended the text.
                    raise EnglishError(
                        "A fill-in can't contain quotes: the quote inside these braces ends the text.",
                        s.line, start + i, 1,
                        hint='Put the text in a variable first ("Let the word be ...") and fill in {the length of the word}.',
                        teach="fill_in",
                    )
                raise EnglishError('This "{" has no "}" to close it.', s.line, start + i, 1,
                                   hint='To show a brace itself, write it twice: "{{".', teach="fill_in")
            toks = tokenize(s.line.text, s.line, start + i + 1, start + k)
            toks.append(Token("END", "", start + k))
            sub = Sentence(s.line, toks)
            if sub.at_end():
                sub.fail("There is nothing between these braces.", hint='Put a value between them, such as '
                         '"{Smaug\'s age}", or write "{{" to show a brace itself.', teach="fill_in")
            if sub.at_words("new", "line") and sub.peek(2).kind == "END":
                plain.append("\n")
            else:
                inner = self.expr(sub)
                self.end(sub)
                self.sayable(sub, inner)
                parts.append("".join(plain))
                plain = []
                parts.append(inner)
            i = k + 1
        parts.append("".join(plain))
        if encode_url:
            from .libraries._web_core import build_address
            items = [p for p in parts if not (isinstance(p, str) and p == "")]

            def url_fn(env):
                return build_address([(not isinstance(p, str), p if isinstance(p, str) else fmt(p.fn(env), p.type))
                                      for p in items])
            return Expr("text", url_fn, literal=len(parts) == 1)

        def fn(env):
            return "".join(p if isinstance(p, str) else fmt(p.fn(env), p.type) for p in parts)
        return Expr("text", fn, literal=len(parts) == 1)

    def sayable(self, s, expr):
        if expr.type == SHARED:
            self.which_set(s, expr)
        if is_list(expr.type):
            s.fail_span(
                f"{cap(expr.text)} is a list, and a list can't be said directly yet.", expr.span,
                hint='Go through it with "For each ... in ...:" and say each item.', teach="list",
            )

    # --------------------------------------------------------- collections

    def noun_ahead(self, s, offset=0, plural_only=False):
        """Is this the start of '<adjective>* <kind>'?"""
        for k in range(offset, len(s.toks) - s.i):
            tok = s.peek(k)
            if tok.kind != "WORD":
                return False
            if tok.low in self.nouns:
                return not plural_only or self.nouns[tok.low][1]
            if tok.low in KEYWORDS or tok.low in self.names or self.scope.find(tok.low):
                return False
        return False

    def group_head(self, s):
        """A group starting with 'all', a kind, or a possessive pronoun and a plural."""
        if s.at_word(*POSSESSIVES):
            return self.noun_ahead(s, 1, plural_only=True)
        return s.at_word("all") or (self.noun_ahead(s) and not self.scope.find(s.peek().low))

    def collection(self, s, plural, value_start=None):
        """'grumpy dragons', 'treasures of Smaug', 'its treasures', 'Smaug's treasures'."""
        start = s.peek().col
        owner = None
        tok = s.peek()
        if plural and tok.is_word(*POSSESSIVES) and self.noun_ahead(s, 1, plural_only=True):
            s.next()
            owner = self.stamp(s, self.pronoun(s, tok), start)
            owner.text = f"the {self.word_of(owner.type)}"  # reads better than "its" in notes and errors
        else:
            if plural:
                s.eat_word("all")
            if not self.noun_ahead(s) or (plural and self.scope.find(s.peek().low)):
                tok = s.peek()
                shown = [K for k, K in self.kinds.items() if self.kind_visible(k)]
                singulars, plurals = [K.word for K in shown], [K.plural for K in shown]
                if not plural:
                    for k in range(len(s.toks) - s.i):  # the kind may follow adjectives
                        if s.peek(k).kind != "WORD":
                            break
                        self.hidden_here(s, k)
                    single = dict(zip(plurals, singulars))
                    self.misspelt(s, tok, singulars + plurals, "unknown_kind", lambda w: single.get(w, w))
                    if tok.kind != "WORD":
                        s.fail('After "For each" comes a kind, such as "dragon".', hint=self.kinds_hint(),
                               teach="loop_form")
                    s.fail(f'I don\'t know the kind "{tok.text}".',
                           hint=self.plural_hint(tok.text) or self.kinds_hint(tok.text), teach="unknown_kind")
                starts_value = tok.kind != "WORD" or (
                    tok.low in ("the",) + POSSESSIVES + PRONOUNS or self.match_words(s, self.names)
                    or self.match_words(s, self.scope.visible()) or tok.low in KEYWORDS)
                if not starts_value:
                    self.hidden_here(s)
                    self.misspelt(s, tok, plurals, "unknown_kind")
                    s.fail(f'I don\'t know the kind "{tok.text}".',
                           hint=self.plural_hint(tok.text) or (
                               "A group is written in the plural: " + ", ".join(some_of(plurals, tok.text)) + "."
                               if plurals else "No kind has been described yet."), teach="unknown_kind")
                owner = self.primary(s, dangling_ok=True)
                if s.peek().kind != "POS":
                    s.fail_span(
                        'This needs a group of things here, such as "all dragons" or "Smaug\'s treasures".',
                        owner.span, teach="number_agreement",
                    )
                s.next()
        adjectives = []
        while True:
            tok = s.peek()
            if tok.kind != "WORD":
                s.fail('This needs a kind here, such as "dragon".', hint=self.kinds_hint(), teach="unknown_kind")
            if tok.low in self.nouns:
                break
            adjectives.append(s.next())
        kind, is_plural = self.nouns[tok.low]
        K = self.kinds[kind]
        K.plural_used = K.plural_used or is_plural
        noun = s.next()
        if plural and not is_plural:
            s.fail(f'More than one is meant here, so write "{K.plural}".', noun, teach="number_agreement",
                   fix=s.replace(noun, K.plural))
        if not plural and is_plural:
            s.fail(f'"For each" takes them one at a time, so write "{K.word}".', noun, teach="number_agreement",
                   fix=s.replace(noun, K.word))
        tests = []
        for adj_tok in adjectives:
            adj = K.adjectives.get(adj_tok.low)
            if not adj:
                self.unknown_adjective(s, adj_tok, kind)
            if adj.roles:
                self.role_in_front(s, adj_tok, adj, K)
            tests.append(adj.fn)
            adj.used = True
            self.affects(None, ("field", kind, "*", None))
            self.note(f'"{adj_tok.text}" → {adj.source}')
        if owner is None and s.at_word("of"):
            s.next()
            owner = self.primary(s)
        link = None
        if owner is not None:
            self.need(s, owner)
            if owner.type not in self.kinds:
                s.fail_span(f"{cap(owner.text)} is {self.describe(owner.type)}, so nothing can belong to it.",
                            owner.span, teach="props_of")
            link = self.relation(s, K, owner, noun)
        filters = []  # (hidden variable, condition) for each "whose", all of which must hold
        indexed = None  # (property, fn(env) -> value) when the first filter can use an index
        while s.at_word("whose") and (not filters or self.in_thing_whose == 0):
            s.next()
            match = self.match_member(s, kind)
            if not match:
                self.no_member(s, kind)
            hidden = f"\0each{self.uid()}"
            each = Expr(kind, lambda env, hidden=hidden: env.get(hidden))
            each.span = (s.peek().col, s.peek().col)
            each.text = f"the {K.word}"
            left = self.member(s, each, match)
            after_member = s.i
            self.filtering += 1
            try:
                cond = self.comparison_rest(s, left)
            finally:
                self.filtering -= 1
            if not filters and not adjectives and cond.equal is not None and cond.equal[0] is left \
                    and left.target is not None and left.target[0] == "field":
                # "whose <stored property> is <value>", first: the things are found through an
                # index (World.lookup), not by visiting every one.
                indexed = (match[0], cond.equal[1].fn)
            filters.append((hidden, cond.fn))
            if value_start is not None:
                self.whose_then_sum(s, value_start, after_member)
            # More filters: "whose row is 1 and whose column is 2", except inside a "whose"
            # part of a thing being made, where "and whose" belongs to the thing (whose_parts).
            if not (s.at_words("and", "whose") and self.in_thing_whose == 0):
                break
            s.next()
        if filters and self.in_thing_whose:
            self.group_ended = s.i  # for whose_parts: a group with "whose" ended here
        whose = filters or None

        owner_fn = owner.fn if owner is not None else None

        def fn(env):
            world = env.world
            items = world.things.get(kind, [])
            if indexed is not None and items:
                # The value doesn't depend on the thing, so it is worked out once.
                items = world.lookup(kind, indexed[0], indexed[1](env))
            if link:
                mine = alive(owner_fn(env))
                items = [x for x in items if x.fields[link] is mine]
            for test in tests:
                items = [x for x in items if test(world, x)]
            if whose:
                kept = []
                for x in items:
                    inner = Env(env)
                    for hidden_name, cond in whose:
                        inner.vars[hidden_name] = x
                        if not cond(inner):
                            break
                    else:
                        kept.append(x)
                items = kept
            return list(items)
        return Coll(kind, fn)

    COMPARING = {"is", "are", "not", "more", "less", "greater", "than", "at", "least", "most", "divisible", "by",
                 "contains", "starts", "ends", "with", "comes", "before", "after"}

    def whose_then_sum(self, s, value_start, after_member):
        """Refuse "the number of knights whose courage is more than 5 + 1": the arithmetic
        could belong to the filter's value or to the number."""
        k = after_member
        while s.toks[k].low in self.COMPARING or s.toks[k].is_punct("<", ">", "<=", ">=", "="):
            k += 1
        op = self.top_op(s, k, s.i)
        if op is None:
            return
        text, toks = s.line.text, s.toks
        end = toks[s.i - 1].end
        whole = text[value_start:end]
        op_tok = toks[op]
        readings = (f"  (1) ({text[value_start:op_tok.col].strip()}) {text[op_tok.col:end].strip()}\n"
                    f"  (2) {text[value_start:toks[k].col].strip()} ({text[toks[k].col:end].strip()})")
        s.fail_span(f'"{whole}" can be read two ways:', (op_tok.col, op_tok.end),
                    hint=readings + "\nPut brackets round the part that belongs together.", teach="value_order")

    def relation(self, s, K, owner, noun):
        """Which field makes a K 'of' the owner? There must be exactly one."""
        links = [f for f, t in K.fields.items() if base(t) == owner.type]
        phrase = f"{K.plural} of {owner.text}"
        if len(links) == 1:
            self.note(f'"{phrase}" → {K.plural} whose {links[0]} is {owner.text}')
            return links[0]
        if not links:
            s.fail(
                f"I don't know how {article(K.word)} belongs to {self.describe(owner.type)}: no property of "
                f"{article(K.word)} is {self.describe(owner.type)}.", noun,
                hint=f'Give it a property that points at one, such as "{article(K.word).capitalize()} has an owner '
                     f'({self.word_of(owner.type)})."',
                teach="of_link",
            )
        ways = len(links) if len(links) > 2 else "two"
        readings = "\n".join(f"  ({k}) {K.plural} whose {link} is {owner.text}" for k, link in enumerate(links, 1))
        s.fail(
            f'"{phrase}" can be read {ways} ways, because {article(K.word)} is tied to '
            f"{self.describe(owner.type)} by its {join_words(links)}:", noun,
            hint=f'{readings}\nSay which, such as "{K.plural} whose {links[0]} is {owner.text}".', teach="of_link",
        )

    # ---------------------------------------------------------- conditions

    def condition(self, s):
        """Comparisons joined by "and" or by "or".

        Each later comparison is only reached when the earlier ones went the
        right way, so it may rely on what they checked: after "X has a mount
        and", X's mount is known to be there.
        """
        saved = self.present
        start = s.peek().col
        try:
            negated = s.peek() if s.at_word("not") else None
            parts = [self.cond_atom(s)]
            spans = [(start, s.prev_end(start))]
            ops = []
            while s.at_word("and", "or"):
                if negated is not None:  # "not A and B": only the last of a chain may stand bare after "not"
                    self.not_mixed(s, start, negated, s.peek())
                op = s.next()
                if ops and op.low != ops[0].low:
                    self.mixed(s, start, ops[-1], op)
                ops.append(op)
                self.present = self.present | (parts[-1].nt if op.low == "and" else parts[-1].nf)
                negated = s.peek() if s.at_word("not") else None
                at = s.peek().col
                parts.append(self.cond_atom(s))
                spans.append((at, s.prev_end(at)))
        finally:
            self.present = saved
        if ops and ops[0].low == "and" and self.linting(s.line):
            self.between_advice(s, parts, spans)
        if not ops:
            return parts[0]
        fns = [p.fn for p in parts]
        if ops[0].low == "and":
            cond = Expr("truth", lambda env: all(f(env) for f in fns))
            cond.nt = frozenset().union(*(p.nt for p in parts))
            if all(p.sym is not None for p in parts):
                cond.sym = SBool("and", tuple(p.sym for p in parts))
        else:
            cond = Expr("truth", lambda env: any(f(env) for f in fns))
            cond.nf = frozenset().union(*(p.nf for p in parts))
            if all(p.sym is not None for p in parts):
                cond.sym = SBool("or", tuple(p.sym for p in parts))
        return cond

    def between_advice(self, s, parts, spans):
        """'the row is at least 26 and the row is less than 30' reads better as 'the row is between 26
        and 29'. Suggested only for whole numbers, and never mended by itself: for a fraction,
        "less than 30" and "at most 29" differ."""
        for (a, b), (first, last) in zip(zip(parts, parts[1:]), zip(spans, spans[1:])):
            if a.bound is None or b.bound is None or a.subject.text.lower() != b.subject.text.lower():
                continue
            ends = {}
            for op, n in (a.bound, b.bound):
                if n.denominator != 1:
                    break
                if op in (">", ">="):
                    ends["low"] = n + (op == ">")
                else:
                    ends["high"] = n - (op == "<")
            if len(ends) == 2 and ends["low"] <= ends["high"]:
                self.lint.warn(s.line, first[0], last[1] - first[0],
                               f'This reads more plainly as "{a.subject.text} is between {fmt(ends["low"], "number")} '
                               f'and {fmt(ends["high"], "number")}", if {a.subject.text} is a whole number.', None,
                               "between")

    def not_mixed(self, s, start, negated, op):
        """Refuse "not A and B" with its two readings."""
        text = s.line.text
        before = text[start:negated.col]
        a = text[negated.end:op.col].strip()
        rest = text[op.col:self.rest_end(s, op)].strip()
        readings = (f"  (1) {before}(not {a}) {rest}\n"
                    f"  (2) {before}not ({a} {rest})")
        s.fail(f'"not" followed by "{op.text}" can be read two ways:', negated,
               hint=readings + "\nPut brackets round the part that \"not\" turns round.", teach="and_or")

    @staticmethod
    def mixed(s, start, last, op):
        """Refuse "A and B or C", setting out the two readings."""
        text = s.line.text
        end, depth = s.toks[-1].col, 0  # the end of the sentence, before its period or colon,
        for tok in s.toks:  # or the bracket that closes the condition
            if tok.col < start or tok.kind == "END":
                continue
            depth += tok.is_punct("(") - tok.is_punct(")")
            if depth < 0:
                end = tok.col
                break
        before = text[start:last.col].strip()  # "A"
        middle = text[last.end:op.col].strip()  # "B"
        after = text[op.end:end].strip()  # "C"
        a, o = last.low, op.low
        readings = (f"  (1) ({before} {a} {middle}) {o} {after}\n"
                    f"  (2) {before} {a} ({middle} {o} {after})")
        s.fail(f'This mixes "and" with "or", so it can be read two ways:', op,
               hint=readings + "\nPut brackets round the part that belongs together.", teach="and_or")

    @staticmethod
    def negate(cond):
        inner = cond.fn
        flipped = Expr("truth", lambda env: not inner(env))
        flipped.nt, flipped.nf = cond.nf, cond.nt
        if cond.sym is not None:
            flipped.sym = SNot(cond.sym)
        return flipped

    def cond_atom(self, s):
        if s.at_word("not"):
            s.next()
            return self.negate(self.cond_atom(s))
        if self.uses_system() and (s.at_words("the", "file") or s.at_words("the", "folder")):
            mark = (s.i, len(self.notes))
            is_folder = s.peek(1).is_word("folder")
            s.next()
            s.next()
            try:
                path_expr = self.primary(s)
            except EnglishError:
                path_expr = None
            if path_expr is not None and (s.at_word("exists") or s.at_words("does", "not", "exist")):
                negated = False
                if s.at_word("exists"):
                    s.next()
                else:
                    for _ in range(3):
                        s.next()
                    negated = True
                self.need_text(s, path_expr, "check")
                pf = path_expr.fn
                if is_folder:
                    fn = (lambda env, pf=pf, neg=negated: (not Path(pf(env)).is_dir()) if neg else Path(pf(env)).is_dir())
                else:
                    fn = (lambda env, pf=pf, neg=negated: (not Path(pf(env)).is_file()) if neg else Path(pf(env)).is_file())
                return Expr("truth", fn)
            s.i = mark[0]
            del self.notes[mark[1]:]
        first_error = None
        if s.peek().is_punct("("):
            # "(A and B)" is a bracketed condition; "(a + b) is 3" is not.
            mark = (s.i, len(self.notes))
            try:
                return self.in_brackets(s, self.condition)
            except EnglishError as error:
                first_error, first_reached = error, s.i
            s.i = mark[0]
            del self.notes[mark[1]:]
        try:
            return self.comparison(s)
        except EnglishError as error:
            if first_error is not None and s.i <= first_reached and (first_error.col or 0) > (error.col or 0):
                raise first_error from None
            raise

    def comparison(self, s):
        return self.comparison_rest(s, self.expr(s))

    def comparison_rest(self, s, left):
        tok = s.peek()
        if self.in_by_the_end and (s.at_words("stays", "the", "same") or s.at_words("remains", "the", "same")
                                   or s.at_words("did", "not", "change")):
            end_col = s.peek(2).end
            s.fail('Write "stayed the same" inside "By the end".', tok, teach="promise_form",
                   fix=swap(s.line, tok.col, end_col, "stayed the same"))
        if s.at_words("stayed", "the", "same"):
            if not self.in_by_the_end:
                s.fail('"stayed the same" can be written only inside "By the end".', tok, teach="promise_form")
            for _ in range(3):
                s.next()
            if isinstance(left.sym, SField) and left.target is not None and left.target[0] == "field":
                if self.owner_tag(left.target[1]) is None:
                    s.fail('"stayed the same" can only be used on a direct property of a role or named thing, not a chain.',
                           tok, teach="promise_form")
                old_sym = SOldField(left.sym.target, left.sym.prop, left.type)
            elif isinstance(left.sym, SVar) and left.target is not None and left.target[0] == "var" and left.sym.slot in self.globals.names:
                old_sym = SOldVar(left.sym.slot, left.sym.name, left.type)
            else:
                s.fail('"stayed the same" comes straight after a stored property of a role or named thing, or a top-level variable.',
                       tok, teach="promise_form")
            cond = Expr("truth", lambda env: True)
            cond.sym = SCmp("==", left.sym, old_sym)
            return cond
        if tok.is_word("has"):
            return self.has_test(s, left)
        if tok.is_word("is", "are"):
            if tok.is_word("are") and self.one_thing(left) and self.linting(s.line):
                self.lint.are_after_one(s.line, tok, left.text)
            s.next()
            negated = s.eat_word("not")
            cond = self.tail(s, left)
            return self.negate(cond) if negated else cond
        if tok.is_punct("=") and s.peek(1).is_punct("="):
            s.fail('EnglishScript doesn\'t use "==".', tok,
                   hint=f'To test that two values are equal, write "is": {left.text} is ...', teach="symbols")
        if tok.is_punct("<", ">", "<=", ">=", "="):
            s.next()
            return self.compare(s, tok.text, left, self.expr(s))
        if tok.is_word("matches"):
            s.next()
            return self.pattern_test(s, left, "matches", "whole")
        if s.at_words("does", "not", "match"):
            for _ in range(3):
                s.next()
            return self.negate(self.pattern_test(s, left, "does not match", "whole"))
        for words in (("contains",), ("starts", "with"), ("ends", "with"), ("comes", "before"), ("comes", "after")):
            if s.at_words(*words):
                for _ in words:
                    s.next()
                if s.at_word("a", "an") and words[0] != "comes" and self.pattern_ahead(s, 1):
                    return self.pattern_test(s, left, " ".join(words), " ".join(words))
                return self.text_test(s, " ".join(words), left, self.expr(s))
        for words, phrase in ((("does", "not", "contain"), "contains"), (("does", "not", "start", "with"), "starts with"),
                              (("does", "not", "end", "with"), "ends with")):
            if s.at_words(*words):
                for _ in words:
                    s.next()
                if s.at_word("a", "an") and self.pattern_ahead(s, 1):
                    return self.negate(self.pattern_test(s, left, " ".join(words), phrase))
                return self.negate(self.text_test(s, phrase, left, self.expr(s)))
        if s.at_words("can", "be", "read", "as") or s.at_words("cannot", "be", "read", "as"):
            return self.readable(s, left)
        if tok.is_word("equals"):
            s.fail(f'A comparison is written with "is": "{left.text} is ...", not "equals".', tok,
                   teach="comparison", fix=s.replace(tok, "is"))
        if tok.kind == "END":
            s.fail(f'The sentence stops too soon: after "{left.text}" comes a comparison, such as "is" or '
                   '"is more than".', tok, teach="comparison")
        s.fail(f'After "{left.text}" comes a comparison, such as "is", "is less than" or "is at least".',
               teach="comparison")

    def readable(self, s, left):
        """'<value> can be read as <type>' and 'cannot be read as': would "as <type>" give a value?"""
        negated = s.next().low == "cannot"
        s.next()
        s.next()
        if s.peek(1).is_word("a", "an") and self.pattern_ahead(s, 2):
            read = self.read_as_match(s, left)
        elif self.type_after_as(s):
            read = self.read_as(s, left)
        else:
            s.fail('After "can be read as" comes a type, such as "a number", "money" or "a mood".', s.peek(1),
                   teach="conversion")
        if not is_opt(read.type):
            s.fail_span(f"{cap(left.text)} can always be read so, so there is nothing to check.",
                        (left.span[0], s.prev_end(0)), teach="nothing_checks")
        rf = read.fn
        cond = Expr("truth", lambda env: rf(env) is not None)
        return self.negate(cond) if negated else cond

    def one_thing(self, expr):
        """Is the value surely one thing, so that "is" goes with it, not "are"? When
        its last word looks plural, it may be a name such as "the totals": unsure."""
        words = re.findall(r"[^\W\d_]\w*", expr.text)
        if not words or is_list(expr.type):
            return False
        return not words[-1].lower().endswith("s")

    def text_test(self, s, phrase, left, right):
        """'contains', 'starts with', 'ends with', 'comes before', 'comes after'."""
        for side in (left, right):
            self.need(s, side)
        if phrase in ("comes before", "comes after") and left.type == "date" and right.type == "date":
            lf, rf = left.fn, right.fn
            op = "<" if phrase == "comes before" else ">"
            cond = Expr("truth", (lambda env: lf(env) < rf(env)) if op == "<" else (lambda env: lf(env) > rf(env)))
            cond.subject = left
            return cond
        for side in (left, right):
            if side.type != "text":
                s.fail_span(f'"{cap(phrase)}" is about text, but {side.text} is {self.describe(side.type)}.',
                            side.span, teach="text_only")
        lf, rf = left.fn, right.fn
        tests = {
            "contains": lambda a, b: b in a,
            "starts with": lambda a, b: a.startswith(b),
            "ends with": lambda a, b: a.endswith(b),
            "comes before": lambda a, b: a.casefold() < b.casefold(),
            "comes after": lambda a, b: a.casefold() > b.casefold(),
        }
        test = tests[phrase]
        cond = Expr("truth", lambda env: test(lf(env), rf(env)))
        cond.subject = left
        return cond

    def has_test(self, s, left):
        """'Robin has a mount' / 'Robin has no mount': is a property there?"""
        s.next()  # has
        self.need(s, left)
        if left.type not in self.kinds:
            s.fail_span(f"{cap(left.text)} is {self.describe(left.type)}, so it has no properties.", left.span,
                        teach="props_of")
        without = bool(s.eat_word("no"))
        if not without and not s.eat_word("a", "an"):
            s.fail('After "has" comes "a", "an" or "no", and then the property, as in "Robin has a mount".',
                   teach="has_form")
        match = self.match_member(s, left.type)
        if not match:
            self.no_member(s, left.type)
        name_tok = s.peek()
        declared, _ = self.getter(left.type, match[0])
        if not is_opt(declared) and not self.needless(None):
            s.fail(
                f"{article(left.type).capitalize()} always has {article(match[0])}, so there is nothing to check.",
                name_tok,
                hint='Only a property described with "if any" can be missing.', teach="nothing_checks",
            )
        prop = self.member(s, left, match)
        pf = prop.fn
        keys = frozenset([prop.key]) if prop.key is not None else NONE
        if without:
            cond = Expr("truth", lambda env: pf(env) is None)
            cond.nf = keys
        else:
            cond = Expr("truth", lambda env: pf(env) is not None)
            cond.nt = keys
        return cond

    def grouped_option_ahead(self, s, offset=0):
        tok = s.peek(offset)
        if tok.kind == "STRING":
            return 1
        match = self.match_words(s, self.choice_words, offset)
        return match[1] if match else 0

    def grouped_options(self, s, type_, row=False):
        if type_ != "text" and type_ not in self.choice_sets:
            s.fail("Grouped choices need text or a set of choices.")
        values = []
        while True:
            tok = s.peek()
            count = self.grouped_option_ahead(s)
            if not count:
                s.fail("Expected quoted text or a choice here.", tok)
            if tok.kind == "STRING":
                s.next()
                value, option_type = self.literal_text(s, tok, "A grouped choice"), "text"
            else:
                match = self.match_words(s, self.choice_words)
                value, option_type = self.choice_in(match[0], type_)
                for _ in range(count):
                    s.next()
            if option_type != type_:
                s.fail(f"This choice is {self.describe(option_type)}, but the subject is {self.describe(type_)}.", tok,
                       teach="compare_kinds")
            if value in values:
                s.fail(f'"{value}" is listed twice.', tok)
            values.append(value)
            if s.peek().is_punct(",") and not (row and s.peek(1).is_word("use")):
                s.next()
                s.eat_word("or")
                continue
            if s.at_word("or"):
                count = self.grouped_option_ahead(s, 1)
                following = s.peek(1 + count)
                if count and (following.kind == "END" or following.is_punct(",", ")") or
                              following.is_word("or", "and")):
                    s.next()
                    continue
            break
        return tuple(values)

    def choose_answer(self, s):
        ret_type = (
            self.workout.type if self.workout is not None else
            (self.verb.return_type if (self.verb is not None and self.verb.return_type is not None) else None)
        )
        if ret_type is None:
            s.fail('"Choose the answer" belongs inside a "To work out ...:" block or a verb with ", giving (...):".')
        for _ in range(4):
            s.next()
        subjects = self.case_subjects(s)
        self.end(s)
        self.needs_block(s, True)
        cases, otherwise = [], None
        for line in s.line.children:
            self.line = line
            child = Sentence(line)
            self.needs_block(child, self.these_lines_end(child))
            if child.eat_word("otherwise"):
                if otherwise is not None:
                    child.fail('Only one "Otherwise" is allowed.')
                child.expect_punct(",")
                child.expect_word("use")
                ans_expr = self.answer_value(child)
                otherwise = ans_expr.fn
                self._last_choose_else_sym = ans_expr.sym
                continue
            if otherwise is not None:
                child.fail('"Otherwise" must be the last row.')
            child.expect_word("for")
            case = self.case_head(child, subjects, cases, row=True)
            child.expect_punct(",")
            child.expect_word("use")
            saved_present = self.present
            self.present = self.merge_present(saved_present, case.known)
            try:
                with self.case_scope(case):
                    ans_expr = self.answer_value(child)
                    case.run = ans_expr.fn
                    case.sym_answer = ans_expr.sym
            finally:
                self.present = saved_present
            cases.append(case)
        if otherwise is None:
            missing = self.uncovered(subjects, cases)
            if missing is None:
                s.fail('A choice over text or numbers needs a final "Otherwise, use ..." row.', teach="case_form")
            if missing:
                shown = "; ".join(missing) if len(subjects) > 1 else join_words(missing)
                s.fail(f"These choices are missing: {shown}.", teach="case_form")
        fns, find = [subject.fn for subject in subjects], case_finder(cases)

        def step(env):
            case, inner = find([fn(env) for fn in fns], env)
            if case is not None:
                raise _Answer(case.run(inner))
            if otherwise is None:
                raise EnglishError("No choice matched.", stage="run")
            raise _Answer(otherwise(env))
        step.answers = step.leaves = True
        self.line = s.line
        branches = []
        for case in cases:
            cond_sym = self.case_sym(subjects, case)
            branches.append((cond_sym, (SReturn(getattr(case, "sym_answer", None), case.line),)))
        else_steps = (SReturn(getattr(self, "_last_choose_else_sym", None), s.line),) if otherwise is not None else ()
        step.sym = SIf(tuple(branches), else_steps, s.line)
        return step

    def depending_on(self, s):
        s.next()
        s.next()
        subjects = self.case_subjects(s)
        self.end(s)
        self.needs_block(s, True)
        before, lost = self.present, set()
        cases, otherwise = [], None
        all_answer, all_leave = True, True
        for line in s.line.children:
            self.line = line
            child = Sentence(line)
            self.needs_block(child, True)
            if child.eat_word("otherwise"):
                if otherwise is not None:
                    child.fail('Only one "Otherwise" is allowed.')
                self.end(child)
                case = None
            else:
                if otherwise is not None:
                    child.fail('"Otherwise" must be the last row.')
                child.expect_word("for")
                case = self.case_head(child, subjects, cases)
                self.end(child)
            self.present = self.merge_present(before, case.known if case is not None else NONE)
            with self.case_scope(case):
                steps = self.block(line.children)
            lost.update(before - self.present)
            all_answer = all_answer and self.answers(steps)
            all_leave = all_leave and self.leaves(steps)
            if case is None:
                otherwise = steps
            else:
                case.run = steps
                cases.append(case)
        self.present = before - lost
        bounded = [subject.type == "percent" and subject.key is not None and self.chance_key(subject.key) in before
                   for subject in subjects]
        missing = None if otherwise is not None else self.uncovered(subjects, cases, bounded)
        covered = otherwise is not None or missing == []
        if missing and bounded == [True] and self.linting(s.line):
            self.chance_gaps(s, subjects[0], cases)
        fns, run, find = [subject.fn for subject in subjects], self.run_block, case_finder(cases)

        def step(env):
            case, inner = find([fn(env) for fn in fns], env)
            if case is not None:
                run(case.run, inner)
            elif otherwise is not None:
                run(otherwise, env)

        if any(may_wait(case.run) for case in cases) or (otherwise is not None and may_wait(otherwise)):
            async def waiting(env):
                case, inner = find([await awaited(fn, env) for fn in fns], env)
                if case is not None:
                    await carry_out(case.run, Env(inner))
                elif otherwise is not None:
                    await carry_out(otherwise, Env(env))
            step.waits = waiting
        step.answers = covered and all_answer
        step.leaves = covered and all_leave
        step.sym = SIf(
            tuple((self.case_sym(subjects, case), tuple(getattr(st, "sym", None) for st in case.run)) for case in cases),
            tuple(getattr(st, "sym", None) for st in (otherwise or ())),
            s.line,
        )
        self.line = s.line
        return step

    @staticmethod
    def case_sym(subjects, case):
        if case.condition is not None:
            return None
        opts = []
        for option, _ in case.options:
            parts = []
            for subj, val in zip(subjects, option):
                if subj.sym is None:
                    return None
                kind = val[0]
                if kind == "anything":
                    parts.append(SConst(True, "yes or no"))
                elif kind == "is":
                    parts.append(SCmp("==", subj.sym, SConst(val[1], subj.type)))
                elif kind == "range":
                    parts.append(SBetween(subj.sym, SConst(val[1], subj.type), SConst(val[2], subj.type)))
                elif kind == "pattern":
                    return None
                else:
                    parts.append(SCmp(val[1], subj.sym, SConst(val[2], subj.type)))
            opts.append(parts[0] if len(parts) == 1 else SBool("and", tuple(parts)))
        return opts[0] if len(opts) == 1 else SBool("or", tuple(opts))

    def case_subjects(self, s):
        """Depending on <value> [and <value>]...: each subject is read once."""
        subjects = []
        while True:
            subject = self.whole_value(s)
            self.need(s, subject)
            if subject.type not in CASE_TYPES and subject.type not in self.choice_sets:
                s.fail_span("Grouped choices need text, a number, money, a percentage or a set of choices.",
                            subject.span, teach="case_form")
            subjects.append(subject)
            if not s.eat_word("and"):
                return subjects

    @contextmanager
    def case_scope(self, case):
        """Inside a case that names one pattern, "the <pattern>" is the match."""
        saved = self.scope
        if case is not None and case.found is not None:
            self.scope = Scope(saved)
            pattern = case.found[1]
            self.scope.names[pattern.name] = Binding(pattern.name, pattern.kind)
        try:
            yield
        finally:
            self.scope = saved

    def case_head(self, s, subjects, cases, row=False):
        """For <case>, <case> or <case> [, when <condition>]: what follows "For" in a case."""
        several = len(subjects) > 1
        options = []
        while True:
            start = s.peek()
            bracketed = several and s.eat_punct("(")
            option = []
            for k, subject in enumerate(subjects):
                if k:
                    s.expect_word("and", hint=f"This case needs a value for each of the {len(subjects)} subjects, "
                                              'joined by "and".', teach="case_form")
                option.append(self.case_value(s, subject))
            if bracketed:
                s.expect_punct(")")
            options.append((tuple(option), start))
            more = s.at_word("or") or (s.peek().is_punct(",") and not s.peek(1).is_word("when")
                                       and not (row and s.peek(1).is_word("use")))
            if more and several and not bracketed or several and len(options) > 1 and not bracketed:
                s.fail('With several subjects, "and" beside "or" can be read more than one way, so a list of '
                       "cases puts each case in brackets.", start, hint='For example: For (win and "Brock") or '
                       '(win and "Misty"):', teach="case_form")
            if not more:
                break
            if s.eat_punct(","):
                s.eat_word("or")
            else:
                s.next()
        condition = None
        found = [(k, m[1]) for option, _ in options for k, m in enumerate(option) if m[0] == "pattern"]
        case = Case(options, found[0] if len(options) == 1 and len(found) == 1 else None, s.line)
        narrow = set()
        if len(options) == 1:
            for k, (subj, val) in enumerate(zip(subjects, options[0][0])):
                if subj.key is not None and subj.type in self.choice_sets and val[0] == "is":
                    narrow.add(("variant", subj.key, subj.type, val[1].lower()))
        if narrow:
            case.known = frozenset(narrow)
        if s.peek().is_punct(",") and s.peek(1).is_word("when"):
            s.next()
            s.next()
            saved_p = self.present
            self.present = saved_p | case.known
            try:
                with self.case_scope(case):
                    condition = self.condition(s)
            finally:
                self.present = saved_p
            case.known, case.condition = case.known | condition.nt, condition.fn
        for option, tok in options:
            self.reachable(s, option, tok, cases, options)
        return case

    def case_value(self, s, subject):
        """One subject's value in a case: ("is", value), ("anything",), ("range", low, high),
        ("pattern", the pattern or None, its program), or a comparison with a number written out."""
        tok, type_ = s.peek(), subject.type
        if type_ in self.choice_sets or type_ == "text":
            match = self.match_words(s, self.choice_words)
            if match and not (type_ == "text" and tok.is_word("anything")):
                value, option_type = self.choice_in(match[0], type_)
                for _ in range(match[1]):
                    s.next()
                if option_type != type_:
                    s.fail(f"This choice is {self.describe(option_type)}, but the subject is "
                           f"{self.describe(type_)}.", tok, teach="compare_kinds")
                return ("is", value)
        if tok.is_word("anything"):
            s.next()
            return ("anything",)
        if type_ == "text":
            if tok.kind == "STRING":
                s.next()
                return ("is", self.literal_text(s, tok, "A grouped choice"))
            if s.at_word("a", "an") and self.pattern_ahead(s, 1):
                pattern, program = self.pattern_used(s, "For")
                return ("pattern", pattern, program)
            if tok.kind == "WORD":
                s.fail(f'"{tok.text}" is not a choice of the subject, which is text: a case of text is quoted text, '
                       'a pattern with "a" or "an", or "anything".', tok, teach="case_form")
            s.fail('Expected quoted text, a pattern with "a" or "an", or "anything" here.', tok, teach="case_form")
        if type_ in self.choice_sets:
            if tok.kind == "WORD":
                self.not_a_choice(s, tok, type_)
            s.fail('Expected a choice or "anything" here.', tok, teach="case_form")
        for words, op in ((("less", "than"), "<"), (("more", "than"), ">"), (("at", "least"), ">="),
                          (("at", "most"), "<=")):
            if s.at_words(*words):
                s.next()
                s.next()
                return ("compare", op, self.case_number(s, type_))
        low = self.case_number(s, type_)
        if not s.eat_word("to"):
            return ("is", low)
        to = s.toks[s.i - 1]
        high = self.case_number(s, type_)
        if high < low:
            s.fail("This range counts down: write the smaller end first.", to, teach="case_form")
        return ("range", low, high)

    def case_number(self, s, type_):
        tok = s.peek()
        minus = s.eat_punct("-")
        written = s.next() if s.peek().kind in ("NUMBER", "MONEY", "PERCENT", "STRING") else None
        if written is not None and written.kind == "STRING":
            s.fail(f"This is text, but the subject is {self.describe(type_)}.", written, teach="compare_kinds")
        if written is None:
            s.fail(f'Expected {self.describe(type_)} written out, a range such as "16 to 35", "more than 3" or '
                   '"anything" here.', tok, teach="case_form")
        if written.kind.lower() != type_:
            s.fail(f"This is {self.describe(written.kind.lower())}, but the subject is {self.describe(type_)}.",
                   written, teach="compare_kinds")
        return -written.value if minus else written.value

    @staticmethod
    def interval(value):
        """A number's case as (low, high, low counted, high counted), None for an end that is open."""
        if value[0] == "is":
            return value[1], value[1], True, True
        if value[0] == "range":
            return value[1], value[2], True, True
        op, n = value[1], value[2]
        return {"<": (None, n, True, False), "<=": (None, n, True, True), ">": (n, None, False, True),
                ">=": (n, None, True, True)}[op]

    def covers(self, above, below):
        """Does a case's value `above` match every value that `below` matches?"""
        if above[0] == "anything" or above == below:
            return True
        if below[0] == "anything" or below[0] == "pattern" or above[0] == "is":
            return False
        if above[0] == "pattern":
            return below[0] == "is" and pattern_match(above[2], below[1], 0, True, True) is not None
        a_low, a_high, a_low_in, a_high_in = self.interval(above)
        b_low, b_high, b_low_in, b_high_in = self.interval(below)
        low = a_low is None or (b_low is not None and (a_low < b_low or a_low == b_low and (a_low_in or not b_low_in)))
        high = a_high is None or (b_high is not None and (a_high > b_high or a_high == b_high
                                                           and (a_high_in or not b_high_in)))
        return low and high

    def reachable(self, s, option, tok, cases, options):
        """Refuse a case that an earlier one always takes: the same values with no "when" between,
        values under an "anything" or a range above, or the same pattern twice."""
        earlier = [(case.line, other) for case in cases if case.condition is None for other, _ in case.options]
        earlier += [(None, other) for other, _ in options if _.col < tok.col]
        for line, other in earlier:
            if all(self.covers(a, b) for a, b in zip(other, option)):
                where_ = "this case" if line is None else f"the case on line {line.number}"
                if len(option) == 1 and option[0][0] == "is" and option == other:
                    shown = option[0][1]
                    s.fail(f'"{shown}" is listed twice: {where_} takes it first.', tok, teach="case_form")
                s.fail(f"This case is never reached: {where_} takes everything it would.", tok,
                       hint="Take it out, or move it above the case that takes it.", teach="case_form")

    def uncovered(self, subjects, cases, bounded=()):
        """The values no case without "when" takes, as they would be written, for subjects that are
        sets of choices, chances from a judge (`bounded`), or taken whole by "anything"; None where only
        "Otherwise" can cover."""
        options = [option for case in cases if case.condition is None for option, _ in case.options]
        values = []
        for k, subject in enumerate(subjects):
            if subject.type in self.choice_sets:
                values.append([("is", display) for display in self.choice_sets[subject.type].displays])
            elif k < len(bounded) and bounded[k]:
                values.append(self.chance_pieces([option[k] for option in options]))
            else:
                values.append([None])
        missing = [combination for combination in itertools.product(*values)
                   if not any(all(self.takes(m, v) for m, v in zip(option, combination)) for option in options)]
        if missing and [None] in values:
            return None
        if len(subjects) == 1 and missing and missing[0][0][0] == "piece":
            return [self.piece_text(piece, subjects[0].type) for piece in self.joined_pieces(
                [combination[0] for combination in missing])]
        return [" and ".join(v[1] if v[0] == "is" else self.piece_text(v, subject.type)
                             for v, subject in zip(combination, subjects)) for combination in missing]

    def chance_gaps(self, s, subject, cases):
        """Warn of chances that fall between two cases, such as 70.5% after "30% to 70%" and
        "at least 71%". What lies below the lowest case or above the highest is left alone on purpose."""
        values = [option[0] for case in cases if case.condition is None for option, _ in case.options]
        pieces = [piece for piece in self.chance_pieces(values) if not any(self.takes(v, piece) for v in values)]
        gaps = [piece for piece in self.joined_pieces(pieces) if piece[1] > 0 and piece[2] < 1] if pieces else []
        if gaps:
            shown = join_words([self.piece_text(gap, subject.type) for gap in gaps], "or")
            self.lint.warn(s.line, s.toks[0].col, len(s.line.text) - s.toks[0].col,
                           f"No case takes a chance of {shown}.", 'Add a case for it, or an "Otherwise:".',
                           "case_form")

    def chance_pieces(self, written):
        """The pieces 0% to 100% falls into at the ends of the ranges written: each end alone, and what
        lies between two ends, so that every range takes each piece whole or not at all."""
        ends = {Fraction(0), Fraction(1)}
        for value in written:
            if value[0] in ("is", "range", "compare"):
                ends.update(end for end in self.interval(value)[:2] if end is not None and 0 <= end <= 1)
        ends = sorted(ends)
        pieces = []
        for k, end in enumerate(ends):
            pieces.append(("piece", end, end, True, True))
            if k + 1 < len(ends):
                pieces.append(("piece", end, ends[k + 1], False, False))
        return pieces

    def takes(self, value, cell):
        """Does a case's value take every value of `cell`: a choice, or a piece of 0% to 100%?"""
        if value[0] == "anything" or cell is None:
            return value[0] == "anything"
        if cell[0] == "is":
            return value == cell
        if value[0] not in ("is", "range", "compare"):
            return False
        low, high, low_in, high_in = self.interval(value)
        _, start, stop, start_in, stop_in = cell
        above = low is None or low < start or low == start and (low_in or not start_in)
        below = high is None or high > stop or high == stop and (high_in or not stop_in)
        return above and below

    @staticmethod
    def joined_pieces(pieces):
        """Pieces next to each other, put together into one."""
        joined = [pieces[0]]
        for piece in pieces[1:]:
            last = joined[-1]
            if last[2] == piece[1] and (last[4] or piece[3]):
                joined[-1] = ("piece", last[1], piece[2], last[3], piece[4])
            else:
                joined.append(piece)
        return joined

    @staticmethod
    def piece_text(piece, type_):
        _, low, high, low_in, high_in = piece
        if low == high:
            return fmt(low, type_)
        if low_in and high_in:
            return f"{fmt(low, type_)} to {fmt(high, type_)}"
        return (f"{'at least' if low_in else 'more than'} {fmt(low, type_)} and "
                f"{'at most' if high_in else 'less than'} {fmt(high, type_)}")

    def tail(self, s, left):
        """What follows "is": nothing, a comparison, an adjective, or a value."""
        if left.key == ("var", PROBLEM) and (s.at_word("a", "an") or s.at_words("no", "model") or s.at_words("no", "web")):
            return self.problem_kind(s)
        if s.at_word("nothing"):
            s.next()
            if not is_opt(left.type) and not self.needless(left):
                s.fail_span(f"{cap(left.text)} can't be nothing here, so there is nothing to check.", left.span,
                            teach="nothing_checks")
            lf = left.fn
            cond = Expr("truth", lambda env: lf(env) is None)
            if left.key is not None:
                cond.nf = frozenset([left.key])
            if left.sym is not None:
                cond.sym = SIsNone(left.sym)
            return cond
        if left.type == SHARED and not s.at_words("one", "of"):
            right = self.expr(s)
            if right.type == SHARED:
                self.which_set(s, left)
            return self.compare(s, "=", self.settled(s, left, right.type), right)
        if left.type == SHARED:
            left = self.settled_by_options(s, left)
        if is_opt(left.type) and self.equality_ahead(s, left):
            cond = self.tail(s, self.as_it_is(left))
            if cond.equal is not None and is_opt(cond.equal[1].type):
                cond.nt = cond.nt - {cond.equal[1].key}
            elif left.key is not None:
                cond.nt = cond.nt | {left.key}
            return cond
        if base(left.type) == "text" and s.at_word("a", "an"):
            for words, test in (
                (("capital", "letter"), is_capital),
                (("small", "letter"), is_small),
                (("line", "break"), lambda ch: ch == "\n"),
                (("digit",), lambda ch: ch in "0123456789"),
                (("letter",), str.isalpha),
                (("space",), lambda ch: ch == " "),
            ):
                if all(s.peek(1 + k).is_word(w) for k, w in enumerate(words)):
                    s.next()
                    for _ in words:
                        s.next()
                    self.need(s, left)
                    lf = left.fn
                    return Expr("truth", lambda env, lf=lf, test=test: (lambda v: len(v) == 1 and test(v))(lf(env)))
        if base(left.type) == "text" and s.at_word("whitespace"):
            in_view = (self.scope.find("whitespace") is not None or "whitespace" in self.names
                       or "whitespace" in self.workouts or "whitespace" in self.choice_words)
            if in_view:
                s.fail(
                    '"is whitespace" can be read two ways: as checking for a whitespace character, or comparing with the name "whitespace".',
                    s.peek(), hint='Rename "whitespace" so each sentence reads one way.', teach="ambiguous_name",
                )
            s.next()
            self.need(s, left)
            lf = left.fn
            return Expr("truth", lambda env, lf=lf: (lambda v: len(v) == 1 and v in " \t\r\n")(lf(env)))
        if base(left.type) in self.kinds and s.at_word("a", "an"):
            s.next()
            ktok = s.next()
            if ktok.is_word("thing"):
                target_kind = "\0thing"
            else:
                target_kind = self.need_kind(s, ktok).name
            left_base = base(left.type)
            if not (self.is_subkind(target_kind, left_base) or self.is_subkind(left_base, target_kind)):
                s.fail(f"{cap(left.text)} is {self.describe(left.type)}, so it can never be "
                       f"{self.describe(target_kind)}.", ktok, teach="compare_kinds")
            lf = left.fn
            def holds_kind(env):
                val = lf(env)
                return val is not None and env.world.is_kind(alive(val), target_kind)
            cond = Expr("truth", holds_kind)
            if left.key is not None:
                extra = {("is_kind", left.key, target_kind)}
                if is_opt(left.type):
                    extra.add(left.key)
                cond.nt = frozenset(extra)
            if left.sym is not None:
                cond.sym = SIsKind(left.sym, target_kind)
            return cond
        self.need(s, left)
        if s.at_words("one", "of"):
            s.next()
            s.next()
            values = self.grouped_options(s, left.type)
            lf = left.fn
            if left.type in self.choice_sets and self.choice_sets[left.type].payloads:
                def in_choices(env, lf=lf, values=values):
                    v = lf(env)
                    return (v.tag if isinstance(v, TaggedValue) else v) in values
                cond = Expr("truth", in_choices)
            else:
                cond = Expr("truth", lambda env: lf(env) in values)
            if left.sym is not None:
                cond.sym = SIn(left.sym, tuple(SConst(v, left.type) for v in values))
            return cond
        if s.at_word("in"):  # "<value> is in <list|set|map>"
            s.next()
            items = self.primary(s)
            self.need(s, items)
            if is_map(items.type):
                kt, _ = map_types(items.type)
                if not (self.is_subkind(left.type, kt) or self.is_subkind(kt, left.type)):
                    s.fail_span(f"{cap(items.text)} has {self.describe(kt)} keys, not {self.describe(left.type)}.",
                                (left.span[0], items.span[1]), teach="compare_kinds")
                lf, mf = left.fn, items.fn
                return Expr("truth", lambda env, lf=lf, mf=mf: lf(env) in mf(env))
            if is_set(items.type):
                it = set_item_type(items.type)
                if not (self.is_subkind(left.type, it) or self.is_subkind(it, left.type)):
                    s.fail_span(f"{cap(items.text)} holds {self.plural_type(it)}, not {self.describe(left.type)}.",
                                (left.span[0], items.span[1]), teach="compare_kinds")
                lf, sf = left.fn, items.fn
                return Expr("truth", lambda env, lf=lf, sf=sf: lf(env) in sf(env))
            if not is_list(items.type):
                s.fail_span(f'"Is in" asks whether a value is in a list, set or map, but {items.text} is '
                            f"{self.describe(items.type)}.", items.span, teach="list")
            if not (self.is_subkind(left.type, item_type(items.type)) or self.is_subkind(item_type(items.type), left.type)):
                s.fail_span(f"{cap(items.text)} holds {self.plural_type(item_type(items.type))}, so "
                            f"{left.text}, {self.describe(left.type)}, can't be one of its items.",
                            (left.span[0], items.span[1]), teach="compare_kinds")
            lf, items_fn = left.fn, items.fn
            if left.type in self.kinds and not self.kinds[left.type].is_record:
                def holds(env):
                    wanted = lf(env)
                    return any(v is wanted for v in items_fn(env))
                return Expr("truth", holds)
            return Expr("truth", lambda env: lf(env) in items_fn(env))
        adjective = left.type in self.kinds and self.kinds[left.type].adjectives.get("between")
        if adjective and not adjective.roles and s.at_word("between") and not (
                s.peek(1).kind == "END" or s.peek(1).is_word("and", "or") or s.peek(1).is_punct(",", ")")):
            s.fail(f'"is between" can be read two ways: "between" is an adjective of {self.kinds[left.type].plural} '
                   "here, and \"is between ... and ...\" also compares a value with two ends.", s.peek(),
                   hint=f"Rename the adjective, or compare a number: {left.text}'s ... is between ... and ....",
                   teach="between")
        if s.at_word("between") and not adjective and not any(self.match_words(s, view) for view in (
                self.scope.visible(), self.names, self.choice_words, self.workouts)):
            s.next()
            low_expr = self.expr(s)
            low = self.compare(s, ">=", left, low_expr)
            s.expect_word("and", hint=f'For example: "{left.text} is between 1 and 10".', teach="between")
            high_expr = self.expr(s)
            high = self.compare(s, "<=", left, high_expr)
            lf, hf = low.fn, high.fn
            cond = Expr("truth", lambda env: lf(env) and hf(env))
            if left.sym is not None and low_expr.sym is not None and high_expr.sym is not None:
                cond.sym = SBetween(left.sym, low_expr.sym, high_expr.sym)
            return cond
        phrases = (
            (("less", "than"), "<"), (("more", "than"), ">"), (("greater", "than"), ">"),
            (("at", "least"), ">="), (("at", "most"), "<="),
        )
        for words, op in phrases:
            if s.at_words(*words):
                s.next()
                s.next()
                return self.compare(s, op, left, self.expr(s))
        self.comparison_words(s)
        if s.at_words("divisible", "by"):
            s.next()
            s.next()
            return self.divisible(s, left, self.expr(s))
        tok = s.peek()
        if left.type in self.kinds and tok.kind == "WORD":
            adj = self.kinds[left.type].adjectives.get(tok.low)
            if adj:
                s.next()
                own = left.key == ("var", self.rule_for) and (adj.stored or adj.local)
                if self.probe is None or not own:
                    self.rule_refuses(s, (tok.col, tok.end), f'the adjective "{tok.text}"',
                                      hint="An adjective may read other things, which change without the rule "
                                           "being checked.")
                self.note(f'"{tok.text}" → {adj.source}')
                test, lf = adj.fn, left.fn
                adj.used = True
                self.affects(None, ("field", left.type, "*", self.owner_tag(left)))
                if adj.roles:
                    return self.adjective_with_roles(s, tok, adj, left)
                cond = Expr("truth", lambda env: test(env.world, alive(lf(env))))
                if left.sym is not None:
                    cond.sym = SAdj(left.sym, adj.name, left.type)
                return cond
            starts_value = (
                tok.low in ("the",) + POSSESSIVES + PRONOUNS
                or self.match_words(s, self.names)
                or self.match_words(s, self.scope.visible())
            )
            if not starts_value:
                named = [disp for disp, k in self.names.values() if k == left.type]
                self.unknown_adjective(s, tok, left.type, named)
        if left.type in self.choice_sets and tok.kind == "WORD" and not self.match_words(s, self.choice_words) \
                and not (tok.low in ("the",) + POSSESSIVES + PRONOUNS or self.match_words(s, self.names)
                         or self.match_words(s, self.scope.visible())):
            self.not_a_choice(s, tok, left.type)
        saved_tc = self.in_tag_compare
        self.in_tag_compare = left.type in self.choice_sets
        try:
            rhs = self.expr(s)
        finally:
            self.in_tag_compare = saved_tc
        return self.compare(s, "=", left, self.settled(s, rhs, left.type))

    def equality_ahead(self, s, left):
        """After "is" or "is not": does a plain comparison with a value, or "one of", follow?
        It can't go wrong on a value that may be nothing, which is then simply not equal."""
        if s.at_words("one", "of"):
            return True
        if s.at_word("a", "an") and base(left.type) in self.kinds:
            return False
        if s.at_word("in", "less", "more", "greater", "at", "divisible", "between"):
            return False
        K = self.kinds.get(base(left.type))
        return not (K is not None and s.peek().kind == "WORD" and s.peek().low in K.adjectives)

    @staticmethod
    def as_it_is(expr):
        """A value that may be nothing, to be compared as it is."""
        bare = Expr(base(expr.type), expr.fn)
        bare.text, bare.span, bare.key, bare.sym = expr.text, expr.span, expr.key, expr.sym
        return bare

    def adjective_with_roles(self, s, tok, adj, left):
        usage = f"It goes: {left.text} is {adj.name} " + " ".join(f"{r.prep} {article(r.name)}" for r in adj.roles)
        fns = []
        for role in adj.roles:
            if not s.eat_word(role.prep):
                s.fail(f'After "{tok.text}" comes "{role.prep}" and {article(role.name)}.', hint=usage + ".",
                       teach="adjective_roles")
            value = self.settled(s, self.primary(s), role.type)
            if not self.fits(value.type, role.type):
                if base(value.type) == base(role.type):
                    self.need(s, value)
                s.fail_span(f'"{cap(adj.name)}" wants {article(role.name)} here, but {value.text} is '
                            f"{self.describe(value.type)}.", value.span, hint=usage + ".", teach="fit")
            fns.append(value.fn)
        if self.filtering:
            self.filter_roles.append((tok, adj))
        test, lf = adj.fn, left.fn
        return Expr("truth", lambda env: test(env.world, alive(lf(env)), [fn(env) for fn in fns]))

    @staticmethod
    def role_in_front(s, tok, adj, K):
        role = adj.roles[0]
        s.fail(f'"{tok.text}" takes {article(role.name)}, so it can\'t stand in front of a kind: nothing would say '
               f"what it is {tok.text} {role.prep}.", tok,
               hint=f'Test each one instead: "If the {K.word} is {tok.text} {role.prep} ...:".',
               teach="adjective_roles")

    def choice_expected(self, s, want):
        """Where one of a set's choices is wanted and the word there is no value at all,
        say it is not one of the choices, rather than that the word is unknown."""
        tok = s.peek()
        if want is None or base(want) not in self.choice_sets or tok.kind != "WORD" or tok.low in KEYWORDS:
            return
        if (self.match_words(s, self.choice_words) or self.match_words(s, self.names)
                or self.match_words(s, self.scope.visible()) or self.match_words(s, self.workouts)):
            return
        self.not_a_choice(s, tok, base(want))

    def problem_kind(self, s):
        """'the problem is [not] a broken rule': what kind of problem it is (section 8.5).
        'the problem is [not] no model' takes no article."""
        test = self.problem_named(s)[2]
        return Expr("truth", lambda env: test(env.get(PROBLEM_ERROR)))

    def problem_named(self, s, raised=False):
        """A kind of problem where it is used: (what tells it apart, how it is written, its test of a
        problem). A program's own kinds are kinds of failure. With `raised`, only a program's own."""
        if (s.at_words("no", "model") or s.at_words("no", "web")) and not raised:
            s.next()
            second = s.next()
            name = f"no {second.low}"
            return ("language", name), name, lambda error, name=name: error.kind == name
        article_tok = s.next()
        toks = []
        while s.peek().kind == "WORD" and not s.at_word("and", "or"):
            toks.append(s.next())
        words = " ".join(t.low for t in toks)
        span = (article_tok.col, s.prev_end(article_tok.col))
        written = s.line.text[span[0]:span[1]]
        if words in ("no model", "no web") and not raised:
            s.fail(f'Write "{words}", without "a".', article_tok, teach="article",
                   fix=swap(s.line, article_tok.col, toks[-1].end, words))
        own = self.problem_kinds.get(words)
        if own is not None:
            if article_tok.low != own.article:
                s.fail(f'Write "{own.said}".', article_tok, teach="article",
                       fix=swap(s.line, article_tok.col, article_tok.end, own.article))
            return ("own", own.slot), own.said, lambda error, slot=own.slot: error.own == slot
        if raised and (words in PROBLEM_NAMES or article_tok.is_word("no")):
            s.fail_span(f'"{written}" is raised only by the language itself: "Fail because of" raises a kind of '
                        "problem the program names.", span,
                        hint='Name one first, such as "A missing move is a kind of problem.", or write "Fail because '
                             '<text>." for a failure.', teach="problem_kind_form")
        if words not in PROBLEM_NAMES:
            elsewhere = self.problem_kinds.elsewhere(words)
            if elsewhere is not None:
                message, hint = self.unseen(written, elsewhere.unit, words)
                s.fail_span(message, span, hint=hint, teach="shared")
            names = list(PROBLEM_NAMES) + list(self.problem_kinds)
            kinds = [k if k in ("no model", "no web") else article(k) for k in PROBLEM_NAMES]
            kinds += [self.problem_kinds[k].said for k in self.problem_kinds]
            close = close_words(words, names) if words else []
            fix = None
            if len(close) == 1 and toks:
                said = (self.problem_kinds[close[0]].said if close[0] in self.problem_kinds
                        else close[0] if close[0] in ("no model", "no web") else article(close[0]))
                fix = swap(s.line, article_tok.col, toks[-1].end, said)
            s.fail_span(f'"{written}" is not a kind of problem.', span,
                        hint="The kinds are: " + join_words(kinds, "and") + ".", teach="problem_kind", fix=fix)
        if article_tok.low != article(words).split(" ")[0]:
            s.fail(f'Write "{article(words)}".', article_tok, teach="article",
                   fix=swap(s.line, article_tok.col, article_tok.end, article(words).split(" ")[0]))
        if words == "failure":
            return ("language", words), article(words), lambda error: error.kind == "failure" or error.own is not None
        return ("language", words), article(words), lambda error: error.kind == words

    @staticmethod
    def kind_of_problem_ahead(s):
        """Is this "<kind> is a kind of problem.", told by its end before its first words are read?"""
        tail = s.toks[-6:-1]
        return len(s.toks) > 6 and all(tok.is_word(word) for tok, word in zip(tail, ("is", "a", "kind", "of",
                                                                                      "problem")))

    def define_problem_kind(self, s):
        """A | An <name> is a kind of problem."""
        usage = 'For example: "A missing move is a kind of problem."'
        first = s.next()
        if not first.is_word("a", "an"):
            s.fail('A kind of problem is named with "a" or "an", as the language\'s own kinds are.', first, hint=usage,
                   teach="problem_kind_form")
        toks = s.toks[s.i:len(s.toks) - 6]
        if not toks:
            s.fail("This kind of problem needs a name.", s.peek(), hint=usage, teach="problem_kind_form")
        for tok in toks:
            if tok.kind != "WORD" or tok.is_word("a", "an", "and", "or"):
                s.fail(f'A kind of problem is named with plain words, without "{tok.text}".', tok, hint=usage,
                       teach="problem_kind_form")
        name = " ".join(t.low for t in toks)
        span = (first.col, toks[-1].end)
        written = s.line.text[span[0]:span[1]]
        if name in PROBLEM_NAMES:
            s.fail_span(f'"{written}" is already a kind of problem of the language\'s own.', span,
                        hint="Choose another name.", teach="problem_kind_form")
        if name in PROBLEMS_SET_ASIDE:
            s.fail_span(f'"{written}" is set aside for a kind of problem the language will raise, so a program '
                        "can't name one so.", span, hint="Choose another name.", teach="problem_kind_form")
        if toks[0].is_word("no"):
            s.fail(f'A kind of problem may not start with "no": the language\'s "no model" is written that way, '
                   'without "a" or "an".', toks[0], hint="Choose another name.", teach="problem_kind_form")
        found = self.problem_kinds.clash(name, self.unit)
        if found is not None and (found.unit is self.unit or self.can_see(found.unit, name)):
            s.fail_span(f'"{written}" is already a kind of problem.', span, hint="Name each kind of problem once.",
                        teach="problem_kind_form")
        if found is not None:
            self.refuse_clash(s, toks[0], name, "a kind of problem", found.unit)
        for _ in toks:
            s.next()
        for _ in range(5):
            s.next()
        self.end(s)
        kind = ProblemKind(name, first.low, self.unit, self.slot(name, self.unit))
        self.problem_kinds[name] = kind
        self.defines("kind of problem", name, s.line, toks[0].col, toks[-1].end - toks[0].col)
        self.note(f'"{kind.said}" is a kind of problem, and so a kind of failure')

    def settled_by_options(self, s, expr):
        start, mark = s.i, len(self.notes)
        fitting = []
        for kind in expr.choices:
            s.i = start + 2
            try:
                self.grouped_options(s, kind)
                fitting.append(kind)
            except EnglishError:
                pass
            del self.notes[mark:]
        s.i = start
        if len(fitting) != 1:
            self.which_set(s, expr)
        return self.settled(s, expr, fitting[0])

    def choices_named(self, word):
        return [entry for entry in self.choice_words.anywhere(word) if self.choice_words.visible(word, entry)]

    def choice_value(self, word):
        sets = {kind: display for display, kind in self.choices_named(word)}
        if len(sets) == 1:
            (kind, display), = sets.items()
            expr = Expr(kind, lambda env: display, literal=True)
            expr.sym = SConst(display, kind)
            return expr
        expr = Expr(SHARED, None, literal=True)
        expr.choices = sets
        return expr

    def choice_in(self, word, kind):
        entries = self.choices_named(word)
        return next((entry for entry in entries if entry[1] == kind), entries[0])

    def settled(self, s, expr, want):
        kind = base(want) if want is not None else None
        if kind in self.match_kinds and base(expr.type) == "text":
            return self.made_match(s, expr, kind)
        if expr.type != SHARED:
            return expr
        if kind in expr.choices:
            display = expr.choices[kind]
            chosen = Expr(kind, lambda env: display, literal=True)
            chosen.span, chosen.text = expr.span, expr.text
            chosen.sym = SConst(display, kind)
            return chosen
        if kind in self.choice_sets:
            self.not_a_choice(s, next(t for t in s.toks if t.col == expr.span[0]), kind)
        self.which_set(s, expr)

    def made_match(self, s, expr, kind):
        """Text where a match of a pattern is wanted: a match read as text, or a quoted text that
        matches, checked here. Any other text becomes a match only by matching, with "as a <pattern>"."""
        pattern = self.match_kinds[kind]
        if expr.matched == kind:
            found = Expr(opt(kind) if is_opt(expr.type) else kind, expr.fn)
        elif expr.literal:
            text = expr.fn(None)
            match = pattern_match(pattern.program, text, 0, True, True)
            if match is None:
                s.fail_span(f"{expr.text} is not {article(pattern.name)}: it should look like {pattern.looks}.",
                            expr.span, teach="pattern_use")
            value = found_in(text, match, pattern.parts)
            found = Expr(kind, lambda env: value, literal=True)
        else:
            s.fail_span(f"{cap(expr.text)} is text, and {article(pattern.name)} is made only by matching.",
                        expr.span, hint=f"Write: {expr.text} as {article(pattern.name)}", teach="pattern_use")
        found.text, found.span, found.key, found.check = expr.text, expr.span, expr.key, expr.check
        return found

    def sets_of(self, expr):
        return [self.choice_sets[kind].word for kind in expr.choices]

    def which_set(self, s, expr, hint=None):
        sets = self.sets_of(expr)
        s.fail_span(f'"{expr.text}" is {join_words([f"one of the {pluralize(w)}" for w in sets])}, and nothing '
                    "here says which.", expr.span,
                    hint=hint or f'Name its set where it is kept, as in "Let the choice ({sets[0]}) be {expr.text}.", '
                                 "or compare it with a value of the set.", teach="shared_choice")

    def not_a_choice(self, s, tok, type_):
        """Refuse a word that is not one of the choices of the set `type_`."""
        cset = self.choice_sets[type_]
        self.misspelt(s, tok, cset.choices, "choice")
        s.fail(f'"{tok.text}" is not one of the {pluralize(cset.word)}: {article(cset.word)} is one of '
               f"{join_words(cset.choices, 'or')}.", tok,
               hint=f'To allow it, add it to the sentence that lists them: "{cap(article(cset.word))} is one of ...".',
               teach="choice")

    def comparison_words(self, s):
        """After "is": refuse a comparison written another way ("bigger than", "equal to",
        "no more than", "more then", "at lest"), with the comparison EnglishScript uses."""
        words = [s.peek(k) for k in range(5)]
        low = [t.low if t.kind == "WORD" else "" for t in words]
        if not low[0] or self.defined_word(low[0]):
            return
        found = None  # (how many words, what to write instead)
        or_equal = low[2:5] == ["or", "equal", "to"]
        if low[0] in BIGGER and low[1] == "than":
            found = (5, "at least") if or_equal else (2, "more than")
        elif low[0] in SMALLER and low[1] == "than":
            found = (5, "at most") if or_equal else (2, "less than")
        elif low[0] in ("above", "over"):
            found = (1, "more than")
        elif low[0] in ("below", "under"):
            found = (1, "less than")
        elif low[0] == "no" and low[1] in ("more", "greater", "bigger", "larger") and low[2] == "than":
            found = (3, "at most")
        elif low[0] == "no" and low[1] in ("less", "fewer", "smaller") and low[2] == "than":
            found = (3, "at least")
        elif low[0] == "equal" and low[1] == "to":
            found = (2, "")
        elif low[0:3] == ["the", "same", "as"]:
            found = (3, "")
        spelling = False
        if found is None:
            spelling = True  # a slip of the pen in the comparison's own words
            if low[0] in ("more", "less", "greater") and low[1] == "then":
                found = (2, f"{low[0]} than")
            elif low[0] == "at" and low[1] and len(close_words(low[1], ["least", "most"])) == 1:
                found = (2, "at " + close_words(low[1], ["least", "most"])[0])
            elif low[1] == "than" and len(close_words(low[0], ["more", "less", "greater"])) == 1:
                found = (2, close_words(low[0], ["more", "less", "greater"])[0] + " than")
            else:
                return
        count, right = found
        first, last = words[0], words[count - 1]
        written = s.line.text[first.col:last.end]
        if spelling:
            message = f'I don\'t know the words "{written}". Did you mean "{right}"?'
            fix = swap(s.line, first.col, last.end, right)
        elif right:
            message = f'"{written}" is written "{right}" in EnglishScript.'
            fix = swap(s.line, first.col, last.end, right)
        else:
            before = s.toks[s.i - 1]  # "is" or "not": what remains is "is 5"
            message = f'"is {written}" is written just "is" in EnglishScript.'
            fix = swap(s.line, before.end, last.end, "")
        s.fail_span(message, (first.col, last.end), teach="comparison", fix=fix,
                    category="spelling" if spelling else None)

    def divisible(self, s, left, right):
        for side in (left, right):
            self.need(s, side)
            if side.type != "number":
                s.fail_span(
                    f'"Divisible by" is about plain numbers, but {side.text} is {self.describe(side.type)}.',
                    side.span, teach="arith",
                )
        lf, rf = left.fn, right.fn
        check = f"{right.text} was 0. Check it first: If {right.text} is not 0:"

        def fn(env):
            divisor = rf(env)
            if divisor == 0:
                raise EnglishError("Nothing is divisible by zero.", stage="run", recoverable=True, teach="zero",
                                   hint=check)
            return (lf(env) / divisor).denominator == 1
        cond = Expr("truth", fn)
        cond.subject = left
        return cond

    def compare(self, s, op, left, right):
        self.need(s, left)
        if op == "=" and is_opt(right.type):
            cond = self.compare(s, op, left, self.as_it_is(right))
            cond.equal = (cond.equal[0], right)
            if right.key is not None:
                cond.nt = cond.nt | {right.key}
            return cond
        self.need(s, right)
        lt, rt = left.type, right.type
        if is_list(lt) or is_list(rt):
            s.fail_span("Lists can't be compared yet.", (left.span[0], right.span[1]),
                        hint='Go through a list with "For each ... in ...:".', teach="list")
        ordered = ("number", "money", "percent", "time", "date")
        same = lt == rt or (op == "=" and (self.is_subkind(lt, rt) or self.is_subkind(rt, lt)))
        if not same or (op != "=" and lt not in ordered):
            span = (left.span[0], right.span[1])
            if not same:
                hint = None
                if right.literal and rt == "number" and lt == "money":
                    hint = f"If you meant money, write ${right.text}."
                s.fail_span(f"I can't compare {self.describe(lt)} with {self.describe(rt)}: "
                            f"{left.text} is {self.describe(lt)}, and {right.text} is {self.describe(rt)}.",
                            span, hint=hint, teach="compare_kinds")
            s.fail_span("Only numbers, money, percentages, times and dates can be more or less than each other.", span,
                        teach="compare_kinds")
        lf, rf = left.fn, right.fn
        if op == "=":
            if lt in self.kinds and not self.kinds[lt].is_record:
                fn = lambda env: lf(env) is rf(env)
            elif lt in self.choice_sets and self.choice_sets[lt].payloads:
                def fn(env, lf=lf, rf=rf):
                    lv, rv = lf(env), rf(env)
                    if isinstance(lv, TaggedValue) and isinstance(rv, str):
                        return lv.tag == rv
                    if isinstance(rv, TaggedValue) and isinstance(lv, str):
                        return rv.tag == lv
                    return lv == rv
            else:
                fn = lambda env: lf(env) == rf(env)
        elif op == "<":
            fn = lambda env: lf(env) < rf(env)
        elif op == ">":
            fn = lambda env: lf(env) > rf(env)
        elif op == "<=":
            fn = lambda env: lf(env) <= rf(env)
        else:
            fn = lambda env: lf(env) >= rf(env)
        cond = Expr("truth", fn)
        cond.subject = left
        if left.sym is not None and right.sym is not None:
            cond.sym = SCmp("==" if op == "=" else op, left.sym, right.sym)
        if op == "=":
            cond.equal = (left, right)
            if lt in self.choice_sets and self.choice_sets[lt].payloads:
                if left.key is not None and right.literal:
                    tag = right.fn(None)
                    tag_str = tag.tag if isinstance(tag, TaggedValue) else str(tag)
                    cond.nt = cond.nt | {("variant", left.key, lt, tag_str.lower())}
                elif right.key is not None and left.literal:
                    tag = left.fn(None)
                    tag_str = tag.tag if isinstance(tag, TaggedValue) else str(tag)
                    cond.nt = cond.nt | {("variant", right.key, rt, tag_str.lower())}
        elif right.literal and rt == "number":
            cond.bound = (op, right.fn(None))
        return cond

    # -------------------------------------------------------------- blocks

    def block(self, lines, scope=None):
        saved = self.scope
        saved_span = self.span
        self.span = None if scope is self.globals else block_span(lines)
        self.scope = scope if scope is not None else Scope(saved)
        for line in lines:
            line.level = self.level  # how far in it is, for the trace
        self.level += 1
        try:
            steps, i, places = [], 0, []
            leaving, warned = False, False  # has a sentence that always leaves been seen?
            while i < len(lines):
                line = lines[i]
                place = i
                if not self.linting(line):
                    i, step = self.sentence(lines, i)
                else:
                    # Carry on after a refused sentence. What it would have
                    # defined is then unknown; the linter leaves out the errors
                    # that only that causes.
                    if line.broken:  # its words couldn't be read; already reported
                        self.lint.lost(line, self)
                        self.advise_inside(line.children)
                        i = self.past_sentence(lines, i)
                        continue
                    if line.stray:  # sentences were indented under it by mistake
                        for child in line.children:
                            self.lint.lost(child, self)
                        self.advise_inside(line.children)
                    present = self.present
                    try:
                        i, step = self.sentence(lines, i)
                    except EnglishError as error:
                        self.lint.refused(error, line, self)
                        self.present = present
                        after = self.past_sentence(lines, i)
                        self.advise_inside(line.children)
                        self.advise_inside(lines[i + 1:after])  # its Otherwise or If that fails parts
                        i = after
                        continue
                if step is None:
                    continue
                if leaving and not warned and self.linting(line):
                    self.lint.warn(
                        line, line.indent, len(line.text) - line.indent,
                        "This sentence is never reached: the one before it always leaves.",
                        "Remove it, or move it above the sentence that leaves.", "unreachable",
                    )
                    warned = True
                steps.append(step)
                places.append(place)
                leaving = leaving or step.leaves
            return self.group_judgements(steps, places)
        finally:
            self.scope = saved
            self.span = saved_span
            self.level -= 1

    def linting(self, line):
        """Is the linter collecting problems for this sentence of the program?"""
        return self.lint is not None and self.library is None and not line.library

    def sentence(self, lines, i):
        """Compile the sentence at lines[i], with its block, and any Otherwise or
        If that fails parts that go with it. Returns (index after it, step or None)."""
        line = lines[i]
        if self.linting(line):
            self.lint.capital(line)
        if line.question:
            self.line = line
            raise self.question(line)
        found = self.table_advice(Sentence(line))
        if found:
            self.line = line
            message, hint, col, width, teach, fix = found
            raise EnglishError(message, line, col, width, hint, teach=teach, fix=fix)
        if self.is_if_fails(line):
            self.line = line
            Sentence(line).fail('"If that fails" has to come straight after a "Try:" block.',
                                hint='Line it up with the "Try:" whose problems it deals with.', teach="try")
        if self.is_either_way(line):
            self.line = line
            Sentence(line).fail('"Either way" has to come straight after a "Try:" or its "If that fails:" block.',
                                hint='Line it up with the "Try:" block.', teach="try")
        if line.tokens[0].is_word("try"):
            i, step = self.try_chain(lines, i)
            return i, self.located(line, step)
        if line.tokens[0].is_word("if"):
            i, step = self.if_chain(lines, i)
            return i, self.located(line, step)
        if self.fact_table_ahead(Sentence(line)):
            self.line = line
            self.define_fact_table(Sentence(line))
            return i + 1, None
        if self.keyed_table_ahead(Sentence(line)):
            self.line = line
            self.define_keyed_table(Sentence(line))
            return i + 1, None
        outer, self.asking = self.asking, False
        try:
            step = self.statement(line)
            if self.asking:
                self.asks = True
            if step is not None and self.asking and getattr(step, "waits", None) is None:
                asking(step)
        finally:
            self.asking = outer or self.asking
        if step is None:
            return i + 1, None
        if getattr(step, "changes", False) and self.reactive and self.workout is None:
            # A reaction may follow this sentence and change any thing or top-level variable.
            self.forget_after_verb()
            step = self.watched(step, line)
        return i + 1, self.located(line, step)

    def question(self, line):
        """'Is Smaug ancient?': a program has no questions. Say how to test it, and how
        to say the answer, with the writer's own words where they are certain to read."""
        toks = line.tokens[:-1]
        first = toks[0]
        found = None
        if first.is_word("is", "are") and len(toks) >= 3:
            for k in range(2, len(toks)):
                np, rest = toks[1:k], toks[k:]
                trial = np + [Token("WORD", "is", np[-1].end)] + rest + [Token("END", "", rest[-1].end)]
                saved = (self.present, len(self.notes))
                try:
                    sub = Sentence(line, trial)
                    self.condition(sub)
                    if sub.at_end():
                        text = line.text
                        found = f"{text[np[0].col:np[-1].end]} is {text[rest[0].col:rest[-1].end]}"
                except EnglishError:
                    pass
                finally:
                    self.present = saved[0]
                    del self.notes[saved[1]:]
                if found:
                    break
        if found:
            hint = (f"To do something only when it is so, write: If {found}:\n"
                    f"To say whether it is so, write: Say whether {found}.")
        elif first.is_word("is", "are", "does", "do", "did", "has", "have", "was", "were"):
            hint = ("To do something only when it is so, write: If ... is ...:\n"
                    "To say whether it is so, write: Say whether ... is ...")
        else:
            hint = "To show a value, write: Say ...\nTo do something only when it is so, write: If ... is ...:"
        return EnglishError("EnglishScript has no questions: a sentence gives an instruction, and ends with a period.",
                            line, first.col, len(line.text) - first.col, hint, teach="question")

    @staticmethod
    def changing(step):
        """Mark a step as one that may change things, so reactions are looked for after it."""
        step.changes = True
        return step

    @staticmethod
    def watched(fn, line):
        """Carry out a step that may change things, then the reactions it sets off."""
        focus = getattr(fn, "focus", None)  # env -> the one thing the sentence changes, if only one

        def step(env):
            world = env.world
            world.changed = True  # this turn has changed something (World.settle)
            if not world.reactions:  # no "Whenever ... becomes" has been reached yet
                fn(env)
                return
            before = world.noting(focus(env) if focus is not None else None)
            fn(env)
            try:
                world.react(before)
            except EnglishError as error:
                # A problem in a reaction is a problem in the sentence that set it off.
                if line is not None and error.line is not None and error.line is not line and len(error.trace) < 5:
                    error.trace.append(line)
                raise
        step.sym = getattr(fn, "sym", None)
        waits = getattr(fn, "waits", None)
        if waits is not None:
            async def waiting(env):
                env.world.changed = True
                await waits(env)
            step.waits = waiting
        return step

    @staticmethod
    def is_version_header(line):
        toks = line.tokens
        return len(toks) == 3 and toks[0].is_word("englishscript") and toks[1].kind == "NUMBER" and line.terminator == "."

    def version_header(self, s):
        s.next()
        vtok = s.next()
        raw = vtok.text
        if s.line is not self.unit.version_line:
            s.fail('"EnglishScript <major>.<minor>." belongs on the very first line of the file.', s.toks[0],
                   hint="Move the version header to line 1.", teach="sentence_form")
        parts = raw.split(".")
        if (len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit()
                or (len(parts[0]) > 1 and parts[0].startswith("0"))
                or (len(parts[1]) > 1 and parts[1].startswith("0"))):
            s.fail(f'"{raw}" is not a major.minor version number: write "EnglishScript {SYNTAX_MAJOR}.{SYNTAX_MINOR}.".',
                   vtok, teach="sentence_form")
        major, minor = int(parts[0]), int(parts[1])
        ok = (major == SYNTAX_MAJOR and minor == SYNTAX_MINOR) if SYNTAX_MAJOR == 0 else (
            major == SYNTAX_MAJOR and minor <= SYNTAX_MINOR
        )
        if not ok:
            s.fail(
                f'This file asks for EnglishScript {raw}, but this compiler implements EnglishScript '
                f'{SYNTAX_MAJOR}.{SYNTAX_MINOR}.',
                vtok, hint=f'Update the header to "EnglishScript {SYNTAX_MAJOR}.{SYNTAX_MINOR}.".', teach="sentence_form",
            )
        self.end(s)
        self.note(f"EnglishScript {raw}")
        return None

    def prescan_unit_types(self, lines):
        for line in lines:
            toks = line.tokens
            if len(toks) < 4 or not toks[0].is_word("a", "an"):
                continue
            ntok = toks[1]
            if ntok.kind != "WORD" or ntok.low in KEYWORDS:
                continue
            word = ntok.low
            idx = 2
            plural = pluralize(word)
            if idx + 3 < len(toks) and toks[idx].is_punct("(") and toks[idx + 1].is_word("plural") \
                    and toks[idx + 2].kind == "WORD" and toks[idx + 3].is_punct(")"):
                plural = toks[idx + 2].low
                idx += 4
            if idx >= len(toks) - 1:
                continue
            is_record = (idx + 3 < len(toks) and toks[idx].is_word("is") and toks[idx + 1].is_word("a")
                         and toks[idx + 2].is_word("record") and toks[idx + 3].is_word("with"))
            is_choice = (idx + 2 < len(toks) and toks[idx].is_word("is") and toks[idx + 1].is_word("one")
                         and toks[idx + 2].is_word("of"))
            is_kind = (toks[idx].is_word("has")
                       or (idx + 3 < len(toks) and toks[idx].is_word("is") and toks[idx + 1].is_word("a", "an")
                           and toks[idx + 2].is_word("kind") and toks[idx + 3].is_word("of")))
            if not (is_record or is_choice or is_kind):
                continue
            if self.nouns.clash(word, self.unit) is not None or word in self.choice_names:
                continue
            if plural != word and self.nouns.clash(plural, self.unit) is not None:
                continue
            if is_choice:
                key = word if self.unit.shares_name(word) else f"{word} of {self.unit.title}"
                while key in self.choice_sets or key in self.kinds:
                    key += "'"
                stub = ChoiceSet(key, word, [], self.unit, line, [], plural=plural, _prescanned=True)
                self.choice_sets[key] = stub
                self.choice_names[word] = stub
            else:
                key = word
                if not self.unit.shares_name(word) or self.unit.aliased or key in self.kinds:
                    key = f"{word} of {self.unit.title}"
                    while key in self.kinds or key in self.choice_sets:
                        key += "'"
                stub = Kind(key, plural, line, word=word, is_record=is_record, _prescanned=True)
                stub.unit = self.unit
                stub.adjectives = View(lambda w, adj: self.can_see(adj.unit, w))
                stub.props = View(lambda w, prop: self.can_see(prop.unit, w))
                self.kinds[key] = stub
                self.nouns[word] = (key, False)
                if plural != word:
                    self.nouns[plural] = (key, True)

    def prescan_unit_callables(self, lines):
        for line in lines:
            toks = line.tokens
            if len(toks) < 3 or not toks[0].is_word("to") or line.terminator != ":" or self.done_by_library(line):
                continue
            saved_line = self.line
            saved_notes = len(self.notes)
            saved_defined = len(self.defined)
            saved_declared = len(self.declared)
            saved_lint = self.lint
            self.line = line
            self.lint = None
            try:
                s = Sentence(line)
                s.next()
                if s.at_words("work", "out", "the"):
                    for _ in range(3):
                        s.next()
                    ntoks = []
                    while s.peek().kind == "WORD" and s.peek().low not in ROLE_WORDS:
                        ntoks.append(s.next())
                    if not ntoks:
                        continue
                    self.check_new_name(s, ntoks, "a name")
                    name = " ".join(t.low for t in ntoks)
                    if self.workouts.clash(name, self.unit) is not None or name in self.member_names:
                        continue
                    if not s.eat_punct("("):
                        continue
                    type_ = self.bracket_type(s)
                    params = []
                    while not s.at_end():
                        ptok = s.next()
                        if ptok.kind != "WORD" or ptok.low not in ROLE_WORDS:
                            raise EnglishError("", line)
                        if any(p.prep == ptok.low for p in params):
                            raise EnglishError("", line)
                        params.append(self.param(s, ptok.low, ROLE_WORDS))
                    w = Workout(name, type_, params, line, unit=self.unit, _prescanned=True)
                    w.effects = Effects(Scope(self.globals))
                    self.workouts[name] = w
                else:
                    vtoks = self.verb_words(s)
                    verb = " ".join(t.low for t in vtoks)
                    params = []
                    if s.at_word("a", "an"):
                        params.append(self.param(s, None))
                    return_type = None
                    while not s.at_end():
                        if s.peek().is_punct(",") and s.peek(1).is_word("giving"):
                            s.next()
                            s.next()
                            s.expect_punct("(")
                            return_type = self.bracket_type(s)
                            self.end(s)
                            break
                        ptok = s.next()
                        if ptok.kind != "WORD" or ptok.low not in PREPOSITIONS:
                            raise EnglishError("", line)
                        if any(p.prep == ptok.low for p in params):
                            raise EnglishError("", line)
                        params.append(self.param(s, ptok.low))
                    proc = Proc(verb, params, line, unit=self.unit, return_type=return_type, _prescanned=True)
                    proc.effects = Effects(Scope(self.globals))
                    earlier = self.procs.clash(verb, self.unit)
                    if earlier is None:
                        self.procs[verb] = proc
                    elif earlier.unit is self.unit:
                        if not any(sh.prepositions() == proc.prepositions() for sh in earlier.shapes):
                            earlier.shapes.append(proc)
                            proc.shapes = earlier.shapes
            except EnglishError:
                pass
            finally:
                self.line = saved_line
                self.lint = saved_lint
                del self.notes[saved_notes:]
                del self.defined[saved_defined:]
                del self.declared[saved_declared:]

    def _is_unit_header(self, line):
        toks = line.tokens
        if not toks:
            return False
        if self.is_version_header(line):
            return True
        if toks[0].is_word("this") and len(toks) >= 2 and toks[1].is_word("chapter"):
            return True
        if toks[0].is_word("use"):
            return True
        return False

    def _compile_unit_lines(self, lines):
        split = 0
        while split < len(lines) and self._is_unit_header(lines[split]):
            split += 1
        prefix, rest = lines[:split], lines[split:]
        steps = self.block(prefix, self.globals) if prefix else []
        self.prescan_unit_types(rest)
        self.prescan_unit_callables(rest)
        if rest:
            steps.extend(self.block(rest, self.globals))
        return steps

    def program(self, lines):
        """Compile a whole program's top-level lines (read with unit=self.main)."""
        main = self.main
        main.version_line = lines[0] if (lines and self.is_version_header(lines[0])) else None
        main.first = lines[1] if (main.version_line is not None and len(lines) > 1) else (lines[0] if lines else None)
        if main.path is not None:  # so that a chapter using the program itself is a circle
            key = os.path.normcase(str(main.path))
            self.chapters[key] = main
        self.reading = [main]
        self.reactive = self.expects_reactions(lines, main.folder, set())
        steps = self._compile_unit_lines(lines)
        self._propagate_call_effects()
        self.check_shares(main)
        return steps

    def expects_reactions(self, lines, folder, seen):
        for line in lines:
            first = line.tokens[0] if line.tokens else None
            if first is None:
                continue
            if first.is_word("whenever"):
                return True
            if first.is_word("keep") and any(t.is_word("as", "when", "for") for t in line.tokens):
                return True
            if first.is_word("inside") and line.children:
                if self.expects_reactions(line.children, folder, seen):
                    return True
                continue
            if not first.is_word("use"):
                continue
            toks = line.tokens[2:]
            parts = import_parts(toks)
            if parts is None or parts[4] is not None:
                continue
            kind, groups, book, _, _ = parts
            for group in groups:
                if kind in ("chapter", "chapters") and folder is not None:
                    words = ([t.low for t in group], [t.low for t in book])
                    if not all(w.isalpha() for w in words[0] + words[1]):
                        continue
                    place = self.book_place(folder, words[1])
                    path = self.chapter_file(place[0] if isinstance(place, tuple) else place, *words)
                    key = os.path.normcase(os.path.abspath(path))
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        inner = read_source(self.chapter_text(path), problems=[])
                    except (OSError, ValueError):
                        continue
                    if self.expects_reactions(inner, path.parent, seen):
                        return True
                    continue
                use = group + [toks[parts[3]]]
                if len(group) == 1 and kind in ("library", "libraries") and use[0].kind == "WORD":
                    name = use[0].low
                    if name not in self.library_names():
                        continue
                    try:
                        source = getattr(importlib.import_module(f"{libraries.__name__}.{name}"), "SOURCE", "")
                    except Exception:
                        continue
                    if isinstance(source, str) and WHENEVER_LINE.search(source):
                        return True
        return False

    def past_sentence(self, lines, i):
        """The index after the sentence at lines[i] and the parts that go with it."""
        first = lines[i].tokens[0]
        i += 1
        if first.is_word("if") and not self.is_if_fails(lines[i - 1]):
            while i < len(lines) and lines[i].tokens[0].is_word("otherwise"):
                i += 1
        elif first.is_word("try"):
            while i < len(lines) and self.is_if_fails(lines[i]):
                i += 1
            if i < len(lines) and self.is_either_way(lines[i]):
                i += 1
        return i

    @staticmethod
    def answers(steps):
        """Does carrying out these steps always reach "The answer is"?"""
        return any(getattr(step, "answers", False) for step in steps)

    @staticmethod
    def located(line, fn):
        def step(env):
            if env.world.trace is not None:
                env.world.traced(line)
            try:
                fn(env)
            except EnglishError as error:
                if error.line is None:
                    error.line = line
                raise
        step.answers = getattr(fn, "answers", False)
        step.leaves = getattr(fn, "leaves", False)
        step.line = line
        step.judging = getattr(fn, "judging", None)
        step.sym = getattr(fn, "sym", None)
        waits = getattr(fn, "waits", None)
        if waits is not None:
            async def waiting(env):
                if env.world.trace is not None:
                    env.world.traced(line)
                try:
                    await waits(env)
                except EnglishError as error:
                    if error.line is None:
                        error.line = line
                    raise
            step.waits = waiting
        return step

    @staticmethod
    def group_judgements(steps, places):
        """Put consecutive "Judge" sentences about the same state, written the same way, into
        groups, so that a `judges` listener can be asked them at once (section 7.8). A
        sentence that reads a name an earlier one of the group sets starts a new group.
        `places` is the index of each step's line among the block's lines."""
        out, k = [], 0
        while k < len(steps):
            run = [steps[k]]
            if getattr(steps[k], "judging", None) is not None:
                state, sets = steps[k].judging["state"], set(steps[k].judging["sets"])
                while k + len(run) < len(steps):
                    nxt = steps[k + len(run)]
                    info = getattr(nxt, "judging", None)
                    if (info is None or info["state"] != state or places[k + len(run)] != places[k] + len(run)
                            or not sets.isdisjoint(info["reads"])):
                        break
                    run.append(nxt)
                    sets.update(info["sets"])
            out.append(run[0] if len(run) == 1 else judgement_group(run))
            k += len(run)
        return out

    @staticmethod
    def leaves(steps):
        """Do these steps always leave their block (Stop, Skip, The answer is, End)?"""
        return any(getattr(step, "leaves", False) for step in steps)

    @staticmethod
    def run_block(steps, env):
        inner = Env(env)
        for step in steps:
            step(inner)

    def needs_block(self, s, yes):
        opens = s.line.terminator == ":"
        line, end = s.line, len(s.line.text) - 1
        if yes and not opens:
            # Certain only when sentences are indented under it already.
            fix = swap(line, end, end + 1, ":") if line.children and line.text.endswith(".") else None
            raise EnglishError(
                "This sentence opens a block, so it ends with a colon, not a period.", line, end, 1,
                hint="Indent the sentences that belong to it under it." if not line.children else None,
                teach="colon", fix=fix,
            )
        if opens and not yes:
            fix = swap(line, end, end + 1, ".") if not line.children else None
            raise EnglishError(
                "This sentence does not open a block, so it ends with a period, not a colon.", line, end, 1,
                teach="no_colon", fix=fix,
            )

    def if_chain(self, lines, i):
        """An If, its Otherwise ifs and its Otherwise.

        A branch's block may rely on what its condition checked, and on what
        the earlier conditions ruled out. Anything a branch changes stops
        being relied on after the chain.
        """
        before = self.present
        lost = set()
        ruled_out = NONE  # known because every earlier condition was false
        branches, sym_branches, otherwise, all_answer, all_leave = [], [], None, True, True
        start_i = i

        def body(line, known):
            self.present = self.merge_present(self.merge_present(before, ruled_out), known)
            steps = self.block(line.children)
            lost.update(before - self.present)
            return steps

        skip = 1
        while True:
            line = lines[i]
            self.line = line
            s = Sentence(line)
            s.i = skip
            found = self.then_advice(s, skip)
            if found:
                message, hint, col, width, teach, fix = found
                raise EnglishError(message, line, col, width, hint, teach=teach, fix=fix)
            self.needs_block(s, True)
            self.present = before | ruled_out
            cond = self.condition(s)
            self.end(s)
            steps = body(line, cond.nt)
            branches.append((cond.fn, steps))
            sym_branches.append((cond.sym, steps))
            all_answer = all_answer and self.answers(steps)
            all_leave = all_leave and self.leaves(steps)
            ruled_out = ruled_out | cond.nf
            i += 1
            if i >= len(lines) or not lines[i].tokens[0].is_word("otherwise"):
                break
            line = lines[i]
            self.line = line
            if self.linting(line):
                self.lint.capital(line)
            if line.tokens[1].is_word("if"):
                skip = 2
                continue
            s = Sentence(line)
            s.i = 1
            self.needs_block(s, True)
            self.end(s)
            otherwise = body(line, NONE)
            all_answer = all_answer and self.answers(otherwise)
            all_leave = all_leave and self.leaves(otherwise)
            i += 1
            if i < len(lines) and lines[i].tokens[0].is_word("otherwise"):
                self.line = lines[i]
                Sentence(lines[i]).fail('Nothing can follow a plain "Otherwise:": it is the last part of an "If".',
                                        hint='Put any "Otherwise if ...:" parts before the plain "Otherwise:".',
                                        teach="otherwise")
            break
        if otherwise is None and all_leave:
            # A guard: every branch leaves, so getting past the chain means no
            # branch ran, and every condition is known to have been false.
            self.present = before | ruled_out
        else:
            self.present = before - lost
        run = self.run_block

        def step(env):
            for cond_fn, steps in branches:
                if cond_fn(env):
                    run(steps, env)
                    return
            if otherwise is not None:
                run(otherwise, env)

        if any(may_wait(steps) for _, steps in branches) or (otherwise is not None and may_wait(otherwise)):
            async def waiting(env):
                for cond_fn, steps in branches:
                    if await awaited(cond_fn, env):
                        await carry_out(steps, Env(env))
                        return
                if otherwise is not None:
                    await carry_out(otherwise, Env(env))
            step.waits = waiting
        step.answers = all_answer and otherwise is not None
        step.leaves = all_leave and otherwise is not None
        step.sym = SIf(
            tuple((c_sym, tuple(getattr(st, "sym", None) for st in st_list)) for c_sym, st_list in sym_branches),
            tuple(getattr(st, "sym", None) for st in (otherwise or ())),
            lines[start_i],
        )
        return i, step

    def loop_body(self, lines, noun=None, binding=None, head=None, together=False, extra_binding=None):
        """Compile the block of a loop. Returns (loop id, steps), or (loop id, steps,
        condition) when `head` compiles a condition checked before each round
        ("While"): what it shows holds inside the block.

        A loop's block runs again after its own last sentence, so it may not rely
        on anything that it changes further down. The block is compiled to see
        what it changes, and again without relying on those, until what is known
        at its start still holds at its end. Until then, a check that looks
        needless only because of what was known before the loop is let through
        ("lenient"); the block is then compiled once more, strictly.
        """
        loop = {"id": self.uid(), "noun": noun, "together": together}
        before = self.present
        mark = len(self.notes)
        self.loops.append(loop)
        outer, outer_used, used_any = self.lenient, self.lenient_used, False
        final, cond = False, None
        try:
            for attempt in range(8):
                start = self.present
                found = len(self.lint.problems) if self.lint is not None else 0
                final = final or attempt == 7
                self.lenient, self.lenient_used = (outer if final else True), False
                # What is known at each "Skip" and "Stop repeating" aimed at this
                # loop: a round can also end there, part way through the block.
                loop["skips"], loop["stops"] = [], []
                if head is not None:
                    cond = head()
                    self.present = self.present | cond.nt
                scope = Scope(self.scope)
                if binding is not None:
                    scope.names[binding.name] = binding
                if extra_binding is not None:
                    scope.names[extra_binding.name] = extra_binding
                inv_clauses = []
                body_idx = 0
                while body_idx < len(lines) and lines[body_idx].tokens and lines[body_idx].tokens[0].is_word("each"):
                    first_s = Sentence(lines[body_idx])
                    if not first_s.at_words("each", "time", "round"):
                        break
                    saved_scope = self.scope
                    self.scope = self.scope if binding is not None else scope
                    self.line = lines[body_idx]
                    try:
                        for _ in range(3):
                            first_s.next()
                        first_s.eat_punct(",")
                        self.needs_block(first_s, False)
                        inv_cond = self.condition(first_s)
                        self.end(first_s)
                        c_sym = inv_cond.sym if inv_cond.sym is not None else SUnknown(
                            "truth", "this condition is not followed by the prover yet"
                        )
                        inv_clauses.append((c_sym, lines[body_idx]))
                        self.has_promises = True
                    finally:
                        self.scope = saved_scope
                    body_idx += 1
                if body_idx < len(lines) and lines[body_idx].tokens:
                    near_s = Sentence(lines[body_idx])
                    if (near_s.at_words("each", "round") or near_s.at_words("each", "time", "around")
                            or near_s.at_words("every", "round") or near_s.at_words("every", "time", "round")):
                        self.line = lines[body_idx]
                        end_idx = 2 if (near_s.at_words("each", "time", "around") or near_s.at_words("every", "time", "round")) else 1
                        near_s.fail('Write "Each time round, ..." for a loop promise.', near_s.toks[0],
                                    teach="promise_form",
                                    fix=swap(lines[body_idx], near_s.toks[0].col, near_s.toks[end_idx].end, "Each time round"))
                inv_sym = (None if not inv_clauses else
                           inv_clauses[0][0] if len(inv_clauses) == 1 else
                           SBool("and", tuple(s for s, _ in inv_clauses)))
                inv_line = inv_clauses[0][1] if inv_clauses else None
                body_lines = lines[body_idx:]
                steps = self.block(body_lines, scope)
                self.last_loop_inv = (inv_sym, inv_line, tuple(inv_clauses))
                used = self.lenient_used
                used_any = used_any or used
                end = self.present
                for known in loop["skips"]:
                    end = end & known
                if start <= end:
                    if final or not used:
                        break
                    final = True
                    self.present = start
                else:
                    self.present = start & end
                del self.notes[mark:]
                if self.lint is not None:
                    del self.lint.problems[found:]
        finally:
            self.loops.pop()
            self.lenient, self.lenient_used = outer, outer_used or used_any
        for known in loop["stops"]:
            end = end & known
        self.present = before & end
        if head is not None:
            return loop["id"], steps, cond
        return loop["id"], steps

    @staticmethod
    def is_if_fails(line):
        toks = line.tokens
        return len(toks) >= 3 and toks[0].is_word("if") and toks[1].is_word("that") and toks[2].is_word("fails")

    @staticmethod
    def is_either_way(line):
        toks = line.tokens
        return len(toks) >= 2 and toks[0].is_word("either") and toks[1].is_word("way")

    def try_chain(self, lines, i):
        """Try: ... If that fails: ...

        A failed Try puts the world back as it was, so the "If that fails"
        block starts from what was known before the Try. Afterwards, nothing
        that either block may have changed is relied on.
        """
        line = lines[i]
        self.line = line
        s = Sentence(line)
        s.next()  # try
        seconds = cond = None
        if s.at_word("within"):
            s.next()
            self.strand_form(s, "Try within")
            seconds = self.time_value(s, "Try within")
        if s.at_word("while"):
            s.next()
            self.strand_form(s, "Try while")
            start = s.peek().col
            cond = self.condition(s).fn
            said = line.text[start:s.prev_end(start)]
        self.needs_block(s, True)
        self.end(s)
        if i + 1 >= len(lines) or not (self.is_if_fails(lines[i + 1]) or self.is_either_way(lines[i + 1])):
            s.fail(
                'A "Try:" block needs an "If that fails:" or "Either way:" block straight after it.', s.toks[0],
                hint="Say what to do when it goes wrong (or afterwards), at the same indent as the Try.", teach="try",
            )
        before = self.present
        self.trying += 1
        try:
            tried = self.block(line.children)
        finally:
            self.trying -= 1
        known = self.present
        clauses, caught, k = [], {}, i + 1
        while k < len(lines) and self.is_if_fails(lines[k]):
            fails_line = lines[k]
            self.line = fails_line
            if self.linting(fails_line):
                self.lint.capital(fails_line)
            s = Sentence(fails_line)
            s.i = 3
            if clauses and clauses[-1][0] is None:
                s.fail('A plain "If that fails:" is the last part of a "Try:": only "Either way:" may follow it.',
                       s.toks[0], hint='Put each "If that fails because of ...:" before the plain "If that fails:".',
                       teach="try")
            tests = self.caught_kinds(s, caught) if s.at_words("because", "of") else None
            self.needs_block(s, True)
            self.end(s)
            self.present = before
            scope = Scope(self.scope)
            scope.names[PROBLEM] = Binding(PROBLEM, "text")
            scope.names[PROBLEM_ERROR] = Binding(PROBLEM_ERROR, "text")
            clauses.append((tests, self.block(fails_line.children, scope)))
            known = known & self.present
            k += 1
        self.present = before & known
        either = None
        if k < len(lines) and self.is_either_way(lines[k]):
            either_line = lines[k]
            self.line = either_line
            if self.linting(either_line):
                self.lint.capital(either_line)
            s = Sentence(either_line)
            s.i = 2
            self.needs_block(s, True)
            self.end(s)
            either = self.block(either_line.children)
        run = self.run_block

        def attempt(env):
            restore = env.world.snapshot(env)
            try:
                run(tried, env)
            except EnglishError as error:
                if not error.recoverable:
                    raise
                restore()
                for tests, fallback in clauses:
                    if tests is None or any(test(error) for test in tests):
                        inner = Env(env)
                        inner.vars[PROBLEM] = error.message
                        inner.vars[PROBLEM_ERROR] = error
                        for inner_step in fallback:
                            inner_step(inner)
                        return
                raise

        waiting = may_wait(tried) or any(may_wait(fallback) for _, fallback in clauses) or \
            (either is not None and may_wait(either)) or seconds is not None or cond is not None

        async def attempt_waiting(env):
            world = env.world
            strands = world.strands
            strand = strands.current
            limit = None
            if seconds is not None or cond is not None:
                length = await awaited(seconds, env) if seconds is not None else None
                limit = Limit(None if length is None else strands.now() + length,
                              None if cond is None else (lambda: cond(env)), length, said if cond else None)
            holding = strands.shared and may_wait(tried)
            if holding:
                hold, mark = strands.hold_begin()
            else:
                restore = world.snapshot(env)
            if limit is not None:
                strand.limits.append(limit)
            try:
                if limit is not None and limit.test is not None and not limit.test():
                    raise limit.problem(True)
                await carry_out(tried, Env(env))
            except EnglishError as error:
                if holding:
                    strands.hold_end(hold, mark, False)
                if not error.recoverable:
                    raise
                if not holding:
                    restore()
                owner = getattr(error, "owner", None)
                if owner is not None and owner is not limit:
                    raise
                for tests, fallback in clauses:
                    if tests is None or any(test(error) for test in tests):
                        inner = Env(env)
                        inner.vars[PROBLEM] = error.message
                        inner.vars[PROBLEM_ERROR] = error
                        await carry_out(fallback, inner)
                        return
                raise
            except _Signal:
                if holding:
                    strands.hold_end(hold, mark, True)
                raise
            except GeneratorExit:
                strand.hold = None
                raise
            except BaseException:
                if holding:
                    strands.hold_end(hold, mark, False)
                raise
            finally:
                if limit is not None and limit in strand.limits:
                    strand.limits.remove(limit)
            if holding:
                try:
                    strands.hold_end(hold, mark, True)
                except EnglishError as error:
                    for tests, fallback in clauses:
                        if tests is None or any(test(error) for test in tests):
                            inner = Env(env)
                            inner.vars[PROBLEM] = error.message
                            inner.vars[PROBLEM_ERROR] = error
                            await carry_out(fallback, inner)
                            return
                    raise

        async def either_waiting(env):
            try:
                await attempt_waiting(env)
            except _EndProgram:
                raise
            except EnglishError as error:
                if not error.recoverable:
                    raise
                await carry_out(either, Env(env))
                raise
            except _Signal:
                await carry_out(either, Env(env))
                raise
            await carry_out(either, Env(env))

        if either is None:
            step = attempt
        else:
            def step(env):
                """"Either way:" is carried out however the Try and "If that fails" end,
                unless the program is ending (End the program, or a fault)."""
                try:
                    attempt(env)
                except _EndProgram:
                    raise
                except EnglishError as error:
                    if not error.recoverable:
                        raise
                    run(either, env)
                    raise
                except _Signal:
                    run(either, env)
                    raise
                run(either, env)
        if waiting:
            step.waits = attempt_waiting if either is None else either_waiting
        leaves = self.leaves(tried) and all(self.leaves(fallback) for _, fallback in clauses)
        answers = self.answers(tried) and all(self.answers(fallback) for _, fallback in clauses)
        if either is not None:
            leaves = leaves or self.leaves(either)
            answers = answers or self.answers(either)
        step.answers, step.leaves = answers, leaves
        step.sym = STry(
            tuple(getattr(st, "sym", None) for st in tried),
            tuple((tests, tuple(getattr(st, "sym", None) for st in fb)) for tests, fb in clauses),
            tuple(getattr(st, "sym", None) for st in (either or ())),
            line,
        )
        return k + (0 if either is None else 1), step

    def caught_kinds(self, s, caught):
        """'because of <kind> [or <kind>]...': the tests of the kinds a clause catches. `caught` is
        what the clauses above it catch, so that a kind they already catch is refused."""
        s.next()
        s.next()
        tests = []
        while True:
            start = s.peek()
            key, said, test = self.problem_named(s)
            first = caught.get(key) or (caught.get(("language", "failure")) if key[0] == "own" else None)
            if first is not None:
                where_ = "this clause" if first[0] is s.line else f"the clause on line {first[0].number}"
                reason = f'"{said}" is named twice' if first[1] == said else f'"{said}" is a kind of failure'
                s.fail_span(f"{reason}: {where_} catches it first.", (start.col, s.prev_end(start.col)),
                            hint="Take it out, or move it above the clause that catches it.", teach="try")
            caught[key] = (s.line, said)
            tests.append(test)
            if not s.eat_word("or"):
                return tests

    # ---------------------------------------------------------- statements

    def statement(self, line):
        self.line = line
        s = Sentence(line)
        first = s.peek()
        if first.kind != "WORD":
            s.fail(f'A sentence starts with a word, not with "{first.text}".', hint="Most sentences start with "
                   'their verb, such as "Say" or "Set".', teach="verb_first")
        word = first.low
        top = self.scope is self.globals

        if s.line.terminator == ":" and s.at_words("depending", "on"):
            return self.depending_on(s)

        if s.line.terminator == ":" and s.at_words("choose", "the", "answer", "by"):
            return self.choose_answer(s)

        many_lines = self.these_lines_end(s)
        answer = word == "the" and s.peek(1).is_word("answer")
        if many_lines and not (answer or word in ("let", "set")):
            s.fail('"these lines:" is the whole value of "Let", "Set", "The answer is" or "use".', s.toks[-3],
                   hint='Make the text with "Let" first, and use its name here: Let the question be these lines:',
                   teach="these_lines")

        if answer:
            self.needs_block(s, many_lines)
            return self.answer(s)

        if self.is_version_header(line):
            if not top:
                s.fail('"EnglishScript <major>.<minor>." belongs at the top of the file, not inside a block.',
                       first, teach="top_level")
            self.needs_block(s, False)
            return self.version_header(s)

        definition = None
        web_block_def = False
        if self.kind_of_problem_ahead(s):
            definition = self.define_problem_kind
        elif word in ("a", "an"):
            nxt = s.peek(2)
            after_pl = 6 if (nxt.is_punct("(") and s.peek(3).is_word("plural") and s.peek(5).is_punct(")")) else 2
            anxt = s.peek(after_pl)
            if web_syntax.uses_page(self) and nxt.is_word("called") and s.peek(1).is_word("palette"):
                definition = lambda stream: web_syntax.define_palette(self, stream)
                web_block_def = True
            elif web_syntax.uses_page(self) and nxt.is_word("called") and s.peek(1).is_word("font"):
                definition = lambda stream: web_syntax.define_font(self, stream)
            elif web_syntax.uses_page(self) and nxt.is_word("called") and s.peek(1).is_word("look"):
                definition = lambda stream: web_syntax.define_look(self, stream)
                web_block_def = True
            elif self.looks_like_ahead(s):
                definition = self.define_pattern
            elif anxt.is_word("is") and s.peek(after_pl + 1).is_word("a") and s.peek(after_pl + 2).is_word("record") \
                    and s.peek(after_pl + 3).is_word("with"):
                definition = self.define_record
                if s.line.terminator == ":":
                    web_block_def = True
            elif anxt.is_word("is") and s.peek(after_pl + 1).is_word("one") and s.peek(after_pl + 2).is_word("of"):
                definition = self.define_choices
                if s.line.terminator == ":":
                    web_block_def = True
            elif nxt.is_word("has") or (nxt.is_punct("(") and s.peek(3).is_word("plural")) \
                    or (nxt.is_word("is") and s.peek(3).is_word("a", "an") and s.peek(4).is_word("kind") and s.peek(5).is_word("of")):
                definition = self.define_kind
            elif nxt.is_word("is"):
                definition = self.define_adjective
            elif nxt.is_word("can"):
                definition = self.define_stored_adjective
            elif nxt.kind == "POS":
                definition = self.define_rule
            elif nxt.is_word("also") and s.peek(3).is_word("has"):
                definition = self.define_more_properties
            elif nxt.is_word("starts") and s.peek(3).is_word("with"):
                definition = self.define_starts
            else:
                kind = s.peek(1).text
                if nxt.is_word("are"):
                    s.fail(f'After one {kind}, write "is", not "are".', nxt, teach="is_are",
                           fix=s.replace(nxt, "is"))
                self.misspelt(s, nxt, ["has", "is", "can"], "definition_form")
                s.fail(
                    f'After "{s.line.text[first.col:s.peek(1).end]}" comes "has", "is", "can be" or "\'s": '
                    "a sentence that starts with a kind is a definition.", nxt,
                    hint='For example: "A dragon has an age (number)."  or  "A dragon is ancient when ...".',
                    teach="definition_form",
                )
        elif word == "the" and self.defines_property(s):
            definition = self.define_property
        elif word == "to":
            definition = self.define_procedure
        elif word == "there" and not s.peek(3).is_word("new"):
            definition = self.create_thing
        elif word == "use" and not web_syntax.use_web_setting_ahead(self, s):
            definition = self.use_library
        elif word == "whenever":
            definition = self.define_reaction
        elif word == "keep" and self.keep_list_ahead(s):
            definition = self.define_keep_list
            web_block_def = True
        elif word == "keep" and self.keep_ahead(s):
            definition = self.define_keep
        elif word == "this" and s.peek(1).is_word("chapter"):
            definition = self.shares_sentence
        elif word == "for" and s.peek(1).is_word("a", "an") and s.peek(3).is_punct(","):
            definition = self.define_meaning
        if definition:
            in_comp = bool(self.comp_stack) and definition in (self.create_thing, self.define_keep, self.define_reaction)
            in_list_keep = definition == self.define_keep_list
            if not top and not (definition == self.create_thing and self.inside_top) and not in_comp and not in_list_keep:
                s.fail("This definition belongs at the top level, not inside a block.",
                       hint="Move it out of the block, and start it at the left edge.", teach="top_level")
            if word == "to" and self.done_by_library(line):
                return self.define_outside(s)
            self.needs_block(s, web_block_def or (word in ("to", "whenever") and not self.one_question(line)))
            return definition(s)

        if word == "in" and s.peek(1).kind == "WORD" and s.peek(1).low in self.unit.aliases and s.peek(2).is_punct(","):
            alias_unit = self.unit.aliases[s.peek(1).low]
            s.next()
            s.next()
            s.next()
            saved_qual = self.qual_unit
            self.qual_unit = alias_unit
            try:
                verbs = self.verbs_ahead(s)
                readings = [(shape, count) for key, count in verbs for shape in self.procs[key].shapes]
            finally:
                self.qual_unit = saved_qual
            if not verbs:
                s.fail(f'"{alias_unit.title}" does not share a verb starting with "{s.peek().text}".', s.peek(), teach="shared")
            self.needs_block(s, False)
            return self.call(s, verbs, readings=readings)

        if word == "use" and web_syntax.use_web_setting_ahead(self, s):
            self.needs_block(s, False)
            return web_syntax.compile_use_web_setting(self, s)
        if web_syntax.uses_page(self) and not self.verbs_ahead(s):
            if word == "dress":
                self.needs_block(s, False)
                return web_syntax.compile_dress(self, s)
            if word == "layer":
                self.needs_block(s, False)
                return web_syntax.compile_layer(self, s)
            if word == "strip":
                self.needs_block(s, False)
                return web_syntax.compile_strip(self, s)
            if word == "clear" and s.at_words("clear", "the", "look", "of"):
                self.needs_block(s, False)
                return web_syntax.compile_clear_look(self, s)
            if word == "style" and s.line.terminator == ":":
                self.needs_block(s, True)
                return web_syntax.compile_style_block(self, s)
            if word == "arrange":
                self.needs_block(s, False)
                return web_syntax.compile_arrange(self, s)
            if word == "focus":
                self.needs_block(s, False)
                return web_syntax.compile_focus(self, s)
            if word == "scroll" and s.at_words("scroll", "to"):
                self.needs_block(s, False)
                return web_syntax.compile_scroll_to(self, s)
            if word == "copy" and any(t.is_word("clipboard") for t in s.toks):
                self.needs_block(s, False)
                return web_syntax.compile_copy_clipboard(self, s)
            if word == "open":
                self.needs_block(s, False)
                return web_syntax.compile_open_dialog(self, s)
            if word == "close":
                self.needs_block(s, False)
                return web_syntax.compile_close_dialog(self, s)

        if word == "otherwise":
            s.fail('"Otherwise" has to come straight after an "If" block.',
                   hint='Line it up with its "If", straight after the sentences of that If.', teach="otherwise")
        if word == "for" and s.peek(1).is_word("example"):
            self.needs_block(s, False)
            return self.example(s)
        if word == "inside" and s.line.terminator == ":" and not self.verbs_ahead(s):
            self.needs_block(s, True)
            return self.inside_block(s, top)
        if not self.verbs_ahead(s):
            form = self.strand_sentence(s, word)
            if form is not None:
                self.needs_block(s, form != self.wait)
                return form(s)
        blocks = {"for": self.for_each, "repeat": self.repeat, "while": self.while_loop}
        simple = {
            "let": self.let, "set": self.assign, "add": self.assign, "subtract": self.assign,
            "multiply": self.assign, "divide": self.assign, "say": self.say,
            "stop": self.stop, "skip": self.skip, "end": self.end_program,
            "there": self.create_new, "now": self.now, "remove": self.remove, "ask": self.ask,
            "write": self.write, "fail": self.fail_because,
        }
        if word in blocks:
            self.needs_block(s, True)
            return blocks[word](s)
        if word == "judge" and self.judge_ahead(s):
            self.needs_block(s, False)
            return self.judge(s)
        if word == "set" and self.except_assignment_ahead(s):
            self.needs_block(s, True)
            return self.except_assignment(s)
        if word in simple:
            self.needs_block(s, many_lines)
            return simple[word](s)
        if word == "in" and s.at_words("in", "every", "case"):
            self.needs_block(s, False)
            return self.in_every_case(s)
        if word == "in" and s.at_words("in", "all", "cases"):
            s.fail('Write "In every case, ..." here.', first, teach="promise_form",
                   fix=swap(s.line, first.col, s.toks[2].end, "In every case"))
        if word == "each" and s.at_words("each", "time", "round"):
            s.fail('"Each time round" must be the first sentence inside a While, Repeat or For each loop.',
                   first, teach="promise_form")
        if (word == "every" and (s.at_words("every", "time", "round") or s.at_words("every", "round"))) or (
                word == "each" and (s.at_words("each", "round") or s.at_words("each", "time", "around"))):
            s.fail('Write "Each time round, ..." as the first sentence inside a loop.',
                   first, teach="promise_form")
        if word == "this" and (s.at_words("this", "verb", "only", "works") or s.at_words("this", "value", "only", "works")):
            kind_word = s.toks[1].low
            s.fail(f'Write "This {kind_word} works only when ..." at the start of the block.',
                   s.toks[2], teach="promise_form")
        if word == "this" and s.at_words("this", "verb", "only", "changes"):
            s.fail('Write "This verb changes only ..." (or "This verb changes nothing.") at the start of the verb.',
                   s.toks[2], teach="promise_form")
        if (word == "this" and (s.at_words("this", "verb", "works") or s.at_words("this", "verb", "changes")
                                or s.at_words("this", "value", "works") or s.at_words("this", "value", "changes"))) or (word == "by" and s.at_words("by", "the", "end")):
            if self.verb is None and self.workout is None:
                s.fail("This promise belongs inside a verb or worked-out value, at the very start of its block.",
                       first, teach="promise_form")
            s.fail("A verb or worked-out value's promises belong at the very start of its block, in order: "
                   '"works only when", "changes only" (or "changes nothing"), then "By the end".',
                   first, teach="promise_form")
        if word == "send" and self.uses_web():
            if any(t.is_word("to") for t in s.toks[1:-1]) or "send" not in self.procs:
                self.needs_block(s, False)
                return self.send_web(s)
        verbs = self.verbs_ahead(s)
        if verbs:
            self.needs_block(s, False)
            return self.call(s, verbs)
        unseen = self.match_words(s, self.procs.all)
        if unseen is not None:  # a verb of another file, which this one may not use
            proc = self.procs.elsewhere(unseen[0])
            message, hint = self.unseen(unseen[0], proc.unit, unseen[0])
            s.fail(message, first, hint=hint, teach="shared")
        advice = self.start_advice(s, first)
        if advice:
            message, hint, teach, fix = advice
            s.fail(message, first, hint=hint, teach=teach, fix=fix)
        if word == "the":
            s.fail(
                "A sentence starts with a verb, or with a definition.", first,
                hint='To define a worked-out property: "The interest of a dragon is 5% of its hoard."',
                teach="verb_first",
            )
        starts = list(simple) + list(blocks) + ["if", "try", "otherwise", "use", "whenever", "judge"]
        self.not_a_verb(s, first, starts)

    def strand_sentence(self, s, word):
        """The sentence of section 12 that starts here, if any: the words are read so only at the
        start of a sentence, and only where no verb of the program starts it."""
        opens = s.line.terminator == ":"
        if word == "wait" and not opens:
            return self.wait
        if word == "meanwhile" and opens and s.peek(1).kind == "END":
            return self.meanwhile
        if s.at_words(*TOGETHER) and opens and s.peek(4).kind == "END":
            return self.together
        if word == "every" and opens and s.peek(1).kind == "NUMBER" or word == "every" and opens and \
                any(tok.is_word("until") for tok in s.toks):
            return self.every
        if s.at_words("whichever", "finishes", "first") and opens and s.peek(3).kind == "END":
            return self.whichever
        return None

    def not_a_verb(self, s, first, starts):
        """Refuse a sentence whose first word is not a verb: a word put in front of the
        verb ("Please tax Smaug."), a name ("Smaug tax."), a misspelt verb ("Txa
        Smaug."), a question without its question mark, or a verb not taught yet."""
        line, word = s.line, first.low
        verbs = starts + list(self.procs)
        nxt = s.peek(1)
        if nxt.is_punct(","):
            nxt = s.peek(2)
        if word in FILLERS and not self.defined_word(word) and nxt.kind == "WORD" and nxt.low in verbs:
            fix = swap(line, first.col, nxt.end, cap(nxt.text))
            s.fail(f'A sentence begins with its verb, so there is no need for "{first.text}".', first,
                   teach="verb_first", fix=fix)
        if word in QUESTION_WORDS and not self.defined_word(word) and word not in self.procs:
            raise self.question(line)
        what = self.what_it_is(s)
        if what:
            subject, count = what
            last = s.toks[count - 1]
            # A verb further on, perhaps with an ending: "Smaug tax.", "Smaug should be taxed."
            verb_tok, proc = None, None
            for tok in s.toks[count:]:
                if tok.kind != "WORD":
                    continue
                low = tok.low
                stems = {low, low[:-1], low[:-2], low[:-3], low[:-3] + "e"}
                found = next((v for v in self.procs if v in stems), None)
                if found:
                    verb_tok, proc = tok, self.procs[found]
                    break
            fix = hint = None
            if proc is not None:
                hint = "It goes: " + proc.usage()
                written = line.text[first.col:last.end]
                params = proc.params
                object_kind = self.names[written.lower()][1] if written.lower() in self.names else None
                if (s.toks[count] is verb_tok and s.toks[count + 1].kind == "END" and len(params) == 1
                        and params[0].prep is None and object_kind == params[0].type):
                    fix = swap(line, first.col, verb_tok.end, f"{cap(proc.verb)} {written}")
                    hint = None
            elif self.procs:
                hint = "Verbs taught so far: " + ", ".join(some_of(self.procs, word)) + "."
            s.fail(f'A sentence begins with its verb, and "{line.text[first.col:last.end]}" is {subject}, '
                   "not a verb.", first, hint=hint, teach="verb_first", fix=fix)
        close = close_words(first.text, verbs)
        if len(close) == 1:
            s.fail(f'I don\'t know the word "{first.text}". Did you mean "{cap(close[0])}"?', first,
                   teach="unknown_verb", category="spelling", fix=s.replace(first, close[0]))
        hints = []
        if close:
            hints.append("Words that would fit here: " + ", ".join(cap(v) for v in close) + ".")
        if self.procs and len(self.procs) <= 8:
            hints.append("Verbs taught so far: " + ", ".join(self.procs) + ".")
        if word not in KEYWORDS and not self.defined_word(word):
            match = self.match_words(s, self.names, 1)
            if match:
                kind = self.names[match[0]][1]
                hints.append(f'Teach it to me first, with a heading such as "To {word} {self.describe(kind)}:" '
                             "and an indented block.")
            else:
                hints.append(f'Teach it to me first: "To {word} ...:" followed by an indented block.')
        s.fail(f'I don\'t know the verb "{first.text}".', first, hint="\n".join(hints) or None, teach="unknown_verb")

    def what_it_is(self, s):
        """If the sentence starts with a name rather than a verb: (what it is, as "a
        dragon" or "an adjective", and how many words it takes); otherwise None."""
        match = self.match_words(s, self.names)
        if match:
            return self.describe(self.names[match[0]][1]), match[1]
        tok = s.peek()
        if tok.low in self.nouns:
            kind, plural = self.nouns[tok.low]
            return ("the plural of a kind" if plural else "a kind"), 1
        match = self.match_words(s, self.scope.visible())
        if match:
            return "a variable", match[1]
        if tok.low in self.adjective_names:
            return "an adjective", 1
        if tok.low in self.member_names:
            return "a property", 1
        return None

    # advice for sentences borrowed from programming or loose English -----
    #
    # A hint shows a sentence to write. It repeats the writer's own words only
    # where the result is certain to be accepted: a quoted text, a number or
    # money, or a single new name where any new name works. Anywhere else it
    # shows "..." or a general example.

    def index_words(self, name, where_):
        """Remember that each word of `name` is part of a name in `where_` (a registry,
        or None for one that is always in view), for defined_word."""
        for word in name.split(" "):
            if word != "the":
                self.word_index.setdefault(word, []).append((name, where_))

    def defined_word(self, word):
        """Is `word` part of a name the program has given a meaning, that this file
        may say? Found through the index of words, not by going through every name."""
        for name, registry in self.word_index.get(word, ()):
            if registry is None or name in registry:  # a View says whether this file may say it
                return True
        return any(word in name.split(" ") for name in self.scope.visible())

    @staticmethod
    def words_after(s, tok):
        """The tokens after `tok`, to the end of the sentence, without brackets round them all."""
        toks = s.toks[s.toks.index(tok) + 1:-1]
        if len(toks) >= 2 and toks[0].is_punct("(") and toks[-1].is_punct(")"):
            toks = toks[1:-1]
        return toks

    @staticmethod
    def certain_value(toks, type_=None):
        """The writer's value, if it is one quoted text (without fill-ins) or one number,
        money or percentage, of `type_` when that is given; otherwise None."""
        if len(toks) != 1:
            return None
        tok = toks[0]
        kinds = {"NUMBER": "number", "MONEY": "money", "PERCENT": "percent", "STRING": "text"}
        if tok.kind not in kinds or (type_ is not None and kinds[tok.kind] != type_):
            return None
        if tok.kind == "STRING" and ("{" in tok.text or "}" in tok.text):
            return None
        return tok.text

    def new_name(self, toks):
        """The writer's name, if it is one new word (after "the", perhaps)."""
        prefix = ""
        if toks and toks[0].is_word("the"):
            prefix, toks = "the ", toks[1:]
        if len(toks) != 1:
            return None
        tok = toks[0]
        if tok.kind != "WORD" or tok.low in KEYWORDS or self.defined_word(tok.low) or tok.low in self.names:
            return None
        return prefix + tok.text

    def changeable(self, toks):
        """(name as written, its type) if the tokens are a variable that Set and Add may change."""
        name = " ".join(t.low for t in toks if t.kind == "WORD")
        if any(t.kind != "WORD" for t in toks) or not name:
            return None
        bare = name[4:] if name.startswith("the ") else name
        binding = self.scope.find(bare)
        if binding is None or not binding.let:
            return None
        written = " ".join(t.text for t in toks)
        return (name if toks[0].is_word("the") else written), binding.type

    def table_advice(self, s):
        """Advice that needs nothing but the sentence's own words: a sentence that starts
        with a word from another language, "==", or "then" after a condition.
        Returns (message, hint, column, width, rule, fix) or None."""
        first = s.peek()
        if first.kind == "WORD":
            found = self.borrowed_advice(s, first)
            if found:
                message, hint, teach, fix = found
                return message, hint, first.col, len(first.text), teach, fix
        for a, b in zip(s.toks, s.toks[1:]):
            if a.is_punct("=") and b.is_punct("=") and b.col == a.end:
                return ('EnglishScript doesn\'t use "==".',
                        'To test that two values are equal, write "is", in a condition: If ... is ...:', a.col, 2,
                        "symbols", swap(s.line, a.col, b.end, "is"))
        if first.is_word("if") or (first.is_word("otherwise") and s.peek(1).is_word("if")):
            return self.then_advice(s, 1 if first.is_word("if") else 2)
        return None

    def then_advice(self, s, skip):
        """'If ... then': the condition ends with a colon instead."""
        then = next((t for t in s.toks[skip:] if t.is_word("then")), None)
        if then is None or self.defined_word("then"):
            return None
        opener = s.line.text[s.toks[0].col:s.toks[skip].col].strip()
        fix = None
        k = s.toks.index(then)
        if s.toks[k + 1].kind == "END" and k > skip:  # "If x is 1 then" or "If x is 1 then:"
            fix = swap(s.line, s.toks[k - 1].end, len(s.line.text), ":")
        return ('EnglishScript doesn\'t use "then".',
                f"End the condition with a colon instead, and indent what follows: {opener} ...:",
                then.col, len(then.text), "then", fix)

    @staticmethod
    def whole(s, sentence):
        """The line with its sentence replaced by `sentence`, indentation and comment kept."""
        return swap(s.line, s.line.indent, len(s.line.text), sentence)

    def borrowed_advice(self, s, first):
        """(message, hint, rule, fix) for a sentence that starts with a word from another
        language, unless the program gave that word a meaning; or None."""
        word = first.low
        if self.defined_word(word):
            return None
        kind = BORROWED.get(word)
        rest = self.words_after(s, first)
        said = f'"{first.text}" isn\'t part of EnglishScript.'
        nxt = s.peek(2) if s.peek(1).is_punct(",") else s.peek(1)
        if word in FILLERS and nxt.kind == "WORD" and nxt.low in self.sentence_starts():
            return None  # "Next, say the total.": a word in front of the verb, see not_a_verb
        if word == "give" and s.peek(1).is_word("back"):
            kind, rest = "return", self.words_after(s, s.peek(1))
            said = f'"{first.text} back" isn\'t part of EnglishScript.'
        elif word == "else" and s.peek(1).is_word("if"):
            kind = "elif"
        if kind is None:
            return None
        value = self.certain_value(rest)
        if kind == "say":
            sentence = full_stop(f"Say {value or '...'}")
            return (f'EnglishScript shows things with "Say", not "{first.text}".', "Write: " + sentence, "say",
                    self.whole(s, sentence) if value else None)
        if kind == "else":
            alone = s.peek(1).kind == "END" and s.line.terminator == ":"
            return ('EnglishScript writes "else" as "Otherwise".',
                    'Write "Otherwise:" straight after the If block, and indent what follows.', "else",
                    s.replace(first, "Otherwise") if alone else None)
        if kind == "elif":
            last = s.peek(1) if word == "else" else first
            return ('EnglishScript writes "else if" as "Otherwise if".',
                    "Write, straight after the If block: Otherwise if ...:", "else",
                    swap(s.line, first.col, last.end, "Otherwise if"))
        if kind == "return":
            return (said, f'Inside "To work out ...:", the answer is given with: {full_stop("The answer is " + (value or "..."))}\n'
                          'To leave a verb early, write "Stop.".', "return", None)
        if kind == "remove":
            return (said, "To take a thing out of the world, write: Remove ...", "remove", None)
        if kind == "new":
            return (said, 'To make a thing, write: There is a new ... called "..." whose ...\n'
                          'To keep it in a variable: Let the ... be a new ... called "..." whose ...', "make", None)
        if kind == "define":
            return (said, 'To teach a verb, write a heading such as "To greet a dragon:" and indent its sentences.\n'
                          'To work out a value: "To work out the bounty (money) for a dragon:".', "define", None)
        if kind == "variable":
            equals = next((k for k, t in enumerate(rest) if t.is_punct("=")), None)
            name = value = None
            if equals is not None:
                name, value = self.new_name(rest[:equals]), self.certain_value(rest[equals + 1:])
            certain = name is not None and value is not None
            name = name or "the ..."
            fixed = " always" if word in ("const", "final", "constant") else ""
            sentence = full_stop(f"Let {name}{fixed} be {value or '...'}")
            return ('A variable is made with "Let", and needs no type word.',
                    "Write: " + sentence + ("" if fixed else f"\nTo change it later: Set {name} to ..."), "variable",
                    self.whole(s, sentence) if certain else None)
        if kind in ("increase", "decrease"):
            by = next((k for k, t in enumerate(rest) if t.is_word("by")), len(rest))
            target = self.changeable(rest[:by])
            amount = None
            if target and target[1] in ("number", "money"):
                amount = self.certain_value(rest[by + 1:], target[1]) if by < len(rest) else (
                    "1" if target[1] == "number" else "$1")
            certain = bool(target and amount)
            target_text = target[0] if certain else "..."
            amount = amount if certain else "..."
            if kind == "increase":
                sentence = full_stop(f"Add {amount} to {target_text}")
            else:
                sentence = full_stop(f"Subtract {amount} from {target_text}")
            return (said, "Write: " + sentence, "increase", self.whole(s, sentence) if certain else None)
        if kind == "ask":
            quoted = next((t for t in s.toks if t.kind == "STRING"), None)
            question = self.certain_value([quoted]) if quoted else None
            name = "the ..." if self.defined_word("response") else "the response"
            return (said, f"To ask the person at the keyboard, write: Ask {question or chr(34) + '...' + chr(34)} "
                          f"and let {name} (text) be the reply.", "ask", None)
        if kind == "use":
            name = rest[0].low if len(rest) == 1 and rest[0].kind == "WORD" else None
            known = name in self.library_names()
            sentence = f"Use the {name if known else '...'} library."
            return (said, f"To use a library, write: {sentence}", "use", self.whole(s, sentence) if known else None)
        if kind == "loop":
            return (said, 'To go through things: "For each dragon:". To repeat: "Repeat 3 times:".\n'
                          'To go on while something holds: "While the count is less than 10:".', "loop", None)
        if kind == "end":
            return (f'"{first.text}" isn\'t needed in EnglishScript.',
                    "A block ends where the indentation ends: just stop indenting.", "block_end", None)
        if kind == "break":
            return (said, 'To leave a loop, write "Stop repeating.".', "leave", None)
        if kind == "continue":
            return (said, 'To go on to the next round of a loop, write "Skip this round."\n'
                          '(in "For each dragon:", write "Skip this dragon.").', "leave", None)
        if kind == "exit":
            return (said, 'To finish the whole program, write "End the program.".', "leave", None)
        return None

    def sentence_starts(self):
        """The words a sentence may start with: EnglishScript's own, and the verbs taught."""
        return set(BUILTIN_VERBS) | {"now", "remove", "ask", "write", "fail", "try", "otherwise", "use",
                                     "whenever"} | set(self.procs)

    def start_advice(self, s, first):
        """(message, hint, rule, fix) for a sentence whose first word EnglishScript doesn't
        know, when it looks like a sentence from another language; or None."""
        advice = self.assignment_advice(s, first)
        if advice:
            return advice
        if s.peek(1).is_punct("(") and s.peek(1).col == first.end and not self.defined_word(first.low):
            return (f'EnglishScript has no function calls like "{first.text}(...)".',
                    'A verb is used as a sentence, such as "Greet Smaug.", and a worked-out value\n'
                    'as a phrase, such as "the bounty for Smaug".', "call", None)
        return None

    def assignment_advice(self, s, first):
        """'x = 5', 'x is 5', 'the total is 5' written as a sentence."""
        j = 0
        while s.peek(j).kind == "WORD" and not s.peek(j).is_word("is"):
            j += 1
        op = s.peek(j)
        if j == 0 or not (op.is_word("is") or op.is_punct("=")):
            return None
        name_toks = s.toks[:j]
        value_toks = s.toks[j + 1:-1]
        if not value_toks:
            return None
        variable = self.changeable(name_toks)
        if variable:
            name, type_ = variable
            value = self.certain_value(value_toks, base(type_))
            sentence = full_stop(f"Set {name} to {value or '...'}")
            return ('A sentence starts with a verb, so a variable is changed with "Set".', "Write: " + sentence,
                    "set", self.whole(s, sentence) if value else None)
        if op.is_punct("="):
            if self.defined_word(first.low) and first.low != "the":
                return None
            name, value = self.new_name(name_toks), self.certain_value(value_toks)
            name = name.lower() if name and name.lower().startswith("the ") else name
            certain = name is not None and value is not None
            name = name or "the ..."
            sentence = full_stop(f"Let {name} be {value or '...'}")
            return ('A sentence starts with a verb, so a variable is made with "Let".',
                    "Write: " + sentence + f"\nTo change it later: Set {name} to ...", "variable",
                    self.whole(s, sentence) if certain else None)
        # "Smaug is 771 years old.", "x is 5.": a statement of fact isn't a sentence.
        return ("A sentence starts with a verb, so a fact can't be stated on its own.",
                "To make a variable, write a sentence such as: Let the age be 771.\n"
                "To change a property: Set Smaug's age to 771.  To change a stored adjective: Now Smaug is sleepy.",
                "verb_first", None)

    @staticmethod
    def defines_property(s):
        """Does a sentence starting "The" read "The <name> of a <kind> is ..."?"""
        toks = s.toks
        return any(a.is_word("of") and b.is_word("a", "an") for a, b in zip(toks, toks[1:]))

    def for_advice(self, s):
        """'for x in ...' and 'for i = 1 to 10' are written another way."""
        tok = s.peek()
        if tok.kind == "WORD" and s.peek(1).is_word("in") and not self.defined_word(tok.low):
            rest = s.toks[s.i + 2:-1]
            group = None
            if len(rest) == 1 and rest[0].kind == "WORD" and self.nouns.get(rest[0].low, (None, False))[1]:
                group = rest[0].text
            name = self.new_name([tok])
            fix = None
            if name and group:
                fix = swap(s.line, s.toks[0].end, s.toks[0].end, " each")
            name = name or "..."
            s.fail('A loop over things is written "For each".', s.toks[0],
                   hint=f"Write: For each {name} in {group or '...'}:\n"
                        'What follows "in" is a group, such as "dragons", or a list. To count to 10, write "Repeat 10 times:".',
                   teach="loop", fix=fix)
        if tok.kind == "WORD" and s.peek(1).is_punct("=") and not self.defined_word(tok.low):
            s.fail("EnglishScript has no counting loop of this kind.", s.toks[0],
                   hint='To do something a number of times, write "Repeat 10 times:".\n'
                        'To count as you go, keep a variable: Let the count be 1. ... Add 1 to the count.',
                   teach="loop")

    def advise_inside(self, lines):
        """In the block of a refused sentence, nothing is compiled; but advice that
        needs only a sentence's own words is still given (for the linter)."""
        for line in lines:
            if not line.broken:
                found = self.table_advice(Sentence(line))
                if found:
                    message, hint, col, width, teach, fix = found
                    self.lint.add(EnglishError(message, line, col, width, hint, teach=teach, fix=fix), "error")
            self.advise_inside(line.children)

    # definitions --------------------------------------------------------

    def fact_table_ahead(self, s):
        toks = s.toks
        return (s.line.terminator == ":" and len(toks) >= 7 and toks[0].is_word("the")
                and any(t.is_word("are") for t in toks[1:])
                and [t.low for t in toks[-4:-1]] == ["in", "that", "order"])

    @staticmethod
    def literal_text(s, tok, subject):
        if "{" in tok.text or "}" in tok.text:
            s.fail(f"{subject} must be literal text without fill-ins.", tok)
        return tok.text[1:-1].replace('""', '"')

    def fact_literal(self, s, kind=None):
        if kind in self.match_kinds:
            return self.fact_match(s, self.match_kinds[kind])
        if kind is not None:
            return self.fact_choice(s, kind)
        minus = bool(s.eat_punct("-"))
        tok = s.next()
        if tok.kind not in ("NUMBER", "MONEY", "PERCENT", "STRING") or (minus and tok.kind == "STRING"):
            hint = None
            if tok.kind == "WORD" and tok.low in self.choice_words:
                word = self.choice_sets[self.choice_in(tok.low, None)[1]].word
                hint = f'A column that holds choices names its set in brackets in the heading, such as "{word} ({word})".'
            s.fail("A fact table value must be a literal number, money, percent or quoted text.", tok, hint=hint,
                   teach="fact_column" if hint else None)
        if tok.kind == "STRING":
            return self.literal_text(s, tok, "A fact table value"), "text"
        return (-tok.value if minus else tok.value), tok.kind.lower()

    def fact_choice(self, s, kind):
        tok = s.peek()
        match = self.match_words(s, self.choice_words) if tok.kind == "WORD" else None
        if match is None or kind not in (entry[1] for entry in self.choices_named(match[0])):
            if tok.kind == "STRING":
                cset = self.choice_sets[kind]
                s.fail(f"This column holds {pluralize(cset.word)}, and a choice is written without quotes: "
                       f"{join_words(cset.displays, 'or')}.", tok, teach="fact_column")
            self.not_a_choice(s, tok, kind)
        for _ in range(match[1]):
            s.next()
        return self.choice_in(match[0], kind)[0], kind

    def fact_match(self, s, pattern):
        tok = s.next()
        if tok.kind != "STRING":
            s.fail(f"This column holds {pattern.plural}, each written as quoted text.", tok, teach="fact_column")
        text = self.literal_text(s, tok, "A fact table value")
        read, found = read_match(text, False, pattern.program, pattern.parts)
        if not read:
            s.fail(f"{tok.text} is not {article(pattern.name)}: it should look like {pattern.looks}.", tok,
                   teach="fact_column")
        return found, pattern.kind

    def column_set(self, s):
        found = self.pattern_ahead(s)
        if found is not None:
            for _ in range(found[1]):
                s.next()
            s.expect_punct(")")
            return found[0].kind
        tok = s.next()
        if tok.kind == "WORD" and tok.low in self.choice_names:
            s.expect_punct(")")
            return self.choice_names[tok.low].name
        self.misspelt(s, tok, list(self.choice_names), "fact_column")
        s.fail(f'In the heading of a fact table, brackets name the set of choices or the pattern a column holds, '
               f'and "{tok.text}" is neither.', tok,
               hint="A column of numbers, money, percentages or text takes its type from the first row, with no "
                    "brackets.", teach="fact_column")

    def define_fact_table(self, s):
        if self.scope is not self.globals:
            s.fail("A fact table belongs at the top level.")
        s.next()
        names = []
        while s.peek().kind == "WORD" and not s.at_word("are"):
            names.append(s.next())
        if not names:
            s.fail("A fact table needs a name.")
        name = " ".join(t.low for t in names)
        self.check_new_name(s, names, "a fact table name")
        self.name_is_new(s, name, names[0])
        s.expect_word("are")
        columns = []
        column_tokens = []
        sets = []
        while not s.at_words("in", "that", "order"):
            words = []
            while s.peek().kind == "WORD" and not s.at_word("and", "in"):
                words.append(s.next())
            if not words:
                s.fail("A fact table needs a column name here.")
            self.check_new_name(s, words, "a column name")
            column = " ".join(t.low for t in words)
            if column in columns:
                s.fail(f'Column "{column}" is listed twice.', words[0])
            columns.append(column)
            column_tokens.append(words)
            sets.append(self.column_set(s) if s.eat_punct("(") else None)
            if s.at_words("in", "that", "order"):
                break
            if not (s.eat_punct(",") or s.eat_word("and")):
                s.fail('Separate columns with commas or "and".')
            s.eat_word("and")
        for word in ("in", "that", "order"):
            s.expect_word(word)
        self.end(s)
        if not s.line.children:
            s.fail("A fact table needs at least one row.")
        rows = {}
        types = None
        threshold_table = None
        for line in s.line.children:
            row = Sentence(line)
            key = row.next()
            if key.kind != "STRING" or "{" in key.text or "}" in key.text:
                row.fail("A fact table row starts with a literal quoted text key.", key)
            key_value = key.text[1:-1].replace('""', '"')
            has_threshold = bool(row.eat_word("from"))
            threshold = None
            if has_threshold:
                minus = bool(row.eat_punct("-"))
                tok = row.next()
                if tok.kind != "NUMBER":
                    row.fail("A fact table threshold must be a literal number.", tok)
                threshold = -tok.value if minus else tok.value
            if threshold_table is None:
                threshold_table = has_threshold
            elif threshold_table != has_threshold:
                row.fail("A fact table cannot mix rows with and without thresholds.", key)
            entries = rows.setdefault(key_value, {}) if has_threshold else rows
            entry_key = threshold if has_threshold else key_value
            if entry_key in entries:
                row.fail(f'The key {key.text}' + (f' at {threshold}' if has_threshold else '') + ' is listed twice.', key)
            row.expect_word("has")
            values, row_types, field_locations = self.row_values(row, line, key, columns, sets, "has")
            if types is None:
                types = row_types
            elif types != row_types:
                mismatch = next(i for i, (a, b) in enumerate(zip(types, row_types)) if a != b)
                location, token = field_locations.get(columns[mismatch], (row, key))
                location.fail(f'The "{columns[mismatch]}" column needs {types[mismatch]}, but this row has {row_types[mismatch]}.', token)
            entries[entry_key] = FactRow(key_value, tuple(values))
        self.fact_table_kind(s, name, names, columns, column_tokens, types, rows, threshold_table)

    def row_values(self, row, line, key, columns, sets, verb):
        values, row_types = [], []
        field_locations = {}
        if line.terminator == ":":
            if not row.at_end():
                row.fail(f"A fact table row block starts after {verb}.")
            if not line.children:
                row.fail("A fact table row block needs its columns.")
            fields = {}
            for child in line.children:
                field = Sentence(child)
                words = []
                while field.peek().kind == "WORD" and not field.at_word("is"):
                    words.append(field.next())
                column = " ".join(t.low for t in words)
                if column not in columns:
                    field.fail(f'Column "{column}" is not declared in this table.', words[0] if words else field.peek())
                if column in fields:
                    field.fail(f'Column "{column}" is listed twice.', words[0])
                field.expect_word("is")
                value, type_ = self.fact_literal(field, sets[columns.index(column)])
                if not field.at_end() or child.children or child.terminator != ".":
                    field.fail("A fact table field ends with a period and has no block.")
                fields[column] = (value, type_)
                field_locations[column] = (field, words[0])
            missing = [c for c in columns if c not in fields]
            if missing:
                row.fail(f'Column "{missing[0]}" is missing from this row.', key)
            values, row_types = map(list, zip(*(fields[c] for c in columns)))
        else:
            while not row.at_end():
                value, type_ = self.fact_literal(row, sets[len(values)] if len(values) < len(sets) else None)
                values.append(value)
                row_types.append(type_)
                if row.at_end():
                    break
                if not (row.eat_punct(",") or row.eat_word("and")):
                    row.fail('Separate values with commas or "and".')
                row.eat_word("and")
                if row.at_end():
                    row.fail("A value is missing after the separator.")
            if line.children or line.terminator != ".":
                row.fail("A fact table row ends with a period and has no block.")
            if len(values) != len(columns):
                row.fail(f"This row has {len(values)} value{'s' if len(values) != 1 else ''}, but the table has "
                         f"{len(columns)} column{'s' if len(columns) != 1 else ''}.", key)
        return values, row_types, field_locations

    def keyed_table_ahead(self, s):
        toks = s.toks
        give = next((k for k, t in enumerate(toks) if t.kind != "WORD" or t.is_word("give", "gives")), None)
        return (s.line.terminator == ":" and toks[0].is_word("the") and give is not None and give >= 2
                and toks[give].kind == "WORD" and toks[give + 1].is_word("a", "an", "some")
                and any(t.is_word("for") for t in toks[give:]))

    def table_part(self, s, what):
        article_tok = s.eat_word("a", "an", "some")
        if not article_tok:
            s.fail(f'In this heading, each {what} is written with "a" or "an" and its type in brackets, as in '
                   '"a multiplier (number)".', teach="keyed_table")
        toks = []
        while s.peek().kind == "WORD" and not s.at_word("and", "for") and s.peek().low not in PREPOSITIONS:
            toks.append(s.next())
        if not toks:
            s.fail(f'This needs the name of a {what} here, after "{article_tok.text}".', teach="keyed_table")
        self.check_new_name(s, toks, f"a {what} name")
        name = " ".join(t.low for t in toks)
        if not s.eat_punct("("):
            s.fail(f'The {what} "{name}" needs its type in brackets, as in "{article(name)} (number)".', toks[-1],
                   teach="keyed_table")
        type_ = self.bracket_type(s)
        if type_ not in ("number", "money", "percent", "text") and type_ not in self.choice_sets:
            s.fail(f'A fact table holds numbers, money, percentages, text and choices, but "{name}" is '
                   f"{self.describe(type_)}.", toks[0], teach="keyed_table")
        return name, type_, toks

    def key_literal(self, row, name, type_):
        start = row.peek()
        value, have = self.fact_literal(row, type_ if type_ in self.choice_sets else None)
        if have != type_:
            row.fail(f"The {name} is {self.describe(type_)}, but {row.line.text[start.col:row.toks[row.i - 1].end]} "
                     f"is {self.describe(have)}.", start, teach="keyed_table")
        return value

    def define_keyed_table(self, s):
        if self.scope is not self.globals:
            s.fail("A fact table belongs at the top level.")
        s.next()
        names = []
        while not s.at_word("give", "gives"):
            names.append(s.next())
        name = " ".join(t.low for t in names)
        self.check_new_name(s, names, "a fact table name")
        self.name_is_new(s, name, names[0])
        s.next()
        columns, column_tokens, types = [], [], []
        while True:
            column, type_, toks = self.table_part(s, "column")
            if column in columns:
                s.fail(f'Column "{column}" is listed twice.', toks[0])
            columns.append(column)
            column_tokens.append(toks)
            types.append(type_)
            if s.at_word("for"):
                break
            if not (s.eat_punct(",") or s.eat_word("and")):
                s.fail('Separate columns with commas or "and", and then write "for" and the keys.',
                       teach="keyed_table")
            s.eat_word("and")
        keys = []
        link = s.next()
        while True:
            key, type_, toks = self.table_part(s, "key")
            if key in columns or any(key == k for _, k, _ in keys):
                s.fail(f'"{key}" is already named in this heading.', toks[0], teach="keyed_table")
            keys.append((link.low, key, type_))
            if s.at_end():
                break
            link = s.next()
            if link.kind != "WORD" or link.low not in PREPOSITIONS - {"for"}:
                s.fail('Each key after the first starts with a linking word, such as "against", "at" or "by".', link,
                       teach="keyed_table")
        usage = "Its rows go: " + self.key_pattern(keys, lambda key: f"<{key}>") + " gives ..."
        if not s.line.children:
            s.fail("A fact table needs at least one row.")
        sets = [type_ if type_ in self.choice_sets else None for type_ in types]
        rows, seen = {}, {}
        for line in s.line.children:
            row = Sentence(line)
            first = row.peek()
            parts = []
            for k, (prep, key, type_) in enumerate(keys):
                if k:
                    row.expect_word(prep, hint=usage, teach="keyed_table")
                parts.append(self.key_literal(row, key, type_))
            if row.at_word("has"):
                row.fail('A row of this table ends its keys with "gives", as its heading does.', row.peek(),
                         teach="keyed_table", fix=row.replace(row.peek(), "gives"))
            written = line.text[first.col:row.prev_end(first.col)]
            row.expect_word("gives", hint=usage, teach="keyed_table")
            values, row_types, _ = self.row_values(row, line, first, columns, sets, "gives")
            for column, type_, have in zip(columns, types, row_types):
                if have != type_:
                    row.fail(f'The "{column}" column holds {self.describe(type_)}, but this row has '
                             f"{self.describe(have)}.", first, teach="keyed_table")
            if tuple(parts) in seen:
                row.fail(f"These keys are listed twice: {written}, first on line {seen[tuple(parts)].number}.", first,
                         teach="keyed_table")
            seen[tuple(parts)] = line
            rows[tuple(parts)] = FactRow(written, tuple(values))
        self.fact_table_kind(s, name, names, columns, column_tokens, types, rows, keys=keys)

    def fact_table_kind(self, s, name, names, columns, column_tokens, types, rows, threshold=False, keys=None):
        kind = f"\0facts:{self.uid()}"
        K = Kind(kind, name, s.line, word=f"row of {name}")
        K.adjectives = View(lambda word, adj: True)
        K.props = View(lambda word, prop: True)
        for i, (column, type_) in enumerate(zip(columns, types)):
            K.props[column] = Prop(column, type_, lambda world, row, i=i: row.values[i], "a fact table")
        self.kinds[kind] = K
        self.member_names.update(columns)
        self.fact_tables[name] = FactTable(name, kind, rows, self.unit, threshold, keys)
        self.defines("fact table", name, s.line, names[0].col, names[-1].end - names[0].col)
        for column, words, type_ in zip(columns, column_tokens, types):
            self.defines("property", column, s.line, words[0].col, words[-1].end - words[0].col,
                         of=name, type_=type_)

    def define_kind(self, s):
        s.next()
        ktok = s.next()
        self.check_new_name(s, [ktok], "the name of a kind")
        name = ktok.low
        seen = self.nouns.clash(name, self.unit)
        prescanned = None
        if seen is not None and not seen[1]:
            existing = self.kinds[seen[0]]
            if existing._prescanned and existing.line is s.line and not existing.is_record:
                prescanned = existing
            elif not existing.has_own and existing.unit is self.unit and s.at_word("has"):
                if existing.made is not None:
                    s.fail(f"{cap(article(existing.word))} is already made on line {existing.made.number}, so it can't be given properties after that.",
                           ktok, hint=f"Move this sentence above line {existing.made.number}.", teach="more_properties")
                if existing.started is not None:
                    s.fail(f"{cap(article(existing.word))} is given starting values on line {existing.started.number}, and its properties are described before that.",
                           ktok, hint=f"Move this sentence above line {existing.started.number}.", teach="more_properties")
                if existing.extended is not None:
                    s.fail(f"{cap(article(existing.word))} is extended on line {existing.extended.number}, and its properties are described before that.",
                           ktok, hint=f"Move this sentence above line {existing.extended.number}.", teach="more_properties")
                s.next()
                added = self.properties(s, existing)
                existing.has_own = True
                if self.uses_web():
                    self.check_web_kind(s, existing, ktok)
                self.defines_properties(s, existing, added)
                self.member_names.update(added)
                return
            else:
                self.described_again(s, ktok, existing)
        self.not_an_adjective(s, [ktok], "the name of a kind")
        if prescanned is not None:
            key = prescanned.name
        else:
            key = name
            if not self.unit.shares_name(name) or self.unit.aliased or key in self.kinds:
                key = f"{name} of {self.unit.title}"
                while key in self.kinds:
                    key += "'"
        plural = pluralize(name)
        if s.eat_punct("("):
            s.expect_word("plural", hint='For example: "A person (plural people) has an age (number)."',
                          teach="plural_form")
            ptok = s.next()
            if ptok.kind != "WORD":
                s.fail('After "plural" comes the plural: one word.', ptok, teach="plural_form")
            s.expect_punct(")")
            plural = ptok.low
            if plural == name:
                s.fail(f'A kind\'s plural has to differ from its name: with "{name}" for both, "the {name}" would '
                       "mean one and all of them at once.", ptok,
                       hint="Leave out the plural, to have it formed by rule, or choose a name for the kind whose "
                            "plural differs from it.", teach="kind_names")
            self.check_new_name(s, [ptok], "a plural")
            self.not_an_adjective(s, [ptok], "the plural of a kind")
            if prescanned is None:
                self.kind_words_free(s, ktok, name, plural)
                self.name_is_new(s, plural, ptok, shared_as=name)
        if prescanned is None:
            self.kind_words_free(s, ktok, name, plural)
        if s.at_words("is", "a", "kind", "of") or s.at_words("is", "an", "kind", "of"):
            for _ in range(4):
                s.next()
            parent_tok = s.next()
            if parent_tok.is_word("thing"):
                parent = self.kinds["\0thing"]
            else:
                parent = self.need_kind(s, parent_tok)
                if parent.is_record:
                    s.fail(f'"{parent.word}" is a record, so another kind cannot be a kind of it.', parent_tok, teach="kind_form")
            self.end(s)
            K = prescanned if prescanned is not None else Kind(key, plural, s.line, word=name)
            K.plural = plural
            K.parent = parent.name
            K.has_own = False
            K._prescanned = False
            K.unit = self.unit
            K.fields = dict(parent.fields)
            K.plural_fields = set(parent.plural_fields)
            K.starts = dict(parent.starts)
            if parent.name in self.web_names:
                self.web_names[key] = dict(self.web_names[parent.name])
            if prescanned is None:
                K.adjectives = View(lambda word, adj: self.can_see(adj.unit, word))
                K.props = View(lambda word, prop: self.can_see(prop.unit, word))
            for aword, adj in parent.adjectives.every():
                K.adjectives[aword] = adj
            for pname, prop in parent.props.every():
                K.props[pname] = prop
            if parent.name != "\0thing":
                parent.extended = parent.extended or s.line
                parent.children.append(key)
            self.defines("kind", name, s.line, ktok.col, len(ktok.text))
            if plural != pluralize(name):
                ptok = next(t for t in s.toks if t.is_word(plural))
                self.defines("plural of a kind", plural, s.line, ptok.col, len(ptok.text), of=name)
            self.kinds[key] = K
            self.nouns[name] = (key, False)
            self.nouns[K.plural] = (key, True)
            return
        s.expect_word("has", teach="kind_form")
        K = prescanned if prescanned is not None else Kind(key, plural, s.line, word=name)
        K.plural = plural
        K._prescanned = False
        K.unit = self.unit
        if prescanned is None:
            K.adjectives = View(lambda word, adj: self.can_see(adj.unit, word))
            K.props = View(lambda word, prop: self.can_see(prop.unit, word))
            self.kinds[key] = K
            self.nouns[name] = (key, False)
            self.nouns[K.plural] = (key, True)
        self.properties(s, K)
        if self.uses_web():
            self.check_web_kind(s, K, ktok)
        self.defines("kind", name, s.line, ktok.col, len(ktok.text))
        if plural != pluralize(name):
            ptok = next(t for t in s.toks if t.is_word(plural))
            self.defines("plural of a kind", plural, s.line, ptok.col, len(ptok.text), of=name)
        self.defines_properties(s, K, K.fields)
        self.member_names.update(K.fields)

    def define_record(self, s):
        s.next()
        ktok = s.next()
        self.check_new_name(s, [ktok], "the name of a record")
        name = ktok.low
        seen = self.nouns.clash(name, self.unit)
        prescanned = None
        if seen is not None and not seen[1]:
            existing = self.kinds[seen[0]]
            if existing._prescanned and existing.line is s.line and existing.is_record:
                prescanned = existing
            else:
                self.described_again(s, ktok, existing)
        self.not_an_adjective(s, [ktok], "the name of a record")
        if prescanned is not None:
            key = prescanned.name
        else:
            key = name
            if not self.unit.shares_name(name) or self.unit.aliased or key in self.kinds:
                key = f"{name} of {self.unit.title}"
                while key in self.kinds or key in self.choice_sets:
                    key += "'"
        plural = pluralize(name)
        if s.eat_punct("("):
            s.expect_word("plural", hint='For example: "A leaf (plural leaves) is a record with a text (text)."',
                          teach="plural_form")
            ptok = s.next()
            if ptok.kind != "WORD":
                s.fail('After "plural" comes the plural: one word.', ptok, teach="plural_form")
            s.expect_punct(")")
            plural = ptok.low
            if plural == name:
                s.fail(f'A record\'s plural has to differ from its name ("{name}").', ptok, teach="kind_names")
            self.check_new_name(s, [ptok], "a plural")
            self.not_an_adjective(s, [ptok], "the plural of a record")
            if prescanned is None:
                self.kind_words_free(s, ktok, name, plural)
                self.name_is_new(s, plural, ptok, shared_as=name)
        if prescanned is None:
            self.kind_words_free(s, ktok, name, plural)
        for w in ("is", "a", "record", "with"):
            s.expect_word(w, teach="kind_form")
        K = prescanned if prescanned is not None else Kind(key, plural, s.line, word=name, is_record=True)
        K.plural = plural
        K.is_record = True
        K._prescanned = False
        K.unit = self.unit
        if prescanned is None:
            K.adjectives = View(lambda word, adj: self.can_see(adj.unit, word))
            K.props = View(lambda word, prop: self.can_see(prop.unit, word))
            self.kinds[key] = K
            self.nouns[name] = (key, False)
            self.nouns[K.plural] = (key, True)
        if s.line.terminator == ":":
            self.end(s)
            if not s.line.children:
                s.fail('A record block needs its fields indented under it, one per line.', s.toks[0], teach="kind_form")
            parent_line = s.line
            for child_line in parent_line.children:
                self.line = child_line
                cs = Sentence(child_line)
                self.needs_block(cs, False)
                self.properties(cs, K)
                self.end(cs)
            self.line = parent_line
        else:
            self.properties(s, K)
        self.defines("record", name, s.line, ktok.col, len(ktok.text))
        if plural != pluralize(name):
            ptok = next(t for t in s.toks if t.is_word(plural))
            self.defines("plural of a record", plural, s.line, ptok.col, len(ptok.text), of=name)
        self.defines_properties(s, K, K.fields)
        self.member_names.update(K.fields)
        self.note(f'record "{name}" has {join_words(K.fields)}')

    def define_more_properties(self, s):
        K, ktok = self.kind_described_here(s, "be given more properties")
        if K.started is not None:
            s.fail(f"{cap(article(K.word))} is given starting values on line {K.started.number}, and its properties "
                   "are described before that.", ktok, hint=f"Move this sentence above line {K.started.number}.",
                   teach="more_properties")
        if K.extended is not None:
            s.fail(f"{cap(article(K.word))} is extended on line {K.extended.number}, and its properties "
                   "are described before that.", ktok, hint=f"Move this sentence above line {K.extended.number}.",
                   teach="more_properties")
        added = self.properties(s, K)
        if self.uses_web():
            self.check_web_kind(s, K, ktok)
        self.defines_properties(s, K, added)
        self.member_names.update(added)
        self.note(f'"{K.word}" also has {join_words(added)}')

    def kind_described_here(self, s, doing):
        s.next()
        ktok = s.next()
        K = self.need_kind(s, ktok)
        if K.is_record:
            s.fail(f'"{K.word}" is a record, so it can\'t {doing}.', ktok,
                   hint="List all of a record's fields in its definition.", teach="kind_form")
        if K.unit is not self.unit:
            s.fail(f"{cap(article(K.word))} is described {where(K.line)}, so it can {doing} only there.", ktok,
                   hint="Write this sentence in that file, after the sentence that describes the kind.",
                   teach="more_properties")
        if K.made is not None and K.made_by is not None:
            verb = K.made_by
            maker = 'a "Whenever" block' if verb.verb == "whenever" else f'the verb "{verb.verb}"'
            s.fail(f'{cap(article(K.word))} is made by {maker} above, in "{K.made.text.strip()}" '
                   f"(line {K.made.number}), so it can't {doing} after that.", ktok,
                   hint=f"Move this sentence above line {verb.line.number}.", teach="more_properties")
        if K.made is not None:
            s.fail(f"{cap(article(K.word))} is already made on line {K.made.number}, so it can't {doing} after that.",
                   ktok, hint=f"Move this sentence above line {K.made.number}.", teach="more_properties")
        s.next()
        s.next()
        return K, ktok

    def define_starts(self, s):
        K, ktok = self.kind_described_here(s, "be given starting values")
        starts = {}
        usage = f'For example: "{cap(article(K.word))} starts with a level of 0 and a mood of calm."'
        while True:
            if not s.eat_word("a", "an", "some"):
                s.fail('After "starts with" comes a property, with "a" or "an", and then "of" and its starting '
                       'value, such as "a level of 0".', hint=usage, teach="starts_form")
            toks = []
            while s.peek().kind == "WORD" and not s.at_word("of"):
                toks.append(s.next())
            fname = " ".join(t.low for t in toks)
            self.startable(s, K, fname, toks)
            if fname in starts or fname in K.starts:
                s.fail(f'{cap(article(K.word))}\'s {fname} is given a starting value twice.', toks[0],
                       hint="Give it one.", teach="starts_form")
            s.expect_word("of", hint=usage, teach="starts_form")
            starts[fname] = self.starting_value(s, K, fname)
            if s.at_end():
                break
            comma, conj = s.eat_punct(","), s.eat_word("and")
            if not (comma or conj):
                s.fail('Starting values are separated by a comma or by "and".', hint=usage, teach="list_commas")
        K.starts.update(starts)
        K.started = K.started or s.line
        self.note(f"a new {K.word} starts with these values for its {join_words(starts)}, unless a \"whose\" gives "
                  "another")

    def startable(self, s, K, fname, toks):
        if fname in K.fields and not is_list(K.fields[fname]):
            return
        if not toks:
            s.fail('This needs the name of a property here, before "of".', teach="starts_form")
        if fname in K.fields:
            s.fail(f"{cap(article(K.word))}'s {fname} is a list, and a list already starts empty.", toks[0],
                   hint="Take it out of this sentence.", teach="starts_form")
        if fname in K.props:
            s.fail(f"{cap(article(K.word))}'s {fname} is worked out, so it has no starting value.", toks[0],
                   teach="starts_form")
        if len(toks) == 1:
            self.misspelt(s, toks[0], list(K.fields), "unknown_property")
        s.fail(f'{cap(article(K.word))} has no "{fname}".', toks[0],
               hint=f"{cap(article(K.word))} has: " + ", ".join(K.fields) + ".", teach="unknown_property")

    def starting_value(self, s, K, fname):
        want = K.fields[fname]
        tok = s.peek()
        if base(want) in self.choice_sets and tok.kind == "WORD" and not tok.is_word("nothing", "yes", "no"):
            return self.fact_choice(s, base(want))[0]
        minus = s.eat_punct("-")
        tok = s.next()
        if tok.kind in ("NUMBER", "MONEY", "PERCENT"):
            value, type_ = (-tok.value if minus else tok.value), tok.kind.lower()
        elif tok.kind == "STRING" and not minus:
            value, type_ = self.literal_text(s, tok, "A starting value"), "text"
        elif tok.is_word("nothing") and not minus:
            value, type_ = None, "nothing"
        elif tok.is_word("yes", "no") and not minus:
            value, type_ = tok.is_word("yes"), YES_NO
        else:
            s.fail("A starting value is written out: a number, money, a percentage, quoted text, a choice or "
                   '"nothing".', tok, teach="starts_form")
        if not self.fits(type_, want):
            written = s.line.text[(minus or tok).col:tok.end]
            s.fail(f"{cap(article(K.word))}'s {fname} is {self.describe(want)}, but {written} is "
                   f"{self.describe(type_)}.", tok, teach="fit")
        return value

    def defines_properties(self, s, K, fnames):
        ftoks = [t for t in s.toks if t.kind == "WORD"]
        for fname in fnames:
            words = fname.split(" ")
            at = next((k for k in range(len(ftoks)) if [t.low for t in ftoks[k:k + len(words)]] == words), None)
            if at is not None:
                first, last = ftoks[at], ftoks[at + len(words) - 1]
                self.defines("property", fname, s.line, first.col, last.end - first.col, of=K.word,
                             type_=K.fields[fname])

    def properties(self, s, K):
        name, key, plural = K.word, K.name, K.plural
        example = 'For example: "A dragon has an age (number) and a lair (text)."'
        added = {}
        while True:
            lead = s.eat_word("a", "an", "some")
            if not lead:
                tok = s.peek()
                if tok.kind == "WORD" and tok.low not in KEYWORDS:  # "A dragon has age (number)."
                    s.fail(f'A property takes an article: "{article(tok.text)}".', tok, teach="article",
                           fix=swap(s.line, tok.col, tok.col, article(tok.text)[:-len(tok.text)]))
                s.fail('After "has" comes a property, with "a" or "an", such as "a hoard (money)".', hint=example,
                       teach="kind_form")
            toks = []
            while s.peek().kind == "WORD" and not s.at_word("and"):
                toks.append(s.next())
            if not toks and lead.is_word("some"):
                s.fail('A property called "some" is written with "a": "a some".', lead, teach="article",
                       fix=s.replace(lead, "a some"))
            if not toks:
                s.fail(f'This needs the name of a property here, after "{lead.text}".', hint=example,
                       teach="kind_form")
            if lead.is_word("some") and toks[0].is_word("some"):
                s.fail(f'A property whose name starts with "some" is written with "a": "a {toks[0].text} ...".',
                       lead, hint=f'Write "a {" ".join(t.text for t in toks)}".', teach="article",
                       fix=s.replace(lead, "a"))
            self.check_new_name(s, toks, "a property name")
            fname = " ".join(t.low for t in toks)
            if fname in added:
                s.fail(f'"{fname}" is listed twice.', toks[0], hint="Take one of them out.", teach="taken")
            if fname in K.fields or fname in K.props:
                s.fail(f'{cap(article(name))} already has "{fname}".', toks[0], hint="Take this one out.",
                       teach="taken")
            if fname in self.workouts:
                w_existing = self.workouts[fname]
                if not (w_existing._prescanned and w_existing.unit is self.unit and w_existing.line.number > s.line.number):
                    s.fail(f'"{fname}" is already something that is worked out'
                           f'{self.elsewhere(w_existing.unit)}, so a property can\'t share its name.', toks[0],
                           teach="taken")
            if not s.eat_punct("("):
                s.fail(
                    f'What sort of value is "{fname}"?', toks[0],
                    hint=f'Say so in brackets, e.g. "{article(fname)} (money)".\n'
                    "Types: number, money, text, percent, or a kind you have described.", teach="kind_form",
                )
            type_at = s.peek().col
            added[fname] = type_ = self.bracket_type(s, also=(name, key, plural))
            if lead.is_word("some"):
                K.plural_fields.add(fname)
            if type_ == key and self.linting(s.line):
                # "A node has a next (node).": the first node would need another before it.
                close = s.toks[s.i - 1]
                self.lint.warn(s.line, toks[0].col, close.end - toks[0].col,
                               f"{cap(article(name))} could never be made: each one needs another {name} as its "
                               f"{fname} before it can be made.", f'Let the {fname} be missing: "({name}, if any)".',
                               "endless_kind", swap(s.line, type_at, close.col, f"{name}, if any"))
            if base(type_) == YES_NO and not K.is_record:
                s.fail(
                    f'A property can\'t be yes or no. A yes-or-no fact about {article(name)} is an adjective.', toks[0],
                    hint=f'Write it as its own sentence: "{article(name).capitalize()} can be {fname}."',
                    teach="yes_no_property",
                )
            many = is_list(type_) or self.looks_plural(toks[-1].low)
            written = " ".join(t.text for t in toks)
            if lead.is_word("some") and not many:
                s.fail(f'"{written}" is one value, so it takes "{article(written).split(" ")[0]}", not "some".', lead,
                       hint='"some" goes with a plural name or a list, as in "some moves (list of text)".',
                       teach="some_plural", fix=s.replace(lead, article(written).split(" ")[0]))
            if not lead.is_word("some") and is_list(type_) and self.linting(s.line):
                self.lint.warn(s.line, lead.col, len(lead.text),
                               f'"{written}" holds a list, so it reads better with "some" than with "{lead.text}".',
                               None, "some_plural", s.replace(lead, "some"))
            if s.at_end():
                break
            comma, conj = s.eat_punct(","), s.eat_word("and")
            if not (comma or conj):
                s.fail('Properties are separated by a comma or by "and".', hint=example, teach="list_commas")
        K.fields.update(added)
        return list(added)

    @staticmethod
    def looks_plural(word):
        return word.endswith("s") and not word.endswith(("ss", "us", "is"))

    def plural_hint(self, word):
        """For a word that looks like the plural of a kind but is not it ("children"
        with a kind "child"): how the plural is formed, and how to state another."""
        low = word.lower()
        for K in self.kinds.values():
            if not self.kind_visible(K.name) or low == K.plural:
                continue
            if low == pluralize(K.name):
                return f'The plural of "{K.word}" was stated as "{K.plural}".'
            stem = K.name[:max(3, len(K.name) - 1)]
            if IRREGULAR.get(K.name) == low or (low.startswith(stem) and len(low) > len(K.name)):
                return (f'The plural of "{K.word}" is "{K.plural}", formed by rule. To use another, say so where '
                        f"the kind is described: {cap(article(K.word))} (plural {low}) has ...")
        return None

    def kind_words_free(self, s, tok, name, plural, kind=None):
        """Refuse a kind whose name or plural is another kind's name or plural
        ("bus" and "buse" would both be "buses")."""
        for word, label in ((name, "name"), (plural, "plural")):
            # The kinds this file may name, and, if this file shares the kind, those other files share.
            other = self.nouns.clash(word, self.unit, shared_as=name)
            if other is None:
                continue
            theirs = "plural" if other[1] else "name"
            K = self.kinds[other[0]]
            if K.word == (kind or name) and K.unit is self.unit:
                continue
            s.fail(f'This kind\'s {label}, "{word}", is already the {theirs} of the kind "{K.word}" ({where(K.line)}), '
                   "so the two could not be told apart.", tok,
                   hint="Choose another name for the kind." if label == "name" else
                   f'Choose another name for the kind, or state another plural: "{cap(article(name))} (plural ...) has ...".',
                   teach="kind_names")

    def described_again(self, s, ktok, K):
        """Refuse "A dragon has ..." for a kind described before, showing how the one
        sentence that describes it would read with the new properties."""
        name, earlier = K.name, K.line
        at = where(earlier) if earlier.library or chapter_of(earlier) is not None else f"on line {earlier.number}"
        hint = None
        if getattr(earlier, "unit", None) is self.unit and not earlier.library:
            old = [f"{article(f)} ({base(t)}{', if any' if is_opt(t) else ''})" for f, t in K.fields.items()]
            has = next((t for t in s.toks if t.is_word("has")), s.toks[2])
            new = [p for p in self.split_list(s.line.text[has.end:s.toks[-1].col])
                   if p.lower() not in (o.lower() for o in old)]
            if new:
                every = old + new
                listed = ", ".join(every[:-1]) + " and " + every[-1] if len(every) > 1 else every[0]
                hint = (f"To give {article(name)} more properties, add them to that sentence. Line {earlier.number} "
                        f"would read: {cap(article(name))} has {listed}.\n"
                        f"Or add them in a sentence of their own: {cap(article(name))} also has {join_words(new)}.")
            else:
                hint = "This sentence adds nothing new: take it out."
        s.fail(f"{cap(article(name))} was already described {at}, and a kind is described only once.", ktok,
               hint=hint, teach="described_once")

    @staticmethod
    def split_list(text):
        """'an age (number), a lair (text) and a hoard (dragon, if any)' -> its items."""
        items, depth, current = [], 0, ""
        for word in re.split(r"(\s+|,|\(|\))", text):
            if word == "(":
                depth += 1
            elif word == ")":
                depth -= 1
            if depth == 0 and (word == "," or word.strip() == "and"):
                items.append(current)
                current = ""
            else:
                current += word
        items.append(current)
        return [" ".join(item.split()) for item in items if item.strip()]

    def define_choices(self, s):
        """A | An <name> [(plural <word>)] is one of <choice>, <choice> ... or <choice>.   A type whose values are those words."""
        s.next()  # a
        ntok = s.next()
        self.check_new_name(s, [ntok], "the name of a set of choices")
        word = ntok.low
        prescanned = self.choice_names.get(word)
        if prescanned is not None and prescanned._prescanned and prescanned.line is s.line:
            pass
        else:
            prescanned = None
            if word in self.choice_names or self.nouns.clash(word, self.unit) is not None:
                s.fail(f'"{ntok.text}" already names a kind of value, so it can\'t also name this set of choices.',
                       ntok, hint="Choose another name for the set.", teach="taken")
        plural = pluralize(word)
        if s.eat_punct("("):
            s.expect_word("plural", hint='For example: "A leaf (plural leaves) is one of:"', teach="plural_form")
            ptok = s.next()
            if ptok.kind != "WORD":
                s.fail('After "plural" comes the plural: one word.', ptok, teach="plural_form")
            s.expect_punct(")")
            plural = ptok.low
            if plural == word:
                s.fail(f'A choice set\'s plural has to differ from its name ("{word}").', ptok, teach="kind_names")
            self.check_new_name(s, [ptok], "a plural")
        for _ in range(3):  # is one of
            s.next()
        usage = 'For example: "A mood is one of sleepy, grumpy or content."'
        if prescanned is not None:
            key = prescanned.name
        else:
            key = word if self.unit.shares_name(word) else f"{word} of {self.unit.title}"
            while key in self.choice_sets or key in self.kinds:
                key += "'"
        choices = []
        payloads = {}
        plural_fields = {}
        if s.line.terminator == ":":
            self.end(s)
            if not s.line.children:
                s.fail('A choice block needs its variants indented under it, one per line.', s.toks[0], teach="choices_form")
            parent_line = s.line
            for child_line in parent_line.children:
                self.line = child_line
                cs = Sentence(child_line)
                self.needs_block(cs, False)
                toks = []
                while cs.peek().kind == "WORD" and not cs.at_word("with"):
                    toks.append(cs.next())
                if not toks:
                    cs.fail("Each line in a choice block starts with a variant name.", teach="choices_form")
                self.check_new_name(cs, toks, "a choice")
                choice = " ".join(t.low for t in toks)
                display = " ".join(t.text for t in toks)
                if choice in (c for c, _, _ in choices):
                    cs.fail(f'"{choice}" is listed twice.', toks[0], hint="List each choice once.", teach="choices_form")
                found = self.name_clash(choice)
                if found is not None and found[0] != "a choice":
                    what, owner = found
                    self.refuse_clash(cs, toks[0], choice, what, owner,
                                      hint="A choice is a name: it can't also be a kind, a thing, a variable or a worked-out value.")
                vfields = {}
                vplurals = set()
                if cs.eat_word("with"):
                    while True:
                        lead = cs.eat_word("a", "an", "some")
                        if not lead:
                            cs.fail('Expected "a", "an", or "some" before a variant property.',
                                    hint='Write: ready with a count (number) and some notes (list of text).', teach="choices_form")
                        ftoks = []
                        while cs.peek().kind == "WORD":
                            ftoks.append(cs.next())
                        if not ftoks:
                            cs.fail("Expected a property name before its type in brackets.", teach="choices_form")
                        self.check_new_name(cs, ftoks, "a property")
                        fname = " ".join(t.low for t in ftoks)
                        if fname == "variant":
                            cs.fail('"variant" cannot be a property name on a choice variant because JSON uses it for the variant tag.',
                                    ftoks[0], hint='Choose another property name, such as "tag" or "kind".', teach="choices_form")
                        if fname in vfields:
                            cs.fail(f'"{fname}" is listed twice on variant "{display}".', ftoks[0], teach="choices_form")
                        cs.expect_punct("(")
                        ftype = self.bracket_type(cs, also=(word, key, plural))
                        vfields[fname] = ftype
                        if lead.is_word("some"):
                            vplurals.add(fname)
                        if cs.at_end():
                            break
                        if cs.eat_word("and"):
                            continue
                        if cs.eat_punct(","):
                            cs.eat_word("and")
                            continue
                        cs.fail('Separate variant properties with "," or "and".', teach="choices_form")
                self.end(cs)
                choices.append((choice, display, toks[0]))
                payloads[choice] = vfields
                if vplurals:
                    plural_fields[choice] = vplurals
            self.line = parent_line
            if len(choices) < 2:
                s.fail("A set of choices needs at least two variants.", s.toks[0], teach="choices_form")
            if self.linting(s.line) and payloads and all(
                any(ft == key for ft in payloads.get(c, {}).values()) for c, _, _ in choices
            ):
                self.lint.warn(
                    s.line, ntok.col, len(ntok.text),
                    f'Every variant of "{word}" directly requires another {word}, so no value could ever be built.',
                    'Add a base variant without a direct self-reference, or make the field optional with "if any".',
                    "endless_kind",
                )
        else:
            while True:
                toks = []
                while s.peek().kind == "WORD" and not s.at_word("or"):
                    toks.append(s.next())
                if not toks:
                    s.fail("This needs a choice here: one or more words.", hint=usage, teach="choices_form")
                self.check_new_name(s, toks, "a choice")
                choice = " ".join(t.low for t in toks)
                if choice in (c for c, _, _ in choices):
                    s.fail(f'"{choice}" is listed twice.', toks[0], hint="List each choice once.", teach="choices_form")
                found = self.name_clash(choice)
                if found is not None and found[0] != "a choice":
                    what, owner = found
                    self.refuse_clash(s, toks[0], choice, what, owner,
                                      hint="A choice is a name: it can't also be a kind, a thing, a variable or "
                                           "a worked-out value.")
                choices.append((choice, " ".join(t.text for t in toks), toks[0]))
                if s.at_end():
                    break
                if s.eat_word("or"):
                    continue
                if not s.eat_punct(","):
                    s.fail('Choices are separated by commas, with "or" before the last.', hint=usage,
                           teach="choices_form")
                s.eat_word("or")
            if len(choices) < 2:
                s.fail("A set of choices needs at least two.", s.toks[0], hint=usage, teach="choices_form")
            if s.toks[-2].kind == "WORD" and not any(t.is_word("or") for t in s.toks):
                s.fail('The last choice comes after "or".', hint=usage, teach="choices_form")
        if prescanned is not None:
            cset = prescanned
            cset.choices = [c for c, _, _ in choices]
            cset.displays = [d for _, d, _ in choices]
            cset.payloads = payloads if any(payloads.values()) else {}
            cset.plural = plural
            cset.plural_fields = plural_fields
            cset._prescanned = False
        else:
            cset = ChoiceSet(key, word, [c for c, _, _ in choices], self.unit, s.line, [d for _, d, _ in choices],
                             payloads=payloads if any(payloads.values()) else {}, plural=plural,
                             plural_fields=plural_fields)
            self.choice_sets[key] = cset
            self.choice_names[word] = cset
        self.defines("set of choices", word, s.line, ntok.col, len(ntok.text))
        for choice, display, ctok in choices:
            self.defines("choice", display, s.line, ctok.col, len(display), of=word)
        for choice, display, _ in choices:
            self.choice_words.add(choice, Named(display, key, self.unit))
        self.note(f'"{word}" → one of {join_words([d for _, d, _ in choices], "or")}')

    @staticmethod
    def looks_like_ahead(s):
        """Is this "A <name> looks like ...": a pattern being described?"""
        k = 1
        while s.peek(k).kind == "WORD" and s.peek(k).low not in KEYWORDS and not s.peek(k).is_word("looks"):
            k += 1
        return k > 1 and s.peek(k).is_word("looks") and s.peek(k + 1).is_word("like")

    def define_pattern(self, s):
        """A <name> looks like <piece>, <piece> ... and <piece>."""
        s.next()
        toks = []
        while not s.at_word("looks"):
            toks.append(s.next())
        s.next()
        s.next()
        self.check_new_name(s, toks, "the name of a pattern")
        name = " ".join(t.low for t in toks)
        plural = pluralize(name)
        for word in (name, plural):
            self.name_is_new(s, word, toks[0])
        self.not_an_adjective(s, toks, "the name of a pattern")
        parts = []
        start = s.i
        pieces = self.pattern_list(s, parts)
        self.end(s)
        ways = self.pattern_ways(pieces)
        if ways > PATTERN_WAYS:
            s.fail_span(f"This pattern is too large to search with: at each character of a text it may have to "
                        f"follow {ways} ways at once, and the most is {PATTERN_WAYS}.",
                        (s.toks[start].col, s.toks[-1].col),
                        hint=self.pattern_size_hint(pieces), teach="pattern_use")
        kind = f"\0match:{self.uid()}"
        K = Kind(kind, plural, s.line, unit=self.unit, word=name)
        K.adjectives = View(lambda word, adj: True)
        K.props = View(lambda word, prop: True)
        for part, type_ in parts:
            K.props[part] = Prop(part, type_, lambda world, found, part=part: found.parts[part], "a pattern")
        self.kinds[kind] = K
        self.member_names.update(part for part, _ in parts)
        program = self.pattern_program(pieces, [], True) + [("match", 2 * len(parts))]
        pattern = Pattern(name, plural, program, pieces, kind, parts, self.unit, self.pattern_words(s, start), ways)
        self.match_kinds[kind] = pattern
        self.patterns[name] = (pattern, False)
        self.patterns[plural] = (pattern, True)
        self.defines("pattern", name, s.line, toks[0].col, toks[-1].end - toks[0].col)
        for part, type_ in parts:
            at = self.part_written(s, part) or (toks[0], toks[-1])
            self.defines("property", part, s.line, at[0].col, at[1].end - at[0].col, of=name, type_=type_)
        self.note(f'"{name}" is a pattern' + (f" with {join_words(part for part, _ in parts)}" if parts else ""))

    @staticmethod
    def part_written(s, part):
        """(first, last) token of the name a pattern gives a part, after "called the"."""
        words, toks = part.split(" "), s.toks
        for k in range(1, len(toks) - len(words) + 1):
            if toks[k - 1].is_word("the") and [tok.low for tok in toks[k:k + len(words)]] == words:
                return toks[k], toks[k + len(words) - 1]
        return None

    @staticmethod
    def pattern_words(s, start):
        """The pieces of a pattern as they were written, without the names given to its parts."""
        text, toks = s.line.text, s.toks
        kept, at, k = [], toks[start].col, start
        while k < len(toks) - 1:
            if toks[k].is_word("called") and toks[k + 1].is_word("the"):
                kept.append(text[at:toks[k - 1].end])
                k += 2
                while toks[k].kind == "WORD" and toks[k].low not in KEYWORDS:
                    k += 1
                if toks[k].is_punct("("):
                    while not toks[k].is_punct(")"):
                        k += 1
                    k += 1
                at = toks[k - 1].end
            else:
                k += 1
        kept.append(text[at:toks[-1].col])
        return "".join(kept).strip()

    def pattern_list(self, s, parts):
        """Pieces matched one after another, listed as a list is: "a, b and c"."""
        pieces = [self.piece(s, parts, False)]
        while s.peek().is_punct(",") or s.at_word("and"):
            if s.eat_punct(","):
                s.eat_word("and")
            else:
                s.next()
            pieces.append(self.piece(s, parts, False))
        return ("seq", pieces)

    def piece(self, s, parts, optional, union=True):
        """A piece of a pattern, perhaps with "called the <name>" and "(number)" after it."""
        node = self.piece_itself(s, parts, optional, union)
        if not s.at_word("called"):
            return node
        if node[0] == "perhaps":
            return ("perhaps", self.named_part(s, parts, True, node[1]))
        return self.named_part(s, parts, optional, node)

    def named_part(self, s, parts, optional, node):
        """'called the <name> [(number)]' after a piece."""
        s.next()
        s.expect_word("the", hint='For example: "some digits called the column (number)".', teach="pattern_form")
        toks = []
        while s.peek().kind == "WORD" and s.peek().low not in KEYWORDS:
            toks.append(s.next())
        if not toks:
            s.fail('After "called the" comes the name of the part.', teach="pattern_form")
        self.check_new_name(s, toks, "the name of a part")
        name = " ".join(t.low for t in toks)
        if any(name == part for part, _ in parts):
            s.fail(f'Two parts are called "{name}".', toks[0], hint="Give each part its own name.",
                   teach="pattern_form")
        type_ = "text"
        if s.eat_punct("("):
            bracket = s.peek()
            if self.bracket_type(s) != "number":
                s.fail('A part is text, or a number written "(number)".', bracket, teach="pattern_form")
            if not self.only_digits(node):
                s.fail(f'"{name}" can be read as a number only if it is made of digits.', bracket,
                       hint='For example: "some digits called the row (number)".', teach="pattern_form")
            type_ = "number"
        self.kind_named(s, name, type_, (toks[0].col, toks[-1].end), "part")
        parts.append((name, opt(type_) if optional else type_))
        return ("part", len(parts) - 1, node)

    @staticmethod
    def only_digits(node):
        return node[0] in ("one", "count") and node[-1]

    def piece_itself(self, s, parts, optional, union):
        tok = s.peek()
        if tok.kind == "STRING":
            s.next()
            text = self.literal_text(s, tok, "A piece of a pattern")
            if not text:
                s.fail('An empty text is no piece of a pattern: leave it out, or write "perhaps" before a piece '
                       "that may be missing.", tok, teach="pattern_form")
            return ("text", text)
        if s.at_words("the", "start") or s.at_words("the", "end"):
            s.next()
            return (s.next().low,)
        if s.at_word("the"):
            s.fail('Inside "looks like", another pattern is named with "a" or "an", never "the".', tok,
                   teach="pattern_form")
        if s.eat_word("perhaps"):
            return ("perhaps", self.piece_itself(s, parts, True, union))
        if s.at_words("one", "of", "the", "characters", "of"):
            for _ in range(5):
                s.next()
            text_tok = s.next()
            text = self.literal_text(s, text_tok, "The characters") if text_tok.kind == "STRING" else ""
            if not text:
                s.fail('After "one of the characters of" comes a quoted text, such as "aeiou".', text_tok,
                       teach="pattern_form")
            return ("one", frozenset(text).__contains__, all(c in "0123456789" for c in text))
        if s.at_words("one", "of"):
            return self.one_of_pieces(s, parts)
        if s.at_words("any", "text"):
            s.next()
            s.next()
            return ("any text",)
        if s.at_words("any", "character"):
            s.next()
            return ("one",) + self.characters(s, False, union)
        if s.eat_word("some"):
            return self.counted(s, union, 1, None, "some")
        if s.at_words("any", "number", "of"):
            for _ in range(3):
                s.next()
            return self.counted(s, union, 0, None, "any number of")
        if s.at_words("at", "least") or s.at_words("at", "most"):
            s.next()
            most = s.next().is_word("most")
            count_tok = s.peek()
            count = self.piece_count(s)
            if most and count == 0:
                s.fail("A piece counted at most 0 times matches nothing: leave it out.", count_tok,
                       teach="pattern_form")
            return self.counted(s, union, 0, count, "at most") if most else self.counted(s, union, count, None, "at least")
        if tok.kind == "NUMBER":
            low = high = self.piece_count(s)
            if s.eat_word("to"):
                high = self.piece_count(s)
                if high < low:
                    s.fail(f"{low} to {high} counts down: write the smaller number first.", tok, teach="pattern_form")
            if high == 0:
                s.fail("A piece counted 0 times matches nothing: leave it out.", tok, teach="pattern_form")
            return self.counted(s, union, low, high, s.line.text[tok.col:s.prev_end(tok.col)])
        if s.at_word("a", "an"):
            s.next()
            found = self.characters(s, False, union)
            if found is not None:
                return ("one",) + found
            singular = [key for key in self.patterns if not self.patterns[key][1]]
            match = self.match_words(s, singular)
            if match:
                for _ in range(match[1]):
                    s.next()
                return ("pattern", self.patterns[match[0]][0])
        self.no_piece(s, tok)

    def no_piece(self, s, tok):
        if tok.kind == "END":
            s.fail('The pattern stops too soon: a piece belongs here.', tok, teach="pattern_form")
        s.fail(f'"{s.line.text[tok.col:tok.end]}" is no piece of a pattern I know.', tok,
               hint='A piece is a quoted text, "a letter", "a digit", "a space", "a character", "some letters", '
                    '"3 digits", "perhaps ...", "one of ...", "any text", "the start", "the end", or another '
                    'pattern with "a" or "an".', teach="pattern_form")

    def piece_count(self, s):
        tok = s.next()
        if tok.kind != "NUMBER" or tok.value.denominator != 1 or tok.value < 0:
            s.fail("A piece is counted with a whole number, such as 3.", tok, teach="pattern_form")
        if tok.value > PATTERN_COUNT:
            s.fail(f"A piece may be counted at most {PATTERN_COUNT:,} times.", tok, teach="pattern_form")
        return int(tok.value)

    def counted(self, s, union, low, high, how):
        one = 1 in (low, high)
        found = self.characters(s, True, union) or (self.characters(s, False, union, bare=True) if one else None)
        if found is None:
            s.fail(f'After "{how}" comes a piece of one character, in the plural, such as "letters", "digits" or '
                   '"spaces".', teach="pattern_form")
        return ("count", found[0], low, high, found[1])

    @staticmethod
    def character_words(s, plural, offset=0):
        """(the words of a piece of one character at the cursor, how many there are), or None."""
        for words in CHARACTERS:
            written = words + "s" if plural else words
            if all(s.peek(offset + k).is_word(w) for k, w in enumerate(written.split(" "))):
                return words, len(written.split(" "))
        return None

    def characters(self, s, plural, union, bare=False):
        """A piece of one character, after its article or its count: (what it matches, whether
        it is a digit). "a character other than <piece>"; "a letter or a digit". `bare`: after
        a count of 1, as in "1 space or line break", where no article follows "or"."""
        found = self.character_words(s, plural)
        if found is None:
            return None
        words, count = found
        for _ in range(count):
            s.next()
        atom = CHARACTERS[words]
        digits = words == "digit"
        if words == "character" and s.at_words("other", "than"):
            s.next()
            s.next()
            tok = s.peek()
            other = self.piece_itself(s, [], False, union)
            if other[0] == "text" and len(other[1]) == 1:
                other = ("one", other[1].__eq__, False)
            if other[0] != "one":
                s.fail('After "other than" comes a piece of one character, such as "a digit" or "one of the '
                       'characters of" a text.', tok, teach="pattern_form")
            atom, digits = (lambda char, other=other[1]: not other(char)), False
        if union and s.at_word("or"):
            article_words = 0 if plural or bare else (1 if s.peek(1).is_word("a", "an") else -1)
            if article_words >= 0 and self.character_words(s, plural, 1 + article_words):
                s.next()
                if article_words:
                    s.next()
                other, other_digits = self.characters(s, plural, union, bare)
                atom, digits = (lambda char, one=atom, other=other: bool(one(char) or other(char))), \
                    digits and other_digits
        return atom, digits

    def one_of_pieces(self, s, parts):
        """one of <piece>, <piece> or <piece>: the first that lets the rest match."""
        start = s.next()
        s.next()
        options = [self.piece_itself(s, parts, True, False)]
        while not s.eat_word("or"):
            if not s.eat_punct(","):
                s.fail('"One of" lists its pieces with commas, and "or" before the last.', start,
                       hint='For example: one of "Mr", "Mrs" or "Ms".', teach="pattern_form")
            options.append(self.piece_itself(s, parts, True, False))
        options.append(self.piece_itself(s, parts, True, False))
        return ("one of", options)

    @staticmethod
    def pattern_size_hint(pieces):
        kinds = set()

        def look(node):
            kinds.add(node[0])
            for piece in node[1] if node[0] in ("seq", "one of") else node[1:2] if node[0] == "perhaps" else ():
                look(piece)
        look(pieces)
        if "one of" in kinds:
            return ('A long "one of" is the usual cause. Split it into a few patterns and look for each, or keep the '
                    "texts in a fact table and look the text up there.")
        if "perhaps" in kinds:
            return 'Many "perhaps" pieces are the usual cause. Write "at most 5 letters" in place of five of them.'
        return 'A large count is the usual cause. Write "some letters" for any number of letters, and check the length apart.'

    def pattern_ways(self, node):
        """The most steps that read a character which a search for these pieces may follow at once.
        The search costs at most this many tests for each character of the text."""
        kind = node[0]
        if kind in ("seq", "one of"):
            return sum(self.pattern_ways(piece) for piece in node[1])
        if kind == "text":
            return text_ways(node[1])
        if kind == "count":
            return node[2] + 1 if node[3] is None else node[3]
        if kind in ("one", "any text"):
            return 1
        if kind in ("start", "end"):
            return 0
        if kind == "perhaps":
            return self.pattern_ways(node[1]) + 3  # a branch costs about as much as three more ways (measured)
        if kind == "pattern":
            return node[1].ways
        return self.pattern_ways(node[2])

    def pattern_program(self, node, steps, capture):
        """Add to `steps` the steps that match a pattern's pieces (runtime.pattern_match). A quoted text is
        compared character by character, and a piece of one character is tested by a test of one character
        the compiler made; so nothing a program writes is ever read as the syntax of a regular expression. With `capture`, the named parts save where they start and end."""
        kind = node[0]
        if kind == "seq":
            for piece in node[1]:
                self.pattern_program(piece, steps, capture)
        elif kind == "text":
            steps.extend(("is", char) for char in node[1])
        elif kind == "one":
            steps.append(("char", node[1]))
        elif kind == "count":
            one, low, high = ("char", node[1]), node[2], node[3]
            steps.extend([one] * low)
            if high is None:
                loop = len(steps)
                steps.extend([("split", loop + 1, loop + 3), one, ("jump", loop)])
            else:
                places = []
                for _ in range(high - low):
                    places.append(len(steps))
                    steps.extend([None, one])
                for at in places:
                    steps[at] = ("split", at + 1, len(steps))
        elif kind == "any text":
            loop = len(steps)
            steps.extend([("split", loop + 3, loop + 1), ("char", CHARACTERS["character"]), ("jump", loop)])
        elif kind in ("start", "end"):
            steps.append((kind,))
        elif kind == "perhaps":
            at = len(steps)
            steps.append(None)
            self.pattern_program(node[1], steps, capture)
            steps[at] = ("split", at + 1, len(steps))
        elif kind == "one of":
            jumps = []
            for option in node[1][:-1]:
                at = len(steps)
                steps.append(None)
                self.pattern_program(option, steps, capture)
                jumps.append(len(steps))
                steps.append(None)
                steps[at] = ("split", at + 1, len(steps))
            self.pattern_program(node[1][-1], steps, capture)
            for at in jumps:
                steps[at] = ("jump", len(steps))
        elif kind == "pattern":
            self.pattern_program(node[1].pieces, steps, False)
        else:
            if capture:
                steps.append(("save", 2 * node[1]))
            self.pattern_program(node[2], steps, capture)
            if capture:
                steps.append(("save", 2 * node[1] + 1))
        return steps

    def define_adjective(self, s):
        s.next()
        K = self.need_kind(s, s.next())
        s.next()  # is
        atok = s.next()
        self.check_new_name(s, [atok], "an adjective")
        self.adjective_is_new(s, atok, K)
        roles = []
        while s.peek().kind == "WORD" and s.peek().low in PREPOSITIONS:
            ptok = s.next()
            if any(role.prep == ptok.low for role in roles):
                s.fail(f'"{ptok.text}" is used twice, so I couldn\'t tell the two apart.', ptok,
                       hint="Give each role its own linking word.", teach="adjective_roles")
            role = self.param(s, ptok.low, stops=PREPOSITIONS | {"when"})
            if role.name in K.fields or role.name in K.props:
                s.fail(f'{cap(article(K.word))} already has a property called "{role.name}", so the role needs '
                       "another name.", ptok, hint="Give the role its own name, with its type in brackets.",
                       teach="adjective_roles")
            roles.append(role)
        s.expect_word("when", hint='For example: "A dragon is ancient when its age is at least 500."',
                      teach="adjective_form")
        start = s.peek().col
        self.scope = self.subject_scope(K.name)
        if roles:
            self.scope = self.role_scope(s, roles, atok)
            for binding in self.scope.names.values():
                binding.focus = False
            if K.word in self.scope.names:
                s.fail(f'There are two things called "{K.word}" here, so "the {K.word}" would be ambiguous.', atok,
                       hint=f'Give the role its own name: "a rival ({K.word})".', teach="ambiguous_name")
            self.scope.names[K.word] = Binding(K.word, K.name, focus=True, slot=K.name)
        # Find out whether it reads only its own thing's stored properties: then a change
        # to one thing can change it only for that thing (World.noting).
        self.rule_for, self.probe = K.name, {"local": True}
        try:
            with self.fresh():
                cond = self.condition(s)
                self.end(s)
        finally:
            self.scope = self.globals
            local = self.probe["local"]
            self.rule_for, self.probe = None, None
        source = s.line.text[start:].rstrip(".").strip()
        test = self.roles_fn(K.name, roles, cond.fn) if roles else self.subject_fn(K.name, cond.fn)
        adj = K.adjectives[atok.low] = Adj(atok.low, test, source, unit=self.unit, line=s.line,
                                           local=local and not roles, mark=self.slot(atok.low, self.unit),
                                           roles=roles or None, sym=cond.sym if not roles else None,
                                           owner_kind=K.name)
        self.propagate_adjective(K, atok.low, adj)
        self.declare("adjective", atok.low, s.line, (atok.col, len(atok.text)), lambda: adj.used, of=K.word)
        self.adjective_names.add(atok.low)

    def propagate_adjective(self, K, word, adj):
        for child_key in K.children:
            child = self.kinds[child_key]
            if word not in child.adjectives:
                child.adjectives[word] = adj
                self.propagate_adjective(child, word, adj)

    def propagate_property(self, K, name, prop):
        for child_key in K.children:
            child = self.kinds[child_key]
            if name not in child.props and name not in child.fields:
                child.props[name] = prop
                self.propagate_property(child, name, prop)

    # A word is never both an adjective and a name ---------------------------
    #
    # An adjective's word may not be the name of a kind, a thing, a variable, a
    # role or a loop's thing, nor the first word of one, whichever comes first:
    # "If Smaug is ancient" must read one way. Properties and verbs are apart:
    # a property is only reached through "'s", "of" or "whose", and a verb by
    # standing first in its sentence.

    def made(self, name, what, line):
        """Remember a name made with a word that an adjective may not then take."""
        self.made_at.setdefault(name.split(" ")[0], []).append((what, name, line, self.unit))

    def kind_named(self, s, name, type_, span, what):
        """Inside a block, a variable or role may have a kind's name only when it holds
        a thing of that kind: "the card" then means a card either way."""
        if name in self.patterns:
            s.fail_span(f'"the {name}" would read as the pattern "{self.patterns[name][0].name}".', span,
                        hint=f"Choose another name for the {what}.", teach="kind_variable")
        noun = self.nouns.get(name)  # only a kind this file may name can be meant
        if noun is None or (not noun[1] and self.is_subkind(base(type_), noun[0])):
            return
        kind = noun[0]
        s.fail_span(f'"the {name}" would read as '
                    f'{"some " + self.kinds[kind].plural if noun[1] else article(self.kinds[kind].word)}, '
                    f"but this {what} holds {self.describe(type_)}.", span,
                    hint=f"Choose another name for the {what}.", teach="kind_variable")

    def adjective_of(self, word):
        """(Adj, Kind) for an adjective with that word, of a kind this file may name and
        that this file may say; or None."""
        for K in self.kinds.values():
            adj = K.adjectives.get(word) if self.kind_visible(K.name) else None
            if adj is not None:
                return adj, K
        return None

    def not_an_adjective(self, s, toks, what, fix=None):
        """Refuse a new name (`toks`) that is, or begins with, an adjective."""
        word = toks[0].low
        found = self.adjective_of(word)
        if found is None:
            return
        adj, K = found
        at = f" ({where(adj.line)})" if adj.line is not None else ""
        if len(toks) == 1:
            s.fail(f'"{toks[0].text}" is already an adjective of {article(K.word)}{at}, so it can\'t also be {what}.',
                   toks[0], hint="Choose another word.", teach="namespaces")
        name = " ".join(t.text for t in toks)
        s.fail_span(f'"{name}" begins with the adjective "{toks[0].text}", so a reader would take "{toks[0].text}" '
                    "as a filter, not as part of a name.", (toks[0].col, toks[-1].end),
                    hint=None if fix else "Choose a name that does not begin with an adjective.", teach="namespaces",
                    fix=fix)

    def adjective_is_free(self, s, atok):
        """Refuse an adjective whose word is a name already, or begins one."""
        found = next(((what, name, line) for what, name, line, unit in self.made_at.get(atok.low, ())
                      if self.can_see(unit, name)), None)  # only names this file may say
        if found is None and atok.low in self.nouns:
            kind, plural = self.nouns[atok.low]
            K_noun = self.kinds[kind]
            if not (K_noun._prescanned and K_noun.unit is self.unit and K_noun.line.number > s.line.number):
                found = ("the plural of a kind" if plural else "a kind", atok.low, K_noun.line)
        if found is None:
            return
        what, name, line = found
        at = f" ({where(line)})" if line is not None else ""
        if name == atok.low:
            message = f'"{atok.text}" is already {what}{at}, so it can\'t also be an adjective.'
        else:
            message = f'"{atok.text}" begins the name of {what}, "{name}"{at}, so it can\'t also be an adjective.'
        s.fail(message, atok, hint="Choose another word for the adjective.", teach="namespaces")

    def adjective_is_new(self, s, atok, K):
        self.adjective_is_free(s, atok)
        earlier = K.adjectives.clash(atok.low, self.unit)
        if earlier is not None:
            if not self.can_see(earlier.unit, atok.low):
                self.refuse_clash(s, atok, atok.low, f"an adjective of {article(K.word)}", earlier.unit)
            s.fail(f'"{atok.text}" is already defined for {article(K.word)}{self.elsewhere(earlier.unit)}.', atok,
                   hint="An adjective is defined once for each kind: change the first definition, or choose "
                        "another word.", teach="taken")

    def define_stored_adjective(self, s):
        """A | An <kind> can be <adjective>.  A yes-or-no fact, changed with "Now"."""
        s.next()
        K = self.need_kind(s, s.next())
        if K.is_record:
            s.fail(f'{cap(article(K.word))} is an immutable record and cannot have stored "can be" adjectives.',
                   s.toks[s.i - 1], hint='Give it a "(yes or no)" field or a worked-out "when" adjective instead.',
                   teach="adjective_form")
        s.next()  # can
        s.expect_word("be", hint=f'For example: "{article(K.word).capitalize()} can be done."', teach="adjective_form")
        atok = s.next()
        self.check_new_name(s, [atok], "an adjective")
        self.adjective_is_new(s, atok, K)
        if s.peek().kind == "WORD" and s.peek().low in PREPOSITIONS:
            s.fail(f'"{atok.text} {s.peek().text} ..." takes a role, so it is worked out each time and can\'t be '
                   "stored.", s.peek(), hint=f'Say when it holds: "{cap(article(K.word))} is {atok.text} '
                                             f'{s.peek().text} ... when ...".', teach="adjective_roles")
        self.end(s)
        name = atok.low
        source = f'stored for each {K.word}, set with "Now"'
        mark = self.slot(name, self.unit)  # what Thing.marks holds: another file may have its own "name"
        adj = K.adjectives[name] = Adj(name, lambda world, thing: mark in thing.marks, source, stored=True,
                                     unit=self.unit, line=s.line, mark=mark)
        self.propagate_adjective(K, name, adj)
        self.declare("adjective", name, s.line, (atok.col, len(atok.text)), lambda: adj.used, of=K.word)
        self.adjective_names.add(name)

    def define_rule(self, s):
        s.next()
        K = self.need_kind(s, s.next())
        if K.is_record:
            s.fail(f'{cap(article(K.word))} is an immutable record; never/always rules belong on kinds of things.',
                   s.toks[s.i - 1], teach="rule_form")
        s.next()  # 's
        match = self.match_member(s, K.name)
        if not match:
            self.no_member(s, K.name)
        if match[0] not in K.fields:
            s.fail(f'A never/always rule has to be about a stored property, and "{match[0]}" is worked out or fixed.',
                   teach="rule_form")
        self.scope = self.subject_scope(K.name)
        try:
            with self.fresh():
                kind = K.name
                subject = Expr(kind, lambda env: env.get(kind))
                subject.span = (s.peek().col, s.peek().col)
                subject.key = ("var", kind)
                subject.sym = SVar(kind, K.word, kind)
                left = self.member(s, subject, match)
                s.expect_word("is", teach="rule_form")
                mode = s.next()
                if not mode.is_word("never", "always"):
                    if mode.kind == "WORD" and len(close_words(mode.text, ["never", "always"])) == 1:
                        right = close_words(mode.text, ["never", "always"])[0]
                        s.fail(f'I don\'t know the word "{mode.text}". Did you mean "{right}"?', mode,
                               teach="rule_form", category="spelling", fix=s.replace(mode, right))
                    s.fail('After "is" in a rule comes "never" or "always".', mode,
                           hint='For example: "A knight\'s purse is never less than $0."', teach="rule_form")
                # A rule about an "if any" property holds whenever the property is nothing,
                # unless the rule is about being nothing.
                maybe = is_opt(left.type) and not s.at_word("nothing") and not s.at_words("not", "nothing")
                if maybe:
                    left.type = base(left.type)
                self.rule_for = kind
                try:
                    cond_expr = self.tail(s, left)
                    cond = cond_expr.fn
                finally:
                    self.rule_for = None
                self.end(s)
        finally:
            self.scope = self.globals
        holds = cond if mode.low == "always" else (lambda env: not cond(env))
        rule_sym = cond_expr.sym if mode.low == "always" else (SNot(cond_expr.sym) if cond_expr.sym is not None else None)
        if maybe:
            value, test = left.fn, holds
            holds = lambda env: value(env) is None or test(env)  # noqa: E731
            rule_sym = None
        rule_props = self._collect_rule_props(rule_sym, K.name, match[0])
        rule = Rule(self.subject_fn(K.name, holds), s.line.text.strip(), prop=match[0], sym=rule_sym,
                    owner_kind=K.name, props=rule_props, line=s.line)
        K.rules.append(rule)

        def step(env):
            """The rule holds from here on: the things there are already must keep it."""
            world = env.world
            for thing in world.things.get(kind, ()):
                if not thing.removed and not rule.fn(world, thing):
                    raise EnglishError(
                        f'{thing.name} already breaks this rule, so it can\'t be stated here.', stage="run",
                        hint=f"({thing.name}'s {match[0]} is {fmt(thing.fields[match[0]], K.fields[match[0]])}.)\n"
                             "Change it before this sentence, or state the rule before the thing is made.",
                        teach="rule_broken")
            world.rules.setdefault(kind, []).append(rule)
        step.sym = SNoop()
        return step

    def _collect_rule_props(self, sym, kind_name, primary_prop):
        found = [primary_prop]
        seen = {primary_prop}

        def walk(node):
            if node is None:
                return
            if isinstance(node, SField):
                if isinstance(node.target, SVar) and node.target.slot == kind_name and node.prop not in seen:
                    seen.add(node.prop)
                    found.append(node.prop)
                walk(node.target)
            elif isinstance(node, (SBin, SCmp, SMinMax, SOrElse)):
                walk(node.left)
                walk(node.right)
            elif isinstance(node, (SNeg, SAbs, SNot)):
                walk(node.inner)
            elif isinstance(node, (SIsNone, SIsKind, SAdj)):
                walk(node.target)
            elif isinstance(node, SWhether):
                walk(node.cond)
            elif isinstance(node, SBetween):
                walk(node.val)
                walk(node.lo)
                walk(node.hi)
            elif isinstance(node, SIn):
                walk(node.val)
                for o in node.options:
                    walk(o)
            elif isinstance(node, SBool):
                for p in node.parts:
                    walk(p)

        walk(sym)
        return tuple(found)

    def rule_refuses(self, s, span, what, hint=None):
        """Inside a rule: refuse a value the rule may not depend on (see define_rule).
        Inside an adjective's definition (self.probe): note that the adjective reads
        more than its own thing's stored properties, and go on."""
        if self.rule_for is not None and self.probe is not None:
            self.probe["local"] = False
        elif self.rule_for is not None:
            s.fail_span(f"A rule may not depend on {what}: that can change without the rule being checked.", span,
                        hint=hint, teach="rule_reads")

    def define_property(self, s):
        s.next()  # the
        toks = []
        while s.peek().kind == "WORD" and not s.at_word("of"):
            toks.append(s.next())
        if not toks or not s.at_word("of") or not s.peek(1).is_word("a", "an"):
            s.fail(
                "A sentence starts with a verb, or with a definition.", s.toks[0],
                hint='To define a worked-out property: "The interest of a dragon is 5% of its hoard."',
                teach="verb_first",
            )
        s.next()
        s.next()
        K = self.need_kind(s, s.next())
        self.check_new_name(s, toks, "a property name")
        name = " ".join(t.low for t in toks)
        earlier = K.props.clash(name, self.unit)
        if earlier is not None and name not in K.fields and not self.can_see(earlier.unit, name):
            self.refuse_clash(s, toks[0], name, f"a property of {article(K.word)}", earlier.unit)
        if name in K.fields or earlier is not None:
            unit = earlier.unit if earlier is not None else K.unit
            s.fail(f'{article(K.word).capitalize()} already has "{name}"{self.elsewhere(unit)}.', toks[0],
                   hint="Choose another name for the worked-out property.", teach="taken")
        if name in self.workouts:
            w_existing = self.workouts[name]
            if not (w_existing._prescanned and w_existing.unit is self.unit and w_existing.line.number > s.line.number):
                s.fail(f'"{name}" is already something that is worked out{self.elsewhere(w_existing.unit)}, '
                       'so a property can\'t share its name.', toks[0], teach="taken")
        s.expect_word("is", teach="property_form")
        start = s.peek().col
        self.scope = self.subject_scope(K.name)
        try:
            with self.fresh():
                value = self.expr(s)
                self.end(s)
        finally:
            self.scope = self.globals
        if value.type == "nothing":
            s.fail_span("A property that is always nothing has no use.", value.span, teach="property_form")
        source = s.line.text[start:].rstrip(".").strip()
        prop = K.props[name] = Prop(name, value.type, self.subject_fn(K.name, value.fn), source, unit=self.unit,
                                    sym=value.sym, owner_kind=K.name)
        self.propagate_property(K, name, prop)
        self.defines("worked-out property", name, s.line, toks[0].col, toks[-1].end - toks[0].col, of=K.word,
                     type_=value.type)
        self.member_names.add(name)

    def param(self, s, prep, stops=PREPOSITIONS):
        teach = "verb_form" if stops is PREPOSITIONS else "workout_form"
        if not s.eat_word("a", "an"):
            tok = s.peek()
            if tok.kind == "WORD" and tok.low in self.nouns and not self.nouns[tok.low][1]:  # "To feed dragon:"
                s.fail(f'A role takes an article: "{article(tok.text)}".', tok, teach="article",
                       fix=swap(s.line, tok.col, tok.col, article(tok.text)[:-len(tok.text)]))
            after = f'After "{prep}"' if prep else "Here"
            s.fail(f'{after} comes what the verb works on, with "a" or "an", such as "a dragon".', teach=teach)
        toks = []
        while s.peek().kind == "WORD" and s.peek().low not in stops:
            toks.append(s.next())
        if not toks:
            s.fail('This needs a name here, after "a" or "an".', teach=teach)
        name = " ".join(t.low for t in toks)
        if s.eat_punct("("):
            self.check_new_name(s, toks, "a name")
            type_ = self.bracket_type(s)
        elif self.kind_word(name) is not None:
            type_ = self.kind_word(name)
        else:
            self.hidden_word(s, toks[0])
            if len(toks) == 1:
                self.misspelt(s, toks[0], self.visible_kinds(), "unknown_kind")
            s.fail(
                f"What is {article(name)}?", toks[0],
                hint=f'Describe that kind first, or give this a type: "{article(name)} (money)".\n'
                     + self.kinds_hint(name), teach="unknown_kind",
            )
        by_kind = not s.toks[s.i - 1].is_punct(")")  # "a dragon", not "a victim (dragon)"
        return Param(name, type_, prep, (toks[0].col, toks[-1].end - toks[0].col), by_kind=by_kind)

    def role_scope(self, s, params, at):
        scope = Scope(self.globals)
        for p in params:
            if p.name in scope.names:
                s.fail(
                    f'There are two things called "{p.name}" here, so "the {p.name}" would be ambiguous.', at,
                    hint=f'Give them their own names: "a first one ({p.type})" and "a second one ({p.type})".',
                    teach="ambiguous_name",
                )
            if self.globals.find(p.name) or p.name in self.workouts:
                s.fail(f'"{p.name}" already means something at the top level.', at,
                       hint=f'Give the role another name, with its type in brackets: "a new one ({p.type})".',
                       teach="taken")
            span = (p.at[0], p.at[0] + p.at[1])
            words = [t for t in s.toks if span[0] <= t.col < span[1] and t.kind == "WORD"]
            if words:
                self.not_an_adjective(s, words, "the name of a role")
            self.kind_named(s, p.name, p.type, span, "role")
            self.made(p.name, "a role", s.line)
            binding = scope.names[p.name] = Binding(p.name, p.type, focus=p.type in self.kinds)
            self.declare("role", p.name, s.line, p.at, lambda b=binding: b.reads > 0, type_=p.type,
                         by_kind=p.by_kind, span=block_span(s.line.children) or (s.line.number, s.line.number))
        return scope

    def name_is_new(self, s, name, tok, local=False, hint=None, shared_as=None):
        """Refuse a name for a thing, a variable, a worked-out value or a kind's plural
        that already means something. A variable of a block need only be new where it
        is. A top-level name must be new among the names this file may say, and, if
        this file shares it, among the names every file shares (name_clash)."""
        if local:
            taken = self.scope.find(name) or name in self.names or name in self.workouts
            if taken:
                s.fail(f'"{name}" already means something here.', tok, hint=hint, teach="taken")
            return
        found = self.name_clash(name, shared_as or name)
        if found is None:
            found = self.scope.find(name)  # a role or a variable of the block around
            if found is None:
                return
            s.fail(f'"{name}" already means something here.', tok, hint=hint, teach="taken")
        what, owner = found
        self.refuse_clash(s, tok, name, what, owner, hint)

    def name_clash(self, name, shared_as=None):
        """(what it is, the file that made it) for a meaning of `name`, among kinds,
        things, variables and worked-out values, that a new top-level name made in
        the file being compiled would collide with: one this file may say, or, if
        this file shares the new name, one that another file shares. Or None."""
        unit = self.unit
        b = self.globals.find(name)
        if b is not None and b.unit is not None:
            return "a variable", b.unit
        aliased_owners = set(unit.aliases.values()) if unit is not None else set()
        if not unit.aliased and unit.shares_name(shared_as or name):
            for b in self.globals.names.values():
                if b.name == name and b.unit is not None and b.unit is not unit and b.unit not in aliased_owners and not b.unit.aliased and b.unit.shares_name(name):
                    return "a variable", b.unit
        for view, what in ((self.names, "a thing"), (self.workouts, "a worked-out value"), (self.nouns, "a kind"),
                           (self.choice_words, "a choice"), (self.fact_tables, "a fact table"),
                           (self.patterns, "a pattern")):
            found = view.clash(name, unit, shared_as)
            if found is not None:
                if view is self.nouns:
                    return ("the plural of a kind" if found[1] else "a kind"), self.kinds[found[0]].unit
                if view is self.patterns:
                    return what, found[0].unit
                return what, found.unit
        return None

    def refuse_clash(self, s, tok, name, what, owner, hint=None):
        """Refuse a new name that collides with `what`, made in `owner`."""
        if owner is None or owner is self.unit or self.can_see(owner, name):
            if owner is not None and owner is not self.unit:
                hint = hint or ("In one file, each name has one meaning: the names it makes, and those shared by "
                                "the chapters it uses.")
            s.fail(f'"{name}" already means something{self.elsewhere(owner)}.', tok, hint=hint, teach="taken")
        s.fail(f'"{name}" is also shared by {owner.title}, as {what}, and a name that files share means one thing '
               "in the whole program.", tok,
               hint=f'Choose another name, or keep this one to this file by leaving it out of "This chapter shares ...".',
               teach="taken")

    def define_procedure(self, s, outside=False):
        """To <verb> ... [, giving (<type>)]:  with a block, or, in a library, "... is done by the library."."""
        s.next()  # to
        if s.at_words("work", "out", "the"):
            return self.define_workout(s, outside)
        vtoks = self.verb_words(s)
        vtok = vtoks[0]
        verb = " ".join(t.low for t in vtoks)
        earlier = self.procs.clash(verb, self.unit)
        prescanned = None
        if earlier is not None:
            for shape in earlier.shapes:
                if shape._prescanned and shape.line is s.line:
                    prescanned = shape
                    break
            if prescanned is None:
                if not self.can_see(earlier.unit, verb):
                    self.refuse_clash(s, vtok, verb, "a verb", earlier.unit)
                if earlier.unit is not self.unit or outside:
                    s.fail(f'I already know how to "{verb}" ({where(earlier.line)}).', vtok,
                           hint="A verb is taught once in a file: change the first definition, or choose another verb.",
                           teach="taken")
        params = []
        if s.at_word("a", "an"):
            params.append(self.param(s, None))
        return_type = None
        while not s.at_end():
            if s.peek().is_punct(",") and s.peek(1).is_word("giving"):
                s.next()
                s.next()
                if not s.eat_punct("("):
                    s.fail('After ", giving" comes the returned type in brackets, such as ", giving (number):".',
                           s.peek(), teach="verb_form")
                return_type = self.bracket_type(s)
                self.end(s)
                break
            ptok = s.next()
            if ptok.kind != "WORD" or ptok.low not in PREPOSITIONS:
                self.misspelt(s, ptok, sorted(PREPOSITIONS), "verb_form")
                s.fail(
                    "This needs a linking word here, such as \"to\" or \"against\", to join the next role to the verb.",
                    ptok, hint="Linking words: " + ", ".join(sorted(PREPOSITIONS)) + ".", teach="verb_form",
                )
            if any(p.prep == ptok.low for p in params):
                s.fail(f'"{ptok.text}" is used twice, so I couldn\'t tell the two apart.', ptok,
                       hint="Give each role its own linking word.", teach="verb_form")
            params.append(self.param(s, ptok.low))
        scope = self.role_scope(s, params, vtok)
        if self.uses_web() and verb == "send" and any(p.prep == "to" for p in params):
            s.fail('This file uses the web library, whose "Send <value> to <address>" clashes with a verb "send" '
                   'that has a "to" role.', vtok,
                   hint='Rename the verb, change its linking word, or move it to a chapter that does not use the web library.',
                   teach="taken")
        if prescanned is not None:
            proc = prescanned
            proc.params = params
            proc.return_type = return_type
            proc._prescanned = False
        else:
            proc = Proc(verb, params, s.line, unit=self.unit, return_type=return_type)
            if earlier is not None:
                same = next((shape for shape in earlier.shapes if not shape._prescanned and shape.prepositions() == proc.prepositions()), None)
                if same is not None and [p.type for p in same.params] == [p.type for p in proc.params]:
                    s.fail(f'I already know how to "{verb}" ({where(same.line)}).', vtok,
                           hint="A verb is taught once: change the first definition, or choose another verb.",
                           teach="taken")
                if same is not None:
                    s.fail(f'"{verb}" was already taught with the same linking words ({where(same.line)}: '
                           f'"{same.usage()}"), so a sentence using it could only be told from this one by its values.',
                           vtok, hint="Give this shape another linking word, or choose another verb: which verb a "
                                      "sentence uses must never depend on what its values are.", teach="verb_shapes")
                earlier.shapes.append(proc)
                proc.shapes = earlier.shapes
            else:
                self.procs[verb] = proc
        self.declare("verb", verb, s.line, (vtok.col, vtoks[-1].end - vtok.col), lambda: proc.used,
                     roles=[(p.prep, p.name, p.type) for p in params])
        proc.effects = Effects(scope)
        if outside:
            step = self.outside_verb(s, proc)
            if self.reactive:  # the library's Python code may change things
                step = self.watched(step, None)
            proc.body = [step]
            proc.effects.changes.append((("library", self.library[0]), "set", s.line))
            return
        with self.fresh(verb=proc), self.recording(proc.effects):
            rest = self.parse_contracts(s.line.children, scope, proc, is_workout=False)
            proc.body = self.block(rest, scope)
            proc.sym_body = tuple(getattr(st, "sym", None) for st in proc.body)
        if proc.return_type is not None and not self.answers(proc.body):
            raise EnglishError(
                "Not every path through this verb reaches an answer.",
                s.line, s.toks[0].col, len(s.line.text.strip()),
                hint='Finish every path with "The answer is ...".', teach="answer_paths",
            )

    def verb_words(self, s):
        """The words of a verb being taught: every word after "To" up to the first "a", "an",
        linking word or colon, perhaps going on with "the" and the words that name what it does."""
        toks, the = [s.next()], None
        while s.peek().kind == "WORD" and not s.at_word("a", "an") and s.peek().low not in PREPOSITIONS:
            tok = s.peek()
            if tok.low == "the":
                if the is not None:
                    s.fail('A verb names what it does with "the" once.', tok, teach="verb_words")
                the = tok
            elif the is None and tok.low in self.nouns and not self.nouns[tok.low][1]:
                self.param(s, None)  # "To feed dragon:" is refused there, with the article
            elif the is not None and (tok.low == "of" or s.peek(1).kind == "POS"):
                s.fail("The words of a verb are plain words, without \"of\" or \"'s\", because \"the moves of ...\" "
                       "and \"the rival's ...\" are values.", tok,
                       hint='For example: "To show the moves for a fighter:".', teach="verb_words")
            toks.append(s.next())
        if the is toks[-1]:
            s.fail('After "the" come the words that name what the verb does, as in "To draw the battle screen:".',
                   the, teach="verb_words")
        self.check_new_name(s, [t for t in toks if t is not the], "a verb")
        return toks

    def verbs_ahead(self, s):
        """Every verb whose words start the sentence, longest first: (its words, how many)."""
        found = []
        words = []
        while len(words) < MATCH_WORDS and s.peek(len(words)).kind == "WORD":
            words.append(s.peek(len(words)).low)
            key = " ".join(words)
            if key in self.procs:
                found.insert(0, (key, len(words)))
        return found

    @staticmethod
    def one_question(line):
        """Is this "To work out the ... (<type>) ..., ask the model <text>." or "..., judge <text>.":
        a worked-out value that is one question to a model (section 9.3)? A heading has no comma
        outside brackets, so the comma, with "ask the model" or "judge" after it, tells it apart."""
        toks = line.tokens
        if not (len(toks) > 4 and toks[0].is_word("to") and toks[1].is_word("work") and toks[2].is_word("out")
                and toks[3].is_word("the")):
            return False
        depth = 0
        for k, tok in enumerate(toks):
            if tok.is_punct("("):
                depth += 1
            elif tok.is_punct(")"):
                depth -= 1
            elif tok.is_punct(",") and depth == 0:
                rest = toks[k + 1:k + 4]
                return (len(rest) == 3 and rest[0].is_word("ask") and rest[1].is_word("the")
                        and rest[2].is_word("model")) or (bool(rest) and rest[0].is_word("judge", "grade"))
        return False

    def question_body(self, s, w, scope):
        """The rest of "To work out ..., ask the model <text>." or "..., judge <text>.": the one
        step of the value, which gives the answer. The roles are what the question is about:
        one role is handed over as "about" hands it over; several as "<role>: <value>" lines."""
        s.expect_punct(",")
        scale = s.at_word("grade")
        judging = bool(s.eat_word("judge", "grade"))
        if not judging:
            for _ in range(3):  # ask the model
                s.next()
        usage = ('For example: "To work out the gist (text) of a letter (text), ask the model "Say what this '
                 'letter wants, in one line."."')
        saved = self.scope
        self.scope = scope
        try:
            with self.fresh():
                question = self.question_text(s, usage)
        finally:
            self.scope = saved
        self.end(s)
        params, type_, cset, shape = w.params, w.type, None, None
        for p in params:  # every role is handed over as what the question is about, so each is used
            scope.names[p.name].reads += 1
        if judging:
            if not params:
                s.fail("A judgement is always about something: give the value a role for it to be about.", s.toks[0],
                       hint='For example: "To work out the team (team) for a ticket, judge "Which team?"."',
                       teach="judge_form")
            if type_ in self.choice_sets:
                cset = self.choice_sets[type_]
            elif scale:
                s.fail(f'A grade is one of a set of choices, but "the {w.name}" is {self.describe(type_)}.',
                       s.toks[0], teach="judge_form")
            elif type_ != "percent":
                s.fail(f'A judgement is a chance (percent) or a verdict (a set of choices), but "the {w.name}" is '
                       f"{self.describe(type_)}.", s.toks[0], teach="judge_form")
        else:
            shape = self.reply_shape(type_)
            if shape is None:
                s.fail(f"I can't ask a model for {self.describe(base(type_))}.", s.toks[0],
                       hint="A reply can be text, a number, money, a percentage, yes or no, one of a set of choices, "
                            "or a list of text, numbers, money or percentages.", teach="model_form")
        if len(params) == 1:
            p = params[0]
            if p.type in self.kinds and not self.kinds[p.type].is_record:
                K = self.kinds[p.type]
                word, fields = K.word, list(K.fields.items())

                def state(env, name=p.name):
                    return thing_state(env.get(name), word, fields)
            elif p.type in self.kinds and self.kinds[p.type].is_record:
                word = self.kinds[p.type].word
                def state(env, name=p.name, type_=p.type, word=word):
                    return value_state(env.get(name), type_, word)
            else:
                def state(env, name=p.name, type_=p.type):
                    return said(env.get(name), type_)
        elif params:
            def state(env):
                return "\n".join(f"{p.name}: {said(env.get(p.name), p.type)}" for p in params)
        else:
            state = None
        qf = question.fn
        self.note(f'"the {w.name}" is worked out by {"a judge" if judging else "a model"}')

        def step(env):
            world = env.world
            if (world.judge is None and world.judges is None) if judging else world.model is None:
                raise no_model()
            about = state(env) if state is not None else None
            if judging:
                raise _Answer(ask_judge(world, qf(env), about, cset, scale)[0])
            raise _Answer(ask_model(world, qf(env), about, shape))
        return step

    def define_workout(self, s, outside=False):
        """To work out the <name> (<type>) [<preposition> a <role>]... :"""
        for _ in range(3):  # work out the
            s.next()
        toks = []
        while s.peek().kind == "WORD" and s.peek().low not in ROLE_WORDS:
            toks.append(s.next())
        if not toks:
            s.fail('After "To work out the" comes the name of what is worked out.', teach="workout_form")
        self.check_new_name(s, toks, "a name")
        name = " ".join(t.low for t in toks)
        earlier = self.workouts.clash(name, self.unit)
        prescanned = None
        if earlier is not None:
            if earlier._prescanned and earlier.line is s.line:
                prescanned = earlier
            else:
                if not self.can_see(earlier.unit, name):
                    self.refuse_clash(s, toks[0], name, "a worked-out value", earlier.unit)
                s.fail(f'I already know how to work out "the {name}" ({where(earlier.line)}).', toks[0],
                       hint="A value is taught once: change the first definition, or choose another name.", teach="taken")
        if name in self.member_names:
            s.fail(f'"{name}" is already a property, so something worked out can\'t share its name.', toks[0],
                   teach="taken")
        if prescanned is None:
            self.name_is_new(s, name, toks[0])
        if not s.eat_punct("("):
            s.fail(
                f'What sort of value is "the {name}"?', toks[0],
                hint=f'Say so in brackets: "To work out the {name} (money) ...".', teach="workout_form",
            )
        type_ = self.bracket_type(s)
        params = []
        asks = self.one_question(s.line)
        while not s.at_end():
            if asks and s.peek().is_punct(","):
                break
            ptok = s.next()
            if ptok.kind != "WORD" or ptok.low not in ROLE_WORDS:
                self.misspelt(s, ptok, sorted(ROLE_WORDS), "workout_form")
                s.fail(
                    'This needs a linking word here, such as "of" or "for", to say what it is worked out from.',
                    ptok, teach="workout_form",
                )
            if any(p.prep == ptok.low for p in params):
                s.fail(f'"{ptok.text}" is used twice, so I couldn\'t tell the two apart.', ptok,
                       hint="Give each role its own linking word.", teach="workout_form")
            params.append(self.param(s, ptok.low, ROLE_WORDS))
        scope = self.role_scope(s, params, toks[0])
        if prescanned is not None:
            w = prescanned
            w.type = type_
            w.params = params
            w._prescanned = False
        else:
            w = Workout(name, type_, params, s.line, unit=self.unit)
            self.workouts[name] = w
        self.declare("value", name, s.line, (toks[0].col, toks[-1].end - toks[0].col), lambda: w.used,
                     type_=type_, roles=[(p.prep, p.name, p.type) for p in params])
        if outside:
            w.body = [self.outside_value(s, w)]
            return
        if asks:
            w.asks = True
            w.body = [self.question_body(s, w, scope)]
            return
        w.effects = Effects(scope)
        with self.fresh(workout=w), self.recording(w.effects):
            rest = self.parse_contracts(s.line.children, scope, w, is_workout=True)
            w.body = self.block(rest, scope)
            w.sym_body = tuple(getattr(st, "sym", None) for st in w.body)
        if not self.answers(w.body):
            raise EnglishError(
                "Not every path through this block reaches an answer.",
                s.line, s.toks[0].col, len(s.line.text.strip()),
                hint='Finish the block with "The answer is ...".', teach="answer_paths",
            )

    # reactions ----------------------------------------------------------

    def keep_list_ahead(self, s):
        if not s.peek(1).is_word("a", "an"):
            return False
        has_for_each = any(
            s.toks[i].is_word("for") and i + 1 < len(s.toks) - 1 and s.toks[i + 1].is_word("each")
            for i in range(2, len(s.toks) - 1)
        )
        if has_for_each and "keep" in self.procs:
            s.fail('This could be the verb "keep" of this program, or a sentence that keeps a list of things.',
                   s.toks[0], hint='Rename the verb "keep", so that each sentence reads one way.',
                   teach="ambiguous_name")
        return has_for_each

    def keep_ahead(self, s):
        if s.peek(1).is_word("each"):
            form = True
        else:
            match = None
            if self.comp_stack:
                match = self.match_words(s, self.comp_stack[-1][2], 1)
            if not match:
                match = self.match_words(s, self.names, 1)
            if match:
                after = s.peek(1 + match[1])
                form = (after.kind == "POS" and any(t.is_word("as") for t in s.toks)) or (
                    after.kind == "WORD" and any(t.is_word("when") for t in s.toks)
                )
            else:
                form = False
        if form and "keep" in self.procs:
            s.fail('This could be the verb "keep" of this program, or a sentence that keeps a value in step with '
                   "\"Keep ... as ...\".", s.toks[0], hint='Rename the verb "keep", so that each sentence reads '
                   "one way.", teach="ambiguous_name")
        return form

    def define_keep(self, s):
        start = s.next()
        usage = "For example: \"Keep each card's line as its wording.\" or \"Keep each card open when ...\"."
        if not self.reactive:
            raise EnglishError("This sentence was not expected by the compiler.", s.line, start.col, len(start.text))
        line, thing_slot, part_slot, each = s.line, None, None, bool(s.eat_word("each"))
        if each:
            if self.comp_stack:
                s.fail('Inside "Inside each ...", keep a named part rather than "each <kind>".', start, teach="keep_form")
            K = self.need_kind(s, s.next())
            if K.is_record:
                s.fail(f'"{K.word}" is a record, and records never change, so they can\'t be kept.', start, teach="keep_form")
        else:
            comp_match = self.match_words(s, self.comp_stack[-1][2]) if self.comp_stack else None
            if comp_match:
                key, count = comp_match
                for _ in range(count):
                    s.next()
                shown, kind_name, part_slot = self.comp_stack[-1][2][key]
                K = self.kinds[kind_name]
            else:
                key, count = self.match_words(s, self.names)
                for _ in range(count):
                    s.next()
                entry = self.names[key]
                K, thing_slot, shown = self.kinds[entry[1]], entry.slot, entry[0]
        if s.peek().kind != "POS":
            return self.keep_adjective(s, K, line, thing_slot=thing_slot, part_slot=part_slot)
        s.next()
        match = self.match_member(s, K.name)
        if not match:
            self.no_member(s, K.name)
        fname = match[0]
        ftok = s.peek()
        for _ in range(match[1]):
            s.next()
        if fname not in K.fields:
            s.fail(f'Only a stored property can be kept, and "{fname}" is worked out or fixed.', ftok,
                   hint="A worked-out property is already worked out each time it is read.", teach="keep_form")
        if part_slot is not None:
            comp_kept = self.comp_stack[-1][3]
            earlier = K.kept.get(fname) or comp_kept.get((part_slot, fname))
        else:
            earlier = K.kept.get(fname) or (self.kept_things.get((thing_slot, fname)) if thing_slot else None)
        if earlier is not None:
            s.fail(f'"{fname}" is already kept ({where(earlier)}).', ftok, hint="A value is kept by one sentence.",
                   teach="kept")
        s.expect_word("as", hint=usage, teach="keep_form")
        scope = self.comp_stack[-1][1] if part_slot is not None else (self.subject_scope(K.name) if each else self.globals)
        saved = self.scope
        self.scope = scope
        try:
            with self.fresh():
                value = self.whole_value(s, K.fields[fname])
                self.end(s)
        finally:
            self.scope = saved
        want = K.fields[fname]
        if not self.fits(value.type, want):
            if base(value.type) == base(want):
                self.need(s, value)
            s.fail_span(f"{cap(article(K.word))}'s {fname} is {self.describe(want)}, but {value.text} is "
                        f"{self.describe(value.type)}.", value.span, teach="fit")
        if part_slot is not None:
            self.comp_stack[-1][3][(part_slot, fname)] = line
        elif each:
            K.kept[fname] = line
        else:
            self.kept_things[(thing_slot, fname)] = line
        self.has_keeps_or_settled = True
        self.keep_and_settled_changes.append(("field", K.name, fname, None))
        if part_slot is None:
            self.keepers_sym.append((K.name, fname, thing_slot, value.sym, want, value.text, line))
        vf, kind, rules_of = value.fn, K.name, K.name
        ftype = want

        def set_one(world, thing, env, bucket):
            new = vf(env)
            old = thing.fields[fname]
            if (old is new) if isinstance(new, Thing) or isinstance(old, Thing) else (old == new):
                return
            if isinstance(new, Thing):
                alive(new)
            thing.fields[fname] = new
            for rule in world.rules_for(rules_of):
                if not rule.fn(world, thing):
                    thing.fields[fname] = old
                    raise EnglishError(f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       hint=f"({thing.name}'s {fname} is kept as {fmt(new, ftype)}.)",
                                       teach="rule_broken")
            if world.indexes:
                world.changed_field(thing, fname, old)
            bucket.append(f"{thing.name}'s {fname}")

        if part_slot is not None:
            comp_kind = self.comp_stack[-1][0].name

            def step(env):
                inst = env.get(comp_kind)
                part = env.get(part_slot)
                bucket = []

                def run_one(inner_env):
                    if inst.removed or part.removed:
                        return
                    set_one(inner_env.world, part, inner_env, bucket)

                watched = self.watched(run_one, line)

                def keeper(world):
                    if inst.removed or part.removed:
                        return []
                    bucket.clear()
                    watched(env)
                    return list(bucket)

                keeper.owner_id = id(inst)
                env.world.keepers.append((line, keeper))
                env.world.changed = True
            step.sym = SNoop()
            return step

        changes = []

        def apply(env):
            world = env.world
            if each:
                for thing in list(world.things.get(kind, ())):
                    if not thing.removed:
                        inner = Env(env)
                        inner.vars[kind] = thing
                        set_one(world, thing, inner, changes)
            else:
                thing = world.named.get(thing_slot)
                if thing is not None and not thing.removed:
                    set_one(world, thing, env, changes)
        return self.keeper_step(line, apply, changes)

    def keep_adjective(self, s, K, line, thing_slot=None, part_slot=None):
        atok = s.next()
        adj = K.adjectives.get(atok.low) if atok.kind == "WORD" else None
        if adj is None:
            self.unknown_adjective(s, atok, K.name)
        if not adj.stored:
            s.fail(f'"{atok.text}" is worked out from "{adj.source}" already, so it can\'t be kept as well.', atok,
                   hint=f'Keep an adjective made with "can be": "{cap(article(K.word))} can be {atok.text}."',
                   teach="keep_form")
        if part_slot is not None:
            earlier = K.kept.get(("adjective", adj.name)) or self.comp_stack[-1][3].get((part_slot, ("adjective", adj.name)))
        else:
            earlier = K.kept.get(("adjective", adj.name)) or (
                self.kept_things.get((thing_slot, ("adjective", adj.name))) if thing_slot is not None else None
            )
        if earlier is not None:
            s.fail(f'"{atok.text}" is already kept ({where(earlier)}).', atok, teach="kept")
        s.expect_word("when", hint=f'For example: "Keep each {K.word} {atok.text} when ...".', teach="keep_form")
        saved = self.scope
        self.scope = self.comp_stack[-1][1] if part_slot is not None else (
            self.subject_scope(K.name) if thing_slot is None else self.globals
        )
        try:
            with self.fresh():
                cond = self.condition(s)
                self.end(s)
        finally:
            self.scope = saved
        if part_slot is not None:
            self.comp_stack[-1][3][(part_slot, ("adjective", adj.name))] = line
        elif thing_slot is None:
            K.kept[("adjective", adj.name)] = line
        else:
            self.kept_things[(thing_slot, ("adjective", adj.name))] = line
        self.has_keeps_or_settled = True
        self.keep_and_settled_changes.append(("mark", K.name, adj.name, thing_slot))
        adj.used = True
        cf, kind, mark, name = cond.fn, K.name, adj.mark, adj.name
        if part_slot is not None:
            comp_kind = self.comp_stack[-1][0].name

            def step(env):
                inst = env.get(comp_kind)
                part = env.get(part_slot)
                bucket = []

                def run_one(inner_env):
                    if inst.removed or part.removed:
                        return
                    fits = bool(cf(inner_env))
                    if fits != (mark in part.marks):
                        (part.marks.add if fits else part.marks.discard)(mark)
                        bucket.append(f"{part.name} being {name}")

                watched = self.watched(run_one, line)

                def keeper(world):
                    if inst.removed or part.removed:
                        return []
                    bucket.clear()
                    watched(env)
                    return list(bucket)

                keeper.owner_id = id(inst)
                env.world.keepers.append((line, keeper))
                env.world.changed = True
            step.sym = SNoop()
            return step

        changes = []

        def apply(env):
            if thing_slot is None:
                for thing in list(env.world.things.get(kind, ())):
                    if thing.removed:
                        continue
                    inner = Env(env)
                    inner.vars[kind] = thing
                    fits = bool(cf(inner))
                    if fits != (mark in thing.marks):
                        (thing.marks.add if fits else thing.marks.discard)(mark)
                        changes.append(f"{thing.name} being {name}")
            else:
                thing = env.world.named.get(thing_slot)
                if thing is not None and not thing.removed:
                    fits = bool(cf(env))
                    if fits != (mark in thing.marks):
                        (thing.marks.add if fits else thing.marks.discard)(mark)
                        changes.append(f"{thing.name} being {name}")
        return self.keeper_step(line, apply, changes)

    def define_keep_list(self, s):
        start = s.next()
        if not self.reactive:
            raise EnglishError("This sentence was not expected by the compiler.", s.line, start.col, len(start.text))
        if not self.inside_stack:
            s.fail('Put "Keep a ... for each ...:" inside an "Inside <holder>:" block so I know where the items belong.',
                   start, teach="keep_form")
        if not s.eat_word("a", "an"):
            self.no_article(s)
        W, marks = self.thing_head(s)
        holder_fn, holder_kind, holder_text, _, _ = self.inside_stack[-1]
        matches = [f for f, t in W.fields.items()
                   if base(t) in self.kinds and base(t) != "\0thing" and self.is_subkind(holder_kind, base(t))]
        if not matches:
            s.fail(f"{cap(article(W.word))} has no property for {self.describe(holder_kind)}, so it can't be kept inside {holder_text}.",
                   start, teach="thing_form")
        if len(matches) > 1:
            s.fail(f"{cap(article(W.word))} has more than one property for {self.describe(holder_kind)} ({join_words(matches)}).",
                   start, teach="thing_form")
        holder_field = matches[0]
        static_values = {}
        static_syms = {}
        if s.eat_punct(","):
            pass
        if web_syntax.parse_inline_dressed_as(self, s, W, static_values, static_syms):
            s.eat_punct(",")
        s.expect_word("for", hint='For example: Keep a card for each open task:', teach="keep_form")
        s.expect_word("each", hint='For example: Keep a card for each open task:', teach="keep_form")
        j = s.i
        while j < len(s.toks) - 1 and s.toks[j].kind == "WORD" and s.toks[j].low not in KEYWORDS:
            j += 1
        in_order_here = s.toks[j].is_word("in") and (
            s.toks[j + 1].is_word("order") or (s.toks[j + 1].is_word("reverse") and s.toks[j + 2].is_word("order"))
        )
        group = True
        order_fn = None
        order_reverse = False
        if j > s.i and s.toks[j].is_word("in") and not in_order_here:
            ntoks = s.toks[s.i:j]
            s.i = j + 1
            item_name = " ".join(t.low for t in ntoks)
            items_expr = self.expr(s)
            self.need(s, items_expr)
            if not (is_list(items_expr.type) or is_set(items_expr.type)):
                s.fail_span(f"{cap(items_expr.text)} is {self.describe(items_expr.type)}, not a list or set.",
                            items_expr.span, teach="list")
            item_type_name = set_item_type(items_expr.type) if is_set(items_expr.type) else item_type(items_expr.type)
            get_items = items_expr.fn
            group = False
        else:
            coll = self.collection(s, plural=False)
            item_type_name = coll.kind
            item_name = self.kinds[coll.kind].word
            get_items = coll.fn
            if s.eat_word("in"):
                order_reverse = bool(s.eat_word("reverse"))
                s.expect_word("order", hint='For example: in order of priority', teach="keep_form")
                s.expect_word("of", hint='For example: in order of priority', teach="keep_form")
                m = self.match_member(s, item_type_name)
                if not m:
                    self.no_member(s, item_type_name)
                prop_name, cnt = m
                ptok = s.peek()
                for _ in range(cnt):
                    s.next()
                IK = self.kinds[item_type_name]
                if prop_name == "name":
                    order_fn = lambda world, th: alive(th).name.casefold()
                elif prop_name in IK.fields:
                    pt = IK.fields[prop_name]
                    if base(pt) not in ("number", "text", "money", "percent", "date", "time") or is_opt(pt):
                        s.fail(f'"{prop_name}" is {self.describe(pt)}, which can\'t be ordered.', ptok, teach="types")
                    if base(pt) == "text":
                        order_fn = lambda world, th, fn=prop_name: alive(th).fields[fn].casefold()
                    else:
                        order_fn = lambda world, th, fn=prop_name: alive(th).fields[fn]
                else:
                    prop = IK.props[prop_name]
                    if base(prop.type) not in ("number", "text", "money", "percent", "date", "time") or is_opt(prop.type):
                        s.fail(f'"{prop_name}" is {self.describe(prop.type)}, which can\'t be ordered.', ptok, teach="types")
                    if base(prop.type) == "text":
                        order_fn = lambda world, th, p=prop: p.fn(world, alive(th)).casefold()
                    else:
                        order_fn = lambda world, th, p=prop: p.fn(world, alive(th))
        self.end(s)
        item_scope = Scope(self.globals)
        for bname, binding in self.scope.visible().items():
            if bname not in self.globals.names:
                copied = Binding(binding.name, binding.type, fixed=binding.fixed, focus=False, slot=binding.slot)
                copied.unit = binding.unit
                item_scope.names[bname] = copied
        item_slot = f"\0kept_item:{self.uid()}"
        item_scope.names[item_name] = Binding(item_name, item_type_name, fixed=True, focus=item_type_name in self.kinds, slot=item_slot)
        bound_fields = dict(static_values)
        saved_scope = self.scope
        self.scope = item_scope
        try:
            for child_line in s.line.children:
                self.line = child_line
                cs = Sentence(child_line)
                self.needs_block(cs, False)
                if web_syntax.parse_inline_dressed_as(self, cs, W, bound_fields, {}):
                    self.end(cs)
                    continue
                match = self.match_words(cs, W.fields)
                if not match:
                    self.no_member(cs, W.name)
                fname, count = match
                ftok = cs.peek()
                for _ in range(count):
                    cs.next()
                if fname == holder_field:
                    cs.fail(f'"{fname}" is already given by the "Inside" block around this sentence.', ftok, teach="thing_form")
                if fname in bound_fields:
                    cs.fail(f'"{fname}" is given twice.', ftok, teach="thing_form")
                if fname in W.plural_fields and cs.at_word("are"):
                    cs.next()
                else:
                    cs.expect_word("is", teach="thing_form")
                val = self.whole_value(cs, W.fields[fname])
                self.end(cs)
                want = W.fields[fname]
                if not self.fits(val.type, want):
                    if base(val.type) == base(want):
                        self.need(cs, val)
                    cs.fail_span(f"{cap(article(W.word))}'s {fname} is {self.describe(want)}, but {val.text} is {self.describe(val.type)}.",
                                 val.span, teach="fit")
                bound_fields[fname] = val.fn
        finally:
            self.scope = saved_scope
            self.line = s.line
        missing = [f for f, t in W.fields.items()
                   if f != holder_field and f not in bound_fields and f not in W.starts and not is_opt(t)
                   and not is_list(t) and not is_set(t) and not is_map(t)]
        if missing:
            s.fail(f"{cap(article(W.word))} also needs {join_words(article(m) for m in missing)}.", start,
                   hint=f'Add an indented line: "{missing[0]} is ...".', teach="thing_form")
        if W.made is None:
            W.made, W.made_by = s.line, self.verb
        self.has_keeps_or_settled = True
        self.keep_and_settled_changes.append(("things", W.name, None, None))
        holder_slot = f"\0kept_holder:{self.uid()}"
        make_values = dict(bound_fields)
        make_values[holder_field] = lambda env, hs=holder_slot: env.get(hs)
        make_widget = self.maker(W, marks, make_values, lambda env, count, w=W.word: f"{w} {count}")
        line = s.line
        kinds = self.kinds
        comp_kind = self.comp_stack[-1][0].name if self.comp_stack else None
        list_uid = self.uid()
        field_items = list(bound_fields.items())
        w_kind = W.name
        w_fields = W.fields

        def step(env):
            world = env.world
            holder = alive(holder_fn(env))
            comp_inst = env.get(comp_kind) if comp_kind is not None else None
            list_key = (list_uid, id(holder))
            anchor_serial = world.new_serial()
            world.kept_lists.setdefault(list_key, {})

            def reconcile(inner_world):
                if holder.removed or (comp_inst is not None and comp_inst.removed):
                    return []
                rendered = inner_world.kept_lists.setdefault(list_key, {})
                raw = list(get_items(env))
                if group:
                    raw = [item for item in raw if not item.removed]
                if order_fn is not None:
                    raw.sort(key=lambda item: order_fn(inner_world, item), reverse=order_reverse)
                seen_vals = {}
                desired = []
                for item in raw:
                    if isinstance(item, Thing):
                        if item.removed:
                            continue
                        key = ("thing", id(item))
                    else:
                        n = seen_vals.get(item, 0)
                        seen_vals[item] = n + 1
                        key = ("val", item, n)
                    desired.append((key, item))
                desired_keys = {k for k, _ in desired}
                changes = []
                before = inner_world.noting() if inner_world.reactions else None
                for old_key in list(rendered):
                    if old_key not in desired_keys:
                        widget = rendered.pop(old_key)
                        if old_key[0] == "thing":
                            owners = inner_world.kept_owners.get(old_key[1])
                            if owners is not None and widget in owners:
                                owners.remove(widget)
                        if comp_inst is not None:
                            parts = inner_world.thing_parts.get(id(comp_inst))
                            if parts is not None and widget in parts:
                                parts.remove(widget)
                        if not widget.removed:
                            self.remove_thing(inner_world, widget, kinds)
                            changes.append(f"removed {widget.name}")
                for idx, (key, item) in enumerate(desired):
                    item_env = Env(env)
                    item_env.vars[item_slot] = item
                    item_env.vars[holder_slot] = holder
                    widget = rendered.get(key)
                    if widget is None or widget.removed:
                        widget = make_widget(item_env)
                        rendered[key] = widget
                        if key[0] == "thing":
                            owners = inner_world.kept_owners.setdefault(id(item), [])
                            if widget not in owners:
                                owners.append(widget)
                        if comp_inst is not None:
                            parts = inner_world.thing_parts.setdefault(id(comp_inst), [])
                            if widget not in parts:
                                parts.append(widget)
                        changes.append(widget.name)
                    else:
                        for fname, fn in field_items:
                            new = fn(item_env)
                            old = widget.fields[fname]
                            if (old is new) if isinstance(new, Thing) or isinstance(old, Thing) else (old == new):
                                continue
                            if isinstance(new, Thing):
                                alive(new)
                            widget.fields[fname] = new
                            for rule in inner_world.rules_for(w_kind):
                                if not rule.fn(inner_world, widget):
                                    widget.fields[fname] = old
                                    raise EnglishError(
                                        f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                        hint=f"({widget.name}'s {fname} is kept as {fmt(new, w_fields[fname])}.)",
                                        teach="rule_broken",
                                    )
                            if inner_world.indexes:
                                inner_world.changed_field(widget, fname, old)
                            changes.append(f"{widget.name}'s {fname}")
                    want_pos = (anchor_serial, idx)
                    if inner_world.kept_order.get(widget.serial) != want_pos:
                        inner_world.kept_order[widget.serial] = want_pos
                        changes.append(f"{widget.name}'s order")
                if before is not None and changes:
                    inner_world.react(before)
                return changes

            reconcile.owner_ids = {id(holder)} | ({id(comp_inst)} if comp_inst is not None else set())
            reconcile.list_key = list_key
            if comp_inst is not None:
                reconcile.owner_id = id(comp_inst)
            world.keepers.append((line, reconcile))
            reconcile(world)
            world.changed = True
        step.sym = SNoop()
        return step

    def keeper_step(self, line, apply, changes):
        """The step of a "Keep" sentence: from here on, `apply` keeps the value in step
        at the end of each turn; its changes set off reactions (watched)."""
        watched = self.watched(apply, line)

        def keeper(world):
            changes.clear()
            watched(Env(world.globals))
            return list(changes)

        def step(env):
            env.world.keepers.append((line, keeper))
            env.world.changed = True  # this sentence's turn ends by keeping it in step
        step.sym = SNoop()
        return step

    def define_settled(self, s, start):
        """Whenever everything has settled:

        Its block is carried out at the end of a turn that changed something: a
        top-level sentence (of the program or of a chapter being read), with all it
        set off, or an event from a library. See World.settle."""
        for _ in range(3):
            s.next()
        self.end(s)
        if not self.reactive:  # program() looks ahead for every "Whenever"
            raise EnglishError("This reaction was not expected by the compiler.", s.line, start.col, len(start.text))
        text = s.line.text[start.col:].rstrip(" :")
        self.defines("reaction", text, s.line, start.col, len(text))
        settled_scope = Scope(self.globals)
        settled_effects = Effects(settled_scope)
        with self.fresh(verb=Proc("whenever", [], s.line)), self.recording(settled_effects):
            body = self.block(s.line.children, settled_scope)  # no thing is in view
        self.has_keeps_or_settled = True
        for key, _, _ in settled_effects.changes:
            if key[0] == "var" and key[1].slot not in self.globals.names:
                continue
            self.keep_and_settled_changes.append(key)
        self.settled_sym.append((tuple(getattr(st, "sym", None) for st in body), s.line))
        line = s.line

        def run(world):
            frame = Env(world.globals)
            try:
                for inner in body:
                    inner(frame)
            except _StopVerb:
                pass

        def step(env):
            env.world.settlers.append((line, run))
        step.sym = SNoop()
        return step

    def parse_trigger(self, s, usage):
        thing_key = None
        is_part = False
        if s.eat_word("a", "an"):
            K = self.need_kind(s, s.next())
        else:
            comp_match = self.match_words(s, self.comp_stack[-1][2]) if self.comp_stack else None
            if comp_match:
                thing_key, count = comp_match
                for _ in range(count):
                    s.next()
                _, kind_name, thing_key = self.comp_stack[-1][2][thing_key]
                K = self.kinds[kind_name]
                is_part = True
            else:
                match = self.match_words(s, self.names)
                if not match:
                    tok = s.peek()
                    noun = self.nouns.get(tok.low) if tok.kind == "WORD" else None
                    if noun and not noun[1]:
                        s.fail(f'Write "a {tok.text}" for any {noun[0]}, or the name of one thing.', tok, hint=usage,
                               teach="article", fix=swap(s.line, tok.col, tok.col, article(tok.text)[:-len(tok.text)]))
                    self.hidden_here(s)
                    if tok.kind == "WORD" and tok.low not in KEYWORDS and not self.defined_word(tok.low):
                        self.misspelt(s, tok, [disp for disp, _ in self.names.values()], "unknown")
                        s.fail(f'I don\'t know what "{tok.text}" refers to.', tok, teach="unknown",
                               hint="After \"Whenever\" comes a kind (\"a knight\") or a thing with a name, "
                                    "made before this sentence.\n" + usage)
                    s.fail('After "Whenever" comes "a" or "an" and a kind, or the name of a thing.', tok, hint=usage,
                           teach="reaction_form")
                thing_key, count = match
                for _ in range(count):
                    s.next()
                entry = self.names[thing_key]
                K, thing_key = self.kinds[entry[1]], entry.slot
        momentary_is = s.at_word("is")
        if not s.at_word("becomes", "is"):
            if s.at_word("become", "gets", "turns"):
                s.fail(f'A reaction is written with "becomes", not "{s.peek().text}".', hint=usage,
                       teach="reaction_form", fix=s.replace(s.peek(), "becomes"))
            self.misspelt(s, s.peek(), ["becomes"], "reaction_form")
            s.fail('This needs "becomes" here: "Whenever ... becomes ...:".', hint=usage, teach="reaction_form")
        s.next()
        negated = bool(s.eat_word("not"))
        atok = s.next()
        adj = K.adjectives.get(atok.low) if atok.kind == "WORD" else None
        if adj is None:
            self.hidden_adjective(s, atok, K)
            if atok.kind != "WORD":
                s.fail('After "becomes" comes an adjective, such as "broke".', atok, hint=usage,
                       teach="reaction_form")
            self.misspelt(s, atok, list(K.adjectives), "unknown_adjective")
            s.fail(
                f'I don\'t know what "{atok.text}" means for {article(K.word)}.', atok,
                hint=f'Define it first: "{article(K.word).capitalize()} is {atok.text} when ..." '
                     f'or "{article(K.word).capitalize()} can be {atok.text}."',
            )
        if momentary_is and (negated or not self.is_momentary(K.name, atok.low)):
            s.fail('A reaction is written with "becomes", not "is".', atok, hint=usage,
                   teach="reaction_form")
        if adj.roles:
            role = adj.roles[0]
            s.fail(f'"{atok.text}" takes {article(role.name)}, so nothing can watch for {article(K.word)} becoming '
                   f"{atok.text}: it is worked out only when a sentence asks with its {role.name}.", atok,
                   hint=f'Test it where it matters: "If ... is {atok.text} {role.prep} ...:".', teach="adjective_roles")
        adj.used = True
        self.note(f'"{atok.text}" → {adj.source}')
        return K, thing_key, adj, negated, atok, is_part

    def shared_trigger_kind(self, triggers):
        kinds = [K.name for K, _, _, _, _, _ in triggers]
        common = list(self.ancestors(kinds[0]))
        for kind in kinds[1:]:
            anc = set(self.ancestors(kind))
            common = [k for k in common if k in anc]
        for k in common:
            if k != "\0thing":
                return k
        return None

    def define_reaction(self, s):
        start = s.next()
        if s.at_words("everything", "has", "settled") and s.peek(3).kind == "END":
            return self.define_settled(s, start)
        usage = 'For example: "Whenever a knight becomes broke:" or "Whenever Gawain becomes broke:".'
        triggers = [self.parse_trigger(s, usage)]
        while s.eat_word("or"):
            triggers.append(self.parse_trigger(s, usage))
        stillness_fn = None
        stopping = False
        while s.eat_punct(","):
            if s.eat_word("after"):
                if stillness_fn is not None:
                    s.fail('Write "after ... of stillness" once on a reaction.', s.toks[s.i - 1], teach="reaction")
                stillness_fn = self.time_value(s, "after ... of stillness")
                s.expect_word("of", hint='For example: ", after 300 milliseconds of stillness:"', teach="reaction")
                s.expect_word("stillness", hint='For example: ", after 300 milliseconds of stillness:"', teach="reaction")
            elif s.at_words("stopping", "any", "earlier", "run"):
                for _ in range(4):
                    s.next()
                stopping = True
            else:
                s.fail('After a comma on "Whenever" comes "after <time> of stillness" or "stopping any earlier run".',
                       s.peek(), teach="reaction")
        self.end(s)
        if not self.reactive:
            raise EnglishError("This reaction was not expected by the compiler.", s.line, start.col, len(start.text))
        in_comp = bool(self.comp_stack)
        if in_comp:
            comp_K, comp_scope, _, _ = self.comp_stack[-1]
            if not all(is_part for _, _, _, _, _, is_part in triggers):
                s.fail('Inside "Inside each ...", watch one of this kind\'s named parts.', start, teach="reaction")
            shared = None
            scope = Scope(comp_scope)
        else:
            shared = self.shared_trigger_kind(triggers)
            scope = self.subject_scope(shared) if shared is not None else Scope(self.globals)
        effects = Effects(scope)
        effects.line = s.line
        for K, _, adj, _, _, _ in triggers:
            if K.is_record:
                s.fail(f'"{K.word}" is a record, and records never change, so "Whenever" can\'t watch them.', start, teach="reaction_form")
            self.reaction_effects.append((K.name, effects))
            if not (adj.stored or adj.local):
                self.nonlocal_reactions.append(effects)
        verb_tag = "whenever_async" if (stillness_fn is not None or stopping) else "whenever"
        with self.fresh(verb=Proc(verb_tag, [], s.line)), self.recording(effects):
            body = self.block(s.line.children, scope)
        if not in_comp:
            self.reactions_sym.append((shared, tuple(getattr(st, "sym", None) for st in body), s.line))
        text = s.line.text.strip().rstrip(":").strip()
        line = s.line
        self.defines("reaction", text, line, start.col, len(text), of=self.kinds[shared].word if shared else None)

        async_mode = stillness_fn is not None or stopping or may_wait(body)
        if async_mode:
            self.timed = True
            self.strands_started = True
        reaction_uid = self.uid()
        per_thing_key = any(t[1] is None for t in triggers)

        def launch_async(world, frame, key, owner_id=None, alive_guard=None):
            if world.strands is None:
                world.strands = Strands(world, False, True)
                world.strands.shared = True
            strands = world.strands
            table = world.reaction_strands
            prev = table.get(key)
            if prev is not None:
                if stopping or (stillness_fn is not None and not prev["running"]):
                    strands.abandon(prev["strand"])
                    table.pop(key, None)
            entry = {"strand": None, "running": False}

            async def detached():
                try:
                    if stillness_fn is not None:
                        delay = stillness_fn(frame)
                        if delay > 0:
                            await Pause(("time", strands.now() + delay))
                    if alive_guard is not None and not alive_guard():
                        return
                    entry["running"] = True
                    await carry_out(body, frame)
                except _StopVerb:
                    pass
                finally:
                    if table.get(key) is entry:
                        table.pop(key, None)

            strand = strands.begin(detached(), alone=False, detached=True, owner_id=owner_id)
            entry["strand"] = strand
            table[key] = entry
            strands.wake_async()

        if in_comp:
            comp_kind = comp_K.name

            def step(env):
                inst = env.get(comp_kind)

                def inst_run(world, thing):
                    if inst.removed or thing.removed:
                        return
                    frame = Env(env)
                    if not async_mode:
                        try:
                            for inner in body:
                                inner(frame)
                        except _StopVerb:
                            pass
                        return
                    launch_async(
                        world, frame, (reaction_uid, id(inst)),
                        owner_id=id(inst), alive_guard=lambda: not (inst.removed or thing.removed),
                    )

                for K, part_slot, adj, negated, atok, _ in triggers:
                    part = env.get(part_slot)
                    env.world.reactions.append(Reaction(
                        K.name, adj.mark, adj.fn, not negated, part, inst_run, text,
                        adj.stored or adj.local, line, atok.low, owner_id=id(inst),
                    ))
            step.sym = SNoop()
            return step

        def run(world, thing):
            frame = Env(world.globals)
            if shared is not None:
                frame.vars[shared] = thing
            if not async_mode:
                try:
                    for inner in body:
                        inner(frame)
                except _StopVerb:
                    pass
                return
            key = (reaction_uid, id(thing) if per_thing_key else None)
            launch_async(world, frame, key)

        built = [
            Reaction(K.name, adj.mark, adj.fn, not negated, thing_key, run, text, adj.stored or adj.local, line, atok.low)
            for K, thing_key, adj, negated, atok, _ in triggers
        ]

        def step(env):
            for reaction in built:
                env.world.reactions.append(reaction)
            env.world.changed = True
        step.sym = SNoop()
        return step

    # libraries ----------------------------------------------------------

    @staticmethod
    def library_names():
        """The libraries a program may use: the modules of englishscript.libraries
        whose names don't start with an underscore, including any registered in
        sys.modules under that package (as the tests do)."""
        prefix = libraries.__name__ + "."
        names = {found.name for found in pkgutil.iter_modules(libraries.__path__)}
        names.update(key[len(prefix):] for key in sys.modules if key.startswith(prefix))
        return sorted(name for name in names if "." not in name and not name.startswith("_"))

    def use_name(self, s, usage):
        """Refuse a name of a library or chapter that is not made of plain words, such
        as "a.b" or "../secret": what a name may be made of, and the two forms."""
        rest = s.toks[s.i:-1]
        kind = next((t.low for t in rest if t.is_word("library", "chapter")), None)
        end = next((t for t in rest if t.is_word("library", "chapter")), None)
        bad = next((t for t in rest if t.kind != "WORD" and (end is None or t.col < end.col)), None)
        if bad is None or not rest:
            return
        start = rest[0].col
        stop = end.col if end is not None else s.toks[-1].col
        name = s.line.text[start:stop].strip()
        if kind == "library":
            s.fail_span(f'A library\'s name is one word of letters, so "{name}" can\'t be one.', (start, start + len(name)),
                        hint="Libraries: " + ", ".join(self.library_names()) + ".", teach="library")
        where_ = ("A chapter is found beside this file, or in a book (a folder) beside it, so a path to it can't "
                  "be given.\n") if any(t.text in ("/", ".") for t in rest[:3]) and name.startswith((".", "/")) else ""
        s.fail_span(f'The name of a {kind or "library or chapter"} is made of plain words, of letters only, '
                    f'so "{name}" can\'t be one.', (start, start + len(name)),
                    hint=where_ + 'A chapter called "roman numerals" is the file roman_numerals.english.\n' + usage,
                    teach="chapter" if kind == "chapter" else "use_form")

    def split_combined_use(self, s):
        rest = s.toks[s.i:-1]
        for k in range(1, len(rest) - 2):
            if rest[k].is_word("library", "libraries") and rest[k + 1].is_word("and") and rest[k + 2].is_word("the"):
                tail = rest[k + 3:]
                if not any(t.is_word("chapter", "chapters") for t in tail):
                    continue
                whole_parts = import_parts(rest)
                if whole_parts is not None and whole_parts[0] == "chapter":
                    chap_path = self.chapter_file(self.unit.folder, [t.text for t in whole_parts[1][0]],
                                                  [t.text for t in whole_parts[2]])
                    if self.read is None and chap_path.is_file():
                        return None
                end_tok = s.toks[-1]
                lib_toks = s.toks[:s.i] + rest[:k + 1] + [end_tok]
                chap_toks = s.toks[:s.i] + tail + [end_tok]
                return lib_toks, chap_toks
        return None

    def use_group(self, s, groups, end):
        kind = s.toks[end]
        singular = "chapter" if kind.is_word("chapters") else "library"
        tail = s.toks[end + 1:]
        steps = []
        for words in groups:
            tokens = s.toks[:2] + words + [Token("WORD", singular, kind.col)] + tail
            step = self.use_library(Sentence(s.line, tokens))
            if step is not None:
                steps.append(step)
        s.i = len(s.toks) - 1
        if not steps:
            return None
        def step(env):
            for index, inner in enumerate(steps):
                if index:
                    env.world.changed = False
                inner(env)
                if index < len(steps) - 1 and (env.world.settlers or env.world.keepers):
                    env.world.settle(s.line)
        step.sym = SSeq(tuple(getattr(st, "sym", SNoop()) for st in steps))
        return step

    def use_library(self, s):
        """Use the <name> library.  Compiles the library's SOURCE here, as if written here."""
        use = s.next()
        if self.library is not None:
            s.fail("A library can't use another library.", use,
                   hint='The program itself must say "Use the ... library." for each library it needs.',
                   teach="library_fault")
        usage = ('The two forms: "Use the paint library." for a library, and "Use the calendar chapter." or\n'
                 '"Use the calendar chapter of the almanac book." for a chapter.')
        if s.at_word("a", "an") or (s.peek().kind == "WORD" and not s.at_word("the")):
            tok = s.peek()
            if tok.is_word("a", "an"):
                s.fail('"Use" names one library or chapter with "the": "Use the ...".', tok, hint=usage,
                       teach="use_form", fix=s.replace(tok, "the"))
            s.fail('After "Use" comes "the": "Use the ...".', tok, hint=usage, teach="use_form",
                   fix=swap(s.line, tok.col, tok.col, "the "))
        s.expect_word("the", hint=usage, teach="use_form")
        combined = self.split_combined_use(s)
        if combined is not None:
            lib_toks, chap_toks = combined
            steps = []
            for part_toks in (lib_toks, chap_toks):
                step = self.use_library(Sentence(s.line, part_toks))
                if step is not None:
                    steps.append(step)
            s.i = len(s.toks) - 1
            if not steps:
                return None
            def combined_step(env):
                for index, inner in enumerate(steps):
                    if index:
                        env.world.changed = False
                    inner(env)
                    if index < len(steps) - 1 and (env.world.settlers or env.world.keepers):
                        env.world.settle(s.line)
            combined_step.sym = SSeq(tuple(getattr(st, "sym", SNoop()) for st in steps))
            return combined_step
        parts = import_parts(s.toks[s.i:])
        if parts is not None:
            kind, groups, _, end, error = parts
            if error is not None:
                s.fail('List names separated by commas or "and" before the plural.', error,
                       hint=usage, teach="use_form")
            if kind in ("chapters", "libraries"):
                return self.use_group(s, groups, s.i + end)
            if kind == "chapter":
                self.use_name(s, usage)
                s.i += end
                return self.use_chapter(s, groups[0])
        self.use_name(s, usage)
        words = []
        while s.peek().kind == "WORD" and not s.at_word("library", "chapter"):
            words.append(s.next())
        if s.at_word("chapter") and words:
            return self.use_chapter(s, words)
        if not words:
            s.fail('After "Use the" comes the name of a library or a chapter.', hint=usage, teach="use_form")
        tok = words[0]
        if len(words) > 1:
            s.fail_span(f'A library\'s name is one word, so "{" ".join(t.text for t in words)}" can\'t be one.',
                        (words[0].col, words[-1].end), hint=usage + "\nLibraries: "
                        + ", ".join(self.library_names()) + ".", teach="library")
        if not s.at_word("library"):
            known = tok.low in self.library_names()
            s.fail(f'After the name comes "library" or "chapter": "Use the {tok.text} library." or '
                   f'"Use the {tok.text} chapter."', hint=usage, teach="use_form",
                   fix=swap(s.line, tok.end, tok.end, " library") if known and s.at_end() else None)
        s.next()
        self.end(s)
        name = tok.low
        here = self.unit
        if ("library", name) in here.used:
            s.fail(f"The {name} library is already in use ({where(here.used[('library', name)])}).", tok,
                   hint="A file says it uses a library once; this sentence can be taken out.", teach="library")
        if name in self.libraries:  # loaded already, by another file: this file may now say its words
            here.used[("library", name)] = s.line
            self.use_clashes(s, self.library_units[name], tok)
            here.uses.add(self.library_units[name])
            if name == "web":
                self.check_web_unit(s, tok)
            self.note(f'"{name}" → the Python library, loaded already')
            return None
        available = self.library_names()
        if name not in available:
            self.misspelt(s, tok, available, "library")
            s.fail(
                f'There is no library called "{tok.text}".', tok,
                hint=("Libraries: " + ", ".join(available) + ".") if available else "There are no libraries yet.",
                teach="library",
            )
        try:
            module = importlib.import_module(f"{libraries.__name__}.{name}")
        except Exception as error:  # noqa: BLE001 - any failure to import is the library's fault
            s.fail(f"The {name} library could not be loaded: {error}", tok,
                   hint="This is a fault in the library, not in your program.", teach="library_fault")
        source = getattr(module, "SOURCE", None)
        if not isinstance(source, str):
            s.fail(f"The {name} library has no SOURCE text, so I can't tell what it provides.", tok,
                   hint="This is a fault in the library, not in your program.", teach="library_fault")
        self.libraries[name] = (module, s.line)
        self.note(f'"{name}" → the Python library {module.__name__}')
        use_line = s.line
        self.library = (name, module)
        unit = self.library_units[name] = Unit("library", name)
        here.used[("library", name)] = s.line
        try:
            self.unit = unit
            lines = read_source(source, library=name, unit=unit)
            steps = self.block(lines, self.globals)
        except EnglishError as error:
            raise self.library_fault(use_line, tok, name, error) from None
        finally:
            self.library = None
            self.line = use_line
            self.unit = here
        self.use_clashes(s, unit, tok)
        here.uses.add(unit)
        if name == "web":
            self.check_web_unit(s, tok)

        def step(env):
            for inner in steps:
                inner(env)
        step.sym = SNoop()
        return step

    # chapters and books -------------------------------------------------

    @staticmethod
    def chapter_file(folder, name_words, book_words):
        """Where 'Use the <name> chapter [of the <book> book].' looks: words joined by
        underscores, in lower case, beside the file that says it."""
        if book_words:
            folder = folder / "_".join(w.lower() for w in book_words)
        return folder / ("_".join(w.lower() for w in name_words) + ".english")

    def book_place(self, folder, book_words):
        """Where 'Use the ... chapter of the <book> book.' looks for the book's folder: beside
        the file that says it, or, if there is none there, beside the program that was run.
        Returns that folder's parent; (near, far) when there is one in both places."""
        main = self.main.folder
        same = folder is not None and main is not None and (
            os.path.normcase(os.path.abspath(folder)) == os.path.normcase(os.path.abspath(main)))
        if not book_words or main is None or folder is None or same:
            return folder
        name = "_".join(w.lower() for w in book_words)
        near, far = folder / name, main / name
        if near.is_dir() and far.is_dir():
            return (near, far)
        return main if far.is_dir() and not near.is_dir() else folder

    def use_chapter(self, s, words):
        """Use the <name> chapter [of the <book> book].  Reads that file here, once."""
        usage = ('The two forms: "Use the calendar chapter." for the file calendar.english beside this one, and\n'
                 '"Use the calendar chapter of the almanac book." for the file almanac/calendar.english.')
        s.next()  # chapter
        book = []
        if s.eat_word("of"):
            s.expect_word("the", hint=usage, teach="chapter")
            while s.peek().kind == "WORD" and not s.at_word("as"):  # the last word is "book", so a book may be called "book"
                book.append(s.next())
            if not book or not book[-1].is_word("book"):
                s.fail('After the name of the book comes "book": "... of the almanac book."', hint=usage,
                       teach="chapter", fix=swap(s.line, s.prev_end(0), s.prev_end(0), " book")
                       if book and s.at_end() else None)
            book.pop()
            if not book:
                s.fail('After "of the" comes the name of a book.', hint=usage, teach="chapter")
        alias_tok = None
        if s.eat_word("as"):
            alias_tok = s.next()
            if alias_tok.kind != "WORD":
                s.fail('After "as" comes one name for the chapter, such as "Use the billing chapter as Billing.".', alias_tok, teach="chapter")
            self.check_new_name(s, [alias_tok], "a chapter alias")
            if alias_tok.low in self.unit.aliases:
                s.fail(f'"{alias_tok.text}" already names another chapter here.', alias_tok, teach="taken")
        self.end(s)
        for tok in words + book:
            if not tok.text.isalpha():
                plain = tok.text.replace("_", " ")
                s.fail(f'The name of a chapter or a book is made of plain words, of letters only, so "{tok.text}" '
                       "can't be part of one.", tok, hint=usage, teach="chapter",
                       fix=s.replace(tok, plain) if plain.replace(" ", "").isalpha() else None)
        if self.library is not None:
            s.fail("A library can't use a chapter.", s.toks[0], teach="library_fault")
        here = self.unit
        name = " ".join(t.low for t in words)
        folder = self.book_place(here.folder, [t.low for t in book])
        if isinstance(folder, tuple):  # a book of that name both beside this file and beside the program
            near, far = folder
            s.fail_span(f'There are two books called "{" ".join(t.text for t in book)}": the folder {near} beside this '
                        f"file, and the folder {far} beside the program, so I can't tell which is meant.",
                        (book[0].col, book[-1].end), hint="Rename one of the two folders.", teach="chapter")
        path = self.chapter_file(folder, [t.low for t in words], [t.low for t in book])
        key = os.path.normcase(os.path.abspath(path))
        if ("chapter", key) in here.used:
            s.fail(f"This file already uses the {name} chapter ({where(here.used[('chapter', key)])}).", words[0],
                   hint="A file says it uses a chapter once; this sentence can be taken out.", teach="chapter")
        unit = self.chapters.get(key)
        if unit is not None and unit in self.reading:
            circle = self.reading[self.reading.index(unit):] + [unit]
            s.fail("These chapters use each other in a circle: "
                   + " -> ".join(u.name or "the program" for u in circle) + ".", words[0],
                   hint="Move what they both need into a chapter of its own, which each of them can use.",
                   teach="chapter")
        given = self.read(path) if self.read is not None and unit is None else None
        if unit is None and given is None and not path.is_file():
            self.missing_chapter(s, words, name, path)
        here.used[("chapter", key)] = s.line
        if unit is not None:  # read already, for another file: this one may now say what it shares
            if alias_tok is not None:
                here.aliases[alias_tok.low] = unit
                self.note(f'"{alias_tok.text}" → {unit.file}, read already')
                return None
            self.use_clashes(s, unit, words[0])
            here.uses.add(unit)
            self.note(f'"{name}" → {unit.file}, read already')
            return None
        try:
            text = given if given is not None else self.chapter_text(path)
        except (OSError, ValueError) as error:
            s.fail(f"I couldn't read the file {path}: {getattr(error, 'strerror', None) or error}.", words[0],
                   teach="chapter")
        file = os.path.relpath(path, self.main.folder) if self.main.folder else str(path)
        unit = Unit("chapter", name, path.parent, key, file.replace(os.sep, "/"))
        unit.used_at = s.line
        unit.aliased = alias_tok is not None
        self.chapters[key] = unit
        steps = self.read_chapter(unit, text, s)
        if alias_tok is not None:
            here.aliases[alias_tok.low] = unit
        else:
            self.use_clashes(s, unit, words[0])
            here.uses.add(unit)
        shared = "everything" if unit.shares is None else (unit.shared_list() or "nothing")
        self.note(f'"{name}" → {unit.file}, which shares {shared}')
        # What the chapter does when it is read may change any thing that this file sees.
        self.forget_after_verb()

        def step(env):
            world = env.world
            for inner in steps:
                world.changed = False
                inner(world.globals)
                if world.settlers or world.keepers:  # each top-level sentence of a chapter is a turn too
                    world.settle(inner.line)
        step.sym = SSeq(tuple(getattr(st, "sym", None) for st in steps))
        return step

    def shared_by(self, unit):
        """(word, what it is, Kind or None) for every top-level name `unit` shares."""
        found = []
        for K in self.kinds.values():
            if K.unit is unit and unit.shares_name(K.word):
                found += [(K.word, "a kind", None), (K.plural, "the plural of a kind", None)]
            for word, adj in K.adjectives.every():
                if adj.unit is unit and unit.shares_name(word):
                    found.append((word, "an adjective", K))
            for name, prop in K.props.every():
                if prop.unit is unit and unit.shares_name(name):
                    found.append((name, "a property", K))
        for view, what in ((self.names, "a thing"), (self.workouts, "a worked-out value"), (self.procs, "a verb"), (self.fact_tables, "a fact table")):
            found += [(key, what, None) for key, value in view.every()
                      if value.unit is unit and unit.shares_name(key)]
        found += [(c.word, "a set of choices", None) for c in self.choice_sets.values()
                  if c.unit is unit and unit.shares_name(c.word)]
        found += [(b.name, "a variable", None) for b in self.globals.names.values()
                  if b.unit is unit and unit.shares_name(b.name)]
        return found

    def use_clashes(self, s, unit, tok):
        """Refuse a "Use" that would bring into view a name this file can already say
        with another meaning: its own, or one a chapter or library it uses shares. In
        one file, a word has one meaning. (Private names of another file are never in
        view, so they never clash.)"""
        here = self.unit
        if unit in here.uses:
            return
        for word, what, K in self.shared_by(unit):
            if self.uses_web():
                if what == "a verb" and word == "send":
                    proc = self.procs.all.get("send")
                    if proc is not None and any(p.prep == "to" for shape in proc.shapes if shape.unit is unit for p in shape.params):
                        s.fail(f'{cap(unit.title)} shares a verb "send" with a "to" role, which clashes with the web '
                               'library\'s "Send <value> to <address>" in this file.', tok,
                               hint='Rename the verb, change its linking word, or leave it out of "This chapter shares ...".',
                               teach="taken")
                if K is None and word.split(" ")[0] == "web":
                    s.fail(f'{cap(unit.title)} shares "{word}", which starts with "web" and clashes with the web '
                           'library in this file.', tok,
                           hint='Rename it or leave it out of "This chapter shares ...".', teach="ambiguous_name")
            mine = None
            if K is not None:
                view = K.adjectives if what == "an adjective" else K.props
                if self.kind_visible(K.name) and word in view:
                    mine = (f"{what} of {article(K.word)}", view[word].unit)
            elif what == "a verb":
                if word in self.procs:
                    mine = (what, self.procs[word].unit)
            else:
                b = self.globals.find(word)
                if b is not None and b.unit is not None:
                    mine = ("a variable", b.unit)
                elif word in self.names:
                    mine = ("a thing", self.names[word].unit)
                elif word in self.workouts:
                    mine = ("a worked-out value", self.workouts[word].unit)
                elif word in self.fact_tables:
                    mine = ("a fact table", self.fact_tables[word].unit)
                elif word in self.choice_names:
                    mine = ("a set of choices", self.choice_names[word].unit)
                elif word in self.nouns:
                    plural = self.nouns[word][1]
                    mine = ("the plural of a kind" if plural else "a kind", self.kinds[self.nouns[word][0]].unit)
            if mine is None:
                continue
            theirs, owner = mine
            at = "this file" if owner is here else owner.title
            s.fail(f'{cap(unit.title)} shares "{word}" ({what}), and "{word}" already means {theirs} here '
                   f"(from {at}), so in this file it would mean two things.", tok,
                   hint="Rename one of them, or leave one out of its file's \"This chapter shares only ...\": "
                        "a name a file keeps to itself is never in view anywhere else.",
                   teach="taken")

    def chapter_text(self, path):
        """A chapter's text: as an editor has it open, if `read` gives it, or else from the disk."""
        if self.read is not None:
            text = self.read(path)
            if text is not None:
                return text
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def missing_chapter(self, s, words, name, path):
        folder = path.parent
        if folder.is_dir():
            there = sorted(p.stem.replace("_", " ") for p in folder.glob("*.english")
                           if self.main.path is None or os.path.normcase(str(p.resolve())) != os.path.normcase(str(self.main.path)))
            hint = ("Chapters there: " + ", ".join(there) + ".") if there else "There are no chapters there."
        else:
            hint = f"There is no folder {folder}."
        s.fail_span(f'There is no chapter called "{name}": I looked for the file {path}.',
                    (words[0].col, words[-1].end), hint=hint, teach="chapter")

    def read_chapter(self, unit, text, s):
        """Compile a chapter's sentences as a file of their own. Returns its steps.

        While linting, the chapter's problems are collected apart, and reported as one
        error at the "Use" sentence."""
        saved = (self.unit, self.line, self.lint, self.scope)
        outer = self.lint
        collector = type(outer)(text) if outer is not None else None
        self.reading.append(unit)
        self.unit, self.lint, self.scope = unit, collector, self.globals
        level, self.level = self.level, 0
        try:
            with self.fresh(chapter=True):
                layout = [] if collector is not None else None
                lines = read_source(text, unit=unit, problems=layout)
                for error in layout or ():
                    collector.add(error, "error")
                unit.version_line = lines[0] if (lines and self.is_version_header(lines[0])) else None
                unit.first = lines[1] if (unit.version_line is not None and len(lines) > 1) else (lines[0] if lines else None)
                steps = self._compile_unit_lines(lines)
                self._propagate_call_effects()
                self.check_shares(unit)
        finally:
            self.unit, self.line, self.lint, self.scope = saved
            self.level = level
            self.reading.pop()
        if collector is not None:
            errors = [p for p in collector.result() if p.kind == "error"]
            if errors:
                first = errors[0]
                count = f"{len(errors)} problem{'s' if len(errors) != 1 else ''}"
                hint = f"The first, in {unit.file}, line {first.line}:\n    {first.sentence.strip()}\n{first.message}"
                if first.hint:
                    hint += "\n" + first.hint
                col = s.toks[2].col if len(s.toks) > 2 else 0
                outer.add(EnglishError(f"{cap(unit.title)} has {count}.", s.line, col,
                                       max(1, s.prev_end(col) - col), hint,
                                       teach=next((k for k, r in RULES.items() if r[1] == first.rule), None),
                                       category=first.category), "error")
        return steps

    def shares_sentence(self, s):
        """This chapter shares only <name>, <name> and <name>.   This chapter shares nothing."""
        usage = 'For example: "This chapter shares only leapness, month length and weekday."'
        s.next()  # this
        s.next()  # chapter
        if not s.eat_word("shares"):
            self.misspelt(s, s.peek(), ["shares"], "shares_form")
            s.fail('After "This chapter" comes "shares".', hint=usage, teach="shares_form")
        unit = self.unit
        if s.line is not unit.first:
            s.fail('"This chapter shares ..." has to be the first sentence of its file.', s.toks[0],
                   hint="Move it to the top of the file.", teach="shares_first")
        if s.eat_word("nothing"):
            self.end(s)
            unit.shares, unit.share_at = set(), {}
            return None
        s.expect_word("only", hint=usage, teach="shares_form")
        listed = {}
        while True:
            toks = []
            while s.peek().kind == "WORD" and not s.at_word("and"):
                toks.append(s.next())
            if not toks:
                s.fail("This needs a name here, as it was defined, without \"the\".", hint=usage,
                       teach="shares_form")
            for tok in toks:
                if tok.low in ("a", "an") or tok.is_word("the") and tok is toks[0]:
                    s.fail("Names are listed as they were defined, without an article.", tok, hint=usage,
                           teach="shares_form", fix=swap(s.line, tok.col, toks[1].col, "")
                           if tok is toks[0] and len(toks) > 1 else None)
            name = " ".join(t.low for t in toks)
            if name in listed:
                s.fail(f'"{name}" is listed twice.', toks[0], hint="List each name once.", teach="shares_form")
            listed[name] = (s.line, toks[0].col, toks[-1].end - toks[0].col, " ".join(t.text for t in toks))
            if s.at_end():
                break
            comma, conj = s.eat_punct(","), s.eat_word("and")
            if not (comma or conj):
                s.fail('Names in the list are separated by a comma or by "and".', hint=usage, teach="list_commas")
        unit.shares, unit.share_at = set(listed), listed
        return None

    def defined_by(self, unit, name):
        """What `unit` defines at its top level under `name`: ["a kind", "a verb", ...]."""
        found = []
        K = self.kinds.get(name)
        if K is not None and K.unit is unit:
            found.append("kind")
        if any(entry.unit is unit for entry in self.names.anywhere(name)):
            found.append("thing")
        if any(proc.unit is unit for proc in self.procs.anywhere(name)):
            found.append("verb")
        if any(t.unit is unit for t in self.fact_tables.anywhere(name)):
            found.append("fact table")
        if any(w.unit is unit for w in self.workouts.anywhere(name)):
            found.append("worked-out value")
        if any(b.name == name and b.unit is unit for b in self.globals.names.values()):
            found.append("variable")
        kinds = self.kinds.values()
        if any(adj.unit is unit for K in kinds for adj in K.adjectives.anywhere(name)):
            found.append("adjective")
        if any(entry[0].unit is unit and not entry[1] for entry in self.patterns.anywhere(name)):
            found.append("pattern")
        if any(kind.unit is unit for kind in self.problem_kinds.anywhere(name)):
            found.append("kind of problem")
        if any(c.unit is unit for c in self.choice_names.anywhere(name)):
            found.append("set of choices")
        elif any(prop.unit is unit for K in kinds for prop in K.props.anywhere(name)):
            found.append("property")
        return found

    def share_choices(self, unit):
        """A set of choices that a file shares, by name or as the type of a property of a kind
        it shares, is shared with its words."""
        kinds = [K for K in self.kinds.values() if K.unit is unit and unit.shares_name(K.word)]
        types = {base(item_type(t) if is_list(t) else t) for K in kinds for t in K.fields.values()}
        for cset in self.choice_sets.values():
            if cset.unit is unit and (unit.shares_name(cset.word) or cset.name in types):
                unit.shares.update([cset.word] + cset.choices)

    def check_shares(self, unit):
        """At the end of a file: every name it shares must be one thing it defined."""
        if unit.shares is not None:
            self.share_choices(unit)
        for name, (line, col, width, _) in unit.share_at.items():
            found = self.defined_by(unit, name)
            message = hint = None
            if not found:
                message = f'"{name}" is listed as shared, but this file defines no "{name}" at its top level.'
                owner = [K for K in self.kinds.values() if K.unit is unit and name in K.fields]
                if owner:
                    hint = f'"{name}" is a property of {article(owner[0].word)}: it is shared with its kind.'
                elif self.nouns.first(name) is not None:
                    hint = f'Write the kind in the singular: "{self.kinds[self.nouns.first(name)[0]].word}".'
            elif len(found) > 1:
                message = (f'"{name}" could mean the {join_words(found)} called "{name}", '
                           "so I can't tell which to share.")
                hint = "Give one of them another name."
            if message:
                error = EnglishError(message, line, col, width, hint, teach="shared")
                if self.lint is not None:
                    self.lint.add(error, "error")
                else:
                    raise error

    @staticmethod
    def library_fault(use_line, tok, name, error):
        """A sentence of a library's SOURCE can't be read. Point at the "Use"
        sentence, and show the library's own sentence in the hint."""
        detail = []
        if error.line is not None and error.line.library == name:
            detail.append(f"In the {name} library, line {error.line.number}:")
            detail.append("    " + error.line.text.strip())
        else:
            detail.append(f"In the {name} library:")
        detail.append(error.message)
        if error.hint:
            detail.extend(error.hint.split("\n"))
        detail.append(f"This is a fault in the {name} library, unless it reuses a name your program "
                      "defined before this sentence.")
        return EnglishError(f"The {name} library has a sentence I can't read.", use_line, tok.col,
                            len(tok.text), hint="\n".join(detail), teach="library_fault")

    @staticmethod
    def done_by_library(line):
        """Does the sentence end "is done by the library"?"""
        words = line.tokens[:-1]  # without END
        return len(words) > 5 and all(t.is_word(w) for t, w in zip(words[-5:], DONE_BY_LIBRARY))

    def define_outside(self, s):
        """To <verb> ... is done by the library.
        To work out the <name> (<type>) ... is done by the library.

        Only in a library's SOURCE: the header of a verb or worked-out value
        whose block is a Python function of the library.
        """
        line = s.line
        cut = line.tokens[-6]  # "is"
        if self.library is None:
            s.fail('Only a library can say "is done by the library".', cut,
                   hint="A program teaches a verb with a colon and an indented block.", teach="verb_form")
        self.needs_block(s, False)
        header = Sentence(line, line.tokens[:-6] + [Token("END", "", cut.col)])
        self.define_procedure(header, outside=True)

    def library_function(self, s, fname):
        name, module = self.library
        fn = getattr(module, fname, None)
        if not callable(fn):
            s.fail(f'The {name} library has no Python function "{fname}" for this.', s.toks[0],
                   hint=f'It needs: def {fname}(world, ...):', teach="library_fault")
        return name, fn

    def outside_verb(self, s, proc):
        """The body of a verb that is done by the library."""
        lib, fn = self.library_function(s, "verb_" + proc.verb.replace(" ", "_"))
        roles = [(p.name, p.name.replace(" ", "_")) for p in proc.params]

        def step(env):
            world = env.world
            try:
                call_library(lib, fn, world, {key: env.get(role) for role, key in roles})
            finally:
                world.indexes = {}  # the library may have changed things directly
        return step

    def outside_value(self, s, w):
        """The body of a worked-out value that is done by the library."""
        lib, fn = self.library_function(s, "value_" + w.name.replace(" ", "_"))
        roles = [(p.name, p.name.replace(" ", "_")) for p in w.params]
        wanted = self.describe(w.type)

        def step(env):
            value = call_library(lib, fn, env.world, {key: env.get(role) for role, key in roles})
            converted = from_library(value, w.type, self.choice_sets)
            if converted is _MISMATCH:
                shown = repr(value)
                if len(shown) > 60:
                    shown = shown[:57] + "..."
                raise EnglishError(
                    f'The {lib} library gave back {shown} ({type(value).__name__}) for "the {w.name}", '
                    f"which should be {wanted}.", stage="run",
                    hint=f"This is a fault in the {lib} library, not in your program.", teach="library_run",
                )
            raise _Answer(converted)
        step.answers = step.leaves = True
        step.sym = SOpaque(f"the {lib} library", s.line)
        return step

    def create_thing(self, s):
        """There is a | an [<adjective>]... <kind> called <Name> [whose ...]... .   (top level)"""
        s.next()  # there
        s.expect_word("is", hint='For example: "There is a dragon called Smaug whose age is 771."',
                      teach="thing_form")
        if not s.eat_word("a", "an"):
            self.no_article(s)
        K, marks = self.thing_head(s)
        s.expect_word("called", f"Every {K.word} made this way needs a name: \"There is {article(K.word)} called "
                                f"...\".", hint='For a thing with no name, write "There is a new ...".',
                      teach="thing_form")
        ntoks = []
        while s.peek().kind == "WORD" and not s.at_word("whose") and not (
            web_syntax.uses_page(self) and s.at_words("dressed", "as")
        ):
            ntoks.append(s.next())
        if not ntoks:
            s.fail('After "called" comes the thing\'s name.', teach="thing_form")
        self.check_new_name(s, ntoks, "a name")
        display = " ".join(t.text for t in ntoks)
        key = display.lower()
        if self.comp_stack:
            comp_K, comp_scope, comp_parts, _ = self.comp_stack[-1]
            if key in comp_parts or key == comp_K.word:
                s.fail(f'"{display}" is already used inside each {comp_K.word}.', ntoks[0], teach="taken")
            self.not_an_adjective(s, ntoks, "the name of a part")
            values = self.whose_parts(s, K, ntoks[0])
            slot = f"\0part:{self.uid()}"
            comp_parts[key] = (display, K.name, slot)
            comp_scope.names[key] = Binding(key, K.name, fixed=True, focus=False, slot=slot)
            make = self.maker(K, marks, values, lambda env, count, ck=comp_K.name, d=display: f"{env.get(ck).name}'s {d}")

            def step(env):
                env.vars[slot] = make(env)
            step.sym = SNoop()
            return self.changing(step)
        self.name_is_new(s, key, ntoks[0])
        self.not_an_adjective(s, ntoks, "the name of a thing")
        values = self.whose_parts(s, K, ntoks[0])
        self.made(key, "a thing", s.line)
        self.defines("thing", display, s.line, ntoks[0].col, ntoks[-1].end - ntoks[0].col, of=K.word)
        slot = self.slot(key, self.unit)
        self.names[key] = Named(display, K.name, self.unit, slot)
        make = self.maker(K, marks, values, lambda env, count: display)

        def step(env):
            env.world.named[slot] = make(env)
        syms = getattr(self, "last_whose_syms", {})
        field_syms = tuple((f, syms[f] if f in syms else SConst(K.starts[f], K.fields[f]) if f in K.starts else SConst(None, K.fields[f]))
                           for f in K.fields)
        adj_names = getattr(self, "last_thing_adj_names", ())
        step.sym = SCreate(K.name, slot, field_syms, tuple(adj_names), s.line, display=display)
        return self.changing(step)

    def no_article(self, s):
        """Refuse "There is dragon called ...": the noun needs its article."""
        tok = s.peek()
        k = 0
        while s.peek(k).kind == "WORD" and not s.peek(k).is_word("called", "whose", "new"):
            noun = self.nouns.get(s.peek(k).low)
            if noun and not noun[1] and tok.low not in KEYWORDS:
                written = article(tok.text)
                s.fail(f'A noun takes an article: "There is {written} ...".', tok, teach="article",
                       fix=swap(s.line, tok.col, tok.col, written[:-len(tok.text)]))
            k += 1
        s.fail('After "There is" comes "a" or "an" and a kind, as in "There is a dragon called Smaug".', tok,
               teach="thing_form")

    def create_new(self, s):
        """There is a new <kind> [called <text>] [whose ...]... .   (anywhere)"""
        s.next()  # there
        s.next()  # is
        if not s.eat_word("a", "an"):
            self.no_article(s)
        _, make = self.new_thing(s)
        step = lambda env: make(env)  # noqa: E731
        step.sym = self.last_new_thing_sym
        return self.changing(step)

    def new_thing(self, s):
        """'new [<adjective>]... <kind> [called <text>] [whose ...]...' to the end of the sentence.

        Returns (the kind, fn(env) -> the new Thing).
        """
        new = s.next()
        if self.workout is not None:
            s.fail("Working something out can't make new things.", new,
                   hint="Make it in a verb, or where the worked-out value is used.", teach="working_out")
        K, marks = self.thing_head(s)
        adj_names = tuple(getattr(self, "last_thing_adj_names", ()))
        kind = K.name
        self.affects("set", ("things", kind))
        display = ""
        if s.eat_word("called"):
            name = self.expr(s)
            self.need(s, name)
            if name.type != "text":
                s.fail_span(f"A name is text, but {name.text} is {self.describe(name.type)}.", name.span,
                            hint='Put a name in quotes: called "Puff".', teach="fit")
            name_fn = name.fn
            if name.literal:
                display = name.fn(None)
            name_of = lambda env, count: name_fn(env)
        else:
            word = K.word
            name_of = lambda env, count: f"{word} {count}"
        values = self.whose_parts(s, K, new)
        syms = getattr(self, "last_whose_syms", {})
        field_syms = tuple((f, syms[f] if f in syms else SConst(K.starts[f], K.fields[f]) if f in K.starts else SConst(None, K.fields[f]))
                           for f in K.fields)
        self.last_new_thing_sym = SCreate(K.name, None, field_syms, adj_names, s.line, display=display)
        return kind, self.maker(K, marks, values, name_of)

    def thing_head(self, s):
        """'[<adjective>]... <kind>' when a thing is made. Returns (Kind, stored adjectives)."""
        k = 0
        while True:
            tok = s.peek(k)
            if tok.kind != "WORD" or tok.is_word("called", "whose"):
                k = 0  # no kind ahead: let need_kind explain
                break
            if tok.low in self.nouns and not self.nouns[tok.low][1]:
                break
            k += 1
        adjectives = [s.next() for _ in range(k)]
        K = self.need_kind(s, s.next())
        if K.is_record:
            s.fail(f'{cap(article(K.word))} is a record, not a thing in the world: build one with "a {K.word} whose ...".',
                   s.toks[s.i - 1], teach="thing_form")
        marks = []
        adj_names = []
        for tok in adjectives:
            adj = K.adjectives.get(tok.low)
            if adj is None:
                self.hidden_adjective(s, tok, K)
                self.misspelt(s, tok, [a for a in K.adjectives if K.adjectives[a].stored], "unknown_adjective")
                s.fail(
                    f'I don\'t know what "{tok.text}" means for {article(K.word)}.', tok,
                    hint=f'Say first: "{article(K.word).capitalize()} can be {tok.text}."', teach="unknown_adjective",
                )
            if not adj.stored:
                s.fail(
                    f'"{tok.text}" is worked out from "{adj.source}", so it can\'t be given when {article(K.word)} is made.',
                    tok, hint="Only an adjective made with \"can be\" can be given to a new thing.", teach="new_thing",
                )
            marks.append(adj.mark)
            adj_names.append(adj.name)
            adj.used = True
        self.last_thing_adj_names = tuple(adj_names)
        return K, marks

    def inside_block(self, s, top):
        if s.peek(1).is_word("each"):
            return self.define_component(s, top)
        s.next()
        holder = self.expr(s)
        self.need(s, holder)
        if holder.type not in self.kinds or holder.type.startswith("\0facts:"):
            s.fail_span(f'"Inside" needs a thing, and {holder.text} is {self.describe(holder.type)}.', holder.span,
                        teach="props_of")
        self.end(s)
        slot = f"\0inside:{self.uid()}"
        hf = holder.fn
        self.inside_stack.append((lambda env, slot=slot: env.get(slot), holder.type, holder.text, s.line,
                                  SVar(slot, holder.text, holder.type)))
        saved_top = self.inside_top
        self.inside_top = top or saved_top
        in_comp = bool(self.comp_stack)
        try:
            body_scope = self.comp_stack[-1][1] if in_comp else (self.globals if self.inside_top else None)
            body = self.block(s.line.children, body_scope)
        finally:
            self.inside_stack.pop()
            self.inside_top = saved_top
        use_env = top or saved_top or in_comp

        def step(env):
            target = alive(hf(env))
            inner = env if use_env else Env(env)
            old_present = slot in inner.vars
            old_val = inner.vars.get(slot)
            inner.vars[slot] = target
            try:
                for sub in body:
                    sub(inner)
            finally:
                if old_present:
                    inner.vars[slot] = old_val
                else:
                    inner.vars.pop(slot, None)
        if may_wait(body):
            async def waiting(env):
                target = alive(hf(env))
                inner = env if use_env else Env(env)
                old_present = slot in inner.vars
                old_val = inner.vars.get(slot)
                inner.vars[slot] = target
                try:
                    await carry_out(body, inner)
                finally:
                    if old_present:
                        inner.vars[slot] = old_val
                    else:
                        inner.vars.pop(slot, None)
            step.waits = waiting
        bind_holder = SAssign("var", slot, None, holder.sym, s.line, val_type=holder.type)
        step.sym = SSeq((bind_holder,) + tuple(getattr(st, "sym", None) for st in body))
        return step

    def define_component(self, s, top):
        start = s.next()
        s.next()
        if not top or self.inside_stack or self.comp_stack:
            s.fail('"Inside each ..." belongs at the top level, not inside another block.', start, teach="top_level")
        ktok = s.next()
        K = self.need_kind(s, ktok)
        self.end(s)
        if K.unit is not self.unit:
            s.fail(f'Describe what goes inside each {K.word} in {K.unit.title}, where {article(K.word)} is defined.',
                   ktok, teach="shared")
        if K.made is not None:
            s.fail(f"{cap(article(K.word))} is already made on line {K.made.number}, so say what goes inside each "
                   f"{K.word} before that.", ktok, hint=f"Move this block above line {K.made.number}.", teach="thing_form")
        comp_scope = self.subject_scope(K.name)
        comp_parts = {}
        comp_kept = {}
        self.inside_stack.append((lambda env, k=K.name: env.get(k), K.name, f"the {K.word}", s.line, None))
        self.comp_stack.append((K, comp_scope, comp_parts, comp_kept))
        saved_top = self.inside_top
        self.inside_top = False
        try:
            body = self.block(s.line.children, comp_scope)
        finally:
            self.comp_stack.pop()
            self.inside_stack.pop()
            self.inside_top = saved_top
        kind_name = K.name

        def build(world, inst):
            comp_env = Env(world.globals)
            comp_env.vars[kind_name] = inst
            world._building_component.append(inst)
            try:
                for sub in body:
                    sub(comp_env)
            finally:
                world._building_component.pop()

        K.components.append(build)
        step = lambda env: None  # noqa: E731
        step.sym = SNoop()
        return step

    def whose_parts(self, s, K, at):
        values = {}
        syms = {}
        inside_field = None
        if self.inside_stack:
            holder_fn, holder_kind, holder_text, _, holder_sym = self.inside_stack[-1]
            matches = [f for f, t in K.fields.items()
                       if base(t) in self.kinds and base(t) != "\0thing" and self.is_subkind(holder_kind, base(t))]
            if not matches:
                s.fail(f"{cap(article(K.word))} has no property for {self.describe(holder_kind)}, so it can't be "
                       f'made inside {holder_text}.', at, teach="thing_form")
            if len(matches) > 1:
                s.fail(f"{cap(article(K.word))} has more than one property for {self.describe(holder_kind)} "
                       f"({join_words(matches)}), so \"Inside {holder_text}:\" doesn't know which to set.", at,
                       teach="thing_form")
            inside_field = matches[0]
            values[inside_field] = holder_fn
            if holder_sym is not None:
                syms[inside_field] = holder_sym
        first = True
        while not s.at_end():
            if not first:
                comma, conj = s.eat_punct(","), s.eat_word("and")
                if not (comma or conj):
                    s.fail('After a value comes "and whose ..." or the end of the sentence.', teach="thing_form")
            elif s.eat_punct(","):
                pass
            first = False
            if web_syntax.parse_inline_dressed_as(self, s, K, values, syms):
                continue
            s.expect_word("whose", teach="thing_form")
            match = self.match_words(s, K.fields)
            if not match:
                self.no_member(s, K.name)
            fname, count = match
            ftok = s.peek()
            for _ in range(count):
                s.next()
            if fname == inside_field:
                s.fail(f'"{fname}" is already given by the "Inside" block around this sentence.', ftok,
                       hint=f'Leave out "whose {fname} is ...".', teach="thing_form")
            if fname in values:
                s.fail(f'"{fname}" is given twice.', ftok, hint="Give each property once.", teach="thing_form")
            if fname in K.plural_fields and s.at_word("are"):
                s.next()
            elif s.at_word("are"):
                s.fail('After one thing, write "is", not "are".', s.peek(), teach="is_are",
                       fix=s.replace(s.peek(), "is"))
            else:
                s.expect_word("is", teach="thing_form")
            start = s.peek().col
            self.in_thing_whose += 1
            self.group_ended = None
            try:
                value = self.whole_value(s, K.fields.get(fname))
            finally:
                self.in_thing_whose -= 1
            if self.group_ended == s.i and s.next_whose():
                # "whose wage is the total wage of squires whose wage is more than $2 and whose mount ...":
                # the last "whose" could belong to the group or to the thing being made.
                text, end = s.line.text, s.prev_end(start)
                group = text[start:end]
                rest = text[s.peek().col:s.toks[-1].col].strip()
                readings = (f"  (1) {group} {rest}   (the group's)\n"
                            f"  (2) ({group}) {rest}   (the new {K.word}'s)")
                s.fail(f'This "whose" can belong to the group before it or to the new {K.word}:',
                       s.peek(), hint=readings + "\nPut brackets round the group, as in (2), to say it is the "
                       f"{K.word}'s; or give the group's filters before the thing is made, in a variable.",
                       teach="value_order", fix=swap(s.line, start, end, f"({group})"))
            want = K.fields[fname]
            if not self.fits(value.type, want):
                if base(value.type) == base(want):
                    self.need(s, value)
                s.fail_span(
                    f"{article(K.word).capitalize()}'s {fname} is {self.describe(want)}, "
                    f"but {value.text} is {self.describe(value.type)}.", value.span, teach="fit",
                )
            values[fname] = value.fn
            syms[fname] = value.sym
        self.last_whose_syms = syms
        missing = [f for f, t in K.fields.items()
                   if f not in values and f not in K.starts and not is_opt(t)
                   and not is_list(t) and not is_set(t) and not is_map(t)]
        if missing:
            s.fail(
                f"{article(K.word).capitalize()} also needs {join_words(article(m) for m in missing)}.", at,
                hint=f'Add: "whose {missing[0]} is ...".', teach="thing_form",
            )
        if K.made is None:
            K.made, K.made_by = s.line, self.verb
        return values

    def maker(self, K, marks, values, name_of):
        kind = K.name
        anc_kinds = [self.kinds[a] for a in reversed(self.ancestors(kind))]
        absent = [
            (f, K.starts[f] if f in K.starts else (
                () if is_list(t) and not is_opt(t)
                else EMPTY_SET if is_set(t) and not is_opt(t)
                else EMPTY_MAP if is_map(t) and not is_opt(t)
                else None
            ))
            for f, t in K.fields.items() if f not in values
        ]

        def make(env):
            world = env.world
            count = world.made[kind] = world.made.get(kind, 0) + 1
            name = name_of(env, count)
            fields = {f: fn(env) for f, fn in values.items()}
            for value in fields.values():
                if isinstance(value, Thing):
                    alive(value)
            fields.update(absent)
            thing = Thing(kind, name, fields, marks, world.new_serial())
            for rule in world.rules_for(kind):
                if not rule.fn(world, thing):
                    raise EnglishError(f'{name} would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       teach="rule_broken")
            builders = [b for ak in anc_kinds for b in ak.components]
            restore = world.snapshot(env) if builders else None
            try:
                for k in world.ancestors(kind):
                    world.things.setdefault(k, []).append(thing)
                if world.indexes:
                    world.added(thing)
                if world._building_component:
                    world.thing_parts.setdefault(id(world._building_component[-1]), []).append(thing)
                for build in builders:
                    build(world, thing)
            except Exception:
                if restore is not None:
                    restore()
                raise
            return thing
        return make

    # actions ------------------------------------------------------------

    def let(self, s):
        s.next()
        s.eat_word("the")
        toks = []
        while s.peek().kind == "WORD" and not s.at_word("be", "always"):
            toks.append(s.next())
        if not toks:
            s.fail('After "Let" comes the name of the variable, as in "Let the total be 0."', teach="let_form")
        declared = self.bracket_type(s) if s.eat_punct("(") else None
        fixed = bool(s.eat_word("always"))
        if s.peek().is_punct("=") and toks:
            eq = s.peek()
            name, value = self.new_name(toks), self.certain_value(s.toks[s.i + 1:-1])
            fix = swap(s.line, eq.col, eq.end, "be") if name and value and declared is None else None
            s.fail('EnglishScript writes "Let ... be", not "=".', eq,
                   hint="Write: " + full_stop(f"Let {name or '...'} be {value or '...'}"), teach="let_form", fix=fix)
        s.expect_word("be", hint='For example: "Let the total be 0."', teach="let_form")
        self.check_new_name(s, toks, "a name")
        name = " ".join(t.low for t in toks)
        self.name_is_new(s, name, toks[0], local=self.scope is not self.globals,
                         hint=f'To change it, write "Set {name} to ...".')
        self.not_an_adjective(s, toks, "the name of a variable")
        made_new = s.at_word("a", "an") and s.peek(1).is_word("new")
        if made_new:
            start = s.next().col
            kind, make = self.new_thing(s)
            value = self.stamp(s, Expr(kind, make), start)
        elif self.these_lines_end(s, s.i):
            value = self.these_lines(s)
        else:
            self.failing = self.keep_match = (s, s.i)
            value = self.must_succeed(s, self.whole_value(s, declared))
            self.keep_match = None
        self.end(s)
        if declared is None:
            if value.type == "nothing":
                s.fail_span(
                    "Nothing of what sort? I can't tell what this may hold later.", value.span,
                    hint=f'Say so in brackets: "Let {name} (number, if any) be nothing."', teach="let_form",
                )
            if value.type == SHARED:
                written = " ".join(t.text for t in toks)
                the = "the " if s.toks[1].is_word("the") else ""
                mends = [f'"Let {the}{written} ({word}) be {value.text}."' for word in self.sets_of(value)]
                self.which_set(s, value, hint="Say which in brackets: " + join_words(mends, "or"))
            declared = value.type
        elif not self.fits(value.type, declared):
            if base(value.type) == base(declared):
                self.need(s, value)
            s.fail_span(
                f'"{name}" is to hold {self.describe(declared)}, but {value.text} is {self.describe(value.type)}.',
                value.span, teach="fit",
            )
        self.kind_named(s, name, declared, (toks[0].col, toks[-1].end), "variable")
        self.made(name, "a variable", s.line)
        binding = Binding(name, declared, let=not fixed, fixed=fixed)
        if self.scope is self.globals:
            binding.unit = self.unit
            binding.slot = self.slot(name, self.unit)  # a private variable is kept apart from other files'
        slot = binding.slot
        self.scope.names[slot] = binding
        self.declare("variable", name, s.line, (toks[0].col, toks[-1].end - toks[0].col),
                     lambda: binding.reads > 0, type_=declared)
        if is_opt(declared) and not is_opt(value.type) and value.type != "nothing":
            self.present = self.present | {("var", slot)}
        self.note(f'"{name}" is {self.describe(declared)}')
        fn = value.fn

        def step(env):
            env.vars[slot] = fn(env)
        if made_new:
            self.changing(step)
            base_sym = self.last_new_thing_sym
            step.sym = SCreate(
                declared, None,
                base_sym.fields if base_sym is not None else (),
                base_sym.adjs if base_sym is not None else (),
                s.line, slot=slot,
                display=base_sym.display if base_sym is not None else "",
                var_name=name,
            )
        else:
            if fixed and self.scope is self.globals and value.sym is not None and self._is_pure_const_sym(value.sym):
                self.fixed_syms[slot] = value.sym
            step.sym = SAssign("var", slot, None, value.sym, s.line, name=name, val_type=declared, expr_text=value.text)
        return step

    def target(self, s):
        expr = self.primary(s, keep=True)
        kind = expr.target[0] if expr.target else None
        if kind == "item":  # "item 2 of the scores": what is changed is the list
            self.check_target(s, expr.target[1])
            return expr
        if kind == "entry":
            _, mapping, key, vt = expr.target
            self.check_target(s, mapping)
            mf, kf = mapping.fn, key.fn
            key_text, map_text = key.text, mapping.text
            def read_present(env, mf=mf, kf=kf, kt=key_text, mt=map_text):
                m = mf(env)
                k = kf(env)
                if k not in m:
                    raise EnglishError(f'There is no entry for {kt} in {mt}.', stage="run",
                                       recoverable=True, teach="missing_entry",
                                       hint='Insert it first with "Set the entry for ... in ... to ...".')
                return m.get(k)
            out = Expr(vt, read_present)
            out.span, out.text, out.declared = expr.span, expr.text, vt
            out.target = ("entry", mapping, key, vt)
            return out
        return self.check_target(s, expr)

    def check_target(self, s, expr):
        kind = expr.target[0] if expr.target else None
        if kind is None:
            s.fail_span(f"{cap(expr.text)} isn't something that can be changed: only a variable or a stored "
                        "property can be.", expr.span, teach="changeable")
        if kind == "prop":
            prop = expr.target[1]
            s.fail_span(
                f"{cap(expr.text)} is worked out by its definition, so it can't be changed directly.", expr.span,
                hint=f'It is worked out as: "{prop.name}" is {prop.source}.', teach="changeable",
            )
        if kind == "record_field":
            owner, fname, K = expr.target[1], expr.target[2], expr.target[3]
            s.fail_span(
                f"{cap(expr.text)} is a field of a record, which cannot be changed in place.", expr.span,
                hint=f'Make an updated copy instead: "Set {owner.text} to a copy of {owner.text} whose {fname} is ...".',
                teach="changeable",
            )
        if kind == "fixed":
            s.fail_span(f'{cap(expr.text)} was made with "always", so it can\'t be changed.', expr.span,
                        teach="changeable")
        if kind == "maybe":
            self.need(s, expr.target[1])
        if kind == "field":
            owner, fname, K = expr.target[1], expr.target[2], expr.target[3]
            kept = K.kept.get(fname)
            if kept is None and owner.key is not None and owner.key[0] == "thing":
                kept = self.kept_things.get((owner.key[1], fname))
            if kept is not None:
                s.fail_span(f"{cap(expr.text)} is kept in step by its own sentence ({where(kept)}: "
                            f"\"{kept.text.strip()}\"), so it can't be changed any other way.", expr.span,
                            hint="Change what it is kept as instead.", teach="kept")
        if self.workout is not None and (kind == "field" or expr.target[1] in self.globals.names):
            s.fail_span(
                f"Working something out can't change anything, and {expr.text} belongs to the world outside.",
                expr.span,
                hint="Do the change in a verb, or keep the working in a variable made inside this block.",
                teach="working_out",
            )
        return expr

    def store(self, expr):
        if expr.target[0] == "entry":
            _, mapping, key, _ = expr.target
            put_map = self.store(mapping)
            mf, kf = mapping.fn, key.fn
            return lambda env, value: put_map(env, mf(env).with_entry(kf(env), value))
        if expr.target[0] == "var":
            name = expr.target[1]
            return lambda env, value: env.set(name, value)
        _, owner, fname, K = expr.target
        owner_fn, ftype = owner.fn, expr.declared

        def put(env, value):
            thing = alive(owner_fn(env))
            if isinstance(value, Thing):
                alive(value)  # a property may not point at a removed thing
            old = thing.fields[fname]
            thing.fields[fname] = value
            for rule in env.world.rules_for(K.name):
                if not rule.fn(env.world, thing):
                    thing.fields[fname] = old
                    raise EnglishError(
                        f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                        hint=f"({thing.name}'s {fname} is {fmt(old, ftype)} and would become {fmt(value, ftype)}.)",
                        teach="rule_broken",
                    )
            if env.world.indexes:
                env.world.changed_field(thing, fname, old)
        return put

    def list_add(self, s, verb, target, value):
        """'Add <value> to <list>.': the list with the value put at the end."""
        if verb != "add":
            s.fail_span(f"{cap(target.text)} is a list, and an item is taken out of a list with \"Remove\": "
                        f"Remove {value.text} from {target.text}.", target.span, teach="list",
                        fix=self.whole(s, f"Remove {value.text} from {target.text}."))
        self.need(s, value)
        item = item_type(target.declared)
        if value.type != item:
            s.fail_span(f"{cap(target.text)} holds {self.plural_type(item)}, but {value.text} is "
                        f"{self.describe(value.type)}.", value.span, teach="fit")
        lf, vf = target.fn, value.fn
        return Expr(target.declared, lambda env: lf(env) + (vf(env),))

    def item_set(self, s, target, value):
        """'Set item <number> of <list> to <value>.': (the list's target, the list with that item replaced)."""
        _, items, number = target.target
        item = item_type(items.declared)
        self.need(s, value)
        if value.type != item:
            s.fail_span(f"{cap(items.text)} holds {self.plural_type(item)}, but {value.text} is "
                        f"{self.describe(value.type)}.", value.span, teach="fit")
        lf, nf, vf = items.fn, number.fn, value.fn
        shown = items.text

        def fn(env):
            values, n = lf(env), nf(env)
            if n.denominator != 1 or not 1 <= n <= len(values):
                raise EnglishError(f"There is no item {fmt(n, 'number')} of {shown}: it has "
                                   f"{len(values)} item{'' if len(values) == 1 else 's'}.", stage="run",
                                   recoverable=True, teach="missing_item",
                                   hint='Add an item to the end with "Add ... to ...".')
            at = int(n) - 1
            return values[:at] + (vf(env),) + values[at + 1:]
        return items, Expr(items.declared, fn)

    def linking(self, s, verb, link):
        """Refuse "Subtract $5 to ...", "Set x as 5", "Multiply x with 2": the verb's own
        linking word, with the correction."""
        tok = s.peek()
        wrong = tok.is_punct("=") or (tok.kind == "WORD" and tok.low in ("to", "from", "by", "with", "into",
                                                                         "onto", "as", "of", "in", "on", "is"))
        if wrong and not tok.is_word(link):
            s.fail(f'"{verb.capitalize()}" goes with "{link}": {verb.capitalize()} ... {link} ..., not "{tok.text}".',
                   tok, teach="linking_word", fix=swap(s.line, tok.col, tok.end, link))

    @staticmethod
    def except_assignment_ahead(s):
        tokens = s.toks
        return len(tokens) >= 3 and tokens[-2].is_word("except") and tokens[-3].is_punct(",")

    def except_assignment(self, s):
        s.next()
        target = self.target(s)
        if target.target[0] == "var":
            self.scope.find(target.target[1]).reads -= 1
        if target.target[0] in ("var", "field"):
            self.unread(target)
        self.linking(s, "set", "to")
        s.expect_word("to", hint='For example: "Set the total to 0."', teach="linking_word")
        value = self.whole_value(s, target.declared)
        s.expect_punct(",")
        s.expect_word("except")
        self.end(s)
        self.assignment_fit(s, target, value, value)
        branches = []
        result_type = value.type
        if not s.line.children:
            s.fail('Write at least one indented "Use ... for ..." sentence under this line.', teach="block")
        for line in s.line.children:
            self.line = line
            child = Sentence(line)
            if self.linting(line):
                self.lint.capital(line)
            self.needs_block(child, False)
            child.expect_word("use", hint='Write: Use the result for the key when the condition.')
            result = self.whole_value(child, target.declared)
            child.expect_word("for")
            key = self.whole_value(child, value.type)
            guard = self.condition(child) if child.eat_word("when") else None
            self.end(child)
            left = Expr(value.type, value.fn)
            left.text, left.span = value.text, key.span
            self.compare(child, "=", left, key)
            self.assignment_fit(child, target, result, result)
            if result.type == "nothing" or is_opt(result.type):
                result_type = target.declared
            branches.append((key.fn, guard.fn if guard else None, result.fn, key.sym, guard.sym if guard else None, result.sym))
        self.line = s.line
        vf = value.fn
        identity = value.type in self.kinds and not self.kinds[value.type].is_record

        def choose(env):
            original = vf(env)
            for key, guard, result, _, _, _ in branches:
                other = key(env)
                if (original is other if identity else original == other) and (guard is None or guard(env)):
                    return result(env)
            return original

        new = Expr(result_type, choose)
        new.text, new.span = value.text, value.span
        nested_syms = [value.sym] + [x for _, _, _, ks, gs, rs in branches for x in (ks, gs, rs)]
        new.sym = self._opaque_sym(result_type, '"except" assignments aren\'t followed yet', *nested_syms)
        if target.target[0] == "item":
            target, new = self.item_set(s, target, new)
        return self.finish_assignment(s, target, new, value)

    def assign(self, s):
        verb = s.next().low
        expr_text = None
        if verb == "set":
            if s.at_words("the", "entry", "for"):
                for _ in range(3):
                    s.next()
                key = self.primary(s)
                s.expect_word("in", hint='For example: Set the entry for "food" in the totals to $12.', teach="types")
                target = self.target(s)
                if not is_map(target.declared):
                    s.fail_span(f'"Set the entry for ... in ..." needs a map, but {target.text} is {self.describe(target.type)}.',
                                target.span, teach="types")
                kt, vt = map_types(target.declared)
                self.need(s, key)
                if not self.is_subkind(key.type, kt):
                    s.fail_span(f"{cap(target.text)} takes {self.type_text(kt)} keys, not {self.type_text(key.type)}.",
                                key.span, teach="fit")
                s.expect_word("to", hint='For example: Set the entry for "food" in the totals to $12.', teach="linking_word")
                val = self.must_succeed(s, self.whole_value(s, vt))
                self.need(s, val)
                if not self.fits(val.type, vt):
                    s.fail_span(f"{cap(target.text)} holds {self.describe(vt)} values, not {self.describe(val.type)}.",
                                val.span, teach="fit")
                self.end(s)
                mf, kf, vf = target.fn, key.fn, val.fn
                new = Expr(target.declared, lambda env, mf=mf, kf=kf, vf=vf: mf(env).with_entry(kf(env), vf(env)))
                return self.finish_assignment(s, target, new, val)
            target = self.target(s)
            if target.target[0] == "var":
                self.scope.find(target.target[1]).reads -= 1
            if target.target[0] in ("var", "field"):
                self.unread(target)
            self.linking(s, "set", "to")
            s.expect_word("to", hint='For example: "Set the total to 0."', teach="linking_word")
            self.failing = (s, s.i)
            if self.these_lines_end(s, s.i):
                new = value = self.these_lines(s)
            else:
                new = value = self.must_succeed(s, self.whole_value(s, target.declared))
            if target.target[0] == "item":
                target, new = self.item_set(s, target, value)
        elif verb in ("add", "subtract"):
            value = self.expr(s)
            to_file = s.at_words("to", "the", "file") and (
                base(value.type) == "text" or not self.match_words(s, self.scope.visible(), 2)
            )
            if verb == "add" and to_file:
                # Text can't be added up, and no variable is called "file ...", so this is
                # "Add <text> to the file <text>." (file_write refuses anything but text).
                for _ in range(3):
                    s.next()
                return self.file_write(s, value, append=True)
            link = "to" if verb == "add" else "from"
            self.linking(s, verb, link)
            s.expect_word(link, hint=f'For example: "{verb.capitalize()} 1 {link} the total."', teach="linking_word")
            target = self.target(s)
            if target.target[0] == "item":
                s.fail_span(f"{cap(target.text)} is one item: to change it, write \"Set {target.text} to ...\".",
                            target.span, teach="list")
            if is_list(target.declared):
                new = self.list_add(s, verb, target, value)
            elif is_set(target.declared):
                if verb != "add":
                    s.fail('Use "Remove <item> from <set>." to take an item out of a set.', s.toks[0], teach="list")
                self.need(s, value)
                it = set_item_type(target.declared)
                if not self.fits(value.type, it):
                    s.fail_span(f"{cap(target.text)} holds {self.plural_type(it)}, not {self.describe(value.type)}.",
                                value.span, teach="fit")
                sf, vf = target.fn, value.fn
                new = Expr(target.declared, lambda env, sf=sf, vf=vf: sf(env).with_item(vf(env)))
            else:
                new = self.arith(s, "+" if verb == "add" else "-", target, value)
                if verb == "subtract":
                    expr_text = f"{target.text} - {value.text}"
                self.adding = True
        else:
            target = self.target(s)
            self.linking(s, verb, "by")
            s.expect_word("by", hint=f'For example: "{verb.capitalize()} the total by 2."', teach="linking_word")
            value = self.expr(s)
            new = self.arith(s, "*" if verb == "multiply" else "/", target, value)
        self.end(s)
        return self.finish_assignment(s, target, new, value, expr_text=expr_text)

    def assignment_fit(self, s, target, new, value):
        want = target.declared
        if not self.fits(new.type, want):
            if base(new.type) == base(want):
                self.need(s, value)
            s.fail_span(
                f"{cap(target.text)} is {self.describe(want)}, but that would make it {self.describe(new.type)}.",
                value.span, teach="fit",
            )

    def finish_assignment(self, s, target, new, value, expr_text=None):
        self.assignment_fit(s, target, new, value)
        want = target.declared
        # Whatever was known about this property or variable no longer holds.
        if target.target[0] == "var":
            self.forget(("var", target.target[1]))
        elif target.target[0] == "entry":
            inner = target.target[1]
            if inner.target[0] == "var":
                self.forget(("var", inner.target[1]))
            elif inner.target[0] == "field":
                self.forget(("field", inner.target[2]))
        else:
            self.forget(("field", target.target[2]))
        if target.key is not None and is_opt(want) and new.type != "nothing" and not is_opt(new.type):
            self.present = self.present | {target.key}
        put, fn = self.store(target), new.fn
        step = lambda env: put(env, fn(env))  # noqa: E731
        adding, self.adding = self.adding, False
        self.changed_by(target, adding)
        if adding and target.target[0] in ("var", "field"):
            step = self.held_add(target, step)
        # An adjective may read a property or a top-level variable, never a variable of a block.
        if target.target[0] != "var" or target.target[1] in self.globals.names:
            self.changing(step)
        if target.target[0] == "field":
            step.focus = target.target[1].fn  # it changes one property of one thing
        shown_text = expr_text or new.text or value.text
        if target.target[0] == "var":
            step.sym = SAssign("var", target.target[1], None, new.sym, s.line, val_type=want, expr_text=shown_text)
        elif target.target[0] == "field":
            step.sym = SAssign("field", target.target[1].sym, target.target[2], new.sym, s.line,
                               thing_kind=target.target[3].name, val_type=want, expr_text=shown_text)
        else:
            step.sym = SNoop(exprs=(new.sym,) if new.sym is not None else ())
        return step

    def say(self, s):
        if self.workout is not None:
            s.fail("Working something out can't say anything.",
                   hint="Say it from a verb, or where the worked-out value is used.", teach="working_out")
        s.next()
        if s.at_words("a", "blank", "line") and s.peek(3).kind == "END":
            return self.blank_line(s)
        value = self.expr(s)
        to_err = False
        if s.at_words("to", "the", "error", "stream"):
            for _ in range(4):
                s.next()
            to_err = True
        self.end(s)
        self.sayable(s, value)
        if not to_err and value.text == '""' and self.linting(s.line):
            self.lint.warn(s.line, s.toks[0].col, value.span[1] - s.toks[0].col,
                           'An empty line is said with "Say a blank line.".', None, "blank_line",
                           swap(s.line, value.span[0], value.span[1], "a blank line"))
        fn, type_ = value.fn, value.type
        if to_err:
            step = lambda env: env.world.err(fmt(fn(env), type_))  # noqa: E731
        else:
            step = lambda env: env.world.out(fmt(fn(env), type_))  # noqa: E731
        step.sym = SNoop(exprs=(value.sym,) if value.sym is not None else ())
        return step

    def blank_line(self, s):
        s.next()
        if any(self.match_words(s, view) == ("blank line", 2) for view in (self.scope.visible(), self.names,
                                                                             self.workouts)):
            s.fail_span('"Say a blank line." can be read two ways: as an empty line, or as saying "blank line", '
                        "which is a name here.", (s.toks[1].col, s.toks[3].end),
                        hint='For an empty line, write: Say "".', teach="blank_line")
        step = lambda env: env.world.out("")  # noqa: E731
        step.sym = SNoop()
        return step

    def answer(self, s):
        """The answer is <expression>.  Ends a "To work out" block or a verb with ", giving (...):"."""
        s.next()
        s.next()
        returning = self.workout is not None or (self.verb is not None and self.verb.return_type is not None)
        if not returning:
            s.fail('"The answer is" belongs inside a "To work out ...:" block or a verb with ", giving (...):".',
                   s.toks[0], hint='To show a value, write "Say ..." instead.', teach="answer_place")
        s.expect_word("is", teach="answer_place")
        value = self.answer_value(s)
        fn = value.fn

        def step(env):
            raise _Answer(fn(env))
        step.answers = step.leaves = True
        step.sym = SReturn(value.sym, s.line)
        return step

    def answer_value(self, s):
        want_type = self.workout.type if self.workout is not None else self.verb.return_type
        owner_label = f"The {self.workout.name}" if self.workout is not None else f'"{self.verb.verb}"'
        value = self.these_lines(s) if self.these_lines_end(s, s.i) else self.whole_value(s, want_type)
        self.end(s)
        if not self.fits(value.type, want_type):
            if base(value.type) == base(want_type):
                self.need(s, value)
            verb_word = "is" if self.workout is not None else "gives"
            s.fail_span(
                f"{owner_label} {verb_word} {self.describe(want_type)}, but {value.text} is {self.describe(value.type)}.",
                value.span, teach="fit",
            )
        return value

    def one_loop(self, s, phrase):
        if not self.loops:
            s.fail(f'"{phrase}." needs a loop around it.', s.toks[0], teach="one_loop")
        if len(self.loops) > 1:
            s.fail(
                f'"{phrase}." could mean either of the loops around it.', s.toks[0],
                hint='Move the inner loop into its own verb, and use "Stop." there.', teach="one_loop",
            )
        return self.loops[-1]

    # what sentences read and change (section 12.7, rule 2) -----------------

    @contextmanager
    def recording(self, effects):
        self.recorders.append(effects)
        try:
            yield effects
        finally:
            self.recorders.pop()

    def affects(self, how, key, binding=None):
        """Note that the sentence reads (`how` None) or changes ("add" or "set") `key`."""
        for effects in self.recorders:
            if binding is not None and self.belongs(binding, effects.boundary):
                continue
            if how is None:
                effects.reads.append((key, self.line))
            else:
                effects.changes.append((key, how, self.line))

    def belongs(self, binding, boundary):
        """Was `binding` made inside the scope `boundary`?"""
        scope = self.scope
        while scope is not None:
            if any(b is binding for b in scope.names.values()):
                return True
            if scope is boundary:
                return False
            scope = scope.parent
        return False

    def merge_effects(self, effects, args=None):
        tags = {name: self.owner_tag(value) for name, value in args.items()} if args is not None else None
        for recorder in self.recorders:
            recorder.merge(effects, self.line, tags)

    def owner_tag(self, owner):
        key = owner.key
        if key is not None and key[0] == "thing":
            return key
        if key is not None and key[0] == "var":
            if key[1] in self.own_things:
                return "own"
            active = self.verb or self.workout
            if active is not None and any(p.name == key[1] for p in active.params):
                return ("role", key[1])
        return None

    def target_key(self, target):
        if target.target[0] == "entry":
            return self.target_key(target.target[1])
        if target.target[0] == "var":
            binding = self.scope.find(target.target[1])
            return ("var", binding), binding
        if target.target[0] == "field":
            _, owner, name, K = target.target
            return ("field", K.name, name, self.owner_tag(owner)), None
        return None, None

    def unread(self, target):
        key, _ = self.target_key(target)
        if key is None:
            return
        for effects in self.recorders:
            for k in range(len(effects.reads) - 1, -1, -1):
                if effects.reads[k][0] == key:
                    del effects.reads[k]
                    break

    def changed_by(self, target, adding):
        key, binding = self.target_key(target)
        if key is None:
            return
        if adding:
            self.unread(target)
        self.affects("add" if adding else "set", key, binding)
        if self.strand_scope is not None and binding is not None and binding.slot not in self.globals.names \
                and not self.belongs(binding, self.strand_scope):
            raise EnglishError(f'"Meanwhile" sees {target.text} as it was when it started, so it can\'t change it.',
                               self.line, hint="Change a property of a thing, or a top-level variable, instead.",
                               teach="strands")

    @staticmethod
    def held_add(target, step):
        """An Add or a Subtract that a waiting Try holding its changes keeps as the amount added."""
        if target.target[0] == "var":
            slot = target.target[1]
            key = lambda env: ("var", slot)  # noqa: E731
        else:
            owner_fn, name = target.target[1].fn, target.target[2]
            key = lambda env: (owner_fn(env), name)  # noqa: E731
        now = target.fn

        def held(env):
            hold = env.world.hold
            if hold is None:
                step(env)
                return
            old = now(env)
            step(env)
            hold.added(key(env), now(env) - old)
        for name in ("changes", "focus"):
            if hasattr(step, name):
                setattr(held, name, getattr(step, name))
        return held

    def with_reactions(self, effects):
        """The effects, with those of every reaction to a kind whose things they change."""
        kinds = {key[1] for key, _, _ in effects.changes if key[0] in ("field", "mark")}
        touches_global = any(key[0] in ("var", "things", "file", "library") for key, _, _ in effects.changes)
        whole = Effects()
        whole.reads, whole.changes = list(effects.reads), list(effects.changes)
        fired = set()
        nonlocal_ids = {id(e) for e in self.nonlocal_reactions}
        changed = True
        while changed:
            changed = False
            for reacting, extra in self.reaction_effects:
                if id(extra) in fired:
                    continue
                triggers = (touches_global and id(extra) in nonlocal_ids) or any(
                    reacting == k or self.is_subkind(k, reacting) or self.is_subkind(reacting, k)
                    for k in kinds
                )
                if not triggers:
                    continue
                fired.add(id(extra))
                changed = True
                whole.merge(extra, None)
                for key, _, _ in extra.changes:
                    if key[0] in ("field", "mark"):
                        kinds.add(key[1])
                    elif key[0] in ("var", "things", "file", "library"):
                        touches_global = True
        return whole

    def check_conflicts(self):
        """Section 12.7, rule 2: strands that may happen in either order must not clash."""
        for line, strands, how, starts in self.conflict_checks:
            whole = [self.with_reactions(effects) for effects in strands]
            for a in range(len(whole)):
                for b in range(a + 1, len(whole)):
                    conflict = self.conflict(whole[a], whole[b], how)
                    if conflict is not None:
                        self.refuse_conflict(line, starts, a, b, conflict, how)

    def conflict(self, one, other, how):
        own_differs = how == "together"
        for first, second in ((one, other), (other, one)):
            for key, way, _ in first.changes:
                for read, _ in second.reads:
                    if same_place(key, read, own_differs):
                        return key, "reads"
                if how == "first":
                    continue
                for changed, also, _ in second.changes:
                    if same_place(key, changed, own_differs) and not (
                            way == also == "add" and not self.ruled(key)
                            and not any(same_place(key, r, own_differs) for r, _ in one.reads + other.reads)):
                        return key, "changes"
        return None

    def ruled(self, key):
        return key[0] == "field" and key[1] in self.kinds and bool(self.kinds[key[1]].rules)

    def refuse_conflict(self, line, starts, a, b, conflict, how):
        key, what = conflict
        said = self.said_key(key)
        if how == "together":
            message = f"Two strands of this loop could clash over {said}: one changes it while another {what} it."
            hint = "Strands of one loop must not depend on their order. Change only the loop's own thing in each."
        else:
            first, second = starts[a], starts[b]
            if how == "first":
                message = (f'The sentences on lines {first.number} and {second.number} could clash over {said}: one '
                           "changes it while the other reads it, and which goes first is not fixed.")
                hint = '"Whichever finishes first" lets strands change the same things, but not read what another changes.'
            else:
                message = (f'The sentences on lines {first.number} and {second.number} could clash over {said}: one '
                           f"changes it while the other {what} it, so the result would depend on which went first.")
                hint = 'Put them one after the other, outside "At the same time:", if the order matters.'
        raise EnglishError(message, line, line.indent, len(line.text) - line.indent, hint, teach="strands")

    @staticmethod
    def said_key(key):
        if key[0] == "var":
            return f'"{key[1].name}"'
        if key[0] == "field":
            return "a property" if key[2] == "*" else f'"{key[2]}"'
        if key[0] == "mark":
            return "an adjective" if key[2] == "*" else f'"{key[2]}"'
        if key[0] == "things":
            return "which things there are"
        return f"the {key[1]} library"

    # time, and doing things at once (section 12) ---------------------------

    def strand_form(self, s, what):
        """Refuse waiting, or strands, where they can't be."""
        self.timed = True
        if what != "Meanwhile":
            self.strands_started = self.strands_started or what != "Wait"
        if self.workout is not None or self.defining:
            s.fail(f'Working something out takes no time, so "{what}" can\'t be used here.', s.toks[0],
                   hint="Use it in a verb, or in a sentence of the program.", teach="strand_place")
        if what != "Meanwhile" and self.verb is not None and self.verb.verb == "whenever":
            s.fail(f'A reaction is carried out at once, so "{what}" can\'t be used inside one.', s.toks[0],
                   hint='Start the work that waits with "Meanwhile:".', teach="strand_place")

    def time_value(self, s, after):
        value = self.expr(s)
        self.need(s, value)
        if value.type != "time":
            s.fail_span(f'After "{after}" comes a length of time, such as 3 seconds, but {value.text} is '
                        f"{self.describe(value.type)}.", value.span,
                        hint=f"To get a time from a number, multiply: {value.text} * 1 second.", teach="time")
        return value.fn

    def wait(self, s):
        """Wait <time>.   Wait until <condition>."""
        s.next()
        self.strand_form(s, "Wait")
        line = s.line
        if s.eat_word("until"):
            cond = self.condition(s).fn
            self.end(s)

            async def waiting(env):
                if not await awaited(cond, env):
                    await Pause(("until", lambda: cond(env), line))
        else:
            seconds = self.time_value(s, "Wait")
            self.end(s)

            async def waiting(env):
                length = await awaited(seconds, env)
                if length < 0:
                    raise EnglishError(f"I can't wait {fmt(length, 'time')}.", stage="run", recoverable=True,
                                       teach="time")
                strands = env.world.strands
                await Pause(("time", strands.now() + length))
        self.forget_after_verb()
        step = lambda env: cannot_wait(env)  # noqa: E731
        step.waits = waiting
        step.sym = SOpaque('"Wait"', line)
        return step

    def meanwhile(self, s):
        """Meanwhile:   Its block is a strand of its own; the sentence after it goes on at once."""
        s.next()
        self.end(s)
        self.strand_form(s, "Meanwhile")
        if self.trying:
            s.fail('"Meanwhile" can\'t be used inside a "Try" block, whose held changes it could not share.',
                   s.toks[0], hint='Start it before the "Try", or after it.', teach="strand_place")
        scope = Scope(self.scope)
        saved = (self.loops, self.verb, self.strand_scope, self.present)
        self.loops, self.strand_scope = [], scope
        if self.verb is None or self.verb.verb == "whenever":
            self.verb = Proc("meanwhile", [], s.line)
        try:
            body = self.block(s.line.children, scope)
        finally:
            self.loops, self.verb, self.strand_scope, self.present = saved
        self.forget_after_verb()

        async def strand(frame):
            try:
                await carry_out(body, frame)
            except _StopVerb:
                pass

        def step(env):
            world = env.world
            frame = Env(world.globals)
            chain = env
            while chain is not None and chain is not world.globals:
                for name, value in chain.vars.items():
                    frame.vars.setdefault(name, value)
                chain = chain.parent
            if world.strands is None:
                cannot_wait(env)
            world.strands.begin(strand(frame))
        step.sym = SOpaque('"Meanwhile"', s.line)
        return step

    def together(self, s):
        """At the same time:   Each sentence of its block is a strand; all finish before the next sentence."""
        for _ in range(4):
            s.next()
        self.end(s)
        self.strand_form(s, "At the same time")
        lines = s.line.children
        for line in lines:
            if line.tokens[0].is_word("let"):
                self.line = line
                Sentence(line).fail('"Let" can\'t be used directly inside "At the same time": the variable would '
                                    "belong to a strand that ends with that sentence.", line.tokens[0],
                                    hint='Make it with "Let" before the block.', teach="strands")
        effects = Effects(Scope(self.scope))
        with self.recording(effects):
            steps = self.block(lines, effects.boundary)
        starts = [line for line in lines if any(step.line is line for step in steps)]
        self.conflict_checks.append((s.line, effects.split(starts), "same", starts))
        self.forget_after_verb()

        async def waiting(env):
            await join(env.world.strands, [strand_of(step, Env(env)) for step in steps])
        step = lambda env: cannot_wait(env)  # noqa: E731
        step.waits = waiting
        step.sym = SOpaque('"At the same time"', s.line)
        return step

    def together_step(self, name, items, loop, body, group, pos_name=None):
        async def round_alone(inner):
            await round_of(body, inner, loop)

        async def waiting(env):
            rounds = []
            idx = 0
            for thing in await awaited(items, env):
                if group and thing.removed:
                    continue
                idx += 1
                inner = Env(env)
                inner.vars[name] = thing
                if pos_name is not None:
                    inner.vars[pos_name] = Fraction(idx)
                rounds.append(round_alone(Env(inner)))
            await join(env.world.strands, rounds)
        step = lambda env: cannot_wait(env)  # noqa: E731
        step.waits = waiting
        step.sym = SOpaque('"For each ... at the same time"', None)
        return step

    def every(self, s):
        """Every <time> until <condition>:   Wait the time; finish if the condition holds; else the block."""
        s.next()
        self.strand_form(s, "Every")
        seconds = self.time_value(s, "Every")
        s.expect_word("until", hint='For example: "Every 10 seconds until the rounds is 3:"', teach="time")
        mark = s.i

        def head():
            s.i = mark
            found = self.condition(s)
            self.end(s)
            return Expr("truth", found.fn)
        loop, body, found = self.loop_body(s.line.children, head=head)
        cond = found.fn

        async def waiting(env):
            length = await awaited(seconds, env)
            strands = env.world.strands
            while True:
                await Pause(("time", strands.now() + length))
                if await awaited(cond, env):
                    return
                if not await round_of(body, Env(env), loop):
                    return
        self.forget_after_verb()
        step = lambda env: cannot_wait(env)  # noqa: E731
        step.waits = waiting
        step.sym = SOpaque('"Every"', s.line)
        return step

    def whichever(self, s):
        """Whichever finishes first:   Each sentence is a strand; the first to finish well wins."""
        for _ in range(3):
            s.next()
        self.end(s)
        self.strand_form(s, "Whichever finishes first")
        lines = s.line.children
        effects = Effects(Scope(self.scope))
        with self.recording(effects):
            self.in_whichever += 1
            try:
                steps = self.block(lines, effects.boundary)
            finally:
                self.in_whichever -= 1
        starts = [line for line in lines if any(step.line is line for step in steps)]
        self.conflict_checks.append((s.line, effects.split(starts), "first", starts))
        self.forget_after_verb()

        async def waiting(env):
            world = env.world
            strands = world.strands
            race = Race()
            for step in steps:
                strand = strands.begin(racer(world, race, step, Env(env)), alone=False)
                strand.hold = HeldChanges(world)
                strand.limits = list(strands.current.limits)
                race.strands.append(strand)
            await Pause(("race", race))
            if race.winner is None:
                raise race.strands[-1].failure
        step = lambda env: cannot_wait(env)  # noqa: E731
        step.waits = waiting
        step.sym = SOpaque('"Whichever finishes first"', s.line)
        return step

    def stop(self, s):
        s.next()
        if s.eat_word("repeating"):
            self.end(s)
            found = self.one_loop(s, "Stop repeating")
            found["stops"].append(self.present)
            loop = found["id"]

            def step(env):
                raise _StopLoop(loop)
            step.leaves = True
            step.sym = SLoopCtrl("stop", loop, s.line)
            return step
        if s.at_words("at", "this"):
            return self.stop_at(s)
        self.end(s)
        if self.workout is not None:
            s.fail('Inside "To work out", finish with "The answer is ...".', s.toks[0], teach="answer_paths")
        if self.verb is None:
            s.fail(
                '"Stop." ends a verb, and this sentence isn\'t inside one.', s.toks[0],
                hint='To leave a loop, write "Stop repeating." To finish altogether, write "End the program."',
                teach="place",
            )

        if self.verb is not None and self.verb.return_type is not None:
            s.fail('"Stop." leaves a returning verb without an answer.', s.toks[0],
                   hint='Return a value with "The answer is ..." instead.', teach="answer_paths")

        def step(env):
            raise _StopVerb()
        step.leaves = True
        step.sym = SReturn(None, s.line, is_stop=True)
        return step

    def loop_named(self, s, tok):
        """The loop whose noun starts at the cursor: "Skip this knight." and "Stop at this knight."."""
        match = self.match_words(s, [loop["noun"] for loop in self.loops if loop["noun"]])
        if not match:
            s.next()
            self.end(s)
            nouns = [loop["noun"] for loop in self.loops if loop["noun"]]
            close = close_words(tok.text, nouns)
            s.fail(f'There is no "For each {tok.text}" around this sentence.', tok, teach="leaving_form",
                   hint=("Loops around it: " + ", ".join(f'"For each {n}"' for n in nouns) + ".") if nouns
                   else 'No "For each" is around it: to go on to the next round, write "Skip this round."',
                   fix=s.replace(tok, close[0]) if len(close) == 1 and " " not in close[0] else None)
        for _ in range(match[1]):
            s.next()
        self.end(s)
        return [loop for loop in self.loops if loop["noun"] == match[0]][-1]

    def stop_at(self, s):
        """Stop at this <noun>.  Ends the For each loop of that noun, from anywhere inside it."""
        s.next()
        s.next()
        tok = s.peek()
        if tok.kind != "WORD":
            s.fail('After "Stop at this" comes the noun of a For each, as in "Stop at this treasure.".', tok,
                   teach="leaving_form")
        found = self.loop_named(s, tok)
        if found.get("together"):
            s.fail(f'"For each {found["noun"]} at the same time" has strands, not one round after another, so it '
                   "can't be stopped at one of them.", tok, teach="leaving_form")
        found["stops"].append(self.present)
        loop = found["id"]

        def step(env):
            raise _StopLoop(loop)
        step.leaves = True
        step.sym = SLoopCtrl("stop", loop, s.line)
        return step

    def skip(self, s):
        s.next()
        s.expect_word("this", hint='Write "Skip this round." or, in a For each, "Skip this dragon."',
                      teach="leaving_form")
        tok = s.peek()
        if tok.kind != "WORD":
            s.fail('After "Skip this" comes "round", or the noun of a For each.', tok, teach="leaving_form")
        if tok.low == "round":
            s.next()
            self.end(s)
            found = self.one_loop(s, "Skip this round")
            if found["noun"]:
                s.fail('A "For each" has no rounds.', tok, teach="leaving_form",
                       fix=s.replace(tok, found["noun"]))
        else:
            found = self.loop_named(s, tok)
        found["skips"].append(self.present)
        loop = found["id"]

        def step(env):
            raise _SkipRound(loop)
        step.leaves = True
        step.sym = SLoopCtrl("skip", loop, s.line)
        return step

    def end_program(self, s):
        s.next()
        if s.at_end() or s.at_word("if", "for", "while", "repeat", "loop", "to", "try", "each", "of"):
            s.fail(f'"{s.line.text[s.toks[0].col:s.prev_end(0) if s.at_end() else s.peek().end].strip()}" '
                   "isn't needed in EnglishScript.", s.toks[0],
                   hint='A block ends where the indentation ends: just stop indenting.\n'
                        'To finish the whole program, write "End the program.".', teach="block_end")
        s.expect_word("the", hint='Write "End the program."', teach="leaving_form")
        s.expect_word("program", hint='Write "End the program."', teach="leaving_form")
        status_expr = None
        if s.at_words("with", "status"):
            s.next()
            s.next()
            status_expr = self.expr(s)
            self.need(s, status_expr)
            if status_expr.type != "number":
                s.fail_span(f"An exit status is a whole number from 0 to 255, not {self.describe(status_expr.type)}.",
                            status_expr.span, teach="fit")
        self.end(s)
        if self.workout is not None:
            s.fail('Inside "To work out", finish with "The answer is ...".', s.toks[0], teach="answer_paths")
        if status_expr is None:
            def step(env):
                raise _EndProgram(0)
        else:
            sf = status_expr.fn
            def step(env, sf=sf):
                n = Fraction(sf(env))
                if n.denominator != 1 or not 0 <= n <= 255:
                    raise EnglishError(f"Exit status must be a whole number from 0 to 255, not {fmt(n, 'number')}.",
                                       stage="run", recoverable=True, teach="rounding")
                raise _EndProgram(int(n))
        step.leaves = True
        step.sym = SFail("end", s.line)
        return step

    def no_change_here(self, s, what):
        """Refuse a sentence that changes the world inside "To work out"."""
        if self.workout is not None:
            s.fail(f"Working something out can't {what}.", s.toks[0],
                   hint="Do it in a verb, or where the worked-out value is used.", teach="working_out")

    def fail_because(self, s):
        """Fail because <text>.  A problem of the program's own, which "Try:" can recover from.
        Fail again.  Inside "If that fails:": the same problem, passed on unchanged."""
        s.next()
        if s.at_word("again"):
            again = s.next()
            self.end(s)
            if not self.scope.find(PROBLEM_ERROR):
                s.fail('"Fail again." passes on the problem of an "If that fails:" block, so it belongs inside one.',
                       again, hint='To raise a problem of your own, write "Fail because ...".', teach="place")

            def step(env):
                error = env.get(PROBLEM_ERROR)
                raise EnglishError(error.message, stage="run", recoverable=True, teach=error.key, hint=error.hint,
                                   problem=error.kind, own=error.own)
            step.answers = step.leaves = True
            step.sym = SFail("again", s.line)
            return step
        s.expect_word("because", hint='For example: "Fail because "the gate is shut"."', teach="fail_form")
        raise_it = self.failure(s)
        self.end(s)

        def step(env):
            raise raise_it(env)
        # A path that fails never falls off the end, so in "To work out" it
        # needs no answer of its own.
        step.answers = step.leaves = True
        step.sym = SFail(None, s.line)
        return step

    def failure(self, s):
        """What follows "fail because": a text, or "of <kind>[, saying <text>]". Gives env -> the problem."""
        if not s.eat_word("of"):
            rf = self.reason(s).fn
            return lambda env: EnglishError(rf(env), stage="run", recoverable=True, teach="fail")
        key, said, _ = self.problem_named(s, raised=True)
        name, slot = said.split(" ", 1)[1], key[1]
        if s.eat_punct(","):
            s.expect_word("saying", hint=f'For example: "Fail because of {said}, saying "what went wrong"."',
                          teach="problem_kind_form")
            rf = self.reason(s).fn
        else:
            text = cap(said) + "."
            rf = lambda env: text  # noqa: E731
        return lambda env: EnglishError(rf(env), stage="run", recoverable=True, teach="fail", problem=name, own=slot)

    def reason(self, s):
        reason = self.expr(s)
        self.need(s, reason)
        if reason.type != "text":
            s.fail_span(f"The reason is text, but {reason.text} is {self.describe(reason.type)}.", reason.span,
                        hint='Put the reason in quotes, or fill it in: "the count is {the count}".', teach="fit")
        return reason

    def now(self, s):
        """Now <thing> is [not] <stored adjective>."""
        s.next()
        self.no_change_here(s, "change anything")
        thing = self.expr(s)
        self.need(s, thing)
        if thing.type not in self.kinds or self.kinds[thing.type].is_record:
            s.fail_span(f"{cap(thing.text)} is {self.describe(thing.type)}, so it has no stored adjectives.", thing.span,
                        teach="props_of")
        K = self.kinds[thing.type]
        s.expect_word("is", hint='For example: "Now Robin is sworn."', teach="adjective_form")
        negated = bool(s.eat_word("not"))
        atok = s.next()
        adj = K.adjectives.get(atok.low) if atok.kind == "WORD" else None
        if adj is None:
            self.hidden_adjective(s, atok, K)
            self.misspelt(s, atok, [a for a in K.adjectives if K.adjectives[a].stored], "unknown_adjective")
            s.fail(
                f'I don\'t know what "{atok.text}" means for {article(K.word)}.', atok,
                hint=f'To store it, say first: "{article(K.word).capitalize()} can be {atok.text}."',
                teach="unknown_adjective",
            )
        if not adj.stored:
            s.fail(
                f'"{atok.text}" is worked out from "{adj.source}", so "Now" can\'t change it.', atok,
                hint='Change what it is worked out from, or describe it with "can be" instead.', teach="changeable",
            )
        kept = K.kept.get(("adjective", adj.name))
        if kept is not None:
            s.fail(f'"{atok.text}" is kept in step by its own sentence ({where(kept)}: "{kept.text.strip()}"), so '
                   '"Now" can\'t change it.', atok, hint="Change what it is kept as instead.", teach="kept")
        self.end(s)
        self.note(f'"{atok.text}" → {adj.source}')
        tf, name = thing.fn, adj.mark
        adj.used = True
        self.affects("set", ("mark", K.name, adj.mark, self.owner_tag(thing)))

        def step(env):
            target = alive(tf(env))
            if negated:
                target.marks.discard(name)
            else:
                target.marks.add(name)
        step.focus = tf  # it changes a stored adjective of one thing
        step.sym = SSetAdj(thing.sym, adj.name, not negated, s.line)
        return self.changing(step)

    def remove(self, s):
        """Remove <thing>.  It leaves every group; "if any" properties that pointed at it become nothing."""
        s.next()
        if s.at_words("the", "entry", "for"):
            for _ in range(3):
                s.next()
            key = self.primary(s)
            s.expect_word("from", hint='For example: Remove the entry for "food" from the totals.', teach="types")
            target = self.target(s)
            self.end(s)
            if not is_map(target.declared):
                s.fail_span(f'"Remove the entry for ... from ..." needs a map, but {target.text} is {self.describe(target.type)}.',
                            target.span, teach="types")
            kt, _ = map_types(target.declared)
            self.need(s, key)
            if not self.is_subkind(key.type, kt):
                s.fail_span(f"{cap(target.text)} takes {self.type_text(kt)} keys, not {self.type_text(key.type)}.",
                            key.span, teach="fit")
            mf, kf = target.fn, key.fn
            new = Expr(target.declared, lambda env, mf=mf, kf=kf: mf(env).without_entry(kf(env)))
            return self.finish_assignment(s, target, new, key)
        if s.at_word("item") and not s.peek(1).is_word("from") \
                and not (self.match_words(s, self.names) or ("", 0))[1] > 1 \
                and not (self.match_words(s, self.scope.visible()) or ("", 0))[1] > 1:
            mark = (s.i, len(self.notes))
            s.next()
            try:
                idx_expr = self.expr(s)
            except EnglishError:
                idx_expr = None
            if idx_expr is not None and s.at_word("from"):
                s.next()
                target = self.target(s)
                self.end(s)
                if not is_list(target.declared):
                    s.fail_span(f'"Remove item ... from ..." needs a list, not {self.describe(target.type)}.',
                                target.span, teach="list")
                self.need(s, idx_expr)
                if idx_expr.type != "number":
                    s.fail_span(f"An item position is a number, not {self.describe(idx_expr.type)}.",
                                idx_expr.span, teach="fit")
                lf, nf, shown = target.fn, idx_expr.fn, target.text
                def drop_at(env, lf=lf, nf=nf, shown=shown):
                    values, n = lf(env), nf(env)
                    if n.denominator != 1 or not 1 <= n <= len(values):
                        raise EnglishError(
                            f"There is no item {fmt(n, 'number')} of {shown}: it has "
                            f"{len(values)} item{'' if len(values) == 1 else 's'}.",
                            stage="run", recoverable=True, teach="missing_item",
                        )
                    at = int(n) - 1
                    return values[:at] + values[at + 1:]
                return self.finish_assignment(s, target, Expr(target.declared, drop_at), idx_expr)
            s.i = mark[0]
            del self.notes[mark[1]:]
        if (s.at_words("the", "last", "item", "from") or s.at_words("the", "first", "item", "from")):
            which = s.peek(1).low
            phrase_name = f"{which} item"
            if self.scope.find(phrase_name) is not None or phrase_name in self.names or phrase_name in self.workouts:
                s.fail(
                    f'"Remove the {phrase_name} from ..." can be read two ways: as removing by position, or removing the value "{phrase_name}".',
                    s.peek(1), hint=f'Rename "{phrase_name}" so each sentence reads one way.', teach="ambiguous_name",
                )
            for _ in range(4):
                s.next()
            target = self.target(s)
            self.end(s)
            if not is_list(target.declared):
                s.fail_span(f'"Remove the {which} item from ..." needs a list, not {self.describe(target.type)}.',
                            target.span, teach="list")
            lf, shown = target.fn, target.text
            def drop_end(env, lf=lf, shown=shown, which=which):
                values = lf(env)
                if not values:
                    raise EnglishError(f"{cap(shown)} is empty, so there is no {which} item to remove.",
                                       stage="run", recoverable=True, teach="missing_item")
                return values[:-1] if which == "last" else values[1:]
            return self.finish_assignment(s, target, Expr(target.declared, drop_end), target)
        thing = self.expr(s)
        if s.at_word("from"):  # "Remove <value> from <list>."
            return self.remove_item(s, thing)
        everything_inside = False
        if s.at_words("and", "everything", "inside", "it"):
            for _ in range(4):
                s.next()
            everything_inside = True
        self.no_change_here(s, "remove anything")
        self.end(s)
        self.need(s, thing)
        if thing.type not in self.kinds or self.kinds[thing.type].is_record:
            s.fail_span(f"Only a thing can be removed, but {thing.text} is {self.describe(thing.type)}.", thing.span,
                        teach="props_of")
        if thing.type.startswith("\0facts:"):
            s.fail_span("Facts in a table cannot be removed.", thing.span)
        if not self.kind_visible(thing.type):
            K = self.kinds[thing.type]
            s.fail_span(f"{cap(thing.text)} is {article(K.name)}, a kind this file can't name, so it can't remove "
                        "it: only a file that can name a kind may take its things out of the world.", thing.span,
                        hint=f"Leave it to {K.unit.title}: it could share a verb that removes it.", teach="shared")
        self.forget_after_verb()
        self.affects("set", ("things", thing.type))
        tf, kinds = thing.fn, self.kinds
        if everything_inside:
            step = lambda env: self.remove_thing_and_inside(env, alive(tf(env)), kinds)  # noqa: E731
        else:
            step = lambda env: self.remove_thing(env.world, alive(tf(env)), kinds)  # noqa: E731
        step.sym = SRemove(thing.sym, s.line)
        return self.changing(step)

    def remove_item(self, s, value):
        """'Remove <value> from <list>.': the first item equal to it is taken out; if
        there is none, nothing happens. Told from "Remove <thing>." by "from"."""
        s.next()  # from
        target = self.target(s)
        self.end(s)
        if is_set(target.declared):
            self.need(s, value)
            it = set_item_type(target.declared)
            if not self.fits(value.type, it):
                s.fail_span(f"{cap(target.text)} holds {self.plural_type(it)}, not {self.describe(value.type)}.",
                            value.span, teach="fit")
            sf, vf = target.fn, value.fn
            new = Expr(target.declared, lambda env, sf=sf, vf=vf: sf(env).without_item(vf(env)))
            return self.finish_assignment(s, target, new, value)
        if not is_list(target.declared) or target.target[0] == "item":
            s.fail_span(f'"Remove ... from" takes an item out of a list, but {target.text} is '
                        f"{self.describe(target.type)}.", target.span, teach="list",
                        hint='To take a thing out of the world, write "Remove" and the thing alone.')
        self.need(s, value)
        item = item_type(target.declared)
        if value.type != item:
            s.fail_span(f"{cap(target.text)} holds {self.plural_type(item)}, but {value.text} is "
                        f"{self.describe(value.type)}.", value.span, teach="fit")
        lf, vf, things = target.fn, value.fn, (item in self.kinds and not self.kinds[item].is_record)

        def fn(env):
            values, wanted = lf(env), vf(env)
            for at, v in enumerate(values):
                if (v is wanted) if things else (v == wanted):
                    return values[:at] + values[at + 1:]
            return values
        new = Expr(target.declared, fn)
        if target.target[0] == "var":
            self.forget(("var", target.target[1]))
        elif target.target[0] == "entry":
            inner = target.target[1]
            if inner.target[0] == "var":
                self.forget(("var", inner.target[1]))
            elif inner.target[0] == "field":
                self.forget(("field", inner.target[2]))
        else:
            self.forget(("field", target.target[2]))
        put = self.store(target)
        step = lambda env: put(env, fn(env))  # noqa: E731
        self.changed_by(target, False)
        if target.target[0] != "var" or target.target[1] in self.globals.names:
            self.changing(step)
        if target.target[0] == "field":
            step.focus = target.target[1].fn
            step.sym = SMutate("field", target.target[1].sym, target.target[2], target.target[3].name,
                               (value.sym,) if value.sym is not None else (), s.line)
        elif target.target[0] == "var":
            step.sym = SMutate("var", target.target[1], None, None,
                               (value.sym,) if value.sym is not None else (), s.line)
        else:
            step.sym = SMutate("global", None, None, None,
                               (value.sym,) if value.sym is not None else (), s.line)
        return step

    @staticmethod
    def _collect_owned(world, root):
        order = []
        visiting = set()

        def walk(target):
            tid = id(target)
            if tid in visiting or target.removed:
                return
            visiting.add(tid)
            for child in list(world.thing_parts.get(tid, ())):
                walk(child)
            for widget in list(world.kept_owners.get(tid, ())):
                walk(widget)
            order.append(target)

        walk(root)
        return order

    @classmethod
    def remove_thing(cls, world, thing, kinds, skip_ids=()):
        owned = cls._collect_owned(world, thing)
        all_skip = set(skip_ids) | {id(t) for t in owned}
        plans = []
        for target in owned:
            blockers, cleared, held = [], [], []
            seen = set()
            for kind, items in world.things.items():
                for other in items:
                    if other is target or id(other) in seen or id(other) in all_skip:
                        continue
                    seen.add(id(other))
                    fields = kinds[other.kind].fields
                    for fname, value in other.fields.items():
                        if value is target:
                            (cleared if is_opt(fields[fname]) else blockers).append((other, fname))
                        elif type(value) is tuple and any(item is target for item in value):
                            held.append((other, fname))
                        elif isinstance(value, ESMap):
                            kt, vt = map_types(fields[fname])
                            if kt in kinds or base(vt) in kinds:
                                held.append((other, fname))
                        elif isinstance(value, ESSet):
                            if set_item_type(fields[fname]) in kinds:
                                held.append((other, fname))
            if blockers:
                which = join_words(f"{other.name}'s {fname}" for other, fname in blockers)
                raise EnglishError(
                    f"I can't remove {target.name} while {which} still {'points' if len(blockers) == 1 else 'point'} at it.",
                    stage="run", recoverable=True,
                    hint='Change or remove those first, or describe the property with "if any".', teach="removed",
                    problem="refused removal",
                )
            plans.append((target, cleared, held))
        for target, cleared, held in plans:
            for other, fname in held:
                cur = other.fields[fname]
                if isinstance(cur, (ESMap, ESSet)):
                    other.fields[fname] = cur.without_thing(target)
                else:
                    other.fields[fname] = tuple(item for item in cur if item is not target)
            if world.indexes:
                world.dropped(target)
            for other, fname in cleared:
                other.fields[fname] = None
                if world.indexes:
                    world.changed_field(other, fname, target)
            for other, fname in cleared:
                for rule in world.rules_for(other.kind):
                    if not rule.fn(world, other):
                        for back, bname in cleared:
                            back.fields[bname] = target
                        world.indexes = {}
                        raise EnglishError(
                            f'Removing {target.name} would break a rule: "{rule.text}"', stage="run", recoverable=True,
                            hint=f"({other.name}'s {fname} would become nothing.)", teach="rule_broken",
                        )
            for k in world.ancestors(target.kind):
                items = world.things.get(k)
                if items is not None and target in items:
                    items.remove(target)
            target.removed = True
            tid = id(target)
            world.thing_parts.pop(tid, None)
            world.kept_owners.pop(tid, None)
            world.kept_order.pop(target.serial, None)
        removed_ids = {id(t) for t in owned}
        kept_next = []
        for ln, fn in world.keepers:
            oid = getattr(fn, "owner_id", None)
            oids = getattr(fn, "owner_ids", ())
            if oid in removed_ids or any(x in removed_ids for x in oids):
                lk = getattr(fn, "list_key", None)
                if lk is not None:
                    world.kept_lists.pop(lk, None)
                continue
            kept_next.append((ln, fn))
        world.keepers = kept_next
        world.reactions = [r for r in world.reactions if r.owner_id not in removed_ids]
        for k in list(world.kept_owners):
            rem = [w for w in world.kept_owners[k] if id(w) not in removed_ids]
            if rem:
                world.kept_owners[k] = rem
            else:
                world.kept_owners.pop(k, None)
        for k in list(world.thing_parts):
            rem = [p for p in world.thing_parts[k] if id(p) not in removed_ids]
            if rem:
                world.thing_parts[k] = rem
            else:
                world.thing_parts.pop(k, None)
        if world.strands is not None:
            world.strands.abandon_owned(removed_ids)

    @classmethod
    def remove_thing_and_inside(cls, env, root, kinds):
        world = env.world
        all_things = []
        seen_all = set()
        for items in world.things.values():
            for t in items:
                if id(t) not in seen_all:
                    seen_all.add(id(t))
                    all_things.append(t)

        def children_of(target):
            anc = {k for k in world.ancestors(target.kind) if k != "\0thing"}
            found = []
            for other in all_things:
                if other is target or other.removed:
                    continue
                fields = kinds[other.kind].fields
                matches = [f for f, t in fields.items() if base(t) in anc]
                if len(matches) == 1 and other.fields[matches[0]] is target:
                    found.append(other)
            return found

        order = []
        visiting = set()

        def collect(target):
            if id(target) in visiting:
                return
            visiting.add(id(target))
            for child in children_of(target):
                collect(child)
            order.append(target)

        collect(root)
        removing_ids = {id(t) for t in order}
        restore = world.snapshot(env)
        try:
            for target in order:
                if not target.removed:
                    cls.remove_thing(world, target, kinds, skip_ids=removing_ids)
        except Exception:
            restore()
            raise

    def question_text(self, s, usage, teach="fit"):
        """The question of "Ask", "Ask the model" or "Judge": a text."""
        question = self.expr(s)
        self.need(s, question)
        if question.type != "text":
            s.fail_span(f"The question is text, but {question.text} is {self.describe(question.type)}.",
                        question.span, hint=usage, teach=teach)
        return question

    def reply_name(self, s, usage, teach, after="and let", taken=None):
        """[the] <name> (<type>): a new variable for a reply, with its type in brackets.
        Returns (name, its words, type, the word that starts the type). The variable is
        made by bind_reply, once the whole sentence has been read. `taken` is a name the
        same sentence has made already."""
        s.eat_word("the")
        toks = []
        while s.peek().kind == "WORD" and not s.at_word("be"):
            toks.append(s.next())
        if not toks:
            s.fail(f'After "{after}" comes a name for the reply.', hint=usage, teach=teach)
        self.check_new_name(s, toks, "a name")
        name = " ".join(t.low for t in toks)
        if name == taken:
            s.fail(f'"{name}" already means something here.', toks[0], hint="Choose a new name for the reply.",
                   teach="taken")
        self.name_is_new(s, name, toks[0], local=self.scope is not self.globals,
                         hint="Choose a new name for the reply.")
        self.not_an_adjective(s, toks, "the name of a variable")
        if not s.eat_punct("("):
            s.fail(f'What sort of reply is "{name}"? Say so in brackets, such as "{name} (number)".', hint=usage,
                   teach=teach)
        type_tok = s.peek()
        type_ = self.bracket_type(s)
        self.kind_named(s, name, type_, (toks[0].col, toks[-1].end), "variable")
        self.made(name, "a variable", s.line)
        return name, toks, type_, type_tok

    def bind_reply(self, s, name, toks, type_, source="the reply"):
        """Make the variable a reply is kept in (see reply_name). Returns its slot."""
        binding = Binding(name, type_, let=True)
        if self.scope is self.globals:
            binding.unit = self.unit
            binding.slot = self.slot(name, self.unit)
        self.scope.names[binding.slot] = binding
        self.declare("variable", name, s.line, (toks[0].col, toks[-1].end - toks[0].col),
                     lambda: binding.reads > 0, type_=type_)
        self.note(f'"{name}" is {self.describe(type_)}, from {source}')
        return binding.slot

    def ask(self, s):
        """Ask <text> and let [the] <name> (<type>) be the reply."""
        s.next()
        if s.at_words("the", "model"):
            return self.ask_model(s)
        if s.at_words("the", "web") and self.uses_web():
            return self.ask_web(s)
        self.no_change_here(s, "ask anything")
        usage = 'For example: "Ask "How old?" and let the age (number) be the reply."'
        question = self.question_text(s, 'Put the question in quotes: Ask "How old?" ...')
        s.expect_word("and", hint=usage, teach="ask_form")
        s.expect_word("let", hint=usage, teach="ask_form")
        name, toks, type_, type_tok = self.reply_name(s, usage, "ask_form")
        if type_ not in ASKABLE and type_ not in self.match_kinds:
            s.fail(f"I can't ask for {self.describe(type_)}.", type_tok,
                   hint="A reply can be text, a number, money, a percentage, yes or no, or a pattern.",
                   teach="ask_form")
        for word in ("be", "the", "reply"):
            s.expect_word(word, hint=usage, teach="ask_form")
        self.end(s)
        slot = self.bind_reply(s, name, toks, type_)
        qf = question.fn
        self.asking = True
        again = {
            "number": "Please answer with a number, such as 7 or 2.5.",
            "money": "Please answer with an amount of money, such as $5 or $2.50.",
            "percent": "Please answer with a percentage, such as 10%.",
            YES_NO: "Please answer yes or no.",
        }
        pattern = self.match_kinds.get(type_)
        if pattern is not None:
            again[type_] = f"It should look like {pattern.looks}."

        def step(env):
            world = env.world
            prompt = qf(env)
            while True:
                reply = person_reply(world, prompt)
                if reply is None:  # input has ended: finish quietly, as "End the program." does
                    raise _EndProgram()
                if pattern is not None:
                    read, found = read_match(reply, False, pattern.program, pattern.parts)
                    value = found if read else None
                else:
                    value = read_reply(reply, type_)
                if value is not None:
                    break
                world.out(again[type_])
            env.vars[slot] = value
        step.sym = SAsk(slot, name, "ask", type_, s.line)
        return step

    # asking a model, and judging (section 7.8) ---------------------------

    def model_in_view(self, s):
        """Refuse "Ask the model ..." while a name in view starts with the word "model":
        the sentence could then ask a model, or ask a person what that name holds."""
        found = None
        if self.defined_word("model"):
            for names, what in ((self.scope.visible(), "a variable"), (self.names, "a thing"),
                                (self.workouts, "a worked-out value")):
                name = next((key for key in names if key.split(" ")[0] == "model"), None)
                if name is not None:
                    found = (name, what)
                    break
        if found is None and s.peek(1).low in self.nouns:
            found = (s.peek(1).low, "a kind")
        if found is not None:
            name, what = found
            s.fail(f'"Ask the model" could mean asking a model, or asking a person about "the {name}", which is '
                   f"{what} here.", s.peek(1), hint=f'Rename "{name}", so that "Ask the model" reads one way.',
                   teach="ambiguous_name")

    def state_value(self, s, usage, teach):
        """What a question to a model is about: text, a thing, a record, a tagged union, a container or a date."""
        self.last_state_sym = None
        if s.at_words("the", "image", "in", "the", "file"):
            for _ in range(5):
                s.next()
            path = self.file_name(s).fn
            return lambda env: read_image(path(env))
        value = self.expr(s)
        self.need(s, value)
        self.last_state_sym = value.sym
        if value.type == "text":
            return value.fn
        if value.type in self.kinds:
            K = self.kinds[value.type]
            if K.is_record:
                word, fn = K.word, value.fn
                return lambda env, fn=fn, word=word: value_state(fn(env), value.type, word)
            word, fields, fn = K.word, list(K.fields.items()), value.fn
            return lambda env: thing_state(fn(env), word, fields)
        if value.type in self.choice_sets or value.type == "date" or is_list(value.type) or is_set(value.type) or is_map(value.type):
            fn, vt = value.fn, value.type
            label = self.choice_sets[vt].word if vt in self.choice_sets else None
            return lambda env, fn=fn, vt=vt, label=label: value_state(fn(env), vt, label)
        s.fail_span(f"A question is about text, a thing, a record, a choice, a date or a collection, but {value.text} is {self.describe(value.type)}.",
                    value.span, hint='To hand over another value, fill it into a text, such as "{the count}".', teach=teach)

    def json_schema_for(self, type_, defs=None, ref_map=None):
        root = defs is None
        defs = {} if defs is None else defs
        ref_map = {} if ref_map is None else ref_map

        def unique_ref(key, word):
            if key in ref_map:
                return ref_map[key]
            candidate = word
            if candidate in defs:
                candidate = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{key[0]}_{key[1]}").strip("_") or word
                n = 2
                base_cand = candidate
                while candidate in defs:
                    candidate = f"{base_cand}_{n}"
                    n += 1
            ref_map[key] = candidate
            return candidate

        if is_opt(type_):
            inner = self.json_schema_for(base(type_), defs, ref_map)
            res = {"anyOf": [inner, {"type": "null"}]}
        elif type_ == "text":
            res = {"type": "string"}
        elif type_ == YES_NO:
            res = {"type": "boolean"}
        elif type_ == "number":
            res = {"type": "number"}
        elif type_ == "money":
            res = {"oneOf": [{"type": "number"}, {"type": "string", "description": "dollar amount like $12.50"}]}
        elif type_ == "percent":
            res = {"type": "string", "description": "percentage text like 10%"}
        elif type_ == "date":
            res = {"type": "string", "format": "date", "description": "YYYY-MM-DD"}
        elif type_ in self.choice_sets:
            cs = self.choice_sets[type_]
            if getattr(cs, "payloads", None) and any(cs.payloads.values()):
                ref_name = unique_ref(("choice", cs.name), cs.word)
                if ref_name not in defs:
                    defs[ref_name] = {}
                    branches = []
                    for choice, display in zip(cs.choices, cs.displays):
                        pfields = cs.payloads.get(choice, {})
                        if not pfields:
                            branches.append({"const": display})
                        else:
                            props = {"variant": {"const": display}}
                            req = ["variant"]
                            for fn, ft in pfields.items():
                                props[fn] = self.json_schema_for(ft, defs, ref_map)
                                if not is_opt(ft):
                                    req.append(fn)
                            branches.append({"type": "object", "properties": props, "required": req, "additionalProperties": False})
                    defs[ref_name] = {"oneOf": branches}
                res = {"$ref": f"#/$defs/{ref_name}"}
            else:
                res = {"type": "string", "enum": list(cs.displays)}
        elif type_ in self.kinds and self.kinds[type_].is_record:
            K = self.kinds[type_]
            ref_name = unique_ref(("record", K.name), K.word)
            if ref_name not in defs:
                defs[ref_name] = {}
                props = {}
                req = []
                for fn, ft in K.fields.items():
                    props[fn] = self.json_schema_for(ft, defs, ref_map)
                    if not is_opt(ft):
                        req.append(fn)
                defs[ref_name] = {"type": "object", "properties": props, "required": req, "additionalProperties": False}
            res = {"$ref": f"#/$defs/{ref_name}"}
        elif is_list(type_):
            res = {"type": "array", "items": self.json_schema_for(item_type(type_), defs, ref_map)}
        elif is_set(type_):
            res = {"type": "array", "uniqueItems": True, "items": self.json_schema_for(set_item_type(type_), defs, ref_map)}
        elif is_map(type_):
            _, vt = map_types(type_)
            res = {"type": "object", "additionalProperties": self.json_schema_for(vt, defs, ref_map)}
        else:
            res = {}
        if root and defs:
            return {**res, "$defs": defs}
        return res

    def reply_shape(self, type_):
        """What a model is told about the reply wanted (Program.run's `model`), or None
        for a type a model can't be asked for."""
        plain = base(type_)
        shape = {"type": plain, "choices": None, "items": None, "optional": is_opt(type_)}
        if plain in ASKABLE:
            return shape
        if plain in self.match_kinds:
            pattern = self.match_kinds[plain]
            shape.update(type="text", pattern=pattern.looks)
            shape[MATCHER] = (pattern.program, pattern.parts, (pattern.unit.number, pattern.name))
            return shape
        if plain in self.choice_sets and not (getattr(self.choice_sets[plain], "payloads", None)
                                              and any(self.choice_sets[plain].payloads.values())):
            shape.update(type="choice", choices=list(self.choice_sets[plain].displays))
            return shape
        if is_list(plain) and item_type(plain) in BASE_TYPES:
            shape.update(type="list", items=item_type(plain))
            return shape
        if is_list(plain) and item_type(plain) in self.match_kinds:
            pattern = self.match_kinds[item_type(plain)]
            shape.update(type="list", items="text", pattern=pattern.looks)
            shape[MATCHER] = (pattern.program, pattern.parts, (pattern.unit.number, pattern.name))
            return shape
        try:
            defs = {}
            spec = self.json_type_spec(Sentence(self.line), plain, defs)
        except EnglishError:
            return None
        return {
            "type": "json",
            "spec": spec,
            "defs": defs,
            "schema": self.json_schema_for(plain),
            "describe": self.type_text(plain),
            "choices": None,
            "items": None,
            "optional": is_opt(type_),
        }

    def ask_model(self, s):
        """Ask the model <text> [about <value>] and let [the] <name> (<type>) be the reply."""
        self.model_in_view(s)
        s.next()  # the
        s.next()  # model
        self.no_change_here(s, "ask anything")
        usage = ('For example: "Ask the model "Say what this letter wants." about the letter and let the gist '
                 '(text) be the reply."')
        question = self.question_text(s, 'Put the question in quotes: Ask the model "Which colour?" ...')
        state = self.state_value(s, usage, "model_form") if s.eat_word("about") else None
        s.expect_word("and", hint=usage, teach="model_form")
        s.expect_word("let", hint=usage, teach="model_form")
        name, toks, type_, type_tok = self.reply_name(s, usage, "model_form")
        shape = self.reply_shape(type_)
        if shape is None:
            s.fail(f"I can't ask a model for {self.describe(base(type_))}.", type_tok,
                   hint="A reply can be text, a number, money, a percentage, yes or no, one of a set of choices, or "
                        "a list of text, numbers, money or percentages.", teach="model_form")
        for word in ("be", "the", "reply"):
            s.expect_word(word, hint=usage, teach="model_form")
        self.end(s)
        slot = self.bind_reply(s, name, toks, type_, "the model's reply")
        qf, sf = question.fn, state
        self.asking = True

        def step(env):
            if env.world.model is None:
                raise no_model()
            env.vars[slot] = ask_model(env.world, qf(env), sf(env) if sf is not None else None, shape)
        step.sym = SAsk(slot, name, "model", base(type_), s.line, optional=is_opt(type_))
        return step

    def judge_ahead(self, s):
        """Is this "Judge ... about ...", rather than a verb "judge" of the program? When
        the program has its own verb "judge" and the sentence could be either, refuse it."""
        toks = s.toks
        form = (len(toks) >= 5 and toks[-2].is_word("chance", "verdict", "grade", "likelihood")
                and toks[-3].is_word("the")
                and toks[-4].is_word("be"))
        if "judge" in self.procs:
            if form:
                s.fail('This could be the verb "judge" of this program, or a sentence that asks for a judgement '
                       'with "Judge ... about ...".', toks[0], hint='Rename the verb "judge", so that each sentence '
                       "reads one way.", teach="ambiguous_name")
            return False
        return True

    def judge(self, s):
        """Judge <text> about <value> and let [the] <name> (percent) be the chance.
        Judge <text> about <value> and let [the] <name> (<set of choices>) be the verdict
            [and [the] <name> (percent) be the likelihood]."""
        s.next()
        self.no_change_here(s, "ask for a judgement")
        usage = ('For example: "Judge "Is this letter angry?" about the letter and let the anger (percent) be the '
                 'chance."')
        reads = set()
        self.judgement_reads = reads
        try:
            question = self.question_text(s, 'Put the question in quotes: Judge "Is it urgent?" about ...')
            if not s.eat_word("about"):
                s.fail('A judgement is always about something: after the question comes "about" and what it is about.',
                       hint=usage, teach="judge_form")
            start = s.i
            state = self.state_value(s, usage, "judge_form")
            state_sym = self.last_state_sym
            state_tokens = tuple(t.low if t.kind == "WORD" else t.text for t in s.toks[start:s.i])
        finally:
            self.judgement_reads = None
        s.expect_word("and", hint=usage, teach="judge_form")
        s.expect_word("let", hint=usage, teach="judge_form")
        name, toks, type_, type_tok = self.reply_name(s, usage, "judge_form")
        s.expect_word("be", hint=usage, teach="judge_form")
        s.expect_word("the", hint=usage, teach="judge_form")
        what = s.next()
        scale = what.is_word("grade")
        if what.is_word("chance"):
            if type_ != "percent":
                s.fail(f'A chance is a percentage, so "{name}" is written "{name} (percent)".', type_tok,
                       teach="judge_form")
            verdict = False
        elif what.is_word("verdict", "grade"):
            if type_ not in self.choice_sets:
                s.fail(f'A {what.low} is one of a set of choices, but "{name}" is {self.describe(type_)}.', type_tok,
                       hint='Describe the choices first, such as "A team is one of sales, support or returns.", '
                            "and write that set in the brackets.", teach="judge_form")
            verdict = True
        else:
            s.fail('After "be the" comes "chance", "verdict" or "grade".', what, hint=usage, teach="judge_form")
        likely = None
        if s.at_word("and"):
            and_tok = s.next()
            if not verdict:
                s.fail("A likelihood goes with a verdict or a grade: a chance is already how likely something is.",
                       and_tok, hint='To have both, ask for a verdict: "... (<set of choices>) be the verdict and the '
                                     'certainty (percent) be the likelihood."', teach="judge_form")
            lname, ltoks, ltype, ltype_tok = self.reply_name(s, usage, "judge_form", after="and", taken=name)
            if ltype != "percent":
                s.fail(f'A likelihood is a percentage, so "{lname}" is written "{lname} (percent)".', ltype_tok,
                       teach="judge_form")
            for word in ("be", "the", "likelihood"):
                s.expect_word(word, hint=usage, teach="judge_form")
            likely = (lname, ltoks)
        self.end(s)
        slot = self.bind_reply(s, name, toks, type_, "the judgement")
        lslot = self.bind_reply(s, likely[0], likely[1], "percent", "the judgement") if likely else None
        for chance in ([] if verdict else [slot]) + ([lslot] if likely else []):
            self.present = self.present | {self.chance_key(("var", chance))}
        qf, sf = question.fn, state
        cset = self.choice_sets[type_] if verdict else None
        self.asking = True

        def prepare(env):
            """The judgement this sentence asks for, worked out where it stands."""
            return judge_request(qf(env), sf(env), cset, scale)

        def finish(env, found):
            """Keep (the value, the likelihood) where this sentence keeps them."""
            env.vars[slot] = found[0]
            if lslot is not None:
                env.vars[lslot] = found[1]

        def step(env):
            world = env.world
            if world.judge is None and world.judges is None:
                raise no_model()
            request = prepare(env)
            finish(env, ask_judge(world, request["question"], request["state"], cset, scale))
        # For putting consecutive judgements to the judge together (Compiler.group_judgements):
        # what the state is, as written, and which names the sentence sets and reads.
        sets = [slot] + ([lslot] if likely else [])
        step.judging = {"state": state_tokens, "sets": sets, "reads": reads, "prepare": prepare,
                        "finish": finish}
        qtext = question.fn(None) if question.literal else question.text
        stext = " ".join(state_tokens)
        step.sym = SJudge(slot, lslot, name, likely[0] if likely else None, question.sym, state_sym,
                          qtext, stext, cset, scale, s.line)
        return step

    def define_meaning(self, s):
        """For a | an <set of choices>, <choice> means <text>.   What the choice means, for
        whoever judges (section 7.8). It changes nothing else."""
        s.next()  # for
        s.next()  # a, an
        stok = s.next()
        usage = 'For example: "For a team, returns means "the customer wants to send something back"."'
        cset = self.choice_names.get(stok.low) if stok.kind == "WORD" else None
        if cset is None and stok.kind == "WORD" and self.kind_word(stok.low) is not None:
            if self.uses_web():
                return self.define_web_name(s, stok)
            if any(t.is_word("written") for t in s.toks[4:]):
                s.fail('Writing a property\'s name on the web needs "Use the web library.".', stok,
                       hint='Add "Use the web library." near the top of this file.', teach="web_form")
        if cset is None:
            self.misspelt(s, stok, list(self.choice_names), "meaning_form")
            s.fail(f'"{stok.text}" is not a set of choices, so its choices can\'t be given meanings.', stok,
                   hint=usage, teach="meaning_form")
        s.expect_punct(",")
        toks = []
        while s.peek().kind == "WORD" and not (s.at_word("means") and s.peek(1).kind == "STRING"):
            toks.append(s.next())
        if not toks:
            s.fail("This needs one of the choices here.", hint=usage, teach="meaning_form")
        choice = " ".join(t.low for t in toks)
        if choice not in cset.choices:
            self.not_a_choice(s, toks[0], cset.name)
        s.expect_word("means", hint=usage, teach="meaning_form")
        text = s.next()
        if text.kind != "STRING" or "{" in text.text or "}" in text.text:
            s.fail("A meaning is plain text in quotes, without braces.", text, hint=usage, teach="meaning_form")
        self.end(s)
        if choice in cset.meanings:
            s.fail(f'"{cset.displays[cset.choices.index(choice)]}" already has a meaning.', toks[0],
                   hint="Give each choice one meaning, in one sentence.", teach="meaning_form")
        cset.meanings[choice] = text.value
        self.note(f'"{choice}", one of the {pluralize(cset.word)}, is handed to the judge as "{text.value}"')

    def uses_web(self):
        unit = self.library_units.get("web")
        return unit is not None and unit in self.unit.uses

    def uses_system(self):
        unit = self.library_units.get("system")
        return unit is not None and unit in self.unit.uses

    def check_web_kind(self, s, K, tok):
        from .libraries._web_core import check_kind_keys
        renames = {K.word: self.web_names.get(K.name, {})}
        try:
            check_kind_keys(K.word, K.fields.keys(), renames)
        except EnglishError as error:
            s.fail(error.message, tok, hint='Rename one of the properties or give it a name with "For a ..., ... is written "..."".',
                   teach="web_form")

    def web_in_view(self, s, tok):
        found = None
        if self.defined_word("web"):
            for names, what in ((self.scope.visible(), "a variable"), (self.names, "a thing"),
                                (self.workouts, "a worked-out value")):
                name = next((key for key in names if key.split(" ")[0] == "web"), None)
                if name is not None:
                    found = (name, what)
                    break
        if found is None and "web" in self.nouns:
            found = ("web", "a kind")
        if found is not None:
            name, what = found
            s.fail(f'"{name}" ({what}) starts with "web", which clashes with the web library in this file.', tok,
                   hint=f'Rename "{name}" so "Ask the web" always means the web library.', teach="ambiguous_name")

    def check_web_unit(self, s, tok):
        self.web_in_view(s, tok)
        if "send" in self.procs:
            for shape in self.procs["send"].shapes:
                if any(p.prep == "to" for p in shape.params):
                    s.fail(f'This file uses the web library, whose "Send <value> to <address>" clashes with '
                           f'"send" ({where(shape.line)}), which has a "to" role.', tok,
                           hint='Rename the verb "send", change its linking word, or move it to another chapter.',
                           teach="taken")
        for K in self.kinds.values():
            if K.unit is self.unit and K.name != "\0thing":
                self.check_web_kind(s, K, tok)

    def define_web_name(self, s, stok):
        usage = 'For example: "For a forecast, feels like is written "apparent_temperature"."'
        K = self.kinds[self.kind_word(stok.low)]
        s.expect_punct(",")
        toks = []
        while s.peek().kind == "WORD" and not s.at_words("is", "written"):
            toks.append(s.next())
        if not toks:
            s.fail("This needs a property of the kind here.", hint=usage, teach="web_form")
        prop = " ".join(t.low for t in toks)
        if prop not in K.fields:
            s.fail_span(f'{cap(article(K.word))} has no stored property called "{prop}".',
                        (toks[0].col, toks[-1].end),
                        hint="Properties: " + join_words(list(K.fields), "and") + "." if K.fields else None,
                        teach="unknown_property")
        s.expect_word("is", hint=usage, teach="web_form")
        s.expect_word("written", hint=usage, teach="web_form")
        text = s.next()
        if text.kind != "STRING" or "{" in text.text or "}" in text.text or not text.value:
            s.fail("A web property name is plain non-empty text in quotes, without braces.", text,
                   hint=usage, teach="web_form")
        self.end(s)
        mapping = self.web_names.setdefault(K.name, {})
        if prop in mapping:
            s.fail(f'"{prop}" of {article(K.word)} already has a web name.', toks[0],
                   hint="Give each property one web name, in one sentence.", teach="web_form")
        mapping[prop] = text.value
        self.check_web_kind(s, K, toks[0])
        queue = list(K.children)
        while queue:
            child = queue.pop(0)
            child_map = self.web_names.setdefault(child, {})
            child_map.setdefault(prop, text.value)
            queue.extend(self.kinds[child].children)
        self.note(f'"{prop}" of {article(K.word)} is written "{text.value}" on the web')

    def web_type_spec(self, type_):
        optional = is_opt(type_)
        plain = base(type_)
        if is_list(plain):
            return {"type": "list", "items": self.web_type_spec(item_type(plain)), "optional": optional}
        if plain in self.choice_sets:
            return {"type": "choice", "choices": list(self.choice_sets[plain].displays), "optional": optional}
        if plain in self.match_kinds:
            pattern = self.match_kinds[plain]

            def match_pattern(text):
                read, found = read_match(text, False, pattern.program, pattern.parts)
                return found if read else False
            return {"type": "text", "pattern": match_pattern, "optional": optional}
        return {"type": plain, "optional": optional}

    def web_kinds_info(self):
        return {
            key: {
                "fields": {prop: self.web_type_spec(field_type) for prop, field_type in K.fields.items()},
                "starts": dict(K.starts),
            }
            for key, K in self.kinds.items() if key != "\0thing"
        }

    def web_reply_ok(self, type_):
        plain = base(type_)
        if is_list(plain):
            plain = item_type(plain)
        return (plain in ASKABLE or plain in self.choice_sets or plain in self.match_kinds
                or (plain in self.kinds and plain != "\0thing"))

    def web_address(self, s, usage, ambiguous_send=False):
        if s.peek().kind == "STRING":
            tok = s.next()
            expr = self.template(s, tok, encode_url=True)
            if self.linting(s.line) and re.search(r"(?i)(?:^|[?&])(?:key|token|password)=", tok.text):
                self.lint.warn(s.line, tok.col, tok.end - tok.col,
                               "This web address looks like it puts a key or password in the address.",
                               hint='Pass keys with "--web-key HOST=ENVVAR" instead, so the key is never in the '
                                    "program, a recording or a problem message.", teach="web_form")
            return expr
        expr = self.expr(s)
        self.need(s, expr)
        if expr.type != "text":
            if ambiguous_send:
                s.fail_span(f'This could be your verb "send" or the web library\'s "Send": {expr.text} is '
                            f"{self.describe(expr.type)}, not a web address.", expr.span,
                            hint='A web address is text, or check the roles of your verb "send".', teach="web_form")
            s.fail_span(f"A web address has to be text, but {expr.text} is {self.describe(expr.type)}.",
                        expr.span, hint=usage, teach="web_form")
        return expr

    def web_mark_made(self, type_, line):
        seen = set()

        def visit(kind_key):
            if kind_key in seen or kind_key not in self.kinds or kind_key == "\0thing":
                return
            seen.add(kind_key)
            K = self.kinds[kind_key]
            self.affects("set", ("things", kind_key))
            if K.made is None:
                K.made, K.made_by = line, self.verb
            for field_type in K.fields.values():
                plain = base(field_type)
                if is_list(plain):
                    plain = item_type(plain)
                visit(plain)

        plain = base(type_)
        if is_list(plain):
            plain = item_type(plain)
        visit(plain)

    def web_step(self, method, addr_fn, body_fn, body_type, slot, reply_type, line):
        compiler = self
        optional = reply_type is not None and is_opt(reply_type)
        reply_spec = self.web_type_spec(reply_type) if reply_type is not None else None
        body_spec = self.web_type_spec(body_type) if body_type is not None else None

        def step(env):
            from .libraries._web_core import decode_reply, serialize_value
            world = env.world
            url = addr_fn(env)
            body_bytes = body_ct = None
            if body_fn is not None:
                kinds_info = compiler.web_kinds_info()
                body_bytes, body_ct = serialize_value(body_fn(env), body_spec, kinds_info, compiler.web_names)
            try:
                _, reply_ct, raw = web_call(world, method, url, body_bytes, body_ct)
            except EnglishError as error:
                if optional and error.kind == "missing page":
                    env.vars[slot] = None
                    return
                raise
            if slot is None:
                return
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            kinds_info = compiler.web_kinds_info()
            undo = world.snapshot(env)
            created = []

            def build(kind_key, fields):
                K = compiler.kinds[kind_key]
                count = world.made[kind_key] = world.made.get(kind_key, 0) + 1
                name = f"{article(K.word)} #{count}"
                thing = Thing(kind_key, name, fields, set(), world.new_serial())
                for rule in world.rules_for(kind_key):
                    if not rule.fn(world, thing):
                        raise EnglishError(f'{name} would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                           teach="rule_broken")
                for anc in world.ancestors(kind_key):
                    world.things.setdefault(anc, []).append(thing)
                if world.indexes:
                    world.added(thing)
                created.append(thing)
                return thing

            try:
                value = decode_reply(raw, reply_ct, reply_spec, kinds_info, compiler.web_names, build_thing=build)
            except EnglishError:
                undo()
                raise
            if created:
                world.changed = True
            env.vars[slot] = value

        step.sym = SOpaque("asking or sending to the web", line)
        return step

    def ask_web(self, s):
        self.web_in_view(s, s.peek(1))
        s.next()
        s.next()
        self.no_change_here(s, "ask the web")
        usage = ('For example: "Ask the web for "https://weather.example/today" and let the weather (forecast) '
                 'be the reply."')
        s.expect_word("for", hint=usage, teach="web_form")
        address = self.web_address(s, usage)
        s.expect_word("and", hint=usage, teach="web_form")
        s.expect_word("let", hint=usage, teach="web_form")
        name, toks, type_, type_tok = self.reply_name(s, usage, "web_form")
        if not self.web_reply_ok(type_):
            s.fail(f"I can't ask the web for {self.describe(base(type_))}.", type_tok,
                   hint="A reply can be text, a number, money, a percentage, yes or no, a choice, a pattern, a kind, "
                        "or a list of one of those.", teach="web_form")
        for word in ("be", "the", "reply"):
            s.expect_word(word, hint=usage, teach="web_form")
        self.end(s)
        self.web_mark_made(type_, s.line)
        slot = self.bind_reply(s, name, toks, type_, "the web's reply")
        self.asking = True
        return self.web_step("GET", address.fn, None, None, slot, type_, s.line)

    def send_web(self, s):
        send_tok = s.next()
        self.no_change_here(s, "send to the web")
        if self.in_whichever > 0 and self.linting(s.line):
            self.lint.warn(s.line, send_tok.col, send_tok.end - send_tok.col,
                           '"Send" inside "Whichever finishes first:" may still be received even if another strand wins.',
                           hint="Nothing is sent again by itself; if the request must not happen twice, check before sending again.",
                           teach="web_form")
        usage = 'For example: "Send the order to "https://kitchen.example/orders" and let the receipt (receipt) be the reply."'
        value = self.expr(s)
        self.need(s, value)
        sendable = value.type == "text" or is_list(value.type) or (value.type in self.kinds and value.type != "\0thing")
        if not sendable:
            if "send" in self.procs:
                s.fail_span(f'This could be your verb "send" or the web library\'s "Send": the web library sends a '
                            f"thing, a list or a text, not {self.describe(value.type)}.", value.span,
                            hint='Check the roles of your verb "send", or send text or a thing to a web address.',
                            teach="web_form")
            s.fail_span(f"Send a thing, a list or a text, not {self.describe(value.type)}.", value.span,
                        hint='Put the value in a thing, or fill it into text such as "{the count}".', teach="web_form")
        s.expect_word("to", hint=usage, teach="web_form")
        address = self.web_address(s, usage, ambiguous_send=("send" in self.procs))
        slot = type_ = None
        if s.eat_word("and"):
            s.expect_word("let", hint=usage, teach="web_form")
            name, toks, type_, type_tok = self.reply_name(s, usage, "web_form")
            if not self.web_reply_ok(type_):
                s.fail(f"I can't read a web reply as {self.describe(base(type_))}.", type_tok,
                       hint="A reply can be text, a number, money, a percentage, yes or no, a choice, a pattern, "
                            "a kind, or a list of one of those.", teach="web_form")
            for word in ("be", "the", "reply"):
                s.expect_word(word, hint=usage, teach="web_form")
            self.end(s)
            self.web_mark_made(type_, s.line)
            slot = self.bind_reply(s, name, toks, type_, "the web's reply")
        else:
            self.end(s)
        self.asking = True
        self.affects("set", ("library", "web"))
        return self.web_step("POST", address.fn, value.fn, value.type, slot, type_, s.line)

    def write(self, s):
        """Write [base64] <text> to the file <text>."""
        s.next()
        as_base64 = False
        if self.uses_system() and s.at_word("base64") and not s.peek(1).is_word("to"):
            s.next()
            as_base64 = True
        value = self.expr(s)
        usage = 'For example: "Write "Hello" to the file "notes.txt"."'
        if s.at_end():
            # The value was read here, so it can be repeated: Say takes any value but a list,
            # and Write takes text.
            say = "..." if is_list(value.type) else value.text
            written = value.text if value.type == "text" else "..."
            s.fail('"Write" puts text into a file, so it needs "to the file ...".', s.toks[0],
                   hint="To show it, write: " + full_stop(f"Say {say}")
                        + f'\nTo write it to a file: Write {written} to the file "notes.txt".', teach="file_form",
                   fix=self.whole(s, full_stop(f"Say {say}")) if say != "..." else None)
        for word in ("to", "the", "file"):
            s.expect_word(word, hint=usage, teach="file_form")
        if as_base64:
            self.no_change_here(s, "write to a file")
            self.need(s, value)
            if value.type != "text":
                s.fail_span(f"Base64 data must be text, not {self.describe(value.type)}.", value.span, teach="fit")
            path = self.file_name(s)
            self.end(s)
            self.affects("set", ("file", path.fn(None) if path.literal else None))
            vf, pf = value.fn, path.fn
            from .libraries import system as system_lib
            def b64_step(env, vf=vf, pf=pf, writer=system_lib.write_file_base64):
                encoded, dest = vf(env), pf(env)
                if env.world.testing is None:
                    writer(dest, encoded)
            b64_step.sym = SMutate("file", None, None, None, tuple(x for x in (value.sym, path.sym) if x is not None), s.line)
            return self.changing(b64_step)
        return self.file_write(s, value, append=False)

    def file_write(self, s, value, append):
        """The rest of "Write ... to the file <text>." or "Add ... to the file <text>."."""
        self.no_change_here(s, "write to a file")
        self.need(s, value)
        if value.type != "text":
            s.fail_span(f"Only text can be written to a file, but {value.text} is {self.describe(value.type)}.",
                        value.span, hint='To write a number, fill it into a text: "{the count}".', teach="fit")
        path = self.file_name(s)
        self.end(s)
        self.affects("set", ("file", path.fn(None) if path.literal else None))
        vf, pf = value.fn, path.fn

        def step(env):
            text = vf(env)
            path = pf(env)
            if env.world.testing is None:  # --test writes no files
                write_file(path, text, append)
        step.sym = SMutate("file", None, None, None, tuple(x for x in (value.sym, path.sym) if x is not None), s.line)
        return self.changing(step)  # an adjective may be worked out from a file

    def example(self, s):
        s.next()
        s.next()
        s.eat_punct(",")
        cond = self.condition(s)
        self.end(s)
        fn, subject, line = cond.fn, cond.subject, s.line

        def step(env):
            world = env.world
            if not fn(env):
                hint = None
                if subject is not None:
                    hint = f"In fact, {subject.text} is {fmt(subject.fn(env), subject.type)}."
                if world.testing is not None:  # --test: note it, and go on
                    unit = getattr(line, "unit", None)
                    file = unit.file if unit is not None and unit.kind == "chapter" else None
                    world.testing.append(Example(file, line.number, line.text.strip(), False, hint))
                    return
                raise EnglishError("This example doesn't hold.", stage="run", hint=hint, teach="example")
            world.examples += 1
            if world.testing is not None:
                unit = getattr(line, "unit", None)
                file = unit.file if unit is not None and unit.kind == "chapter" else None
                world.testing.append(Example(file, line.number, line.text.strip(), True, None))
        step.sym = SNoop(exprs=(cond.sym,) if cond.sym is not None else ())
        return step

    def for_each(self, s):
        s.next()
        if not s.at_word("each"):
            self.for_advice(s)
        s.expect_word("each", hint='For example: "For each dragon:"', teach="loop_form")
        if len(s.toks) > s.i + 5 and all(tok.is_word(word) for tok, word in zip(s.toks[-5:-1], TOGETHER)):
            toks, at = s.toks[:-5] + s.toks[-1:], s.i
            s = Sentence(s.line, toks)
            s.i, s.together = at, True
        j = s.i
        while s.toks[j].kind == "WORD" and s.toks[j].low not in KEYWORDS:
            j += 1
        if j > s.i and s.toks[j].is_word("at"):
            k = j + 1
            while s.toks[k].kind == "WORD" and s.toks[k].low not in KEYWORDS:
                k += 1
            if k > j + 1 and s.toks[k].is_word("in"):
                return self.for_each_named(s, j, pos_range=(j + 1, k), in_at=k)
        if j > s.i and s.toks[j].is_word("in"):
            return self.for_each_named(s, j)
        coll = self.collection(s, plural=False)
        self.end(s)
        name = self.kinds[coll.kind].word
        if self.scope.find(name):
            s.fail(
                f'There is already a "{name}" in view here, so "the {name}" would mean two things.', s.toks[2],
                hint=f'Give the loop\'s thing its own name: "For each other in {self.kinds[coll.kind].plural}:".',
                teach="ambiguous_name",
            )
        self.affects(None, ("things", coll.kind))
        return self.each_loop(s, name, coll.fn, Binding(name, coll.kind, focus=True))

    def for_each_named(self, s, j, pos_range=None, in_at=None):
        """For each <name> [at <pos>] in <group, in the plural>:   or   For each <name> [at <pos>] in <list>:"""
        toks = s.toks[s.i:j]
        pos_toks = s.toks[pos_range[0]:pos_range[1]] if pos_range is not None else None
        s.i = (in_at if in_at is not None else j) + 1  # past "in"
        name = " ".join(t.low for t in toks)
        pos_name = " ".join(t.low for t in pos_toks) if pos_toks else None
        if self.scope.find(name) or name in self.names or name in self.workouts:
            s.fail(
                f'"{name}" already means something here, so "the {name}" would mean two things.', toks[0],
                hint="Choose another name for the loop's thing.", teach="taken",
            )
        pos_binding = None
        if pos_name is not None:
            if pos_name == name:
                s.fail(f'"{pos_name}" cannot name both the item and its position in the same loop.', pos_toks[0], teach="taken")
            if self.scope.find(pos_name) or pos_name in self.names or pos_name in self.workouts:
                s.fail(f'"{pos_name}" already means something here.', pos_toks[0],
                       hint="Choose another name for the loop position.", teach="taken")
            self.not_an_adjective(s, pos_toks, "the name of a loop position")
            self.made(pos_name, "a loop position", s.line)
            pos_binding = Binding(pos_name, "number", focus=False)
            self.defines("loop position", pos_name, s.line, pos_toks[0].col, pos_toks[-1].end - pos_toks[0].col,
                         type_="number", span=block_span(s.line.children) or (s.line.number, s.line.number))
        # "For each ancient rival in dragons:" reads as a filter: "For each ancient dragon:".
        in_idx = in_at if in_at is not None else j
        group, fix = s.toks[in_idx + 1:-1], None
        noun = self.nouns.get(group[0].low) if len(group) == 1 and group[0].kind == "WORD" else None
        if len(toks) == 2 and noun and noun[1] and toks[0].low in self.kinds[noun[0]].adjectives:
            fix = swap(s.line, toks[0].col, group[0].end, f"{toks[0].text} {self.kinds[noun[0]].word}")
        self.not_an_adjective(s, toks, "the name of a loop's thing", fix)
        self.made(name, "a loop's thing", s.line)
        items = None
        if not self.group_head(s):
            mark = (s.i, len(self.notes))
            self.keep_match = (s, s.i)
            try:
                items = self.expr(s)
            except EnglishError:
                items = None
            self.keep_match = None
            if items is not None and s.at_end():
                if not (is_list(items.type) or is_set(items.type)):
                    s.fail_span(f"{cap(items.text)} is {self.describe(items.type)}, not a group of things, a list or a set.",
                                items.span, teach="list")
            else:
                items = None
                s.i = mark[0]
                del self.notes[mark[1]:]
        if items is not None:
            self.need(s, items)
            item = set_item_type(items.type) if is_set(items.type) else item_type(items.type)
            binding = Binding(name, item, focus=item in self.kinds)
            get = items.fn
        else:
            coll = self.collection(s, plural=True)
            self.end(s)
            binding = Binding(name, coll.kind, focus=True)
            get = coll.fn
        self.kind_named(s, name, binding.type, (toks[0].col, toks[-1].end), "loop's thing")
        self.defines("loop name", name, s.line, toks[0].col, toks[-1].end - toks[0].col, type_=binding.type,
                     span=block_span(s.line.children) or (s.line.number, s.line.number))
        if items is None:
            self.affects(None, ("things", binding.type))
        return self.each_loop(s, name, get, binding, group=items is None, pos_binding=pos_binding)

    def each_loop(self, s, name, items, binding, group=True, pos_binding=None):
        """The block of a For each, one round after another, or with "at the same time" one strand
        for each thing (section 12.4)."""
        if not getattr(s, "together", False):
            loop, body = self.loop_body(s.line.children, noun=name, binding=binding, extra_binding=pos_binding)
            inv_sym, inv_line, inv_clauses = getattr(self, "last_loop_inv", (None, None, ()))
            step = self.each_step(name, items, loop, body, group, pos_name=pos_binding.name if pos_binding else None)
            step.sym = SLoop("each", None, inv_sym, inv_line, tuple(getattr(st, "sym", None) for st in body),
                             s.line, loop, inv_clauses=inv_clauses)
            return step
        self.strand_form(s, "For each ... at the same time")
        effects = Effects(Scope(self.scope))
        self.own_things.add(binding.slot)
        try:
            with self.recording(effects):
                loop, body = self.loop_body(s.line.children, noun=name, binding=binding, together=True,
                                            extra_binding=pos_binding)
        finally:
            self.own_things.discard(binding.slot)
        self.conflict_checks.append((s.line, [effects, effects], "together", None))
        return self.together_step(name, items, loop, body, group, pos_name=pos_binding.name if pos_binding else None)

    def each_step(self, name, items, loop, body, group=True, pos_name=None):
        """The loop itself. A group is settled when the loop starts, but a thing
        removed before its turn comes is not visited."""
        run = self.run_block

        def step(env):
            idx = 0
            for thing in items(env):
                if group and thing.removed:
                    continue
                idx += 1
                inner = Env(env)
                inner.vars[name] = thing
                if pos_name is not None:
                    inner.vars[pos_name] = Fraction(idx)
                try:
                    run(body, inner)
                except _SkipRound as signal:
                    if signal.loop != loop:
                        raise
                except _StopLoop as signal:
                    if signal.loop != loop:
                        raise
                    break

        if may_wait(body):
            async def waiting(env):
                idx = 0
                for thing in await awaited(items, env):
                    if group and thing.removed:
                        continue
                    idx += 1
                    inner = Env(env)
                    inner.vars[name] = thing
                    if pos_name is not None:
                        inner.vars[pos_name] = Fraction(idx)
                    if not await round_of(body, Env(inner), loop):
                        break
            step.waits = waiting
        return step

    def repeat(self, s):
        s.next()
        count = self.expr(s)
        self.need(s, count)
        if count.type != "number":
            s.fail_span(f"I need a plain number of times, but {count.text} is {self.describe(count.type)}.", count.span,
                        teach="fit")
        s.expect_word("times", hint='For example: "Repeat 3 times:"', teach="loop_form")
        self.end(s)
        loop, body = self.loop_body(s.line.children)
        inv_sym, inv_line, inv_clauses = getattr(self, "last_loop_inv", (None, None, ()))
        fn, run = count.fn, self.run_block

        def step(env):
            n = fn(env)
            if n.denominator != 1 or n < 0:
                raise EnglishError(f"I can't repeat something {fmt(n, 'number')} times.", stage="run", recoverable=True,
                                   hint="Repeat takes a whole number that is not negative.", teach="count")
            for _ in range(int(n)):
                try:
                    run(body, env)
                except _SkipRound as signal:
                    if signal.loop != loop:
                        raise
                except _StopLoop as signal:
                    if signal.loop != loop:
                        raise
                    break

        if may_wait(body):
            async def waiting(env):
                n = await awaited(fn, env)
                if n.denominator != 1 or n < 0:
                    step(env)
                for _ in range(int(n)):
                    if not await round_of(body, Env(env), loop):
                        break
            step.waits = waiting
        step.sym = SLoop("repeat", None, inv_sym, inv_line, tuple(getattr(st, "sym", None) for st in body), s.line,
                         loop, count_expr=count.sym, inv_clauses=inv_clauses)
        return step

    def while_loop(self, s):
        s.next()
        mark = s.i

        def head():  # checked before every round, so compiled with what is known then
            s.i = mark
            found = self.condition(s)
            self.end(s)
            return found
        outer, self.asking = self.asking, False
        loop, body, found = self.loop_body(s.line.children, head=head)
        inv_sym, inv_line, inv_clauses = getattr(self, "last_loop_inv", (None, None, ()))
        cond, asks = found.fn, self.asking
        self.asking = outer
        run = self.run_block

        def step(env):
            turns = 0
            while cond(env):
                turns += 1
                if turns > LOOP_LIMIT:
                    raise EnglishError(
                        f"This loop has gone round {LOOP_LIMIT:,} times, so I stopped it.", stage="run",
                        hint="Look at what its condition tests: something in the block has to change it.",
                        teach="loop_limit",
                    )
                try:
                    run(body, env)
                except _SkipRound as signal:
                    if signal.loop != loop:
                        raise
                except _StopLoop as signal:
                    if signal.loop != loop:
                        raise
                    break

        if asks or may_wait(body):
            async def waiting(env):
                turns = 0
                while await awaited(cond, env):
                    turns += 1
                    if turns > LOOP_LIMIT:
                        raise EnglishError(
                            f"This loop has gone round {LOOP_LIMIT:,} times, so I stopped it.", stage="run",
                            hint="Look at what its condition tests: something in the block has to change it.",
                            teach="loop_limit",
                        )
                    if not await round_of(body, Env(env), loop):
                        break
            step.waits = waiting
        step.sym = SLoop("while", found.sym, inv_sym, inv_line, tuple(getattr(st, "sym", None) for st in body),
                         s.line, loop, inv_clauses=inv_clauses)
        return step

    def call(self, s, verbs, readings=None):
        """A verb used as a sentence. A verb with several shapes (define_procedure), and the
        verbs whose words start the sentence ("draw" and "draw the battle screen"), are each
        tried; the sentence must fit exactly one."""
        vtok = s.peek()
        if readings is None:
            readings = [(shape, count) for key, count in verbs for shape in self.procs[key].shapes]
        if len(readings) == 1:
            s.i += readings[0][1]
            return self.call_shape(s, vtok, readings[0][0])
        start, notes, present = s.i, len(self.notes), self.present
        saved_scope_names = dict(self.scope.names)
        saved_declared = len(self.declared)
        saved_defined = len(self.defined)
        found, errors = [], []
        for shape, count in readings:
            s.i, self.present = start + count, present
            del self.notes[notes:]
            self.scope.names.clear()
            self.scope.names.update(saved_scope_names)
            del self.declared[saved_declared:]
            del self.defined[saved_defined:]
            try:
                self.call_shape(s, vtok, shape)
                found.append((shape, count))
            except EnglishError as error:
                errors.append(error)
        s.i, self.present = start, present
        del self.notes[notes:]
        self.scope.names.clear()
        self.scope.names.update(saved_scope_names)
        del self.declared[saved_declared:]
        del self.defined[saved_defined:]
        if len(found) == 1:
            s.i += found[0][1]
            return self.call_shape(s, vtok, found[0][0])
        if found:
            shown = "\n".join(f"  ({k}) {shape.usage()}" for k, (shape, _) in enumerate(found, 1))
            if len({shape.verb for shape, _ in found}) == 1:
                s.fail(f'This sentence fits more than one shape of "{found[0][0].verb}":', vtok, hint=shown,
                       teach="ambiguous_name")
            s.fail("This sentence can be read with more than one verb:", vtok,
                   hint=shown + "\nRename one of the verbs, so that each sentence reads one way.",
                   teach="ambiguous_name")
        raise max(errors, key=lambda error: (error.col or 0))

    @staticmethod
    def role_or_verb(s, proc, tok, adj, value):
        verb_roles = {p.prep: p for p in proc.params if p.prep}
        role = next((r for r in adj.roles if r.prep in verb_roles), None)
        if role is None:
            return
        readings = (f'  (1) "{role.prep} ..." is {article(role.name)} that "{tok.text}" takes\n'
                    f'  (2) "{role.prep} ..." is {article(verb_roles[role.prep].name)} that "{proc.verb}" takes')
        s.fail(f'"{tok.text} {role.prep}" at the end of a "whose" can be read two ways:', tok,
               hint=f'{readings}\nName the group first: "Let the chosen be {value.text}.", and then '
                    f'{proc.verb} the chosen.', teach="adjective_roles")

    def call_shape(self, s, vtok, proc):
        if proc._prescanned and self.verb is None and self.workout is None:
            s.fail(f'"{proc.verb}" is defined later in this file ({where(proc.line)}).', vtok,
                   hint="Move this call after its definition.", teach="unknown_verb")
        if self.verb is not proc:
            proc.used = True
        if self.workout is not None:
            s.fail(
                f'Working something out can\'t change anything, and "{proc.verb}" is a verb.', vtok,
                hint='A "To work out" block may use other worked-out values, but not verbs.', teach="working_out",
            )
        by_prep = {p.prep: p for p in proc.params}
        usage = "It goes: " + proc.usage()
        args = {}

        def take(param):
            if s.at_end():
                s.fail(f'The sentence stops too soon: "{proc.verb.capitalize()}" needs {article(param.name)} here.',
                       hint=usage, teach="verb_roles")
            self.choice_expected(s, param.type)
            filtered = len(self.filter_roles)
            value = ((self.group_as_list(s) if is_list(param.type) else None)
                     or self.record_copy_expr(s) or self.record_expr(s) or self.expr(s))
            value = self.settled(s, value, param.type)
            for tok, adj in self.filter_roles[filtered:]:
                self.role_or_verb(s, proc, tok, adj, value)
            numeric_choice = (proc.unit.kind == "library" and param.type in self.choice_sets
                              and self.choice_sets[param.type].word in getattr(
                                  self.libraries[proc.unit.name][0], "NUMERIC_CHOICES", ())
                              and value.type == "number")
            if not numeric_choice and not self.fits(value.type, param.type):
                if base(value.type) == base(param.type):
                    self.need(s, value)
                s.fail_span(
                    f'"{proc.verb.capitalize()}" wants {article(param.name)} here, '
                    f"but {value.text} is {self.describe(value.type)}.", value.span, hint=usage, teach="fit",
                )
            args[param.name] = value

        if None in by_prep:
            if s.at_end() or (s.peek().kind == "WORD" and s.peek().low in by_prep):
                s.fail(f'{proc.verb.capitalize()} what? "{proc.verb.capitalize()}" needs {article(by_prep[None].name)} '
                       "straight after it.", hint=usage, teach="verb_roles")
            take(by_prep[None])
        while not s.at_end():
            if proc.return_type is not None and (
                s.at_words("and", "let") or s.at_words("and", "set") or s.at_words("and", "ignore")
            ):
                break
            ptok = s.next()
            param = by_prep.get(ptok.low) if ptok.kind == "WORD" else None
            if param is None:
                links = [p.prep for p in proc.params if p.prep]
                if ptok.kind == "WORD" and ptok.low in PREPOSITIONS and links:
                    s.fail(f'"{proc.verb.capitalize()}" was taught with {join_words(f"{chr(34)}{w}{chr(34)}" for w in links)}, '
                           f'not "{ptok.text}".', ptok, hint=usage, teach="verb_roles",
                           fix=s.replace(ptok, links[0]) if len(links) == 1 else None)
                s.fail(f'I don\'t know how "{ptok.text}" fits with "{proc.verb}".', ptok, hint=usage,
                       teach="verb_roles")
            if param.name in args:
                s.fail(f'"{ptok.text}" appears twice.', ptok, hint=usage, teach="verb_roles")
            take(param)
        missing = [p for p in proc.params if p.name not in args]
        if missing:
            wanted = join_words(f"{p.prep} {article(p.name)}" for p in missing)
            s.fail(f'"{proc.verb.capitalize()}" is missing something: {wanted}.', hint=usage, teach="verb_roles")
        ret_mode = None
        ret_slot = None
        ret_name = None
        ret_type = None
        ret_target = None
        ret_put = None
        if proc.return_type is not None:
            if s.at_end():
                s.fail(
                    f'"{proc.verb.capitalize()}" gives {self.describe(proc.return_type)}; handle its result.',
                    vtok,
                    hint='Write "... and let x be the result.", "... and set x to the result.", or "... and ignore the result.".',
                    teach="verb_roles",
                )
            s.expect_word("and", teach="verb_roles")
            if s.eat_word("let"):
                ret_mode = "let"
                s.eat_word("the")
                ntoks = []
                while s.peek().kind == "WORD" and not s.at_word("be"):
                    ntoks.append(s.next())
                if not ntoks:
                    s.fail('After "and let" comes a name for the result.', teach="verb_roles")
                self.check_new_name(s, ntoks, "a variable")
                ret_name = " ".join(t.low for t in ntoks)
                if s.eat_punct("("):
                    explicit_t = self.bracket_type(s)
                    if not self.fits(proc.return_type, explicit_t):
                        s.fail(f'"{proc.verb.capitalize()}" gives {self.describe(proc.return_type)}, not {self.describe(explicit_t)}.',
                               ntoks[0], teach="fit")
                    ret_type = explicit_t
                else:
                    ret_type = proc.return_type
                for w in ("be", "the", "result"):
                    s.expect_word(w, hint='Write "... and let <name> be the result.".', teach="verb_roles")
                self.end(s)
                ret_slot = self.bind_reply(s, ret_name, ntoks, ret_type, "the result")
                self.scope.names[ret_name].let = True
            elif s.eat_word("set"):
                ret_mode = "set"
                ret_target = self.target(s)
                if ret_target.target[0] == "var":
                    b = self.scope.find(ret_target.target[1])
                    if b is not None:
                        b.reads = max(0, b.reads - 1)
                for w in ("to", "the", "result"):
                    s.expect_word(w, hint='Write "... and set <target> to the result.".', teach="verb_roles")
                self.end(s)
                if ret_target.target[0] == "item":
                    _, list_target, idx_expr = ret_target.target
                    want_item = item_type(list_target.declared)
                    if not self.fits(proc.return_type, want_item):
                        s.fail_span(
                            f'"{proc.verb.capitalize()}" gives {self.describe(proc.return_type)}, which does not fit an item of {list_target.text} ({self.describe(want_item)}).',
                            ret_target.span, teach="fit",
                        )
                    put_list = self.store(list_target)
                    lf, nf, shown = list_target.fn, idx_expr.fn, list_target.text
                    def put_item(env, val, put_list=put_list, lf=lf, nf=nf, shown=shown):
                        values, n = lf(env), nf(env)
                        if n.denominator != 1 or not 1 <= n <= len(values):
                            raise EnglishError(
                                f"There is no item {fmt(n, 'number')} of {shown}: it has "
                                f"{len(values)} item{'' if len(values) == 1 else 's'}.",
                                stage="run", recoverable=True, teach="missing_item",
                            )
                        at = int(n) - 1
                        put_list(env, values[:at] + (val,) + values[at + 1:])
                    ret_put = put_item
                    self.changed_by(list_target, False)
                else:
                    if not self.fits(proc.return_type, ret_target.declared):
                        s.fail_span(
                            f'"{proc.verb.capitalize()}" gives {self.describe(proc.return_type)}, which does not fit {ret_target.text} ({self.describe(ret_target.declared)}).',
                            ret_target.span, teach="fit",
                        )
                    ret_put = self.store(ret_target)
                    self.changed_by(ret_target, False)
            elif s.eat_word("ignore"):
                ret_mode = "ignore"
                for w in ("the", "result"):
                    s.expect_word(w, hint='Write "... and ignore the result.".', teach="verb_roles")
                self.end(s)
            else:
                s.fail('After "and" comes "let ... be the result", "set ... to the result", or "ignore the result".',
                       s.peek(), teach="verb_roles")
        self.note(
            f'"{proc.verb}" → ' + ", ".join(f"{name} = {value.text}" for name, value in args.items())
        )
        self.forget_after_verb()
        if ret_mode == "set" and ret_target is not None:
            rt = ret_target
            while rt.target[0] in ("entry", "item"):
                rt = rt.target[1]
            if rt.target[0] == "var":
                self.forget(("var", rt.target[1]))
                if rt is ret_target and not is_opt(proc.return_type) and is_opt(ret_target.declared):
                    self.present = self.present | {("var", rt.target[1])}
            elif rt.target[0] == "field":
                self.forget(("field", rt.target[2]))
        if getattr(proc, "effects", None) is not None:
            self.merge_effects(proc.effects, args)
        if self.verb is not None and getattr(self.verb, "effects", None) is not None and getattr(proc, "effects", None) is not None:
            arg_tags = {p.name: self.owner_tag(args[p.name]) for p in proc.params}
            self.call_edges.append((self.verb, proc, arg_tags, s.line))
        fns = [(name, value.fn) for name, value in args.items()]
        line = s.line
        has_return = proc.return_type is not None

        def deliver(env, val):
            if ret_mode == "let":
                env.vars[ret_slot] = val
            elif ret_mode == "set":
                ret_put(env, val)

        def step(env):
            world = env.world
            frame = Env(world.globals)
            for name, fn in fns:
                frame.vars[name] = fn(env)
            world.depth += 1
            answered = False
            answer_val = None
            try:
                if world.depth > CALL_LIMIT:
                    raise EnglishError(
                        f'"{proc.verb}" keeps calling itself; I stopped after {CALL_LIMIT} levels.', stage="run",
                        hint="Look for the case where it can finish without using itself.", teach="depth",
                    )
                for inner in proc.body:
                    inner(frame)
            except _Answer as ans:
                if not has_return:
                    raise
                answered = True
                answer_val = ans.value
            except _StopVerb:
                pass
            except EnglishError as error:
                if error.line is not None and error.line is not line and len(error.trace) < 5:
                    error.trace.append(line)
                raise
            finally:
                world.depth -= 1
            if has_return:
                if not answered:
                    raise EnglishError(f'"{proc.verb.capitalize()}" finished without an answer.', stage="run",
                                       teach="answer_paths")
                deliver(env, answer_val)

        if proc.body is None or may_wait(proc.body):
            async def waiting(env):
                if not may_wait(proc.body):
                    step(env)
                    return
                world = env.world
                frame = Env(world.globals)
                for name, fn in fns:
                    frame.vars[name] = await awaited(fn, env)
                world.depth += 1
                answered = False
                answer_val = None
                try:
                    if world.depth > CALL_LIMIT:
                        step(env)
                    await carry_out(proc.body, frame)
                except _Answer as ans:
                    if not has_return:
                        raise
                    answered = True
                    answer_val = ans.value
                except _StopVerb:
                    pass
                except EnglishError as error:
                    if error.line is not None and error.line is not line and len(error.trace) < 5:
                        error.trace.append(line)
                    raise
                finally:
                    world.depth -= 1
                if has_return:
                    if not answered:
                        raise EnglishError(f'"{proc.verb.capitalize()}" finished without an answer.', stage="run",
                                           teach="answer_paths")
                    deliver(env, answer_val)
            step.waits = waiting
        if ret_mode == "set" and (ret_target.target[0] != "var" or ret_target.target[1] in self.globals.names):
            self.changing(step)
        if proc.unit is not None and proc.unit.kind == "library":
            step.sym = SOpaque(f"the {proc.unit.name} library", line)
        else:
            sym_target = None
            if ret_mode == "set" and ret_target is not None:
                if ret_target.target[0] == "var":
                    sym_target = ("var", ret_target.target[1], ret_target.declared)
                elif ret_target.target[0] == "field":
                    sym_target = ("field", ret_target.target[1].sym, ret_target.target[2], ret_target.target[3].name, ret_target.declared)
                elif ret_target.target[0] in ("entry", "item"):
                    rt = ret_target
                    while rt.target[0] in ("entry", "item"):
                        rt = rt.target[1]
                    root_sym = None
                    if rt.target[0] == "var":
                        root_sym = ("var", rt.target[1])
                    elif rt.target[0] == "field":
                        root_sym = ("field", rt.target[1].sym, rt.target[2], rt.target[3].name)
                    sym_target = (ret_target.target[0], root_sym)
            step.sym = SCall(
                proc, tuple(args[p.name].sym for p in proc.params), line,
                ret_slot=ret_slot, ret_name=ret_name, ret_type=ret_type, ret_target=sym_target,
            )
        return step

    def in_every_case(self, s):
        for _ in range(3):
            s.next()
        s.eat_punct(",")
        cond = self.condition(s)
        self.end(s)
        self.has_promises = True
        fn, line = cond.fn, s.line

        def step(env):
            checker = getattr(env.world, "proving_check", None)
            if checker is not None:
                checker(line, bool(fn(env)))
        cond_sym = cond.sym if cond.sym is not None else SUnknown(
            "truth", "this condition is not followed by the prover yet"
        )
        step.sym = SPromise(cond_sym, line, line.text.strip())
        return step

    def parse_contracts(self, lines, scope, owner, is_workout=False):
        saved_scope = self.scope
        self.scope = scope
        stage = 0
        idx = 0
        pre_clauses = []
        post_clauses = []
        try:
            while idx < len(lines):
                line = lines[idx]
                if not line.tokens:
                    break
                s = Sentence(line)
                self.line = line
                kind_word = "value" if is_workout else "verb"
                if s.at_words("this", "verb", "only", "works") or s.at_words("this", "value", "only", "works"):
                    s.fail(f'Write "This {kind_word} works only when ..." here.', s.toks[2], teach="promise_form")
                if s.at_words("this", "verb", "works", "only", "if") or s.at_words("this", "value", "works", "only", "if"):
                    s.fail(f'Write "This {kind_word} works only when ..." (use "when", not "if").',
                           s.toks[4], teach="promise_form", fix=s.replace(s.toks[4], "when"))
                if s.at_words("this", "verb", "works", "when") or s.at_words("this", "value", "works", "when"):
                    s.fail(f'Write "This {kind_word} works only when ..." here.',
                           s.toks[3], teach="promise_form", fix=swap(line, s.toks[3].col, s.toks[3].end, "only when"))
                if s.at_words("this", "verb", "only", "changes"):
                    s.fail('Write "This verb changes only ..." (or "This verb changes nothing.") here.',
                           s.toks[2], teach="promise_form")
                if s.at_words("this", "verb", "does", "not", "change", "anything"):
                    s.fail('Write "This verb changes nothing." here.',
                           s.toks[2], teach="promise_form",
                           fix=swap(line, s.toks[0].col, s.toks[5].end, "This verb changes nothing"))
                if s.at_words("this", "value", "changes"):
                    s.fail('A worked-out value already changes nothing, so it does not use a "changes" promise.',
                           s.toks[0], teach="promise_form")
                if s.at_words("at", "the", "end") or s.at_words("in", "the", "end"):
                    s.fail('Write "By the end, ..." here.', s.toks[0], teach="promise_form",
                           fix=swap(line, s.toks[0].col, s.toks[2].end, "By the end"))
                is_pre = s.at_words("this", "value", "works", "only", "when") if is_workout else s.at_words("this", "verb", "works", "only", "when")
                is_wrong_pre = s.at_words("this", "verb", "works", "only", "when") if is_workout else s.at_words("this", "value", "works", "only", "when")
                is_changes_nothing = s.at_words("this", "verb", "changes", "nothing")
                is_changes = s.at_words("this", "verb", "changes", "only") or is_changes_nothing
                is_post = s.at_words("by", "the", "end")
                if is_wrong_pre:
                    want = '"This value works only when"' if is_workout else '"This verb works only when"'
                    s.fail(f"Write {want} here.", s.toks[1], teach="promise_form")
                if not (is_pre or is_changes or is_post):
                    break
                if (is_pre or is_changes) and "this" in self.procs:
                    s.fail('This could be your verb "this" or a promise starting with "This".', s.toks[0],
                           hint='Rename your verb "this" so each sentence reads one way.', teach="ambiguous_name")
                self.needs_block(s, False)
                if is_pre:
                    if stage > 1:
                        s.fail('"works only when" comes first at the start of the block, before "changes only" and "By the end".',
                               s.toks[0], teach="promise_form")
                    for _ in range(5):
                        s.next()
                    self.in_works_only_when = True
                    try:
                        cond = self.condition(s)
                        self.end(s)
                    finally:
                        self.in_works_only_when = False
                    c_sym = cond.sym if cond.sym is not None else SUnknown(
                        "truth", "I can't follow this condition yet"
                    )
                    pre_clauses.append((c_sym, line))
                    self.present = self.present | cond.nt
                    self.has_promises = True
                    stage = 1
                elif is_changes:
                    if is_workout:
                        s.fail('A worked-out value already changes nothing, so it does not use "This verb changes only".',
                               s.toks[0], teach="promise_form")
                    if stage >= 2:
                        s.fail('"This verb changes only" comes after "works only when" and before "By the end", once.',
                               s.toks[0], teach="promise_form")
                    for _ in range(4):
                        s.next()
                    if is_changes_nothing:
                        targets = ()
                    else:
                        targets = self.parse_change_targets(s)
                    self.end(s)
                    owner.changes_only = targets
                    owner.changes_line = line
                    self.change_promises.append((owner, targets, line))
                    self.has_promises = True
                    stage = 2
                else:
                    for _ in range(3):
                        s.next()
                    s.eat_punct(",")
                    self.in_by_the_end = True
                    try:
                        cond = self.condition(s)
                        self.end(s)
                    finally:
                        self.in_by_the_end = False
                    c_sym = cond.sym if cond.sym is not None else SUnknown(
                        "truth", "I can't follow this condition yet"
                    )
                    post_clauses.append((c_sym, line))
                    self.has_promises = True
                    stage = 3
                idx += 1
        finally:
            self.scope = saved_scope
        if pre_clauses:
            owner.pre_clauses = tuple(pre_clauses)
            owner.pre_line = pre_clauses[0][1]
            owner.pre_sym = (pre_clauses[0][0] if len(pre_clauses) == 1
                             else SBool("and", tuple(s for s, _ in pre_clauses)))
        if post_clauses:
            owner.post_clauses = tuple(post_clauses)
            owner.post_line = post_clauses[0][1]
            owner.post_sym = (post_clauses[0][0] if len(post_clauses) == 1
                              else SBool("and", tuple(s for s, _ in post_clauses)))
        return lines[idx:]

    def parse_change_targets(self, s):
        targets = []
        while True:
            if s.at_word("each"):
                s.next()
                K = self.need_kind(s, s.next())
                if s.peek().kind != "POS":
                    s.fail(f'After "each {K.word}" write "\'s <property>".', teach="promise_form")
                s.next()
                match = self.match_member(s, K.name)
                if not match or match[0] not in K.fields:
                    s.fail(f'"{K.word}" has no stored property by that name.', teach="unknown_property")
                for _ in range(match[1]):
                    s.next()
                targets.append(("field", K.name, match[0], None))
            elif s.at_words("the", "file"):
                s.next()
                s.next()
                path = self.file_name(s)
                if not path.literal:
                    s.fail_span('"This verb changes only the file ..." needs a quoted file name, not a variable.',
                                path.span, teach="promise_form")
                targets.append(("file", path.fn(None)))
            else:
                expr = self.primary(s, keep=True)
                if expr.target is None:
                    s.fail_span(f'{cap(expr.text)} is not a changeable target for "This verb changes only".',
                                expr.span, teach="promise_form")
                if expr.target[0] == "var":
                    b = self.scope.find(expr.target[1])
                    if b is None or b.slot not in self.globals.names:
                        s.fail_span(f'"{expr.text}" is a role of this verb and cannot change; list stored properties or top-level variables instead.',
                                    expr.span, teach="promise_form")
                    targets.append(("var", b))
                elif expr.target[0] == "field":
                    owner_expr, prop, K = expr.target[1], expr.target[2], expr.target[3]
                    tag = self.owner_tag(owner_expr)
                    if tag is None:
                        s.fail_span(f'A chain of properties like "{expr.text}" can\'t be a target of "This verb changes only".',
                                    expr.span, hint=f'Write "each {K.word}\'s {prop}" instead.', teach="promise_form")
                    targets.append(("field", K.name, prop, tag))
                else:
                    s.fail_span(f'{cap(expr.text)} can\'t be a target of "This verb changes only".', expr.span,
                                teach="promise_form")
            if s.eat_punct(","):
                s.eat_word("and")
                continue
            if s.eat_word("and"):
                continue
            break
        return tuple(targets)

    def _target_covers(self, allowed, key):
        if key[0] == "var":
            return any(t[0] == "var" and t[1] is key[1] for t in allowed)
        if key[0] == "field":
            _, kind, prop, owner = key
            for t in allowed:
                if t[0] == "field" and t[2] == prop and self.is_subkind(kind, t[1]):
                    if t[3] is None or t[3] == owner:
                        return True
            return False
        if key[0] == "file":
            return key[1] is not None and any(t[0] == "file" and t[1] == key[1] for t in allowed)
        return False

    def _suggest_target(self, key):
        if key[0] == "var":
            name = key[1].name
            return name if len(name) == 1 else f"the {name}"
        if key[0] == "field":
            _, kind, prop, owner = key
            if isinstance(owner, tuple) and owner[0] == "role":
                return f"the {owner[1]}'s {prop}"
            if isinstance(owner, tuple) and owner[0] == "thing":
                entry = next((e for e in self.names.values() if e.slot == owner[1]), None)
                if entry is not None:
                    return f"{entry[0]}'s {prop}"
            K = self.kinds.get(kind)
            return f"each {K.word if K else kind}'s {prop}"
        if key[0] == "file":
            return f'the file "{key[1]}"' if key[1] else None
        return None

    def _describe_uncoverable_change(self, key):
        if key[0] == "mark":
            return "changes a stored adjective"
        if key[0] == "things":
            return "makes or removes a thing"
        if key[0] == "library":
            return f'uses the "{key[1]}" library'
        if key[0] == "file":
            return "writes to a file whose name isn't fixed"
        return "changes something outside its own block"

    def _propagate_call_effects(self):
        if not self.call_edges:
            return
        changed = True
        while changed:
            changed = False
            for caller, callee, arg_tags, call_line in self.call_edges:
                callee_locals = (set(callee.effects.boundary.names.values())
                                 if callee.effects.boundary is not None else set())
                existing = {(k, h) for k, h, _ in caller.effects.changes}
                for key, how, _ in list(callee.effects.changes):
                    if key[0] == "var" and (key[1] in callee_locals or key[1].slot not in self.globals.names):
                        continue
                    if key[0] in ("field", "mark"):
                        owner = key[3]
                        if isinstance(owner, tuple) and owner[0] == "role":
                            mapped = (key[0], key[1], key[2], arg_tags.get(owner[1]))
                        else:
                            mapped = key
                    else:
                        mapped = key
                    if (mapped, how) not in existing:
                        existing.add((mapped, how))
                        caller.effects.changes.append((mapped, how, call_line))
                        changed = True

    def check_change_promises(self, linting=False):
        self._propagate_call_effects()
        errors = []
        nonlocal_ids = {id(e) for e in self.nonlocal_reactions}
        for proc, allowed, line in self.change_promises:
            scope_locals = set(proc.effects.boundary.names.values()) if proc.effects.boundary is not None else set()
            direct = list(proc.effects.changes)
            kinds = {key[1] for key, _, _ in direct if key[0] in ("field", "mark")}
            touches_global = any(
                (key[0] == "var" and key[1] not in scope_locals and key[1].slot in self.globals.names)
                or key[0] in ("things", "file", "library")
                for key, _, _ in direct
            )
            fired = set()
            from_reactions = []
            changed = True
            while changed:
                changed = False
                for reacting, extra in self.reaction_effects:
                    if id(extra) in fired:
                        continue
                    triggers = (touches_global and id(extra) in nonlocal_ids) or any(
                        reacting == k or self.is_subkind(k, reacting) or self.is_subkind(reacting, k)
                        for k in kinds
                    )
                    if not triggers:
                        continue
                    fired.add(id(extra))
                    changed = True
                    rline = getattr(extra, "line", None)
                    for key, how, cline in extra.changes:
                        from_reactions.append((key, how, cline, rline))
                        if key[0] in ("field", "mark"):
                            kinds.add(key[1])
                        elif key[0] in ("var", "things", "file", "library"):
                            touches_global = True
            proc_failed = False
            for key, how, cline in direct:
                if key[0] == "var" and (key[1] in scope_locals or key[1].slot not in self.globals.names):
                    continue
                if self._target_covers(allowed, key):
                    continue
                proc_failed = True
                err_line = cline or line
                suggestion = self._suggest_target(key)
                if not allowed:
                    what = f"changes {suggestion}" if suggestion is not None else self._describe_uncoverable_change(key)
                    msg = (f'"{proc.verb}" promises to change nothing on line {line.number}, '
                           f'but line {err_line.number} {what}.')
                    hint = (f'Write "This verb changes only {suggestion}." on line {line.number}, or remove the change.'
                            if suggestion is not None
                            else f'Remove that change, or leave out "This verb changes nothing." on line {line.number}.')
                elif suggestion is not None:
                    msg = (f'"{proc.verb}" promises to change only what it lists on line {line.number}, '
                           f'but line {err_line.number} changes {suggestion}.')
                    hint = f'Add "{suggestion}" to "This verb changes only" on line {line.number}.'
                else:
                    what = self._describe_uncoverable_change(key)
                    msg = (f'"{proc.verb}" promises to change only what it lists on line {line.number}, '
                           f'but line {err_line.number} {what}.')
                    hint = f'Remove that change, or leave out "This verb changes only" on line {line.number}.'
                errors.append(EnglishError(msg, err_line, err_line.indent, len(err_line.text) - err_line.indent,
                                           hint=hint, teach="promise_changes"))
            for key, how, cline, rline in from_reactions:
                if key[0] == "var" and key[1].slot not in self.globals.names:
                    continue
                if self._target_covers(allowed, key):
                    continue
                proc_failed = True
                err_line = rline or cline or line
                suggestion = self._suggest_target(key)
                if not allowed:
                    what = f"a change to {suggestion}" if suggestion is not None else f"one that {self._describe_uncoverable_change(key)}"
                    msg = (f'This reaction sets off {what} (line {cline.number if cline else err_line.number}), '
                           f'which breaks "This verb changes nothing." in "{proc.verb}" (line {line.number}).')
                    hint = (f'Change line {line.number} to "This verb changes only {suggestion}." or remove the change from this reaction.'
                            if suggestion is not None
                            else f'Leave out "This verb changes nothing." in "{proc.verb}", or remove the change from this reaction.')
                elif suggestion is not None:
                    msg = (f'This reaction sets off a change to {suggestion} (line {cline.number if cline else err_line.number}), '
                           f'which breaks "This verb changes only" in "{proc.verb}" (line {line.number}).')
                    hint = f'Add "{suggestion}" to "This verb changes only" in "{proc.verb}" (line {line.number}).'
                else:
                    msg = (f'This reaction {self._describe_uncoverable_change(key)}, which "This verb changes only" '
                           f'in "{proc.verb}" (line {line.number}) cannot cover.')
                    hint = f'Leave out "This verb changes only" in "{proc.verb}", or remove the change from this reaction.'
                errors.append(EnglishError(msg, err_line, err_line.indent, len(err_line.text) - err_line.indent,
                                           hint=hint, teach="promise_changes"))
            if not proc_failed:
                self.note_at(line, "changes nothing" if not allowed else "changes only these targets")
        if errors:
            if linting and self.lint is not None:
                for err in errors:
                    self.lint.add(err, "error")
            else:
                raise errors[0]

    def _replay_verify(self, steps, res):
        if not res.is_top_level or res.teach == "promise_precondition" or not res.transcript or res.line is None:
            return True
        judge_entries = [e for e in res.transcript if e["kind"] == "judge"]
        if not judge_entries:
            return True
        queues = {}
        for entry in judge_entries:
            queues.setdefault(entry["question"], []).append(entry)
        last_by_q = {q: items[-1] for q, items in queues.items()}
        ask_queue = [e["value"] for e in res.transcript if e["kind"] == "ask"]
        model_queue = [e["value"] for e in res.transcript if e["kind"] == "model"]
        violated = {"hit": False}
        recorded = []

        def fake_judge(question, state, choices, meanings):
            q_list = queues.get(question)
            entry = q_list.pop(0) if q_list else last_by_q.get(question)
            if entry is None:
                ans = 0.0 if choices is None else {c: (1.0 if i == 0 else 0.0) for i, c in enumerate(choices)}
            elif choices is None:
                ans = entry["value"]
            else:
                chosen = entry["value"]
                lik = entry.get("likelihood")
                if lik is not None:
                    ans = {c: (lik if c == chosen else 0.0) for c in choices}
                else:
                    ans = {c: (1.0 if c == chosen else 0.0) for c in choices}
            recorded.append({"kind": "judge", "question": question, "state": state, "answer": ans})
            return ans

        def fake_ask(_question):
            if ask_queue:
                val = ask_queue.pop(0)
                return val.strip('"') if isinstance(val, str) else str(val)
            return "0"

        def fake_model(question, state, shape, complaint):
            val = model_queue.pop(0) if model_queue else "0"
            text = val.strip('"') if isinstance(val, str) else str(val)
            recorded.append({"kind": "ask", "question": question, "state": state, "answer": text})
            return text

        def check_hook(line, ok):
            if line is res.line and not ok:
                violated["hit"] = True

        world = World(out=lambda _t: None, ask=fake_ask, model=fake_model, judge=fake_judge)
        world.proving_check = check_hook
        for name in self.libraries:
            world.libraries[name] = {}
        world.rules = {}
        world.superkinds = {k: K.parent for k, K in self.kinds.items() if K.parent is not None}
        try:
            with no_digit_limit():
                for step in steps:
                    world.changed = False
                    step(world.globals)
                    if world.settlers or world.keepers:
                        world.settle(step.line)
        except Exception:
            return False
        if violated["hit"]:
            res.replay_transcript = recorded
        return violated["hit"]

    def check_promises(self, steps, linting=False, check_rules=False):
        if not self.has_promises and not check_rules:
            return []
        self.check_change_promises(linting=linting)
        verifier = Verifier(self, check_rules=check_rules or self.has_promises)
        top_syms = tuple(getattr(step, "sym", None) for step in steps)
        raw_results = verifier.verify_program(top_syms)
        final_results = []
        for res in raw_results:
            if (res.status == "fails" and res.rule_text is None and res.is_top_level
                    and res.teach != "promise_precondition" and res.transcript):
                if not self._replay_verify(steps, res):
                    res.status = "unknown"
                    res.message = "I couldn't confirm a failing case by running the program."
                    res.hint = 'Check one case while running with "For example, ..." instead.'
                    res.counterexample = None
                    res.transcript = None
                    res.teach = "promise_unknown"
            final_results.append(res)
            if res.status == "holds" and res.line is not None:
                if "never reached" in res.message:
                    self.note_at(res.line, "promise never reached (earlier conditions rule out every path)")
                else:
                    self.note_at(res.line, "promise proved for every case")
        self.proof_results = final_results
        self.proved_rules = [text for text, ok in verifier.rule_checked.items() if ok and text not in verifier.rule_broken]
        proved_set = set(self.proved_rules)
        for K in self.kinds.values():
            for rule in K.rules:
                if rule.text in proved_set and rule.line is not None:
                    self.note_at(rule.line, "rule proved for every change")
        for res in final_results:
            line = res.line
            col = line.indent if line is not None else 0
            width = max(1, len(line.text.strip())) if line is not None else 1
            if res.status == "holds":
                if "never reached" in res.message and linting and self.lint is not None and line is not None:
                    self.lint.warn(line, col, width,
                                   "This promise is never reached: earlier conditions rule out every path to it.",
                                   "Check the conditions above it, or remove the unreachable sentence.",
                                   "promise_unknown")
                continue
            if res.rule_text is not None:
                if linting and self.lint is not None and line is not None:
                    self.lint.warn(line, col, width, res.message, res.hint, "promise_rule")
                continue
            teach = res.teach or ("promise_unknown" if res.status == "unknown" else "promise_broken")
            if linting:
                if self.lint is not None:
                    kind = "warning" if res.status == "unknown" else "error"
                    lnum = line.number if line is not None else 1
                    cfile = chapter_of(line).file if line is not None and chapter_of(line) is not None else None
                    self.lint.record(kind, lnum, col, width, res.message, res.hint, cfile, teach)
            else:
                raise EnglishError(res.message, line, col, width, hint=res.hint, teach=teach)
        return final_results

    def note_at(self, line, text):
        if getattr(line, "unit", None) in (None, self.main) and not line.library:
            self.notes.append((line.number, text))


# ------------------------------------------------------------------ program


@contextmanager
def run_limits():
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, RECURSION_LIMIT))
    try:
        with no_digit_limit():
            yield
    finally:
        sys.setrecursionlimit(limit)


class Program:
    def __init__(self, steps, notes, compiler):
        self.steps = steps
        self.notes = notes
        self.compiler = compiler

    def run(self, out=print, ask=None, trace=None, model=None, judge=None, testing=False, *, judges=None,
            simulated=False, web=None, err=None, cli_args=(), blocked_env=()):
        """Carry out the program. `ask` takes a question and returns the reply,
        or None (or raises EOFError) when input has ended; by default it reads
        a line from standard input.

        `model` and `judge` answer "Ask the model" and "Judge" (section 7.8):
        model(question, state, shape, complaint) -> the reply as text, or None for
        no reply; judge(question, state, choices, meanings) -> a chance from 0 to 1
        when `choices` is None, otherwise {choice: chance}. `judges([request, ...])`
        answers several judgements at once, each request being {"question", "state",
        "choices", "meanings", "scale"}, with a list of what `judge` would give for each.
        Without them, every question to a model is the problem "no model".

        `trace`, if given, is called before each sentence is carried out, with
        (depth, file, line, sentence, cause): file is None for the program's own
        file, and cause is None except for the "Whenever" sentence of a reaction or
        a settled block, where it says what set it off ("Adder became pressed").

        If the sentences run to their end, each library's `live(world)` is
        called; then, however the run ended, each library's `finish(world)`.
        Returns the World, which a live library may still bring events into
        (World.event).

        A program that waits or does things at once (section 12) runs its strands
        on a real clock, or with `simulated` on a clock that moves straight to the
        next time something is due."""
        world = World(out, ask, model, judge, judges, web=web, err=err, cli_args=cli_args, blocked_env=blocked_env)
        world.trace = trace
        if testing:
            world.testing = []
        for name in self.compiler.libraries:
            world.libraries[name] = {}
        world.rules = {}
        world.superkinds = {k: K.parent for k, K in self.compiler.kinds.items() if K.parent is not None}
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(limit, RECURSION_LIMIT))  # each English call costs several Python frames
        to_the_end = False  # did the sentences run to their end, with no problem and no "End the program."?
        failures = []
        try:
            world.busy = True  # world.event must wait until the sentences are done
            with no_digit_limit():
                if self.compiler.timed:
                    world.busy = False
                    self.strands(world, simulated or testing)
                    world.strands.begin(self.sentences(world))
                    world.strands.drive()
                else:
                    for step in self.steps:
                        world.changed = False
                        step(world.globals)
                        if world.settlers or world.keepers:  # each top-level sentence is a turn
                            world.settle(step.line)
            to_the_end = True
        except _EndProgram as end_sig:
            world.exit_status = end_sig.status
        except RecursionError:
            raise EnglishError("This program nests more deeply than I can follow.", stage="run",
                               teach="depth") from None
        finally:
            sys.setrecursionlimit(limit)
            world.busy = False
            world.ended = not to_the_end
            if world.strands is not None and (world.ended or not world.strands.keeps_going):
                world.strands.close()
            # A library that goes on working after the sentences starts here; then
            # every library is told the run is over, however it ended. If the run
            # failed, that failure is what propagates, never a failure to finish.
            if to_the_end and not testing:
                failures = self.call_libraries(world, "live", "could not go on")
                if failures:
                    world.ended = True
            failures += self.call_libraries(world, "finish", "could not finish")
        if failures:
            raise EnglishError("A library " + "; ".join(failures), stage="run",
                               hint="This is a fault in the library, not in your program.", teach="library_run")
        return world

    async def run_async(self, out=print, ask=None, trace=None, model=None, judge=None, *, judges=None,
                        on_world=None, simulated=False, web=None, err=None, cli_args=(), blocked_env=()):
        """Run with listeners that may be awaitable: any question, anywhere, may wait for its
        answer, and the program's strands (section 12) take turns meanwhile.

        on_world receives the World before the first sentence. While the program waits, the
        host may bring in events with World.event. Strands still waiting when the sentences
        have run, in a program a library keeps going, go on after this returns.
        """
        world = World(out, ask, model, judge, judges, web=web, err=err, cli_args=cli_args, blocked_env=blocked_env)
        world.trace = trace
        for name in self.compiler.libraries:
            world.libraries[name] = {}
        world.rules = {}
        world.superkinds = {k: K.parent for k, K in self.compiler.kinds.items() if K.parent is not None}
        to_the_end = False
        failures = []
        try:
            if on_world is not None:
                on_world(world)
            if self.compiler.timed or self.compiler.asks or self.compiler.uses_web():
                self.strands(world, simulated)
                strands = world.strands
                strands.loop = asyncio.get_running_loop()
                with run_limits():
                    main = strands.begin(self.sentences(world))
                    await strands.drive_async(until=main)
                to_the_end = not world.ended
            else:
                for step in self.steps:
                    world.busy = True
                    try:
                        with run_limits():
                            world.changed = False
                            step(world.globals)
                            if world.settlers or world.keepers:
                                world.settle(step.line)
                    finally:
                        world.busy = False
                to_the_end = True
        except _EndProgram as end_sig:
            world.exit_status = end_sig.status
        except RecursionError:
            raise EnglishError("This program nests more deeply than I can follow.", stage="run",
                               teach="depth") from None
        finally:
            world.busy = False
            world.ended = not to_the_end
            strands = world.strands
            if strands is not None and (world.ended or not strands.keeps_going):
                strands.close()
            if to_the_end:
                failures = self.call_libraries(world, "live", "could not go on")
                if failures:
                    world.ended = True
            failures += self.call_libraries(world, "finish", "could not finish")
        if failures:
            raise EnglishError("A library " + "; ".join(failures), stage="run",
                               hint="This is a fault in the library, not in your program.", teach="library_run")
        if strands is not None and strands.strands and not world.ended:
            strands.carry_on()
        return world

    def strands(self, world, simulated):
        """Make ready to run strands (section 12)."""
        keeps_going = any(callable(getattr(module, "live", None)) for module, _ in self.compiler.libraries.values())
        world.strands = Strands(world, simulated, keeps_going)
        world.strands.shared = self.compiler.strands_started or keeps_going

    def sentences(self, world):
        """The program's own sentences, as the strand that carries them out."""
        steps = self.steps

        async def carry():
            for step in steps:
                world.changed = False
                waits = getattr(step, "waits", None)
                if waits is None:
                    step(world.globals)
                else:
                    await waits(world.globals)
                if world.settlers or world.keepers:
                    world.settle(step.line)
        return carry()

    def test(self):
        """Carry out the program with nothing said, nothing asked (as if input had
        ended at once), no model listening and no file written, and give back every "For example" it
        reached, in order, as runtime.Example: one that does not hold is noted, and
        the program goes on. A problem that stops the program is raised as usual."""
        world = self.run(out=lambda text: None, ask=lambda question: None, testing=True, simulated=True)
        return world.testing

    def call_libraries(self, world, hook, failed):
        """Call each library's `hook(world)`, if it has one. Returns what went wrong."""
        failures = []
        for name, (module, _) in self.compiler.libraries.items():
            fn = getattr(module, hook, None)
            if not callable(fn):
                continue
            try:
                fn(world)
            except Exception as error:  # noqa: BLE001 - reported (or set aside) above
                failures.append(f"{failed}: the {name} library: {type(error).__name__}: {error}")
        return failures


def compile_source(source, folder=None, name=None, read=None):
    """Compile a whole program. Raises EnglishError; runs nothing.

    `folder` is where the chapters it uses are looked for (by default the
    current directory), and `name` is what messages call its file. `read`, if
    given, takes the path of a chapter and gives its text, or None to read it
    from the disk: for a chapter that is open, unsaved, in an editor."""
    with no_digit_limit():  # a long number written in the program is read in full
        compiler = Compiler(folder, name, read)
        lines = read_source(source, unit=compiler.main)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    compiler.check_promises(steps)
    return Program(steps, compiler.notes, compiler)


def prove_source(source, folder=None, name=None, read=None):
    with no_digit_limit():
        compiler = Compiler(folder, name, read)
        lines = read_source(source, unit=compiler.main)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    results = compiler.check_promises(steps, linting=True, check_rules=True)
    return results, compiler.proved_rules, compiler


def compile_file(path):
    """Compile the program in a file; its chapters are looked for beside it."""
    path = Path(path)
    source = path.read_text(encoding="utf-8")
    return compile_source(source, folder=path.parent, name=str(path))

