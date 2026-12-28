from __future__ import annotations

import copy
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class _SlotState:
    status: str
    born_line: object = None
    used_line: object = None


_DEFAULT_SKIP = frozenset({"proc", "line", "body", "sym_body", "compiler", "unit", "shapes"})


def _line_no(line):
    return getattr(line, "number", None)


def _fmt_line(line):
    num = _line_no(line)
    return f"line {num}" if num is not None else "an earlier line"


def _at_line(line):
    return f" on {_fmt_line(line)}" if _line_no(line) is not None else ""


def _join_names(items):
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


_walked_fields = {}


def _iter_nodes(root, skip_fields=_DEFAULT_SKIP):
    stack = [root]
    seen = set()
    while stack:
        value = stack.pop()
        if value is None:
            continue
        if isinstance(value, (tuple, list)):
            for item in reversed(value):
                stack.append(item)
            continue
        fields = getattr(value, "__dataclass_fields__", None)
        if not fields:
            continue
        ident = id(value)
        if ident in seen:
            continue
        seen.add(ident)
        yield value
        key = type(value), skip_fields
        if key not in _walked_fields:
            _walked_fields[key] = tuple(name for name in reversed(tuple(fields)) if name not in skip_fields)
        for name in _walked_fields[key]:
            stack.append(getattr(value, name))


def _type_contains_linear(compiler, type_, linear_types, _seen=None):
    from .compiler import (
        base, is_list, is_map, is_set, is_verb_type,
        item_type, map_types, set_item_type,
    )
    if not type_:
        return False
    plain = base(type_)
    if plain in linear_types:
        return True
    if is_verb_type(plain) or plain in compiler.contracts:
        return False
    if is_list(plain):
        return _type_contains_linear(compiler, item_type(plain), linear_types, _seen)
    if is_set(plain):
        return _type_contains_linear(compiler, set_item_type(plain), linear_types, _seen)
    if is_map(plain):
        kt, vt = map_types(plain)
        return (_type_contains_linear(compiler, kt, linear_types, _seen)
                or _type_contains_linear(compiler, vt, linear_types, _seen))
    seen = set() if _seen is None else _seen
    if plain in seen:
        return False
    seen = seen | {plain}
    if plain in compiler.kinds:
        kind = compiler.kinds[plain]
        if any(_type_contains_linear(compiler, ft, linear_types, seen) for ft in kind.fields.values()):
            return True
    if plain in getattr(compiler, "choice_sets", {}):
        cset = compiler.choice_sets[plain]
        for pfields in getattr(cset, "payloads", {}).values():
            if any(_type_contains_linear(compiler, ft, linear_types, seen) for ft in pfields.values()):
                return True
    return False


class LinearHandles:
    """Compile-time single-use ownership and definite use-after-remove checks."""

    def __init__(self, compiler):
        self.compiler = compiler
        self.records = set()
        self.consumers = {}
        self.consumers_by_header = {}

    def prepare_source(self, source, unit):
        lines = source.splitlines(keepends=True)
        transformed = []
        role_pattern = re.compile(r"\ban?\s+((?:(?!\ban?\s)[\w -])+?)\s*\(\s*consuming\s+([^()]+?)\s*\)", re.I)
        strip_pattern = re.compile(r"\(\s*consuming\s+([^()]+?)\s*\)", re.I)
        in_heading = False
        heading_start = 0
        heading_parts = []
        heading_roles = []
        for number, raw in enumerate(lines, 1):
            line = raw.rstrip("\r\n")
            ending = raw[len(line):]
            record = re.match(r"^(\s*)(A|An) (.+?) is a single[- ]use record with(.*)$", line, re.I)
            if record:
                self.records.add((unit, record.group(3).strip().lower()))
                line = f"{record.group(1)}{record.group(2)} {record.group(3)} is a record with{record.group(4)}"
            stripped = line.strip()
            if not in_heading and re.match(r"^\s*To\b", line, re.I):
                in_heading = True
                heading_start = number
                heading_parts = []
                heading_roles = []
            if in_heading:
                for match in role_pattern.finditer(line):
                    heading_roles.append(match.group(1).strip().lower())
                line = strip_pattern.sub(r"(\1)", line)
                heading_parts.append(line.strip())
                if stripped.endswith(":") or stripped.endswith("."):
                    if heading_roles:
                        roles = tuple(heading_roles)
                        self.consumers[(unit, heading_start)] = roles
                        joined = " ".join(" ".join(heading_parts).split()).casefold()
                        self.consumers_by_header[(unit, joined)] = roles
                    in_heading = False
                    heading_parts = []
                    heading_roles = []
            transformed.append(line + ending)
        return "".join(transformed)

    def _fail(self, message, line=None, *, hint=None, teach="fit", category=None):
        from .lexer import EnglishError
        raise EnglishError(message, line, hint=hint, stage="compile", teach=teach, category=category)

    def _linear_kinds(self):
        kinds = set()
        for unit, word in self.records:
            matches = [key for key, kind in self.compiler.kinds.items()
                       if kind.unit is unit and kind.word.lower() == word and kind.is_record]
            if len(matches) != 1:
                self._fail(
                    f'The single-use record "{word}" could not be matched to one record definition.',
                    hint="Define each single-use record once with \"A <name> is a single-use record with:\".",
                    teach="fit",
                )
            key = matches[0]
            self.compiler.kinds[key].linear = True
            kinds.add(key)
        if kinds:
            for kind in self.compiler.kinds.values():
                for field_type in kind.fields.values():
                    if _type_contains_linear(self.compiler, field_type, kinds):
                        if kind.name in kinds:
                            self._fail(
                                f'The single-use record "{kind.word}" cannot hold another single-use value in its fields.',
                                kind.line,
                                hint="Keep each single-use value in its own variable or role instead of nesting one inside another.",
                                teach="fit",
                            )
                        label = "record" if kind.is_record else "kind"
                        self._fail(
                            f'A single-use value cannot be stored inside the non-linear {label} "{kind.word}".',
                            kind.line,
                            hint="Keep single-use values in local variables and pass them directly to consuming verbs.",
                            teach="fit",
                        )
            for cset in getattr(self.compiler, "choice_sets", {}).values():
                for pfields in getattr(cset, "payloads", {}).values():
                    if any(_type_contains_linear(self.compiler, ft, kinds) for ft in pfields.values()):
                        self._fail(
                            f'A single-use value cannot be stored inside the choice "{cset.word}".',
                            cset.line,
                            hint="Keep single-use values in local variables instead of wrapping them in a choice.",
                            teach="fit",
                        )
        return kinds

    def _all_procs(self):
        return self.compiler._all_procs()

    def _all_workouts(self):
        return self.compiler._all_workouts()

    def _mark_consumers(self, procs, linear_types):
        by_line = self.consumers
        by_header = self.consumers_by_header
        for proc in procs:
            if proc.line is None:
                continue
            params_by_name = {param.name.lower(): param for param in proc.params}
            normalized = " ".join((proc.line.text or "").split()).casefold()
            roles = by_header.get((proc.line.unit, normalized))
            if not roles:
                roles = by_line.get((proc.line.unit, proc.line.number), ())
                if not params_by_name.keys() >= set(roles):
                    continue
            for role in roles:
                param = params_by_name.get(role)
                if param is None or param.type not in linear_types:
                    self._fail(
                        f'In "{proc.verb}", "consuming" can only mark a role whose type is a single-use record.',
                        proc.line,
                        hint='Declare the type with "is a single-use record with:", or remove "consuming" from the heading.',
                        teach="verb_roles",
                    )
                param.consuming = True

    @staticmethod
    def _proc_nodes(proc):
        if getattr(proc, "sym_body", None):
            return proc.sym_body
        if getattr(proc, "body", None) is None:
            return ()
        return tuple(getattr(step, "sym", None) for step in proc.body)

    @staticmethod
    def _vars(node):
        return {n.slot for n in _iter_nodes(node) if n.__class__.__name__ == "SVar"}

    @staticmethod
    def _held(node):
        """The variables whose own value this gives: reading a property of a record gives only the property."""
        nodes = tuple(_iter_nodes(node))
        read = {id(n.target) for n in nodes if n.__class__.__name__ == "SField"}
        return {n.slot for n in nodes if n.__class__.__name__ == "SVar" and id(n) not in read}

    def _delegated_consuming_slots(self, nodes, owned_slots):
        delegated = set()
        skip = _DEFAULT_SKIP - {"body", "sym_body"}
        for value in _iter_nodes(nodes, skip_fields=skip):
            if value.__class__.__name__ == "SCall":
                for param, arg in zip(value.proc.params, value.args):
                    if getattr(param, "consuming", False) and arg.__class__.__name__ == "SVar" and arg.slot in owned_slots:
                        delegated.add(arg.slot)
        return delegated

    def _has_inline_linear(self, expr, linear_types):
        for node in _iter_nodes(expr):
            cls = node.__class__.__name__
            if cls in ("SRecord", "SRecordCopy") and node.kind in linear_types:
                return True
            if cls == "SWorkout" and _type_contains_linear(self.compiler, getattr(node.workout, "type", None), linear_types):
                return True
            if cls == "SEachValue" and _type_contains_linear(self.compiler, node.type_, linear_types):
                return True
            if cls == "STagged" and _type_contains_linear(self.compiler, node.type_, linear_types):
                return True
        return False

    def _check_no_inline_linear(self, expr, linear_types, line):
        if expr is not None and self._has_inline_linear(expr, linear_types):
            self._fail(
                f'A single-use value created{_at_line(line)} must be consumed before leaving.',
                line,
                hint='Bind it with "Let <name> be ..." and pass it to a consuming verb.',
                teach="fit",
            )

    def validate(self, steps):
        procs = self._all_procs()
        linear_types = self._linear_kinds() if (self.records or self.consumers) else set()
        if self.consumers or self.consumers_by_header:
            self._mark_consumers(procs, linear_types)
        if linear_types:
            from ._examples import beginnings
            main_syms = tuple(getattr(step, "sym", None) for step in steps)
            global_linear = self._global_linear_slots(main_syms, linear_types)
            for proc in procs:
                if proc.body is not None:
                    self._check_proc_linear(proc, linear_types, global_linear)
            for workout in self._all_workouts():
                if workout.body is not None:
                    self._check_proc_linear(workout, linear_types, global_linear)
            for _, body_syms, rline in getattr(self.compiler, "reactions_sym", ()):
                self._check_reaction_linear(body_syms, linear_types, global_linear, rline)
            context = {"borrowed": set(), "owned": set(), "delegated": set(), "in_proc": False, "global_linear": set()}
            after = {tuple(map(id, main_syms)): self._walk_linear(main_syms, {}, linear_types, context, root=True)}
            for block in self.compiler.examples:
                for before in beginnings(self.compiler, block, main_syms):
                    key = tuple(map(id, before))
                    if key not in after:
                        after[key] = self._walk_linear(before, {}, linear_types, context, root=True)
                    self._walk_linear(tuple(getattr(step, "sym", None) for step in block.steps),
                                      {slot: copy.copy(held) for slot, held in (after[key] or {}).items()},
                                      linear_types, context, root=True)
        self._validate_removals(procs)

    def _global_linear_slots(self, main_syms, linear_types):
        slots = set()
        skip = _DEFAULT_SKIP - {"body", "sym_body"}
        for node in _iter_nodes(main_syms, skip_fields=skip):
            cls = node.__class__.__name__
            if cls == "SAssign" and node.target_kind == "var":
                if _type_contains_linear(self.compiler, node.val_type, linear_types):
                    slots.add(node.target)
            elif cls in ("SCall", "SIndirectCall") and node.ret_slot:
                if _type_contains_linear(self.compiler, node.ret_type, linear_types):
                    slots.add(node.ret_slot)
        return slots

    def _check_proc_linear(self, proc, linear_types, global_linear):
        state = {}
        borrowed = set()
        owned = set()
        for param in proc.params:
            if param.type in linear_types:
                slot = param.name
                state[slot] = _SlotState("live", born_line=proc.line)
                if getattr(param, "consuming", False):
                    owned.add(slot)
                else:
                    borrowed.add(slot)
        nodes = self._proc_nodes(proc)
        delegated = self._delegated_consuming_slots(nodes, owned)
        context = {
            "borrowed": borrowed,
            "owned": owned,
            "delegated": delegated,
            "in_proc": True,
            "global_linear": global_linear - set(state),
        }
        out = self._walk_linear(nodes, state, linear_types, context)
        if out is not None:
            self._require_closed(out, context, proc.line)

    def _check_reaction_linear(self, body_syms, linear_types, global_linear, line):
        context = {
            "borrowed": set(),
            "owned": set(),
            "delegated": set(),
            "in_proc": True,
            "global_linear": global_linear,
        }
        out = self._walk_linear(body_syms, {}, linear_types, context)
        if out is not None:
            self._require_closed(out, context, line)

    def _consumed_error(self, slot, used_line, at_line, extra=""):
        where = f" {extra}" if extra else ""
        used_part = f", because it was already consumed on {_fmt_line(used_line)}" if _line_no(used_line) is not None else ""
        self._fail(
            f'The single-use value "{slot}" is used after consumption{where}{_at_line(at_line)}{used_part}.',
            at_line,
            hint=f'Read any properties you need from "{slot}" before consuming it, and pass it to only one consuming verb.',
            teach="fit",
        )

    def _check_consumed_in(self, node, state, at_line, extra=""):
        for slot in sorted(self._vars(node)):
            info = state.get(slot)
            if info is not None and info.status == "consumed":
                self._consumed_error(slot, info.used_line, at_line, extra)

    def _check_global_linear_ref(self, node, context, at_line):
        global_linear = context.get("global_linear")
        if not global_linear:
            return
        hit = sorted(self._vars(node) & global_linear)
        if hit:
            self._fail(
                f'The single-use value "{hit[0]}" cannot be used inside a verb or reaction without passing it as a role{_at_line(at_line)}.',
                at_line,
                hint=f'Pass "{hit[0]}" directly as a role instead of reading or consuming it from an outer scope.',
                teach="fit",
            )

    def _check_no_escape_expr(self, expr, state, linear_types, line):
        live = sorted(slot for slot in self._held(expr) if slot in state and state[slot].status == "live")
        if not live:
            return
        cls = expr.__class__.__name__
        if cls == "SVar":
            self._fail(
                f'The single-use value "{live[0]}" cannot be copied into another variable{_at_line(line)}.',
                line,
                hint=f'Keep using "{live[0]}" directly, or pass it straight to a consuming verb.',
                teach="fit",
            )
        if cls in ("SListLit", "SSetLit", "SMapLit", "SRecord", "SRecordCopy", "SCollUpdate", "STagged"):
            self._fail(
                f'The single-use value "{live[0]}" cannot escape into a field, collection, or other value{_at_line(line)}.',
                line,
                hint="Hold a single-use value in its own local variable until a consuming verb takes it.",
                teach="fit",
            )
        if _type_contains_linear(self.compiler, getattr(expr, "type_", None), linear_types):
            self._fail(
                f'The single-use value "{live[0]}" cannot escape into a field, collection, or other value{_at_line(line)}.',
                line,
                hint="Hold a single-use value in its own local variable until a consuming verb takes it.",
                teach="fit",
            )

    def _bind_linear_result(self, slot, val_type, state, linear_types, context, line):
        existing = state.get(slot)
        if existing is not None and existing.status == "live":
            self._fail(
                f'The single-use value "{slot}" (created on {_fmt_line(existing.born_line)}) must be consumed before it is overwritten{_at_line(line)}.',
                line,
                hint=f'Consume "{slot}" first, or choose a different variable name.',
                teach="fit",
            )
        if _type_contains_linear(self.compiler, val_type, linear_types):
            if slot is None:
                self._fail(
                    f'The single-use value returned{_at_line(line)} must be consumed before leaving.',
                    line,
                    hint='Store the result with "and let <name> be the result." and pass it to a consuming verb.',
                    teach="fit",
                )
            if context.get("in_proc") and self.compiler.globals.find(slot) is not None:
                self._fail(
                    f'The single-use value "{slot}" cannot be stored in a global variable{_at_line(line)}.',
                    line,
                    hint="Keep single-use values in local variables and consume them before leaving.",
                    teach="fit",
                )
            if val_type not in linear_types:
                self._fail(
                    f'The single-use value "{slot}" cannot be stored in a field, collection, or optional variable{_at_line(line)}.',
                    line,
                    hint="Hold a single-use value directly in a variable of its own record type.",
                    teach="fit",
                )
            state[slot] = _SlotState("live", born_line=line)

    def _walk_linear(
        self,
        nodes,
        state,
        linear_types,
        context,
        root=False,
        loop=False,
        in_try=False,
        try_outer=None,
        early_exits=None,
        loop_stack=(),
    ):
        if nodes is None:
            return dict(state)
        if not isinstance(nodes, (tuple, list)):
            nodes = (nodes,)
        state = dict(state)
        loop_outer = loop_stack[-1][1] if loop_stack else None

        for node in nodes:
            if node is None:
                continue
            name = node.__class__.__name__
            line = getattr(node, "line", None)
            if name not in ("SSeq", "SJudgeScope", "SPaired", "SIf", "STry", "SLoop", "SAtomic", "SOpaque", "SSuppose", "SConsider", "SFind"):
                self._check_consumed_in(node, state, line)
                self._check_global_linear_ref(node, context, line)

            if name in ("SSeq", "SJudgeScope", "SPaired"):
                state = self._walk_linear(
                    node.steps, state, linear_types, context,
                    loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                )
                if state is None:
                    return None
                continue

            if name == "SAssign":
                if node.target_kind == "field":
                    self._check_no_escape_expr(node.expr, state, linear_types, line)
                    self._check_no_inline_linear(node.expr, linear_types, line)
                    continue
                self._check_no_escape_expr(node.expr, state, linear_types, line)
                if node.target_kind == "var":
                    if not _type_contains_linear(self.compiler, node.val_type, linear_types):
                        self._check_no_inline_linear(node.expr, linear_types, line)
                    self._bind_linear_result(node.target, node.val_type, state, linear_types, context, line)
                continue

            if name == "SCreate":
                for _, fexpr in getattr(node, "fields", ()):
                    self._check_consumed_in(fexpr, state, line)
                    self._check_no_inline_linear(fexpr, linear_types, line)
                    live = sorted(slot for slot in self._held(fexpr) if slot in state and state[slot].status == "live")
                    if live:
                        self._fail(
                            f'The single-use value "{live[0]}" cannot escape into a field, collection, or other value{_at_line(line)}.',
                            line,
                            hint="Keep single-use values in local variables instead of storing them on a thing.",
                            teach="fit",
                        )
                continue

            if name == "SCall":
                call_resources = set()
                for param, arg in zip(node.proc.params, node.args):
                    is_consuming = getattr(param, "consuming", False)
                    if arg.__class__.__name__ != "SVar":
                        self._check_consumed_in(arg, state, line)
                    resources = self._held(arg) & set(state)
                    if not resources:
                        if not is_consuming:
                            self._check_no_inline_linear(arg, linear_types, line)
                        elif self._has_inline_linear(arg, linear_types):
                            if in_try and getattr(node.proc, "actual_effects", {}):
                                self._fail(
                                    f'An effectful consumer cannot consume a single-use value inside "Try:"{_at_line(line)}, because its side effects cannot be rolled back if the block fails.',
                                    line,
                                    hint='Move the consuming call outside "Try:", or use a pure consumer inside "Try:".',
                                    teach="fit",
                                )
                        continue
                    if len(resources) != 1 or arg.__class__.__name__ != "SVar":
                        self._fail(
                            f'A single-use value must be passed directly to one typed role{_at_line(line)}.',
                            line,
                            hint="Pass the variable name by itself, not inside a larger phrase.",
                            teach="verb_roles",
                        )
                    slot = next(iter(resources))
                    if slot in call_resources:
                        self._fail(
                            f'The single-use value "{slot}" cannot fill two roles in the same call{_at_line(line)}.',
                            line,
                            hint=f'Pass "{slot}" for only one role in this sentence.',
                            teach="verb_roles",
                        )
                    info = state[slot]
                    if info.status == "consumed":
                        self._consumed_error(slot, info.used_line, line)
                    call_resources.add(slot)
                    if arg.type_ not in linear_types or param.type != arg.type_:
                        self._fail(
                            f'The single-use value "{slot}" does not match the role "{param.name}"{_at_line(line)}.',
                            line,
                            hint=f'Pass "{slot}" only to a role whose type is {arg.type_}.',
                            teach="fit",
                        )
                    if is_consuming:
                        if slot in context.get("borrowed", set()):
                            self._fail(
                                f'Borrowed single-use role "{slot}" cannot be passed to a consuming role{_at_line(line)}.',
                                line,
                                hint=f'Write "(consuming {arg.type_})" in the verb heading if this verb should consume "{slot}".',
                                teach="verb_roles",
                            )
                        if loop and (loop_outer is None or slot in loop_outer):
                            self._fail(
                                f'Loop cannot consume the outer single-use value "{slot}"{_at_line(line)} because the loop may run more than once.',
                                line,
                                hint=f'Create the single-use value inside the loop, or consume "{slot}" before or after the loop.',
                                teach="fit",
                            )
                        if in_try and getattr(node.proc, "actual_effects", {}):
                            self._fail(
                                f'An effectful consumer cannot consume "{slot}" inside "Try:"{_at_line(line)}, because its side effects cannot be rolled back if the block fails.',
                                line,
                                hint='Move the consuming call outside "Try:", or use a pure consumer inside "Try:".',
                                teach="fit",
                            )
                        if in_try and try_outer is not None and slot in try_outer:
                            tried = context.get("tried", '"Try:"')
                            why = (f'a later failure would roll back the block after "{slot}" was already used'
                                   if tried == '"Try:"' else
                                   f'the block is undone afterwards, and a used value can\'t be made unused')
                            self._fail(
                                f'"{slot}" can be used only once, so it cannot be consumed inside {tried}{_at_line(line)}: {why}.',
                                line,
                                hint=f'Consume "{slot}" after the {tried} block, or create a fresh single-use value inside it.',
                                teach="fit",
                            )
                        state[slot] = _SlotState("consumed", born_line=info.born_line, used_line=line)
                if node.ret_type is not None:
                    self._bind_linear_result(node.ret_slot, node.ret_type, state, linear_types, context, line)
                continue

            if name == "SIf":
                for condition, _ in node.branches:
                    self._check_consumed_in(condition, state, line, "in a condition")
                    self._check_global_linear_ref(condition, context, line)
                    self._check_no_inline_linear(condition, linear_types, line)
                outcomes = [
                    self._walk_linear(
                        branch, state, linear_types, context,
                        loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                    )
                    for _, branch in node.branches
                ]
                if node.else_steps:
                    outcomes.append(
                        self._walk_linear(
                            node.else_steps, state, linear_types, context,
                            loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                        )
                    )
                else:
                    outcomes.append(dict(state))
                state = self._join_linear(
                    outcomes,
                    "branch",
                    line,
                )
                if state is None:
                    return None
                continue

            if name == "STry":
                has_cleanup = bool(node.always_steps)
                has_retry = getattr(node, "retry_count_sym", None) is not None
                is_real_try = in_try or bool(node.handlers) or has_retry or not has_cleanup
                next_try_outer = try_outer if (in_try and try_outer is not None) else (
                    frozenset(state.keys()) if (bool(node.handlers) or has_retry) else None
                )
                body_loop = loop or has_retry
                body_loop_stack = loop_stack + ((id(node), frozenset(state.keys())),) if has_retry else loop_stack
                cleanup_context = dict(context)
                cleanup_context["cleanup"] = has_cleanup
                inner_exits = [] if has_cleanup else early_exits
                outcomes = [
                    self._walk_linear(
                        node.body, state, linear_types, cleanup_context,
                        loop=body_loop, in_try=is_real_try, try_outer=next_try_outer,
                        early_exits=inner_exits, loop_stack=body_loop_stack,
                    )
                ]
                outcomes.extend(
                    self._walk_linear(
                        fallback, state, linear_types, cleanup_context,
                        loop=loop, in_try=in_try, try_outer=try_outer,
                        early_exits=inner_exits, loop_stack=loop_stack,
                    )
                    for _, fallback in node.handlers
                )
                if not node.handlers and not has_cleanup:
                    outcomes.append(dict(state))
                branch_state = self._join_linear(
                    outcomes,
                    "try",
                    line,
                )
                if has_cleanup:
                    for exit_state, exit_line, exit_kind, exit_outer in inner_exits:
                        after_exit = self._walk_linear(
                            node.always_steps, exit_state, linear_types, context,
                            loop=loop, in_try=in_try, try_outer=try_outer,
                            early_exits=early_exits, loop_stack=loop_stack,
                        )
                        if after_exit is not None:
                            if early_exits is not None and context.get("cleanup"):
                                early_exits.append((after_exit, exit_line, exit_kind, exit_outer))
                            elif exit_kind == "loop_ctrl":
                                self._require_closed_loop_locals(after_exit, exit_outer, exit_line)
                            else:
                                self._require_closed(after_exit, context, exit_line)
                if branch_state is None:
                    return None
                state = self._walk_linear(
                    node.always_steps, branch_state, linear_types, context,
                    loop=loop, in_try=in_try, try_outer=try_outer,
                    early_exits=early_exits, loop_stack=loop_stack,
                )
                if state is None:
                    return None
                continue

            if name == "SLoop":
                self._check_consumed_in(node.cond, state, line, "in a loop condition")
                self._check_global_linear_ref(node.cond, context, line)
                self._check_no_inline_linear(node.cond, linear_types, line)
                outer_keys = frozenset(state.keys())
                next_loop_stack = loop_stack + ((getattr(node, "loop_id", None), outer_keys),)
                after = self._walk_linear(
                    node.body, state, linear_types, context,
                    loop=True, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=next_loop_stack,
                )
                if after is not None:
                    for slot in state:
                        cur = after.get(slot)
                        if cur is None or cur.status != state[slot].status:
                            used_at = cur.used_line if cur is not None else line
                            self._fail(
                                f'Loop cannot consume the outer single-use value "{slot}"{_at_line(used_at)} because the loop may run more than once.',
                                used_at or line,
                                hint=f'Create the single-use value inside the loop, or consume "{slot}" before or after the loop.',
                                teach="fit",
                            )
                    self._require_block_locals(after, set(state), "this loop", line, "fit")
                continue

            if name == "SSuppose":
                self._check_consumed_in(node.body, state, line)
                self._check_global_linear_ref(node.body, context, line)
                outer_keys = frozenset(state.keys())
                was_tried = context.get("tried", '"Try:"')
                context["tried"] = '"Suppose:"'
                after = self._walk_linear(
                    node.body, state, linear_types, context,
                    loop=loop, in_try=True, try_outer=outer_keys, early_exits=None, loop_stack=loop_stack,
                )
                context["tried"] = was_tried
                if after is not None:
                    self._require_block_locals(after, outer_keys, '"Suppose:"', line, "counterfactual")
                continue

            if name == "SConsider":
                for expr in (node.score_expr, node.provided_cond):
                    self._check_consumed_in(expr, state, line)
                    self._check_global_linear_ref(expr, context, line)
                    self._check_no_inline_linear(expr, linear_types, line)
                outer_keys = frozenset(state.keys())
                outcomes = []
                for branch_steps in node.branches:
                    out_branch = self._walk_linear(
                        branch_steps, state, linear_types, context,
                        loop=loop, in_try=True, try_outer=None, early_exits=None, loop_stack=loop_stack,
                    )
                    if out_branch is not None:
                        self._require_block_locals(out_branch, outer_keys, '"Consider these possibilities:"', line, "counterfactual")
                        outcomes.append({k: v for k, v in out_branch.items() if k in outer_keys})
                if node.has_none:
                    out_none = self._walk_linear(
                        node.none_body, state, linear_types, context,
                        loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                    )
                    if out_none is not None:
                        self._require_block_locals(out_none, outer_keys, '"If none fits:"', line, "counterfactual")
                        outcomes.append({k: v for k, v in out_none.items() if k in outer_keys})
                state = self._join_linear(outcomes, "branch", line)
                if state is None:
                    return None
                continue

            if name == "SFind":
                self._check_consumed_in(node.constraints, state, line)
                self._check_global_linear_ref(node.constraints, context, line)
                self._check_no_inline_linear(node.constraints, linear_types, line)
                if node.has_none:
                    outer_keys = frozenset(state.keys())
                    out_none = self._walk_linear(
                        node.none_body, state, linear_types, context,
                        loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                    )
                    if out_none is not None:
                        self._require_block_locals(out_none, outer_keys, '"If none exists:"', line, "fit")
                        out_none = {k: v for k, v in out_none.items() if k in outer_keys}
                    state = self._join_linear([dict(state), out_none], "branch", line)
                    if state is None:
                        return None
                continue

            if name == "SReturn":
                live_ret = sorted(slot for slot in self._held(node.expr) if slot in state and state[slot].status == "live")
                if live_ret:
                    self._fail(
                        f'The single-use value "{live_ret[0]}" cannot be returned from its block{_at_line(line)}.',
                        line,
                        hint=f'Consume "{live_ret[0]}" before answering, or construct the returned single-use record directly in "The answer is ...".',
                        teach="fit",
                    )
                if early_exits is not None and context.get("cleanup"):
                    early_exits.append((dict(state), line, "return", None))
                elif not context.get("cleanup"):
                    self._require_closed(state, context, line)
                return None

            if name == "SFail":
                if node.kind == "end":
                    self._require_closed(state, context, line)
                elif early_exits is not None and context.get("cleanup"):
                    early_exits.append((dict(state), line, "fail", None))
                elif not context.get("cleanup"):
                    self._require_closed(state, context, line)
                return None

            if name == "SLoopCtrl":
                if loop:
                    target_outer = loop_outer or frozenset()
                    target_id = getattr(node, "loop_id", None)
                    if target_id is not None:
                        for lid, l_outer in loop_stack:
                            if lid == target_id:
                                target_outer = l_outer
                                break
                    if early_exits is not None and context.get("cleanup"):
                        early_exits.append((dict(state), line, "loop_ctrl", target_outer))
                    else:
                        self._require_closed_loop_locals(state, target_outer, line)
                    return None
                if early_exits is not None and context.get("cleanup"):
                    early_exits.append((dict(state), line, "return", None))
                elif not context.get("cleanup"):
                    self._require_closed(state, context, line)
                return None

            if name == "SAtomic":
                state = self._walk_linear(
                    node.body, state, linear_types, context,
                    loop=loop, in_try=in_try, try_outer=try_outer, early_exits=early_exits, loop_stack=loop_stack,
                )
                if state is None:
                    return None
                continue

            if name == "SOpaque":
                self._check_opaque_strands_linear(node, state, linear_types, context, line)
                continue

            if name == "SIndirectCall":
                for arg in node.args:
                    self._check_no_inline_linear(arg, linear_types, line)
                live = [slot for slot, info in sorted(state.items()) if info.status == "live"]
                if live:
                    self._fail(
                        f'The single-use value "{live[0]}" cannot cross a strand boundary or indirect verb call{_at_line(line)}.',
                        line,
                        hint=f'Call a named consuming verb directly with "{live[0]}" instead of going through a verb variable.',
                        teach="verb_roles",
                    )
                if node.ret_type is not None:
                    self._bind_linear_result(node.ret_slot, node.ret_type, state, linear_types, context, line)
                continue

            self._check_no_inline_linear(node, linear_types, line)

        if root:
            self._require_closed(state, context)
        return state

    def _check_opaque_strands_linear(self, node, state, linear_types, context, line):
        strands = getattr(node, "exprs", ()) or ()
        reason = getattr(node, "reason", "") or ""
        self._check_consumed_in(node, state, line)
        self._check_global_linear_ref(node, context, line)
        if reason in ('"At the same time"', '"Whichever finishes first"') and strands:
            touched_by = {}
            for strand_node in strands:
                strand_line = getattr(strand_node, "line", None) or line
                self._check_consumed_in(strand_node, state, strand_line)
                for slot in sorted(self._vars(strand_node) & set(state)):
                    if state[slot].status == "live":
                        if slot in touched_by:
                            first_line = touched_by[slot]
                            self._fail(
                                f'The single-use value "{slot}" cannot cross a strand boundary on {_fmt_line(first_line)} and {_fmt_line(strand_line)}.',
                                strand_line,
                                hint=f'Use "{slot}" in only one strand, or consume it before starting concurrent work.',
                                teach="strands",
                            )
                        touched_by[slot] = strand_line
                isolated = self._walk_linear(
                    (strand_node,),
                    {},
                    linear_types,
                    {"borrowed": set(), "owned": set(), "delegated": set(), "in_proc": context.get("in_proc", False), "global_linear": set()},
                )
                if isolated is not None:
                    self._require_closed(isolated, {"borrowed": set(), "owned": set(), "delegated": set()}, strand_line)
        elif reason in ('"Supervise worker"', '"Supervise workers"') and strands:
            for strand_node in strands:
                strand_line = getattr(strand_node, "line", None) or line
                self._check_consumed_in(strand_node, state, strand_line)
                strand_out = self._walk_linear(
                    (strand_node,),
                    {},
                    linear_types,
                    {"borrowed": set(), "owned": set(), "delegated": set(), "in_proc": True, "global_linear": set()},
                    loop=True,
                    loop_stack=((id(strand_node), frozenset()),),
                )
                if strand_out is not None:
                    self._require_closed(strand_out, {"borrowed": set(), "owned": set(), "delegated": set()}, strand_line)
        elif reason in ('"Meanwhile"', '"For each ... at the same time"', '"Every"') and strands:
            is_repeating = reason != '"Meanwhile"'
            for strand_node in strands:
                strand_line = getattr(strand_node, "line", None) or line
                self._check_consumed_in(strand_node, state, strand_line)
            strand_out = self._walk_linear(
                strands,
                {},
                linear_types,
                {"borrowed": set(), "owned": set(), "delegated": set(), "in_proc": True, "global_linear": set()},
                loop=is_repeating,
                loop_stack=((id(node), frozenset()),) if is_repeating else (),
            )
            if strand_out is not None:
                self._require_closed(strand_out, {"borrowed": set(), "owned": set(), "delegated": set()}, line)
        live = [slot for slot, info in sorted(state.items()) if info.status == "live"]
        if live:
            self._fail(
                f'The single-use value "{live[0]}" cannot cross a strand boundary{_at_line(line)}.',
                line,
                hint=f'Consume "{live[0]}" before starting this block, or create and consume it inside the same strand.',
                teach="strands",
            )

    def _require_block_locals(self, state, outer_keys, block_label, line, teach):
        live = [slot for slot in sorted(set(state) - set(outer_keys)) if state[slot].status == "live"]
        if live:
            names = _join_names([f'"{slot}"' for slot in live])
            label = "value" if len(live) == 1 else "values"
            self._fail(
                f'The single-use {label} {names} created inside {block_label} must be consumed before leaving{_at_line(line)}.',
                line,
                hint=f'Pass each single-use value created inside {block_label} to a consuming verb before it ends.',
                teach=teach,
            )

    def _require_closed_loop_locals(self, state, loop_outer, line):
        live = [slot for slot, info in sorted(state.items()) if info.status == "live" and slot not in loop_outer]
        if live:
            names = _join_names([f'"{slot}"' for slot in live])
            self._fail(
                f'The single-use value{"s" if len(live) > 1 else ""} {names} created in this loop must be consumed before leaving{_at_line(line)}.',
                line,
                hint="Consume each loop-local single-use value before skipping or stopping the loop, or clean it up in \"Before leaving:\".",
                teach="fit",
            )

    def _require_closed(self, state, context, line=None):
        borrowed = context.get("borrowed", set())
        owned = context.get("owned", set())
        delegated = context.get("delegated", set())
        exempt = borrowed | (owned - delegated)
        live = [slot for slot, info in sorted(state.items()) if info.status == "live" and slot not in exempt]
        if live:
            details = []
            for slot in live:
                born = state[slot].born_line
                details.append(f'"{slot}" (from {_fmt_line(born)})' if _line_no(born) is not None else f'"{slot}"')
            label = "value" if len(live) == 1 else "values"
            self._fail(
                f'The single-use {label} {_join_names(details)} must be consumed before leaving{_at_line(line)}.',
                line,
                hint='Pass it to a verb with a consuming role before this block ends, or clean it up in a "Before leaving:" block.',
                teach="fit",
            )

    def _join_linear(self, outcomes, kind, line=None):
        live = [outcome for outcome in outcomes if outcome is not None]
        if not live:
            return None
        keys = sorted(set().union(*(set(item) for item in live)))
        joined = {}
        for slot in keys:
            statuses = {item[slot].status if slot in item else None for item in live}
            if len(statuses) > 1:
                consumed_lines = [
                    item[slot].used_line for item in live
                    if slot in item and item[slot].status == "consumed" and _line_no(item[slot].used_line) is not None
                ]
                when = f" on {_fmt_line(consumed_lines[0])}" if consumed_lines else ""
                if kind == "try":
                    self._fail(
                        f'The single-use value "{slot}" was consumed{when} on one path through "Try:", so it must have the same state after "Try:" and its failure handlers.',
                        line,
                        hint=f'Consume "{slot}" in every handler or move the consuming call outside "Try:".',
                        teach="fit",
                    )
                self._fail(
                    f'The single-use value "{slot}" was consumed{when} in one branch, so it must be consumed on every branch or on none.',
                    line,
                    hint=f'Consume "{slot}" in the other branch as well, or move the consuming call after the block.',
                    teach="fit",
                )
            first = live[0].get(slot)
            if first is not None:
                if first.status == "consumed":
                    used_line = next(
                        (item[slot].used_line for item in live if _line_no(item[slot].used_line) is not None),
                        first.used_line,
                    )
                    joined[slot] = _SlotState("consumed", born_line=first.born_line, used_line=used_line)
                else:
                    joined[slot] = first
        return joined

    def _is_entity_kind(self, type_name):
        if not type_name:
            return False
        from .compiler import base
        plain = base(type_name)
        kind = self.compiler.kinds.get(plain)
        return kind is not None and not kind.is_record

    def _has_any_remove(self, procs):
        return any(node.__class__.__name__ == "SRemove" for proc in procs if proc.body is not None
                   for node in self._every_node(proc))

    def _every_node(self, proc):
        """What the body of a verb is made of, walked once for all the checks of what it removes."""
        if id(proc) not in self.walked:
            skip = _DEFAULT_SKIP - {"body", "sym_body"}
            self.walked[id(proc)] = tuple(_iter_nodes(self._proc_nodes(proc), skip_fields=skip))
        return self.walked[id(proc)]

    def _validate_removals(self, procs):
        self.walked = {}
        if not self._has_any_remove(procs):
            return
        may_restore = self._compute_proc_restores(procs)
        uses_alive = self._compute_uses_alive(procs)
        always_removes = self._compute_always_removes(procs, may_restore, uses_alive)
        for proc in procs:
            if proc.body is not None:
                self._check_proc_removals(proc, always_removes, may_restore, uses_alive)

    def _compute_proc_restores(self, procs):
        may_restore = {id(proc): False for proc in procs}
        callees = {id(proc): set() for proc in procs}
        for proc in procs:
            if proc.body is None:
                continue
            pid = id(proc)
            for node in self._every_node(proc):
                cls = node.__class__.__name__
                if cls in ("SSnapshotRestore", "SUndoStep", "SPatchApply", "SIndirectCall"):
                    may_restore[pid] = True
                elif cls == "SCall":
                    callees[pid].add(id(node.proc))
        changed = True
        while changed:
            changed = False
            for proc in procs:
                pid = id(proc)
                for cid in callees[pid]:
                    if may_restore.get(cid) and not may_restore[pid]:
                        may_restore[pid] = True
                        changed = True
        return may_restore

    def _compute_uses_alive(self, procs):
        uses = {id(proc): set() for proc in procs}
        direct_call_edges = {id(proc): [] for proc in procs}
        for proc in procs:
            if proc.body is None:
                continue
            pid = id(proc)
            param_idx = {param.name: idx for idx, param in enumerate(proc.params) if self._is_entity_kind(param.type)}
            if not param_idx:
                continue
            for node in self._every_node(proc):
                cls = node.__class__.__name__
                if cls in ("SField", "SAdj", "SIsKind", "SSetAdj", "SRemove"):
                    target = getattr(node, "target", None)
                    if target is not None and target.__class__.__name__ == "SVar" and target.slot in param_idx:
                        uses[pid].add(param_idx[target.slot])
                elif cls == "SAssign" and node.target_kind == "field":
                    for part in (node.target, node.expr):
                        if part is not None and part.__class__.__name__ == "SVar" and part.slot in param_idx:
                            uses[pid].add(param_idx[part.slot])
                elif cls == "SAugAssign":
                    if node.target is not None and node.target.__class__.__name__ == "SVar" and node.target.slot in param_idx:
                        uses[pid].add(param_idx[node.target.slot])
                elif cls == "SCreate":
                    for _, fexpr in getattr(node, "fields", ()):
                        if fexpr is not None and fexpr.__class__.__name__ == "SVar" and fexpr.slot in param_idx:
                            uses[pid].add(param_idx[fexpr.slot])
                elif cls == "SCall":
                    for cidx, arg in enumerate(node.args):
                        if arg is not None and arg.__class__.__name__ == "SVar" and arg.slot in param_idx:
                            direct_call_edges[pid].append((param_idx[arg.slot], id(node.proc), cidx))
        changed = True
        while changed:
            changed = False
            for pid, edges in direct_call_edges.items():
                for caller_idx, callee_id, callee_idx in edges:
                    if callee_idx in uses.get(callee_id, ()) and caller_idx not in uses[pid]:
                        uses[pid].add(caller_idx)
                        changed = True
        return {pid: frozenset(idxs) for pid, idxs in uses.items()}

    def _compute_always_removes(self, procs, may_restore, uses_alive):
        summary = {id(proc): frozenset() for proc in procs}
        changed = True
        while changed:
            changed = False
            for proc in procs:
                if proc.body is None:
                    continue
                aliases = {}
                param_ids = {}
                for idx, param in enumerate(proc.params):
                    if self._is_entity_kind(param.type):
                        ident = ("param", idx)
                        aliases[param.name] = ident
                        param_ids[ident] = idx
                if not param_ids:
                    continue
                normal_exits = []
                out = self._walk_remove(
                    self._proc_nodes(proc),
                    (aliases, {}),
                    summary,
                    may_restore,
                    uses_alive,
                    check_errors=False,
                    return_exits=normal_exits,
                )
                if out is not None:
                    normal_exits.append(out)
                if not normal_exits:
                    new_set = frozenset()
                else:
                    common = set(param_ids)
                    for _, rem in normal_exits:
                        common &= set(rem)
                    new_set = frozenset(param_ids[ident] for ident in common)
                if new_set != summary[id(proc)]:
                    summary[id(proc)] = new_set
                    changed = True
        return summary

    def _check_proc_removals(self, proc, always_removes, may_restore, uses_alive):
        aliases = {}
        for idx, param in enumerate(proc.params):
            if self._is_entity_kind(param.type):
                aliases[param.name] = ("param", idx)
        self._walk_remove(
            self._proc_nodes(proc),
            (aliases, {}),
            always_removes,
            may_restore,
            uses_alive,
            check_errors=True,
        )

    def _resolve_entity(self, expr, aliases):
        if expr is None:
            return None, None
        cls = expr.__class__.__name__
        if cls == "SVar":
            if expr.slot in aliases:
                return aliases[expr.slot], getattr(expr, "name", None) or expr.slot
            if self._is_entity_kind(getattr(expr, "type_", None)):
                return ("var", expr.slot), getattr(expr, "name", None) or expr.slot
            return None, None
        if cls == "SConst" and self._is_entity_kind(getattr(expr, "type_", None)) and isinstance(expr.value, str):
            return ("thing", expr.value.casefold()), expr.value
        return None, None

    def _fail_removed(self, label, rem_info, use_line):
        rem_line, via_verb = rem_info
        via = f' by "{via_verb}"' if via_verb else ""
        self._fail(
            f'"{label}" was removed on {_fmt_line(rem_line)}{via} and cannot be used again{_at_line(use_line)}.',
            use_line,
            hint=f'Finish reading or changing "{label}" before removing it, or set it to another thing first.',
            teach="removed",
            category="meaning",
        )

    def _check_entity_alive(self, expr, aliases, removed, use_line):
        if not removed or expr is None:
            return
        ident, label = self._resolve_entity(expr, aliases)
        if ident is not None and ident in removed:
            self._fail_removed(label, removed[ident], use_line)

    def _check_removed_alive_ops(self, node, aliases, removed, use_line):
        if not removed or node is None:
            return
        for value in _iter_nodes(node):
            cls = value.__class__.__name__
            if cls in ("SField", "SAdj", "SIsKind"):
                self._check_entity_alive(value.target, aliases, removed, use_line)

    def _assigned_vars(self, nodes):
        skip = _DEFAULT_SKIP - {"body", "sym_body"}
        written = set()
        for value in _iter_nodes(nodes, skip_fields=skip):
            cls = value.__class__.__name__
            if cls == "SAssign" and value.target_kind == "var":
                written.add(value.target)
            elif cls == "SCreate" and value.slot:
                written.add(value.slot)
        return written

    def _join_remove_states(self, outcomes):
        live = [item for item in outcomes if item is not None]
        if not live:
            return None
        first_aliases, first_removed = live[0]
        joined_removed = {}
        for ident, info in first_removed.items():
            if all(ident in rem for _, rem in live[1:]):
                joined_removed[ident] = info
        joined_aliases = {}
        for slot, ident in first_aliases.items():
            if all(al.get(slot) == ident for al, _ in live[1:]):
                joined_aliases[slot] = ident
        return joined_aliases, joined_removed

    def _walk_remove(
        self,
        nodes,
        state,
        always_removes,
        may_restore,
        uses_alive,
        *,
        check_errors,
        return_exits=None,
        fresh_counter=None,
    ):
        if nodes is None:
            return dict(state[0]), dict(state[1])
        if not isinstance(nodes, (tuple, list)):
            nodes = (nodes,)
        if fresh_counter is None:
            fresh_counter = [0]
        aliases = dict(state[0])
        removed = dict(state[1])

        for node in nodes:
            if node is None:
                continue
            cls = node.__class__.__name__
            line = getattr(node, "line", None)

            if cls in ("SSeq", "SJudgeScope", "SPaired"):
                nxt = self._walk_remove(
                    node.steps, (aliases, removed), always_removes, may_restore, uses_alive,
                    check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                )
                if nxt is None:
                    return None
                aliases, removed = nxt
                continue

            if cls == "SRemove":
                if check_errors:
                    self._check_removed_alive_ops(node.target, aliases, removed, line)
                ident, label = self._resolve_entity(node.target, aliases)
                if ident is not None:
                    if check_errors and ident in removed:
                        self._fail_removed(label, removed[ident], line)
                    removed[ident] = (line, None)
                continue

            if cls == "SCreate":
                if check_errors:
                    for _, fexpr in getattr(node, "fields", ()):
                        self._check_entity_alive(fexpr, aliases, removed, line)
                        self._check_removed_alive_ops(fexpr, aliases, removed, line)
                if node.slot:
                    fresh_counter[0] += 1
                    aliases[node.slot] = ("fresh", fresh_counter[0])
                continue

            if cls in ("SSnapshotRestore", "SUndoStep", "SPatchApply"):
                removed.clear()
                continue

            if cls == "SAssign":
                if node.target_kind == "field":
                    if check_errors:
                        self._check_entity_alive(node.target, aliases, removed, line)
                        self._check_entity_alive(node.expr, aliases, removed, line)
                        self._check_removed_alive_ops(node.target, aliases, removed, line)
                        self._check_removed_alive_ops(node.expr, aliases, removed, line)
                    continue
                if node.target_kind == "var":
                    if check_errors:
                        self._check_removed_alive_ops(node.expr, aliases, removed, line)
                    ident, _ = self._resolve_entity(node.expr, aliases)
                    if ident is not None:
                        aliases[node.target] = ident
                    else:
                        if self._is_entity_kind(getattr(node, "val_type", None)):
                            fresh_counter[0] += 1
                            aliases[node.target] = ("fresh", fresh_counter[0])
                        else:
                            aliases.pop(node.target, None)
                    continue

            if cls == "SAugAssign":
                if check_errors:
                    self._check_entity_alive(node.target, aliases, removed, line)
                    self._check_removed_alive_ops(node.target, aliases, removed, line)
                    self._check_removed_alive_ops(node.expr, aliases, removed, line)
                continue

            if cls == "SSetAdj":
                if check_errors:
                    self._check_entity_alive(node.target, aliases, removed, line)
                    self._check_removed_alive_ops(node.target, aliases, removed, line)
                continue

            if cls == "SCall":
                callee_alive = uses_alive.get(id(node.proc), frozenset())
                if check_errors:
                    for idx, arg in enumerate(node.args):
                        self._check_removed_alive_ops(arg, aliases, removed, line)
                        if idx in callee_alive:
                            self._check_entity_alive(arg, aliases, removed, line)
                if may_restore.get(id(node.proc)):
                    removed.clear()
                callee_removes = always_removes.get(id(node.proc), frozenset())
                for idx in callee_removes:
                    if idx < len(node.args):
                        ident, _ = self._resolve_entity(node.args[idx], aliases)
                        if ident is not None:
                            removed[ident] = (line, node.proc.verb)
                if node.ret_slot:
                    if self._is_entity_kind(node.ret_type):
                        fresh_counter[0] += 1
                        aliases[node.ret_slot] = ("fresh", fresh_counter[0])
                    else:
                        aliases.pop(node.ret_slot, None)
                continue

            if cls == "SIndirectCall":
                if check_errors:
                    for arg in node.args:
                        self._check_removed_alive_ops(arg, aliases, removed, line)
                removed.clear()
                if node.ret_slot:
                    if self._is_entity_kind(node.ret_type):
                        fresh_counter[0] += 1
                        aliases[node.ret_slot] = ("fresh", fresh_counter[0])
                    else:
                        aliases.pop(node.ret_slot, None)
                continue

            if cls == "SIf":
                if check_errors:
                    for cond, _ in node.branches:
                        self._check_removed_alive_ops(cond, aliases, removed, line)
                outcomes = [
                    self._walk_remove(
                        branch, (aliases, removed), always_removes, may_restore, uses_alive,
                        check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                    )
                    for _, branch in node.branches
                ]
                if node.else_steps:
                    outcomes.append(
                        self._walk_remove(
                            node.else_steps, (aliases, removed), always_removes, may_restore, uses_alive,
                            check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                        )
                    )
                else:
                    outcomes.append((dict(aliases), dict(removed)))
                joined = self._join_remove_states(outcomes)
                if joined is None:
                    return None
                aliases, removed = joined
                continue

            if cls == "STry":
                caught_names = getattr(node, "caught_names", ()) or ()
                catches_removed = any(
                    names is None or "removed thing" in names or "removed" in names
                    for names in caught_names
                )
                inner_returns = [] if node.always_steps else return_exits
                outcomes = [
                    self._walk_remove(
                        node.body, (aliases, removed), always_removes, may_restore, uses_alive,
                        check_errors=check_errors and not catches_removed,
                        return_exits=inner_returns, fresh_counter=fresh_counter,
                    )
                ]
                for _, handler in node.handlers:
                    outcomes.append(
                        self._walk_remove(
                            handler, (aliases, removed), always_removes, may_restore, uses_alive,
                            check_errors=check_errors, return_exits=inner_returns, fresh_counter=fresh_counter,
                        )
                    )
                if not node.handlers:
                    outcomes.append((dict(aliases), dict(removed)))
                joined = self._join_remove_states(outcomes)
                if node.always_steps and inner_returns:
                    for ret_state in inner_returns:
                        after_ret = self._walk_remove(
                            node.always_steps, ret_state, always_removes, may_restore, uses_alive,
                            check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                        )
                        if after_ret is not None and return_exits is not None:
                            return_exits.append(after_ret)
                if joined is None:
                    return None
                aliases, removed = joined
                if node.always_steps:
                    nxt = self._walk_remove(
                        node.always_steps, (aliases, removed), always_removes, may_restore, uses_alive,
                        check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                    )
                    if nxt is None:
                        return None
                    aliases, removed = nxt
                continue

            if cls == "SLoop":
                if check_errors:
                    self._check_removed_alive_ops(node.cond, aliases, removed, line)
                reassigned = self._assigned_vars(node.body)
                body_aliases = {k: v for k, v in aliases.items() if k not in reassigned}
                self._walk_remove(
                    node.body, (body_aliases, removed), always_removes, may_restore, uses_alive,
                    check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                )
                aliases = body_aliases
                continue

            if cls == "SSuppose":
                self._walk_remove(
                    node.body, (aliases, removed), always_removes, may_restore, uses_alive,
                    check_errors=check_errors, return_exits=None, fresh_counter=fresh_counter,
                )
                continue

            if cls == "SConsider":
                if check_errors:
                    self._check_removed_alive_ops(node.score_expr, aliases, removed, line)
                    self._check_removed_alive_ops(node.provided_cond, aliases, removed, line)
                outcomes = [
                    self._walk_remove(
                        branch_steps, (aliases, removed), always_removes, may_restore, uses_alive,
                        check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                    )
                    for branch_steps in node.branches
                ]
                if node.has_none:
                    outcomes.append(
                        self._walk_remove(
                            node.none_body, (aliases, removed), always_removes, may_restore, uses_alive,
                            check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                        )
                    )
                joined = self._join_remove_states(outcomes)
                if joined is None:
                    return None
                aliases, removed = joined
                continue

            if cls == "SFind":
                if check_errors:
                    self._check_removed_alive_ops(node.constraints, aliases, removed, line)
                if node.has_none:
                    out_none = self._walk_remove(
                        node.none_body, (aliases, removed), always_removes, may_restore, uses_alive,
                        check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                    )
                    joined = self._join_remove_states([(dict(aliases), dict(removed)), out_none])
                    if joined is None:
                        return None
                    aliases, removed = joined
                continue

            if cls == "SReturn":
                if check_errors:
                    self._check_removed_alive_ops(node.expr, aliases, removed, line)
                if return_exits is not None:
                    return_exits.append((dict(aliases), dict(removed)))
                return None

            if cls in ("SFail", "SLoopCtrl"):
                return None

            if cls == "SAtomic":
                nxt = self._walk_remove(
                    node.body, (aliases, removed), always_removes, may_restore, uses_alive,
                    check_errors=check_errors, return_exits=return_exits, fresh_counter=fresh_counter,
                )
                if nxt is None:
                    return None
                aliases, removed = nxt
                continue

            if cls == "SOpaque":
                strands = getattr(node, "exprs", ()) or ()
                if strands:
                    for strand in strands:
                        self._walk_remove(
                            (strand,), (aliases, removed), always_removes, may_restore, uses_alive,
                            check_errors=check_errors, fresh_counter=fresh_counter,
                        )
                continue

            if check_errors:
                self._check_removed_alive_ops(node, aliases, removed, line)

        return aliases, removed
