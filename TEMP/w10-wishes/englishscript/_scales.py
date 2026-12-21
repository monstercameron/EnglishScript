from __future__ import annotations

import json
import math
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from collections.abc import Mapping

from .lexer import EnglishError


def _exact_number(value):
    if isinstance(value, bool):
        raise ValueError
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float) and math.isfinite(value):
        return Fraction(repr(value))
    raise ValueError


@dataclass(frozen=True)
class ScaleAnchor:
    value: Fraction
    description: str


@dataclass(frozen=True)
class AnchoredScale:
    name: str
    low: Fraction
    high: Fraction
    anchors: tuple[ScaleAnchor, ...]
    unit: object = None
    line: object = None

    @classmethod
    def define(cls, name, low, high, anchors, unit=None, line=None):
        try:
            low = _exact_number(low)
            high = _exact_number(high)
        except (TypeError, ValueError, OverflowError):
            raise _scale_error("A scale begins and ends with exact numbers.") from None
        if not isinstance(name, str) or not name.strip():
            raise _scale_error("A scale needs a name.")
        try:
            found = tuple(ScaleAnchor(_exact_number(value), description) for value, description in anchors)
        except (TypeError, ValueError, OverflowError):
            raise _scale_error("Every anchor needs an exact number and a written meaning.") from None
        if not 2 <= len(found) <= 10:
            raise _scale_error("A scale needs between 2 and 10 anchor points.")
        if any(not isinstance(anchor.description, str) or not anchor.description.strip() for anchor in found):
            raise _scale_error("Every anchor needs a written meaning.")
        values = tuple(anchor.value for anchor in found)
        if low >= high or values[0] != low or values[-1] != high or any(a >= b for a, b in zip(values, values[1:])):
            raise _scale_error("Anchor points in a scale must increase strictly from the lowest value to the highest value.")
        if len({str(value) for value in values}) != len(values):
            raise _scale_error("A scale cannot repeat an anchor value.")
        return cls(name.strip(), low, high, found, unit, line)

    @property
    def displays(self):
        return tuple(_display(anchor.value) for anchor in self.anchors)

    @property
    def meanings(self):
        return MappingProxyType({_display(anchor.value): anchor.description for anchor in self.anchors})

    def choice_set(self):
        from .compiler import ChoiceSet
        displays = list(self.displays)
        choices = [display.lower() for display in displays]
        return ChoiceSet(self.name.lower(), self.name, choices, unit=self.unit, line=self.line, displays=displays,
                         meanings={choice: anchor.description for choice, anchor in zip(choices, self.anchors)})


def scale_definition_ahead(c, s):
    if not s.peek().is_word("a", "an"):
        return False
    for index in range(2, len(s.toks) - 5):
        if s.peek(index).is_word("is") and s.peek(index + 1).is_word("a", "an") \
                and s.peek(index + 2).is_word("scale") and s.peek(index + 3).is_word("from"):
            return True
    return False


def define_scale(c, s):
    s.next()
    name_toks, name = c.read_new_type_words(s, "the name of a scale")
    if s.peek().is_word("is") and s.peek(1).is_word("a", "an") and s.peek(2).is_word("scale"):
        s.next()
        s.next()
        s.next()
    else:
        s.fail('Write "A <name> is a scale from <low> to <high> where:".', teach="judge_form")
    s.expect_word("from", teach="judge_form")
    low = _read_bound(s)
    s.expect_word("to", teach="judge_form")
    high = _read_bound(s)
    s.expect_word("where", teach="judge_form")
    c.end(s)
    if s.line.terminator != ":":
        s.fail('A scale definition introduces its anchors with "where:".', teach="judge_form")
    c.needs_block(s, True)
    anchors = []
    for child in s.line.children:
        c.line = child
        row = _sentence(child)
        c.needs_block(row, False)
        value = _read_bound(row)
        row.expect_word("means", teach="judge_form")
        description = row.next()
        if description.kind != "STRING":
            row.fail('Write an anchor meaning in quotes, such as 50 means "needs attention today".',
                     description, teach="judge_form")
        c.end(row)
        anchors.append((value, description.value))
    try:
        scale = AnchoredScale.define(name, low, high, anchors, unit=c.unit, line=s.line)
    except EnglishError as error:
        error.line = s.line
        raise
    collision = c.name_clash(name)
    if collision is not None:
        c.refuse_clash(s, name_toks[0], name, collision[0], collision[1],
                       hint="Choose a scale name that has not already been used.")
    if name in c.scales:
        s.fail(f'The scale "{name}" is already defined.', name_toks[0], teach="taken")
    c.scales[name] = scale
    c.defines("scale", name, s.line, name_toks[0].col, name_toks[-1].end - name_toks[0].col)


def assess_ahead(c, s):
    if not s.peek().is_word("assess"):
        return False
    return any(s.toks[index].is_word("on") and s.toks[index + 1].is_word("the")
               for index in range(s.i, len(s.toks) - 2))


def assess(c, s):
    from .compiler import Sentence
    from .prover import SScaleAssess
    from ._recognize import _read_reply

    usage = ('Write: Assess <subject> on the <scale> and let <name> be the result, or add '
             '"using the plain text model only when no judge is connected" before "and let" to permit fallback.')
    if "assess" in c.procs:
        s.fail('This could be your verb "assess" or an assessment request. Rename the verb so the sentence reads one way.',
               s.toks[0], teach="ambiguous_name")
    s.next()
    c.no_change_here(s, "ask for an assessment")
    match = None
    for index in range(s.i, len(s.toks) - 2):
        if not s.toks[index].is_word("on") or not s.toks[index + 1].is_word("the"):
            continue
        for name, scale in sorted(c.scales.items(), key=lambda item: len(item[0].split()), reverse=True):
            if not c.can_see(scale.unit, name):
                continue
            words = name.split()
            if index + 2 + len(words) > len(s.toks):
                continue
            if all(s.toks[index + 2 + offset].is_word(word) for offset, word in enumerate(words)):
                after = index + 2 + len(words)
                fallback_words = ("using", "the", "plain", "text", "model", "only", "when", "no", "judge",
                                  "is", "connected")
                fallback_after = after + len(fallback_words)
                if (fallback_after + 1 < len(s.toks)
                        and all(s.toks[after + offset].is_word(word)
                                for offset, word in enumerate(fallback_words))
                        and s.toks[fallback_after].is_word("and")
                        and s.toks[fallback_after + 1].is_word("let")):
                    match = (index, fallback_after, scale, True)
                    break
                if after + 1 < len(s.toks) and s.toks[after].is_word("and") \
                        and s.toks[after + 1].is_word("let"):
                    match = (index, after, scale, False)
                    break
        if match is not None:
            break
    if match is None:
        s.fail('After "Assess <subject> on the" write a declared scale name, then "and let <name> be the result".',
               hint=usage, teach="judge_form")
    on_index, after_scale, scale, model_fallback = match
    bounded = Sentence(s.line, s.toks[s.i:on_index] + [s.toks[-1]])
    state_fn = c.state_value(bounded, usage, "judge_form", sink_name="a judge")
    if not bounded.at_end():
        bounded.fail("This part is not one value to assess.", teach="judge_form")
    state_sym = c.last_state_sym
    state_tokens = tuple(t.low if t.kind == "WORD" else t.text for t in s.toks[1:on_index])
    if model_fallback:
        model_input = Sentence(s.line, s.toks[s.i:on_index] + [s.toks[-1]])
        model_expr = c.expr(model_input)
        c.need(model_input, model_expr)
        c.end(model_input)
        c.check_disclosure_sink(s, model_expr, "a model")
    s.i = after_scale
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    name, toks, _ = _read_reply(c, s, usage, "number")
    s.expect_word("be", hint=usage, teach="judge_form")
    s.expect_word("the", hint=usage, teach="judge_form")
    s.expect_word("result", hint=usage, teach="judge_form")
    c.end(s)
    c.record_effect("judge", s.line)
    if model_fallback:
        c.record_effect("model", s.line)
    provenance = "a judge or permitted plain text model fallback" if model_fallback else "a judge"
    slot = c.bind_reply(s, name, toks, "number", "assessment by a judge or permitted model fallback", integrity="opinion",
                        integrity_from=provenance)
    c.asking = True
    question = f"Assess the subject on the {scale.name} scale."

    def step(env):
        from .compiler import assess_scale, no_model
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            if not model_fallback or (world.model is None and world.active_handler("model") is None):
                raise no_model()
            env.vars[slot] = assess_with_model(world, question, state_fn(env), scale)
        else:
            env.vars[slot] = assess_scale(world, question, state_fn(env), scale)

    step.line = s.line
    step.sym = SScaleAssess(slot, name, scale.low, scale.high, question,
                            " ".join(state_tokens), s.line)
    return step


def _read_bound(s):
    token = s.peek()
    if token.kind != "NUMBER":
        s.fail("A scale bound or anchor must be an exact number.", token, teach="judge_form")
    s.next()
    try:
        return _exact_number(token.value)
    except (TypeError, ValueError, OverflowError):
        s.fail("A scale bound or anchor must be an exact number.", token, teach="judge_form")


def _sentence(line):
    from .compiler import Sentence
    return Sentence(line)


def _display(value):
    if value.denominator == 1:
        return str(value.numerator)
    den = value.denominator
    twos = fives = 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den != 1:
        return f"{value.numerator}/{value.denominator}"
    places = max(twos, fives)
    whole = abs(value.numerator) * (10 ** places // value.denominator)
    digits = str(whole).rjust(places + 1, "0")
    number = digits[:-places] + "." + digits[-places:]
    number = number.rstrip("0").rstrip(".")
    return "-" + number if value < 0 else number


def _scale_error(message):
    return EnglishError(message, stage="compile", teach="judge_form")


def expected_value(scale, distribution):
    if not isinstance(scale, AnchoredScale):
        raise TypeError("scale must be an AnchoredScale")
    if not isinstance(distribution, Mapping):
        raise _bad_reply("a chance for every anchor")
    if set(distribution) != set(scale.displays):
        raise _bad_reply("a chance for every anchor and nothing else")
    probabilities = {}
    try:
        for display, raw in distribution.items():
            probability = _exact_number(raw)
            if probability < 0 or probability > 1:
                raise ValueError
            probabilities[display] = probability
    except (TypeError, ValueError, OverflowError):
        raise _bad_reply("a chance from 0 to 1 for every anchor") from None
    total = sum(probabilities.values(), Fraction())
    if total <= 0:
        raise _bad_reply("a chance greater than 0 for at least one anchor")
    return sum((anchor.value * probabilities[display] for anchor, display in zip(scale.anchors, scale.displays)),
               Fraction()) / total


def _bad_reply(need):
    return EnglishError(f"The judge reply is not usable: {need}.", stage="run", recoverable=True,
                        teach="bad_reply")


def assess_with_model(world, asked, about, scale):
    from .compiler import ask_model

    lower = math.ceil(scale.low)
    upper = math.floor(scale.high)
    if lower > upper:
        raise _bad_reply(f'one JSON integer in the exact scale range {_display(scale.low)} to {_display(scale.high)}')
    question = (f'{asked} Give one JSON integer score from {_display(scale.low)} through '
                f'{_display(scale.high)}, inclusive (an integer from {lower} to {upper}). Return only that integer.')
    shape = {"type": "text", "choices": None, "items": None, "optional": False}
    reply = ask_model(world, question, about, shape)
    try:
        value = json.loads(reply, parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token)))
    except (TypeError, ValueError, RecursionError):
        raise _bad_reply(f'one JSON integer from {_display(scale.low)} through {_display(scale.high)}') from None
    if type(value) is not int or not lower <= value <= upper or not scale.low <= value <= scale.high:
        raise _bad_reply(f'one JSON integer from {_display(scale.low)} through {_display(scale.high)}')
    return Fraction(value)
