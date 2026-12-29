"""Sentences with which an author answers a report's question on purpose. They change nothing."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

from .lexer import EnglishError


@dataclass(eq=False)
class Choice:
    shape: str
    line: object
    unit: object
    verb: object = None
    kind: object = None
    prop: object = None
    condition: str = ""
    owner: object = None
    place: str = ""

    @property
    def sentence(self):
        return self.line.text.strip()


def chosen(c):
    found = getattr(c, "choices", None)
    if found is None:
        found = c.choices = []
    return found


def ahead(c, line):
    words = [token.low for token in line.tokens if token.kind != "END"]
    if words[:2] == ["anyone", "may"]:
        return "anyone" not in c.names
    if words[:3] == ["anyone", "who", "reaches"]:
        return "anyone" not in c.names
    return words[:1] in (["a"], ["an"]) and any(
        words[at:at + 4] in (["may", "be", "less", "than"], ["may", "be", "more", "than"])
        for at in range(3, len(words)))


def declaration(c, line):
    from .compiler import Sentence

    c.line = line
    s = Sentence(line)
    c.needs_block(s, False)
    if c.scope is not c.globals:
        s.fail("Say this at the top level.", teach="top_level")
    if s.at_words("anyone", "who", "reaches"):
        place_may_be_reached(c, s, line)
        return
    if s.at_word("anyone"):
        s.next()
        s.next()
        verbs = c.verbs_ahead(s)
        if not verbs:
            s.fail(f'I don\'t know a verb starting with "{s.peek().text}".', s.peek(), teach="unknown_verb")
        name, count = verbs[0]
        for _ in range(count):
            s.next()
        c.end(s)
        chosen(c).append(Choice("anyone", line, c.unit, verb=c.procs[name]))
        return
    s.next()
    noun = c.match_noun(s, singular_only=True)
    if noun is None:
        s.fail("Name a kind of thing here.", s.peek(), teach="unknown_kind")
    for _ in range(noun[1]):
        s.next()
    kind = noun[2]
    if s.peek().kind != "POS":
        s.fail("Write \"An account's balance may be less than $0.\" or \"... may be more than $100.\", naming "
               "one property.", s.peek(),
               teach="sentence_form")
    s.next()
    words = []
    while not s.at_end() and not s.at_word("may"):
        words.append(s.next().low)
    prop = " ".join(words)
    type_ = property_type(c, kind, prop)
    if type_ is None:
        s.fail(f'{kind} has no property "{prop}".', s.toks[0], teach="unknown")
    s.next()
    s.next()
    shape = "below" if s.next().low == "less" else "above"
    s.next()
    bound = c.expr(s)
    c.need(s, bound)
    c.end(s)
    if not c.fits(bound.type, type_):
        s.fail_span(f"The {prop} is {c.describe(type_)}, not {c.describe(bound.type)}.", bound.span, teach="fit")
    chosen(c).append(Choice(shape, line, c.unit, kind=kind, prop=prop, condition=bound.text))


def place_may_be_reached(c, s, line):
    for _ in range(3):
        s.next()
    s.eat_word("the")
    words = []
    while not s.at_end() and s.peek().kind == "WORD" and not s.at_word("may"):
        words.append(s.next().text.casefold())
    if not words or not (s.eat_word("may") and s.eat_word("act") and s.eat_word("there")):
        s.fail('Write "Anyone who reaches the <place> may act there.", naming one place.', s.peek(),
               teach="sentence_form")
    c.end(s)
    chosen(c).append(Choice("reach", line, c.unit, place=" ".join(words)))


def capped(c, kind, prop, side):
    from ._inventory import _bounds, rules_of

    record = c.kinds[kind]
    type_ = property_type(c, kind, prop)
    refinement = c.refinements.get(type_)
    if refinement is not None and (refinement.finite_values is not None or refinement.bounds is not None
                                   and refinement.bounds[0 if side == "lower" else 2] is not None):
        return "The type of the property"
    said = ("never less than", "never negative", "at least") if side == "lower" else ("never more than", "at most")
    for rule in rules_of(SimpleNamespace(compiler=c), record.name, prop):
        found = set()
        _bounds(getattr(rule, "sym", None), prop, True, found)
        if side in found or any(words in rule.text.casefold() for words in said):
            return "The rule" if rule.line is None else f"The rule on line {rule.line.number}"
    return None


def made(c):
    found = [{"file": choice.unit.file, "line": choice.line.number, "sentence": choice.sentence}
             for choice in chosen(c)]
    state = getattr(c, "undecided", None)
    for question in state.questions if state is not None else ():
        if question.decided:
            line = question.pick or question.line
            found.append({"file": question.unit.file, "line": line.number, "sentence": line.text.strip()})
    return sorted(found, key=lambda item: (item["file"] or "", item["line"]))


def property_type(c, kind, prop):
    while kind in c.kinds:
        record = c.kinds[kind]
        if prop in record.fields:
            return record.fields[prop]
        kind = record.parent
    return None


def even_when(c, s, owner, line, preconditions, functions):
    from .prover import SUnknown

    c.needs_block(s, False)
    for _ in range(5):
        s.next()
    start = s.peek().col
    c.in_works_only_when = True
    try:
        cond = c.promise_condition(s)
        c.end(s)
    finally:
        c.in_works_only_when = False
    said = line.text[start:].rstrip().rstrip(".")
    chosen(c).append(Choice("even", line, c.unit, condition=said, owner=owner))
    if getattr(c, "probe_choice", None) == line.number:
        sym = cond.sym if cond.sym is not None else SUnknown("truth", "I can't follow this condition yet")
        preconditions.append((sym, line))
        functions.append((cond.fn, said))


def excluded(source, folder, name, read, line):
    from .compiler import Compiler, no_digit_limit

    try:
        with no_digit_limit():
            trial = Compiler(folder, name, read)
            trial.probe_choice = line.number
            steps = trial.program(trial.read_main(source))
        results = trial.check_promises(steps, linting=True)
    except EnglishError:
        return False
    return any(result.status == "fails" and "can never hold" in result.message for result in results or ())


def refuse(line, message, hint=None):
    raise EnglishError(message, line, line.indent, max(1, len(line.text.strip())), hint=hint, teach="chosen")


def finish(c):
    from ._contracts import authority_rules_for
    for choice in chosen(c):
        if choice.shape == "reach" and choice.place not in getattr(c, "location_places", ()):
            refuse(choice.line, f"Nothing in this program is at a place called the {choice.place}.",
                   'Name a place that "lives on" or "On ...:" names.')
        elif choice.shape == "anyone":
            verb = choice.verb.verb
            limit = next((rule for rule in authority_rules_for(c, verb)
                          if getattr(rule, "kind", getattr(rule, "rule_kind", "")) in ("only", "deny_all")), None)
            if limit is not None:
                at = getattr(limit, "line", None)
                where = f" on line {at.number}" if at is not None else ""
                refuse(choice.line, f"The rule{where} limits who may {verb}, so not just anyone may.",
                       "Keep one of the two sentences.")
        elif choice.shape in ("below", "above"):
            side, far = ("lower", "low") if choice.shape == "below" else ("upper", "high")
            where = capped(c, choice.kind, choice.prop, side)
            if where is not None:
                refuse(choice.line, f"{where} keeps the {choice.prop} from going that {far}.",
                       "Keep one of the two sentences.")


def check_excluded(c, source, folder, name, read):
    for choice in chosen(c):
        if choice.shape == "even" and choice.unit is c.main and getattr(choice.owner, "pre_clauses", ()):
            if excluded(source, folder, name, read, choice.line):
                who = "verb" if hasattr(choice.owner, "verb") else "value"
                refuse(choice.line, f"The {who} cannot work when {choice.condition}: its "
                                    '"works only when" leaves no such case.', "Keep one of the two sentences.")
