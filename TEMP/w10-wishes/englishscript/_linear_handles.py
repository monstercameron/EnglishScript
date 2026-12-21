import re


class LinearHandles:
    def __init__(self, compiler):
        self.compiler = compiler
        self.records = set()
        self.consumers = {}

    def prepare_source(self, source, unit):
        lines = source.splitlines(keepends=True)
        transformed = []
        for number, raw in enumerate(lines, 1):
            line = raw.rstrip("\r\n")
            ending = raw[len(line):]
            record = re.match(r"^(\s*)(A|An) (.+?) is a single-use record with(.*)$", line, re.I)
            if record:
                self.records.add((unit, record.group(3).strip().lower()))
                line = f"{record.group(1)}{record.group(2)} {record.group(3)} is a record with{record.group(4)}"
            if re.match(r"^\s*To\b", line, re.I):
                marked = []
                role_pattern = re.compile(r"\ba[n]?\s+([\w -]+?)\s*\(\s*consuming\s+([^()]+?)\s*\)", re.I)
                for match in role_pattern.finditer(line):
                    marked.append(match.group(1).strip().lower())
                line = re.sub(r"\(\s*consuming\s+([^()]+?)\s*\)", r"(\1)", line, flags=re.I)
                if marked:
                    self.consumers[(unit, number)] = tuple(marked)
            transformed.append(line + ending)
        return "".join(transformed)

    def _fail(self, message, line=None):
        from .lexer import EnglishError
        raise EnglishError(message, line, stage="compile")

    def _linear_kinds(self):
        kinds = set()
        for unit, word in self.records:
            matches = [key for key, kind in self.compiler.kinds.items()
                       if kind.unit is unit and kind.word.lower() == word and kind.is_record]
            if len(matches) != 1:
                self._fail(f'The single-use record "{word}" could not be resolved uniquely.')
            key = matches[0]
            self.compiler.kinds[key].linear = True
            kinds.add(key)
        for kind in self.compiler.kinds.values():
            for field_type in kind.fields.values():
                if field_type in kinds and kind.name not in kinds:
                    self._fail(f'A single-use value cannot be stored inside the non-linear record "{kind.word}".')
        return kinds

    def _all_procs(self):
        result = []
        for group in self.compiler.procs.values():
            result.extend(getattr(group, "shapes", ()) or ())
        return result

    def _mark_consumers(self, procs, linear_types):
        by_line = self.consumers
        for proc in procs:
            if proc.line is None:
                continue
            roles = by_line.get((proc.line.unit, proc.line.number), ())
            if not roles:
                continue
            params_by_name = {param.name.lower(): param for param in proc.params}
            for role in roles:
                param = params_by_name.get(role)
                if param is None or param.type not in linear_types:
                    self._fail(f'In "{proc.verb}", "consuming" must mark a role whose type is a single-use record.')
                param.consuming = True

    @staticmethod
    def _vars(node):
        found = set()
        seen = set()
        def walk(value):
            if value is None:
                return
            if value.__class__.__name__ == "SVar":
                found.add(value.slot)
                return
            if isinstance(value, (tuple, list)):
                for item in value:
                    walk(item)
                return
            fields = getattr(value, "__dataclass_fields__", None)
            if fields:
                if id(value) in seen:
                    return
                seen.add(id(value))
                for name in fields:
                    if name in ("proc", "line", "body", "sym_body", "compiler", "unit", "shapes"):
                        continue
                    walk(getattr(value, name))
        walk(node)
        return found

    def validate(self, steps):
        linear_types = self._linear_kinds()
        procs = self._all_procs()
        self._mark_consumers(procs, linear_types)
        if not linear_types:
            return
        for proc in procs:
            if proc.body is not None:
                self._check_proc(proc, linear_types)
        self._walk(tuple(getattr(step, "sym", None) for step in steps), {}, linear_types, {}, root=True)

    def _check_proc(self, proc, linear_types):
        state = {}
        borrowed = set()
        owned = set()
        for param in proc.params:
            if param.type in linear_types:
                slot = param.name
                state[slot] = "live"
                if getattr(param, "consuming", False):
                    owned.add(slot)
                else:
                    borrowed.add(slot)
        out = self._walk(proc.sym_body or tuple(getattr(step, "sym", None) for step in proc.body),
                         state, linear_types, {"borrowed": borrowed, "owned": owned, "in_proc": True})
        locals_left = [slot for slot, status in out.items()
                       if status == "live" and slot not in borrowed and slot not in owned]
        if locals_left:
            self._fail(f'Procedure "{proc.verb}" can leave single-use value(s) unconsumed: {", ".join(locals_left)}.')

    def _walk(self, nodes, state, linear_types, context, root=False, loop=False, in_try=False):
        if nodes is None:
            return dict(state)
        if not isinstance(nodes, (tuple, list)):
            nodes = (nodes,)
        state = dict(state)
        for node in nodes:
            if node is None:
                continue
            name = node.__class__.__name__
            if name not in ("SSeq", "SJudgeScope", "SIf", "STry", "SLoop", "SAtomic"):
                used = self._vars(node) & {slot for slot, status in state.items() if status == "consumed"}
                if used:
                    self._fail(f'Single-use value "{next(iter(used))}" is used after consumption.', getattr(node, "line", None))
            if name in ("SSeq", "SJudgeScope"):
                state = self._walk(node.steps, state, linear_types, context, loop=loop, in_try=in_try)
                continue
            if name == "SAssign":
                rhs_vars = self._vars(node.expr)
                live = rhs_vars & {slot for slot, status in state.items() if status == "live"}
                if live:
                    if node.expr.__class__.__name__ == "SVar" and node.target_kind == "var":
                        self._fail(f'Single-use value "{next(iter(live))}" cannot be copied into another binding.', node.line)
                    if node.expr.__class__.__name__ in ("SListLit", "SSetLit", "SMapLit", "SRecord", "SRecordCopy"):
                        self._fail("A single-use value cannot escape into a field, collection, or computed value.", node.line)
                    if getattr(node.expr, "type_", None) in linear_types:
                        self._fail("A single-use value cannot be returned from a field or computed value.", node.line)
                if node.target_kind == "var" and node.val_type in linear_types:
                    slot = node.target
                    if context.get("in_proc") and self.compiler.globals.find(slot) is not None:
                        self._fail(f'Single-use value "{slot}" cannot escape into a global binding.', node.line)
                    if slot in state:
                        self._fail(f'Single-use binding "{slot}" is already live.', node.line)
                    state[slot] = "live"
                continue
            if name == "SCall":
                call_resources = set()
                for param, arg in zip(node.proc.params, node.args):
                    args = self._vars(arg)
                    resources = args & set(state)
                    if not resources:
                        continue
                    if len(resources) != 1 or arg.__class__.__name__ != "SVar":
                        self._fail("A single-use argument must be passed directly to one typed role.", node.line)
                    slot = next(iter(resources))
                    if slot in call_resources:
                        self._fail(f'Single-use value "{slot}" cannot fill two roles in one call.', node.line)
                    if state[slot] == "consumed":
                        self._fail(f'Single-use value "{slot}" is used after consumption.', node.line)
                    call_resources.add(slot)
                    if arg.type_ not in linear_types or param.type != arg.type_:
                        self._fail("A single-use value cannot be passed to a role of another type.", node.line)
                    if getattr(param, "consuming", False):
                        if slot in context.get("borrowed", set()):
                            self._fail(f'Borrowed single-use role "{slot}" cannot be passed to a consuming role.', node.line)
                        if loop:
                            self._fail(f'Loop cannot consume outer single-use value "{slot}".', node.line)
                        if in_try and getattr(node.proc, "actual_effects", {}):
                            self._fail(f'An effectful consumer cannot consume "{slot}" inside "Try:".', node.line)
                        state[slot] = "consumed"
                continue
            if name == "SIf":
                consumed = {slot for slot, status in state.items() if status == "consumed"}
                if any(self._vars(condition) & consumed for condition, _ in node.branches):
                    self._fail("A single-use value is used after consumption in a condition.", node.line)
                outcomes = [self._walk(branch, state, linear_types, context, loop=loop, in_try=in_try)
                            for _, branch in node.branches]
                if node.else_steps:
                    outcomes.append(self._walk(node.else_steps, state, linear_types, context, loop=loop, in_try=in_try))
                else:
                    outcomes.append(dict(state))
                state = self._join(outcomes, "A single-use value must be consumed on every branch, or on none of them.", node.line)
                continue
            if name == "STry":
                cleanup_context = dict(context)
                cleanup_context["cleanup"] = bool(node.always_steps)
                outcomes = [self._walk(node.body, state, linear_types, cleanup_context, loop=loop, in_try=True)]
                outcomes.extend(self._walk(fallback, state, linear_types, cleanup_context, loop=loop, in_try=True)
                                for _, fallback in node.handlers)
                if not node.handlers:
                    outcomes.append(dict(state))
                branch_state = self._join(outcomes, 'A single-use value must have the same ownership state after "Try:" and its failure handlers.', node.line)
                state = self._walk(node.always_steps, branch_state, linear_types, context, loop=loop, in_try=in_try)
                continue
            if name == "SLoop":
                if self._vars(node.cond) & {slot for slot, status in state.items() if status == "consumed"}:
                    self._fail("A single-use value is used after consumption in a loop condition.", node.line)
                after = self._walk(node.body, state, linear_types, context, loop=True, in_try=in_try)
                for slot in state:
                    if after.get(slot) != state[slot]:
                        self._fail(f'Loop cannot consume outer single-use value "{slot}".', node.line)
                locals_left = [slot for slot in set(after) - set(state) if after[slot] == "live"]
                if locals_left:
                    self._fail("A loop must consume each single-use value it creates in the same iteration.", node.line)
                continue
            if name == "SReturn":
                if self._vars(node.expr) & {slot for slot, status in state.items() if status == "live"}:
                    self._fail("A single-use value cannot be returned or escape its local scope.", node.line)
                if not context.get("cleanup"):
                    self._require_closed(state, context, node.line)
                return None
            if name == "SFail":
                if node.kind == "end" and context.get("cleanup"):
                    self._require_closed(state, context, node.line)
                elif not context.get("cleanup"):
                    self._require_closed(state, context, node.line)
                return None
            if name == "SLoopCtrl":
                if loop:
                    return state
                if not context.get("cleanup"):
                    self._require_closed(state, context, node.line)
                return None
            if name == "STry" or name == "SAtomic":
                body = node.body
                state = self._walk(body, state, linear_types, context, loop=loop, in_try=in_try)
                continue
            if name in ("SOpaque", "SIndirectCall", "SMeanwhile"):
                if any(status == "live" for status in state.values()):
                    self._fail("A linear value cannot cross an opaque operation or strand boundary; use a direct consuming role.", getattr(node, "line", None))
                continue
        if root:
            self._require_closed(state, context)
        return state

    def _require_closed(self, state, context, line=None):
        allowed = context.get("borrowed", set()) | context.get("owned", set())
        live = [slot for slot, status in state.items() if status == "live" and slot not in allowed]
        if live:
            self._fail("Single-use value(s) must be consumed before leaving: " + ", ".join(live) + ".", line)

    def _join(self, outcomes, message, line=None):
        live = [outcome for outcome in outcomes if outcome is not None]
        if not live:
            return {}
        keys = set().union(*(set(item) for item in live))
        for slot in keys:
            statuses = {item.get(slot) for item in live}
            if len(statuses) > 1:
                self._fail(message, line)
        return live[0]


