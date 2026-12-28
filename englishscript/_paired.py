"""Changing only one input may never change what is named: checked on two inputs that differ in nothing else."""

from __future__ import annotations

from collections import namedtuple
from fractions import Fraction
import hashlib
import random
import re
from types import SimpleNamespace

from . import _cases, _dependencies, _examples
from .lexer import EnglishError, read_source
from .prover import ProofResult, Verifier
from .runtime import Thing, fmt, using_currencies

PAIRS = 150
REFUSED_LIMIT = 40
STEPS = 20_000
BUDGET = 100_000
UNSEEN = "Time taken and memory used are not compared."
NAMES = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu")

Varied = namedtuple("Varied", "role prop phrase")
Seen = namedtuple("Seen", "sort phrase detail")
Rule = namedtuple("Rule", "owner workout varied observed line")


class Pair:
    """Two inputs that differ only in what was varied, and what was seen to differ."""

    def __init__(self, owner, inputs, other, observed, private, varied):
        self.owner, self.inputs, self.other = owner, inputs, other
        self.observed, self.private, self.varied = observed, private, varied


class _Stop(Exception):
    pass


def ahead(s):
    words = [t.low for t in s.toks]
    return words[:2] == ["changing", "only"] and any(
        words[i:i + 3] in (["may", "never", "change"], ["must", "never", "change"]) for i in range(2, len(words) - 2))


def parse(c, s, owner, is_workout):
    for _ in range(2):
        s.next()
    varied = []
    while not (s.at_end() or s.at_words("may", "never", "change") or s.at_words("must", "never", "change")):
        varied.append(s.next())
    if s.at_word("must"):
        s.fail('A rule about what may not happen says "may never", so write "may never change".', s.peek(),
               teach="promise_form", fix=s.replace(s.peek(), "may"))
    for _ in range(3):
        s.next()
    observed = _split(_rest(s), ("and", "or"))
    block = not observed and s.line.terminator == ":"
    c.needs_block(s, block)
    if block:
        from .compiler import Sentence
        for child in s.line.children:
            item = Sentence(child)
            observed.extend(_split(_rest(item), ("and", "or")))
            c.end(item)
    else:
        c.end(s)
    names = _split(varied)
    if not names or not observed:
        s.fail('Name what is changed and what stays the same, such as "Changing only the customer\'s nickname may '
               'never change the answer.".', s.toks[0], teach="promise_form")
    c.dependencies.paired.append(Rule(owner, is_workout, tuple(names), tuple(observed), s.line))
    owner.paired_lines = [*getattr(owner, "paired_lines", ()), s.line]
    c.has_promises = True


def _rest(s):
    found = []
    while not s.at_end():
        found.append(s.next())
    return found


def _split(tokens, joins=("and",)):
    parts, part = [], []
    for token in tokens:
        if token.is_punct(",") or token.low in joins:
            parts.append(part)
            part = []
        else:
            part.append(token)
    parts.append(part)
    return [_dependencies._phrase(each) for each in parts if each]


def _problem(message, line):
    return EnglishError(message, line, line.indent, max(1, len(line.text.strip())), teach="promise_form")


def _kind(c, type_):
    from .compiler import base
    return c.kinds.get(base(type_))


def resolve(c, rule):
    """(varied, observed) by the declarations they name, or raise why one can't be told."""
    owner, line = rule.owner, rule.line
    roles = {p.name.lower(): p for p in owner.params}
    if owner.body is None:
        raise _problem("A rule of this sort goes on a verb or a worked-out value that says what it does.", line)
    varied = []
    for phrase in rule.varied:
        head, _, prop = phrase.partition("'s ")
        role = roles.get(head)
        if role is None:
            raise _problem(f'"{phrase}" is not something given here. Change a role or a role\'s property.', line)
        kind = _kind(c, role.type)
        if not prop:
            if kind is not None:
                raise _problem(f'Say which property of the {role.name} is changed, such as "the {role.name}\'s ...".',
                               line)
            varied.append(Varied(role.name, None, phrase))
        elif kind is None or prop not in kind.fields:
            raise _problem(f"The {role.name} has no {prop} that can be changed.", line)
        else:
            varied.append(Varied(role.name, prop, phrase))
    observed = [_observation(c, rule, phrase, roles) for phrase in rule.observed]
    return tuple(varied), tuple(observed)


def _observation(c, rule, phrase, roles):
    owner, line = rule.owner, rule.line
    unknown = _problem(f'I don\'t know what "{phrase}" is here, so I can\'t compare it.', line)
    if phrase in ("answer", "this value"):
        if (owner.type if rule.workout else owner.return_type) is None:
            raise _problem("This verb gives nothing back, so there is no answer to compare.", line)
        return Seen("answer", phrase, None)
    if phrase == "what is said":
        return Seen("said", phrase, None)
    if phrase.startswith("number of "):
        wanted = phrase[len("number of "):]
        kind = next((name for name, K in c.kinds.items() if K.plural and K.plural.lower() == wanted), None)
        if kind is None:
            raise unknown
        return Seen("number", phrase, kind)
    words = phrase.split()
    if words[0] == "whether" and "is" in words:
        at = words.index("is")
        role = roles.get(_dependencies._strip(words[1:at]))
        kind = None if role is None else _kind(c, role.type)
        adjective = " ".join(words[at + 1:])
        if kind is None or adjective not in _adjectives(c, kind):
            raise unknown
        return Seen("whether", phrase, (role.name, adjective))
    head, _, prop = phrase.partition("'s ")
    if prop:
        role = roles.get(head)
        kind = None if role is None else _kind(c, role.type)
        if kind is None or prop not in kind.fields:
            raise unknown
        return Seen("field", phrase, (role.name, prop))
    if any(b.name.lower() == phrase for b in c.globals.names.values()):
        return Seen("global", phrase, None)
    raise unknown


def _adjectives(c, kind):
    found = {}
    while kind is not None:
        for name, adjective in kind.adjectives.items():
            found.setdefault(name, adjective)
        kind = c.kinds.get(kind.parent)
    return found


def check(c, lint=None):
    for rule in c.dependencies.paired:
        try:
            resolve(c, rule)
        except EnglishError as error:
            if lint is None:
                raise
            lint.add(error, "error")


def _said(c, rule, varied, observed):
    changed = " and ".join(f"the {v.phrase}" for v in varied)
    seen = [o.phrase if o.sort in ("whether", "said") else f"the {o.phrase}" for o in observed]
    return changed, seen


def _listed(items, last="and"):
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"


def _places(c, rule, observed):
    records, owner = c.dependencies, rule.owner
    found = [("fails", owner.summary), ("ends", owner.summary)]
    for seen in observed:
        if seen.sort == "answer":
            found.append(("answer", owner.summary))
        elif seen.sort == "said":
            found += _sayings(c, owner)
        elif seen.sort == "number":
            found += [("things", kind) for kind in _dependencies._family(c, seen.detail)]
        elif seen.sort == "global":
            found += _dependencies._variables_named(c, seen.phrase, rule.line)
        else:
            places = _dependencies._subject_places(c, owner, seen.phrase, rule.line)
            found += places or [("unknown", None, f'"{seen.phrase}", which is not recorded')]
    return [place for place in found if place[0] != "unknown"], [p for p in found if p[0] == "unknown"], records


def _sayings(c, owner):
    """Where this call can say something: in itself, in what it uses, and in anything that may run on its own."""
    records = c.dependencies
    reached = set(records.reached_by(owner.summary)) | set(records.taken)
    others = {shape.summary for _, proc in c.procs.every() for shape in getattr(proc, "shapes", (proc,))} - reached
    return [place for place in records.edges if place[0] == "said" and place[1] not in others]


def _wanted_places(c, rule, varied):
    places = set()
    for item in varied:
        role = next(p for p in rule.owner.params if p.name == item.role)
        if item.prop is None:
            places.add(("param", rule.owner.summary, role.name))
        else:
            kind = _kind(c, role.type)
            name = next(key for key, each in c.kinds.items() if each is kind)
            places.update(("field", each, item.prop) for each in _dependencies._family(c, name))
            places.add(("param", rule.owner.summary, role.name))
    return places


def _within_one_call(c, owner):
    """What each place is worked out from during one call. What ran before it is the same for both inputs, so only
    the bodies the call can reach, and what the program keeps in step, count."""
    from .compiler import may_wait
    records = c.dependencies
    bodies = records.bodies_after(owner.summary) | set(records.taken)
    shapes = [shape for _, proc in c.procs.every() for shape in getattr(proc, "shapes", (proc,))
              if shape.summary in bodies]
    if getattr(c, "_live_reactions", None) or any(
            shape.body is None or shape.waits_itself or may_wait(shape.body) for shape in shapes):
        return records.sources_of
    kept = [place for place in map(_dependencies.place_of, c.keep_and_settled_changes) if place is not None]

    def elsewhere(home):
        return home not in bodies and home in records.roles

    follows_anything = any(home is not None and not elsewhere(home) for home in records.opaque)

    def sources_of(place):
        if place[0] in ("param", "runs") and place[1] is owner.summary:
            return
        if place[0] == "stops":
            home = records.homes.get(place[1])
            outside = home is None and not records.lines[place[1]].text.strip().lower().startswith("keep ")
            if place[1] in records.homes and (outside or elsewhere(home)):
                return
        if place[0] not in _dependencies.STATE or any(records.same_stored(place, each) for each in kept):
            yield from records.sources_of(place)
            return
        for body in bodies:
            yield from records.sources_of(("by", body, place))
            if place[0] == "field":
                for made in records.edges:
                    if made[0] == "field-of" and ("by", body, ("things", made[1])) in records.edges \
                            and records.same_stored(("things", made[1]), ("things", place[1])):
                        yield from records.edges[made].items()
        if follows_anything:
            yield _dependencies.ANYWHERE, (None, None)
    return sources_of


def _route(c, rule, varied, observed):
    """(whether nothing can carry the change, the sentences that carry it)."""
    sources_of = _within_one_call(c, rule.owner)
    starts, unsure, records = _places(c, rule, observed)
    whole = {v.role for v in varied if v.prop is None
             or _kind(c, next(p for p in rule.owner.params if p.name == v.role).type).is_record}
    wanted = {place for place in _wanted_places(c, rule, varied) if place[0] == "field" or place[2] in whole}
    opaque = any(each in records.opaque for each in records.reached_by(rule.owner.summary))
    found = records.search(starts, lambda place: place[:3] in wanted, avoid=("anywhere", "unknown"),
                           sources_of=sources_of)
    if found is not None:
        return False, records.path(found[1], rule.line)
    doubt = records.search(starts, lambda place: place[0] == "unknown", sources_of=sources_of)
    return doubt is None and not unsure and not opaque, None


class _Values:
    """Inputs as plain typed data, the same shape a case of a failed proof keeps them in."""

    def __init__(self, c, source, rng):
        self.c, self.rng = c, rng
        literals = [found.replace('""', '"') for found in re.findall(r'"((?:[^"\n]|"")*)"', source)
                    if "{" not in found]
        self.texts = list(dict.fromkeys(["a", "b", "", *literals[:30]]))
        amounts = [Fraction(digits) for digits in re.findall(r"\d+(?:\.\d\d?)?", source)[:30]]
        near = [value + step for value in amounts for step in (-1, 1) if value + step >= 0]
        self.numbers = list(dict.fromkeys([Fraction(1), Fraction(0), Fraction(5), Fraction(100), *amounts, *near]))

    def candidates(self, type_):
        from .compiler import base, is_opt
        plain = self.c.base_prim(base(type_))
        if plain == "text":
            found = self.texts
        elif plain == "yes or no":
            found = [False, True]
        elif plain in ("number", "money") or plain in self.c.currencies:
            found = [str(n) for n in self.numbers]
        elif plain == "percent":
            found = [str(n / 100) for n in self.numbers if n <= 100]
        elif plain in self.c.choice_sets and not any((self.c.choice_sets[plain].payloads or {}).values()):
            found = list(self.c.choice_sets[plain].displays)
        else:
            raise _cases.Unsupported(f"I can't make up {self.c.describe(type_)}")
        return [*found, None] if is_opt(type_) else found

    def item(self, type_, first, depth=0):
        from .compiler import base
        kind = self.c.kinds.get(base(type_))
        if kind is None:
            found = self.candidates(type_)
            return {"type": self.c.type_text(type_), "value": found[0] if first else self.rng.choice(found)}
        if depth > 2:
            raise _cases.Unsupported("its things lead to each other")
        return {"type": kind.word,
                "fields": {name: self.item(of, first, depth + 1) for name, of in kind.fields.items()}}


def _slot_of(item, varied):
    return item[varied.role] if varied.prop is None else item[varied.role]["fields"][varied.prop]


def _type_of(c, owner, varied):
    role = next(p for p in owner.params if p.name == varied.role)
    return role.type if varied.prop is None else _kind(c, role.type).fields[varied.prop]


def _copy(item):
    return {key: _copy(value) if isinstance(value, dict) else value for key, value in item.items()}


def _other(values, c, owner, varied, inputs, turn):
    changed = _copy(inputs)
    for index, each in enumerate(varied):
        slot = _slot_of(changed, each)
        found = [v for v in values.candidates(_type_of(c, owner, each)) if v != slot["value"]]
        if not found:
            raise _Stop(f"there are no two different values for the {each.phrase}")
        slot["value"] = found[(turn + index) % len(found)] if turn < 2 * len(found) else values.rng.choice(found)
    return changed


class _Runner:
    """Carries out one set of inputs in a fresh world, with nothing asked, sent or written."""

    def __init__(self, program, rule, varied, observed):
        self.program, self.c = program, program.compiler
        self.rule, self.observed = rule, observed
        self.owner = rule.owner

    def sentences(self, inputs):
        described = _cases.describe_owner(self.c, self.owner)
        writer = _cases._Writer(self.c, {"owner": described, "inputs": inputs, "facts": []})
        for role in described["roles"]:
            said = writer.literal(inputs[role["name"]], role["name"])
            writer.lines.append(f"Let given {role['name']} be {said}.")
        setup = list(writer.lines)
        called = " ".join(f"{role['link'] + ' ' if role['link'] else ''}the given {role['name']}"
                          for role in described["roles"])
        if described["kind"] == "value":
            call = f"Let given result be the {described['name']} {called}".rstrip() + "."
        else:
            keep = " and let given result be the result" if described["gives"] else ""
            verb = described["name"]
            call = f"{verb[:1].upper()}{verb[1:]} {called}".rstrip() + keep + "."
        after, names = [], []
        for seen, name in zip(self.observed, NAMES):
            name = f"paired {name}"
            if seen.sort == "field":
                after.append(f"Let {name} be the given {seen.detail[0]}'s {seen.detail[1]}.")
            elif seen.sort == "number":
                after.append(f"Let {name} be the {seen.phrase}.")
            elif seen.sort == "global":
                after.append(f"Let {name} be the {seen.phrase}.")
            elif seen.sort == "whether":
                after += [f"Let {name} be no.", f"If the given {seen.detail[0]} is {seen.detail[1]}, set {name} to yes."]
            else:
                name = "given result" if seen.sort == "answer" else None
            names.append(name)
        return setup, call, after, names

    def run(self, inputs):
        """("ran", what was seen, sentences) or ("refused" or "limit", why, sentences)."""
        from .compiler import Scope
        c = self.c
        setup, call, after, names = self.sentences(inputs)
        text = "\n".join(['Example "paired":', *(f"  {line}" for line in (*setup, call, *after))]) + "\n"
        lines = read_source(text, unit=c.main, inherited_version=c.language_version())
        block = _examples.Block("paired", c.main, lines[0])
        kept, outer = list(c.examples), (c.example_block, c.scope, c.present)
        scope = Scope(c.globals)
        try:
            c.example_block, c.scope = block, c.globals
            children = lines[0].children
            steps = list(c.block(children, scope))
        finally:
            c.example_block, c.scope, c.present = outer
            c.examples[:] = kept
        if len(steps) != len(setup) + 1 + len(after):
            raise _cases.Unsupported("its inputs can't be written as sentences")
        said, found = [], {}
        reached = {"called": False, "done": False, "from": 0}
        limit = _cases._Limit()
        limit.left = STEPS

        def mark(env):
            reached.update(called=True, **{"from": len(said)})

        def look(env):
            reached["done"] = True
            for seen, name in zip(self.observed, names):
                if seen.sort == "said":
                    found[seen.phrase] = tuple(said[reached["from"]:])
                    continue
                value = env.vars[scope.find(name).slot]
                found[seen.phrase] = value
            found["\0given"] = [env.vars[scope.find(f"given {p.name}").slot] for p in self.owner.params]

        def watch(env):
            env.world.trace = limit
        mark.line = look.line = watch.line = lines[0]
        guarded, unmet = [], []
        if getattr(self.owner, "pre_fns", ()):
            guarded.append((self.owner, self.owner.body))
            self.owner.body = [_guard(self.owner, unmet, lines[0]), *self.owner.body]
        ready = type(self.program)(
            [watch, *self.program.steps, *steps[:len(setup)], mark, steps[len(setup)], *steps[len(setup) + 1:], look],
            self.program.notes, c)
        problem = None
        try:
            ready.run(out=lambda said_: said.append(said_), err=lambda said_: said.append(said_),
                      ask=lambda question: None, testing=True, simulated=True, seed=0)
        except EnglishError as error:
            problem = error
        finally:
            for owner, body in guarded:
                owner.body = body
        taken = max(1, STEPS - limit.left)
        if unmet:
            return "refused", f'it is not allowed by "{unmet[0]}"', taken
        if limit.reached:
            return "limit", f"one run did not finish within {STEPS:,} sentences", taken
        if not reached["called"]:
            return "refused", problem.message if problem else "the program ended first", taken
        if not reached["done"]:
            out = {"\0ended": tuple(said[reached["from"]:])}
            out["\0fails"] = problem.message if problem else "ends the program"
            return "ran", out, taken
        return "ran", found, taken


def _guard(owner, unmet, line):
    entered = []

    def check_(env):
        if not entered:
            entered.append(True)
            unmet.extend(said for allowed, said in owner.pre_fns if not allowed(env))
            if unmet:
                raise EnglishError("This case is not allowed.", stage="run", teach="example", problem="unfinished")
    check_.line = line
    return check_


def _plain(value, given):
    for index, thing in enumerate(given):
        if value is thing and isinstance(value, Thing):
            return ("given", index)
    if isinstance(value, Thing):
        return ("thing", value.kind, tuple(sorted((k, repr(_plain(v, given))) for k, v in value.fields.items())),
                tuple(sorted(value.marks)))
    if isinstance(value, (list, tuple)):
        return tuple(_plain(v, given) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((repr(_plain(k, given)), repr(_plain(v, given))) for k, v in value.items()))
    if isinstance(value, (set, frozenset)):
        return tuple(sorted(repr(_plain(v, given)) for v in value))
    if isinstance(value, (bool, str, int, Fraction, type(None))):
        return value
    items = getattr(value, "items", None)
    if isinstance(items, (list, dict)):
        return _plain(items, given)
    return repr(value)


def _show(value):
    from ._question_cases import shown
    if value is None:
        return "nothing"
    if isinstance(value, str):
        return f'"{value}"'
    return shown(value)


def _difference(observed, one, two):
    """The first thing seen to differ, as (what, on one, on the other), or None."""
    if "\0fails" in one or "\0fails" in two:
        a, b = one.get("\0fails"), two.get("\0fails")
        if a == b and one.get("\0ended") == two.get("\0ended"):
            return None
        return ("whether it goes through", *("goes through" if said is None else said if said == "ends the program"
                                             else f'fails ("{said.rstrip(".")}")' for said in (a, b)))
    for seen in observed:
        a, b = one[seen.phrase], two[seen.phrase]
        if seen.sort == "said":
            if a != b:
                at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                return ("what is said", f'"{a[at]}"' if at < len(a) else "nothing more",
                        f'"{b[at]}"' if at < len(b) else "nothing more")
        elif _plain(a, one["\0given"]) != _plain(b, two["\0given"]):
            return seen.phrase, _show(a), _show(b)
    return None


def _private(c, rule):
    """Whether any value here could be private, so that no value of either case may be shown."""
    return (getattr(rule.owner, "protected_oracle", False)
            or any(kind.private_fields or c.forgettable_fields(name) for name, kind in c.kinds.items())
            or any(b.protected for b in c.globals.names.values()))


class _Copy:
    """The one extra compilation that pairs are run in, made only if some rule needs a pair run."""

    def __init__(self, c):
        self.c, self.made = c, None

    def program(self):
        if self.made is None:
            from .compiler import compile_source
            c = self.c
            try:
                self.made = compile_source(c.main.source, folder=c.main.folder, name=c.main.file, read=c.read,
                                           prove=False)
                if getattr(self.made.compiler, "has_revisions", False):
                    from ._revision import validate_compiled_program
                    validate_compiled_program(self.made.compiler)
            except EnglishError as error:
                self.made = error
        if isinstance(self.made, EnglishError):
            raise self.made
        return self.made


def _search(program, rule, varied, observed, enough):
    """(the first differing pair or None, how many pairs were compared, why no more could be).

    It stops after `enough` compared pairs, or after a fixed number of sentences carried out, never by the
    clock, so that one program always gets one answer."""
    c = program.compiler
    seed = int(hashlib.sha256(rule.line.text.strip().encode()).hexdigest()[:12], 16)
    sources = dict.fromkeys(unit.source for unit in (c.main, *c.chapters.values()) if isinstance(unit.source, str))
    values = _Values(c, "\n".join(sources), random.Random(seed))
    runner = _Runner(program, rule, varied, observed)
    compared, refused, why, left = 0, 0, None, BUDGET
    with using_currencies(c.currencies):
        for turn in range(PAIRS):
            if compared >= enough:
                break
            if left <= 0:
                why = f"I stopped at {BUDGET:,} sentences carried out"
                break
            inputs = {p.name: values.item(p.type, turn == 0) for p in rule.owner.params}
            other = _other(values, c, rule.owner, varied, inputs, turn)
            first = runner.run(inputs)
            second = runner.run(other) if first[0] == "ran" else first
            left -= first[2] + (second[2] if second is not first else 0)
            if first[0] != "ran" or second[0] != "ran":
                why = first[1] if first[0] != "ran" else second[1]
                refused += 1
                if not compared and refused >= REFUSED_LIMIT:
                    break
                continue
            compared += 1
            found = _difference(observed, first[1], second[1])
            if found is not None:
                return (inputs, other, found), compared, why
    return None, compared, why


def _paired_paths(c, rule, varied, observed):
    """(True when every pair of paths gives the same answer, or why that is not shown)."""
    from .describe import _has_loop_or_opaque, _merge_path_states
    owner = rule.owner
    body = getattr(owner, "sym_body", None)
    if [o.sort for o in observed] != ["answer"]:
        return False, "only an answer can be compared path by path"
    if (not body or getattr(owner, "asks", None) or getattr(owner, "direct_effects", None)
            or getattr(owner, "direct_unmocked_effects", None) or _has_loop_or_opaque(body)):
        return False, "it asks, loops or changes something, so its paths can't all be compared"
    if c.dependencies.reached_by(owner.summary) != [owner.summary]:
        return False, "it uses other verbs or worked-out values, so its paths can't all be compared"
    if not _decides_only(body):
        return False, "it does more than decide its answer, so its paths can't all be compared"
    kept = _kept_from(c, rule, varied)
    if kept is not None:
        return False, f"{kept} is kept up to date from it, so its paths can't all be compared"
    unclear = (False, "its paths can't all be compared")
    verifier = Verifier(c, check_rules=False)
    clauses = getattr(owner, "pre_clauses", ())
    if not clauses and owner.pre_sym is not None:
        clauses = ((owner.pre_sym, owner.pre_line),)
    try:
        with using_currencies(c.currencies):
            for start in verifier._init_role_states(owner.params, owner.pre_sym, owner.pre_line,
                                                    pre_clauses=getattr(owner, "pre_clauses", ())):
                one = start.copy()
                for param in owner.params:
                    kind = _kind(c, param.type)
                    if kind is None:
                        continue
                    tid = one.env[param.name][1]
                    for name, of in kind.fields.items():
                        if (tid, name) not in one.fields:
                            one.fields[(tid, name)] = verifier._make_unknown_for_type(one, of, name, source="field")
                changed = [(item, verifier._make_unknown_for_type(one, _type_of(c, owner, item), item.phrase,
                                                                  source="field")) for item in varied]
                two = one.copy()
                for item, fresh in changed:
                    if item.prop is None:
                        two.env[item.role] = fresh
                    else:
                        two.fields[(two.env[item.role][1], item.prop)] = fresh
                others = [two]
                for condition, _ in clauses:
                    others = [s for each in others for s in verifier._split_cond(condition, True, each)]
                shared = len(one.metas)
                sides = []
                for states in ([one], others):
                    returns, fails = [], []
                    live = verifier._exec_steps(body, [s.copy() for s in states], return_bucket=returns,
                                                fail_bucket=fails)
                    if live or fails:
                        return False, "it can fail or end without an answer"
                    sides.append(returns)
                for state, value in sides[0]:
                    for other_state, other_value in sides[1]:
                        if state.approx_used or other_state.approx_used:
                            return unclear
                        merged, a, b = _merge_path_states(shared, state, value, other_state, other_value, share=False)
                        if not merged.can_hold():
                            continue
                        if _may_differ(merged, a, b):
                            return unclear
    except Exception:  # noqa: BLE001 - anything the symbolic engine can't do leaves the rule unsettled
        return unclear
    return True, None


def _kept_from(c, rule, varied):
    """What the answer reads that the program itself keeps in step with what is varied, or None."""
    records = c.dependencies
    wanted = {place for place in _wanted_places(c, rule, varied) if place[0] == "field"}
    for key in c.keep_and_settled_changes:
        place = _dependencies.place_of(key)
        if (place is not None and records.search([place], lambda each: each[:3] in wanted) is not None
                and records.search([("answer", rule.owner.summary)], lambda each: each[0] == place[0]
                                   and records.same_stored(each, place)) is not None):
            return records.describe(place)
    return None


def _decides_only(steps):
    """Whether these steps do nothing but choose between answers, so no other outcome can be overlooked."""
    for step in steps:
        name = type(step).__name__
        if name == "SIf":
            if not all(_decides_only(body) for _, body in step.branches) or not _decides_only(step.else_steps):
                return False
        elif name == "SReturn":
            if step.is_stop:
                return False
        elif not (name in ("SNoop", "SPromise") or name == "SAssign" and step.target_kind == "var"):
            return False
    return True


def _may_differ(state, a, b):
    if not (isinstance(a, tuple) and isinstance(b, tuple) and a and b):
        return True
    if a[0] == "rat" and b[0] == "rat":
        for op in ("<", ">"):
            probe = state.copy()
            probe.add_lin(b[1] - a[1], op, Fraction(0))
            if probe.can_hold():
                return True
        return False
    if a[0] in ("lit", "sym") and b[0] in ("lit", "sym"):
        probe = state.copy()
        probe.add_neq(a, b)
        return probe.can_hold()
    return True


def _rewritten(c, rule, observed):
    """The sentences that may put other code in place of what this rule was checked against."""
    records = c.dependencies
    if not records.revised:
        return []
    starts, _, _ = _places(c, rule, observed)
    bodies = records.bodies_after(rule.owner.summary) | set(records.taken)
    written = {target[2] for target in records.edges if target[0] == "by" and target[1] in bodies}

    def reads(kind, prop):
        family = _dependencies._family(c, kind)

        def wanted(place):
            return place[0] == "field" and place[1] in family and place[2] in (prop, "*")
        return any(wanted(place) for place in starts) or records.search(starts, wanted) is not None

    def matters(target):
        if target in getattr(c, "_live_reactions", {}):
            return bool(written)
        keeper = getattr(c, "_live_keepers", {}).get(target)
        if keeper is not None:
            return reads(keeper.kind_name, keeper.field_name)
        if target in c.kinds:
            return any(place[0] == "things" and c.is_subkind(place[1], target) for place in written)
        proc = c.procs.get(target)
        return proc is None or any(shape.summary in bodies for shape in getattr(proc, "shapes", (proc,)))

    return [line for target, line in records.revised if matters(target)]


def _domain_is_open(c, rule, varied):
    """Whether two different allowed inputs surely exist without running anything: nothing that limits the
    inputs speaks of what is varied, and its type has two values."""
    for item in varied:
        role = next(p for p in rule.owner.params if p.name == item.role)
        kind = _kind(c, role.type)
        words = {item.prop or item.role}
        limits = [said for _, said in getattr(rule.owner, "pre_fns", ())]
        while kind is not None:
            words.update(name for name, adjective in kind.adjectives.items() if not adjective.stored)
            limits += [limit.text for limit in (*kind.rules, *kind.history_rules)]
            kind = c.kinds.get(kind.parent)
        if any(re.search(rf"\b{re.escape(word)}\b", text, re.I) for text in limits for word in words):
            return False
        type_ = _type_of(c, rule.owner, item)
        plain = c.base_prim(type_)
        if plain in c.choice_sets:
            if len(c.choice_sets[plain].displays) < 2:
                return False
        elif plain != type_ or not (plain in ("text", "number", "money", "yes or no", "percent")
                                    or plain in c.currencies):
            return False
    return True


def results(c):
    records = c.dependencies
    if not records.paired:
        return []
    records.link(c)
    traced = []
    for rule in records.paired:
        try:
            varied, observed = resolve(c, rule)
        except EnglishError:
            continue
        traced.append((rule, varied, observed, *_route(c, rule, varied, observed)))
    copy = _Copy(c)
    return [_result(c, copy, *each) for each in traced]


def _result(c, copy, rule, varied, observed, clear, route):
    """Paths are compared first; a pair is looked for by running only when they can't settle it, or when it
    isn't plain that two different inputs are allowed."""
    from ._memory import replay_safety_reason
    changed, seen = _said(c, rule, varied, observed)
    claim = f"changing only {changed} can change {_listed(seen, 'or')}"
    domain = f"every two allowed inputs that differ only in {changed}"
    line = rule.line

    def settle(status, message, hint=None, method=None, **more):
        return ProofResult(
            status, line, message, hint=hint, col=line.indent, width=max(1, len(line.text.strip())),
            teach=None if status == "holds" else "promise_broken" if status == "fails" else "promise_unknown",
            paired={"varied": [v.phrase for v in varied], "observed": [o.phrase for o in observed],
                    "domain": domain, "method": method, "not_compared": "time taken and memory used"}, **more)

    def holds(method, taken=None):
        said = f" This takes it that {taken}." if taken else ""
        return settle("holds", f"Holds for {domain}: {_listed(seen)} stay{'s' if len(seen) == 1 else ''} the same "
                      f"({method}). {UNSEEN}{said}", method=method,
                      assumptions=frozenset((taken,)) if taken else frozenset())

    method, reason = "nothing the program does carries it there", None
    if not clear:
        same, reason = _paired_paths(c, rule, varied, observed)
        method = "every pair of paths was compared" if same else None
    rewritten = _rewritten(c, rule, observed)
    if rewritten:
        method, reason = None, (f'line {rewritten[0].number} "{rewritten[0].text.strip()}" may put other code in place '
                                "of what this was checked against")
    if method and _domain_is_open(c, rule, varied):
        return holds(method)
    pair, compared, why = None, 0, None
    unsafe = replay_safety_reason(SimpleNamespace(compiler=c))
    if unsafe is not None:
        outside = f"the program can't be run to look for two such inputs: {unsafe[0].lower()}{unsafe[1:].rstrip('.')}"
        if method:
            return holds(method, f"two different allowed values of {changed} exist; {outside}")
        return settle("unknown", f"I can't tell whether {claim}: {reason}, and {outside}.",
                      hint=f"The change can travel this way: {route}." if route else None)
    try:
        program = copy.program()
        again = next(r for r in program.compiler.dependencies.paired if r.line.text.strip() == line.text.strip()
                     and r.line.number == line.number)
        pair, compared, why = _search(program, again, *resolve(program.compiler, again), 1 if method else PAIRS)
    except _Stop as stop:
        return settle("unknown", f"I can't tell whether {claim}: {str(stop).rstrip('.')}.")
    except (_cases.Unsupported, _cases.Private) as error:
        why = str(error).rstrip(".") or "its inputs can't be made up"
        if method:
            return holds(method, f"two different allowed values of {changed} exist; {why}")
    except EnglishError as error:
        why = f"its inputs can't be set up: {error.message.rstrip('.')}"
    if pair is not None:
        return _refused(c, rule, varied, observed, pair, route, claim, settle)
    if method:
        if compared:
            return holds(method)
        return settle("unknown", f"I can't tell whether {claim}: I found no two allowed inputs that differ only in "
                      f"{changed}{f' ({why})' if why else ''}.")
    stopped = f" before {why}" if compared and why and why.startswith("I stopped") else ""
    tried = f"I compared {compared} pairs{stopped} and saw no difference, but " if compared else ""
    because = (why if not compared and why else reason or "").rstrip(".")
    return settle("unknown", f"I can't tell whether {claim}: {tried}{because}.",
                  hint=f"The change can travel this way: {route}." if route else None)


def _refused(c, rule, varied, observed, pair, route, claim, settle):
    inputs, other, (what, first, second) = pair
    changed, _ = _said(c, rule, varied, observed)
    named = what if what.startswith(("what ", "whether ")) else f"the {what}"
    private = _private(c, rule)
    hint = f"The change travels this way: {route}." if route else None
    if private:
        shown = {}
        message = (f"Changing only {changed} changes {named}. The two cases differ in nothing else; their values "
                   "are withheld because some data here is private.")
    else:
        writer = _cases._Writer(c, {"owner": _cases.describe_owner(c, rule.owner), "inputs": inputs, "facts": []})
        shown = {}
        for name, item in inputs.items():
            for field, inner in item.get("fields", {None: item}).items():
                label = name if field is None else f"{name}'s {field}"
                if inner.get("value", 0) is not None:
                    shown[label] = writer.literal(inner, label)
        for each in varied:
            label = each.phrase
            shown[f"other {label}"] = writer.literal(_slot_of(other, each), label)
        rest = [f"the {label} {value}" for label, value in shown.items()
                if not label.startswith("other ") and label not in {v.phrase for v in varied}]
        given = f"With {_listed(rest)}, " if rest else ""
        a = _listed([f"{v.phrase} {shown[v.phrase]}" for v in varied])
        b = _listed([f"{v.phrase} {shown['other ' + v.phrase]}" for v in varied])
        if what == "whether it goes through":
            told = f"{given}{'with' if given else 'With'} the {a} it {first}, and with the {b} it {second}."
        else:
            told = f"{given}{'the' if given else 'The'} {a} gives {first} and the {b} gives {second}."
        message = f"Changing only {changed} changes {named}. {told}"
    witness = Pair(rule.owner, inputs, other, [what, first, second], private, [v.phrase for v in varied])
    result = settle("fails", message, hint=hint, method="two cases were run and differed",
                    counterexample=shown or None)
    result.witness = witness
    return result


def replay_case(program, case):
    """Run both sides of a saved pair again: (still fails | holds | skipped, what was seen)."""
    c = program.compiler
    text = case["obligation"]["text"]
    rule = next((r for r in c.dependencies.paired if r.line.text.strip() == text
                 and _cases.describe_owner(c, r.owner) == case["owner"]), None)
    if rule is None:
        return _cases.SKIPPED, "The promise is no longer in the program."
    try:
        varied, observed = resolve(c, rule)
        other = _copy(case["inputs"])
        for name, item in case["other"].items():
            other[name] = item
        runner = _Runner(program, rule, varied, observed)
        with using_currencies(c.currencies):
            first, second = runner.run(case["inputs"]), runner.run(other)
    except (_cases.Unsupported, EnglishError, KeyError) as error:
        return _cases.SKIPPED, f"it can't be set up: {error}"
    for side in (first, second):
        if side[0] != "ran":
            return _cases.SKIPPED, f"it can't be set up: {side[1]}"
    found = _difference(observed, first[1], second[1])
    if found is None:
        return _cases.HOLDS, "The two cases agree."
    return _cases.STILL_FAILS, f"{found[0]}: {found[1]} and {found[2]}"
