"""Lower EnglishScript programs with kinds and things to C11 backed by libesrt columnar storage."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from ..compiler import CALL_LIMIT, LOOP_LIMIT, PROBLEM, PROBLEM_ERROR, SOutput, base, is_opt
from ..prover import (
    SAbs,
    SAdj,
    SAssign,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCall,
    SCmp,
    SCond,
    SConst,
    SCreate,
    SFail,
    SField,
    SFilter,
    SIf,
    SIn,
    SIsKind,
    SIsNone,
    SIsWhole,
    SLoop,
    SLoopCtrl,
    SMinMax,
    SNeg,
    SNoop,
    SNot,
    SOrElse,
    SQuant,
    SRemove,
    SReturn,
    SSeq,
    SSetAdj,
    SStrConcat,
    SThingGroup,
    STry,
    SUnknown,
    SVar,
    SWhether,
    detail_of,
)
from .c_program import TEACHINGS, line_heads, teaching
from .ir import UnsupportedSemanticsError


_I64_MIN = -(1 << 63)
_I64_MAX = (1 << 63) - 1
_SECRET_HINT = "A private property cannot be shown in this error message."


@dataclass(frozen=True)
class ColumnProgram:
    name: str
    c11_source: str
    kind_tables: dict[str, int]
    kind_columns: dict[str, dict[str, int]]
    kind_adjectives: dict[str, dict[str, int]]
    has_bulk_money_ops: bool = False


@dataclass
class _KindSchema:
    name: str
    word: str
    plural: str
    table_id: int
    parent: str | None
    fields: dict[str, str]
    col_ids: dict[str, int]
    adjs: dict[str, int]
    computed_adjs: set[str]
    private_fields: set[str]
    permanent_fields: set[str]
    optional_fields: set[str]
    rules: list
    descendants: list[str]


@dataclass(frozen=True)
class _GroupSpec:
    kind: str
    pos_adjs: tuple[str, ...]
    neg_adjs: tuple[str, ...]
    preds: tuple[tuple[str, str, object], ...]
    residual: object = None


@dataclass(frozen=True)
class _RuleBound:
    has_min: bool = False
    min_val: int = 0
    min_strict: bool = False
    has_max: bool = False
    max_val: int = 0
    max_strict: bool = False


def _has_user_kinds(program) -> bool:
    compiler = getattr(program, "compiler", None)
    if compiler is None:
        return False
    return any(
        not kname.startswith("\0") and not getattr(K, "is_record", False)
        for kname, K in compiler.kinds.items()
    )


def _ident(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(text))
    if not cleaned or cleaned[0].isdigit():
        cleaned = "v_" + cleaned
    return cleaned


def _c_str(text: str) -> str:
    data = str(text).encode("utf-8")
    return '"' + "".join(f"\\x{b:02x}" for b in data) + '"'


def _i64_lit(value: int) -> str:
    if value == _I64_MIN:
        return "INT64_MIN"
    if value == _I64_MAX:
        return "INT64_MAX"
    return f"INT64_C({value})"


def _scale_for(type_name: str) -> int:
    if type_name == "money":
        return 100
    if type_name == "percent":
        return 10000
    return 1


def _is_exact_type(type_name: str) -> bool:
    return type_name in {"number", "money", "percent"}


def _is_bool_type(type_name: str) -> bool:
    return type_name in {"yes or no", "truth", "yes/no"}


def _frac_to_scaled_i64(frac: Fraction, scale: int) -> int | None:
    scaled = frac * scale
    if scaled.denominator == 1 and _I64_MIN <= scaled.numerator <= _I64_MAX:
        return scaled.numerator
    return None


def _line_tag(line) -> str:
    if line is not None and getattr(line, "number", None) is not None:
        return f" (line {line.number})"
    return ""


def _extract_rule_bound(rule, kind_name: str, field_name: str, field_type: str) -> _RuleBound | None:
    if not _is_exact_type(field_type):
        return None
    sym = rule.sym
    if sym is None:
        return None
    negated = False
    inner = sym
    if isinstance(inner, SNot):
        negated = True
        inner = inner.inner
    if not isinstance(inner, SCmp):
        return None
    op = inner.op
    if negated:
        flip = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}
        op = flip.get(op)
        if op is None:
            return None
    left, right = inner.left, inner.right
    if isinstance(left, SField) and isinstance(left.target, SVar) and left.prop == field_name and isinstance(right, SConst):
        val = right.value
    elif isinstance(right, SField) and isinstance(right.target, SVar) and right.prop == field_name and isinstance(left, SConst):
        swap = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}
        op = swap[op]
        val = left.value
    else:
        return None
    if not isinstance(val, (int, Fraction)):
        return None
    scaled = _frac_to_scaled_i64(Fraction(val), _scale_for(field_type))
    if scaled is None:
        return None
    if op == ">=":
        return _RuleBound(has_min=True, min_val=scaled, min_strict=False)
    if op == ">":
        return _RuleBound(has_min=True, min_val=scaled, min_strict=True)
    if op == "<=":
        return _RuleBound(has_max=True, max_val=scaled, max_strict=False)
    if op == "<":
        return _RuleBound(has_max=True, max_val=scaled, max_strict=True)
    return None


class _ColumnLowerer:
    def __init__(self, program, source_name: str):
        self.program = program
        self.compiler = program.compiler
        self.source_name = source_name
        self.schemas: dict[str, _KindSchema] = {}
        self.kind_order: list[str] = []
        self.choice_sets: dict[str, object] = {}
        self.named_things: dict[str, str] = {}
        self.procs: dict[int, object] = {}
        self.proc_c_names: dict[int, str] = {}
        self.global_vars: dict[str, str] = {}
        self.rule_defs: list[tuple[str, object, int]] = []
        self.rule_obj_to_id: dict[int, int] = {}
        self.line_ids: dict[int, int] = {}
        self.lines_by_id: list[tuple[str, str, str]] = [("", "", "")]
        self.has_bulk_money_ops = False
        self.has_column_query = False
        self.uses_remove = False
        self.tmp_counter = 0
        self.label_counter = 0

    def _tmp(self, prefix: str = "t") -> str:
        self.tmp_counter += 1
        return f"es_{prefix}_{self.tmp_counter}"

    def _label(self, prefix: str = "L") -> str:
        self.label_counter += 1
        return f"es_{prefix}_{self.label_counter}"

    def _line_id(self, line) -> int:
        if line is None:
            return 0
        key = id(line)
        found = self.line_ids.get(key)
        if found is not None:
            return found
        parts = line_heads(line, self.source_name)
        head, place = parts[0], parts[1]
        after = parts[2] if len(parts) > 2 else ""
        idx = len(self.lines_by_id)
        self.lines_by_id.append((head, place, after))
        self.line_ids[key] = idx
        return idx

    def _refuse(self, message: str, line=None):
        raise UnsupportedSemanticsError(f"{message}{_line_tag(line)}")

    def _check_program_support(self):
        c = self.compiler
        if getattr(c, "reaction_effects", ()):
            self._refuse("Columnar native build does not yet support Whenever reactions.")
        if getattr(c, "keepers_sym", ()):
            self._refuse("Columnar native build does not yet support Keep rules.")
        if getattr(c, "settlers", ()):
            self._refuse("Columnar native build does not yet support 'When everything has settled' blocks.")
        if getattr(c, "unique_rules", ()):
            self._refuse("Columnar native build does not yet support uniqueness rules ('No two ... may have the same ...').")
        if getattr(c, "has_revisions", False):
            self._refuse("Columnar native build does not yet support live revisions or chapter replacement.")
        if getattr(c, "lifecycles", None) or getattr(c, "kind_lifecycles", None):
            self._refuse("Columnar native build does not yet support lifecycle transition rules.")
        if getattr(c, "authority_rules", None):
            self._refuse("Columnar native build does not yet support authority rules.")
        if getattr(c, "formal_assumptions", None):
            self._refuse("Columnar native build does not yet support formal assumptions.")
        if getattr(c, "refinements", None):
            self._refuse("Columnar native build does not yet support refined numeric types.")
        if getattr(c, "structured", None) and (
            getattr(c.structured, "forgettable_fields", None)
            or getattr(c.structured, "expiring_fields", None)
            or getattr(c.structured, "amounts", None)
        ):
            self._refuse("Columnar native build does not yet support structured forgettable, expiring, or unit properties.")
        for cname, cset in getattr(c, "choice_sets", {}).items():
            if cname.startswith("\0"):
                continue
            if getattr(cset, "payloads", None):
                self._refuse(f'Columnar native build does not yet support tagged choice set "{cset.word}" with payloads.', cset.line)
            self.choice_sets[cname] = cset

    def _build_schemas(self):
        c = self.compiler
        user_kinds = {}
        for kname, K in c.kinds.items():
            if kname.startswith("\0"):
                continue
            if getattr(K, "is_record", False):
                self._refuse(f'Columnar native build does not yet support immutable record "{K.word}".', K.line)
            if getattr(K, "history_rules", ()):
                self._refuse(f'Columnar native build does not yet support history rules on kind "{K.word}".', K.line)
            if getattr(K, "props", None):
                self._refuse(f'Columnar native build does not yet support worked-out properties on kind "{K.word}".', K.line)
            if getattr(K, "components", None):
                self._refuse(f'Columnar native build does not yet support component kind "{K.word}".', K.line)
            user_kinds[kname] = K
        if not user_kinds:
            self._refuse("Program declares no non-record kinds for columnar storage.")

        visited = set()

        def visit(kname):
            if kname in visited:
                return
            K = user_kinds[kname]
            parent = K.parent if K.parent in user_kinds else None
            if parent is not None:
                visit(parent)
            visited.add(kname)
            self.kind_order.append(kname)

        for kname in user_kinds:
            visit(kname)

        for idx, kname in enumerate(self.kind_order, start=1):
            K = user_kinds[kname]
            parent = K.parent if K.parent in user_kinds else None
            col_ids: dict[str, int] = {}
            adjs: dict[str, int] = {}
            computed_adjs: set[str] = set()
            priv_fields: set[str] = set(getattr(K, "private_fields", ()))
            perm_fields: set[str] = set(getattr(K, "permanent_fields", ()))
            if parent is not None:
                ps = self.schemas[parent]
                col_ids.update(ps.col_ids)
                adjs.update(ps.adjs)
                computed_adjs.update(ps.computed_adjs)
                priv_fields.update(ps.private_fields)
                perm_fields.update(ps.permanent_fields)
            for fname, ftype in K.fields.items():
                self._validate_field_type(K.word, fname, ftype, user_kinds, K.line)
                if fname not in col_ids:
                    col_ids[fname] = len(col_ids)
            for aname, adj in K.adjectives.every():
                if adj.stored:
                    if aname not in adjs:
                        adjs[aname] = len(adjs)
                else:
                    computed_adjs.add(aname)
            for rule in K.rules:
                if rule.sym is None:
                    self._refuse(f'Rule "{rule.text}" cannot be checked natively because its symbolic form is unavailable.', rule.line)
                rid = len(self.rule_defs)
                self.rule_defs.append((kname, rule, rid))
                self.rule_obj_to_id[id(rule)] = rid
            self.schemas[kname] = _KindSchema(
                name=kname,
                word=K.word,
                plural=K.plural,
                table_id=idx,
                parent=parent,
                fields=dict(K.fields),
                col_ids=col_ids,
                adjs=adjs,
                computed_adjs=computed_adjs,
                private_fields=priv_fields,
                permanent_fields=perm_fields,
                optional_fields={fn for fn, ft in K.fields.items() if is_opt(ft)},
                rules=list(K.rules),
                descendants=[kname],
            )

        for kname in self.kind_order:
            cur = self.schemas[kname].parent
            while cur is not None:
                self.schemas[cur].descendants.append(kname)
                cur = self.schemas[cur].parent

    def _validate_field_type(self, kind_word: str, fname: str, ftype: str, user_kinds: dict, line):
        opt = is_opt(ftype)
        plain = base(ftype)
        if plain in user_kinds:
            return
        if opt:
            self._refuse(f'Columnar native build does not yet support optional property "{fname}" ({ftype}) on "{kind_word}".', line)
        if plain in {"number", "money", "percent", "yes or no", "truth"} or plain in self.choice_sets:
            return
        self._refuse(f'Columnar native build does not yet support {ftype} property "{fname}" on "{kind_word}".', line)

    def _validate_value_type(self, ftype: str, context: str, line=None):
        if ftype is None or ftype == "nothing":
            return
        plain = base(ftype)
        if plain in self.schemas:
            return
        if is_opt(ftype):
            self._refuse(f'Columnar native build does not yet support optional {plain} value in {context}.', line)
        if plain in {"number", "money", "percent", "yes or no", "truth", "text"} or plain in self.choice_sets:
            return
        self._refuse(f'Columnar native build does not yet support {ftype} value in {context}.', line)

    def _collect_procs_and_globals(self):
        c = self.compiler
        if getattr(c, "workouts", None):
            for wname, w in c.workouts.items():
                if getattr(w, "used", False):
                    self._refuse(f'Columnar native build does not yet support worked-out value "{wname}".', w.line)
        for vname, proc in c.procs.every():
            shapes = getattr(proc, "shapes", ()) or (proc,)
            used_shapes = [sh for sh in shapes if getattr(sh, "used", False)]
            if not used_shapes:
                continue
            if len(used_shapes) > 1:
                self._refuse(f'Columnar native build does not yet support overloaded verb "{vname}".', used_shapes[0].line)
            sh = used_shapes[0]
            if getattr(sh, "unit", None) is not None and sh.unit.kind == "library":
                self._refuse(f'Columnar native build does not yet support library verb "{vname}".', sh.line)
            for p in sh.params:
                self._validate_value_type(p.type, f'parameter "{p.name}" of verb "{vname}"', sh.line)
            if sh.return_type is not None:
                self._validate_value_type(sh.return_type, f'return value of verb "{vname}"', sh.line)
            if not hasattr(sh, "sym_body"):
                self._refuse(f'Verb "{vname}" has no symbolic body for native lowering.', sh.line)
            self.procs[id(sh)] = sh
            self.proc_c_names[id(sh)] = f"es_proc_{_ident(vname)}_{len(self.proc_c_names) + 1}"

        self._scan_steps_for_declarations(tuple(getattr(st, "sym", None) for st in self.program.steps), is_global=True)
        for sh in self.procs.values():
            self._scan_steps_for_declarations(sh.sym_body, is_global=False)

    def _scan_steps_for_declarations(self, sym_steps, *, is_global: bool):
        for st in sym_steps:
            if st is None:
                continue
            if isinstance(st, SSeq):
                self._scan_steps_for_declarations(st.steps, is_global=is_global)
            elif isinstance(st, SCreate):
                if st.thing_key:
                    self.named_things[st.thing_key] = st.kind
                if st.slot and is_global:
                    self.global_vars.setdefault(st.slot, st.kind)
            elif isinstance(st, SRemove):
                self.uses_remove = True
            elif isinstance(st, SAssign):
                if st.target_kind == "var" and is_global and isinstance(st.target, str):
                    vtype = st.val_type or (getattr(st.expr, "type_", None) if st.expr is not None else None)
                    if vtype:
                        self.global_vars.setdefault(st.target, vtype)
            elif isinstance(st, SCall):
                if st.ret_slot and is_global and st.ret_type:
                    self.global_vars.setdefault(st.ret_slot, st.ret_type)
            elif isinstance(st, SIf):
                for _cond, body in st.branches:
                    self._scan_steps_for_declarations(body, is_global=is_global)
                self._scan_steps_for_declarations(st.else_steps, is_global=is_global)
            elif isinstance(st, STry):
                self._scan_steps_for_declarations(st.body, is_global=is_global)
                for _kind, body in st.handlers:
                    self._scan_steps_for_declarations(body, is_global=is_global)
                self._scan_steps_for_declarations(st.always_steps, is_global=is_global)
            elif isinstance(st, SLoop):
                self._scan_steps_for_declarations(st.body, is_global=is_global)

    def _c_type(self, type_name: str) -> str:
        if _is_exact_type(type_name):
            return "es_exact_t"
        if _is_bool_type(type_name):
            return "bool"
        if type_name == "text":
            return "const char *"
        plain = base(type_name)
        if plain in self.choice_sets or plain in self.schemas:
            return "int64_t"
        self._refuse(f'Unsupported native value type "{type_name}".')

    def _default_c_init(self, type_name: str) -> str:
        if _is_exact_type(type_name):
            return "{ false, 0, NULL }"
        if _is_bool_type(type_name):
            return "false"
        if type_name == "text":
            return '""'
        return "0"

    def _group_spec_from_detail(self, group: dict, line) -> _GroupSpec:
        kind = group.get("kind")
        if not isinstance(kind, str) or kind not in self.schemas:
            self._refuse(f'Unsupported group kind "{kind}" in columnar native build.', line)
        sc = self.schemas[kind]
        pos_adjs: list[str] = []
        neg_adjs: list[str] = []
        preds: list[tuple[str, str, object]] = []
        for aname in group.get("adjectives", ()):
            if aname in sc.adjs:
                pos_adjs.append(aname)
            else:
                self._refuse(f'Computed or unknown adjective "{aname}" on "{sc.word}" is not yet supported in columnar native builds.', line)
        link = group.get("link")
        if link is not None:
            field_name, owner_sym = link
            if field_name not in sc.fields or owner_sym is None:
                self._refuse(f'Unsupported group link "{field_name}" on "{sc.word}" in columnar native build.', line)
            preds.append((field_name, "==", owner_sym))
        for item in group.get("filters", ()):
            if not isinstance(item, tuple) or len(item) != 2:
                self._refuse("Malformed filter detail in columnar native build.", line)
            slot, cond = item
            if cond is None:
                self._refuse("Group filter condition has no symbolic form for columnar native build.", line)
            self._extract_filter_cond(cond, slot, kind, pos_adjs, neg_adjs, preds, line)
        return _GroupSpec(
            kind=kind,
            pos_adjs=tuple(pos_adjs),
            neg_adjs=tuple(neg_adjs),
            preds=tuple(preds),
        )

    def _group_spec_from_loop(self, loop: SLoop) -> tuple[_GroupSpec, str | None]:
        det = detail_of(loop)
        pos_slot = det.get("position")
        group = det.get("group")
        if group is not None:
            self.has_column_query = True
            return self._group_spec_from_detail(group, loop.line), pos_slot
        if loop.source is not None:
            self.has_column_query = True
            return self._group_from_sym(loop.source, loop.line), pos_slot
        self._refuse(
            "For each loop has no symbolic group detail (for example a list, set, or 'where' filter) and cannot be lowered to columns.",
            loop.line,
        )

    def _group_from_sym(self, node, line) -> _GroupSpec:
        if isinstance(node, SThingGroup):
            kind = node.type_
            if kind.startswith("list of "):
                kind = kind[len("list of "):]
            if kind not in self.schemas:
                self._refuse(f'Unsupported group kind "{kind}".', line)
            if detail_of(node).get("chosen"):
                self._refuse('"For each" over only some of a kind, inside a value, cannot be lowered to columns.', line)
            return _GroupSpec(kind=kind, pos_adjs=(), neg_adjs=(), preds=())
        if isinstance(node, SFilter):
            inner = self._group_from_sym(node.source, line)
            pos = list(inner.pos_adjs)
            neg = list(inner.neg_adjs)
            preds = list(inner.preds)
            residual = inner.residual
            self._extract_filter_cond(node.cond, node.var_slot, inner.kind, pos, neg, preds, line)
            return _GroupSpec(kind=inner.kind, pos_adjs=tuple(pos), neg_adjs=tuple(neg), preds=tuple(preds), residual=residual)
        self._refuse(f'Unsupported loop or group source ({type(node).__name__}) in columnar native build.', line)

    def _extract_filter_cond(self, cond, var_slot: str, kind: str, pos: list, neg: list, preds: list, line):
        sc = self.schemas[kind]
        if isinstance(cond, SBool) and cond.op == "and":
            for part in cond.parts:
                self._extract_filter_cond(part, var_slot, kind, pos, neg, preds, line)
            return
        if isinstance(cond, SAdj) and isinstance(cond.target, SVar) and cond.target.slot == var_slot:
            if cond.adj in sc.adjs:
                pos.append(cond.adj)
                return
            self._refuse(f'Computed adjective "{cond.adj}" on "{sc.word}" is not yet supported in columnar native builds.', line)
        if isinstance(cond, SNot) and isinstance(cond.inner, SAdj) and isinstance(cond.inner.target, SVar) and cond.inner.target.slot == var_slot:
            if cond.inner.adj in sc.adjs:
                neg.append(cond.inner.adj)
                return
            self._refuse(f'Computed adjective "{cond.inner.adj}" on "{sc.word}" is not yet supported in columnar native builds.', line)
        if isinstance(cond, SIsNone) and isinstance(cond.target, SField) and isinstance(cond.target.target, SVar) and cond.target.target.slot == var_slot:
            fname = cond.target.prop
            if fname in sc.fields:
                preds.append((fname, "==", SConst(None, sc.fields[fname])))
                return
        if isinstance(cond, SNot) and isinstance(cond.inner, SIsNone) and isinstance(cond.inner.target, SField) and isinstance(cond.inner.target.target, SVar) and cond.inner.target.target.slot == var_slot:
            fname = cond.inner.prop
            if fname in sc.fields:
                preds.append((fname, "!=", SConst(None, sc.fields[fname])))
                return
        if isinstance(cond, SCmp):
            if isinstance(cond.left, SField) and isinstance(cond.left.target, SVar) and cond.left.target.slot == var_slot:
                if self._expr_mentions_slot(cond.right, var_slot):
                    self._refuse(f'Filter comparing two properties of the same "{sc.word}" is not yet supported in columnar native builds.', line)
                preds.append((cond.left.prop, cond.op, cond.right))
                return
            if isinstance(cond.right, SField) and isinstance(cond.right.target, SVar) and cond.right.target.slot == var_slot:
                if self._expr_mentions_slot(cond.left, var_slot):
                    self._refuse(f'Filter comparing two properties of the same "{sc.word}" is not yet supported in columnar native builds.', line)
                swap = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}
                preds.append((cond.right.prop, swap[cond.op], cond.left))
                return
        self._refuse(f'Unsupported filter condition ({type(cond).__name__}) in columnar native build.', line)

    def _emit_preamble(self) -> list[str]:
        teach_rules = [teaching(k)[1] for k in TEACHINGS]
        kind_count = len(self.kind_order) + 1
        lines = [
            "#include \"libesrt.h\"",
            "#include \"es_rat.h\"",
            "#include \"es_money.h\"",
            "#include <inttypes.h>",
            "#include <limits.h>",
            "#include <stdbool.h>",
            "#include <stddef.h>",
            "#include <stdint.h>",
            "#include <stdio.h>",
            "#include <stdlib.h>",
            "#include <string.h>",
            "",
            "enum {",
            "    ES_T_RULE = 0, ES_T_ZERO, ES_T_COUNT, ES_T_MISSING, ES_T_REMOVED,",
            "    ES_T_DEPTH, ES_T_LOOP, ES_T_ANSWER, ES_T_FAIL, ES_T_ROUNDING, ES_T_EXAMPLE",
            "};",
            "",
            "typedef struct { const char *head; const char *place; const char *after; } es_line_text_t;",
            "",
            "static const es_line_text_t es_lines[] = {",
        ]
        for head, place, after in self.lines_by_id:
            lines.append(f"    {{ {_c_str(head)}, {_c_str(place)}, {_c_str(after)} }},")
        lines.append("};")
        lines.append("")
        lines.append("static const char *const es_teach_rules[] = {")
        for rule_text in teach_rules:
            lines.append(f"    {_c_str(rule_text)},")
        lines.append("};")
        lines.append("")
        words = ['""'] + [_c_str(self.schemas[k].word) for k in self.kind_order]
        lines.append(f"static const char *const es_kind_words[{kind_count}] = {{ {', '.join(words)} }};")
        rtexts = [_c_str(r.text) for _, r, _ in self.rule_defs] or ['""']
        lines.append(f"static const char *const es_rule_texts[{max(1, len(self.rule_defs))}] = {{ {', '.join(rtexts)} }};")
        lines.append("")
        lines.extend([
            "typedef struct {",
            "    int64_t handle;",
            "    const char *static_name;",
            "    char *owned_name;",
            "    int64_t anon_idx;",
            "} es_name_entry_t;",
            "",
            "typedef struct {",
            "    es_world_t *world;",
            "    bool failed;",
            "    bool ended;",
            "    int exit_status;",
            "    int cur_line;",
            "    int err_line;",
            "    int err_teach;",
            "    bool err_recoverable;",
            "    char err_msg[1024];",
            "    char err_hint[1024];",
            "    char caught_msg[1024];",
            "    int call_stack[256];",
            "    int call_depth;",
            "    int rec_depth;",
            "    int err_trace[5];",
            "    int err_traces;",
            "    es_name_entry_t *name_tab;",
            "    size_t name_cap;",
            "    size_t name_len;",
            f"    int64_t made[{kind_count}];",
            "} es_ctx_t;",
            "",
            "static inline uint64_t es_hash_h(int64_t h) {",
            "    uint64_t x = (uint64_t)h;",
            "    x ^= x >> 33;",
            "    x *= UINT64_C(0xff51afd7ed558ccd);",
            "    x ^= x >> 33;",
            "    x *= UINT64_C(0xc4ceb9fe1a85ec53);",
            "    return x ^ (x >> 33);",
            "}",
            "",
            "static inline bool es_name_grow(es_ctx_t *ctx) {",
            "    size_t ncap = ctx->name_cap ? ctx->name_cap * 2 : 64;",
            "    es_name_entry_t *ntab = calloc(ncap, sizeof(es_name_entry_t));",
            "    if (!ntab) return false;",
            "    for (size_t i = 0; i < ctx->name_cap; ++i) {",
            "        if (!ctx->name_tab[i].handle) continue;",
            "        size_t pos = (size_t)(es_hash_h(ctx->name_tab[i].handle) & (ncap - 1));",
            "        while (ntab[pos].handle) pos = (pos + 1) & (ncap - 1);",
            "        ntab[pos] = ctx->name_tab[i];",
            "    }",
            "    free(ctx->name_tab);",
            "    ctx->name_tab = ntab;",
            "    ctx->name_cap = ncap;",
            "    return true;",
            "}",
            "",
            "static inline bool es_name_put(es_ctx_t *ctx, int64_t h, const char *sname, bool copy_str, int64_t anon_idx) {",
            "    if ((ctx->name_len + 1) * 2 > ctx->name_cap) {",
            "        if (!es_name_grow(ctx)) return false;",
            "    }",
            "    size_t pos = (size_t)(es_hash_h(h) & (ctx->name_cap - 1));",
            "    while (ctx->name_tab[pos].handle && ctx->name_tab[pos].handle != h) pos = (pos + 1) & (ctx->name_cap - 1);",
            "    if (!ctx->name_tab[pos].handle) ctx->name_len++;",
            "    else { free(ctx->name_tab[pos].owned_name); ctx->name_tab[pos].owned_name = NULL; }",
            "    ctx->name_tab[pos].handle = h;",
            "    ctx->name_tab[pos].anon_idx = anon_idx;",
            "    if (sname && copy_str) {",
            "        size_t n = strlen(sname) + 1;",
            "        char *dup = malloc(n);",
            "        if (!dup) return false;",
            "        memcpy(dup, sname, n);",
            "        ctx->name_tab[pos].static_name = NULL;",
            "        ctx->name_tab[pos].owned_name = dup;",
            "    } else {",
            "        ctx->name_tab[pos].static_name = sname;",
            "        ctx->name_tab[pos].owned_name = NULL;",
            "    }",
            "    return true;",
            "}",
            "",
            "static inline const char *es_name_get(const es_ctx_t *ctx, int64_t h, char *buf, size_t cap) {",
            "    if (h == 0) return \"nothing\";",
            "    if (ctx->name_cap) {",
            "        size_t pos = (size_t)(es_hash_h(h) & (ctx->name_cap - 1));",
            "        while (ctx->name_tab[pos].handle) {",
            "            if (ctx->name_tab[pos].handle == h) {",
            "                if (ctx->name_tab[pos].owned_name) return ctx->name_tab[pos].owned_name;",
            "                if (ctx->name_tab[pos].static_name) return ctx->name_tab[pos].static_name;",
            "                int tid = (int)(((uint64_t)h) >> 48);",
            "                snprintf(buf, cap, \"%s %\" PRId64, es_kind_words[tid], ctx->name_tab[pos].anon_idx);",
            "                return buf;",
            "            }",
            "            pos = (pos + 1) & (ctx->name_cap - 1);",
            "        }",
            "    }",
            "    int tid = (int)(((uint64_t)h) >> 48);",
            "    snprintf(buf, cap, \"%s\", (tid >= 0 && tid < " + str(kind_count) + ") ? es_kind_words[tid] : \"thing\");",
            "    return buf;",
            "}",
            "",
            "static inline void es_name_free_all(es_ctx_t *ctx) {",
            "    for (size_t i = 0; i < ctx->name_cap; ++i) free(ctx->name_tab[i].owned_name);",
            "    free(ctx->name_tab);",
            "    ctx->name_tab = NULL;",
            "    ctx->name_cap = 0;",
            "    ctx->name_len = 0;",
            "}",
            "",
            "static inline void es_fail_ex(es_ctx_t *ctx, const char *msg, const char *hint, int teach, bool recoverable) {",
            "    if (!ctx->failed) {",
            "        ctx->failed = true;",
            "        ctx->err_line = ctx->cur_line;",
            "        ctx->err_teach = teach;",
            "        ctx->err_recoverable = recoverable;",
            "        snprintf(ctx->err_msg, sizeof(ctx->err_msg), \"%s\", msg ? msg : \"\");",
            "        snprintf(ctx->err_hint, sizeof(ctx->err_hint), \"%s\", hint ? hint : \"\");",
            "        ctx->err_traces = 0;",
            "        for (int i = ctx->call_depth - 1; i >= 0 && ctx->err_traces < 5; --i) {",
            "            int cl = ctx->call_stack[i];",
            "            if (cl > 0 && cl != ctx->err_line) ctx->err_trace[ctx->err_traces++] = cl;",
            "        }",
            "    }",
            "}",
            "",
            "static inline void es_fail(es_ctx_t *ctx, const char *msg) {",
            "    es_fail_ex(ctx, msg, \"\", ES_T_FAIL, true);",
            "}",
            "",
            "static inline void es_fail_removed(es_ctx_t *ctx, int64_t h) {",
            "    char nb[128], msg[256];",
            "    const char *nm = es_name_get(ctx, h, nb, sizeof(nb));",
            "    snprintf(msg, sizeof(msg), \"%s has been removed, so it can't be used any more.\", nm);",
            "    es_fail_ex(ctx, msg, \"Check that it is still there before using it, or stop using it once it is removed.\", ES_T_REMOVED, true);",
            "}",
            "",
            "static inline void es_print_problem(const es_ctx_t *ctx) {",
            "    fflush(stdout);",
            "    if (ctx->err_line > 0) {",
            "        fprintf(stderr, \"\\n%s\\n\\n  %s\\n\", es_lines[ctx->err_line].head, ctx->err_msg);",
            "    } else {",
            "        fprintf(stderr, \"\\n  %s\\n\", ctx->err_msg);",
            "    }",
            "    if (ctx->err_hint[0]) {",
            "        const char *from = ctx->err_hint;",
            "        while (from) {",
            "            const char *end = strchr(from, '\\n');",
            "            fprintf(stderr, \"  %.*s\\n\", (int)(end ? end - from : (ptrdiff_t)strlen(from)), from);",
            "            from = end ? end + 1 : NULL;",
            "        }",
            "    }",
            "    for (int i = 0; i < ctx->err_traces; ++i) {",
            "        fprintf(stderr, \"  (while doing %s)\\n\", es_lines[ctx->err_trace[i]].place);",
            "    }",
            "    if (ctx->err_line > 0 && es_lines[ctx->err_line].after[0]) {",
            "        fputs(es_lines[ctx->err_line].after, stderr);",
            "    }",
            "    if (es_teach_rules[ctx->err_teach][0]) {",
            "        fprintf(stderr, \"%s\\n\", es_teach_rules[ctx->err_teach]);",
            "    }",
            "}",
            "",
            "static inline es_exact_t es_ex_i64(int64_t v) {",
            "    es_exact_t r = { false, v, NULL };",
            "    return r;",
            "}",
            "",
            "static inline es_exact_t es_ex_rat(es_rat_t *rat) {",
            "    es_exact_t r = { true, 0, rat };",
            "    return r;",
            "}",
            "",
            "static inline void es_ex_free(es_exact_t *v) {",
            "    if (v->is_rat && v->rat) es_rat_destroy(v->rat);",
            "    v->is_rat = false;",
            "    v->i64 = 0;",
            "    v->rat = NULL;",
            "}",
            "",
            "static inline bool es_ex_copy(es_exact_t src, es_exact_t *dst) {",
            "    if (!src.is_rat) { *dst = src; return true; }",
            "    es_rat_t *r = NULL;",
            "    if (!es_rat_retain(src.rat, &r)) return false;",
            "    dst->is_rat = true;",
            "    dst->i64 = 0;",
            "    dst->rat = r;",
            "    return true;",
            "}",
            "",
            "static inline void es_ex_move(es_exact_t *dst, es_exact_t src) {",
            "    es_ex_free(dst);",
            "    *dst = src;",
            "}",
            "",
            "static inline bool es_i64_add(int64_t a, int64_t b, int64_t *out) {",
            "    uint64_t ua = (uint64_t)a, ub = (uint64_t)b, us = ua + ub;",
            "    if (((ua ^ us) & (ub ^ us)) >> 63) return false;",
            "    *out = (int64_t)us;",
            "    return true;",
            "}",
            "",
            "static inline bool es_i64_sub(int64_t a, int64_t b, int64_t *out) {",
            "    uint64_t ua = (uint64_t)a, ub = (uint64_t)b, ud = ua - ub;",
            "    if (((ua ^ ub) & (ua ^ ud)) >> 63) return false;",
            "    *out = (int64_t)ud;",
            "    return true;",
            "}",
            "",
            "static inline bool es_i64_mul(int64_t a, int64_t b, int64_t *out) {",
            "    if (!a || !b) { *out = 0; return true; }",
            "    if ((a == -1 && b == INT64_MIN) || (b == -1 && a == INT64_MIN)) return false;",
            "    if (a > 0) { if (b > 0 ? a > INT64_MAX / b : b < INT64_MIN / a) return false; }",
            "    else { if (b > 0 ? a < INT64_MIN / b : a < INT64_MAX / b) return false; }",
            "    *out = a * b;",
            "    return true;",
            "}",
            "",
            "static inline bool es_ex_to_rat(es_exact_t v, int64_t scale, es_rat_t **out) {",
            "    if (v.is_rat) return es_rat_retain(v.rat, out);",
            "    return es_rat_create(v.i64, scale, out);",
            "}",
            "",
            "static inline bool es_ex_add(es_exact_t a, int64_t sa, es_exact_t b, int64_t sb, int64_t sout, es_exact_t *out) {",
            "    int64_t s = 0;",
            "    if (!a.is_rat && !b.is_rat && sa == sb && sa == sout && es_i64_add(a.i64, b.i64, &s)) { *out = es_ex_i64(s); return true; }",
            "    es_rat_t *ra = NULL, *rb = NULL, *rr = NULL;",
            "    bool ok = es_ex_to_rat(a, sa, &ra) && es_ex_to_rat(b, sb, &rb) && es_rat_add(ra, rb, &rr);",
            "    es_rat_destroy(ra); es_rat_destroy(rb);",
            "    if (!ok) { es_rat_destroy(rr); return false; }",
            "    *out = es_ex_rat(rr);",
            "    return true;",
            "}",
            "",
            "static inline bool es_ex_sub(es_exact_t a, int64_t sa, es_exact_t b, int64_t sb, int64_t sout, es_exact_t *out) {",
            "    int64_t d = 0;",
            "    if (!a.is_rat && !b.is_rat && sa == sb && sa == sout && es_i64_sub(a.i64, b.i64, &d)) { *out = es_ex_i64(d); return true; }",
            "    es_rat_t *ra = NULL, *rb = NULL, *rr = NULL;",
            "    bool ok = es_ex_to_rat(a, sa, &ra) && es_ex_to_rat(b, sb, &rb) && es_rat_subtract(ra, rb, &rr);",
            "    es_rat_destroy(ra); es_rat_destroy(rb);",
            "    if (!ok) { es_rat_destroy(rr); return false; }",
            "    *out = es_ex_rat(rr);",
            "    return true;",
            "}",
            "",
            "static inline bool es_ex_neg(es_exact_t a, int64_t scale, es_exact_t *out) {",
            "    if (!a.is_rat && a.i64 != INT64_MIN) { *out = es_ex_i64(-a.i64); return true; }",
            "    es_rat_t *ra = NULL, *m1 = NULL, *rr = NULL;",
            "    bool ok = es_ex_to_rat(a, scale, &ra) && es_rat_create(-1, 1, &m1) && es_rat_multiply(ra, m1, &rr);",
            "    es_rat_destroy(ra); es_rat_destroy(m1);",
            "    if (!ok) { es_rat_destroy(rr); return false; }",
            "    *out = es_ex_rat(rr);",
            "    return true;",
            "}",
            "",
            "static inline bool es_ex_mul(es_exact_t a, int64_t sa, es_exact_t b, int64_t sb, int64_t sout, es_exact_t *out) {",
            "    int64_t p = 0;",
            "    if (!a.is_rat && !b.is_rat && sa * sb == sout && es_i64_mul(a.i64, b.i64, &p)) { *out = es_ex_i64(p); return true; }",
            "    es_rat_t *ra = NULL, *rb = NULL, *rr = NULL;",
            "    bool ok = es_ex_to_rat(a, sa, &ra) && es_ex_to_rat(b, sb, &rb) && es_rat_multiply(ra, rb, &rr);",
            "    es_rat_destroy(ra); es_rat_destroy(rb);",
            "    if (!ok) { es_rat_destroy(rr); return false; }",
            "    *out = es_ex_rat(rr);",
            "    return true;",
            "}",
            "",
            "static inline int es_ex_div(es_exact_t a, int64_t sa, es_exact_t b, int64_t sb, int64_t sout, es_exact_t *out) {",
            "    if (!b.is_rat && b.i64 == 0) return -2;",
            "    if (b.is_rat) {",
            "        es_rat_t *z = NULL; int64_t ord = 1;",
            "        if (!es_rat_create(0, 1, &z) || !es_rat_compare(b.rat, z, &ord)) { es_rat_destroy(z); return -1; }",
            "        es_rat_destroy(z);",
            "        if (ord == 0) return -2;",
            "    }",
            "    if (!a.is_rat && !b.is_rat && sa == sout && sb == 1 && !(a.i64 == INT64_MIN && b.i64 == -1) && a.i64 % b.i64 == 0) {",
            "        *out = es_ex_i64(a.i64 / b.i64);",
            "        return 1;",
            "    }",
            "    es_rat_t *ra = NULL, *rb = NULL, *rr = NULL;",
            "    bool ok = es_ex_to_rat(a, sa, &ra) && es_ex_to_rat(b, sb, &rb) && es_rat_divide(ra, rb, &rr);",
            "    es_rat_destroy(ra); es_rat_destroy(rb);",
            "    if (!ok) { es_rat_destroy(rr); return -1; }",
            "    *out = es_ex_rat(rr);",
            "    return 1;",
            "}",
            "",
            "static inline bool es_ex_cmp(es_exact_t a, int64_t sa, es_exact_t b, int64_t sb, int64_t *ord) {",
            "    if (!a.is_rat && !b.is_rat && sa == sb) {",
            "        *ord = a.i64 < b.i64 ? -1 : a.i64 > b.i64 ? 1 : 0;",
            "        return true;",
            "    }",
            "    es_rat_t *ra = NULL, *rb = NULL;",
            "    bool ok = es_ex_to_rat(a, sa, &ra) && es_ex_to_rat(b, sb, &rb) && es_rat_compare(ra, rb, ord);",
            "    es_rat_destroy(ra); es_rat_destroy(rb);",
            "    return ok;",
            "}",
            "",
            "static inline bool es_ex_abs(es_exact_t a, int64_t scale, es_exact_t *out) {",
            "    int64_t ord = 0;",
            "    if (!es_ex_cmp(a, scale, es_ex_i64(0), scale, &ord)) return false;",
            "    if (ord < 0) return es_ex_neg(a, scale, out);",
            "    return es_ex_copy(a, out);",
            "}",
            "",
            "static inline void es_fmt_i64_commas(char *buf, size_t cap, int64_t val) {",
            "    uint64_t mag = val < 0 ? (uint64_t)(-(val + 1)) + 1 : (uint64_t)val;",
            "    char digits[32];",
            "    int len = snprintf(digits, sizeof(digits), \"%\" PRIu64, mag);",
            "    size_t pos = 0;",
            "    if (val < 0 && pos + 1 < cap) buf[pos++] = '-';",
            "    for (int i = 0; i < len && pos + 1 < cap; ++i) {",
            "        if (i && (len - i) % 3 == 0 && pos + 1 < cap) buf[pos++] = ',';",
            "        if (pos + 1 < cap) buf[pos++] = digits[i];",
            "    }",
            "    if (cap) buf[pos] = '\\0';",
            "}",
            "",
            "static inline void es_fmt_rat_buf(char *buf, size_t cap, const es_rat_t *r) {",
            "    int64_t need = 0;",
            "    es_rat_format(r, NULL, 0, &need);",
            "    if (need <= 0) { if (cap) buf[0] = '\\0'; return; }",
            "    char *tmp = malloc((size_t)need);",
            "    if (!tmp) { if (cap) buf[0] = '\\0'; return; }",
            "    if (es_rat_format(r, tmp, need, &need)) snprintf(buf, cap, \"%s\", tmp);",
            "    else if (cap) buf[0] = '\\0';",
            "    free(tmp);",
            "}",
            "",
            "static inline void es_fmt_number_buf(char *buf, size_t cap, es_exact_t v) {",
            "    if (!v.is_rat) { es_fmt_i64_commas(buf, cap, v.i64); return; }",
            "    es_fmt_rat_buf(buf, cap, v.rat);",
            "}",
            "",
            "static inline void es_fmt_money_buf(char *buf, size_t cap, es_exact_t v) {",
            "    if (!v.is_rat) {",
            "        uint64_t mag = v.i64 < 0 ? (uint64_t)(-(v.i64 + 1)) + 1 : (uint64_t)v.i64;",
            "        uint64_t dollars = mag / 100;",
            "        unsigned cents = (unsigned)(mag % 100);",
            "        char digits[32];",
            "        int len = snprintf(digits, sizeof(digits), \"%\" PRIu64, dollars);",
            "        size_t pos = 0;",
            "        if (v.i64 < 0 && pos + 1 < cap) buf[pos++] = '-';",
            "        if (pos + 1 < cap) buf[pos++] = '$';",
            "        for (int i = 0; i < len && pos + 1 < cap; ++i) {",
            "            if (i && (len - i) % 3 == 0 && pos + 1 < cap) buf[pos++] = ',';",
            "            if (pos + 1 < cap) buf[pos++] = digits[i];",
            "        }",
            "        if (cents && pos + 3 < cap) pos += (size_t)snprintf(buf + pos, cap - pos, \".%02u\", cents);",
            "        if (cap) buf[pos < cap ? pos : cap - 1] = '\\0';",
            "        return;",
            "    }",
            "    es_money_t *one = NULL, *m = NULL;",
            "    int64_t need = 0;",
            "    bool ok = es_money_create_cents(100, &one) && es_money_scale_rational(one, v.rat, &m);",
            "    es_money_destroy(one);",
            "    if (!ok) { es_money_destroy(m); if (cap) buf[0] = '\\0'; return; }",
            "    es_money_format(m, NULL, 0, &need);",
            "    if (need <= 0) { es_money_destroy(m); if (cap) buf[0] = '\\0'; return; }",
            "    char *tmp = malloc((size_t)need);",
            "    if (tmp && es_money_format(m, tmp, need, &need)) snprintf(buf, cap, \"%s\", tmp);",
            "    else if (cap) buf[0] = '\\0';",
            "    free(tmp);",
            "    es_money_destroy(m);",
            "}",
            "",
            "static inline void es_fmt_percent_buf(char *buf, size_t cap, es_exact_t v) {",
            "    if (!v.is_rat && v.i64 % 100 == 0) {",
            "        es_fmt_i64_commas(buf, cap, v.i64 / 100);",
            "        size_t n = strlen(buf);",
            "        if (n + 1 < cap) { buf[n] = '%'; buf[n + 1] = '\\0'; }",
            "        return;",
            "    }",
            "    es_rat_t *r = NULL, *h = NULL, *p = NULL;",
            "    bool ok = es_ex_to_rat(v, 10000, &r) && es_rat_create(100, 1, &h) && es_rat_multiply(r, h, &p);",
            "    es_rat_destroy(r); es_rat_destroy(h);",
            "    if (!ok) { es_rat_destroy(p); if (cap) buf[0] = '\\0'; return; }",
            "    es_fmt_rat_buf(buf, cap, p);",
            "    es_rat_destroy(p);",
            "    size_t n = strlen(buf);",
            "    if (n + 1 < cap) { buf[n] = '%'; buf[n + 1] = '\\0'; }",
            "}",
            "",
            "static inline bool es_print_number(FILE *out, es_exact_t v) {",
            "    char buf[256];",
            "    if (!v.is_rat) { es_fmt_i64_commas(buf, sizeof(buf), v.i64); fputs(buf, out); return true; }",
            "    int64_t need = 0;",
            "    es_rat_format(v.rat, NULL, 0, &need);",
            "    if (need <= 0) return false;",
            "    char *tmp = malloc((size_t)need);",
            "    if (!tmp) return false;",
            "    bool ok = es_rat_format(v.rat, tmp, need, &need);",
            "    if (ok) fputs(tmp, out);",
            "    free(tmp);",
            "    return ok;",
            "}",
            "",
            "static inline bool es_print_money(FILE *out, es_exact_t v) {",
            "    if (!v.is_rat) {",
            "        char buf[64];",
            "        es_fmt_money_buf(buf, sizeof(buf), v);",
            "        fputs(buf, out);",
            "        return true;",
            "    }",
            "    es_money_t *one = NULL, *m = NULL;",
            "    int64_t need = 0;",
            "    bool ok = es_money_create_cents(100, &one) && es_money_scale_rational(one, v.rat, &m);",
            "    es_money_destroy(one);",
            "    if (!ok) { es_money_destroy(m); return false; }",
            "    es_money_format(m, NULL, 0, &need);",
            "    if (need <= 0) { es_money_destroy(m); return false; }",
            "    char *tmp = malloc((size_t)need);",
            "    if (!tmp) { es_money_destroy(m); return false; }",
            "    ok = es_money_format(m, tmp, need, &need);",
            "    if (ok) fputs(tmp, out);",
            "    free(tmp);",
            "    es_money_destroy(m);",
            "    return ok;",
            "}",
            "",
            "static inline bool es_print_percent(FILE *out, es_exact_t v) {",
            "    if (!v.is_rat && v.i64 % 100 == 0) {",
            "        char buf[64];",
            "        es_fmt_percent_buf(buf, sizeof(buf), v);",
            "        fputs(buf, out);",
            "        return true;",
            "    }",
            "    es_rat_t *r = NULL, *h = NULL, *p = NULL;",
            "    bool ok = es_ex_to_rat(v, 10000, &r) && es_rat_create(100, 1, &h) && es_rat_multiply(r, h, &p);",
            "    es_rat_destroy(r); es_rat_destroy(h);",
            "    if (!ok) { es_rat_destroy(p); return false; }",
            "    int64_t need = 0;",
            "    es_rat_format(p, NULL, 0, &need);",
            "    if (need <= 0) { es_rat_destroy(p); return false; }",
            "    char *tmp = malloc((size_t)need);",
            "    if (!tmp) { es_rat_destroy(p); return false; }",
            "    ok = es_rat_format(p, tmp, need, &need);",
            "    if (ok) { fputs(tmp, out); fputc('%', out); }",
            "    free(tmp);",
            "    es_rat_destroy(p);",
            "    return ok;",
            "}",
            "",
        ])
        for cname, cset in self.choice_sets.items():
            displays = cset.displays or cset.choices
            entries = ", ".join(_c_str(d) for d in displays)
            lines.append(f"static const char *const es_choice_{_ident(cname)}[] = {{ {entries} }};")
        if self.choice_sets:
            lines.append("")
        for kname in self.kind_order:
            sc = self.schemas[kname]
            tids = ", ".join(str(self.schemas[d].table_id) for d in sc.descendants)
            lines.append(f"static const int64_t es_tables_{_ident(kname)}[] = {{ {tids} }};")
        if self.kind_order:
            lines.append("")
        lines.append(f"static bool es_rule_active[{max(1, len(self.rule_defs))}];")
        for tkey in sorted(self.named_things):
            lines.append(f"static int64_t es_thing_{_ident(tkey)} = 0;")
        for gname, gtype in sorted(self.global_vars.items()):
            lines.append(f"static {self._c_type(gtype)} es_glob_{_ident(gname)} = {self._default_c_init(gtype)};")
        lines.append("")
        return lines

    def _emit_fmt_to_buf(self, expr_c: str, vtype: str, buf_name: str, lines: list[str], ind: str):
        plain = base(vtype)
        if plain == "number":
            lines.append(f"{ind}es_fmt_number_buf({buf_name}, sizeof({buf_name}), {expr_c});")
        elif plain == "money":
            lines.append(f"{ind}es_fmt_money_buf({buf_name}, sizeof({buf_name}), {expr_c});")
        elif plain == "percent":
            lines.append(f"{ind}es_fmt_percent_buf({buf_name}, sizeof({buf_name}), {expr_c});")
        elif _is_bool_type(plain):
            lines.append(f"{ind}snprintf({buf_name}, sizeof({buf_name}), \"%s\", ({expr_c}) ? \"yes\" : \"no\");")
        elif plain in self.choice_sets:
            lines.append(f"{ind}snprintf({buf_name}, sizeof({buf_name}), \"%s\", es_choice_{_ident(plain)}[{expr_c}]);")
        elif plain in self.schemas:
            nb = self._tmp("fnb")
            lines.append(f"{ind}char {nb}[128];")
            lines.append(f"{ind}snprintf({buf_name}, sizeof({buf_name}), \"%s\", es_name_get(ctx, {expr_c}, {nb}, sizeof({nb})));")
        else:
            lines.append(f"{ind}snprintf({buf_name}, sizeof({buf_name}), \"%s\", {expr_c});")

    def _emit_rule_checkers(self) -> list[str]:
        lines = []
        for kname, rule, rid in self.rule_defs:
            lines.append(f"static bool es_rule_check_{rid}(es_ctx_t *ctx, int64_t h_self) {{")
            lines.append("    bool ok = true;")
            fail_label = self._label("rfail")
            local_env = {kname: kname}
            local_c = {kname: "h_self"}
            expr_c, _expr_t, cleanup = self._emit_expr(rule.sym, local_env, local_c, lines, fail_label, "    ")
            lines.append(f"    ok = ({expr_c});")
            lines.extend(cleanup)
            lines.append("    return ok;")
            lines.append(f"{fail_label}:")
            lines.append("    return false;")
            lines.append("}")
            lines.append("")
        for kname in self.kind_order:
            lines.append(f"static inline int es_find_broken_rule_{_ident(kname)}(es_ctx_t *ctx, int64_t h) {{")
            anc_rules = self._rules_for_kind_and_ancestors(kname)
            for _rk, _rule, rid in anc_rules:
                lines.append(f"    if (es_rule_active[{rid}] && !es_rule_check_{rid}(ctx, h)) return {rid};")
            lines.append("    (void)ctx; (void)h;")
            lines.append("    return -1;")
            lines.append("}")
            lines.append("")
        lines.append("static inline int es_find_broken_rule_any(es_ctx_t *ctx, int64_t h) {")
        lines.append("    int64_t tid = (int64_t)(((uint64_t)h) >> 48);")
        for kname in self.kind_order:
            sc = self.schemas[kname]
            lines.append(f"    if (tid == {sc.table_id}) return es_find_broken_rule_{_ident(kname)}(ctx, h);")
        lines.append("    return -1;")
        lines.append("}")
        lines.append("")
        if self.uses_remove:
            lines.extend(self._emit_remove_helper())
        return lines

    def _emit_remove_helper(self) -> list[str]:
        ref_cols: list[tuple[str, int, str, int, bool, bool]] = []
        for kname in self.kind_order:
            sc = self.schemas[kname]
            for fname, ftype in sc.fields.items():
                target_base = base(ftype)
                if target_base in self.schemas:
                    ref_cols.append((
                        kname,
                        sc.table_id,
                        fname,
                        sc.col_ids[fname],
                        fname in sc.optional_fields,
                        fname in sc.permanent_fields,
                    ))
        lines = [
            "static bool es_remove_checked(es_ctx_t *ctx, int64_t h) {",
            "    bool alive = false;",
            "    if (h == 0 || !es_world_has_thing(ctx->world, h, &alive) || !alive) {",
            "        es_fail_removed(ctx, h);",
            "        return false;",
            "    }",
        ]
        if ref_cols:
            lines.extend([
                "    typedef struct { int64_t owner; int64_t col; const char *fname; bool may_clear; } es_ref_hit_t;",
                "    es_ref_hit_t *hits = NULL;",
                "    size_t hit_count = 0, hit_cap = 0, blocking = 0;",
                "    es_col_pred_t pred;",
                "    pred.op = ES_CMP_EQ;",
                "    pred.rhs_i64 = h;",
                "    pred.rhs_rat = NULL;",
                "    pred.scale = 1;",
            ])
            for _kname, tid, fname, col_id, is_optional, is_perm in ref_cols:
                may_clear = "true" if (is_optional and not is_perm) else "false"
                lines.extend([
                    "    {",
                    f"        int64_t tarr[1] = {{ {tid} }};",
                    f"        pred.column = {col_id};",
                    "        int64_t *hs = NULL; size_t hc = 0;",
                    "        if (!es_world_filter_handles(ctx->world, tarr, 1, NULL, 0, NULL, 0, &pred, 1, &hs, &hc)) { free(hits); es_fail(ctx, \"Removal check failed.\"); return false; }",
                    "        for (size_t i = 0; i < hc; ++i) {",
                    "            if (hs[i] == h) continue;",
                    "            if (hit_count == hit_cap) {",
                    "                hit_cap = hit_cap ? hit_cap * 2 : 8;",
                    "                es_ref_hit_t *nh = realloc(hits, hit_cap * sizeof(es_ref_hit_t));",
                    "                if (!nh) { free(hs); free(hits); es_fail(ctx, \"Out of memory.\"); return false; }",
                    "                hits = nh;",
                    "            }",
                    f"            hits[hit_count].owner = hs[i]; hits[hit_count].col = {col_id}; hits[hit_count].fname = {_c_str(fname)}; hits[hit_count].may_clear = {may_clear};",
                    f"            if (!{may_clear}) blocking++;",
                    "            hit_count++;",
                    "        }",
                    "        free(hs);",
                    "    }",
                ])
            lines.extend([
                "    if (blocking > 0) {",
                "        char list_buf[512];",
                "        size_t pos = 0, seen = 0;",
                "        list_buf[0] = '\\0';",
                "        for (size_t i = 0; i < hit_count; ++i) {",
                "            if (hits[i].may_clear) continue;",
                "            const char *sep = !seen ? \"\" : (seen + 1 == blocking ? \" and \" : \", \");",
                "            char ob[128];",
                "            const char *onm = es_name_get(ctx, hits[i].owner, ob, sizeof(ob));",
                "            pos += (size_t)snprintf(list_buf + pos, sizeof(list_buf) - pos, \"%s%s's %s\", sep, onm, hits[i].fname);",
                "            seen++;",
                "        }",
                "        char nb[128], msg[1024];",
                "        const char *nm = es_name_get(ctx, h, nb, sizeof(nb));",
                "        snprintf(msg, sizeof(msg), \"I can't remove %s while %s %s\", nm, list_buf, blocking == 1 ? \"still points at it.\" : \"still point at it.\");",
                "        free(hits);",
                "        es_fail_ex(ctx, msg, \"Change or remove those first, or describe the property with \\\"if any\\\".\", ES_T_REMOVED, true);",
                "        return false;",
                "    }",
                "    for (size_t i = 0; i < hit_count; ++i) {",
                "        if (!es_world_set_u64(ctx->world, hits[i].owner, hits[i].col, 0)) { free(hits); es_fail(ctx, \"Could not clear reference.\"); return false; }",
                "    }",
                "    for (size_t i = 0; i < hit_count; ++i) {",
                "        int br = es_find_broken_rule_any(ctx, hits[i].owner);",
                "        if (br >= 0) {",
                "            for (size_t j = 0; j < hit_count; ++j) es_world_set_u64(ctx->world, hits[j].owner, hits[j].col, (uint64_t)h);",
                "            char nb[128], ob[128], msg[512], hint[512];",
                "            const char *nm = es_name_get(ctx, h, nb, sizeof(nb));",
                "            const char *onm = es_name_get(ctx, hits[i].owner, ob, sizeof(ob));",
                "            snprintf(msg, sizeof(msg), \"Removing %s would break a rule: \\\"%s\\\"\", nm, es_rule_texts[br]);",
                "            snprintf(hint, sizeof(hint), \"(%s's %s would become nothing.)\", onm, hits[i].fname);",
                "            free(hits);",
                "            es_fail_ex(ctx, msg, hint, ES_T_RULE, true);",
                "            return false;",
                "        }",
                "    }",
                "    free(hits);",
            ])
        lines.extend([
            "    if (!es_world_remove_thing(ctx->world, h)) {",
            "        es_fail_removed(ctx, h);",
            "        return false;",
            "    }",
            "    return true;",
            "}",
            "",
        ])
        return lines

    def _rules_for_kind_and_ancestors(self, kind_name: str):
        ancs = set()
        cur = kind_name
        while cur is not None:
            ancs.add(cur)
            cur = self.schemas[cur].parent
        return [entry for entry in self.rule_defs if entry[0] in ancs]

    def _rules_affecting_field(self, kind_name: str, field_name: str):
        relevant_kinds = set(self.schemas[kind_name].descendants)
        cur = self.schemas[kind_name].parent
        while cur is not None:
            relevant_kinds.add(cur)
            cur = self.schemas[cur].parent
        out = []
        for rk, rule, rid in self.rule_defs:
            if rk not in relevant_kinds:
                continue
            rprops = getattr(rule, "props", None) or ((rule.prop,) if rule.prop else ())
            if not rprops or field_name in rprops:
                out.append((rk, rule, rid))
        return out

    def _emit_expr(self, node, env_types: dict[str, str], env_c: dict[str, str], lines: list[str], fail_label: str, ind: str):
        """Emit C statements computing node, returning (c_expr, type_name, cleanup_lines)."""
        if node is None:
            self._refuse("Unsupported expression without symbolic form.")
        if isinstance(node, SConst):
            t = node.type_
            if node.value is None:
                return ("0", t, [])
            if _is_exact_type(t):
                frac = Fraction(node.value)
                scale = _scale_for(t)
                scaled = _frac_to_scaled_i64(frac, scale)
                if scaled is not None:
                    return (f"es_ex_i64({_i64_lit(scaled)})", t, [])
                tmp = self._tmp("rc")
                rat = self._tmp("rr")
                if not (_I64_MIN <= frac.numerator <= _I64_MAX and 0 < frac.denominator <= _I64_MAX):
                    self._refuse("Numeric literal exceeds 64-bit numerator/denominator range.")
                lines.append(f"{ind}es_rat_t *{rat} = NULL;")
                lines.append(f"{ind}if (!es_rat_create({_i64_lit(frac.numerator)}, {_i64_lit(frac.denominator)}, &{rat})) {{ es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                lines.append(f"{ind}es_exact_t {tmp} = es_ex_rat({rat});")
                return (tmp, t, [f"{ind}es_ex_free(&{tmp});"])
            if _is_bool_type(t):
                return ("true" if node.value else "false", "yes or no", [])
            if t == "text":
                return (_c_str(str(node.value)), "text", [])
            plain = base(t)
            if plain in self.choice_sets:
                idx = self.choice_sets[plain].choices.index(str(node.value).casefold())
                return (_i64_lit(idx), plain, [])
            if plain in self.schemas:
                key = str(node.value)
                if key not in self.named_things:
                    self._refuse(f'Unknown named thing "{key}".')
                return (f"es_thing_{_ident(key)}", plain, [])
            self._refuse(f'Unsupported constant type "{t}".')

        if isinstance(node, SVar):
            slot = node.slot
            if slot == PROBLEM:
                return ("ctx->caught_msg", "text", [])
            if slot == PROBLEM_ERROR:
                self._refuse("Re-raising the caught problem is not yet supported in columnar native builds.")
            if slot in env_c:
                t = env_types[slot]
                if _is_exact_type(t):
                    tmp = self._tmp("vc")
                    lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({env_c[slot]}, &{tmp})) {{ es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                    return (tmp, t, [f"{ind}es_ex_free(&{tmp});"])
                return (env_c[slot], t, [])
            if slot in self.global_vars:
                t = self.global_vars[slot]
                gv = f"es_glob_{_ident(slot)}"
                if _is_exact_type(t):
                    tmp = self._tmp("gc")
                    lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({gv}, &{tmp})) {{ es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                    return (tmp, t, [f"{ind}es_ex_free(&{tmp});"])
                return (gv, t, [])
            if isinstance(slot, str) and slot in self.named_things:
                return (f"es_thing_{_ident(slot)}", self.named_things[slot], [])
            self._refuse(f'Unknown variable "{node.name}".')

        if isinstance(node, SField):
            h_expr, h_type, h_clean = self._emit_expr(node.target, env_types, env_c, lines, fail_label, ind)
            kname = base(h_type)
            if kname not in self.schemas or node.prop not in self.schemas[kname].col_ids:
                self._refuse(f'Unsupported property "{node.prop}" on "{h_type}".')
            col_id = self.schemas[kname].col_ids[node.prop]
            ftype = self.schemas[kname].fields[node.prop]
            htmp = self._tmp("h")
            lines.append(f"{ind}int64_t {htmp} = {h_expr};")
            lines.extend(h_clean)
            if _is_exact_type(ftype):
                tmp = self._tmp("fv")
                lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
                lines.append(f"{ind}if ({htmp} == 0 || !es_world_get_exact(ctx->world, {htmp}, {col_id}, &{tmp})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
                return (tmp, ftype, [f"{ind}es_ex_free(&{tmp});"])
            utmp = self._tmp("fu")
            lines.append(f"{ind}uint64_t {utmp} = 0;")
            lines.append(f"{ind}if ({htmp} == 0 || !es_world_get_u64(ctx->world, {htmp}, {col_id}, &{utmp})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
            if _is_bool_type(ftype):
                return (f"({utmp} != 0)", "yes or no", [])
            return (f"((int64_t){utmp})", ftype, [])

        if isinstance(node, SAdj):
            h_expr, h_type, h_clean = self._emit_expr(node.target, env_types, env_c, lines, fail_label, ind)
            kname = base(h_type)
            if kname not in self.schemas:
                self._refuse(f'Unsupported adjective target "{h_type}".')
            sc = self.schemas[kname]
            if node.adj not in sc.adjs:
                self._refuse(f'Computed or unknown adjective "{node.adj}" on "{sc.word}" is not yet supported in columnar native builds.')
            adj_id = sc.adjs[node.adj]
            htmp = self._tmp("ah")
            btmp = self._tmp("ab")
            lines.append(f"{ind}int64_t {htmp} = {h_expr};")
            lines.extend(h_clean)
            lines.append(f"{ind}bool {btmp} = false;")
            lines.append(f"{ind}if ({htmp} == 0 || !es_world_has_adjective(ctx->world, {htmp}, {adj_id}, &{btmp})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
            return (btmp, "yes or no", [])

        if isinstance(node, SWhether):
            return self._emit_expr(node.cond, env_types, env_c, lines, fail_label, ind)

        if isinstance(node, SNot):
            v, _t, cl = self._emit_expr(node.inner, env_types, env_c, lines, fail_label, ind)
            tmp = self._tmp("not")
            lines.append(f"{ind}bool {tmp} = !({v});")
            lines.extend(cl)
            return (tmp, "yes or no", [])

        if isinstance(node, SBool):
            tmp = self._tmp("bl")
            init = "true" if node.op == "and" else "false"
            lines.append(f"{ind}bool {tmp} = {init};")
            for part in node.parts:
                if node.op == "and":
                    lines.append(f"{ind}if ({tmp}) {{")
                else:
                    lines.append(f"{ind}if (!{tmp}) {{")
                pv, _pt, pcl = self._emit_expr(part, env_types, env_c, lines, fail_label, ind + "    ")
                lines.append(f"{ind}    {tmp} = ({pv});")
                lines.extend(pcl)
                lines.append(f"{ind}}}")
            return (tmp, "yes or no", [])

        if isinstance(node, SIsNone):
            v, _t, cl = self._emit_expr(node.target, env_types, env_c, lines, fail_label, ind)
            tmp = self._tmp("nn")
            lines.append(f"{ind}bool {tmp} = (({v}) == 0);")
            lines.extend(cl)
            return (tmp, "yes or no", [])

        if isinstance(node, SIsKind):
            if node.kind not in self.schemas:
                self._refuse(f'Unknown kind "{node.kind}" in kind check.')
            v, _t, cl = self._emit_expr(node.target, env_types, env_c, lines, fail_label, ind)
            htmp = self._tmp("kh")
            ttmp = self._tmp("kt")
            btmp = self._tmp("kb")
            lines.append(f"{ind}int64_t {htmp} = {v};")
            lines.extend(cl)
            lines.append(f"{ind}bool {btmp} = false;")
            lines.append(f"{ind}if ({htmp} == 0 || !es_world_has_thing(ctx->world, {htmp}, &{btmp}) || !{btmp}) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
            lines.append(f"{ind}int64_t {ttmp} = (int64_t)(((uint64_t){htmp}) >> 48);")
            checks = " || ".join(f"{ttmp} == {self.schemas[d].table_id}" for d in self.schemas[node.kind].descendants)
            lines.append(f"{ind}{btmp} = ({checks});")
            return (btmp, "yes or no", [])

        if isinstance(node, SNeg):
            if isinstance(node.inner, SConst) and node.inner.value is not None and _is_exact_type(node.inner.type_):
                return self._emit_expr(SConst(-Fraction(node.inner.value), node.inner.type_), env_types, env_c, lines, fail_label, ind)
            v, t, cl = self._emit_expr(node.inner, env_types, env_c, lines, fail_label, ind)
            if not _is_exact_type(t):
                self._refuse(f'Cannot negate non-numeric type "{t}".')
            tmp = self._tmp("neg")
            lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
            lines.append(f"{ind}if (!es_ex_neg({v}, {_scale_for(t)}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in cl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            lines.extend(cl)
            return (tmp, t, [f"{ind}es_ex_free(&{tmp});"])

        if isinstance(node, SAbs):
            v, t, cl = self._emit_expr(node.inner, env_types, env_c, lines, fail_label, ind)
            if not _is_exact_type(t):
                self._refuse(f'Cannot take absolute value of "{t}".')
            tmp = self._tmp("abs")
            lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
            lines.append(f"{ind}if (!es_ex_abs({v}, {_scale_for(t)}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in cl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            lines.extend(cl)
            return (tmp, t, [f"{ind}es_ex_free(&{tmp});"])

        if isinstance(node, SBin):
            lv, lt, lcl = self._emit_expr(node.left, env_types, env_c, lines, fail_label, ind)
            rv, rt, rcl = self._emit_expr(node.right, env_types, env_c, lines, fail_label, ind)
            out_t = node.type_
            if not (_is_exact_type(lt) and _is_exact_type(rt) and _is_exact_type(out_t)):
                self._refuse(f'Unsupported binary operation "{node.op}" on "{lt}" and "{rt}".')
            tmp = self._tmp("bin")
            lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
            both_clean = "".join(c.strip() + " " for c in (*lcl, *rcl))
            if node.op == "+":
                lines.append(f"{ind}if (!es_ex_add({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, {_scale_for(out_t)}, &{tmp})) {{ {both_clean}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            elif node.op == "-":
                lines.append(f"{ind}if (!es_ex_sub({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, {_scale_for(out_t)}, &{tmp})) {{ {both_clean}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            elif node.op == "*":
                lines.append(f"{ind}if (!es_ex_mul({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, {_scale_for(out_t)}, &{tmp})) {{ {both_clean}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            elif node.op == "/":
                rc = self._tmp("drc")
                div_hint = detail_of(node).get("hint") or ""
                lines.append(f"{ind}int {rc} = es_ex_div({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, {_scale_for(out_t)}, &{tmp});")
                lines.append(f"{ind}if ({rc} == -2) {{ {both_clean}es_fail_ex(ctx, \"I can't divide by zero.\", {_c_str(div_hint)}, ES_T_ZERO, true); goto {fail_label}; }}")
                lines.append(f"{ind}if ({rc} < 0) {{ {both_clean}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            else:
                self._refuse(f'Unsupported arithmetic operator "{node.op}".')
            lines.extend(lcl)
            lines.extend(rcl)
            return (tmp, out_t, [f"{ind}es_ex_free(&{tmp});"])

        if isinstance(node, SMinMax):
            lv, lt, lcl = self._emit_expr(node.left, env_types, env_c, lines, fail_label, ind)
            rv, rt, rcl = self._emit_expr(node.right, env_types, env_c, lines, fail_label, ind)
            ordv = self._tmp("mo")
            tmp = self._tmp("mm")
            both_clean = "".join(c.strip() + " " for c in (*lcl, *rcl))
            lines.append(f"{ind}int64_t {ordv} = 0;")
            lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
            lines.append(f"{ind}if (!es_ex_cmp({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, &{ordv})) {{ {both_clean}es_fail(ctx, \"Comparison failed.\"); goto {fail_label}; }}")
            pick_left = f"{ordv} <= 0" if node.op == "min" else f"{ordv} >= 0"
            lines.append(f"{ind}if (!es_ex_copy(({pick_left}) ? ({lv}) : ({rv}), &{tmp})) {{ {both_clean}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            lines.extend(lcl)
            lines.extend(rcl)
            return (tmp, node.type_, [f"{ind}es_ex_free(&{tmp});"])

        if isinstance(node, SCmp):
            lv, lt, lcl = self._emit_expr(node.left, env_types, env_c, lines, fail_label, ind)
            rv, rt, rcl = self._emit_expr(node.right, env_types, env_c, lines, fail_label, ind)
            both_clean = "".join(c.strip() + " " for c in (*lcl, *rcl))
            tmp = self._tmp("cmp")
            if _is_exact_type(lt) and _is_exact_type(rt):
                ordv = self._tmp("co")
                lines.append(f"{ind}int64_t {ordv} = 0;")
                lines.append(f"{ind}if (!es_ex_cmp({lv}, {_scale_for(lt)}, {rv}, {_scale_for(rt)}, &{ordv})) {{ {both_clean}es_fail(ctx, \"Comparison failed.\"); goto {fail_label}; }}")
                lines.append(f"{ind}bool {tmp} = ({ordv} {node.op} 0);")
            elif lt == "text" and rt == "text":
                if node.op == "==":
                    lines.append(f"{ind}bool {tmp} = (strcmp({lv}, {rv}) == 0);")
                elif node.op == "!=":
                    lines.append(f"{ind}bool {tmp} = (strcmp({lv}, {rv}) != 0);")
                else:
                    self._refuse(f'Unsupported text comparison "{node.op}".')
            else:
                if node.op not in ("==", "!="):
                    self._refuse(f'Unsupported comparison "{node.op}" on "{lt}" and "{rt}".')
                lines.append(f"{ind}bool {tmp} = (({lv}) {node.op} ({rv}));")
            lines.extend(lcl)
            lines.extend(rcl)
            return (tmp, "yes or no", [])

        if isinstance(node, SBetween):
            return self._emit_expr(
                SBool("and", (SCmp(">=", node.val, node.lo), SCmp("<=", node.val, node.hi))),
                env_types, env_c, lines, fail_label, ind,
            )

        if isinstance(node, SIn):
            parts = tuple(SCmp("==", node.val, opt) for opt in node.options)
            return self._emit_expr(SBool("or", parts), env_types, env_c, lines, fail_label, ind)

        if isinstance(node, SOrElse):
            lv, lt, lcl = self._emit_expr(node.left, env_types, env_c, lines, fail_label, ind)
            if _is_exact_type(lt):
                self._refuse("Optional scalar 'or else' is not supported in columnar native builds.")
            tmp = self._tmp("oe")
            lines.append(f"{ind}{self._c_type(node.type_)} {tmp} = {lv};")
            lines.extend(lcl)
            lines.append(f"{ind}if ({tmp} == 0) {{")
            rv, _rt, rcl = self._emit_expr(node.right, env_types, env_c, lines, fail_label, ind + "    ")
            lines.append(f"{ind}    {tmp} = {rv};")
            lines.extend(rcl)
            lines.append(f"{ind}}}")
            return (tmp, node.type_, [])

        if isinstance(node, SCond):
            cv, _ct, ccl = self._emit_expr(node.cond, env_types, env_c, lines, fail_label, ind)
            tmp = self._tmp("cd")
            ctype = self._c_type(node.type_)
            lines.append(f"{ind}{ctype} {tmp} = {self._default_c_init(node.type_)};")
            lines.append(f"{ind}if ({cv}) {{")
            lines.extend("    " + c for c in ccl)
            tv, _tt, tcl = self._emit_expr(node.then_expr, env_types, env_c, lines, fail_label, ind + "    ")
            if _is_exact_type(node.type_):
                lines.append(f"{ind}    if (!es_ex_copy({tv}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in tcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            else:
                lines.append(f"{ind}    {tmp} = {tv};")
            lines.extend(tcl)
            lines.append(f"{ind}}} else {{")
            lines.extend("    " + c for c in ccl)
            fv, _ft, fcl = self._emit_expr(node.else_expr, env_types, env_c, lines, fail_label, ind + "    ")
            if _is_exact_type(node.type_):
                lines.append(f"{ind}    if (!es_ex_copy({fv}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in fcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            else:
                lines.append(f"{ind}    {tmp} = {fv};")
            lines.extend(fcl)
            lines.append(f"{ind}}}")
            return (tmp, node.type_, [f"{ind}es_ex_free(&{tmp});"] if _is_exact_type(node.type_) else [])

        if isinstance(node, SIsWhole):
            self._refuse("Columnar native build does not yet support whole-number checks on exact values.")

        if isinstance(node, SQuant):
            group = detail_of(node).get("group")
            if node.domain != "exists" or node.quant not in ("some", "no") or group is None:
                self._refuse(
                    f'Quantifier "{node.quant}" ({node.domain}) without symbolic group detail is not supported in columnar native builds.',
                    node.line,
                )
            self.has_column_query = True
            spec = self._group_spec_from_detail(group, node.line)
            table_args, filter_args, fclean = self._emit_group_filter_args(spec, env_types, env_c, lines, fail_label, ind)
            cnt = self._tmp("qcnt")
            btmp = self._tmp("qb")
            lines.append(f"{ind}int64_t {cnt} = 0;")
            lines.append(f"{ind}if (!es_world_count_matching(ctx->world, {table_args}, {filter_args}, &{cnt})) {{ {''.join(c.strip() + ' ' for c in fclean)}es_fail(ctx, \"Quantifier scan failed.\"); goto {fail_label}; }}")
            lines.extend(fclean)
            cmp_expr = f"{cnt} > 0" if node.quant == "some" else f"{cnt} == 0"
            lines.append(f"{ind}bool {btmp} = ({cmp_expr});")
            return (btmp, "yes or no", [])

        if isinstance(node, SUnknown):
            exact = detail_of(node).get("exact")
            if isinstance(exact, tuple) and len(exact) == 2:
                form, parts = exact
                if form == "count" and isinstance(parts, tuple) and len(parts) == 1 and isinstance(parts[0], dict):
                    self.has_column_query = True
                    spec = self._group_spec_from_detail(parts[0], None)
                    table_args, filter_args, fclean = self._emit_group_filter_args(spec, env_types, env_c, lines, fail_label, ind)
                    cnt = self._tmp("cnt")
                    lines.append(f"{ind}int64_t {cnt} = 0;")
                    lines.append(f"{ind}if (!es_world_count_matching(ctx->world, {table_args}, {filter_args}, &{cnt})) {{ {''.join(c.strip() + ' ' for c in fclean)}es_fail(ctx, \"Count failed.\"); goto {fail_label}; }}")
                    lines.extend(fclean)
                    return (f"es_ex_i64({cnt})", "number", [])
                if form == "total property" and isinstance(parts, tuple) and len(parts) == 3 and isinstance(parts[0], dict):
                    group, item_slot, prop_expr = parts
                    if isinstance(prop_expr, SField) and isinstance(prop_expr.target, SVar) and prop_expr.target.slot == item_slot:
                        self.has_column_query = True
                        spec = self._group_spec_from_detail(group, None)
                        sc = self.schemas[spec.kind]
                        if prop_expr.prop not in sc.fields:
                            self._refuse(f'Unknown property "{prop_expr.prop}" on "{sc.word}" in total.')
                        ftype = sc.fields[prop_expr.prop]
                        if not _is_exact_type(ftype):
                            self._refuse(f'Cannot sum non-numeric property "{prop_expr.prop}" ({ftype}).')
                        if ftype == "money":
                            self.has_bulk_money_ops = True
                        table_args, filter_args, fclean = self._emit_group_filter_args(spec, env_types, env_c, lines, fail_label, ind)
                        stmp = self._tmp("sum")
                        lines.append(f"{ind}es_exact_t {stmp} = {{ false, 0, NULL }};")
                        lines.append(f"{ind}if (!es_world_sum_column(ctx->world, {table_args}, {sc.col_ids[prop_expr.prop]}, {_scale_for(ftype)}, {filter_args}, &{stmp})) {{ {''.join(c.strip() + ' ' for c in fclean)}es_fail(ctx, \"Sum failed.\"); goto {fail_label}; }}")
                        lines.extend(fclean)
                        return (stmp, ftype, [f"{ind}es_ex_free(&{stmp});"])
                if form == "condition" and isinstance(parts, tuple) and len(parts) == 1:
                    return self._emit_expr(parts[0], env_types, env_c, lines, fail_label, ind)
            self._refuse(f'Unsupported expression (SUnknown) in columnar native build.')

        self._refuse(f'Unsupported expression ({type(node).__name__}) in columnar native build.')

    def _emit_group_filter_args(self, spec: _GroupSpec, env_types: dict[str, str], env_c: dict[str, str], lines: list[str], fail_label: str, ind: str):
        sc = self.schemas[spec.kind]
        t_arr = f"es_tables_{_ident(spec.kind)}"
        t_cnt = len(sc.descendants)
        cleanup: list[str] = []
        if spec.pos_adjs:
            pos_name = self._tmp("pos")
            ids = ", ".join(str(sc.adjs[a]) for a in spec.pos_adjs)
            lines.append(f"{ind}const int64_t {pos_name}[] = {{ {ids} }};")
            pos_arg = f"{pos_name}, {len(spec.pos_adjs)}"
        else:
            pos_arg = "NULL, 0"
        if spec.neg_adjs:
            neg_name = self._tmp("neg")
            ids = ", ".join(str(sc.adjs[a]) for a in spec.neg_adjs)
            lines.append(f"{ind}const int64_t {neg_name}[] = {{ {ids} }};")
            neg_arg = f"{neg_name}, {len(spec.neg_adjs)}"
        else:
            neg_arg = "NULL, 0"
        op_const = {
            "==": "ES_CMP_EQ",
            "!=": "ES_CMP_NE",
            "<": "ES_CMP_LT",
            "<=": "ES_CMP_LE",
            ">": "ES_CMP_GT",
            ">=": "ES_CMP_GE",
        }
        if spec.preds:
            pred_name = self._tmp("preds")
            lines.append(f"{ind}es_col_pred_t {pred_name}[{len(spec.preds)}];")
            for idx, (fname, op, rhs_sym) in enumerate(spec.preds):
                col_id = sc.col_ids[fname]
                ftype = sc.fields[fname]
                rv, _rt, rcl = self._emit_expr(rhs_sym, env_types, env_c, lines, fail_label, ind)
                if _is_exact_type(ftype):
                    rv_var = self._tmp("pr")
                    lines.append(f"{ind}es_exact_t {rv_var} = {rv};")
                    lines.append(f"{ind}{pred_name}[{idx}].column = {col_id};")
                    lines.append(f"{ind}{pred_name}[{idx}].op = {op_const[op]};")
                    lines.append(f"{ind}{pred_name}[{idx}].rhs_i64 = {rv_var}.i64;")
                    lines.append(f"{ind}{pred_name}[{idx}].rhs_rat = {rv_var}.is_rat ? {rv_var}.rat : NULL;")
                    lines.append(f"{ind}{pred_name}[{idx}].scale = {_scale_for(ftype)};")
                    if rcl:
                        cleanup.extend(rcl)
                else:
                    if base(ftype) in self.schemas:
                        rh = self._tmp("prh")
                        ral = self._tmp("pra")
                        lines.append(f"{ind}int64_t {rh} = (int64_t)({rv});")
                        lines.append(f"{ind}if ({rh} != 0) {{ bool {ral} = false; if (!es_world_has_thing(ctx->world, {rh}, &{ral}) || !{ral}) {{ {''.join(c.strip() + ' ' for c in (*cleanup, *rcl))}es_fail_removed(ctx, {rh}); goto {fail_label}; }} }}")
                        lines.append(f"{ind}{pred_name}[{idx}].column = {col_id};")
                        lines.append(f"{ind}{pred_name}[{idx}].op = {op_const[op]};")
                        lines.append(f"{ind}{pred_name}[{idx}].rhs_i64 = {rh};")
                        lines.append(f"{ind}{pred_name}[{idx}].rhs_rat = NULL;")
                        lines.append(f"{ind}{pred_name}[{idx}].scale = 1;")
                    else:
                        lines.append(f"{ind}{pred_name}[{idx}].column = {col_id};")
                        lines.append(f"{ind}{pred_name}[{idx}].op = {op_const[op]};")
                        lines.append(f"{ind}{pred_name}[{idx}].rhs_i64 = (int64_t)({rv});")
                        lines.append(f"{ind}{pred_name}[{idx}].rhs_rat = NULL;")
                        lines.append(f"{ind}{pred_name}[{idx}].scale = 1;")
                    cleanup.extend(rcl)
            pred_arg = f"{pred_name}, {len(spec.preds)}"
        else:
            pred_arg = "NULL, 0"
        return f"{t_arr}, {t_cnt}", f"{pos_arg}, {neg_arg}, {pred_arg}", cleanup

    def _emit_print_value(self, node, vtype: str, stream: str, env_types: dict[str, str], env_c: dict[str, str], lines: list[str], fail_label: str, ind: str):
        if isinstance(node, SStrConcat):
            for part_expr, part_type in node.parts:
                self._emit_print_value(part_expr, part_type, stream, env_types, env_c, lines, fail_label, ind)
            return
        v, t, cl = self._emit_expr(node, env_types, env_c, lines, fail_label, ind)
        show_t = base(vtype or t)
        if show_t == "number":
            lines.append(f"{ind}if (!es_print_number({stream}, {v})) {{ {''.join(c.strip() + ' ' for c in cl)}es_fail(ctx, \"Format failed.\"); goto {fail_label}; }}")
        elif show_t == "money":
            lines.append(f"{ind}if (!es_print_money({stream}, {v})) {{ {''.join(c.strip() + ' ' for c in cl)}es_fail(ctx, \"Format failed.\"); goto {fail_label}; }}")
        elif show_t == "percent":
            lines.append(f"{ind}if (!es_print_percent({stream}, {v})) {{ {''.join(c.strip() + ' ' for c in cl)}es_fail(ctx, \"Format failed.\"); goto {fail_label}; }}")
        elif _is_bool_type(show_t):
            lines.append(f"{ind}fputs(({v}) ? \"yes\" : \"no\", {stream});")
        elif show_t == "text":
            lines.append(f"{ind}fputs({v}, {stream});")
        elif show_t in self.choice_sets:
            lines.append(f"{ind}fputs(es_choice_{_ident(show_t)}[{v}], {stream});")
        elif show_t in self.schemas:
            nb = self._tmp("pnb")
            lines.append(f"{ind}char {nb}[128];")
            lines.append(f"{ind}fputs(es_name_get(ctx, {v}, {nb}, sizeof({nb})), {stream});")
        else:
            self._refuse(f'Columnar native build cannot format "{show_t}" in Say.')
        lines.extend(cl)

    def _try_fuse_bulk_update(self, loop: SLoop, spec: _GroupSpec, env_types: dict[str, str], env_c: dict[str, str], lines: list[str], fail_label: str, ind: str) -> bool:
        if len(loop.body) != 1 or not loop.item_slot:
            return False
        st = loop.body[0]
        if not isinstance(st, SAssign) or st.target_kind != "field":
            return False
        if not (isinstance(st.target, SVar) and st.target.slot == loop.item_slot):
            return False
        if not isinstance(st.expr, SBin) or st.expr.op not in ("+", "-"):
            return False
        lhs = st.expr.left
        if not (isinstance(lhs, SField) and isinstance(lhs.target, SVar) and lhs.target.slot == loop.item_slot and lhs.prop == st.prop):
            return False
        rhs = st.expr.right
        if self._expr_mentions_slot(rhs, loop.item_slot):
            return False
        sc = self.schemas[spec.kind]
        ftype = sc.fields[st.prop]
        if not _is_exact_type(ftype):
            return False
        rules = self._rules_affecting_field(spec.kind, st.prop)
        has_min = False
        min_val = 0
        min_strict = False
        min_rid = -1
        has_max = False
        max_val = 0
        max_strict = False
        max_rid = -1
        strict_descendants = set(sc.descendants) - {spec.kind}
        for rk, rule, rid in rules:
            if rk in strict_descendants:
                return False
            bound = _extract_rule_bound(rule, rk, st.prop, ftype)
            if bound is None:
                return False
            if bound.has_min:
                if has_min:
                    return False
                has_min, min_val, min_strict, min_rid = True, bound.min_val, bound.min_strict, rid
            if bound.has_max:
                if has_max:
                    return False
                has_max, max_val, max_strict, max_rid = True, bound.max_val, bound.max_strict, rid

        if ftype == "money":
            self.has_bulk_money_ops = True
        stmt_lid = self._line_id(st.line or loop.line)
        dv, _dt, dcl = self._emit_expr(rhs, env_types, env_c, lines, fail_label, ind)
        delta_var = self._tmp("delta")
        lines.append(f"{ind}es_exact_t {delta_var} = {{ false, 0, NULL }};")
        if st.expr.op == "-":
            lines.append(f"{ind}if (!es_ex_neg({dv}, {_scale_for(ftype)}, &{delta_var})) {{ {''.join(c.strip() + ' ' for c in dcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
        else:
            lines.append(f"{ind}if (!es_ex_copy({dv}, &{delta_var})) {{ {''.join(c.strip() + ' ' for c in dcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
        lines.extend(dcl)

        table_args, filter_args, fclean = self._emit_group_filter_args(spec, env_types, env_c, lines, fail_label, ind)
        hmin = f"es_rule_active[{min_rid}]" if has_min else "false"
        hmax = f"es_rule_active[{max_rid}]" if has_max else "false"
        fh = self._tmp("fh")
        rc = self._tmp("brc")
        dord = self._tmp("do")
        lines.append(f"{ind}int64_t {fh} = 0;")
        lines.append(
            f"{ind}int {rc} = es_world_add_column_checked(ctx->world, {table_args}, "
            f"{sc.col_ids[st.prop]}, {_scale_for(ftype)}, {delta_var}, {filter_args}, "
            f"{hmin}, {_i64_lit(min_val)}, {'true' if min_strict else 'false'}, "
            f"{hmax}, {_i64_lit(max_val)}, {'true' if max_strict else 'false'}, &{fh});"
        )
        lines.extend(fclean)
        lines.append(f"{ind}if ({rc} == 0) {{")
        lines.append(f"{ind}    ctx->cur_line = {stmt_lid};")
        lines.append(f"{ind}    int64_t {dord} = 0;")
        lines.append(f"{ind}    es_ex_cmp({delta_var}, {_scale_for(ftype)}, es_ex_i64(0), {_scale_for(ftype)}, &{dord});")
        if has_min and has_max:
            rid_expr = f"({dord} < 0 ? {min_rid} : {max_rid})"
        elif has_min:
            rid_expr = str(min_rid)
        elif has_max:
            rid_expr = str(max_rid)
        else:
            rid_expr = "0"
        lines.append(f"{ind}    char es_bm[512], es_bh[512];")
        lines.append(f"{ind}    snprintf(es_bm, sizeof(es_bm), \"That would break a rule: \\\"%s\\\"\", es_rule_texts[{rid_expr}]);")
        if st.prop in sc.private_fields:
            lines.append(f"{ind}    snprintf(es_bh, sizeof(es_bh), \"{_SECRET_HINT}\");")
        else:
            oldv = self._tmp("bo")
            newv = self._tmp("bn")
            lines.append(f"{ind}    es_exact_t {oldv} = {{ false, 0, NULL }}, {newv} = {{ false, 0, NULL }};")
            lines.append(f"{ind}    char es_bo_s[256], es_bn_s[256], es_bnam[128];")
            lines.append(f"{ind}    es_bo_s[0] = '\\0'; es_bn_s[0] = '\\0';")
            lines.append(f"{ind}    if (es_world_get_exact(ctx->world, {fh}, {sc.col_ids[st.prop]}, &{oldv})) {{")
            lines.append(f"{ind}        es_ex_add({oldv}, {_scale_for(ftype)}, {delta_var}, {_scale_for(ftype)}, {_scale_for(ftype)}, &{newv});")
            self._emit_fmt_to_buf(oldv, ftype, "es_bo_s", lines, ind + "        ")
            self._emit_fmt_to_buf(newv, ftype, "es_bn_s", lines, ind + "        ")
            lines.append(f"{ind}        es_ex_free(&{oldv}); es_ex_free(&{newv});")
            lines.append(f"{ind}    }}")
            lines.append(f"{ind}    snprintf(es_bh, sizeof(es_bh), \"(%s's %s is %s and would become %s.)\", es_name_get(ctx, {fh}, es_bnam, sizeof(es_bnam)), {_c_str(st.prop)}, es_bo_s, es_bn_s);")
        lines.append(f"{ind}    es_ex_free(&{delta_var});")
        lines.append(f"{ind}    es_fail_ex(ctx, es_bm, es_bh, ES_T_RULE, true);")
        lines.append(f"{ind}    goto {fail_label};")
        lines.append(f"{ind}}}")
        lines.append(f"{ind}es_ex_free(&{delta_var});")
        lines.append(f"{ind}if ({rc} < 0) {{ es_fail(ctx, \"Column update failed.\"); goto {fail_label}; }}")
        return True

    def _expr_mentions_slot(self, node, slot: str) -> bool:
        if node is None:
            return False
        if isinstance(node, SVar):
            return node.slot == slot
        if isinstance(node, (SField, SAdj, SNeg, SAbs, SNot, SIsNone, SIsKind, SIsWhole, SWhether)):
            inner = getattr(node, "target", None) or getattr(node, "inner", None) or getattr(node, "cond", None)
            return self._expr_mentions_slot(inner, slot)
        if isinstance(node, (SBin, SCmp, SMinMax, SOrElse)):
            return self._expr_mentions_slot(node.left, slot) or self._expr_mentions_slot(node.right, slot)
        if isinstance(node, SBool):
            return any(self._expr_mentions_slot(p, slot) for p in node.parts)
        if isinstance(node, SBetween):
            return any(self._expr_mentions_slot(x, slot) for x in (node.val, node.lo, node.hi))
        if isinstance(node, SIn):
            return self._expr_mentions_slot(node.val, slot) or any(self._expr_mentions_slot(x, slot) for x in node.options)
        if isinstance(node, SCond):
            return any(self._expr_mentions_slot(x, slot) for x in (node.cond, node.then_expr, node.else_expr))
        return False

    def _emit_unwind(
        self,
        scope_stack: list[tuple],
        target_loop_id,
        env_types: dict[str, str],
        env_c: dict[str, str],
        owned_locals: list[tuple[str, str]],
        local_decls: list[str],
        lines: list[str],
        fail_label: str,
        ind: str,
        *,
        is_global: bool,
        return_type: str | None,
        return_label: str | None,
        return_var: str | None,
        stop_at_loop: bool,
    ):
        for idx in range(len(scope_stack) - 1, -1, -1):
            frame = scope_stack[idx]
            kind = frame[0]
            if kind == "loop":
                _k, lid, _brk, _cont, hs = frame
                if stop_at_loop and (target_loop_id is None or lid == target_loop_id):
                    return frame
                if hs is not None:
                    lines.append(f"{ind}free({hs});")
            elif kind == "try":
                _k, tx, saved_items, always_steps = frame
                lines.append(f"{ind}if (!es_world_commit(ctx->world, {tx})) {{ es_fail(ctx, \"Could not commit transaction.\"); goto {fail_label}; }}")
                for _orig, vtype, sv in saved_items:
                    if _is_exact_type(vtype):
                        lines.append(f"{ind}es_ex_free(&{sv});")
                if always_steps:
                    self._emit_steps(
                        always_steps, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                        is_global=is_global, scope_stack=scope_stack[:idx],
                        return_type=return_type, return_label=return_label, return_var=return_var,
                    )
            elif kind == "always":
                _k, always_steps = frame
                if always_steps:
                    self._emit_steps(
                        always_steps, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                        is_global=is_global, scope_stack=scope_stack[:idx],
                        return_type=return_type, return_label=return_label, return_var=return_var,
                    )
        return None

    def _emit_steps(
        self,
        steps,
        env_types: dict[str, str],
        env_c: dict[str, str],
        owned_locals: list[tuple[str, str]],
        local_decls: list[str],
        lines: list[str],
        fail_label: str,
        ind: str,
        *,
        is_global: bool = False,
        scope_stack: list[tuple] | None = None,
        return_type: str | None = None,
        return_label: str | None = None,
        return_var: str | None = None,
    ):
        stack = scope_stack if scope_stack is not None else []
        for st in steps:
            if st is None:
                continue
            self._emit_step(
                st, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                is_global=is_global, scope_stack=stack,
                return_type=return_type, return_label=return_label, return_var=return_var,
            )

    def _emit_step(
        self,
        st,
        env_types: dict[str, str],
        env_c: dict[str, str],
        owned_locals: list[tuple[str, str]],
        local_decls: list[str],
        lines: list[str],
        fail_label: str,
        ind: str,
        *,
        is_global: bool = False,
        scope_stack: list[tuple] | None = None,
        return_type: str | None = None,
        return_label: str | None = None,
        return_var: str | None = None,
    ):
        stack = scope_stack if scope_stack is not None else []
        st_line = getattr(st, "line", None)
        if st_line is not None and not isinstance(st, SSeq):
            lines.append(f"{ind}ctx->cur_line = {self._line_id(st_line)};")

        if isinstance(st, SOutput):
            stream = "stderr" if st.to_error else "stdout"
            if not st.exprs:
                self._refuse("Unsupported Say expression without symbolic form.", st.line)
            self._emit_print_value(st.exprs[0], st.value_type, stream, env_types, env_c, lines, fail_label, ind)
            lines.append(f"{ind}fputc('\\n', {stream});")
            return

        if isinstance(st, SNoop):
            det = detail_of(st)
            sentence = det.get("sentence")
            if sentence == "rule":
                rule = det.get("rule")
                rid = self.rule_obj_to_id.get(id(rule))
                if rid is None:
                    self._refuse("Rule activation detail does not match any declared rule.", st.line)
                rk, rule_obj, _ = self.rule_defs[rid]
                sc = self.schemas[rk]
                rlid = self._line_id(rule_obj.line or st.line)
                hs = self._tmp("rh")
                hc = self._tmp("rc")
                idx = self._tmp("ri")
                lines.append(f"{ind}ctx->cur_line = {rlid};")
                lines.append(f"{ind}{{")
                lines.append(f"{ind}    int64_t *{hs} = NULL; size_t {hc} = 0;")
                lines.append(f"{ind}    if (!es_world_filter_handles(ctx->world, es_tables_{_ident(rk)}, {len(sc.descendants)}, NULL, 0, NULL, 0, NULL, 0, &{hs}, &{hc})) {{ es_fail(ctx, \"Rule scan failed.\"); goto {fail_label}; }}")
                lines.append(f"{ind}    for (size_t {idx} = 0; {idx} < {hc}; ++{idx}) {{")
                lines.append(f"{ind}        if (!es_rule_check_{rid}(ctx, {hs}[{idx}])) {{")
                lines.append(f"{ind}            int64_t es_bad_h = {hs}[{idx}];")
                lines.append(f"{ind}            free({hs});")
                lines.append(f"{ind}            char es_rnb[128], es_rm[512], es_rh[512];")
                lines.append(f"{ind}            const char *es_rnm = es_name_get(ctx, es_bad_h, es_rnb, sizeof(es_rnb));")
                lines.append(f"{ind}            snprintf(es_rm, sizeof(es_rm), \"%s already breaks this rule, so it can't be stated here.\", es_rnm);")
                rprop = getattr(rule_obj, "prop", None)
                if rprop and rprop in sc.private_fields:
                    lines.append(f"{ind}            snprintf(es_rh, sizeof(es_rh), \"{_SECRET_HINT}\");")
                elif rprop and rprop in sc.col_ids:
                    rftype = sc.fields[rprop]
                    col_id = sc.col_ids[rprop]
                    lines.append(f"{ind}            char es_rv_s[256]; es_rv_s[0] = '\\0';")
                    if _is_exact_type(rftype):
                        rv_tmp = self._tmp("rv")
                        lines.append(f"{ind}            es_exact_t {rv_tmp} = {{ false, 0, NULL }};")
                        lines.append(f"{ind}            if (es_world_get_exact(ctx->world, es_bad_h, {col_id}, &{rv_tmp})) {{")
                        self._emit_fmt_to_buf(rv_tmp, rftype, "es_rv_s", lines, ind + "                ")
                        lines.append(f"{ind}                es_ex_free(&{rv_tmp});")
                        lines.append(f"{ind}            }}")
                    else:
                        ru_tmp = self._tmp("ru")
                        lines.append(f"{ind}            uint64_t {ru_tmp} = 0;")
                        lines.append(f"{ind}            if (es_world_get_u64(ctx->world, es_bad_h, {col_id}, &{ru_tmp})) {{")
                        val_expr = f"({ru_tmp} != 0)" if _is_bool_type(rftype) else f"((int64_t){ru_tmp})"
                        self._emit_fmt_to_buf(val_expr, rftype, "es_rv_s", lines, ind + "                ")
                        lines.append(f"{ind}            }}")
                    lines.append(f"{ind}            snprintf(es_rh, sizeof(es_rh), \"(%s's %s is %s.)\\nChange it before this sentence, or state the rule before the thing is made.\", es_rnm, {_c_str(rprop)}, es_rv_s);")
                else:
                    lines.append(f"{ind}            snprintf(es_rh, sizeof(es_rh), \"Change it before this sentence, or state the rule before the thing is made.\");")
                lines.append(f"{ind}            es_fail_ex(ctx, es_rm, es_rh, ES_T_RULE, false);")
                lines.append(f"{ind}            goto {fail_label};")
                lines.append(f"{ind}        }}")
                lines.append(f"{ind}    }}")
                lines.append(f"{ind}    free({hs});")
                lines.append(f"{ind}}}")
                lines.append(f"{ind}es_rule_active[{rid}] = true;")
                return
            if sentence == "blank line":
                lines.append(f"{ind}fputc('\\n', stdout);")
                return
            label = sentence or "unknown statement without symbolic detail"
            self._refuse(f'Columnar native build does not support "{label}".', st.line)

        if isinstance(st, SFail):
            det = detail_of(st)
            if st.kind == "end":
                if "status" not in det:
                    self._refuse('End-the-program statement is missing status detail in columnar native build.', st.line)
                status = det["status"]
                if status is None:
                    lines.append(f"{ind}ctx->exit_status = 0;")
                    lines.append(f"{ind}ctx->ended = true;")
                    lines.append(f"{ind}goto {fail_label};")
                    return
                if not isinstance(status, tuple) or len(status) != 1 or status[0] is None:
                    self._refuse('End-the-program status expression has no symbolic form for columnar native build.', st.line)
                sv, stype, scl = self._emit_expr(status[0], env_types, env_c, lines, fail_label, ind)
                if stype != "number":
                    self._refuse(f'End-the-program status must be a number, not "{stype}".', st.line)
                ev = self._tmp("es")
                lines.append(f"{ind}es_exact_t {ev} = {sv};")
                lines.append(f"{ind}if ({ev}.is_rat || {ev}.i64 < 0 || {ev}.i64 > 255) {{")
                lines.append(f"{ind}    char es_eb[256], es_em[320];")
                lines.append(f"{ind}    es_fmt_number_buf(es_eb, sizeof(es_eb), {ev});")
                lines.append(f"{ind}    snprintf(es_em, sizeof(es_em), \"Exit status must be a whole number from 0 to 255, not %s.\", es_eb);")
                lines.extend("    " + c for c in scl)
                lines.append(f"{ind}    es_fail_ex(ctx, es_em, \"\", ES_T_ROUNDING, true);")
                lines.append(f"{ind}    goto {fail_label};")
                lines.append(f"{ind}}}")
                lines.append(f"{ind}ctx->exit_status = (int){ev}.i64;")
                lines.extend(scl)
                lines.append(f"{ind}ctx->ended = true;")
                lines.append(f"{ind}goto {fail_label};")
                return
            self._refuse("Columnar native build does not yet support explicit Fail statements.", st.line)

        if isinstance(st, SSeq):
            self._emit_steps(
                st.steps, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                is_global=is_global, scope_stack=stack,
                return_type=return_type, return_label=return_label, return_var=return_var,
            )
            return

        if isinstance(st, SCreate):
            if st.kind not in self.schemas:
                self._refuse(f'Unsupported kind "{st.kind}" in thing creation.', st.line)
            sc = self.schemas[st.kind]
            htmp = self._tmp("new")
            lines.append(f"{ind}int64_t {htmp} = 0;")
            lines.append(f"{ind}if (!es_world_create_thing(ctx->world, {sc.table_id}, &{htmp})) {{ es_fail(ctx, \"Could not create thing.\"); goto {fail_label}; }}")
            named_det = detail_of(st).get("named")
            if named_det is not None:
                if not isinstance(named_det, tuple) or len(named_det) != 1 or named_det[0] is None:
                    self._refuse("Dynamic thing name has no symbolic form for columnar native build.", st.line)
                nv, _nt, ncl = self._emit_expr(named_det[0], env_types, env_c, lines, fail_label, ind)
                lines.append(f"{ind}if (!es_name_put(ctx, {htmp}, {nv}, true, 0)) {{ {''.join(c.strip() + ' ' for c in ncl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                lines.extend(ncl)
            elif st.display:
                lines.append(f"{ind}if (!es_name_put(ctx, {htmp}, {_c_str(st.display)}, false, 0)) {{ es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            else:
                lines.append(f"{ind}ctx->made[{sc.table_id}]++;")
                lines.append(f"{ind}if (!es_name_put(ctx, {htmp}, NULL, false, ctx->made[{sc.table_id}])) {{ es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
            for fname, fexpr in st.fields:
                col_id = sc.col_ids[fname]
                ftype = sc.fields[fname]
                fv, _ft, fcl = self._emit_expr(fexpr, env_types, env_c, lines, fail_label, ind)
                if _is_exact_type(ftype):
                    lines.append(f"{ind}if (!es_world_set_exact(ctx->world, {htmp}, {col_id}, {fv})) {{ {''.join(c.strip() + ' ' for c in fcl)}es_fail(ctx, \"Could not initialize property.\"); goto {fail_label}; }}")
                else:
                    if base(ftype) in self.schemas:
                        rh = self._tmp("crh")
                        ral = self._tmp("cra")
                        lines.append(f"{ind}int64_t {rh} = (int64_t)({fv});")
                        lines.append(f"{ind}if ({rh} != 0) {{ bool {ral} = false; if (!es_world_has_thing(ctx->world, {rh}, &{ral}) || !{ral}) {{ {''.join(c.strip() + ' ' for c in fcl)}es_world_remove_thing(ctx->world, {htmp}); es_fail_removed(ctx, {rh}); goto {fail_label}; }} }}")
                        lines.append(f"{ind}if (!es_world_set_u64(ctx->world, {htmp}, {col_id}, (uint64_t){rh})) {{ {''.join(c.strip() + ' ' for c in fcl)}es_fail(ctx, \"Could not initialize property.\"); goto {fail_label}; }}")
                    else:
                        lines.append(f"{ind}if (!es_world_set_u64(ctx->world, {htmp}, {col_id}, (uint64_t)({fv}))) {{ {''.join(c.strip() + ' ' for c in fcl)}es_fail(ctx, \"Could not initialize property.\"); goto {fail_label}; }}")
                lines.extend(fcl)
            for aname in st.adjs:
                if aname not in sc.adjs:
                    self._refuse(f'Unsupported adjective "{aname}" on "{sc.word}".', st.line)
                lines.append(f"{ind}if (!es_world_set_adjective(ctx->world, {htmp}, {sc.adjs[aname]}, true)) {{ es_fail(ctx, \"Could not set adjective.\"); goto {fail_label}; }}")
            br = self._tmp("cbr")
            lines.append(f"{ind}int {br} = es_find_broken_rule_{_ident(st.kind)}(ctx, {htmp});")
            lines.append(f"{ind}if ({br} >= 0) {{")
            lines.append(f"{ind}    char es_cnb[128], es_cm[512];")
            lines.append(f"{ind}    snprintf(es_cm, sizeof(es_cm), \"%s would break a rule: \\\"%s\\\"\", es_name_get(ctx, {htmp}, es_cnb, sizeof(es_cnb)), es_rule_texts[{br}]);")
            lines.append(f"{ind}    es_world_remove_thing(ctx->world, {htmp});")
            lines.append(f"{ind}    es_fail_ex(ctx, es_cm, \"\", ES_T_RULE, true);")
            lines.append(f"{ind}    goto {fail_label};")
            lines.append(f"{ind}}}")
            if st.thing_key:
                lines.append(f"{ind}es_thing_{_ident(st.thing_key)} = {htmp};")
            if st.slot:
                if is_global and st.slot in self.global_vars:
                    lines.append(f"{ind}es_glob_{_ident(st.slot)} = {htmp};")
                else:
                    cname = self._ensure_local(st.slot, st.kind, env_types, env_c, owned_locals, local_decls)
                    lines.append(f"{ind}{cname} = {htmp};")
            return

        if isinstance(st, SRemove):
            if detail_of(st).get("everything_inside"):
                self._refuse('Columnar native build does not yet support "Remove ... and everything inside it".', st.line)
            hv, _ht, hcl = self._emit_expr(st.target, env_types, env_c, lines, fail_label, ind)
            htmp = self._tmp("rm")
            lines.append(f"{ind}int64_t {htmp} = {hv};")
            lines.extend(hcl)
            lines.append(f"{ind}if (!es_remove_checked(ctx, {htmp})) goto {fail_label};")
            return

        if isinstance(st, SSetAdj):
            hv, ht, hcl = self._emit_expr(st.target, env_types, env_c, lines, fail_label, ind)
            kname = base(ht)
            if kname not in self.schemas or st.adj not in self.schemas[kname].adjs:
                self._refuse(f'Unsupported adjective "{st.adj}" on "{ht}".', st.line)
            adj_id = self.schemas[kname].adjs[st.adj]
            htmp = self._tmp("sa")
            oldb = self._tmp("oa")
            br = self._tmp("abr")
            lines.append(f"{ind}int64_t {htmp} = {hv};")
            lines.extend(hcl)
            lines.append(f"{ind}bool {oldb} = false;")
            lines.append(f"{ind}if ({htmp} == 0 || !es_world_has_adjective(ctx->world, {htmp}, {adj_id}, &{oldb})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
            lines.append(f"{ind}if (!es_world_set_adjective(ctx->world, {htmp}, {adj_id}, {'true' if st.value else 'false'})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
            lines.append(f"{ind}int {br} = es_find_broken_rule_any(ctx, {htmp});")
            lines.append(f"{ind}if ({br} >= 0) {{")
            lines.append(f"{ind}    es_world_set_adjective(ctx->world, {htmp}, {adj_id}, {oldb});")
            lines.append(f"{ind}    char es_anb[128], es_am[512], es_ah[256];")
            lines.append(f"{ind}    snprintf(es_am, sizeof(es_am), \"That would break a rule: \\\"%s\\\"\", es_rule_texts[{br}]);")
            lines.append(f"{ind}    snprintf(es_ah, sizeof(es_ah), \"(It was %s that would change.)\", es_name_get(ctx, {htmp}, es_anb, sizeof(es_anb)));")
            lines.append(f"{ind}    es_fail_ex(ctx, es_am, es_ah, ES_T_RULE, true);")
            lines.append(f"{ind}    goto {fail_label};")
            lines.append(f"{ind}}}")
            return

        if isinstance(st, SAssign):
            if st.target_kind == "field":
                hv, ht, hcl = self._emit_expr(st.target, env_types, env_c, lines, fail_label, ind)
                kname = st.thing_kind or base(ht)
                if kname not in self.schemas or st.prop not in self.schemas[kname].col_ids:
                    self._refuse(f'Unsupported field assignment "{st.prop}" on "{kname}".', st.line)
                sc = self.schemas[kname]
                col_id = sc.col_ids[st.prop]
                ftype = sc.fields[st.prop]
                htmp = self._tmp("fh")
                br = self._tmp("fbr")
                lines.append(f"{ind}int64_t {htmp} = {hv};")
                lines.extend(hcl)
                vv, _vt, vcl = self._emit_expr(st.expr, env_types, env_c, lines, fail_label, ind)
                if _is_exact_type(ftype):
                    oldv = self._tmp("oldf")
                    newv = self._tmp("newf")
                    lines.append(f"{ind}es_exact_t {oldv} = {{ false, 0, NULL }}, {newv} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({vv}, &{newv})) {{ {''.join(c.strip() + ' ' for c in vcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                    lines.extend(vcl)
                    lines.append(f"{ind}if ({htmp} == 0 || !es_world_get_exact(ctx->world, {htmp}, {col_id}, &{oldv})) {{ es_ex_free(&{newv}); es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
                    lines.append(f"{ind}if (!es_world_set_exact(ctx->world, {htmp}, {col_id}, {newv})) {{ es_ex_free(&{oldv}); es_ex_free(&{newv}); es_fail(ctx, \"Could not write property.\"); goto {fail_label}; }}")
                    lines.append(f"{ind}int {br} = es_find_broken_rule_any(ctx, {htmp});")
                    lines.append(f"{ind}if ({br} >= 0) {{")
                    lines.append(f"{ind}    es_world_set_exact(ctx->world, {htmp}, {col_id}, {oldv});")
                    lines.append(f"{ind}    char es_fm[512], es_fh[512];")
                    lines.append(f"{ind}    snprintf(es_fm, sizeof(es_fm), \"That would break a rule: \\\"%s\\\"\", es_rule_texts[{br}]);")
                    if st.prop in sc.private_fields:
                        lines.append(f"{ind}    snprintf(es_fh, sizeof(es_fh), \"{_SECRET_HINT}\");")
                    else:
                        lines.append(f"{ind}    char es_fo[256], es_fn[256], es_fnb[128];")
                        self._emit_fmt_to_buf(oldv, ftype, "es_fo", lines, ind + "    ")
                        self._emit_fmt_to_buf(newv, ftype, "es_fn", lines, ind + "    ")
                        lines.append(f"{ind}    snprintf(es_fh, sizeof(es_fh), \"(%s's %s is %s and would become %s.)\", es_name_get(ctx, {htmp}, es_fnb, sizeof(es_fnb)), {_c_str(st.prop)}, es_fo, es_fn);")
                    lines.append(f"{ind}    es_ex_free(&{oldv}); es_ex_free(&{newv});")
                    lines.append(f"{ind}    es_fail_ex(ctx, es_fm, es_fh, ES_T_RULE, true);")
                    lines.append(f"{ind}    goto {fail_label};")
                    lines.append(f"{ind}}}")
                    lines.append(f"{ind}es_ex_free(&{oldv}); es_ex_free(&{newv});")
                else:
                    oldu = self._tmp("oldu")
                    newu = self._tmp("newu")
                    lines.append(f"{ind}uint64_t {oldu} = 0, {newu} = (uint64_t)({vv});")
                    lines.extend(vcl)
                    if base(ftype) in self.schemas:
                        ral = self._tmp("fra")
                        lines.append(f"{ind}if ({newu} != 0) {{ bool {ral} = false; if (!es_world_has_thing(ctx->world, (int64_t){newu}, &{ral}) || !{ral}) {{ es_fail_removed(ctx, (int64_t){newu}); goto {fail_label}; }} }}")
                    lines.append(f"{ind}if ({htmp} == 0 || !es_world_get_u64(ctx->world, {htmp}, {col_id}, &{oldu})) {{ es_fail_removed(ctx, {htmp}); goto {fail_label}; }}")
                    lines.append(f"{ind}if (!es_world_set_u64(ctx->world, {htmp}, {col_id}, {newu})) {{ es_fail(ctx, \"Could not write property.\"); goto {fail_label}; }}")
                    lines.append(f"{ind}int {br} = es_find_broken_rule_any(ctx, {htmp});")
                    lines.append(f"{ind}if ({br} >= 0) {{")
                    lines.append(f"{ind}    es_world_set_u64(ctx->world, {htmp}, {col_id}, {oldu});")
                    lines.append(f"{ind}    char es_fm[512], es_fh[512];")
                    lines.append(f"{ind}    snprintf(es_fm, sizeof(es_fm), \"That would break a rule: \\\"%s\\\"\", es_rule_texts[{br}]);")
                    if st.prop in sc.private_fields:
                        lines.append(f"{ind}    snprintf(es_fh, sizeof(es_fh), \"{_SECRET_HINT}\");")
                    else:
                        lines.append(f"{ind}    char es_fo[256], es_fn[256], es_fnb[128];")
                        oe = f"({oldu} != 0)" if _is_bool_type(ftype) else f"((int64_t){oldu})"
                        ne = f"({newu} != 0)" if _is_bool_type(ftype) else f"((int64_t){newu})"
                        self._emit_fmt_to_buf(oe, ftype, "es_fo", lines, ind + "    ")
                        self._emit_fmt_to_buf(ne, ftype, "es_fn", lines, ind + "    ")
                        lines.append(f"{ind}    snprintf(es_fh, sizeof(es_fh), \"(%s's %s is %s and would become %s.)\", es_name_get(ctx, {htmp}, es_fnb, sizeof(es_fnb)), {_c_str(st.prop)}, es_fo, es_fn);")
                    lines.append(f"{ind}    es_fail_ex(ctx, es_fm, es_fh, ES_T_RULE, true);")
                    lines.append(f"{ind}    goto {fail_label};")
                    lines.append(f"{ind}}}")
                return

            if st.target_kind == "var":
                slot = st.target
                vtype = st.val_type or (getattr(st.expr, "type_", None) if st.expr is not None else None) or env_types.get(slot) or self.global_vars.get(slot)
                if vtype is None:
                    self._refuse(f'Cannot determine type of variable "{slot}".', st.line)
                self._validate_value_type(vtype, f'variable "{slot}"', st.line)
                if is_global and slot in self.global_vars:
                    dst = f"es_glob_{_ident(slot)}"
                elif slot in env_c:
                    dst = env_c[slot]
                elif slot in self.global_vars:
                    dst = f"es_glob_{_ident(slot)}"
                else:
                    dst = self._ensure_local(slot, vtype, env_types, env_c, owned_locals, local_decls)
                if st.expr is None:
                    self._refuse(f'Unsupported variable expression "{st.expr_text}" in columnar native build.', st.line)
                vv, _vt, vcl = self._emit_expr(st.expr, env_types, env_c, lines, fail_label, ind)
                if _is_exact_type(vtype):
                    tmp = self._tmp("av")
                    lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({vv}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in vcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                    lines.extend(vcl)
                    lines.append(f"{ind}es_ex_move(&{dst}, {tmp});")
                else:
                    lines.append(f"{ind}{dst} = {vv};")
                    lines.extend(vcl)
                return

            self._refuse(f'Unsupported assignment target "{st.target_kind}".', st.line)

        if isinstance(st, SAugAssign):
            if st.target_kind == "field":
                lhs = SField(st.target, st.prop, self.schemas[st.thing_kind].fields[st.prop])
                synth = SAssign("field", st.target, st.prop, SBin(st.op, lhs, st.expr, lhs.type_), st.line, thing_kind=st.thing_kind, val_type=lhs.type_)
            else:
                vtype = env_types.get(st.target) or self.global_vars.get(st.target)
                lhs = SVar(st.target, st.target, vtype)
                synth = SAssign("var", st.target, None, SBin(st.op, lhs, st.expr, vtype), st.line, val_type=vtype)
            self._emit_step(
                synth, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                is_global=is_global, scope_stack=stack,
                return_type=return_type, return_label=return_label, return_var=return_var,
            )
            return

        if isinstance(st, SIf):
            end_lbl = self._label("endif")
            for cond, body in st.branches:
                next_lbl = self._label("else")
                cv, _ct, ccl = self._emit_expr(cond, env_types, env_c, lines, fail_label, ind)
                ctmp = self._tmp("ic")
                lines.append(f"{ind}bool {ctmp} = ({cv});")
                lines.extend(ccl)
                lines.append(f"{ind}if (!{ctmp}) goto {next_lbl};")
                self._emit_steps(
                    body, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                    is_global=is_global, scope_stack=stack,
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
                lines.append(f"{ind}goto {end_lbl};")
                lines.append(f"{next_lbl}: ;")
            if st.else_steps:
                self._emit_steps(
                    st.else_steps, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                    is_global=is_global, scope_stack=stack,
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
            lines.append(f"{end_lbl}: ;")
            return

        if isinstance(st, SLoop):
            if st.kind == "repeat":
                cv, ct, ccl = self._emit_expr(st.count_expr, env_types, env_c, lines, fail_label, ind)
                if ct != "number":
                    self._refuse("Repeat count must be a number.", st.line)
                rv = self._tmp("rv")
                cnt = self._tmp("rep")
                idx = self._tmp("ri")
                brk = self._label("brk")
                cont = self._label("cont")
                lines.append(f"{ind}es_exact_t {rv} = {cv};")
                lines.append(f"{ind}if ({rv}.is_rat || {rv}.i64 < 0) {{")
                lines.append(f"{ind}    char es_rb[256], es_rm[320];")
                lines.append(f"{ind}    es_fmt_number_buf(es_rb, sizeof(es_rb), {rv});")
                lines.append(f"{ind}    snprintf(es_rm, sizeof(es_rm), \"I can't repeat something %s times.\", es_rb);")
                lines.extend("    " + c for c in ccl)
                lines.append(f"{ind}    es_fail_ex(ctx, es_rm, \"Repeat takes a whole number that is not negative.\", ES_T_COUNT, true);")
                lines.append(f"{ind}    goto {fail_label};")
                lines.append(f"{ind}}}")
                lines.append(f"{ind}int64_t {cnt} = {rv}.i64;")
                lines.extend(ccl)
                lines.append(f"{ind}for (int64_t {idx} = 0; {idx} < {cnt}; ++{idx}) {{")
                self._emit_steps(
                    st.body, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind + "    ",
                    is_global=is_global, scope_stack=stack + [("loop", st.loop_id, brk, cont, None)],
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
                lines.append(f"{ind}    goto {cont};")
                lines.append(f"{cont}: ;")
                lines.append(f"{ind}}}")
                lines.append(f"{ind}goto {brk};")
                lines.append(f"{brk}: ;")
                return

            if st.kind == "while":
                brk = self._label("wbrk")
                cont = self._label("wcont")
                wturns = self._tmp("wt")
                lines.append(f"{ind}int64_t {wturns} = 0;")
                lines.append(f"{cont}: ;")
                if st.line is not None:
                    lines.append(f"{ind}ctx->cur_line = {self._line_id(st.line)};")
                cv, _ct, ccl = self._emit_expr(st.cond, env_types, env_c, lines, fail_label, ind)
                ctmp = self._tmp("wc")
                lines.append(f"{ind}bool {ctmp} = ({cv});")
                lines.extend(ccl)
                lines.append(f"{ind}if (!{ctmp}) goto {brk};")
                wmsg = _c_str(f"This loop has gone round {LOOP_LIMIT:,} times, so I stopped it.")
                whint = _c_str("Look at what its condition tests: something in the block has to change it.")
                lines.append(f"{ind}if (++{wturns} > {LOOP_LIMIT}) {{ es_fail_ex(ctx, {wmsg}, {whint}, ES_T_LOOP, false); goto {fail_label}; }}")
                self._emit_steps(
                    st.body, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                    is_global=is_global, scope_stack=stack + [("loop", st.loop_id, brk, cont, None)],
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
                lines.append(f"{ind}goto {cont};")
                lines.append(f"{brk}: ;")
                return

            if st.kind == "each":
                spec, pos_slot = self._group_spec_from_loop(st)
                if pos_slot is None and self._try_fuse_bulk_update(st, spec, env_types, env_c, lines, fail_label, ind):
                    return
                table_args, filter_args, fclean = self._emit_group_filter_args(spec, env_types, env_c, lines, fail_label, ind)
                hs = self._tmp("eh")
                hc = self._tmp("ec")
                idx = self._tmp("ei")
                brk = self._label("ebrk")
                cont = self._label("econt")
                loop_fail = self._label("efail")
                lines.append(f"{ind}int64_t *{hs} = NULL; size_t {hc} = 0;")
                lines.append(f"{ind}if (!es_world_filter_handles(ctx->world, {table_args}, {filter_args}, &{hs}, &{hc})) {{ {''.join(c.strip() + ' ' for c in fclean)}es_fail(ctx, \"Filter scan failed.\"); goto {fail_label}; }}")
                lines.extend(fclean)
                item_slot = st.item_slot or spec.kind
                item_var = self._ensure_local(item_slot, spec.kind, env_types, env_c, owned_locals, local_decls)
                pos_var = None
                pos_ctr = None
                if pos_slot is not None:
                    pos_var = self._ensure_local(pos_slot, "number", env_types, env_c, owned_locals, local_decls)
                    pos_ctr = self._tmp("epos")
                    lines.append(f"{ind}int64_t {pos_ctr} = 0;")
                alive_chk = self._tmp("ea")
                lines.append(f"{ind}for (size_t {idx} = 0; {idx} < {hc}; ++{idx}) {{")
                lines.append(f"{ind}    bool {alive_chk} = false;")
                lines.append(f"{ind}    if (!es_world_has_thing(ctx->world, {hs}[{idx}], &{alive_chk}) || !{alive_chk}) continue;")
                lines.append(f"{ind}    {item_var} = {hs}[{idx}];")
                if pos_var is not None:
                    lines.append(f"{ind}    ++{pos_ctr};")
                    lines.append(f"{ind}    es_ex_move(&{pos_var}, es_ex_i64({pos_ctr}));")
                self._emit_steps(
                    st.body, env_types, env_c, owned_locals, local_decls, lines, loop_fail, ind + "    ",
                    is_global=is_global, scope_stack=stack + [("loop", st.loop_id, brk, cont, hs)],
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
                lines.append(f"{ind}    goto {cont};")
                lines.append(f"{cont}: ;")
                lines.append(f"{ind}}}")
                lines.append(f"{ind}goto {brk};")
                lines.append(f"{brk}: ;")
                lines.append(f"{ind}free({hs});")
                skip_fail = self._label("eok")
                lines.append(f"{ind}goto {skip_fail};")
                lines.append(f"{loop_fail}: ;")
                lines.append(f"{ind}free({hs});")
                lines.append(f"{ind}goto {fail_label};")
                lines.append(f"{skip_fail}: ;")
                return

            self._refuse(f'Unsupported loop kind "{st.kind}".', st.line)

        if isinstance(st, SLoopCtrl):
            if st.kind not in ("stop", "break", "skip", "continue"):
                self._refuse(f'Unsupported loop control "{st.kind}".', st.line)
            target_frame = self._emit_unwind(
                stack, st.loop_id, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                is_global=is_global, return_type=return_type, return_label=return_label, return_var=return_var,
                stop_at_loop=True,
            )
            if target_frame is None:
                self._refuse(f'Unsupported loop control "{st.kind}" with unknown target loop.', st.line)
            _k, _lid, t_brk, t_cont, _hs = target_frame
            lines.append(f"{ind}goto {t_brk if st.kind in ('stop', 'break') else t_cont};")
            return

        if isinstance(st, STry):
            if st.retry_count_sym is not None or st.retry_wait_sym is not None:
                self._refuse("Retry clauses on Try blocks are not yet supported in columnar native builds.", st.line)
            if len(st.handlers) > 1 or (st.handlers and st.handlers[0][0] is not None):
                self._refuse("Filtered 'If that fails because ...' handlers are not yet supported in columnar native builds.", st.line)
            tx = self._tmp("tx")
            sdepth = self._tmp("sd")
            srdepth = self._tmp("srd")
            smade = self._tmp("sm")
            srules = self._tmp("sr")
            catch_lbl = self._label("catch")
            done_lbl = self._label("trydone")
            saved_items = []
            for gname, gtype in sorted(self.global_vars.items()):
                saved_items.append((f"es_glob_{_ident(gname)}", gtype, self._tmp("sg")))
            for tkey in sorted(self.named_things):
                saved_items.append((f"es_thing_{_ident(tkey)}", "int64_t_raw", self._tmp("st")))
            for lvar, ltype in owned_locals:
                saved_items.append((lvar, ltype, self._tmp("sl")))

            lines.append(f"{ind}int64_t {tx} = 0;")
            lines.append(f"{ind}int {sdepth} = ctx->call_depth, {srdepth} = ctx->rec_depth;")
            lines.append(f"{ind}int64_t {smade}[{len(self.kind_order) + 1}]; memcpy({smade}, ctx->made, sizeof({smade}));")
            lines.append(f"{ind}bool {srules}[{max(1, len(self.rule_defs))}]; memcpy({srules}, es_rule_active, sizeof({srules}));")
            lines.append(f"{ind}if (!es_world_begin(ctx->world, &{tx})) {{ es_fail(ctx, \"Could not begin transaction.\"); goto {fail_label}; }}")
            for orig, vtype, sv in saved_items:
                if vtype == "int64_t_raw":
                    lines.append(f"{ind}int64_t {sv} = {orig};")
                elif _is_exact_type(vtype):
                    lines.append(f"{ind}es_exact_t {sv} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({orig}, &{sv})) {{ es_world_rollback(ctx->world, {tx}); es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                else:
                    lines.append(f"{ind}{self._c_type(vtype)} {sv} = {orig};")

            self._emit_steps(
                st.body, env_types, env_c, owned_locals, local_decls, lines, catch_lbl, ind,
                is_global=is_global, scope_stack=stack + [("try", tx, saved_items, st.always_steps)],
                return_type=return_type, return_label=return_label, return_var=return_var,
            )
            lines.append(f"{ind}if (!es_world_commit(ctx->world, {tx})) {{ es_fail(ctx, \"Could not commit transaction.\"); goto {fail_label}; }}")
            for _orig, vtype, sv in saved_items:
                if _is_exact_type(vtype):
                    lines.append(f"{ind}es_ex_free(&{sv});")
            lines.append(f"{ind}goto {done_lbl};")
            lines.append(f"{catch_lbl}: ;")
            lines.append(f"{ind}if (ctx->ended) {{")
            lines.append(f"{ind}    es_world_commit(ctx->world, {tx});")
            for _orig, vtype, sv in saved_items:
                if _is_exact_type(vtype):
                    lines.append(f"{ind}    es_ex_free(&{sv});")
            lines.append(f"{ind}    goto {fail_label};")
            lines.append(f"{ind}}}")
            lines.append(f"{ind}es_world_rollback(ctx->world, {tx});")
            lines.append(f"{ind}ctx->call_depth = {sdepth}; ctx->rec_depth = {srdepth};")
            lines.append(f"{ind}memcpy(ctx->made, {smade}, sizeof({smade}));")
            lines.append(f"{ind}memcpy(es_rule_active, {srules}, sizeof({srules}));")
            for orig, vtype, sv in saved_items:
                if _is_exact_type(vtype):
                    lines.append(f"{ind}es_ex_move(&{orig}, {sv});")
                else:
                    lines.append(f"{ind}{orig} = {sv};")
            lines.append(f"{ind}if (!ctx->err_recoverable) goto {fail_label};")
            lines.append(f"{ind}snprintf(ctx->caught_msg, sizeof(ctx->caught_msg), \"%s\", ctx->err_msg);")
            lines.append(f"{ind}ctx->failed = false;")
            lines.append(f"{ind}ctx->err_msg[0] = '\\0'; ctx->err_hint[0] = '\\0'; ctx->err_traces = 0;")
            if st.handlers:
                self._emit_steps(
                    st.handlers[0][1], env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                    is_global=is_global, scope_stack=stack + ([("always", st.always_steps)] if st.always_steps else []),
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
            lines.append(f"{done_lbl}: ;")
            if st.always_steps:
                self._emit_steps(
                    st.always_steps, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                    is_global=is_global, scope_stack=stack,
                    return_type=return_type, return_label=return_label, return_var=return_var,
                )
            return

        if isinstance(st, SCall):
            proc = st.proc
            if id(proc) not in self.proc_c_names:
                self._refuse(f'Unsupported call to verb "{getattr(proc, "verb", proc)}".', st.line)
            cname = self.proc_c_names[id(proc)]
            call_lid = self._line_id(st.line)
            arg_exprs = ["ctx"]
            arg_clean = []
            for aexpr, _param in zip(st.args, proc.params):
                av, _at, acl = self._emit_expr(aexpr, env_types, env_c, lines, fail_label, ind)
                arg_exprs.append(av)
                arg_clean.extend(acl)
            dmsg = _c_str(f'"{proc.verb}" keeps calling itself; I stopped after {CALL_LIMIT} levels.')
            dhint = _c_str("Look for the case where it can finish without using itself.")
            lines.append(f"{ind}if (++ctx->rec_depth > {CALL_LIMIT}) {{ {''.join(c.strip() + ' ' for c in arg_clean)}es_fail_ex(ctx, {dmsg}, {dhint}, ES_T_DEPTH, false); goto {fail_label}; }}")
            lines.append(f"{ind}if (ctx->call_depth < 256) ctx->call_stack[ctx->call_depth] = {call_lid};")
            lines.append(f"{ind}ctx->call_depth++;")
            if proc.return_type is not None:
                ret_tmp = self._tmp("cret")
                lines.append(f"{ind}{self._c_type(proc.return_type)} {ret_tmp} = {cname}({', '.join(arg_exprs)});")
                lines.append(f"{ind}ctx->call_depth--; ctx->rec_depth--;")
                lines.extend(arg_clean)
                lines.append(f"{ind}if (ctx->failed || ctx->ended) {{ {'es_ex_free(&' + ret_tmp + '); ' if _is_exact_type(proc.return_type) else ''}goto {fail_label}; }}")
                if st.ret_slot:
                    if is_global and st.ret_slot in self.global_vars:
                        dst = f"es_glob_{_ident(st.ret_slot)}"
                    elif st.ret_slot in env_c:
                        dst = env_c[st.ret_slot]
                    else:
                        dst = self._ensure_local(st.ret_slot, proc.return_type, env_types, env_c, owned_locals, local_decls)
                    if _is_exact_type(proc.return_type):
                        lines.append(f"{ind}es_ex_move(&{dst}, {ret_tmp});")
                    else:
                        lines.append(f"{ind}{dst} = {ret_tmp};")
                elif _is_exact_type(proc.return_type):
                    lines.append(f"{ind}es_ex_free(&{ret_tmp});")
            else:
                lines.append(f"{ind}{cname}({', '.join(arg_exprs)});")
                lines.append(f"{ind}ctx->call_depth--; ctx->rec_depth--;")
                lines.extend(arg_clean)
                lines.append(f"{ind}if (ctx->failed || ctx->ended) goto {fail_label};")
            return

        if isinstance(st, SReturn):
            if return_label is None:
                self._refuse("Return outside verb body.", st.line)
            if return_type is not None and st.expr is not None:
                rv, _rt, rcl = self._emit_expr(st.expr, env_types, env_c, lines, fail_label, ind)
                if _is_exact_type(return_type):
                    tmp = self._tmp("rv")
                    lines.append(f"{ind}es_exact_t {tmp} = {{ false, 0, NULL }};")
                    lines.append(f"{ind}if (!es_ex_copy({rv}, &{tmp})) {{ {''.join(c.strip() + ' ' for c in rcl)}es_fail(ctx, \"Out of memory.\"); goto {fail_label}; }}")
                    lines.extend(rcl)
                    lines.append(f"{ind}es_ex_move(&{return_var}, {tmp});")
                else:
                    lines.append(f"{ind}{return_var} = {rv};")
                    lines.extend(rcl)
            self._emit_unwind(
                stack, None, env_types, env_c, owned_locals, local_decls, lines, fail_label, ind,
                is_global=is_global, return_type=return_type, return_label=return_label, return_var=return_var,
                stop_at_loop=False,
            )
            lines.append(f"{ind}goto {return_label};")
            return

        self._refuse(f'Columnar native build does not yet support {type(st).__name__}.', getattr(st, "line", None))

    def _ensure_local(self, slot: str, vtype: str, env_types: dict[str, str], env_c: dict[str, str], owned_locals: list[tuple[str, str]], local_decls: list[str]) -> str:
        if slot in env_c:
            return env_c[slot]
        cname = self._tmp(f"v_{_ident(slot)}")
        env_types[slot] = vtype
        env_c[slot] = cname
        owned_locals.append((cname, vtype))
        local_decls.append(f"    {self._c_type(vtype)} {cname} = {self._default_c_init(vtype)};")
        return cname

    def _emit_procs(self) -> list[str]:
        decls = []
        defs = []
        for pid, sh in self.procs.items():
            cname = self.proc_c_names[pid]
            ret_c = self._c_type(sh.return_type) if sh.return_type is not None else "void"
            params_c = ["es_ctx_t *ctx"]
            for p in sh.params:
                params_c.append(f"{self._c_type(p.type)} es_arg_{_ident(p.name)}")
            sig = f"static {ret_c} {cname}({', '.join(params_c)})"
            decls.append(sig + ";")

            header_lines = [sig + " {"]
            env_types: dict[str, str] = {}
            env_c: dict[str, str] = {}
            owned_locals: list[tuple[str, str]] = []
            local_decls: list[str] = []
            for p in sh.params:
                env_types[p.name] = p.type
                env_c[p.name] = f"es_arg_{_ident(p.name)}"
            ret_var = None
            if sh.return_type is not None:
                ret_var = self._tmp("ret")
                header_lines.append(f"    {ret_c} {ret_var} = {self._default_c_init(sh.return_type)};")
            ret_lbl = self._label("pret")
            fail_lbl = self._label("pfail")
            header_lines.append("    (void)ctx;")
            body_lines: list[str] = []
            self._emit_steps(
                sh.sym_body, env_types, env_c, owned_locals, local_decls, body_lines, fail_lbl, "    ",
                is_global=False, return_type=sh.return_type, return_label=ret_lbl, return_var=ret_var,
            )
            body_lines.append(f"    goto {ret_lbl};")
            body_lines.append(f"{ret_lbl}: ;")
            for lv, lt in owned_locals:
                if _is_exact_type(lt):
                    body_lines.append(f"    es_ex_free(&{lv});")
            if ret_var is not None:
                body_lines.append(f"    return {ret_var};")
            else:
                body_lines.append("    return;")
            body_lines.append(f"{fail_lbl}: ;")
            for lv, lt in owned_locals:
                if _is_exact_type(lt):
                    body_lines.append(f"    es_ex_free(&{lv});")
            if ret_var is not None:
                if _is_exact_type(sh.return_type):
                    body_lines.append(f"    es_ex_free(&{ret_var});")
                body_lines.append(f"    return {ret_var};")
            body_lines.append("}")
            body_lines.append("")
            defs.extend(header_lines + local_decls + body_lines)
        return decls + ([""] if decls else []) + defs

    def _emit_main(self) -> list[str]:
        header = [
            "int main(void) {",
            "    es_ctx_t ctx_val;",
            "    memset(&ctx_val, 0, sizeof(ctx_val));",
            "    es_ctx_t *ctx = &ctx_val;",
            "    ctx->world = es_world_create();",
            "    if (!ctx->world) { fprintf(stderr, \"Could not initialize world.\\n\"); return 1; }",
        ]
        fail_lbl = "es_main_fail"
        lines: list[str] = []
        lines.append("    (void)es_rule_active;")
        lines.append("    (void)es_rule_texts;")
        lines.append("    (void)es_kind_words;")
        lines.append("    (void)es_lines;")
        lines.append("    (void)es_teach_rules;")
        for tkey in sorted(self.named_things):
            lines.append(f"    (void)es_thing_{_ident(tkey)};")
        for gname in sorted(self.global_vars):
            lines.append(f"    (void)es_glob_{_ident(gname)};")
        for cname in self.choice_sets:
            lines.append(f"    (void)es_choice_{_ident(cname)};")
        for kname in self.kind_order:
            lines.append(f"    (void)es_tables_{_ident(kname)};")
            sc = self.schemas[kname]
            cols = max(1, len(sc.col_ids))
            lines.append(f"    if (!es_world_define_table(ctx->world, {sc.table_id}, {cols})) {{ es_fail(ctx, \"Could not define table.\"); goto {fail_lbl}; }}")
            for _aname, adj_id in sc.adjs.items():
                lines.append(f"    if (!es_world_define_adjective(ctx->world, {sc.table_id}, {adj_id})) {{ es_fail(ctx, \"Could not define adjective.\"); goto {fail_lbl}; }}")
        env_types: dict[str, str] = {}
        env_c: dict[str, str] = {}
        owned_locals: list[tuple[str, str]] = []
        local_decls: list[str] = []
        sym_steps = tuple(getattr(st, "sym", None) for st in self.program.steps)
        self._emit_steps(
            sym_steps, env_types, env_c, owned_locals, local_decls, lines, fail_lbl, "    ",
            is_global=True,
        )
        lines.append(f"{fail_lbl}: ;")
        for lv, lt in owned_locals:
            if _is_exact_type(lt):
                lines.append(f"    es_ex_free(&{lv});")
        for gname, gtype in sorted(self.global_vars.items()):
            if _is_exact_type(gtype):
                lines.append(f"    es_ex_free(&es_glob_{_ident(gname)});")
        lines.append("    if (ctx->failed) es_print_problem(ctx);")
        lines.append("    es_name_free_all(ctx);")
        lines.append("    es_world_destroy(ctx->world);")
        lines.append("    if (ctx->ended) return ctx->exit_status;")
        lines.append("    if (ctx->failed) return 1;")
        lines.append("    return 0;")
        lines.append("}")
        return header + local_decls + lines

    def lower(self) -> ColumnProgram:
        self._check_program_support()
        self._build_schemas()
        self._collect_procs_and_globals()
        rule_lines = self._emit_rule_checkers()
        proc_lines = self._emit_procs()
        main_lines = self._emit_main()
        if not self.has_column_query:
            self._refuse("Program has no columnar loops, quantifiers, counts, or totals over a kind.")
        parts = self._emit_preamble() + rule_lines + proc_lines + main_lines
        return ColumnProgram(
            name=self.source_name,
            c11_source="\n".join(parts) + "\n",
            kind_tables={k: sc.table_id for k, sc in self.schemas.items()},
            kind_columns={k: dict(sc.col_ids) for k, sc in self.schemas.items()},
            kind_adjectives={k: dict(sc.adjs) for k, sc in self.schemas.items()},
            has_bulk_money_ops=self.has_bulk_money_ops,
        )


def lower_column_program(program, *, source_name: str = "program") -> ColumnProgram:
    """Lower a compiled EnglishScript program with kinds into C11 backed by libesrt."""
    return _ColumnLowerer(program, source_name).lower()


def column_program(program, source_name: str = "program") -> ColumnProgram | None:
    """Return a lowered ColumnProgram when columnar storage fits and is worthwhile, else None."""
    if not _has_user_kinds(program):
        return None
    try:
        return lower_column_program(program, source_name=source_name)
    except UnsupportedSemanticsError:
        return None


def is_column_program(program) -> bool:
    """Return True when column_program would accept the program."""
    return column_program(program) is not None
