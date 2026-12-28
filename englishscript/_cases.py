"""Failed proofs as cases: typed inputs that can be run again, checked against new code and kept as an example."""

from __future__ import annotations

from collections import Counter
import copy
from fractions import Fraction
import hashlib
import json
import re

from . import _examples
from .lexer import EnglishError, read_source
from .runtime import fmt

VERSION = 1
FORMAT = "englishscript proof cases"
REPRODUCED, SYMBOLIC, PRIVATE, INCONCLUSIVE = "reproduced", "symbolic only", "private", "inconclusive"
STILL_FAILS, HOLDS, UNMATCHED, SKIPPED = "still fails", "holds", "unmatched", "skipped"
DEPTH = 6
MOST_SENTENCES = 100_000
PLAIN_REPLIES = ("0", "yes", "$0", "0%", "2000-01-01")
_STARTS = re.compile(r"(let|there (is|are)|use|imagine|judge|ask|write|remember|end|an?|the|to|whenever|keep)\b", re.I)
_QUOTED = re.compile(r'("(?:[^"]|"")*")')


class Unsupported(Exception):
    """A case that can't be set up as a program, with the reason."""


class Private(Exception):
    """A case that would show private data."""


class BadCases(ValueError):
    """A file of cases that can't be read."""


class _Limit:
    def __init__(self):
        self.left, self.reached = MOST_SENTENCES, False

    def __call__(self, *_):
        self.left -= 1
        if self.left < 0:
            self.reached = True
            raise EnglishError("The case ran for too long.", stage="run", teach="example", problem="unfinished")


def _concrete(value, model):
    if not isinstance(value, tuple) or not value:
        return None, False
    if value[0] == "rat":
        try:
            return value[1].eval(model), True
        except KeyError:
            return None, False
    if value[0] == "lit":
        return value[1], True
    if value[0] == "sym" and value[1] in model:
        return model[value[1]], True
    return None, False


def _default(c, type_):
    from .compiler import base, is_list, is_opt
    if is_opt(type_):
        return None
    plain = c.base_prim(type_)
    if is_list(plain):
        return ()
    if plain in ("number", "percent", "money") or plain in c.currencies:
        return Fraction(0)
    if plain == "text":
        return ""
    if plain == "yes or no":
        return False
    if base(plain) in c.choice_sets and not any((c.choice_sets[plain].payloads or {}).values()):
        return c.choice_sets[plain].displays[0]
    raise Unsupported(f"{c.describe(type_)} can't be written into a case")


class _Reader:
    """Reads the inputs and the starting facts of a failed proof as plain typed data."""

    def __init__(self, c, witness, shown, secrets=False):
        self.c, self.shown, self.secrets = c, shown, secrets
        self.state, self.model = witness.state, witness.model
        self.env = witness.state.old_env or witness.state.env
        self.fields = witness.state.old_fields or witness.state.fields
        self.assumed, self.things = [], {}

    def value(self, symbolic, type_, label, depth=0):
        from .compiler import base, is_opt
        plain = base(type_)
        if plain in self.c.kinds:
            if symbolic == ("lit", None) or symbolic is None and is_opt(type_):
                return {"type": self.c.type_text(type_), "value": None}
            return self.thing(symbolic, plain, label, depth)
        found, known = _concrete(symbolic, self.model)
        if not known:
            found = _default(self.c, type_)
            self.assumed.append(label)
        return {"type": self.c.type_text(type_), "value": str(found) if isinstance(found, Fraction) else found}

    def thing(self, symbolic, kind, label, depth):
        if depth > DEPTH:
            raise Unsupported("its things lead to each other")
        tid = symbolic[1] if isinstance(symbolic, tuple) and symbolic[0] == "thing" else None
        if tid in self.things:
            return {"type": kind, "same_as": self.things[tid]}
        if tid is not None:
            self.things[tid] = label
            kind = self.state.thing_kinds.get(tid, kind)
        described = self.c.kinds[kind]
        if (described.private_fields or self.c.forgettable_fields(kind)) and not self.secrets:
            raise Private
        fields = {name: self.value(self.fields.get((tid, name)), type_, f"{label}'s {name}", depth + 1)
                  for name, type_ in described.fields.items()}
        return {"type": described.word, "fields": fields}

    def facts(self, roles):
        found = []
        for slot, symbolic in self.env.items():
            binding = self.c.globals.names.get(slot)
            if slot in roles or binding is None or binding.fixed or binding.type in self.c.kinds:
                continue
            if {f"the {binding.name}", binding.name} & set(self.shown):
                if binding.protected and not self.secrets:
                    raise Private
                found.append({"name": binding.name, **self.value(symbolic, binding.type, binding.name)})
        for (tid, name), symbolic in self.fields.items():
            label, kind = self.state.thing_labels.get(tid), self.state.thing_kinds.get(tid)
            if tid in self.things or f"{label}'s {name}" not in self.shown or kind not in self.c.kinds:
                continue
            if name in self.c.kinds[kind].private_fields and not self.secrets:
                raise Private
            type_ = self.c.kinds[kind].fields.get(name)
            if type_ is not None:
                found.append({"name": f"{label}'s {name}", **self.value(symbolic, type_, f"{label}'s {name}")})
        return found


def describe_owner(c, owner):
    if owner is None:
        return None
    verb = getattr(owner, "verb", None)
    gives = owner.return_type if verb else owner.type
    return {"kind": "verb" if verb else "value", "name": verb or owner.name,
            "roles": [{"name": p.name, "type": c.type_text(p.type), "link": p.prep} for p in owner.params],
            "gives": None if gives is None else c.type_text(gives)}


def _identity(owner, text):
    said = json.dumps([owner and [owner["kind"], owner["name"], owner["roles"]], text], sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()[:12]


def _shape(text):
    low = text.casefold()
    if re.match(r"(by the end|on success)\b", low):
        return "by the end"
    if low.startswith("in every case"):
        return "in every case"
    if re.match(r"this (verb|value) never fails", low):
        return "never fails"
    return "other"


def _span(line, col=None, width=None):
    from ._languages import remap_line_from_source_map
    shown = remap_line_from_source_map(line)
    unit = getattr(line, "unit", None)
    text = shown.text.strip()
    return {"file": unit.file if unit is not None and unit.kind == "chapter" else None, "line": shown.number,
            "column": (line.indent if col is None else col) + 1, "width": len(text) if width is None else width}


def _is_private(c, shown):
    private = {field for kind in c.kinds.values() for field in kind.private_fields}
    names = {binding.name for binding in c.globals.names.values() if binding.protected}
    return any(label.rpartition("'s ")[2] in private and "'s " in label or label.removeprefix("the ") in names
               for label in shown)


def pin(source, compiler=None):
    from . import _shown
    private = _shown.names_private(source) if compiler is None else _shown.holds_private(compiler)
    return _shown.digest(source.encode("utf-8"), private)


def collect(source, results, c, *, folder=None, name=None):
    """The file of cases for a proof's failures and undecided promises, in the order they were checked."""
    from .compiler import compile_source
    from .runtime import no_digit_limit
    cases, seen, program = [], Counter(), None
    for result in results:
        if result.status not in ("fails", "unknown") or result.line is None:
            continue
        witness = result.witness
        owner = describe_owner(c, witness.owner if witness else None)
        text = result.line.text.strip()
        key = _identity(owner, text)
        seen[key] += 1
        case = {"id": key if seen[key] == 1 else f"{key}-{seen[key]}", "owner": owner,
                "obligation": {"text": text, "shape": _shape(text), **_span(result.line, result.col, result.width)},
                "message": result.message, "inputs": {}, "facts": [], "assumed": [], "transcript": [],
                "shown": dict(result.counterexample or {}), "observed": None, "reason": None}
        cases.append(case)
        if result.paired is not None:
            case["obligation"]["shape"] = "paired"
            case.update(varied=result.paired["varied"], compared=result.paired["observed"], other={})
        if result.status == "unknown":
            case.update(status=INCONCLUSIVE, reason=result.message, shown={})
            continue
        if result.paired is not None:
            if witness.private:
                case.update(status=PRIVATE, reason="It would show private data.", shown={})
                continue
            what, first, second = witness.observed
            case.update(status=REPRODUCED, inputs=witness.inputs, observed=f"{what}: {first} and {second}",
                        other={name: item for name, item in witness.other.items() if item != witness.inputs[name]})
            continue
        try:
            if _is_private(c, case["shown"]):
                raise Private
            case["transcript"] = _transcript(result)
            if any(map(_from_person, case["transcript"])) and _keeps_private(c):
                raise Private("A reply is not kept, because the program holds private data.")
            if witness is not None and witness.owner is not None:
                reader = _Reader(c, witness, case["shown"])
                roles = {p.name for p in witness.owner.params}
                case["inputs"] = {p.name: reader.value(reader.env.get(p.name), p.type, p.name)
                                  for p in witness.owner.params}
                case["facts"] = reader.facts(roles)
                case["assumed"] = reader.assumed
                if result.shown_case is not None:
                    case["inputs"], case["facts"], case["assumed"] = *result.shown_case, []
        except Private as error:
            case.update(status=PRIVATE, reason=str(error) or "It would show private data.", message="", shown={}, inputs={},
                        facts=[], assumed=[], transcript=[])
            continue
        except Unsupported as error:
            case.update(status=SYMBOLIC, reason=f"It has no setup that can be run: {error}.", inputs={}, facts=[],
                        assumed=[])
            continue
        if program is None:
            with no_digit_limit():
                program = compile_source(source, folder=folder, name=name, prove=False)
        verdict, observed = replay(program, case)
        if verdict == STILL_FAILS:
            case.update(status=REPRODUCED, observed=observed)
        else:
            case.update(status=SYMBOLIC, reason=f"The case was not seen to fail when it was run: {observed}"
                        if verdict == HOLDS else f"It has no setup that can be run: {observed}")
    return {"format": FORMAT, "version": VERSION, "file": name, "source_sha256": pin(source, c), "cases": cases}


def _transcript(result):
    recorded = getattr(result, "replay_transcript", None)
    if recorded:
        return [*recorded, *(dict(entry) for entry in result.transcript or () if _from_person(entry))]
    return [dict(entry) for entry in result.transcript or ()]


def _from_person(entry):
    """A reply typed by a person. The recorded reply of a model has the same kind, but it has an answer."""
    return entry["kind"] == "ask" and "answer" not in entry


def _keeps_private(c):
    return (any(binding.protected for binding in c.globals.names.values())
            or any(kind.private_fields or c.forgettable_fields(name) for name, kind in c.kinds.items()))


class _Replies:
    """Gives recorded replies back: to the same question, or in order where the case doesn't say what was asked."""

    def __init__(self, transcript, kind):
        self.kind = kind
        self.left = [entry for entry in transcript if entry["kind"] == kind and "answer" not in entry]

    def __call__(self, question):
        for at, entry in enumerate(self.left):
            if entry.get("question", question) == question:
                entry["question"] = question
                value = str(self.left.pop(at)["value"])
                return value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value
        who = "a person" if self.kind == "ask" else "the model"
        raise EnglishError(f"The program asks {who} something this case has no reply for.", stage="run", teach="example",
                           problem="unrecorded")


def _number(value):
    whole = Fraction(value)
    denominator = whole.denominator
    for factor in (2, 5):
        while denominator % factor == 0:
            denominator //= factor
    if denominator != 1:
        return None
    digits = 0
    while (whole * 10 ** digits).denominator != 1:
        digits += 1
    return f"{whole:.{digits}f}"


class _Writer:
    """Writes a case as the sentences of an Example."""

    def __init__(self, c, case):
        self.c, self.case, self.lines = c, case, []
        self.roles = [role["name"] for role in case["owner"]["roles"]] if case["owner"] else []

    def literal(self, item, label):
        from .compiler import base
        if "same_as" in item:
            return f"the given {item['same_as']}"
        type_ = _type(self.c, item["type"])
        if "fields" in item:
            return self.thing(item, base(type_), label)
        value = item["value"]
        if value is None:
            return "nothing"
        plain = self.c.base_prim(base(type_))
        if plain == "text":
            if "\n" in value:
                raise Unsupported("its text has several lines")
            return '"' + value.replace('"', '""').replace("{", "{{").replace("}", "}}") + '"'
        if plain == "yes or no":
            return "yes" if value else "no"
        if plain in self.c.choice_sets:
            return str(value)
        if isinstance(value, (list, tuple)) and not value:
            raise Unsupported("it needs an empty list")
        amount = Fraction(value)
        exact = _number(amount)
        if plain == "number":
            return exact if exact is not None else f"({amount.numerator} / {amount.denominator})"
        if plain == "percent":
            exact = _number(amount * 100)
            return f"{exact}%" if exact is not None else f"(100% * {amount.numerator} / {amount.denominator})"
        if plain == "money" or plain in self.c.currencies:
            if (amount * 100).denominator == 1:
                return fmt(amount, plain).replace("−", "-")
            return f"({fmt(Fraction(1), plain)} * {amount.numerator} / {amount.denominator})"
        raise Unsupported(f"{self.c.describe(type_)} can't be written into a case")

    def thing(self, item, kind, label):
        from .compiler import article
        described = self.c.kinds[kind]
        parts = []
        for name, inner in item["fields"].items():
            if name not in described.fields:
                raise Unsupported(f"{article(described.word)} has no {name} any more")
            if inner.get("value", 0) is None:
                continue
            said = self.literal(inner, f"{label}'s {name}")
            if "fields" in inner and not self.c.kinds[_type(self.c, inner["type"])].is_record:
                made = "given " + f"{label} {name}".replace("'s ", " ")
                self.lines.append(f"Let {made} be {said}.")
                said = f"the {made}"
            parts.append(f"whose {name} is {said}")
        head = article(described.word) if described.is_record else f"a new {described.word}"
        return " ".join([head, " and ".join(parts)]) if parts else head

    def reworded(self, text):
        parts = _QUOTED.split(text)
        names = sorted(self.roles, key=len, reverse=True)
        for index in range(0, len(parts), 2):
            for name in names:
                parts[index] = re.sub(rf"(?<!'s )(?<![\w'])(?:the )?{re.escape(name)}(?!\w)", f"the given \0{name}",
                                      parts[index], flags=re.I)
            parts[index] = re.sub(r"\b(?:the )?answer\b", "the given result", parts[index].replace("\0", ""), flags=re.I)
        return "".join(parts)

    def with_earlier(self, condition):
        from .compiler import base
        targets = [f"the given {name}'s {field}" for name, item in self.case["inputs"].items()
                   for field in getattr(self.c.kinds.get(base(_type(self.c, item["type"]))), "fields", ())]
        targets += [name for fact in self.case["facts"] for name in (f"the {fact['name']}", fact["name"])]
        targets += [f"the {b.name}" for b in self.c.globals.names.values()] + [b.name for b in self.c.globals.names.values()]
        targets += [f"{b.name}'s {field}" for b in self.c.globals.names.values()
                    for field in getattr(self.c.kinds.get(b.type), "fields", ())]
        for target in sorted(set(targets), key=len, reverse=True):
            condition = re.sub(rf"(?<!\w)({re.escape(target)}) stayed the same\b", r"\1 is \1 as it was", condition,
                               flags=re.I)
        for target in sorted(set(targets), key=len, reverse=True):
            kept = "earlier " + re.sub(r"^the (given )?", "", target).replace("'s ", " ")
            changed = re.sub(rf"(?<!\w){re.escape(target)} as (?:it was|before)\b", f"the {kept}", condition, flags=re.I)
            if changed != condition:
                self.lines.append(f"Let {kept} be {target}.")
                condition = changed
        if re.search(r"\bas (it was|before)\b", condition):
            raise Unsupported("its promise compares with an earlier value that can't be written into a case")
        return condition

    def write(self):
        case, owner = self.case, self.case["owner"]
        for name in self.roles:
            self.lines.append(f"Let given {name} be {self.literal(case['inputs'][name], name)}.")
        for fact in case["facts"]:
            self.lines.append(f"Set {fact['name']} to {self.literal(fact, fact['name'])}.")
        shape, text = case["obligation"]["shape"], case["obligation"]["text"].rstrip(".")
        condition = None
        if shape == "by the end":
            condition = self.with_earlier(self.reworded(re.sub(r"^(by the end|on success),?\s*", "", text, flags=re.I)))
        elif shape == "other":
            raise Unsupported("this sort of promise can't be checked by one example yet")
        self.lines.extend(_scripts(case["transcript"]))
        called = " ".join(f"{role['link'] + ' ' if role['link'] else ''}the given {role['name']}" for role in owner["roles"])
        if owner["kind"] == "value":
            self.lines.append(f"Let given result be the {owner['name']} {called}".rstrip() + ".")
        else:
            verb = owner["name"]
            keep = " and let given result be the result" if owner["gives"] else ""
            self.lines.append(f"{verb[:1].upper()}{verb[1:]} {called}".rstrip() + keep + ".")
        if condition is not None:
            self.lines.append(f"For example, {condition}.")
        return self.lines


def _type(c, text):
    from .compiler import Sentence
    line = read_source(f"Say ({text}).", unit=c.main)[0]
    s = Sentence(line)
    s.next()
    s.next()
    try:
        return c.bracket_type(s)
    except EnglishError:
        raise Unsupported(f'"{text}" is no longer a type here') from None


def _scripts(transcript):
    found = {}
    for entry in transcript:
        channel = "person" if _from_person(entry) else "judge" if entry["kind"] == "judge" else "model"
        if channel != "judge":
            value = str(entry.get("answer", entry.get("value")))
            value = value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value
            if "\n" in value:
                raise Unsupported("its reply has several lines")
            said = '"' + value.replace('"', '""').replace("{", "{{").replace("}", "}}") + '"'
        elif isinstance(entry.get("answer"), dict):
            said = " and ".join(f"{_number(Fraction(str(chance)) * 100)}% {choice}"
                                for choice, chance in entry["answer"].items())
        elif "answer" in entry:
            said = f"{_number(Fraction(str(entry['answer'])) * 100)}%"
        elif not entry.get("choices"):
            said = f"{_number(Fraction(str(entry['value'])) * 100)}%"
        else:
            likely = Fraction(str(entry.get("likelihood") if entry.get("likelihood") is not None else 1)) * 100
            said = " and ".join(f"{_number(likely) if choice == entry['value'] else 0}% {choice}"
                                for choice in entry["choices"])
        found.setdefault(channel, []).append(f"  {said}.")
    return [line for channel, replies in found.items() for line in (_examples.CHANNELS[channel], *replies)]


def example_text(c, case, program=None):
    """The case as an Example to review and keep. Raises Unsupported if it can't be one."""
    owner = case["owner"]
    if owner is None:
        if program is None:
            raise Unsupported("it is about the program's own sentences, not a verb or a value")
        return _own_example(program, case)
    text = _titled(f"{owner['name']}: {case['obligation']['text']}", _Writer(c, case).write())
    if program is not None and any(map(_from_person, case["transcript"])):
        _tried(program, case, text)
    return text


def _tried(program, case, text, watching=None):
    """The run of an example that isn't in the program. Raises Unsupported if it can't begin there."""
    c = program.compiler
    head = read_source(text, unit=c.main, inherited_version=c.language_version())[0]
    kept, block = list(c.examples), _examples.Block(case["id"], c.main, head)
    try:
        _examples.compile_body(c, block, head.children)
        run = _examples.carry_out(program, block, (), 0, watching)
    except EnglishError as error:
        raise Unsupported(f"the sentences before it can't stand in an example: {error.message}") from None
    finally:
        c.examples[:] = kept
    if not run.started and run.problem is None:
        raise Unsupported("the program's own sentences ask a person before an example begins, and an example's "
                          "replies go only to what is under it")
    return run


def _titled(said, lines):
    title = said.rstrip(".").replace('"', "'").replace("{", "(").replace("}", ")")
    return "\n".join([f'Example "{title}":', *(f"  {line}" for line in lines)]) + "\n"


def _leading(program, case):
    """The program's own sentences just before the promise that an example can repeat, in order."""
    c, wanted = program.compiler, case["obligation"]
    if wanted.get("file") is not None:
        raise Unsupported("it is about a chapter's own sentences")
    lines = c.analogy_unit_lines.get(c.main, ())
    at = next((at for at, line in enumerate(lines) if line.number == wanted["line"] and line.text.strip() == wanted["text"]), None)
    if at is None:
        raise Unsupported("it is about a promise inside another of the program's own sentences")
    done, found = {id(getattr(step, "line", None)) for step in program.steps}, []
    for line in reversed(lines[:at]):
        text = line.text.strip()
        if text.casefold().startswith(("in every case", "for example", "say ")) and not line.children:
            continue
        if line.children or id(line) not in done or _STARTS.match(text):
            break
        found.insert(0, line)
    if not any(re.match(rf"{re.escape(verb)}\b", line.text.strip(), re.I) for line in found for verb in c.procs):
        raise Unsupported("no verb is called just before it, so an example would only repeat the program's own sentences")
    return found


def _written_state(c, world):
    """Every value a sentence could set, by the words that name it."""
    found = {}
    for slot, binding in c.globals.names.items():
        if slot in world.globals.vars and not binding.fixed:
            found[f"the {binding.name}"] = binding.type, world.globals.vars[slot], binding.protected
    for kind, things in world.things.items():
        for thing in things:
            found["thing", thing.serial] = None, frozenset(thing.marks), False
            for name, value in thing.fields.items():
                label = f"{thing.name}'s {name}" if thing.name else ("thing", thing.serial, name)
                found[label] = c.kinds[kind].fields.get(name), value, name in c.kinds[kind].private_fields
    return found


def _own_example(program, case):
    """A promise about the program's own sentences, as lines that put the state back and call the same verbs again."""
    c, leading = program.compiler, _leading(program, case)
    condition = re.sub(r"^in every case,?\s*", "", case["obligation"]["text"].rstrip("."), flags=re.I)
    if re.search(r"\bas (it was|before)\b", condition):
        raise Unsupported("its promise compares with an earlier value")
    states, limit = [], _Limit()

    def note(env):
        states.append(_written_state(c, env.world))

    def watch(env):
        env.world.trace = limit
    note.line = watch.line = None
    at = next(at for at, step in enumerate(program.steps) if getattr(step, "line", None) is leading[0])
    try:
        type(program)([watch, *program.steps[:at], note, *program.steps[at:], note], program.notes, c).test(0)
    except EnglishError as error:
        raise Unsupported(f"the program doesn't get to its end when it is tested: {error.message}") from None
    if len(states) != 2:
        if any(map(_from_person, case["transcript"])):
            raise Unsupported("the program's own sentences ask a person, and an example's replies go only to what is "
                              "under it")
        raise Unsupported("the program ends early when it is tested")
    before, after = states
    lines, writer = [], _Writer(c, case)
    for label in [*before, *(label for label in after if label not in before)]:
        if label in before and label in after and before[label] == after[label]:
            continue
        if not isinstance(label, str) or label not in before or label not in after or before[label][0] is None:
            raise Unsupported("the program makes, removes or marks something there, which an example can't put back")
        type_, value, private = before[label]
        if private:
            raise Unsupported("it would show private data")
        if value is not None and not isinstance(value, (str, bool, Fraction, int)):
            raise Unsupported(f"the state of {label} there can't be written in a sentence")
        kept = str(value) if isinstance(value, (Fraction, int)) and not isinstance(value, bool) else value
        lines.append(f"Set {label} to {writer.literal({'type': c.type_text(type_), 'value': kept}, label)}.")
    lines += [*_scripts(case["transcript"]), *(line.text.strip() for line in leading), f"For example, {condition}."]
    text = _titled(case["obligation"]["text"], lines)
    limit = _Limit()

    def watching(world):
        world.trace = limit
    run = _tried(program, case, text, watching)
    if run.problem is not None or not run.started or not run.outcomes or run.outcomes[-1].held:
        raise Unsupported("the same sentences don't break it when they are repeated in an example")
    return text


def _whole_run(program, case):
    """Runs the program's own sentences with the recorded answers, watching one promise."""
    wanted, broken = case["obligation"]["text"], []
    left = [entry for entry in case["transcript"] if "answer" in entry]
    if any(entry["kind"] == "judge" and "answer" not in entry for entry in case["transcript"]):
        raise Unsupported("it needs answers that were not recorded")
    person, model = _Replies(case["transcript"], "ask"), _Replies(case["transcript"], "model")

    def answer(question, state):
        for at, entry in enumerate(left):
            if entry["question"] == question and entry["state"] == state:
                return left.pop(at)["answer"]
        raise EnglishError("The program asks something this case has no answer for.", stage="run", teach="example",
                           problem="unrecorded")

    limit = _Limit()

    def watch(env):
        env.world.trace = limit
        env.world.proving_check = lambda line, ok: broken.append(line) if not ok and line.text.strip() == wanted else None
    watch.line = None
    ready = type(program)([watch, *program.steps], program.notes, program.compiler)
    problem = None
    try:
        ready.run(out=lambda text: None, err=lambda text: None, ask=person, testing=True, simulated=True, seed=0,
                  model=lambda question, state, shape, complaint: model(question) if model.left else answer(question, state),
                  judge=lambda question, state, choices, meanings: answer(question, state))
    except EnglishError as error:
        problem = error
    if broken:
        return STILL_FAILS, "The promise did not hold when the program reached it."
    if limit.reached:
        return INCONCLUSIVE, f"It did not finish within {MOST_SENTENCES:,} sentences."
    if problem is not None:
        return SKIPPED, problem.message
    return HOLDS, "The promise held."


def replay(program, case, limit=None, reached=None):
    """(verdict, what was seen) of one case, run in a fresh world with nothing asked, sent or written.
    `reached` gets an entry when the case was set up, its verb or value called, and the run came to an end."""
    from ._memory import replay_safety_reason
    reason = replay_safety_reason(program)
    if reason is not None:
        return SKIPPED, reason
    c = program.compiler
    if case["obligation"]["shape"] == "paired":
        from ._paired import replay_case
        return replay_case(program, case)
    try:
        if case["owner"] is None:
            if case["obligation"]["shape"] != "in every case":
                raise Unsupported("this sort of promise can't be checked by one run yet")
            return _whole_run(program, case)
        text = example_text(c, {**case, "transcript": [one for one in case["transcript"] if not _from_person(one)]})
    except Unsupported as error:
        return SKIPPED, f"{error}"
    lines = read_source(text, unit=c.main, inherited_version=c.language_version())
    kept = list(c.examples)
    block = _examples.Block(case["id"], c.main, lines[0])
    broken, called = [], []
    shape = case["obligation"]["shape"]
    limit = limit or _Limit()
    chosen = [(one.displays or one.choices)[0] for one in c.choice_sets.values() if not any(one.payloads.values())]
    person, plain = _Replies(case["transcript"], "ask"), iter((*PLAIN_REPLIES, *chosen) * 5)

    def watching(world):
        world.trace = limit
        world.ask = lambda question: person(question) if called else next(plain, None)
        world.proving_check = lambda line, ok: broken.append(line) if called and not ok and line.text.strip() == \
            case["obligation"]["text"] else None

    def call(env):
        called.append(True)
        if shape == "by the end":
            env.world.keepers.clear()
            env.world.settlers.clear()
    call.line = lines[0]
    guarded, unmet = [], []

    def guard(owner):
        entered = []

        def check(env):
            if not entered:
                entered.append(True)
                unmet.extend(said for allowed, said in owner.pre_fns if not allowed(env))
                if unmet:
                    raise EnglishError("This case is not allowed.", stage="run", teach="example", problem="unfinished")
        check.line = lines[0]
        return check
    try:
        _examples.compile_body(c, block, lines[0].children)
        block.steps = list(block.steps)
        block.steps.insert(len(block.steps) - (2 if shape == "by the end" else 1), call)
        for owner in _owner_now(c, case["owner"]):
            if getattr(owner, "pre_fns", ()) and owner.body is not None:
                guarded.append((owner, owner.body))
                owner.body = [guard(owner), *owner.body]
        run = _examples.carry_out(program, block, (), 0, watching)
    except EnglishError as error:
        return SKIPPED, f"the case can't be written for this program: {error.message}"
    finally:
        c.examples[:] = kept
        for owner, body in guarded:
            owner.body = body
    if reached is not None and called and not unmet and not limit.reached:
        reached.append(True)
    if unmet:
        return SKIPPED, f'it is not allowed by "{unmet[0]}"'
    if limit.reached:
        return INCONCLUSIVE, f"It did not finish within {MOST_SENTENCES:,} sentences."
    if run.problem is not None and not called:
        return SKIPPED, f"it can't be set up: {run.problem.message}"
    if run.problem is not None and run.problem.problem == "unrecorded":
        return SKIPPED, run.problem.message
    if shape == "never fails":
        if run.problem is not None:
            return STILL_FAILS, run.problem.message
        return (HOLDS, "It finished.") if run.started else (SKIPPED, "the program ended first")
    if shape == "in every case" and broken:
        return STILL_FAILS, "The promise did not hold."
    if run.problem is not None:
        return SKIPPED, f"it stopped: {run.problem.message}"
    if not run.started:
        return SKIPPED, "the program ended first"
    wrong = next((one for one in run.outcomes[-1:] if not one.held), None)
    if wrong is not None and shape == "by the end":
        return STILL_FAILS, wrong.fact or "The promise did not hold."
    return HOLDS, "The promise held."


def _owner_now(c, owner):
    if owner["kind"] == "value":
        found = c.workouts.get(owner["name"])
        return [found] if found is not None else []
    found = c.procs.get(owner["name"])
    return list(found.shapes) if found is not None else []


def _promises(owner):
    lines = [line for _, line in (*getattr(owner, "post_clauses", ()), *getattr(owner, "pre_clauses", ()))]
    lines += [getattr(owner, name, None) for name in ("post_line", "never_fails_line", "fail_line")]
    lines += getattr(owner, "paired_lines", ())
    return {line.text.strip() for line in lines if line is not None}


def _texts(lines):
    for line in lines:
        yield line.text.strip()
        yield from _texts(line.children)


def recheck(source, data, *, folder=None, name=None):
    """What each case does with this source: whether the same promise, on the same roles, now holds."""
    from .compiler import compile_source
    check(data)
    program = compile_source(source, folder=folder, name=name, prove=False)
    c = program.compiler
    found = []
    for case in data["cases"]:
        verdict = {"id": case["id"], "obligation": case["obligation"]["text"], "status": None, "detail": None,
                   "source_changed": data["source_sha256"] != pin(source, c)}
        found.append(verdict)
        if case["status"] in (INCONCLUSIVE, PRIVATE, SYMBOLIC):
            verdict.update(status=SKIPPED, detail=case["reason"] or f"The case is {case['status']}.")
            continue
        problem = _mismatch(c, case)
        if problem:
            verdict.update(status=UNMATCHED, detail=problem)
            continue
        verdict["status"], verdict["detail"] = replay(program, copy.deepcopy(case))
    return {"format": FORMAT + " rechecked", "version": VERSION, "file": name, "source_sha256": pin(source, c),
            "results": found}


def _mismatch(c, case):
    wanted, text = case["owner"], case["obligation"]["text"]
    if wanted is None:
        lines = read_source(c.main.source, unit=c.main, inherited_version=c.language_version())
        return None if text in set(_texts(lines)) else "The promise is no longer in the program."
    named = _owner_now(c, wanted)
    if not named:
        return f'There is no {wanted["kind"]} called "{wanted["name"]}" any more.'
    same = [one for one in named if describe_owner(c, one) == wanted]
    if not same:
        return f'"{wanted["name"]}" takes or gives something else now.'
    if case["obligation"]["shape"] != "in every case" and text not in _promises(same[0]):
        return f'"{wanted["name"]}" no longer makes this promise.'
    if case["obligation"]["shape"] == "in every case" and text not in set(_texts(same[0].line.children)):
        return f'"{wanted["name"]}" no longer makes this promise.'
    return None


def check(data):
    """Refuse anything that isn't a file of cases this version can read."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise BadCases("This is not a file of proof cases.")
    if data.get("version") != VERSION or isinstance(data.get("version"), bool):
        raise BadCases(f"This file of cases is version {data.get('version')!r}, and only version {VERSION} can be read.")
    if not isinstance(data.get("source_sha256"), str) or not isinstance(data.get("cases"), list):
        raise BadCases("The file of cases is damaged.")
    for case in data["cases"]:
        good = (isinstance(case, dict) and isinstance(case.get("id"), str)
                and case.get("status") in (REPRODUCED, SYMBOLIC, PRIVATE, INCONCLUSIVE)
                and isinstance(case.get("obligation"), dict) and isinstance(case["obligation"].get("text"), str)
                and case["obligation"].get("shape") in ("by the end", "in every case", "never fails", "other",
                                                        "paired")
                and (case["obligation"]["shape"] != "paired" or isinstance(case.get("other"), dict))
                and all(isinstance(case.get(key), kind) for key, kind in
                        (("inputs", dict), ("facts", list), ("transcript", list)))
                and all(isinstance(item, dict) and _good_value(item) for item in case["inputs"].values())
                and all(isinstance(item, dict) and isinstance(item.get("name"), str) and _good_value(item)
                        for item in case["facts"])
                and all(isinstance(entry, dict) and entry.get("kind") in ("ask", "judge", "model")
                        for entry in case["transcript"])
                and "reason" in case and _good_owner(case.get("owner"), case["inputs"]))
        if not good:
            raise BadCases("One of the cases is damaged.")


def _good_owner(owner, inputs):
    if owner is None:
        return True
    return (isinstance(owner, dict) and owner.get("kind") in ("verb", "value") and isinstance(owner.get("name"), str)
            and "gives" in owner and isinstance(owner.get("roles"), list)
            and all(isinstance(role, dict) and {"name", "type", "link"} <= role.keys() for role in owner["roles"])
            and (not inputs or {role["name"] for role in owner["roles"]} == set(inputs)))


def _good_value(item, depth=0):
    if not isinstance(item.get("type"), str) or depth > DEPTH + 1:
        return False
    if "fields" in item:
        return isinstance(item["fields"], dict) and all(
            isinstance(inner, dict) and _good_value(inner, depth + 1) for inner in item["fields"].values())
    if "same_as" in item:
        return isinstance(item["same_as"], str)
    if item["type"] in ("number", "percent", "money") and item.get("value") is not None:
        try:
            Fraction(item["value"])
        except (TypeError, ValueError, ZeroDivisionError):
            return False
    return "value" in item


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as error:
        raise BadCases(f"I couldn't open {path}: {error.strerror}.") from None
    except (ValueError, RecursionError):
        raise BadCases(f"{path} isn't JSON.") from None
    check(data)
    return data


def write_file(path, source, results, c, *, folder=None, name=None):
    data = collect(source, results, c, folder=folder, name=name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    counts = Counter(case["status"] for case in data["cases"])
    detail = ", ".join(f"{counts[status]} {status}" for status in (REPRODUCED, SYMBOLIC, PRIVATE, INCONCLUSIVE)
                       if counts[status])
    return (f"(Wrote {len(data['cases'])} {'case' if len(data['cases']) == 1 else 'cases'} to {path}"
            + (f": {detail}.)" if detail else ".)"))


def report(source, path, *, folder=None, name=None, as_json=False, as_examples=False):
    """--recheck-cases: 0 when every case holds, 1 when one still fails or the file is bad, 3 when one can't be judged."""
    import sys
    from .compiler import compile_source
    try:
        data = read(path)
    except BadCases as error:
        print(error, file=sys.stderr)
        return 1
    if as_examples:
        program = compile_source(source, folder=folder, name=name, prove=False)
        c = program.compiler
        shown = 0
        for case in data["cases"]:
            if case["status"] != REPRODUCED or _mismatch(c, case):
                continue
            try:
                print(example_text(c, case, program))
                shown += 1
            except Unsupported as error:
                print(f"Case {case['id']} can't be written as an example: {error}.", file=sys.stderr)
        if not shown:
            print("There is no reproduced case to write as an example.", file=sys.stderr)
        return 0 if shown else 3
    found = recheck(source, data, folder=folder, name=name)
    statuses = [one["status"] for one in found["results"]]
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
    else:
        for one in found["results"]:
            print(f"{one['id']}: {one['status']}: {one['obligation']}\n    {one['detail']}")
        counts = Counter(statuses)
        print("\n" + (", ".join(f"{count} {status}" for status, count in counts.items()) or "No cases") + ".")
    return 1 if STILL_FAILS in statuses else 0 if all(status == HOLDS for status in statuses) else 3
