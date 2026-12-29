"""One proof, branch by branch: what each path did, what established the claim, and where a needed fact was lost."""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field, fields, is_dataclass, replace

from ._satisfiable import KnownParts
from ._cases import collect, pin
from ._command_line import A_PLACE
from ._confirm import is_a_guess, one_run_tells
from .lexer import EnglishError, chapter_of, own_words, sentence_on
from .prover import (
    SAnswer, SAssign, SAtomic, SAugAssign, SCall, SIf, SLoop, SPromise, SReturn, SSeq, SUnknown, Verifier, _CantTell, _format_val,
)
from .runtime import using_currencies
from .solver import LinTerm

FORMAT = 'englishscript.proof-explanation'
FORMAT_VERSION = 1
MAX_RECORDED = 4000
MAX_BRANCHES = 24
MAX_STEPS = 24
MAX_PROBES = 400
LIMIT = re.compile(r'more than \d|too many steps|path limit')
WITHHELD = 'withheld because the program has private data'


@dataclass(frozen=True)
class Event:
    parent: object
    kind: str
    line: object
    before: object = None
    number: int = 0
    truth: bool = True
    added: tuple = ()
    step: object = None


@dataclass(frozen=True)
class Joined:
    trails: tuple


@dataclass
class Branch:
    state: object
    trail: object
    answer: object
    result: object


@dataclass
class Check:
    cond: object
    line: object
    branches: list = field(default_factory=list)


def _added(before, after):
    known = {id(item) for name in ('lin', 'eqs', 'neqs') for item in getattr(before, name)}
    return tuple(item for name in ('lin', 'eqs', 'neqs') for item in getattr(after, name) if id(item) not in known)


def _paths(trail, limit):
    """Every way of getting here, each as events from first to last."""
    ways, pending = [], [(trail, ())]
    while pending and len(ways) < limit:
        event, tail = pending.pop()
        while isinstance(event, Event):
            tail, event = (event, tail), event.parent
        if isinstance(event, Joined):
            pending.extend((one, tail) for one in reversed(event.trails))
            continue
        events = []
        while tail:
            head, tail = tail
            events.append(head)
        ways.append(events)
    return ways, bool(pending)


def _nodes(root):
    """The proof steps and expressions inside this, each once. A call is not followed into its verb."""
    seen, pending = set(), [root]
    while pending:
        node = pending.pop()
        if isinstance(node, (tuple, list)):
            pending.extend(reversed(node))
        elif is_dataclass(node) and type(node).__module__ == SCall.__module__ and id(node) not in seen:
            seen.add(id(node))
            yield node
            pending.extend(getattr(node, spec.name) for spec in reversed(fields(node)) if spec.name not in ('line', 'proc'))


def _within(line, target):
    return line is not None and any(inner is target for inner in _lines_under(line))


def _lines_under(line):
    yield line
    for child in line.children:
        yield from _lines_under(child)


class ExplainingVerifier(Verifier):
    """The same proof rules, keeping on each path what was decided and changed. It changes no verdict."""

    def __init__(self, compiler, target):
        super().__init__(compiler, check_rules=True)
        self.target = target
        self.meanings = {}
        self.checks = []
        self.checking = 0
        self.recorded = 0
        self.truncated = False
        self.stopped = None
        self.running = []
        self.ways = {}

    def _prove_part(self, what, name, line, roots, work):
        if line is not None:
            if _within(line, self.target):
                work()
        elif what != 'top level' or not self._inside_a_definition():
            work()

    def _inside_a_definition(self):
        owners = [shape.line for _, proc in self.compiler.procs.every() for shape in proc.shapes]
        owners += [workout.line for _, workout in self.compiler.workouts.every()]
        return any(_within(line, self.target) for line in owners)

    def _mean(self, cond, kind, line, number=0):
        if cond is not None and line is not None:
            self.meanings[id(cond)] = (cond, kind, line, number)

    def verify_procedure(self, proc):
        for cond, line in getattr(proc, 'pre_clauses', ()) or ((proc.pre_sym, proc.pre_line),):
            self._mean(cond, 'requirement', line)
        super().verify_procedure(proc)

    def verify_workout(self, workout):
        pre = (getattr(workout, 'pre_sym', None), getattr(workout, 'pre_line', None))
        for cond, line in getattr(workout, 'pre_clauses', ()) or (pre,):
            self._mean(cond, 'requirement', line)
        super().verify_workout(workout)

    def _apply_post_clauses(self, post_sym, post_clauses, cst, nst, params, arg_vals, ret_val):
        for cond, line in post_clauses or ():
            if cond is not None and not isinstance(cond, SUnknown):
                for part in self._flatten_conjunction(cond):
                    self._mean(part, 'promised by the verb', line)
        return super()._apply_post_clauses(post_sym, post_clauses, cst, nst, params, arg_vals, ret_val)

    def _split_cond(self, cond, truth, state, answer_val=None):
        meaning = self.meanings.get(id(cond))
        if meaning is None or self.checking or (not truth and meaning[1] != 'decision'):
            return super()._split_cond(cond, truth, state, answer_val)
        _, kind, line, number = meaning
        before = state.copy()
        after = super()._split_cond(cond, truth, state, answer_val)
        if kind == 'decision':
            key = (id(line), number, truth)
            self.ways[key] = (line, number, truth, self.ways.get(key, (0, 0, 0, False))[3] or bool(after))
        for one in after:
            one.trail = Event(before.trail, kind, line, None, number, truth, _added(before, one))
        return after

    def _dedup_states(self, states):
        kept = super()._dedup_states(states)
        if len(kept) == len(states):
            return kept
        groups = {}
        for state in states:
            groups.setdefault(state.canonical_key(), []).append(state.trail)
        for state in kept:
            trails = groups[state.canonical_key()]
            if len(trails) > 1:
                state.trail = Joined(tuple({id(trail): trail for trail in trails}.values()))
        return kept

    def _exec_steps(self, steps, states, *args, **options):
        try:
            return super()._exec_steps(steps, states, *args, **options)
        except _CantTell as cant:
            if self.stopped is None:
                inner = self.running[-1] if self.running else (None, [])
                self.stopped = (cant.reason, cant.line or inner[0], inner[1])
            raise

    def _exec_one(self, step, states, *args, **options):
        line = getattr(step, 'line', None)
        if isinstance(step, SIf):
            for number, (cond, _) in enumerate(step.branches):
                self._mean(cond, 'decision', line, number)
        elif isinstance(step, SLoop):
            self._mean(step.invariant, 'kept each round', step.inv_line)
            for cond, clause_line in step.inv_clauses:
                self._mean(cond, 'kept each round', clause_line)
        elif isinstance(step, SPromise):
            self._mean(step.cond, 'earlier promise', line)
            for name in step.assumptions:
                assumed = getattr(self.compiler, 'assumptions', {}).get(name)
                if assumed is not None:
                    self._mean(assumed.cond_sym, 'assumption', getattr(assumed, 'line', None))
        if line is not None and not isinstance(step, (SIf, SSeq, SAtomic, SPromise)):
            for state in states:
                self.recorded += 1
                kept = None
                if self.recorded <= MAX_RECORDED:
                    kept = state.copy()
                else:
                    self.truncated = True
                state.trail = Event(state.trail, 'step', line, kept, step=step)
        self.running.append((line, [state.copy() for state in states[:1]]))
        try:
            return super()._exec_one(step, states, *args, **options)
        finally:
            self.running.pop()

    def _cond_holds(self, cond, states, line, desc, *args, **options):
        self.checking += 1
        try:
            if line is not self.target or self.checking > 1 or not states:
                result = super()._cond_holds(cond, states, line, desc, *args, **options)
                if line is self.target and self.checking == 1:
                    self.checks.append(Check(cond, line))
                return result
            check = Check(cond, line)
            self.checks.append(check)
            answer_fn = options.get('answer_fn')
            verdict = None
            for state in states:
                result = super()._cond_holds(cond, [state], line, desc, *args, **options)
                check.branches.append(Branch(state.copy(), state.trail, answer_fn(state) if answer_fn else None, result))
                if verdict is None or verdict.status == 'holds' and result.status != 'holds':
                    verdict = result
            return verdict
        finally:
            self.checking -= 1


class Explainer:
    def __init__(self, verifier, compiler, source, filename):
        self.verifier, self.compiler, self.filename = verifier, compiler, filename
        self.texts = {None: source.splitlines()}
        self.private = any(getattr(item, 'private_fields', None) for item in (
            *compiler.kinds.values(), *compiler.choice_sets.values()))
        self.probes = 0
        self.truncated = verifier.truncated

    def place(self, line):
        chapter = chapter_of(line)
        return {'file': chapter.file if chapter else self.filename, 'line': int(line.number), 'sentence': sentence_on(line)}

    def raw_lines(self, line):
        chapter = chapter_of(line)
        key = chapter.file if chapter else None
        if key not in self.texts:
            try:
                self.texts[key] = self.compiler.chapter_text(chapter.path).splitlines()
            except (OSError, UnicodeError, AttributeError):
                self.texts[key] = []
        return self.texts[key]

    def branch_place(self, line, number):
        """The If of a decision, or the "Otherwise if" that comes after it."""
        found = self.place(line)
        if number == 0:
            return found
        lines, start = self.raw_lines(line), int(line.number)
        if start > len(lines):
            return found
        indent = len(lines[start - 1]) - len(lines[start - 1].lstrip())
        for at in range(start, len(lines)):
            text = lines[at]
            if not text.strip() or len(text) - len(text.lstrip()) > indent:
                continue
            if len(text) - len(text.lstrip()) < indent or not text.lstrip().lower().startswith('otherwise'):
                break
            number -= 1
            if number == 0:
                return {**found, 'line': at + 1, 'sentence': text.strip()}
        return found

    def shown(self, state, value, type_):
        """What is known of a value, in words, or None."""
        if self.private:
            return WITHHELD
        if value is None:
            return 'nothing'
        if not isinstance(value, tuple):
            return None
        if value[0] == 'lit':
            return _format_val(value[1], type_)
        if value[0] == 'unknown':
            return f'not known: {value[1]}'
        if value[0] != 'rat' or not isinstance(value[1], LinTerm):
            return None
        if self.probes >= MAX_PROBES:
            self.truncated = True
            return None
        self.probes += 1
        try:
            low, low_strict, high, high_strict = self.verifier._term_bounds(state, value[1])
        except _CantTell:
            return None
        if low is not None and low == high:
            return _format_val(low, type_)
        parts = []
        if low is not None:
            parts.append(f'{"more than" if low_strict else "at least"} {_format_val(low, type_)}')
        if high is not None:
            parts.append(f'{"less than" if high_strict else "at most"} {_format_val(high, type_)}')
        return ' and '.join(parts) or 'any value'

    def label(self, state, key):
        if isinstance(key, tuple) and len(key) == 2 and key in state.fields:
            return f"{state.thing_labels.get(key[0], key[0])}'s {key[1]}"
        names = getattr(self, 'names', {})
        name = names.get(key, key if isinstance(key, str) else None)
        said = own_words(name, self.compiler.main)
        return None if said != name and "'s " not in said else said

    def learn_names(self, roots):
        self.names, self.types = {}, {}
        for node in _nodes(roots):
            if isinstance(node, SAssign) or isinstance(node, SAugAssign):
                if node.target_kind == 'var':
                    self.names[node.target] = getattr(node, 'name', None) or self.names.get(node.target)
            elif hasattr(node, 'slot') and isinstance(getattr(node, 'name', None), str):
                self.names[node.slot] = node.name
                if getattr(node, 'type_', None):
                    self.types[node.slot] = node.type_

    def claim_refs(self, cond):
        refs = []
        for kind, slot, label, type_ in self.verifier._collect_cond_refs(cond):
            if kind == 'var' and (slot, label, type_) not in refs:
                refs.append((slot, label, type_))
        return refs

    def known(self, state, cond, answer):
        """What is still known here about the values the claim speaks of."""
        facts = []
        for slot, label, type_ in self.claim_refs(cond):
            said = self.shown(state, state.env.get(slot, ('unknown', 'it has no value yet')), type_)
            if said is not None:
                facts.append({'value': label, 'known': said})
        for kind, target, prop, type_ in self.verifier._collect_cond_refs(cond):
            if kind != 'field':
                continue
            try:
                for one, value in self.verifier._eval_expr_branches(next(
                        node for node in _nodes(cond) if getattr(node, 'prop', None) == prop and node.target is target),
                        state.copy()):
                    fact = {'value': prop, 'known': self.shown(one, value, type_)}
                    if fact['known'] is not None and fact not in facts:
                        facts.append(fact)
            except (_CantTell, StopIteration):
                continue
        answers = [node for node in _nodes(cond) if isinstance(node, SAnswer)]
        if answers and answer is not None:
            said = self.shown(state, answer, answers[0].type_)
            if said is not None:
                facts.append({'value': 'the answer', 'known': said})
        return facts

    def holds_at(self, cond, state, returned=None):
        """Whether the claim is established by what was recorded at an earlier point."""
        if self.probes >= MAX_PROBES:
            self.truncated = True
            return False
        self.probes += 1
        verifier = self.verifier
        try:
            pairs = [(state.copy(), None)]
            if returned is not None:
                pairs = verifier._eval_expr_branches(returned.expr, state.copy())
            elif any(isinstance(node, SAnswer) for node in _nodes(cond)):
                return False
            for slot, _, _ in self.claim_refs(cond):
                if slot not in state.env:
                    return False
            for one, answer in pairs:
                result = Verifier._cond_holds(verifier, cond, [one], None, lambda *_: '', answer_fn=lambda _, value=answer: value)
                if result.status != 'holds':
                    return False
            return True
        except _CantTell:
            return False

    def needed(self, cond, branch, events):
        """Which facts the claim rests on: without one of these it no longer follows. And why, in words."""
        try:
            facts = [event for event in events if event.added]
            rests_on = [event for event in facts if self.slips(cond, branch, [event])]
            if rests_on:
                return rests_on, 'it no longer follows without the facts marked as needed'
            if facts and self.slips(cond, branch, facts):
                return rests_on, 'it follows from the facts above, though no single one of them is needed'
            return rests_on, 'it follows from the values themselves'
        except _CantTell:
            return None, 'the prover derived it; which facts it rests on was not worked out'

    def slips(self, cond, branch, without):
        """Whether the claim could be false once these facts are forgotten."""
        if self.probes >= MAX_PROBES:
            self.truncated = True
            raise _CantTell('too many probes')
        self.probes += 1
        dropped = {id(item) for event in without for item in event.added}
        weaker = branch.state.copy()
        weaker.known_parts = KnownParts()
        for name in ('lin', 'eqs', 'neqs'):
            setattr(weaker, name, [item for item in getattr(weaker, name) if id(item) not in dropped])
        return any(bad.can_hold() for bad in self.verifier._split_cond(cond, False, weaker, answer_val=branch.answer))

    def changes(self, state, later):
        """What a sentence changed, as the prover recorded it."""
        found = []
        for name in ('env', 'fields'):
            before, after = getattr(state, name), getattr(later, name)
            for key, value in after.items():
                if key in before and before[key] is value or key in before and before[key] == value:
                    continue
                label = self.label(later, key)
                if label is None:
                    continue
                type_ = self.types.get(key) or later.var_types.get(key, '')
                if name == 'fields':
                    kind = self.compiler.kinds.get(later.thing_kinds.get(key[0]))
                    type_ = kind.fields.get(key[1], '') if kind else ''
                said = self.shown(later, value, type_)
                if said is not None:
                    found.append({'value': label, 'known': said})
        return found

    def steps(self, events, final, rests_on):
        shown = []
        for at, event in enumerate(events):
            place = self.branch_place(event.line, event.number) if event.kind == 'decision' else self.place(event.line)
            item = {'kind': event.kind, **place}
            if event.kind == 'decision':
                item['outcome'] = 'yes' if event.truth else 'no'
            if event.kind == 'step':
                later = next((one.before for one in events[at + 1:] if one.before is not None), final)
                item['kind'] = 'answer' if isinstance(event.step, SReturn) else 'step'
                item['changes'] = [] if event.before is None else self.changes(event.before, later)
                if item['kind'] == 'step' and not item['changes']:
                    continue
            elif rests_on is not None:
                item['needed'] = any(one is event for one in rests_on)
            shown.append(item)
        if len(shown) > MAX_STEPS:
            self.truncated = True
            half = MAX_STEPS // 2
            shown = shown[:half] + [{'kind': 'left out', 'count': len(shown) - 2 * half}] + shown[-half:]
        return shown

    def lost(self, cond, branch, events):
        """The last recorded point where the claim was established, and the sentence after which it was not."""
        steps = [event for event in events if event.before is not None]
        returned = next((event.step for event in reversed(steps) if isinstance(event.step, SReturn)), None)
        if returned is not None and returned.expr is None:
            returned = None
        for event in reversed(steps):
            if event.step is not returned and self.holds_at(cond, event.before, returned):
                return {'last_known_before': self.place(event.line), 'stopped_by': self.place(event.line),
                        'still_known': self.known(branch.state, cond, branch.answer)}
        return None

    def limiting(self, cond, branch, events):
        """The sentence that first left a value the claim needs unknown."""
        slots = [slot for slot, _, _ in self.claim_refs(cond)]
        returned = next((event for event in reversed(events) if isinstance(event.step, SReturn)), None)
        if returned is not None and returned.step.expr is not None:
            slots += [slot for slot, _, _ in self.claim_refs(returned.step.expr)]
        for at, event in enumerate(events):
            if event.before is None:
                continue
            later = next((one.before for one in events[at + 1:] if one.before is not None), branch.state)
            for slot in slots:
                old, new = event.before.env.get(slot), later.env.get(slot)
                if isinstance(new, tuple) and new[0] == 'unknown' and not (isinstance(old, tuple) and old[0] == 'unknown'):
                    return self.place(event.line), new[1]
        if isinstance(branch.answer, tuple) and branch.answer[0] == 'unknown' and returned is not None:
            return self.place(returned.line), branch.answer[1]
        return None, None

    def loosened(self, branch, events):
        """The sentence after which the prover's numbers were bounds, and no longer exact."""
        states = [event for event in events if event.before is not None]
        for at, event in enumerate(states):
            later = states[at + 1].before if at + 1 < len(states) else branch.state
            if later.approx_used and not event.before.approx_used:
                return self.place(event.line)
        return None

    def unresolved(self, cond, branch, events):
        message = branch.result.message.partition(': ')[2].rstrip('.')
        reason = {'reason': message}
        gone = self.lost(cond, branch, events)
        place, why = self.limiting(cond, branch, events)
        if LIMIT.search(message):
            reason['cause'] = 'a limit of the prover'
        elif isinstance(cond, SUnknown) or place is not None:
            reason['cause'] = 'a sentence or value the prover cannot follow'
        elif branch.state.approx_used or 'bounds are too loose' in message or 'approximate' in message:
            reason['cause'] = 'arithmetic the prover does not settle exactly'
        else:
            reason['cause'] = 'a missing fact'
        if place is None and reason['cause'].startswith('arithmetic'):
            place, why = self.loosened(branch, events), message
        if place is not None:
            reason['limited_by'] = {**place, 'reason': why}
        if gone is not None:
            reason['lost_fact'] = gone
        reason.setdefault('still_known', self.known(branch.state, cond, branch.answer))
        return reason

    def branch(self, check, branch, events):
        result = branch.result
        if result.status == 'fails':
            result = replace(result, status=self.verdict.status, message=self.verdict.message,
                             counterexample=self.verdict.counterexample)
            branch = replace(branch, result=result)
        item = {}
        if not branch.state.can_hold():
            item.update(result='cannot happen', because='the conditions on this path contradict each other')
            item['path'] = self.steps(events, branch.state, None)
            return item
        rests_on, because = self.needed(check.cond, branch, events) if result.status == 'holds' else (None, None)
        item['path'] = self.steps(events, branch.state, rests_on)
        item['result'] = {'holds': 'holds', 'fails': 'does not hold', 'unknown': 'not settled'}[result.status]
        item['known'] = self.known(branch.state, check.cond, branch.answer)
        if result.status == 'holds':
            item['because'] = because
        elif result.status == 'fails':
            item['counterexample'] = WITHHELD if self.private else dict(result.counterexample or {})
            gone = self.lost(check.cond, branch, events)
            if gone is not None:
                item['lost_fact'] = gone
        else:
            item['unresolved'] = self.unresolved(check.cond, branch, events)
        return item

    def stage(self, check, events):
        if not any(line is check.line for line in self.loop_lines):
            return None
        return 'at the end of a round' if any(event.kind == 'kept each round' and event.line is check.line
                                              for event in events) else 'when the loop starts'

    def grouped(self, checks):
        """The branches of the claim, together for each condition and stage it was checked at."""
        groups = {}
        for check in checks:
            for one in check.branches:
                ways, more = _paths(one.trail, MAX_BRANCHES)
                self.truncated = self.truncated or more
                for events in ways:
                    stage = self.stage(check, events)
                    group = groups.setdefault((id(check.cond), stage), {'stage': stage, 'branches': [], 'branches_left_out': 0})
                    if len(group['branches']) >= MAX_BRANCHES and one.result.status == 'holds':
                        group['branches_left_out'] += 1
                        self.truncated = True
                        continue
                    item = self.branch(check, one, events)
                    if item not in group['branches']:
                        group['branches'].append(item)
        return list(groups.values())


def _obligations(results):
    lines = {}
    for result in results:
        if result.line is not None and result.rule_text is None and not result.line.library:
            lines.setdefault(id(result.line), result.line)
    return list(lines.values())


def _file_names(line, filename):
    chapter = chapter_of(line)
    name = chapter.file if chapter else str(filename or '')
    return {name.casefold(), name.replace('\\', '/').rsplit('/', 1)[-1].casefold()}


def explain_proof(source, line, folder=None, name=None, read=None, *, prover='simplex', proof_model=None):
    """What `--explain-proof LINE` says, as data. LINE is a number, or CHAPTER.english:NUMBER."""
    from .compiler import prove_source
    asked = re.fullmatch(r'(?:(.*\D):)?([1-9]\d*)(?::[1-9]\d*)?', str(line))
    if asked is None:
        raise EnglishError(f'{A_PLACE}, not {line}. For a line of a chapter, write rules.english:10.')
    file, number = asked[1] or '', asked[2]
    results, _, compiler = prove_source(source, folder, name, read, prover=prover, proof_model=proof_model)
    obligations = _obligations(results)
    wanted = [one for one in obligations if int(one.number) == int(number)
              and (file.casefold() in _file_names(one, name) if file else chapter_of(one) is None)]
    base = {'format': FORMAT, 'format_version': FORMAT_VERSION, 'source_sha256': pin(source)}
    if not wanted:
        shell = Explainer(ExplainingVerifier(compiler, None), compiler, source, name)
        return {**base, 'found': False, 'asked': str(line), 'promises': [shell.place(one) for one in obligations]}
    target = wanted[0]
    verdicts = [one for one in results if one.line is target and one.rule_text is None]
    worst = next((one for status in ('fails', 'unknown') for one in verdicts if one.status == status), verdicts[0])
    verifier = ExplainingVerifier(compiler, target)
    with using_currencies(compiler.currencies):
        report = {**base, 'found': True, **_explained(verifier, compiler, source, name, target, worst, prover)}
    report['case'] = None
    if worst.status == 'fails' and not report['values_withheld']:
        same = [one for one in results if one.line is not None and one.line.text == target.text]
        report['case'] = collect(source, same[:next(at for at, one in enumerate(same) if one is worst) + 1], compiler,
                                 folder=folder, name=name)['cases'][-1]
    return report


def _explained(verifier, compiler, source, name, target, worst, prover):
    broken = None
    try:
        verifier.verify_program(compiler.main_steps_sym)
    except _CantTell as cant:
        broken = cant.reason
    explainer = Explainer(verifier, compiler, source, name)
    explainer.verdict = worst
    roots = [compiler.main_steps_sym]
    roots += [(shape.sym_body, shape.params) for _, proc in compiler.procs.every() for shape in proc.shapes]
    explainer.learn_names(roots)
    explainer.loop_lines = [line for node in _nodes(roots) if isinstance(node, SLoop)
                            for line in (node.inv_line, *(one for _, one in node.inv_clauses)) if line is not None]
    traced = [one for one in verifier.results if one.line is target and one.rule_text is None]
    statuses = {one.status for one in traced}
    agrees = bool(traced) and (worst.status in statuses or worst.status == 'unknown' and any(
        is_a_guess(one) or one_run_tells(compiler, one) for one in traced))
    unreachable = worst.status == 'holds' and 'never reached' in worst.message
    checks = explainer.grouped(verifier.checks) if agrees and not unreachable else []
    report = {
        'claim': explainer.place(target),
        'verdict': {'holds': 'holds', 'fails': 'does not hold', 'unknown': 'cannot tell'}[worst.status],
        'reachable': not unreachable,
        'message': WITHHELD if explainer.private and worst.status == 'fails' else worst.message,
        'hint': worst.hint,
        'counterexample': None if worst.status != 'fails' else WITHHELD if explainer.private else dict(worst.counterexample or {}),
        'checks': checks,
        'stopped_early': worst.status != 'holds' and bool(checks) and target.text.strip().casefold().startswith('by the end'),
        'ruled_out': [{**explainer.branch_place(line, number), 'outcome': 'yes' if truth else 'no'}
                      for line, number, truth, taken in verifier.ways.values() if not taken] if agrees else [],
        'assumptions': _assumptions(compiler, worst, explainer),
        'values_withheld': explainer.private,
    }
    if unreachable:
        report['evidence'] = 'no path reaches this sentence'
    elif report['checks']:
        report['evidence'] = 'branches followed by the built-in prover'
    else:
        report['evidence'] = 'verdict only'
        report['why_no_branches'] = _why_none(verifier, explainer, worst, agrees, prover, broken)
    if prover != 'simplex':
        report['also_checked_by'] = f'--prover {prover}, which gives a verdict and no branches'
    report['truncated'] = explainer.truncated
    return report


def _assumptions(compiler, result, explainer):
    found = []
    for name in sorted(result.assumptions):
        assumed = getattr(compiler, 'assumptions', {}).get(name)
        line = getattr(assumed, 'line', None)
        found.append({'name': name, 'source': explainer.place(line) if line is not None else None})
    return found


def _why_none(verifier, explainer, worst, agrees, prover, broken):
    if verifier.stopped is not None and worst.status == 'unknown':
        reason, line, _ = verifier.stopped
        found = {'reason': reason, 'cause': 'a limit of the prover' if LIMIT.search(reason)
                 else 'a sentence or value the prover cannot follow'}
        if line is not None:
            found['limited_by'] = explainer.place(line)
        return found
    if not agrees and prover != 'simplex':
        return {'reason': 'the chosen prover gave this verdict and recorded no branches', 'cause': 'the prover gives only a verdict'}
    return {'reason': broken or 'this kind of check records no branches', 'cause': 'the prover gives only a verdict'}


def _where(place, claim):
    return f'line {place["line"]}' if place['file'] == claim['file'] else f'{place["file"]}, line {place["line"]}'


def _facts(facts):
    return '; '.join(f'{fact["value"]} is {fact["known"]}' for fact in facts)


def _render_lost(lost, claim, pad):
    place = lost['stopped_by']
    lines = [f'{pad}It was still established just before {_where(place, claim)}: {place["sentence"]}',
             f'{pad}After that sentence it no longer is.']
    if lost['still_known']:
        lines.append(f'{pad}Still known: {_facts(lost["still_known"])}.')
    return lines


def _render_unresolved(found, claim, pad):
    lines = [f'{pad}Reason: {found["reason"]} ({found["cause"]}).']
    if 'limited_by' in found:
        place = found['limited_by']
        lines.append(f'{pad}It stops at {_where(place, claim)}: {place["sentence"]}')
    if 'lost_fact' in found:
        lines += _render_lost(found['lost_fact'], claim, pad)
    elif found.get('still_known'):
        lines.append(f'{pad}Known here: {_facts(found["still_known"])}.')
    return lines


def _render_branch(branch, claim):
    lines = []
    for item in branch['path']:
        if item['kind'] == 'left out':
            lines.append(f'    ({item["count"]} more steps)')
            continue
        text = f'    {_where(item, claim)}: {item["sentence"]}'
        if item['kind'] == 'decision':
            text += f' {item["outcome"]}'
        elif item['kind'] not in ('step', 'answer'):
            text += f' ({item["kind"]})'
        if item.get('needed'):
            text += '  [needed]'
        lines.append(text)
        if item.get('changes'):
            lines.append(f'      then {_facts(item["changes"])}')
    if branch.get('known') and 'unresolved' not in branch:
        lines.append(f'    Known here: {_facts(branch["known"])}.')
    if branch.get('because'):
        lines.append(f'    Because {branch["because"]}.')
    if branch.get('counterexample'):
        shown = branch['counterexample']
        shown = shown if isinstance(shown, str) else ', '.join(f'{name} is {value}' for name, value in shown.items())
        lines.append(f'    For example: {shown}.')
    if 'lost_fact' in branch:
        lines += _render_lost(branch['lost_fact'], claim, '    ')
    if 'unresolved' in branch:
        lines += _render_unresolved(branch['unresolved'], claim, '    ')
    return lines


def render(report):
    if not report['found']:
        lines = [f'There is no promise at {report["asked"]}.']
        lines += [f'  {place["file"]}:{place["line"]}: {place["sentence"]}' for place in report['promises']]
        return '\n'.join(lines + ([] if report['promises'] else ['This program makes no promises.']))
    claim = report['claim']
    lines = [f'Claim    {claim["sentence"]}', f'At       {claim["file"]}, line {claim["line"]}',
             f'Verdict  {report["verdict"]}{"" if report["reachable"] else ", because no path reaches it"}']
    if report['verdict'] != 'holds':
        lines.append(f'         {report["message"]}')
    for assumed in report['assumptions']:
        source = assumed['source']
        lines.append(f'Assumes  {source["sentence"] if source else assumed["name"]}'
                     + (f' ({_where(source, claim)})' if source else ''))
    for check in report['checks']:
        if check['stage']:
            lines += ['', check['stage'][0].upper() + check['stage'][1:] + ':']
        for number, branch in enumerate(check['branches'], 1):
            lines += ['', f'  Branch {number}: {branch["result"]}', *_render_branch(branch, claim)]
        if check['branches_left_out']:
            lines.append(f'  {check["branches_left_out"]} more branches that hold are not shown.')
    if report['case'] is not None:
        case = report['case']
        lines += ['', 'The case was run and it breaks this promise.' if case['status'] == 'reproduced'
                  else f'The case is {case["status"]}. {case["reason"]}']
    if report['stopped_early']:
        lines += ['', 'The prover stops at the first place where the claim is not settled, so later returns are not listed.']
    if report['ruled_out']:
        lines += ['', 'Never happens:']
        lines += [f'  {_where(place, claim)}: {place["sentence"]} {place["outcome"]}' for place in report['ruled_out']]
    if 'why_no_branches' in report:
        lines += ['', 'No branches were recorded.', *_render_unresolved(report['why_no_branches'], claim, '  ')]
    if 'also_checked_by' in report:
        lines += ['', f'Also checked by {report["also_checked_by"]}.']
    if report['truncated']:
        lines += ['', 'This explanation was cut short. The verdict was not.']
    return '\n'.join(lines)


def cli(source, line, folder, filename, *, as_json=False, prover='simplex', proof_model=None):
    try:
        report = explain_proof(source, line, folder, filename, prover=prover, proof_model=proof_model)
    except EnglishError as error:
        print('\n' + error.render(filename), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if as_json else render(report))
    return 0 if report['found'] and report['verdict'] == 'holds' else 1
