from __future__ import annotations

from dataclasses import dataclass, field

from ._contracts import authority_rules_for
from ._languages import remap_line_from_source_map
from ._walk import walk, walk_statements
from .compiler import compile_source, prove_source
from .lexer import chapter_of
from .prover import SBetween, SBin, SBool, SCall, SCmp, SCollUpdate, SField, SNot, SOpaque, SVar

_NUMERIC = ("number", "money", "percentage")
_LOWER = {">": True, ">=": True, "=": True, "<": False, "<=": False}


@dataclass(frozen=True, order=True)
class Write:
    scope: str
    kind: str
    name: str
    how: str


@dataclass
class Action:
    name: str
    sort: str
    shape: object
    file: str
    path: str
    line: int
    params: tuple
    writes: set = field(default_factory=set)
    direct: set = field(default_factory=set)
    calls: set = field(default_factory=set)
    unfollowed: bool = False


@dataclass
class Inventory:
    source: str
    folder: str
    name: str
    compiler: object
    results: list
    proved: set
    actions: list

    @property
    def kinds(self):
        return {key: kind for key, kind in self.compiler.kinds.items()
                if kind.unit is not None and not getattr(kind.line, "library", None) and key != "\0thing"}

    def globals(self):
        return {binding.slot: binding for binding in self.compiler.globals.names.values()
                if not binding.fixed and getattr(binding, "slot", None) is not None
                and binding.type.split(" ")[0] not in self.kinds}


def mine(item):
    line = getattr(item, "line", None)
    return getattr(item, "unit", None) is not None and line is not None and not line.library


def location(inventory_name, line):
    chapter = chapter_of(line)
    return chapter.file if chapter is not None else inventory_name


def source_path(compiler, line):
    chapter = chapter_of(line)
    return str(chapter.path) if chapter is not None else str(compiler.main.path or "")


def number_of(line):
    """The line's number in the file as it was written, which a rewritten form of the file may not keep."""
    return remap_line_from_source_map(line).number


def actions_of(compiler, name):
    found = []
    seen = set()
    shapes = [(shape.verb, "verb", shape) for _, proc in compiler.procs.every() for shape in proc.shapes]
    shapes += [(workout.name, "value", workout) for _, workout in compiler.workouts.every()]
    for label, sort, shape in shapes:
        if id(shape) in seen or not mine(shape):
            continue
        seen.add(id(shape))
        found.append(Action(label, sort, shape, location(name, shape.line), source_path(compiler, shape.line),
                            number_of(shape.line), tuple(shape.params)))
    return sorted(found, key=lambda a: (a.file, a.line, a.name))


def base_type(type_):
    return str(type_ or "").removesuffix("?")


def is_numeric(compiler, type_):
    plain = base_type(type_)
    if plain in _NUMERIC or plain in getattr(compiler, "currencies", {}) or plain == "whole number":
        return True
    refinement = getattr(compiler, "refinements", {}).get(plain)
    return bool(refinement) and is_numeric(compiler, refinement.base_type)


def zero(compiler, type_):
    plain = base_type(type_)
    if plain == "percentage":
        return "0%"
    if plain == "money" or plain == "USD":
        return "$0"
    if plain in getattr(compiler, "currencies", {}):
        return f"0 {plain}"
    return "0"


def _mentions(value, target):
    found = [False]

    def visit(node):
        if isinstance(node, SField) and node.prop == target:
            found[0] = True

    walk(value, visit)
    return found[0]


def _how(expr, prop):
    if isinstance(expr, SCollUpdate):
        return "append" if expr.op in ("list_add", "set_add") else "change"
    if isinstance(expr, SBin) and expr.op in ("+", "-"):
        left, right = expr.left, expr.right
        if (isinstance(left, SField) and left.prop == prop) or (isinstance(left, SVar) and left.slot == prop):
            return "increase" if expr.op == "+" else "decrease"
    return "set"


def _direct_writes(inventory, action):
    compiler = inventory.compiler
    globals_ = inventory.globals()
    names = {}

    def thing_kind(value):
        return base_type(getattr(value, "type_", "")) or "thing"

    def visit(node):
        kind = type(node).__name__
        if kind in ("SAssign", "SAugAssign"):
            expr = node.expr
            if node.target_kind == "field":
                owner = node.thing_kind or thing_kind(node.target)
                action.direct.add(Write("field", owner, node.prop, _how(expr, node.prop)))
            elif node.target in globals_:
                action.direct.add(Write("global", "", globals_[node.target].name, _how(expr, node.target)))
        elif kind == "SSetAdj":
            action.direct.add(Write("adjective", thing_kind(node.target), node.adj, "set" if node.value else "clear"))
        elif kind == "SRemove":
            action.direct.add(Write("thing", thing_kind(node.target), "", "remove"))
        elif kind == "SCreate":
            action.direct.add(Write("thing", node.kind, "", "create"))
        elif kind == "SMutate" and node.thing_kind and node.prop:
            action.direct.add(Write("field", node.thing_kind, node.prop, "set"))
        elif kind == "SRecord":
            action.direct.add(Write("record", node.kind, "", "create"))
        elif isinstance(node, SCall):
            action.calls.add(node.proc.verb)
        elif isinstance(node, SOpaque):
            action.unfollowed = True

    walk_statements(action.shape.sym_body, visit)
    seen = {(w.kind, w.name) for w in action.direct if w.scope == "field"}
    for owner, prop in sorted(getattr(action.shape, "written_fields_set", ()) or ()):
        if (owner, prop) not in seen and owner in compiler.kinds and prop in compiler.kinds[owner].fields:
            if not any(prop == other for _, other in seen):
                action.direct.add(Write("field", owner, prop, "set"))
    for slot in getattr(action.shape, "written_globals_set", ()) or ():
        if slot in globals_:
            names[slot] = globals_[slot].name
    for name in names.values():
        if not any(w.scope == "global" and w.name == name for w in action.direct):
            action.direct.add(Write("global", "", name, "set"))


def _close_over_calls(actions):
    by_name = {}
    for action in actions:
        by_name.setdefault(action.name, []).append(action)
    for action in actions:
        action.writes = set(action.direct)
    changed = True
    while changed:
        changed = False
        for action in actions:
            for callee in action.calls:
                for other in by_name.get(callee, ()):
                    extra = other.writes - action.writes
                    if extra:
                        action.writes |= extra
                        changed = True
                    if other.unfollowed and not action.unfollowed:
                        action.unfollowed = changed = True


def load(source, *, folder=None, name=None, read=None):
    display = name or "<program>"
    results, proved, compiler = prove_source(source, folder=folder, name=name, read=read)
    inventory = Inventory(source, folder, display, compiler, results, set(proved or ()), actions_of(compiler, display))
    for action in inventory.actions:
        _direct_writes(inventory, action)
    _close_over_calls(inventory.actions)
    return inventory


def outline(source, *, folder=None, name=None, read=None):
    program = compile_source(source, folder, name, read)
    display = name or "<program>"
    compiler = program.compiler
    inventory = Inventory(source, folder, display, compiler, [], set(getattr(compiler, "proved_rules", ()) or ()),
                          actions_of(compiler, display))
    for action in inventory.actions:
        _direct_writes(inventory, action)
    _close_over_calls(inventory.actions)
    return inventory


def rules_of(inventory, kind, prop):
    compiler = inventory.compiler
    found = []
    current = kind
    while current in compiler.kinds:
        record = compiler.kinds[current]
        found += [rule for rule in [*record.rules, *record.history_rules]
                  if rule.prop == prop or prop in (rule.props or ())]
        current = record.parent
    return found


def qualified(item):
    if getattr(item, "uses_real", False):
        return "checked approximately"
    if any(getattr(item, name, None) for name in ("assumptions", "declassifications", "adaptations",
                                                  "m9_assumptions")):
        return "proved under an assumption"
    return "proved"


def rule_status(inventory, rule):
    if any(r.rule_text == rule.text and r.status == "fails" for r in inventory.results):
        return "broken"
    if rule.text in inventory.proved:
        found = [r for r in inventory.results if r.rule_text == rule.text]
        marks = {qualified(item) for item in (rule, *found)}
        return next((mark for mark in ("checked approximately", "proved under an assumption") if mark in marks),
                    "proved")
    return "checked while running"


def _bounds(value, prop, positive, found):
    if isinstance(value, SNot):
        _bounds(value.inner, prop, not positive, found)
    elif isinstance(value, SBool):
        for part in value.parts:
            _bounds(part, prop, positive, found)
    elif isinstance(value, SBetween):
        if positive and _mentions(value.val, prop):
            found.add("lower")
            found.add("upper")
    elif isinstance(value, SCmp) and value.op in _LOWER:
        if _mentions(value.left, prop):
            flipped = False
        elif _mentions(value.right, prop):
            flipped = True
        else:
            return
        if value.op == "=":
            if positive:
                found.update(("lower", "upper"))
            return
        lower = _LOWER[value.op] != flipped
        found.add("lower" if lower == positive else "upper")


def bounded_below(inventory, kind, prop):
    compiler = inventory.compiler
    record = compiler.kinds.get(kind)
    if record is None:
        return False
    refinement = getattr(compiler, "refinements", {}).get(base_type(record.fields.get(prop)))
    if refinement is not None and refinement.bounds is not None:
        return True
    for rule in rules_of(inventory, kind, prop):
        sym = getattr(rule, "sym", None)
        found = set()
        _bounds(sym, prop, True, found)
        text = rule.text.casefold()
        if "lower" in found or "never less than" in text or "never negative" in text or "at least" in text:
            return True
    return False


def referenced_adjectives(action):
    found = set()

    def visit(node):
        if type(node).__name__ == "SAdj":
            found.add(node.adj)

    shape = action.shape
    walk((shape.sym_body, tuple(cond for cond, _ in getattr(shape, "pre_clauses", ()) or ())), visit)
    return found


def referenced_fields(action):
    found = set()
    shape = action.shape

    def visit(node):
        if isinstance(node, SField):
            found.add(node.prop)

    conditions = [cond for cond, _ in getattr(shape, "pre_clauses", ()) or ()]

    def statement(node):
        if type(node).__name__ == "SIf":
            conditions.extend(cond for cond, _ in node.branches)

    walk_statements(shape.sym_body, statement)
    walk(tuple(conditions), visit)
    return found


def constrained_params(action):
    found = set()
    shape = action.shape
    conditions = [cond for cond, _ in getattr(shape, "pre_clauses", ()) or ()]

    def statement(node):
        kind = type(node).__name__
        if kind == "SIf":
            conditions.extend(cond for cond, _ in node.branches)
        elif kind == "SPromise":
            conditions.append(node.cond)

    walk_statements(shape.sym_body, statement)

    def compare(node):
        if isinstance(node, (SCmp, SBetween)):
            walk(node, lambda inner: found.add(inner.slot) if isinstance(inner, SVar) else None)

    walk(tuple(conditions), compare)
    return found


def used_params(action):
    found = set()

    def visit(node):
        if type(node).__name__ in ("SAssign", "SAugAssign", "SCreate", "SCall", "SRecord"):
            walk(getattr(node, "expr", None) or getattr(node, "args", None) or getattr(node, "fields", None),
                 lambda inner: found.add(inner.slot) if isinstance(inner, SVar) else None)

    walk_statements(action.shape.sym_body, visit)
    return found


def authority(inventory, action):
    if action.sort != "verb":
        return ()
    return authority_rules_for(inventory.compiler, action.name)
