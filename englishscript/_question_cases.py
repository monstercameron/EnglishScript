"""For each undecided question, a case on which its two answers lead to different results."""

from __future__ import annotations

import re
from fractions import Fraction

from ._unasked import Limit
from .compiler import Compiler, Program, _Answer, no_digit_limit
from .lexer import EnglishError
from .runtime import ESMap, ESSet, Env, Thing, World, _EndProgram, _Signal, using_currencies

SAMPLES = 400
MOST_SENTENCES = 1_000_000
OUTSIDE = {"web", "files"}
CONTAINED = {"random", "calculus", "dynamics", "tensors"}


def variant(source, folder, name, answers):
    with no_digit_limit():
        compiler = Compiler(folder, name, None)
        compiler.assumed_answers = answers
        steps = compiler.program(compiler.read_main(source))
    return compiler, Program(steps, compiler.notes, compiler)


def bare_world(compiler):
    world = World(out=lambda text: None, ask=lambda question: None)
    world.currencies = compiler.currencies.copy()
    return world


def self_contained(compiler):
    return set(compiler.libraries) <= CONTAINED


def prepared(compiler, program):
    said = []
    if not self_contained(compiler) or OUTSIDE & set(compiler.replay_barriers):
        return bare_world(compiler), said, False
    limit = Limit(MOST_SENTENCES)
    try:
        world = program.run(out=said.append, ask=lambda question: None, testing=True, simulated=True, seed=0, trace=limit)
        ran = True
    except Exception:  # noqa: BLE001 - a program that cannot run unattended is sampled from an empty world
        world, ran = bare_world(compiler), False
    if limit.said is not None:
        world, said, ran = bare_world(compiler), [limit.said], False
    return world, said, ran


def procs(compiler):
    seen, found = set(), []
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if id(shape) not in seen and shape.unit is not None and shape.unit.kind != "library":
                seen.add(id(shape))
                found.append(shape)
    return found


def workouts(compiler):
    return list({id(w): w for _, w in compiler.workouts.every() if w.unit is not None}.values())


def constants(source):
    found = {0, 1, 2, 5, 10, 100}
    for digits in re.findall(r"\d+", source)[:40]:
        value = int(digits)
        found.update((value - 1, value, value + 1))
    return sorted(value for value in found if value >= 0)


def sample(compiler, type_, rng, pool, source, marked):
    from .describe import _sample_value

    plain = compiler.base_prim(type_) if type_ not in compiler.kinds else type_
    if type_ in ("number", "money") or type_ in compiler.currencies:
        return Fraction(rng.choice(pool))
    kind = compiler.kinds.get(type_)
    if kind is not None and not kind.is_record:
        fields = {field: sample(compiler, of, rng, pool, source, marked) for field, of in kind.fields.items()}
        thing = Thing(type_, f"the {kind.word}", fields, serial=rng.randint(1, 100000))
        current = kind
        while current is not None:
            for adjective in current.adjectives.values():
                mark = adjective.mark
                if marked and adjective.stored and mark and re.search(rf"\bis (not )?{re.escape(mark)}\b", source) \
                        and rng.randint(0, 4) == 0:
                    thing.marks.add(mark)
            current = compiler.kinds.get(current.parent)
        return thing
    return _sample_value(compiler, plain if plain in ("text", "yes or no", "date", "time", "percent") else type_, rng)


def shown(value, type_=None):
    from .describe import _format_val

    if isinstance(value, Thing):
        return value.name
    if isinstance(value, ESMap):
        return "(" + ", ".join(f"{shown(key)}: {shown(item)}" for key, item in value.pairs) + ")" if value.pairs else "empty"
    if isinstance(value, (list, tuple, ESSet)):
        return "(" + ", ".join(shown(item) for item in value) + ")" if len(value) else "empty"
    return str(_format_val(value, type_))


def picture(value):
    if isinstance(value, Thing):
        return ({field: shown(item) for field, item in value.fields.items()}, frozenset(value.marks), value.removed)
    return None


def run_verb(compiler, world, proc, given):
    frame = Env(world.globals)
    for param, value in given.items():
        frame.vars[param] = value
    before = {param: picture(value) for param, value in given.items()}
    global_before = {key: shown(value) for key, value in world.globals.vars.items()}
    said, saved = [], world.out
    world.out = said.append
    restore = world.snapshot(world.globals, extra_things=[v for v in given.values() if isinstance(v, Thing)])
    ending = None
    try:
        for check, _ in getattr(proc, "pre_fns", ()) or ():
            if not check(frame):
                return None
        meter = world.revision_fuel
        world.revision_fuel = 10_000
        try:
            for step in proc.body:
                step(frame)
        except _Answer as answer:
            ending = f"the answer is {shown(answer.value, proc.return_type)}"
        except _EndProgram:
            ending = "the program ends"
        except _Signal:
            pass
        except EnglishError as error:
            ending = f"it fails ({error.message.rstrip('.')})"
        except (RecursionError, KeyError):
            return None
        finally:
            world.revision_fuel = meter
        effects = []
        for param, value in given.items():
            after, was = picture(value), before[param]
            if after is None:
                continue
            name = value.name
            effects += [f"{name} is {mark}" for mark in sorted(after[1] - was[1])]
            effects += [f"{name} is no longer {mark}" for mark in sorted(was[1] - after[1])]
            effects += [f"{name}'s {field} becomes {item}" for field, item in after[0].items() if was[0].get(field) != item]
            if after[2] and not was[2]:
                effects.append(f"{name} is removed")
        effects += [f"the {key.split(chr(0))[0]} becomes {shown(value)}" for key, value in world.globals.vars.items()
                    if global_before.get(key) is not None and global_before[key] != shown(value)]
        effects += [f'it says "{text}"' for text in said]
        if ending:
            effects.append(ending)
        return effects
    finally:
        restore()
        world.out = saved


def facts(compiler, proc, given, matters):
    parts = []
    for param in proc.params:
        value = given[param.name]
        if isinstance(value, Thing):
            kind = compiler.kinds[value.kind]
            traits = [f"whose {field} is {shown(item, kind.fields[field])}" for field, item in value.fields.items()
                      if (param.name, field) in matters]
            traits += [f"that is {mark}" for mark in sorted(value.marks)]
            article = "an" if kind.word[0] in "aeiou" else "a"
            parts.append(f"{article} {kind.word}" + (" " + " and ".join(traits) if traits else ""))
        else:
            parts.append(f"the {param.name} {shown(value, param.type)}")
    return ", with ".join(parts)


class Trial:
    def __init__(self, sides, pair, pool, source):
        self.sides, self.pair, self.pool, self.source = sides, pair, pool, source

    def given(self, seed):
        from .describe import _SplitMixRng

        found = []
        for compiler, _ in self.sides:
            rng = _SplitMixRng(seed)
            found.append({param.name: sample(compiler, param.type, rng, self.pool, self.source, seed >= SAMPLES // 2)
                          for param in self.pair[0].params})
        return found

    def run(self, given):
        outcomes = []
        for (compiler, world), proc, values in zip(self.sides, self.pair, given):
            with no_digit_limit(), using_currencies(world.currencies):
                outcomes.append(run_verb(compiler, world, proc, values))
        return outcomes

    def smallest(self, seed, outcomes, matters):
        given = self.given(seed)
        for name, field in sorted(matters):
            current = given[0][name].fields[field]
            if not isinstance(current, Fraction):
                continue
            for value in self.pool:
                if value >= current:
                    break
                trial = self.given(seed)
                for side, earlier in zip(trial, given):
                    side[name].fields.update(earlier[name].fields)
                    side[name].fields[field] = Fraction(value)
                if self.run(trial) == outcomes:
                    for side in given:
                        side[name].fields[field] = Fraction(value)
                    break
        return given[0]

    def matters(self, seed, outcomes):
        found = set()
        for name, value in self.given(seed)[0].items():
            if not isinstance(value, Thing):
                continue
            for field in value.fields:
                for other in range(1, 13):
                    given = self.given(seed)
                    spare = self.given(seed + 7919 * other)
                    for values, donor in zip(given, spare):
                        values[name].fields[field] = donor[name].fields[field]
                    if self.run(given) != outcomes:
                        found.add((name, field))
                        break
        return found


def verb_case(sides, askers, source, tried):
    pool = constants(source)
    for verb, line in askers:
        pair = [next((p for p in procs(compiler) if p.verb == verb and p.line.number == line), None)
                for compiler, _ in sides]
        if None in pair or any(OUTSIDE & set(proc.actual_effects) or not self_contained(compiler)
                               for proc, (compiler, _) in zip(pair, sides)):
            continue
        trial = Trial(sides, pair, pool, source)
        for seed in range(SAMPLES):
            given = trial.given(seed)
            yes, no = outcomes = trial.run(given)
            if yes is None and no is None:
                continue
            tried[verb] = tried.get(verb, 0) + 1
            if yes != no:
                matters = trial.matters(seed, outcomes)
                described = facts(sides[0][0], pair[0], trial.smallest(seed, outcomes, matters), matters)
                first = yes if yes is not None else ["it may not be used"]
                second = no if no is not None else ["it may not be used"]
                supposed = (f'Suppose "{verb}" is used on {described}.' if pair[0].params
                            else f'Suppose "{verb}" is used.')
                return (supposed, [effect for effect in first if effect not in second],
                        [effect for effect in second if effect not in first])
    return None


def value_case(sides, askers, source):
    from .describe import _compare_answers, _empirical_compare_workouts, _symbolic_compare_workouts

    (yes_compiler, _), (no_compiler, _) = sides
    for kind, key, line in askers:
        find = workouts if kind == "workout" else procs
        pair = [next((item for item in find(compiler)
                      if getattr(item, "name" if kind == "workout" else "verb") == key and item.line.number == line), None)
                for compiler in (yes_compiler, no_compiler)]
        if None in pair:
            continue
        try:
            if kind == "workout":
                found = (_symbolic_compare_workouts(yes_compiler, no_compiler, *pair)
                         or _empirical_compare_workouts(yes_compiler, no_compiler, *pair, SAMPLES, 0))
            else:
                found = _compare_answers(yes_compiler, no_compiler, *pair, SAMPLES, 0)
        except Exception:  # noqa: BLE001 - a value the comparison cannot follow is left to the other searches
            continue
        witness = found.get("witness") if found and found.get("status") == "changed" else None
        if witness:
            given = " and ".join(f"{'' if name.startswith('the ') else 'the '}{name} is {value}"
                                 for name, value in (witness.get("inputs") or {}).items())
            return (f'Suppose {given or "nothing is given"} and "{key}" is worked out.',
                    [f"the answer is {witness.get('old_value')}"], [f"the answer is {witness.get('new_value')}"])
    return None


def askers_of(compiler, state, said):
    from ._undecided import who_asks

    ids = who_asks(compiler, state, said)
    changing, values = [], []
    for proc in procs(compiler):
        if id(proc) not in ids:
            continue
        if proc.return_type is not None:
            values.append(("verb", proc.verb, proc.line.number))
        changing.append((proc.verb, proc.line.number))
    values += [("workout", w.name, w.line.number) for w in workouts(compiler) if id(w) in ids]
    changing.sort(key=lambda item: item[1])
    return changing, values, ids


def open_question_reports(source, folder, name, compiler):
    state = getattr(compiler, "undecided", None)
    opened = [q for q in state.questions if not q.decided] if state is not None else []
    reports = []
    for question in opened:
        detail = case_for(source, folder, name, compiler, state, opened, question)
        reports.append({
            "check": "undecided_question",
            "severity": "question",
            "file": question.unit.file,
            "line": question.line.number,
            "question": f"It is undecided {question.title}.",
            "detail": detail,
            "source": "static",
            **({"ways": list(question.ways)} if question.how else {}),
        })
    return reports


def pairs_of(question):
    if question.how:
        return [((f"By {question.ways[0]}", 0), (f"By {way}", index))
                for index, way in enumerate(question.ways) if index]
    return [((f"If {question.said}", True), ("If not", False))]


def how_to_decide(question):
    if question.how:
        from ._ways import verb_of

        return (f'To decide it, add "It is decided that {question.said} {verb_of(question)} worked out by '
                f'{question.ways[0]}.", or name another way.')
    return f'To decide it, write "It is decided that {question.said}." in place of its line, or the opposite.'


def case_for(source, folder, name, compiler, state, opened, question):
    changing, values, ids = askers_of(compiler, state, question.said)
    if not changing and not [item for item in values if item[0] == "verb" or not question.how]:
        if not ids or question.how and all(item[1] == question.workout.name for item in values):
            return ("Nothing uses this, so the choice cannot matter yet." if question.how
                    else "Nothing asks this, so the answer cannot matter yet.")
    tried = {}
    others = [q for q in opened if q is not question]
    decide = how_to_decide(question)
    programs_compared = 0
    for pair in pairs_of(question):
        for rest in ((False, True) if any(not q.how for q in others) else (False,)):
            sides, outcomes = [], []
            for label, answer in pair:
                answers = {q.words: 0 if q.how else rest for q in others}
                answers[question.words] = answer
                try:
                    built, program = variant(source, folder, name, answers)
                except EnglishError as error:
                    return f"{label}, the program is refused: {error.message} {decide}"
                world, said_lines, ran = prepared(built, program)
                sides.append((built, world))
                outcomes.append((said_lines, ran))
            first_label, second_label = pair[0][0], pair[1][0]
            searches = [lambda: value_case(sides, values, source), lambda: verb_case(sides, changing, source, tried)]
            if question.how:
                searches.reverse()
            for search in searches:
                found = search()
                if found:
                    supposed, first, second = found
                    return (f"{supposed} {first_label}: {'; '.join(first) or 'nothing changes'}. "
                            f"{second_label}: {'; '.join(second) or 'nothing changes'}. Which should happen? {decide}")
            if all(ran for _, ran in outcomes):
                programs_compared += 1
                if outcomes[0][0] != outcomes[1][0]:
                    differing = next((two for two in zip(*(lines for lines, _ in outcomes)) if two[0] != two[1]), None)
                    if differing:
                        return (f'Running the program as written. {first_label}: it says "{differing[0]}". '
                                f'{second_label}: "{differing[1]}". Which should happen? {decide}')
    looked = [f'{count} sample cases of "{verb}"' for verb, count in sorted(tried.items())]
    if values:
        looked.append(f"{len(values)} worked-out value{'s' if len(values) != 1 else ''} compared")
    if programs_compared:
        looked.append("the program as written")
    how = ", ".join(looked) if looked else "no case could be run"
    matter = "choice" if question.how else "answer"
    return f"The {matter} may not matter: no difference was found ({how}). {decide}"
