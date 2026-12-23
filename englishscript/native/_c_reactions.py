from __future__ import annotations

from contextlib import contextmanager

from ..compiler import base, is_list, is_map, is_set
from ..prover import SSeq, detail_of


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


def _quoted(text):
    from .c_program import quoted
    return quoted(text)


def _function(names, answers=False):
    from .c_program import Function
    return Function(names, answers)


class Reactions:
    """What follows a change: Whenever, Keep, settled blocks and unique rules, in the C translation."""

    supports = frozenset({
        "reaction_effects",
        "settled_effects",
        "settled_sym",
        "keeper_effects",
        "keepers_sym",
        "kept_things",
        "unique_rules",
    })

    def has_reactions(self):
        return bool(self.compiler.reaction_effects)

    def has_keepers(self):
        return bool(self.compiler.keeper_effects or self.compiler.keepers_sym or self.compiler.kept_things
                    or any(kind.kept for kind in self.kinds))

    def has_settled(self):
        return bool(self.compiler.settled_effects or self.compiler.settled_sym)

    def has_unique(self):
        return bool(self.compiler.unique_rules)

    def has_reactive_turn(self):
        return self.has_keepers() or self.has_settled()

    def has_any_reactive(self):
        return self.has_reactions() or self.has_reactive_turn() or self.has_unique()

    def top_statement(self, sym, line=None):
        """Emit one top-level sentence, settling keeps and settled blocks when the program has them."""
        if self.has_any_reactive() and not getattr(self, "_rx_inited", False):
            self._rx_inited = True
            self.put("es_reactions_init();")
        if not self.has_reactive_turn():
            self.statements((sym,), line)
            return
        if sym is None:
            _refuse("a sentence that the compiler can't describe exactly", line)
        if type(sym) is SSeq and detail_of(sym).get("turns"):
            for inner in sym.steps:
                inner_line = detail_of(inner).get("line") or getattr(inner, "line", None) or line
                self.top_statement(inner, inner_line)
            return
        turn_line = detail_of(sym).get("line") or getattr(sym, "line", None) or line
        self.put("es_changed = false;")
        self.statements((sym,), line)
        if turn_line is not None:
            self.put(f"es_settle({self.line_id(turn_line)});")
            self.put("es_tidy(f.pool);")

    @contextmanager
    def sentence(self, step, line):
        """Wrap the code of one sentence with what has to happen before and after it."""
        if not (self.has_reactions() or self.has_reactive_turn()):
            yield
            return
        detail = detail_of(step)
        if not detail.get("watched"):
            yield
            return
        if self.has_reactive_turn():
            self.put("es_changed = true;")
        if not self.has_reactions():
            yield
            return
        note = self.fresh("note")
        focus_sym = detail.get("focus")
        self.put(f"size_t {note} = 0;")
        if focus_sym is not None:
            with self.indented("if (es_rx_count) {"):
                focus_val = self.value(focus_sym, line)
                self.put(f"{note} = es_noting({focus_val});")
        else:
            self.put(f"if (es_rx_count) {note} = es_noting(es_nothing());")
        yield
        self.put(f"if ({note}) es_react({note}, {self.line_id(line)});")

    def other_noop(self, sentence, detail, line):
        """Handle reaction, settled, keep and unique-rule registration sentences."""
        if sentence == "reaction":
            self.emit_reaction(detail, line)
            return True
        if sentence == "settled":
            self.emit_settled(detail, line)
            return True
        if sentence == "keep_field":
            self.emit_keep_field(detail, line)
            return True
        if sentence == "keep_adj":
            self.emit_keep_adj(detail, line)
            return True
        if sentence == "unique_rule":
            self.emit_unique_rule(detail, line)
            return True
        if sentence == "keep_list":
            _refuse("keeping a list of things in step", line)
        return False

    def watch_function(self, kind, adj, line):
        watch_key = (kind.name, adj.mark)
        watch_ids = self.__dict__.setdefault("_watch_ids", {})
        if watch_key in watch_ids:
            return watch_ids[watch_key]
        watch_id = len(watch_ids)
        fn_name = self.fresh(f"watch_{adj.name}")
        head = f"static esv {fn_name}(esv self)"
        outer, self.now = self.now, _function({kind.name: "self"})
        self.now.line = getattr(adj, "line", None) or line
        try:
            mark = adj.mark or ""
            if mark.startswith("\0change:"):
                fname = mark[len("\0change:"):]
                if fname not in self.fields:
                    _refuse(f"watching {kind.word}'s {fname}", line)
                answer = self.temporary(f"*es_field(self, {self.fields[fname]})")
            elif mark.startswith("\0prop:"):
                _, fname, vlow = mark.split(":", 2)
                if fname not in self.fields:
                    _refuse(f"watching {kind.word}'s {fname}", line)
                ftype = base(kind.fields[fname])
                cs = self.compiler.choice_sets.get(ftype)
                if cs is None or cs.payloads:
                    _refuse(f"watching {kind.word}'s {fname}", line)
                disp = dict(zip(cs.choices, cs.displays))[vlow]
                cur = self.temporary(f"*es_field(self, {self.fields[fname]})")
                answer = f"es_bool({cur}.tag != ES_NOTHING && es_equal({cur}, {self.text(disp)}))"
            elif mark.startswith("\0threshold:"):
                _refuse("threshold reactions", line)
            elif adj.stored:
                answer = f"es_bool(es_marked(self, {self.marks[adj.mark]}))"
            elif adj.sym is not None:
                pred = self.about_one_thing("adjective", adj, kind, adj.sym, True)
                answer = f"es_bool({pred}(es_alive(self)))"
            else:
                _refuse(f"watching whether {kind.word} is {adj.name}", line)
            self.put(f"esv answer = {answer};")
            self.functions += self.function_text(head, self.now, -1, False, "return es_leave_with(&f, answer);") + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        watch_ids[watch_key] = (watch_id, fn_name)
        return watch_id, fn_name

    def emit_reaction(self, detail, line):
        if detail.get("async_mode"):
            _refuse("delayed or cancellable reactions", line)
        if detail.get("route"):
            _refuse("web page reactions", line)
        body_line = detail["line"]
        shared = detail["shared"]
        fn_name = self.fresh("react")
        head = f"static void {fn_name}(esv self, int trigger_line)"
        outer, self.now = self.now, _function({shared: "self"} if shared is not None else {})
        self.now.line = body_line
        try:
            if shared is None:
                self.put("(void)self;")
            self.statements(detail["body"], body_line)
            self.functions += self.function_text(
                head, self.now, "trigger_line", False, "done: __attribute__((unused));\n    es_leave(&f);"
            ) + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        text_lit = _quoted(detail["text"])
        for kind_name, thing_key, adj, becomes, local in detail["triggers"]:
            kind = self.compiler.kinds[kind_name]
            kind_id = self.kind_ids[kind_name]
            watch_id, watch_fn = self.watch_function(kind, adj, line)
            target_expr = f"&{self.world_slot(('thing', thing_key))}" if thing_key is not None else "NULL"
            becomes_val = -1 if becomes is None else (1 if becomes else 0)
            self.put(f"es_add_reaction({kind_id}, {watch_id}, {target_expr}, {watch_fn}, {fn_name}, "
                     f"{text_lit}, {becomes_val}, {'true' if local else 'false'});")

    def emit_settled(self, detail, line):
        heading = detail["line"]
        fn_name = self.fresh("settled")
        head = f"static void {fn_name}(int heading_line)"
        outer, self.now = self.now, _function({})
        self.now.line = heading
        try:
            self.statements(detail["body"], heading)
            self.functions += self.function_text(
                head, self.now, "heading_line", False, "done: __attribute__((unused));\n    es_leave(&f);"
            ) + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        self.put(f"es_add_settler({fn_name}, {self.line_id(heading)});")

    def emit_keep_field(self, detail, line):
        val_sym = detail["value"]
        if val_sym is None:
            _refuse("this kept value", line)
        kind = self.compiler.kinds[detail["kind"]]
        kind_id = self.kind_ids[kind.name]
        prop = detail["prop"]
        field_id = self.fields[prop]
        thing_slot = detail["thing_slot"]
        val_type = detail["val_type"]
        shown = "t" if is_list(val_type) or is_set(val_type) or is_map(val_type) else self.shown_as(val_type, line)
        fn_name = self.fresh(f"keep_{prop}")
        head = f"static void {fn_name}(void)"
        outer, self.now = self.now, _function({})
        self.now.line = line
        try:
            if thing_slot is None:
                items = self.now.local()
                self_slot = self.now.local()
                self.now.names[kind.name] = self_slot
                self.put(f"es_set(&{items}, es_group_list({kind_id}));")
                self.put("es_tidy(f.pool);")
                at = self.fresh("at")
                with self.indented(f"for (size_t {at} = 0; {at} < es_size({items}); {at}++) {{"):
                    cur = self.temporary(f"es_item({items}, {at})")
                    self.put(f"if (es_thing_of({cur})->removed) continue;")
                    self.put(f"es_set(&{self_slot}, {cur});")
                    val = self.value(val_sym, line)
                    self.put(f"es_keep_change({self_slot}, {kind_id}, {field_id}, {val}, '{shown}');")
                    self.put("es_tidy(f.pool);")
            else:
                slot = self.world_slot(("thing", thing_slot))
                with self.indented(f"if ({slot}.tag == ES_THING && !es_thing_of({slot})->removed) {{"):
                    val = self.value(val_sym, line)
                    self.put(f"es_keep_change({slot}, {kind_id}, {field_id}, {val}, '{shown}');")
            self.functions += self.function_text(head, self.now, -1, False, "es_leave(&f);") + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        self.put(f"es_add_keeper({fn_name}, {self.line_id(line)});")

    def emit_keep_adj(self, detail, line):
        cond_sym = detail["cond"]
        if cond_sym is None:
            _refuse("this kept adjective", line)
        kind = self.compiler.kinds[detail["kind"]]
        kind_id = self.kind_ids[kind.name]
        adj_name = detail["adj"]
        adj = kind.adjectives[adj_name]
        mark_id = self.marks[adj.mark]
        thing_slot = detail["thing_slot"]
        fn_name = self.fresh(f"keep_{adj_name}")
        head = f"static void {fn_name}(void)"
        outer, self.now = self.now, _function({})
        self.now.line = line
        try:
            if thing_slot is None:
                items = self.now.local()
                self_slot = self.now.local()
                self.now.names[kind.name] = self_slot
                self.put(f"es_set(&{items}, es_group_list({kind_id}));")
                self.put("es_tidy(f.pool);")
                at = self.fresh("at")
                with self.indented(f"for (size_t {at} = 0; {at} < es_size({items}); {at}++) {{"):
                    cur = self.temporary(f"es_item({items}, {at})")
                    self.put(f"if (es_thing_of({cur})->removed) continue;")
                    self.put(f"es_set(&{self_slot}, {cur});")
                    fits = self.condition(cond_sym, line)
                    self.put(f"es_keep_mark({self_slot}, {mark_id}, {fits}, {_quoted(adj_name)});")
                    self.put("es_tidy(f.pool);")
            else:
                slot = self.world_slot(("thing", thing_slot))
                with self.indented(f"if ({slot}.tag == ES_THING && !es_thing_of({slot})->removed) {{"):
                    fits = self.condition(cond_sym, line)
                    self.put(f"es_keep_mark({slot}, {mark_id}, {fits}, {_quoted(adj_name)});")
            self.functions += self.function_text(head, self.now, -1, False, "es_leave(&f);") + [""]
            self.declarations.append(head + ";")
        finally:
            self.now = outer
        self.put(f"es_add_keeper({fn_name}, {self.line_id(line)});")

    def emit_unique_rule(self, detail, line):
        rule = detail["rule"]
        kind_id = self.kind_ids[rule.kind]
        field_id = self.fields[rule.prop]
        shown = self.shown_as(rule.val_type, line)
        self.put(f"es_add_unique_rule({kind_id}, {field_id}, {_quoted(rule.text)}, '{shown}');")
