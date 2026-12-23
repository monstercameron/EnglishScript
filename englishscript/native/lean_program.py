from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from ..prover import (SAbs, SAdj, SAssign, SBetween, SBin, SBool, SCall, SCmp, SCond, SConst, SCreate,
                      SFail, SField, SIf, SLoop, SMinMax, SNeg, SNoop, SNot, SPromise, SReturn, SSeq,
                      SSetAdj, SStrConcat, SVar, SWhether, SWorkout, detail_of)
from ..compiler import SOutput
from .ir import UnsupportedSemanticsError
from .lean import LeanNativeError

NUMERIC = ("number", "money", "percent")
SHOWN = {"number": "showNumber", "money": "showMoney", "percent": "showPercent"}
SIZE_LIMIT = 20_000
MEMORY_LIMIT = 4_000
STRICT = "| grind (splits := 5) (ematch := 4)"
STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


@dataclass(frozen=True)
class Check:
    number: int
    kind: str
    line: int
    text: str
    proved: bool = True


@dataclass(frozen=True)
class LeanProgramBuild:
    output: Path
    source: str
    checks: tuple[Check, ...]


def refuse(what, line=None):
    where = f" on line {line.number}" if getattr(line, "number", None) else ""
    raise UnsupportedSemanticsError(f"The Lean build doesn't support {what}{where} yet.")


def quoted(text):
    out = []
    for char in text:
        if char in '"\\':
            out.append("\\" + char)
        elif char == "\n":
            out.append("\\n")
        elif ord(char) < 32:
            out.append(f"\\x{ord(char):02x}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def rational(value):
    value = Fraction(value)
    if value.denominator == 1:
        return f"({value.numerator} : Rat)"
    return f"(({value.numerator} : Rat) / {value.denominator})"


def flat(steps):
    for step in steps:
        if step is None:
            refuse("a sentence that the compiler can't describe exactly")
        if type(step) is SSeq:
            yield from flat(step.steps)
        else:
            yield step


def leaves(steps):
    steps = tuple(flat(steps))
    if not steps:
        return False
    last = steps[-1]
    if isinstance(last, (SReturn, SFail)):
        return True
    return isinstance(last, SIf) and bool(last.else_steps) and leaves(last.else_steps) and all(
        leaves(body) for _, body in last.branches)


def returns(steps):
    for step in flat(steps):
        if isinstance(step, SReturn):
            return True
        if isinstance(step, SIf) and (returns(step.else_steps) or any(returns(body) for _, body in step.branches)):
            return True
    return False


def everyone(step):
    detail = detail_of(step)
    group = detail.get("group")
    return (step.source is None and step.cond is None and detail.get("position") is None and group is not None
            and not group["adjectives"] and not group["filters"] and group["link"] is None)


def assigned(steps):
    found = set()
    for step in flat(steps):
        if isinstance(step, SAssign) and step.target_kind == "var":
            found.add(step.target)
        elif isinstance(step, SCall) and step.ret_slot is not None:
            found.add(step.ret_slot)
        elif isinstance(step, SIf):
            for _, body in step.branches:
                found |= assigned(body)
            found |= assigned(step.else_steps)
        elif isinstance(step, SLoop):
            found |= assigned(step.body)
    return found


@dataclass
class Scope:
    world: str
    names: dict
    types: dict

    def copy(self):
        return Scope(self.world, dict(self.names), dict(self.types))


class LeanProgram:
    def __init__(self, program, source_name, unproved=frozenset()):
        self.program = program
        self.compiler = program.compiler
        self.source_name = Path(source_name).name
        self.unproved = unproved
        self.checks = []
        self.lines = []
        self.depth = 0
        self.count = 0
        self.things = {}
        self.kinds = []
        self.fields = {}
        self.rules = {}
        self.verbs = {}
        self.under_way = []
        self.answering = None

    def fresh(self, text):
        self.count += 1
        return f"{re.sub(r'[^a-z0-9]+', '_', str(text).lower()).strip('_') or 'v'}_{self.count}"

    def put(self, text):
        self.lines.append("  " * self.depth + text)
        if len(self.lines) > SIZE_LIMIT:
            refuse("a program with this many separate paths")

    def check(self, kind, line, text):
        number = len(self.checks)
        self.checks.append(Check(number, kind, getattr(line, "number", 0) or 0, text, number not in self.unproved))
        return self.checks[-1]

    def lean_type(self, type_):
        if type_ in NUMERIC:
            return "Rat"
        if type_ == "text" or type_ in self.compiler.choice_sets:
            return "String"
        if type_ in ("truth", "yes or no"):
            return "Bool"
        if type_ in self.kinds:
            return f"Fin {len(self.things[type_])}"
        return None

    def need_type(self, type_, line=None):
        found = self.lean_type(type_)
        if found is None:
            refuse(f"values of the type {str(type_).lstrip(chr(0))}", line)
        return found

    def generate(self):
        self.survey()
        steps = tuple(flat(getattr(step, "sym", None) for step in self.program.steps))
        first = next((i for i, step in enumerate(steps) if type(step) not in (SNoop, SCreate)), len(steps))
        for step in steps[first:]:
            if isinstance(step, SCreate):
                refuse("making a thing after the program has started working", step.line)
        self.describe_world(steps[:first])
        self.verb_text = []
        body = self.captured(lambda: self.main_body(steps[first:]))
        text = "\n".join([
            "", "namespace Program", "open EnglishScript", "", *self.world_text, "", *self.verb_text, *body, "",
            "end Program", "", "def main : IO UInt32 := EnglishScript.start Program.program", ""])
        return prelude() + text

    def captured(self, work):
        lines, depth, self.lines, self.depth = self.lines, self.depth, [], 0
        try:
            work()
            return self.lines
        finally:
            self.lines, self.depth = lines, depth

    def survey(self):
        compiler = self.compiler
        for name, what in (("reaction_effects", "reactions"), ("settled_effects", "reactions"),
                           ("keeper_effects", "values that are kept in step"), ("keepers_sym", "values that are kept in step"),
                           ("links", "linked values"), ("unique_rules", "rules that a value is unique"),
                           ("kept_things", "values that are kept in step"), ("asks", "questions"), ("timed", "time"),
                           ("assumptions", "assumptions"), ("formal_assumptions", "assumptions"),
                           ("libraries", "libraries"), ("has_revisions", "live revisions")):
            if getattr(compiler, name, None):
                refuse(what)
        if len(getattr(compiler, "chapters", ())) > 1:
            refuse("more than one chapter")
        self.rule_lines = set()
        for kind in compiler.kinds.values():
            if kind.name.startswith("\0"):
                continue
            if kind.is_record or kind.parent or kind.children:
                refuse(f"the kind {kind.word}, which is a record or has kinds of its own", kind.line)
            if kind.history_rules or kind.kept:
                refuse(f"what {kind.word} says about its history or kept values", kind.line)
            self.kinds.append(kind.name)
            self.things[kind.name] = []

    def describe_world(self, creates):
        for step in creates:
            if isinstance(step, SCreate):
                if step.kind not in self.kinds or not isinstance(step.thing_key, str) or step.slot is not None:
                    refuse("this way of making a thing", step.line)
                self.things[step.kind].append(step)
        text = self.world_text = []
        for name in self.kinds:
            kind = self.compiler.kinds[name]
            fields = self.fields[name] = {}
            for prop, type_ in kind.fields.items():
                if self.lean_type(type_) is not None:
                    fields[prop] = (self.fresh(prop), type_)
            for adjective in kind.adjectives.values():
                if adjective.stored:
                    fields["\0" + adjective.mark] = (self.fresh(adjective.mark), "truth")
            self.rules[name] = []
            record = self.record(name)
            text.append(f"structure {record} where")
            for lean, type_ in fields.values():
                text.append(f"  {lean} : {self.lean_type(type_)}")
            for rule in kind.rules:
                self.rule_lines.add(getattr(rule.line, "number", None))
                if rule.sym is None:
                    refuse(f'the rule "{rule.text}"', rule.line)
                lean = self.fresh("rule")
                used = set()
                shown = self.rule(name, rule, lambda prop: used.add(prop) or fields[prop][0])
                self.rules[name].append((lean, rule, used))
                text.append(f"  {lean} : {shown}")
            text.append("")
        text.append("structure World where")
        for name in self.kinds:
            text.append(f"  {self.table(name)} : Vector {self.record(name)} {len(self.things[name])}")
        text.append("")
        for name in self.kinds:
            names = ", ".join(quoted(step.display) for step in self.things[name])
            text.append(f"def {self.table(name)}_names : Vector String {len(self.things[name])} := #v[{names}]")
        text.append("")
        for name in self.kinds:
            for at, step in enumerate(self.things[name]):
                text += self.first_state(name, at, step)
        tables = ", ".join(f"{self.table(name)} := #v[" + ", ".join(
            f"{self.table(name)}_start_{at}" for at in range(len(self.things[name]))) + "]" for name in self.kinds)
        text.append(f"def beginning : World := {{ {tables} }}")

    def first_state(self, name, at, step):
        given = dict(step.fields)
        marks = set()
        for mark in step.adjs or ():
            if not isinstance(mark, str):
                refuse("this way of making a thing", step.line)
            marks.add(mark)
        out = [f"def {self.table(name)}_start_{at} : {self.record(name)} where"]
        values = {}
        for prop, (lean, type_) in self.fields[name].items():
            if prop.startswith("\0"):
                value = "true" if prop[1:] in marks else "false"
            elif isinstance(given.get(prop), SConst):
                value = self.constant(given[prop], step.line)
            else:
                refuse(f"a starting {prop} that isn't written out", step.line)
            values[prop] = value
            out.append(f"  {lean} := {value}")
        for lean, rule, _ in self.rules[name]:
            check = self.check("start", step.line, rule.text)
            if not check.proved:
                refuse(f'{step.display}, for which Lean can\'t show "{rule.text}"', step.line)
            out.append(f"  {lean} := by prove_check {check.number}")
        return out + [""]

    def record(self, name):
        return "Kind_" + re.sub(r"[^a-z0-9]+", "_", name.lower()) + f"_{self.kinds.index(name)}"

    def table(self, name):
        return "all_" + re.sub(r"[^a-z0-9]+", "_", name.lower()) + f"_{self.kinds.index(name)}"

    def rule(self, name, rule, read):
        return self.condition(rule.sym, Scope("", {}, {}), rule.line, guards=False,
                              own=(name, lambda prop: read(prop)))

    def field(self, target, prop, scope, line, own, guards):
        kind = getattr(target, "type_", None)
        if own is not None and isinstance(target, SVar) and target.slot == own[0]:
            if prop not in self.fields[own[0]]:
                refuse(f"a rule about {prop.lstrip(chr(0))}", line)
            return own[1](prop), self.fields[own[0]][prop][1]
        if kind not in self.kinds or prop not in self.fields[kind]:
            refuse(f"the property {prop.lstrip(chr(0))}", line)
        lean, type_ = self.fields[kind][prop]
        thing = self.value(target, scope, line, guards, own)
        return f"(look {scope.world}.{self.table(kind)} {thing}).{lean}", type_

    def constant(self, sym, line):
        if sym.type_ in NUMERIC:
            return rational(sym.value)
        if sym.type_ in self.kinds:
            for at, step in enumerate(self.things[sym.type_]):
                if step.thing_key == sym.value:
                    return f"({at} : Fin {len(self.things[sym.type_])})"
            refuse("a thing that hasn't been made", line)
        if isinstance(sym.value, bool):
            return "true" if sym.value else "false"
        if isinstance(sym.value, str) and self.lean_type(sym.type_) == "String":
            return quoted(sym.value)
        refuse(f"the value {sym.value}", line)

    def value(self, sym, scope, line, guards=True, own=None):
        def inner(part, allowed=guards):
            return self.value(part, scope, line, allowed, own)

        if isinstance(sym, SConst):
            return self.constant(sym, line)
        if isinstance(sym, SVar):
            if sym.slot not in scope.names:
                refuse(f"{sym.name}, which belongs to the program outside this verb,", line)
            return scope.names[sym.slot]
        if isinstance(sym, SField):
            return self.field(sym.target, sym.prop, scope, line, own, guards)[0]
        if isinstance(sym, SNeg) and sym.type_ in NUMERIC:
            return f"(-{inner(sym.inner)})"
        if isinstance(sym, SAbs) and sym.type_ in NUMERIC:
            return f"(absolute {inner(sym.inner)})"
        if isinstance(sym, SMinMax) and sym.type_ in NUMERIC and sym.op in ("min", "max"):
            pick = "smaller" if sym.op == "min" else "larger"
            return f"({pick} {inner(sym.left)} {inner(sym.right)})"
        if isinstance(sym, SBin) and sym.type_ in NUMERIC and sym.op in ("+", "-", "*", "/"):
            left, right = inner(sym.left), inner(sym.right)
            if sym.op == "/" and not (isinstance(sym.right, SConst) and sym.right.value != 0):
                self.divisor(right, line, guards)
            return f"({left} {sym.op} {right})"
        if isinstance(sym, SCond):
            test = self.condition(sym.cond, scope, line, guards, own)
            return f"(if {test} then {inner(sym.then_expr, False)} else {inner(sym.else_expr, False)})"
        if isinstance(sym, SWhether):
            return f"(decide {self.condition(sym.cond, scope, line, guards, own)})"
        if isinstance(sym, SStrConcat):
            return "(" + " ++ ".join(self.shown(part, type_, scope, line, guards) for part, type_ in sym.parts) + ")"
        if isinstance(sym, SWorkout):
            return self.worked_out(sym, scope, line, guards, own)
        if isinstance(sym, (SAdj, SCmp, SBetween, SBool, SNot)):
            return f"(decide {self.condition(sym, scope, line, guards, own)})"
        refuse("this calculation", line)

    def divisor(self, right, line, guards):
        if not guards:
            refuse("dividing by a value that could be zero here", line)
        check = self.check("zero", line, "I can't divide by zero.")
        if check.proved:
            self.put(f"have : {right} ≠ 0 := by prove_check {check.number}")
        else:
            message = self.message(line, quoted("I can't divide by zero."))
            held = self.fresh("held")
            self.put(f"let {held} : PLift ({right} ≠ 0) ← must_hold ({right} ≠ 0) (fun _ => {message})")
            self.put(f"have : {right} ≠ 0 := {held}.down")

    def worked_out(self, sym, scope, line, guards, own):
        workout = sym.workout
        body = tuple(flat(workout.sym_body or (None,)))
        if len(body) != 1 or not isinstance(body[0], SReturn) or workout in self.under_way:
            refuse(f"{workout.name}, which is worked out in several steps,", line)
        if getattr(workout, "pre_sym", None) is not None and not guards:
            refuse(f"{workout.name} here, because it works only in some cases,", line)
        inside = Scope(scope.world, {}, {})
        for param, arg in zip(workout.params, sym.args):
            inside.names[param.name] = self.value(arg, scope, line, guards, own)
            inside.types[param.name] = param.type
        self.under_way.append(workout)
        try:
            if getattr(workout, "pre_sym", None) is not None:
                self.precondition(workout, inside, line)
            return self.value(body[0].expr, inside, line, guards)
        finally:
            self.under_way.pop()

    def condition(self, sym, scope, line, guards=True, own=None):
        def number(part):
            return self.value(part, scope, line, guards, own)

        if isinstance(sym, SCmp):
            left, right = getattr(sym.left, "type_", None), getattr(sym.right, "type_", None)
            if sym.op in ("==", "!="):
                return f"({number(sym.left)} {'=' if sym.op == '==' else '≠'} {number(sym.right)})"
            if sym.op in ("<", "<=", ">", ">=") and left in NUMERIC and right in NUMERIC:
                return f"({number(sym.left)} {sym.op.replace('<=', '≤').replace('>=', '≥')} {number(sym.right)})"
            refuse("this comparison", line)
        if isinstance(sym, SBetween):
            return f"({number(sym.lo)} ≤ {number(sym.val)} ∧ {number(sym.val)} ≤ {number(sym.hi)})"
        if isinstance(sym, SNot):
            return f"(¬ {self.condition(sym.inner, scope, line, guards, own)})"
        if isinstance(sym, SBool) and sym.op in ("and", "or"):
            parts = [self.condition(part, scope, line, guards and at == 0, own) for at, part in enumerate(sym.parts)]
            return "(" + (" ∧ " if sym.op == "and" else " ∨ ").join(parts) + ")"
        if isinstance(sym, SAdj):
            return self.adjective(sym, scope, line, guards, own)
        if isinstance(sym, (SVar, SField, SConst, SWorkout, SWhether, SCond)):
            return f"({self.value(sym, scope, line, guards, own)} = true)"
        refuse("this condition", line)

    def adjective(self, sym, scope, line, guards, own):
        kind = self.compiler.kinds.get(sym.kind)
        adjective = kind.adjectives.get(sym.adj) if kind is not None else None
        if adjective is None or not adjective.stored:
            refuse(f"the adjective {sym.adj}, which is worked out,", line)
        if own is not None:
            refuse(f"a rule about being {sym.adj}", line)
        return f"({self.field(sym.target, chr(0) + adjective.mark, scope, line, own, guards)[0]} = true)"

    def shown(self, sym, type_, scope, line, guards=True):
        value = self.value(sym, scope, line, guards)
        if type_ in SHOWN:
            return f"{SHOWN[type_]} {value}"
        if type_ in self.kinds:
            return f"look {self.table(type_)}_names {value}"
        if self.lean_type(type_) == "String":
            return value
        if self.lean_type(type_) == "Bool":
            return f"(if {value} then \"yes\" else \"no\")"
        refuse(f"showing a {type_}", line)

    def message(self, line, text, hint=None):
        number = getattr(line, "number", 0) or 0
        said = quoted(line.text.strip()) if line is not None else '""'
        return f"stopped {quoted(self.source_name)} {number} {said} ({text}) ({hint or quoted('')})"

    def keep(self, name, type_, expression):
        lean = self.fresh(name)
        self.put(f"let ⟨{lean}, {lean}_is⟩ : {{ v : {self.need_type(type_)} // v = {expression} }} := ⟨_, rfl⟩")
        return lean

    def state_type(self, slots, scope):
        return " × ".join(["World"] + [self.need_type(scope.types[slot]) for slot in slots])

    def state(self, slots, scope):
        parts = [scope.world] + [scope.names[slot] for slot in slots]
        return parts[0] if len(parts) == 1 else "(" + ", ".join(parts) + ")"

    def open_state(self, state, slots, scope):
        scope.world = self.fresh("world")
        self.put(f"let {scope.world} : World := {state}{'.1' if slots else ''}")
        for at, slot in enumerate(slots):
            part = f"{state}{'.2' * (at + 1)}{'.1' if at + 1 < len(slots) else ''}"
            scope.names[slot] = self.keep(slot, scope.types[slot], part)

    def block(self, steps, scope, finish):
        steps = tuple(flat(steps))
        for at, step in enumerate(steps):
            if isinstance(step, SIf):
                return self.branching(step, steps[at + 1:], scope, finish)
            if isinstance(step, SReturn):
                return self.returning(step, scope)
            if isinstance(step, SFail):
                return self.failing(step, scope)
            self.statement(step, scope)
        finish(scope)

    def branching(self, step, rest, scope, finish):
        bodies = [body for _, body in step.branches] + [step.else_steps]
        falling = [body for body in bodies if not leaves(body)]
        if rest and len(falling) > 1 and not any(returns(body) for body in bodies):
            slots = sorted((slot for slot in set().union(*map(assigned, bodies)) if slot in scope.names), key=str)
            state = self.fresh("state")
            self.put(f"let {state} : {self.state_type(slots, scope)} ← show Run ({self.state_type(slots, scope)}) from do")
            self.depth += 1
            self.choices(step.line, step.branches, step.else_steps, (), scope,
                         lambda inner: self.put(f"return {self.state(slots, inner)}"))
            self.depth -= 1
            self.open_state(state, slots, scope)
            return self.block(rest, scope, finish)
        self.choices(step.line, step.branches, step.else_steps, rest, scope, finish)

    def choices(self, line, branches, otherwise, rest, scope, finish):
        if not branches:
            return self.block(tuple(otherwise) + (() if leaves(otherwise) else tuple(rest)), scope.copy(), finish)
        (cond, body), remaining = branches[0], branches[1:]
        test = self.condition(cond, scope, line)
        self.put(f"if {self.fresh('when')} : {test} then")
        self.depth += 1
        self.block(tuple(body) + (() if leaves(body) else tuple(rest)), scope.copy(), finish)
        self.depth -= 1
        self.put("else")
        self.depth += 1
        self.choices(line, remaining, otherwise, rest, scope, finish)
        self.depth -= 1

    def returning(self, step, scope):
        if self.answering is None:
            refuse("leaving from inside a loop", step.line)
        self.answering(step, scope)

    def failing(self, step, scope):
        if step.message is None:
            refuse("this kind of failure", step.line)
        text = self.value(step.message, scope, step.line)
        self.put(f"stop ({self.message(step.line, text)})")

    def statement(self, step, scope):
        line = getattr(step, "line", None)
        if isinstance(step, SAssign) and step.target_kind == "var":
            type_ = step.val_type or scope.types.get(step.target)
            scope.names[step.target] = self.keep(step.target, type_, self.value(step.expr, scope, line))
            scope.types[step.target] = type_
        elif isinstance(step, SAssign) and step.target_kind == "field":
            self.write(step, scope)
        elif isinstance(step, SSetAdj):
            self.mark(step, scope)
        elif isinstance(step, SOutput):
            if step.to_error or len(step.exprs) != 1:
                refuse("this way of saying something", line)
            self.put(f"IO.println ({self.shown(step.exprs[0], step.value_type, scope, line)})")
        elif isinstance(step, SCall):
            self.call(step, scope)
        elif isinstance(step, SLoop):
            self.loop(step, scope)
        elif isinstance(step, SPromise):
            self.promise(step, scope)
        elif isinstance(step, SNoop) and getattr(line, "number", None) in self.rule_lines:
            pass
        else:
            refuse("this sentence", line)

    def write(self, step, scope):
        target = step.target
        kind = getattr(target, "type_", None)
        if kind not in self.kinds or step.prop not in self.fields[kind]:
            refuse(f"changing {step.prop}", step.line)
        lean, type_ = self.fields[kind][step.prop]
        value = self.keep(step.prop, type_, self.value(step.expr, scope, step.line))
        thing = self.value(target, scope, step.line)
        before = f"(look {scope.world}.{self.table(kind)} {thing})"
        for name, rule, _ in self.rules[kind]:
            known = self.rule(kind, rule, lambda prop: f"{before}.{self.fields[kind][prop][0]}")
            self.put(f"have : {known} := {before}.{name}")
        kept = []
        for name, rule, used in self.rules[kind]:
            if step.prop not in used:
                continue
            check = self.check("rule", step.line, rule.text)
            if check.proved:
                kept.append(f"{name} := by prove_check {check.number}")
                continue
            must = self.rule(kind, rule, lambda prop: value if prop == step.prop
                             else f"{before}.{self.fields[kind][prop][0]}")
            shown = SHOWN.get(type_)
            hint = quoted("")
            if shown:
                hint = (f"{quoted('(')} ++ look {self.table(kind)}_names {thing} ++ {quoted(chr(39) + 's ' + step.prop + ' is ')}"
                        f" ++ {shown} {before}.{lean} ++ {quoted(' and would become ')} ++ {shown} {value} ++ {quoted('.)')}")
            broken = quoted(f'That would break a rule: "{rule.text}"')
            held = self.fresh("held")
            self.put(f"let {held} : PLift {must} ← must_hold {must} (fun _ => {self.message(step.line, broken, hint)})")
            kept.append(f"{name} := {held}.down")
        self.update(kind, thing, [f"{lean} := {value}"] + kept, scope)

    def update(self, kind, thing, changes, scope):
        table, world = self.table(kind), self.fresh("world")
        self.put(f"let {world} : World := {{ {scope.world} with {table} := store {scope.world}.{table} {thing} {{")
        self.depth += 2
        self.put(f"look {scope.world}.{table} {thing} with")
        for change in changes[:-1]:
            self.put("  " + change)
        self.put(f"  {changes[-1]} }} }}")
        self.depth -= 2
        scope.world = world

    def mark(self, step, scope):
        kind = getattr(step.target, "type_", None)
        adjective = self.compiler.kinds[kind].adjectives.get(step.adj) if kind in self.kinds else None
        if adjective is None or not adjective.stored:
            refuse(f"changing whether something is {step.adj}", step.line)
        lean = self.fields[kind]["\0" + adjective.mark][0]
        thing = self.value(step.target, scope, step.line)
        self.update(kind, thing, [f"{lean} := {'true' if step.value else 'false'}"], scope)

    def promise(self, step, scope):
        if step.assumptions:
            refuse("a promise that rests on an assumption", step.line)
        check = self.check("promise", step.line, step.text)
        if check.proved:
            self.put(f"have : {self.condition(step.cond, scope, step.line, guards=False)} := by prove_check {check.number}")

    def precondition(self, proc, inside, line):
        needed = self.condition(proc.pre_sym, inside, line, guards=False)
        check = self.check("needs", line, f"what {getattr(proc, 'verb', None) or proc.name} needs")
        held = self.fresh("needed")
        if check.proved:
            self.put(f"have {held} : {needed} := by prove_check {check.number}")
        else:
            text = quoted("This is used in a case it does not work for.")
            self.put(f"let {held} : PLift {needed} ← must_hold {needed} (fun _ => {self.message(line, text)})")
            return held + ".down"
        return held

    def call(self, step, scope):
        proc = step.proc
        if step.ret_target is not None:
            refuse("putting an answer straight into a property", step.line)
        name = self.verb(proc, step.line)
        inside = Scope(scope.world, {}, {})
        for param, arg in zip(proc.params, step.args):
            inside.names[param.name] = self.keep(param.name, param.type, self.value(arg, scope, step.line))
            inside.types[param.name] = param.type
        given = [inside.names[param.name] for param in proc.params]
        if proc.pre_sym is not None:
            given.append(self.precondition(proc, inside, step.line))
        used = " ".join([name, scope.world, *given])
        world = self.fresh("world")
        if proc.return_type is None:
            self.put(f"let {world} : World ← {used}")
        else:
            state = self.fresh("state")
            self.put(f"let {state} : World × {self.lean_type(proc.return_type)} ← {used}")
            self.put(f"let {world} : World := {state}.1")
            if step.ret_slot is not None:
                scope.names[step.ret_slot] = self.keep(step.ret_slot, proc.return_type, f"{state}.2")
                scope.types[step.ret_slot] = proc.return_type
        scope.world = world

    def verb(self, proc, line):
        if id(proc) in self.verbs:
            return self.verbs[id(proc)]
        if proc in self.under_way:
            refuse(f"{proc.verb}, which uses itself,", line)
        self.under_way.append(proc)
        outer, self.answering = self.answering, self.verb_answer(proc)
        try:
            lines = self.captured(lambda: self.verb_body(proc))
        finally:
            self.answering = outer
            self.under_way.pop()
        self.verb_text += lines + [""]
        return self.verbs[id(proc)]

    def verb_answer(self, proc):
        def answer(step, scope):
            if proc.return_type is None:
                self.put(f"return {scope.world}")
            else:
                self.put(f"return ({scope.world}, {self.value(step.expr, scope, step.line)})")
        return answer

    def verb_body(self, proc):
        name = self.fresh("verb_" + proc.verb)
        scope = Scope(self.fresh("world"), {}, {})
        given = [f"({scope.world} : World)"]
        for param in proc.params:
            lean = scope.names[param.name] = self.fresh(param.name)
            scope.types[param.name] = param.type
            given.append(f"({lean} : {self.need_type(param.type, proc.line)})")
        if proc.pre_sym is not None:
            needed = self.condition(proc.pre_sym, scope, proc.line, guards=False)
            given.append(f"({self.fresh('needed')} : {needed})")
        result = "World" if proc.return_type is None else f"(World × {self.need_type(proc.return_type, proc.line)})"
        self.put(f"def {name} {' '.join(given)} : Run {result} := do")
        self.depth += 1

        def finish(inner):
            if proc.return_type is not None:
                refuse(f"{proc.verb}, which can end without an answer,", proc.line)
            self.put(f"return {inner.world}")
        self.block(proc.sym_body, scope, finish)
        self.depth -= 1
        self.verbs[id(proc)] = name

    def loop(self, step, scope):
        slots = sorted((slot for slot in assigned(step.body) if slot in scope.names), key=str)
        inside = scope.copy()
        line = step.line
        kind = self.state_type(slots, scope)
        state, result = self.fresh("state"), self.fresh("state")
        rounds = f"fun ({state} : {kind})"
        test = None
        if step.kind == "repeat":
            count = self.value(step.count_expr, scope, line)
            times = self.fresh("times")
            message = self.message(line, f"{quoted('I can' + chr(39) + 't repeat something ')} ++ showNumber {count} ++ {quoted(' times.')}",
                                   quoted("Repeat takes a whole number that is not negative."))
            self.put(f"let {times} : Nat ← whole_times {count} (fun _ => {message})")
            self.put(f"let {result} : {kind} ← repeat_rounds {times} ({rounds} => do")
        elif step.kind == "each" and everyone(step) and step.item_slot is not None:
            thing = detail_of(step)["group"]["kind"]
            if thing not in self.kinds:
                refuse("this way of going through things", line)
            item = inside.names[step.item_slot] = self.fresh(step.item_slot)
            inside.types[step.item_slot] = thing
            size = len(self.things[thing])
            self.put(f"let {result} : {kind} ← each_round (List.finRange {size}) (fun ({item} : Fin {size}) ({state} : {kind}) => do")
        elif step.kind == "while":
            seen = scope.copy()
            seen.world = state + (".1" if slots else "")
            for at, slot in enumerate(slots):
                seen.names[slot] = f"{state}{'.2' * (at + 1)}{'.1' if at + 1 < len(slots) else ''}"
            test = self.condition(step.cond, seen, line, guards=False)
            going = self.fresh("going")
            self.put(f"let {result} : {kind} ← while_rounds ({rounds} => decide {test}) ({rounds} {going} => do")
        else:
            refuse("this loop", line)
        outer, self.answering = self.answering, None
        self.depth += 2
        if test is not None:
            self.put(f"have : {test} := of_decide_eq_true {going}")
        self.open_state(state, slots, inside)
        self.block(step.body, inside, lambda inner: self.put(f"return {self.state(slots, inner)}"))
        self.depth -= 2
        self.lines[-1] += f") {self.state(slots, scope)}"
        self.answering = outer
        self.open_state(result, slots, scope)

    def main_body(self, steps):
        self.answering = lambda step, scope: self.put("return ()")
        self.put("def program : Run Unit := do")
        self.depth += 1
        self.put("let world : World := beginning")
        self.block(steps, Scope("world", {}, {}), lambda scope: self.put("return ()"))


def lean_folder():
    package = Path(__file__).resolve().parents[1]
    for folder in (package / "_lean", package.parent / "lean"):
        if (folder / "Native.lean").is_file():
            return folder
    raise LeanNativeError("The Lean build needs the packaged file Native.lean.")


def prelude():
    return (lean_folder() / "Native.lean").read_text(encoding="utf-8")


def tool(name, chosen=None):
    found = shutil.which(chosen or name)
    if not found:
        raise LeanNativeError(f"I couldn't find {chosen or name}. Install Lean 4 to use the Lean build.")
    return found


def probing(source):
    return source.replace(STRICT, STRICT + ' | (trace "unproved"; sorry)', 1)


def replies(output):
    found = []
    for line in output.splitlines():
        try:
            found.append(json.loads(line))
        except ValueError:
            continue
    return found


def failed_checks(source, messages):
    lines = source.split("\n")
    failed = set()
    for message in messages:
        if message["data"].strip() == "unproved" or message["severity"] == "error":
            failed.update(map(int, re.findall(r"prove_check (\d+)", lines[message["pos"]["line"] - 1])))
    return failed


def emit_lean_program(program, source_name="program.english", unproved=frozenset()):
    writer = LeanProgram(program, source_name, unproved)
    return writer.generate(), tuple(writer.checks)


def build_lean_program(program, output, *, source_name="program.english", source_output=None, timeout=300):
    lean, lake = tool("lean"), tool("lake")
    output = Path(output).expanduser().resolve()
    unproved = set()
    with tempfile.TemporaryDirectory(prefix="englishscript-lean-") as folder:
        project = Path(folder)
        main = project / "Program.lean"

        def run(command):
            return subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=timeout, check=False)

        while True:
            source, checks = emit_lean_program(program, source_name, frozenset(unproved))
            main.write_text(probing(source) + "\n#print axioms Program.program\n", encoding="utf-8")
            result = run([lean, "-M", str(MEMORY_LIMIT), "-j", "2", "--json", "Program.lean"])
            messages = replies(result.stdout)
            failed = failed_checks(source, messages)
            if not failed:
                break
            unproved |= failed
        said = "\n".join(message["data"] for message in messages)
        if result.returncode:
            raise LeanNativeError("Lean refused the translated program.\n" + (said + "\n" + result.stderr).strip())
        found = re.search(r"depends on axioms: \[(.*?)\]", said, re.DOTALL)
        used = {name.strip() for name in found[1].split(",")} if found else set()
        if not used <= STANDARD_AXIOMS:
            raise LeanNativeError(f"Lean's proofs rest on more than its standard rules: {', '.join(sorted(used - STANDARD_AXIOMS))}.")
        main.write_text(source, encoding="utf-8")
        (project / "lakefile.lean").write_text(
            f'import Lake\nopen Lake DSL\npackage program where\n  moreLeanArgs := #["-M", "{MEMORY_LIMIT}", "-j", "2"]\nlean_exe built where\n  root := `Program\n', encoding="utf-8")
        result = run([lake, "build", "built"])
        if result.returncode:
            raise LeanNativeError((result.stdout + result.stderr).strip())
        built = project / ".lake" / "build" / "bin" / ("built.exe" if os.name == "nt" else "built")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built, output)
    if source_output is not None:
        Path(source_output).write_text(source, encoding="utf-8")
    return LeanProgramBuild(output, source, checks)


def render_checks(checks):
    named = {"rule": "rule check", "zero": "check for dividing by zero", "needs": "check of what a verb needs"}
    out = []
    counted = [check for check in checks if check.kind in named]
    left_out = [check for check in counted if check.proved]
    out.append(f"Lean proved {len(left_out)} of {len(counted)} checks. The program runs without the ones that are proved.")
    for check in counted:
        state = "left out, proved" if check.proved else "still checked while it runs"
        out.append(f"- Line {check.line}, {named[check.kind]}: {state}. {check.text}")
    again = [check for check in checks if check.kind == "promise" and not check.proved]
    for check in again:
        out.append(f"- Line {check.line}: the built-in prover showed this promise. Lean couldn't confirm it. {check.text}")
    return "\n".join(out)
