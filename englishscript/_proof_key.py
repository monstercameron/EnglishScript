"""A key for each part of a proof, made from everything that its verdict can depend on.

The key holds every attribute that the loaded proof code can name, so new proof code widens it by itself. What the
proof code reads from the compiler is listed in `WORLD`; `Watched` notices anything else. What can't be written into a
key makes the part unrepeatable, and it is proved again."""
from __future__ import annotations

import hashlib
import re
import sys
import types
from contextlib import contextmanager
from dataclasses import fields as dataclass_fields, is_dataclass
from datetime import date, datetime, time
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

_PLAIN = (str, int, float, bool, bytes, Fraction, Decimal, date, datetime, time, complex)
_NAME = re.compile(r"[A-Za-z_]\w*\Z")
_RUN_ONLY = {"Kind": {"components"}, "Proc": {"body"}, "Workout": {"body"}, "Rule": {"fn"},
             "HistoryRule": {"fn"}, "Prop": {"fn"}, "Adj": {"fn"}, "Refinement": {"check"},
             "Scope": {"parent", "shown", "own"}, "Unit": {"number"}}
_LINE = ("text", "library", "terminator", "question", "carried", "unit")
WORLD = frozenset((
    "assumptions", "authority_rules", "call_edges", "choice_sets", "contracts", "currencies", "fixed_syms",
    "globals", "group_loop_specs", "has_detached_work", "has_keeps_or_settled", "keep_and_settled_changes",
    "keepers_sym", "kind_lifecycles", "kinds", "lifecycles", "linked_kind_fields", "marks_made", "names",
    "nonlocal_reactions", "reaction_effects", "reactions_sym", "refinements", "settled_sym", "ui_promises",
    "undo_compensators", "undo_written", "unique_rules", "works_alongside",
))
ASKED = frozenset(("ancestors", "base_prim", "is_subkind", "refinement_ancestors", "set_off_by_program",
                   "with_reactions", "_proc_mutates_world"))


class Unrepeatable(Exception):
    """Part of what a verdict depends on can't be written into a key."""


def _code_of(value):
    value = getattr(value, "__func__", value)
    if isinstance(value, property):
        return [code for part in (value.fget, value.fset) if part for code in _code_of(part)]
    if isinstance(value, types.FunctionType):
        return [value]
    if isinstance(value, type):
        return [code for part in vars(value).values() for code in _code_of(part)
                if isinstance(part, (types.FunctionType, property, staticmethod, classmethod))]
    return []


def _said(code):
    """The names and the words that a piece of code, and the code inside it, can use."""
    names = {*code.co_names, *code.co_varnames}
    waiting = list(code.co_consts)
    while waiting:
        const = waiting.pop()
        if isinstance(const, types.CodeType):
            names |= _said(const)
        elif isinstance(const, str):
            if _NAME.match(const):
                names.add(const)
        elif isinstance(const, (tuple, frozenset)):
            waiting.extend(const)
    return names


class Watched:
    """The compiler as the proof code, and each method that it calls, sees it.

    It remembers what was read or changed beyond what the key holds."""

    def __init__(self, compiler, allowed):
        object.__setattr__(self, "_compiler", compiler)
        object.__setattr__(self, "_allowed", allowed)
        object.__setattr__(self, "_beyond", set())
        object.__setattr__(self, "_at_work", False)

    @contextmanager
    def at_work(self):
        """Watch while a part is proved. Between parts the prover only chooses what comes next."""
        object.__setattr__(self, "_at_work", True)
        try:
            yield
        finally:
            object.__setattr__(self, "_at_work", False)

    def __getattr__(self, name):
        if self._at_work and name not in self._allowed:
            self._beyond.add(name)
        found = getattr(type(self._compiler), name, None)
        if isinstance(found, types.FunctionType) and name not in vars(self._compiler):
            return types.MethodType(found, self)
        return getattr(self._compiler, name)

    def __setattr__(self, name, value):
        self._beyond.add(name)
        setattr(self._compiler, name, value)


def _readable_names(methods, compiler_class):
    """Every name that the proof code, or a method of the compiler that it calls, may read."""
    from . import prover

    package = __package__ + "."
    waiting = [code for value in vars(prover).values() if getattr(value, "__module__", None) == prover.__name__
               for code in _code_of(value)]
    waiting += [vars(compiler_class)[name] for name in methods]
    names, seen = set(), set()
    while waiting:
        function = waiting.pop()
        if function in seen:
            continue
        seen.add(function)
        said = _said(function.__code__)
        names |= said
        modules = [sys.modules[package + name] for name in said if package + name in sys.modules]
        for name in said:
            for found in (function.__globals__.get(name), *(getattr(module, name, None) for module in modules)):
                if (getattr(found, "__module__", None) or "").startswith(package) and found is not compiler_class:
                    waiting.extend(_code_of(found))
    return frozenset(names)


def _attributes(value):
    found = dict(getattr(value, "__dict__", ()))
    for kind in type(value).__mro__:
        slots = kind.__dict__.get("__slots__", ())
        for name in (slots,) if isinstance(slots, str) else slots:
            if hasattr(value, name):
                found[name] = getattr(value, name)
    return found


class Reading:
    """One pass over a part of the program. It remembers the lines and conditions it met, in order."""

    def __init__(self, keys):
        self.keys = keys
        self.digest = hashlib.sha256()
        self.places = {}
        self.met = []
        self.verbs = {}

    def say(self, *words):
        for word in words:
            data = word if isinstance(word, bytes) else str(word).encode("utf-8", "surrogatepass")
            self.digest.update(b"%d:" % len(data))
            self.digest.update(data)

    def read(self, root):
        waiting = [root]
        while waiting:
            value = waiting.pop()
            if value is None or isinstance(value, _PLAIN):
                self.say(type(value).__name__, repr(value))
                continue
            if isinstance(value, (set, frozenset)):
                self.say("set", len(value), *sorted(self.keys.apart(item, self) for item in value))
                continue
            place = self.places.get(id(value))
            if place is not None:
                self.say("again", place)
                continue
            self.places[id(value)] = len(self.met)
            self.met.append(value)
            waiting.extend(reversed(self._parts(value)))

    def _parts(self, value):
        kind = type(value)
        if isinstance(value, (list, tuple)):
            self.say(kind.__name__, len(value))
            return list(value)
        if isinstance(value, dict):
            self.say(kind.__name__, len(value))
            return [part for pair in value.items() for part in pair]
        known = self.keys.known.get(id(value))
        if known is not None:
            self.say("known", *known)
            if known[0] == "verb":
                self.verbs[id(value)] = value
            return []
        if kind.__name__ == "Line":
            self.say("line")
            return [getattr(value, name) for name in _LINE]
        if kind.__name__ == "View":
            self.say("view", len(value.all))
            return [value.all, [key for key in value]]
        if isinstance(value, Path) or isinstance(value, type):
            self.say(kind.__name__, str(value))
            return []
        if kind is object:
            self.say("mark")
            return []
        if isinstance(value, types.FunctionType):
            self.say("function", value.__module__, value.__qualname__)
            return [value.__defaults__, value.__kwdefaults__, [cell.cell_contents for cell in value.__closure__ or ()]]
        if not kind.__module__.startswith(__package__ + ".") or value is self.keys.compiler:
            raise Unrepeatable(kind.__name__)
        return self._own_parts(value, kind)

    def _own_parts(self, value, kind):
        skipped = _RUN_ONLY.get(kind.__name__, ())
        if (kind.__name__ == "Refinement" and value.base_type != "text" and value.check is not None
                and value.sym_fn is None):
            raise Unrepeatable(f"the test of {value.word}")
        self.say(*(f"{name} {bool(getattr(value, name, None))}" for name in sorted(skipped)))
        whole = is_dataclass(value) and kind.__module__ == __package__ + ".prover"
        names = {spec.name for spec in dataclass_fields(value)} if whole else ()
        found = [(name, part) for name, part in sorted(_attributes(value).items())
                 if (name in self.keys.names or name in names) and name not in skipped]
        self.say(kind.__module__, kind.__qualname__, len(found), *(name for name, _ in found))
        return [part for _, part in found]


class ProofKeys:
    """The keys of one compiled program."""

    def __init__(self, compiler, settings):
        self.compiler = compiler
        self.names = _readable_names(ASKED, type(compiler))
        self.allowed = WORLD | ASKED
        self.known = {}
        self.local = {}
        self.members = {}
        self._name_verbs()
        self._name_registered()
        self.settings = settings
        self.world, self.world_verbs = self._read_world()

    def _name_verbs(self):
        labels = {}
        verbs = [shape for _, proc in self.compiler.procs.every() for shape in proc.shapes]
        for verb in (*verbs, *(workout for _, workout in self.compiler.workouts.every())):
            if id(verb) in self.known:
                continue
            label = (type(verb).__name__, getattr(verb, "verb", None) or getattr(verb, "name", None),
                     getattr(verb.unit, "file", None), tuple((param.name, param.type) for param in verb.params))
            if label in labels:
                raise Unrepeatable("two verbs with one name")
            labels[label] = verb
            self.known[id(verb)] = ("verb", repr(label))

    def _name_registered(self):
        """What the whole program shares is read once, with the world, and is only named where it is used."""
        compiler = self.compiler
        self.shared = []
        for what, registry in (("kind", compiler.kinds), ("choices", compiler.choice_sets),
                               ("refinement", compiler.refinements)):
            for name, value in getattr(registry, "all", registry).items():
                for number, each in enumerate(value if isinstance(value, list) else [value]):
                    self.shared.append(((what, repr(name), number), each))
        for number, unit in enumerate(self._units()):
            self.shared.append((("file", unit.kind, repr(unit.name), repr(unit.file), number), unit))
        for slot, binding in compiler.globals.names.items():
            self.shared.append((("variable", repr(slot)), binding))
        for (label, value) in self.shared:
            self.known[id(value)] = label

    def _units(self):
        found, waiting = {}, [self.compiler.main]
        while waiting:
            unit = waiting.pop()
            if unit is not None and id(unit) not in found:
                found[id(unit)] = unit
                waiting.extend(sorted(unit.uses, key=lambda used: (used.kind, str(used.name), str(used.file))))
        return found.values()

    def _read_world(self):
        reading = Reading(self)
        shared = {id(value): self.known.pop(id(value)) for _, value in self.shared}
        self.known.update(shared)
        for label, value in self.shared:
            reading.say(*label)
            reading.met.append(value)
            for part in reading._own_parts(value, type(value)):
                reading.read(part)
        for name in sorted(WORLD):
            value = getattr(self.compiler, name, None)
            reading.say("compiler", name, hasattr(self.compiler, name))
            if name == "undo_compensators" and value:
                value = [(comp.params, comp.line, [getattr(step, "sym", None) for step in comp.body])
                         for comp in value.values()]
            reading.read(value)
        return reading.digest.hexdigest(), reading.verbs

    def apart(self, item, outer):
        """The digest of one member of a set, whose order says nothing."""
        kept = None if isinstance(item, _PLAIN) else self.members.get(id(item))
        if kept is None:
            reading = Reading(self)
            reading.read(item)
            kept = item, reading.verbs, reading.digest.hexdigest()
            if not isinstance(item, _PLAIN):
                self.members[id(item)] = kept
        outer.verbs.update(kept[1])
        return kept[2]

    def _verb(self, verb):
        if id(verb) not in self.local:
            reading = Reading(self)
            reading.say(*self.known[id(verb)])
            for part in reading._own_parts(verb, type(verb)):
                reading.read(part)
            self.local[id(verb)] = reading
        return self.local[id(verb)]

    def part(self, name, roots):
        """The key of one part of the proof, with what was met on the way, in an order that the key settles."""
        reading = Reading(self)
        reading.say(name)
        reading.read(roots)
        reached, waiting = {}, [*reading.verbs.values(), *self.world_verbs.values()]
        while waiting:
            verb = waiting.pop()
            if id(verb) not in reached:
                reached[id(verb)] = verb
                waiting.extend(self._verb(verb).verbs.values())
        met = list(reading.met)
        ordered = sorted(reached.values(), key=lambda verb: self.known[id(verb)])
        whole = hashlib.sha256("\n".join((
            *self.settings, self.world, reading.digest.hexdigest(),
            *(self._verb(verb).digest.hexdigest() for verb in ordered))).encode()).hexdigest()
        for verb in ordered:
            met.extend(self._verb(verb).met)
        return whole, met
