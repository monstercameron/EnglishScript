"""Shared deterministic parser core for controlled-grammar front ends."""
from __future__ import annotations

from datetime import date as _calendar_date
from pathlib import Path
import re

from .._source_map import SourceSpan
from ..compiler import pluralize
from .base import (
    ControlledLanguageError,
    ParseResult,
    RESERVED,
    Token,
    detect_language,
    key_of,
    lex_source,
    read_name,
    span_for_tokens,
    validate_glossary,
)
from .ir import (
    AnswerRef,
    Arithmetic,
    BoolLiteral,
    Comparison,
    Condition,
    CountKind,
    DateLiteral,
    Decimal,
    EmptyList,
    EmptyMap,
    EmptySet,
    ExpectFailure,
    ExpectValue,
    Expression,
    FieldRead,
    HasAdjective,
    Integer,
    ListFirst,
    ListItem,
    ListJoin,
    ListLast,
    ListLength,
    ListLiteral,
    ListTotal,
    Logical,
    MapGet,
    MapKeys,
    MapLength,
    MapValues,
    Membership,
    Money,
    Name,
    NamedExample,
    Negate,
    PriorValue,
    ProblemText,
    Program,
    RecordValue,
    Say,
    SetLiteral,
    Statement,
    Template,
    Text,
    VerbPromise,
    VerbRole,
    WorkOut,
    list_element_type,
    list_type,
    map_key_value_types,
    map_type,
    set_element_type,
    set_type,
)


_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_PRINTABLE_SCALARS = frozenset({"number", "money", "text", "date", "yes or no"})
_JOINABLE_ELEMENTS = frozenset({"number", "money", "text"})
_ORDERABLE_TYPES = frozenset({"number", "money", "date"})
_MAP_KEY_SCALARS = frozenset({"number", "money", "text", "date", "yes or no"})


def is_constant_expr(expr: Expression) -> bool:
    if isinstance(expr, (Integer, Decimal, Money, DateLiteral, BoolLiteral)):
        return True
    if isinstance(expr, Negate):
        return is_constant_expr(expr.operand)
    if isinstance(expr, Arithmetic):
        return is_constant_expr(expr.left) and is_constant_expr(expr.right)
    return False


class BaseParser:
    language: str = "en"

    def __init__(
        self,
        source: str,
        glossary=None,
        *,
        fill_ins: bool = True,
        max_chars: int = 65536,
        max_tokens: int = 16384,
        max_statements: int = 2048,
        max_operations: int = 4096,
        base_line: int = 1,
        base_column: int = 0,
        base_offset: int = 0,
        folder: Path | str | None = None,
        read=None,
        loading_chapters: frozenset[str] = frozenset(),
    ):
        self.source = source
        self.fill_ins = fill_ins
        self.max_statements = max_statements
        self.max_operations = max_operations
        self.folder = Path(folder) if folder is not None else None
        self.read = read
        self.loading_chapters = loading_chapters
        self.tokens, self.had_header = lex_source(
            source,
            self.language,
            max_chars=max_chars,
            max_tokens=max_tokens,
            base_line=base_line,
            base_column=base_column,
            base_offset=base_offset,
        )
        self.i = 0
        self.names: dict[str, str] = {}
        self.top_names: set[str] = set()
        self.variable_types: dict[str, str] = {}
        self.kinds: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {}
        self.records: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {}
        self.adjectives: dict[str, dict[str, tuple[str, bool]]] = {}
        self.kind_plurals: set[str] = set()
        self.all_fields: set[str] = set()
        self.instances: dict[str, tuple[str, str]] = {}
        self.verbs: dict[str, tuple[str, tuple[VerbRole, ...]]] = {}
        self.worked_out: dict[str, tuple[str, str, str, tuple[VerbRole, ...]]] = {}
        self.chapter_shares: tuple[str, ...] | None = None
        self.loop_kinds: list[str] = []
        self.loop_depth: int = 0
        self.in_verb: bool = False
        self.in_workout: bool = False
        self.workout_return_type: str | None = None
        self.in_try_handler: bool = False
        self.in_example: bool = False
        self.in_verb_by_end: bool = False
        self.in_workout_by_end: bool = False
        self.noun_grammar: dict[str, tuple[str, str]] = {}
        self.glossary = validate_glossary(glossary)
        self.consumed_terminator = False
        self.depth = 0
        self.operation_count = 0
        self.statement_count = 0
        self.spans: dict[int | tuple[int, str], SourceSpan] = {}
        self.opened_by: dict[int, Token] = {}
        self.marked: list = []
        self.filled_tokens: list[Token] = []
        self.last_on_line = {token.line: token for token in self.tokens if token.kind != "end"}

    @property
    def token(self) -> Token:
        return self.tokens[self.i]

    def peek(self, offset: int = 1) -> Token:
        index = self.i + offset
        return self.tokens[index] if index < len(self.tokens) else self.tokens[-1]

    def prev_token(self) -> Token:
        return self.tokens[self.i - 1] if self.i > 0 else self.tokens[0]

    def mark(self, node, start_tok: Token, end_tok: Token | None = None):
        end = end_tok or self.prev_token()
        if end.line != start_tok.line:
            end = self.last_on_line.get(start_tok.line, start_tok)
        self.spans[id(node)] = span_for_tokens(start_tok, end)
        self.opened_by[id(node)] = start_tok
        self.marked.append(node)
        return node

    def mark_part(self, node, part: str, start_tok: Token):
        end = self.last_on_line.get(start_tok.line, start_tok)
        self.spans[id(node), part] = span_for_tokens(start_tok, end)
        return node

    def fail(
        self,
        english: str,
        spanish: str,
        *,
        token: Token | None = None,
        hint_en: str = "",
        hint_es: str = "",
        teach_key: str = "sentence_form",
        at=None,
    ):
        tok = self.token if token is None else token
        width = tok.width
        if at is not None and id(at) in self.spans:
            tok, width = self.opened_by[id(at)], self.spans[id(at)].width
        msg = spanish if self.language == "es" else english
        hint = hint_es if self.language == "es" else hint_en
        raise ControlledLanguageError(
            self.language,
            tok.position,
            msg,
            line=tok.line,
            column=tok.column,
            width=width,
            hint=hint,
            teach_key=teach_key,
        )

    def take(self, kind: str, english: str, spanish: str, *, teach_key: str = "sentence_form") -> Token:
        if self.token.kind != kind:
            if kind == ":" and self.token.kind == ",":
                english += ". A sentence can't follow a comma in Spanish: end the line with ':' and put it on the next line"
                spanish += (". En español una oración no puede ir después de una coma: termine la línea con ':' "
                            "y escríbala en la línea siguiente")
            self.fail(english, spanish, teach_key=teach_key)
        token = self.token
        self.i += 1
        return token

    def is_word_text(self, *words: str, offset: int = 0) -> bool:
        tok = self.peek(offset) if offset else self.token
        return tok.kind != "end" and tok.value.casefold() in words

    def take_word_text(
        self, expected: str, english: str, spanish: str, *, teach_key: str = "sentence_form"
    ) -> Token:
        if self.token.kind == "end" or self.token.value.casefold() != expected:
            self.fail(english, spanish, teach_key=teach_key)
        tok = self.token
        self.i += 1
        return tok

    def one_word_name(self, name: str) -> None:
        if self.token.kind == "word":
            said = f"{name} {self.token.value}"
            self.fail(
                f"a name is one word, but '{said}' is two",
                f"un nombre es una sola palabra, pero '{said}' son dos",
                teach_key="names",
            )

    def name(self) -> str:
        if self.token.kind != "word":
            self.fail(
                "reserved words cannot be variable names",
                "las palabras reservadas no pueden ser nombres de variable",
                teach_key="reserved",
            )
        token = self.token
        if not token.value.isalpha() or token.value.casefold() in RESERVED or token.value.startswith("__"):
            self.fail(
                "variable names must contain only core-supported letters and cannot be reserved",
                "los nombres solo pueden contener letras admitidas y no reservadas",
                teach_key="names",
            )
        self.i += 1
        return read_name(token.value, self.language, self.glossary)

    def _count_statement(self):
        self.statement_count += 1
        if self.statement_count > self.max_statements:
            self.fail(
                f"please use at most {self.max_statements} instructions",
                f"use como máximo {self.max_statements} instrucciones",
            )

    def _count_operation(self):
        self.operation_count += 1
        if self.operation_count > self.max_operations:
            self.fail(
                f"program exceeds the {self.max_operations}-arithmetic-operation limit",
                f"el programa supera el límite de {self.max_operations} operaciones aritméticas",
            )

    def _check_top_name_free(self, name: str):
        key = key_of(name)
        if (
            key in self.names
            or key in self.kinds
            or key in self.records
            or key in self.kind_plurals
            or key in self.instances
            or key in self.worked_out
        ):
            self.fail(f"'{name}' is already defined", f"'{name}' ya está definido", teach_key="taken")

    def _register_type_plural(self, name: str):
        pl = key_of(pluralize(name))
        if pl != key_of(name):
            if (
                pl in self.names
                or pl in self.kinds
                or pl in self.records
                or pl in self.kind_plurals
                or pl in self.instances
                or pl in self.worked_out
            ):
                self.fail(
                    f"plural form '{pl}' of '{name}' conflicts with an existing name",
                    f"el plural '{pl}' de '{name}' entra en conflicto con un nombre existente",
                    teach_key="kind_names",
                )
            self.kind_plurals.add(pl)

    def _register_adjective(self, kind_name: str, adj_name: str, *, stored: bool):
        kkey = key_of(kind_name)
        akey = key_of(adj_name)
        bucket = self.adjectives.setdefault(kkey, {})
        if akey in bucket:
            self.fail(
                f"adjective '{adj_name}' is already defined for '{kind_name}'",
                f"el adjetivo '{adj_name}' ya está definido para '{kind_name}'",
                teach_key="taken",
            )
        bucket[akey] = (adj_name, stored)

    def _lookup_adjective(self, kind_name: str, raw_adj: str) -> tuple[str, bool] | None:
        bucket = self.adjectives.get(key_of(kind_name), {})
        direct = bucket.get(key_of(raw_adj))
        if direct is not None:
            return direct
        if self.language == "es":
            from .base import es_adj_forms, shown_name
            low = raw_adj.casefold()
            for canon_adj, is_stored in bucket.values():
                shown = shown_name(canon_adj, "es", self.glossary)
                if low in es_adj_forms(shown) or low in es_adj_forms(canon_adj):
                    return canon_adj, is_stored
        return None

    def _fields_for_type(self, type_name: str) -> dict[str, tuple[str, str]] | None:
        key = key_of(type_name)
        if key in self.kinds:
            return self.kinds[key][1]
        if key in self.records:
            return self.records[key][1]
        return None

    def _owner_info(self, owner: str) -> tuple[str, str, bool, bool] | None:
        key = key_of(owner)
        if key in self.instances:
            canon_inst, kind_name = self.instances[key]
            return canon_inst, kind_name, True, False
        if key in self.variable_types:
            var_type = self.variable_types[key]
            canon_var = self.names[key]
            if key_of(var_type) in self.kinds:
                return canon_var, var_type, True, False
            if key_of(var_type) in self.records:
                return canon_var, var_type, False, False
        for loop_kind in reversed(self.loop_kinds):
            if key_of(loop_kind) == key:
                return loop_kind, loop_kind, True, True
        return None

    def _resolve_field(self, owner: str, prop: str) -> tuple[str, str, str, bool, bool]:
        info = self._owner_info(owner)
        if info is None:
            self.fail(
                f"instance '{owner}' is not defined",
                f"la instancia '{owner}' no está definida",
                teach_key="unknown",
            )
        canon_owner, owner_type, mutable, is_loop = info
        fields = self._fields_for_type(owner_type) or {}
        prop_key = key_of(prop)
        if prop_key not in fields:
            self.fail(
                f"instance '{owner}' has no field '{prop}'",
                f"la instancia '{owner}' no tiene el campo '{prop}'",
                teach_key="unknown_property",
            )
        canon_prop, field_type = fields[prop_key]
        return canon_owner, canon_prop, field_type, mutable, is_loop

    def _make_date(self, raw: str, token: Token) -> DateLiteral:
        if not _DATE_RE.match(raw):
            self.fail(
                "expected a date in YYYY-MM-DD format",
                "se esperaba una fecha con formato AAAA-MM-DD",
                token=token,
                teach_key="types",
            )
        try:
            _calendar_date.fromisoformat(raw)
        except ValueError:
            self.fail(
                f"'{raw}' is not a valid calendar date",
                f"'{raw}' no es una fecha válida del calendario",
                token=token,
                teach_key="types",
            )
        return DateLiteral(raw)

    def _ensure_line_start(self, start_token: Token):
        if start_token.column != start_token.indent:
            self.fail(
                "a sentence that opens a block starts on its own line",
                "las instrucciones con bloque deben comenzar en su propia línea",
                token=start_token,
                teach_key="one_line",
            )

    def _can_be_printed(self, type_name: str) -> bool:
        return type_name in _PRINTABLE_SCALARS or key_of(type_name) in self.kinds

    def _is_valid_map_key_type(self, type_name: str) -> bool:
        return type_name in _MAP_KEY_SCALARS or key_of(type_name) in self.kinds

    def _parse_text_literal(self, tok: Token) -> Expression:
        if not self.fill_ins:
            return self.mark(Text(tok.value), tok, tok)
        raw = tok.raw[1:-1] if len(tok.raw) >= 2 else tok.value
        parts: list[str | Expression] = []
        buf: list[str] = []
        idx = 0
        raw_idx = 0
        val = tok.value
        has_expr = False
        while idx < len(val):
            ch = val[idx]
            if ch == "{":
                if idx + 1 < len(val) and val[idx + 1] == "{":
                    buf.append("{")
                    idx += 2
                    continue
                end = val.find("}", idx + 1)
                if end == -1:
                    self.fail(
                        "unclosed '{' in quoted text; close it with '}' or write '{{' for a literal brace",
                        "falta cerrar la llave '}' en el texto entre comillas; ciérrela con '}' o escriba '{{' para una llave literal",
                        token=tok,
                        teach_key="fill_in",
                    )
                inner = val[idx + 1:end]
                if "{" in inner:
                    self.fail(
                        "nested '{' is not allowed inside a fill-in",
                        "no se permiten llaves '{' anidadas dentro de una sustitución",
                        token=tok,
                        teach_key="fill_in",
                    )
                if not inner.strip():
                    self.fail(
                        "empty '{}' fill-in in quoted text; put a value inside the braces",
                        "la sustitución '{}' está vacía; escriba un valor dentro de las llaves",
                        token=tok,
                        teach_key="fill_in",
                    )
                if buf:
                    parts.append("".join(buf))
                    buf.clear()
                find_at = raw.find("{" + inner + "}", raw_idx)
                col_shift = (find_at + 2) if find_at >= 0 else (idx + 2)
                if find_at >= 0:
                    raw_idx = find_at + len(inner) + 2
                expr = self._parse_fill_in_expr(inner, tok.line, tok.column + col_shift, tok.position + col_shift)
                expr_type = self.type_of(expr)
                if not self._can_be_printed(expr_type):
                    if list_element_type(expr_type) is not None:
                        self.fail(
                            "a list cannot be filled into text directly; use 'joined with'",
                            "una lista no se puede insertar directamente en texto; use 'unido con'",
                            token=tok,
                            teach_key="list",
                        )
                    self.fail(
                        "this value cannot be filled into text directly",
                        "este valor no se puede insertar directamente en texto",
                        token=tok,
                        teach_key="fill_in",
                    )
                parts.append(expr)
                has_expr = True
                idx = end + 1
                continue
            if ch == "}":
                if idx + 1 < len(val) and val[idx + 1] == "}":
                    buf.append("}")
                    idx += 2
                    continue
                self.fail(
                    "unmatched '}' in quoted text; write '}}' for a literal brace",
                    "falta abrir la llave '{' antes de '}'; escriba '}}' para una llave literal",
                    token=tok,
                    teach_key="fill_in",
                )
            buf.append(ch)
            idx += 1
        if not has_expr:
            return self.mark(Text("".join(buf)), tok, tok)
        if buf:
            parts.append("".join(buf))
        return self.mark(Template(tuple(parts)), tok, tok)

    def _parse_fill_in_expr(self, inner: str, line: int, column: int, offset: int) -> Expression:
        sub = type(self)(
            inner,
            self.glossary,
            fill_ins=False,
            max_chars=4096,
            max_tokens=512,
            max_statements=16,
            max_operations=self.max_operations,
            base_line=line,
            base_column=column,
            base_offset=offset,
            folder=self.folder,
            read=self.read,
            loading_chapters=self.loading_chapters,
        )
        sub.names = dict(self.names)
        sub.top_names = set(self.top_names)
        sub.variable_types = dict(self.variable_types)
        sub.kinds = dict(self.kinds)
        sub.records = dict(self.records)
        sub.adjectives = {k: dict(v) for k, v in self.adjectives.items()}
        sub.kind_plurals = set(self.kind_plurals)
        sub.all_fields = set(self.all_fields)
        sub.instances = dict(self.instances)
        sub.verbs = dict(self.verbs)
        sub.worked_out = dict(self.worked_out)
        sub.loop_kinds = list(self.loop_kinds)
        sub.in_try_handler = self.in_try_handler
        sub.in_verb_by_end = self.in_verb_by_end
        sub.in_workout_by_end = self.in_workout_by_end
        sub.workout_return_type = self.workout_return_type
        sub.noun_grammar = dict(self.noun_grammar)
        expr = sub.expression(allow_list_literal=False)
        if sub.token.kind != "end":
            sub.fail(
                f"a fill-in holds one value or calculation, and '{sub.token.value}' is left over",
                f"no se esperaba '{sub.token.value}' dentro de la sustitución '{{...}}'; escriba un solo valor o cálculo entre paréntesis",
                teach_key="fill_in",
            )
        self.spans.update(sub.spans)
        self.opened_by.update(sub.opened_by)
        self.marked.extend(sub.marked)
        self.filled_tokens.extend(sub.tokens[:-1])
        return expr

    def type_of(self, expression: Expression) -> str:
        if isinstance(expression, (Integer, Decimal, ListLength, MapLength, CountKind)):
            return "number"
        if isinstance(expression, BoolLiteral):
            return "yes or no"
        if isinstance(expression, (Text, Template, ListJoin, ProblemText)):
            return "text"
        if isinstance(expression, Money):
            return "money"
        if isinstance(expression, DateLiteral):
            return "date"
        if isinstance(expression, AnswerRef):
            return self.workout_return_type or "unknown"
        if isinstance(expression, PriorValue):
            return self.type_of(expression.target)
        if isinstance(expression, Negate):
            return self.type_of(expression.operand)
        if isinstance(expression, Arithmetic):
            return self.type_of(expression.left)
        if isinstance(expression, WorkOut):
            entry = self.worked_out.get(key_of(expression.name))
            return entry[1] if entry else "number"
        if isinstance(expression, RecordValue):
            return expression.record
        if isinstance(expression, EmptyList):
            return list_type(expression.element_type)
        if isinstance(expression, ListLiteral):
            return list_type(self.type_of(expression.items[0]))
        if isinstance(expression, EmptySet):
            return set_type(expression.element_type)
        if isinstance(expression, SetLiteral):
            return set_type(self.type_of(expression.items[0]))
        if isinstance(expression, EmptyMap):
            return map_type(expression.key_type, expression.value_type)
        if isinstance(expression, ListTotal):
            return list_element_type(self.type_of(expression.target)) or "unknown"
        if isinstance(expression, (ListFirst, ListLast, ListItem, MapGet)):
            return self.type_of(expression.fallback)
        if isinstance(expression, MapKeys):
            kv = map_key_value_types(self.type_of(expression.target))
            return list_type(kv[0]) if kv else "unknown"
        if isinstance(expression, MapValues):
            kv = map_key_value_types(self.type_of(expression.target))
            return list_type(kv[1]) if kv else "unknown"
        if isinstance(expression, FieldRead):
            info = self._owner_info(expression.instance)
            if info is None:
                return "unknown"
            fields = self._fields_for_type(info[1]) or {}
            entry = fields.get(key_of(expression.property))
            return entry[1] if entry else "unknown"
        if isinstance(expression, Name):
            key = key_of(expression.value)
            if key in self.variable_types:
                return self.variable_types[key]
            if key in self.instances:
                return self.instances[key][1]
            for loop_kind in reversed(self.loop_kinds):
                if key_of(loop_kind) == key:
                    return loop_kind
        return "unknown"

    def operator(self) -> str | None:
        if self.token.kind == "*" and self.token.value.casefold() == "times" and self.peek().kind == ":":
            return None
        if self.language == "es" and self.is_word_text("dividido") and self.peek().value.casefold() == "por":
            return "/"
        if self.token.kind in {"+", "-", "*", "/"}:
            return self.token.kind
        if self.token.kind == "minus_word":
            return "-"
        if self.token.kind == "divided" and self.peek().kind == "by":
            return "/"
        return None

    def consume_operator(self, operator: str):
        if operator == "/" and (self.token.kind == "divided" or (self.language == "es" and self.is_word_text("dividido"))):
            self.i += 2
        else:
            self.i += 1

    def expression(
        self,
        minimum: int = 0,
        primary_only: bool = False,
        allow_unparenthesized_record: bool = True,
        allow_list_literal: bool = False,
        leading_es_el: bool = False,
    ) -> Expression:
        self.depth += 1
        try:
            if self.depth > 64:
                self.fail("this calculation exceeds 64 levels of nesting", "el cálculo supera los 64 niveles de anidamiento")
            start_tok = self.token
            left = self._parse_primary(
                allow_unparenthesized_record=allow_unparenthesized_record,
                allow_list_literal=allow_list_literal,
                leading_es_el=leading_es_el,
            )
            left = self._parse_postfix(left, start_tok)
            if isinstance(left, (ListLiteral, EmptyList, SetLiteral, EmptySet, EmptyMap)):
                return left
            precedence = {"+": 10, "-": 10, "*": 20, "/": 20}
            while not primary_only:
                operator = self.operator()
                rank = precedence.get(operator, -1)
                if rank < minimum:
                    break
                self.consume_operator(operator)
                right = self.expression(rank + 1, allow_unparenthesized_record=False, allow_list_literal=False)
                lt = self.type_of(left)
                rt = self.type_of(right)
                if operator in ("+", "-") and lt == "money" and rt == "money":
                    pass
                elif lt != "number" or rt != "number":
                    self.fail(
                        "arithmetic requires numbers",
                        "la aritmética requiere números",
                        teach_key="arith",
                    )
                self._count_operation()
                left = self.mark(Arithmetic(operator, left, right), start_tok)
            return left
        finally:
            self.depth -= 1

    def _parse_postfix(self, left: Expression, start_tok: Token) -> Expression:
        if self._prior_value_ahead():
            if not self.in_verb_by_end:
                self.fail(
                    "'as it was' can be used only inside a verb's 'By the end,' promise",
                    "'como era antes' solo puede usarse dentro de una promesa 'Al final,' de un verbo",
                    teach_key="promise_form",
                )
            if not (isinstance(left, FieldRead) or (isinstance(left, Name) and key_of(left.value) in self.top_names)):
                self.fail(
                    "'as it was' applies only to a stored property or top-level variable",
                    "'como era antes' solo se aplica a una propiedad guardada o una variable superior",
                    teach_key="promise_form",
                )
            self._consume_prior_value()
            left = self.mark(PriorValue(left), start_tok)
        if self._join_ahead():
            elem = list_element_type(self.type_of(left))
            if elem not in _JOINABLE_ELEMENTS:
                self.fail(
                    "'joined with' requires a list of text, numbers, or money",
                    "'unido con' requiere una lista de texto, números o dinero",
                    teach_key="list",
                )
            self._consume_join()
            sep = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.type_of(sep) != "text":
                self.fail(
                    "the separator after 'joined with' must be text",
                    "el separador después de 'unido con' debe ser texto",
                    teach_key="text_only",
                )
            left = self.mark(ListJoin(left, sep), start_tok)
        return left

    def condition(self) -> Condition:
        start_tok = self.token
        left = last = self._atomic_condition()
        op = None
        while self.token.kind in ("and", "or"):
            current = self.token.kind
            if op is not None and current != op:
                self.fail(
                    "do not mix 'and' with 'or' in one condition",
                    "no mezcle 'y' con 'o' en la misma condición",
                    teach_key="and_or",
                )
            op = current
            self.i += 1
            last = self._continued_comparison(last) or self._atomic_condition()
            left = self.mark(Logical(current, left, last), start_tok)
        return left

    def _continued_comparison(self, previous: Condition) -> Condition | None:
        if not isinstance(previous, Comparison):
            return None
        if previous.operator == "==" and self.token.kind in ("integer", "decimal", "money", "text"):
            if self.peek().kind in (":", ".", "end"):
                value = self.token.value
                self.fail(
                    f"say the subject again before '{value}': a whole comparison follows 'and' or 'or'",
                    f"repita el sujeto antes de '{value}': después de 'y' u 'o' va una comparación completa",
                    teach_key="comparison",
                )
        if previous.operator not in (">", "<", ">=", "<="):
            return None
        start_tok = self.token
        if self._comparator_starts(0):
            operator = self._comparator_words(previous.left)
        elif self.token.kind in self.is_kinds and self._comparator_starts(1):
            operator = self._parse_comparator(previous.left)
        else:
            return None
        right = self.expression()
        if self.type_of(right) != self.type_of(previous.left):
            self.fail(
                "a comparison requires values of the same type",
                "una comparación requiere valores del mismo tipo",
                teach_key="compare_kinds",
            )
        return self.mark(Comparison(operator, previous.left, right), start_tok)

    def _atomic_condition(self) -> Condition:
        start_tok = self.token
        left = self.expression()
        membership = self._try_parse_membership(left, start_tok)
        if membership is not None:
            return membership
        adj_cond = self._try_parse_adjective_condition(left, start_tok)
        if adj_cond is not None:
            return adj_cond
        operator = self._parse_comparator(left)
        right = self.expression()
        lt = self.type_of(left)
        rt = self.type_of(right)
        if lt != rt:
            self.fail(
                "a comparison requires values of the same type",
                "una comparación requiere valores del mismo tipo",
                teach_key="compare_kinds",
            )
        if operator in (">", "<", ">=", "<=") and lt not in _ORDERABLE_TYPES:
            self.fail(
                "ordering comparisons require numbers, money, or dates",
                "las comparaciones de orden requieren números, dinero o fechas",
                teach_key="compare_kinds",
            )
        return self.mark(Comparison(operator, left, right), start_tok)

    def _expect_statement_terminator(self, stmt: Statement, *, allow_eof: bool = False):
        if self.consumed_terminator:
            return
        if self.token.kind == ".":
            self.i += 1
            return
        prev_tok = self.prev_token()
        if self.token.kind in ("and", "or") and self.peek().kind != "end" and self._comparator_starts(1):
            self.fail(
                "a rule takes one comparison: write each bound as a rule of its own",
                "una regla lleva una sola comparación: escriba cada límite como una regla propia",
                teach_key="comparison",
            )
        if (
            self.fill_ins
            and isinstance(stmt, Say)
            and prev_tok.kind == "text"
            and (self.token.kind == "end" or self.token.line != prev_tok.line)
        ):
            return
        if allow_eof and self.token.kind == "end" and not self.fill_ins:
            return
        if not self.fill_ins:
            self.fail("put a period between instructions", "ponga un punto entre instrucciones", teach_key="period")
        if self.token.kind == "end" or self.token.line != prev_tok.line:
            self.fail(
                "this sentence is missing its ending period '.'",
                "falta el punto final '.' en esta oración",
                token=prev_tok,
                teach_key="period",
            )
        if self.token.kind == ")":
            self.fail(
                "this ')' has no '(' before it",
                "hay un paréntesis ')' sin su '(' correspondiente",
                teach_key="brackets",
            )
        if self.language == "es" and self.is_word_text("dividido"):
            self.fail(
                "expected 'by' after 'divided'",
                "después de 'dividido' se esperaba 'por' y el divisor (por ejemplo: '10 dividido por 2' o '10 entre 2')",
                teach_key="arith",
            )
        if self.language == "en" and self.token.kind == "divided":
            self.fail(
                "expected 'by' after 'divided'",
                "se esperaba 'por' después de 'dividido'",
                teach_key="arith",
            )
        if isinstance(stmt, Say):
            self.fail(
                f"the sentence is complete before '{self.token.value}'; end it with '.', or join the values with a word such as 'plus'",
                f"no se esperaba '{self.token.value}' después del valor de 'Diga'; use un operador ('más', 'menos', 'por', 'entre' o 'dividido por'), paréntesis '(...)', texto con '{{...}}' o termine con '.'",
                teach_key="sentence_form",
            )
        self.fail(
            f"the sentence is complete before '{self.token.value}'; end it with '.' or take the rest out",
            f"no se esperaba '{self.token.value}' antes del final de la oración; revise los operadores, los paréntesis o termine con '.'",
            teach_key="sentence_form",
        )

    def _parse_block(
        self,
        header_indent: int,
        colon_line: int,
        *,
        allow_promises: bool = False,
        allow_workout_promises: bool = False,
        allow_invariants: bool = False,
    ) -> tuple[tuple[VerbPromise, ...], tuple[Condition, ...], tuple[Statement, ...]]:
        if self.token.kind == "end" or self.token.line == colon_line:
            self.fail(
                "expected an indented block on the next line",
                "se esperaba un bloque con sangría en la siguiente línea",
                teach_key="colon",
            )
        if self.token.indent <= header_indent:
            self.fail("expected an indented block", "se esperaba un bloque con sangría", teach_key="indent")
        block_indent = self.token.indent
        promises: list[VerbPromise] = []
        invariants: list[Condition] = []
        body: list[Statement] = []
        saved_names = dict(self.names)
        saved_types = dict(self.variable_types)
        try:
            while self.token.kind != "end":
                if self.token.indent < block_indent:
                    break
                if self.token.indent > block_indent:
                    self.fail(
                        "this line is indented further than its block",
                        "sangría inesperada dentro del bloque",
                        teach_key="indent",
                    )
                if (allow_promises or allow_workout_promises) and not body and self._promise_ahead(for_workout=allow_workout_promises):
                    promises.append(self._parse_promise(for_workout=allow_workout_promises))
                    self.take(".", "expected '.' after promise", "se esperaba '.' después de la promesa", teach_key="period")
                    continue
                if allow_invariants and not body and self._invariant_ahead():
                    opening = self.token
                    invariants.append(self._parse_invariant())
                    self.mark_part(invariants[-1], "line", opening)
                    self.take(".", "expected '.' after loop invariant", "se esperaba '.' después del invariante del bucle", teach_key="period")
                    continue
                self._count_statement()
                opening = self.token
                stmt = self.statement(in_block=True)
                if isinstance(stmt, ExpectFailure) and not body:
                    self.fail(
                        "this needs the sentence that should fail just above it",
                        "falta la oración que debe fallar justo encima",
                        token=opening,
                        teach_key="example",
                    )
                body.append(stmt)
                self._expect_statement_terminator(stmt, allow_eof=False)
        finally:
            self.names = saved_names
            self.variable_types = saved_types
        if not body:
            self.fail(
                "expected at least one instruction inside the block",
                "se esperaba al menos una instrucción dentro del bloque",
                teach_key="empty_block",
            )
        return tuple(promises), tuple(invariants), tuple(body)

    def _parse_named_example(self, start_tok: Token, in_block: bool) -> NamedExample:
        if in_block:
            self.fail("an example belongs at the top level", "un ejemplo con nombre va en el nivel superior", teach_key="top_level")
        self._ensure_line_start(start_tok)
        self.i += 1
        title_tok = self.take("text", "expected the example's name in quotes", "se esperaba el nombre del ejemplo entre comillas", teach_key="example")
        title = self._parse_text_literal(title_tok)
        if not isinstance(title, Text) or not title.value.strip() or "{" in title.value or "}" in title.value:
            self.fail(
                "an example's name is plain text, with no fill-ins",
                "el nombre de un ejemplo es texto simple, sin sustituciones",
                token=title_tok,
                teach_key="example",
            )
        colon = self.take(":", "expected ':' after the example's name", "se esperaba ':' después del nombre del ejemplo", teach_key="colon")
        self.in_example = True
        try:
            _, _, body = self._parse_block(start_tok.indent, colon.line)
        finally:
            self.in_example = False
        self.consumed_terminator = True
        return self.mark(NamedExample(title, body), start_tok)

    def _require_example(self):
        if not self.in_example:
            self.fail(
                "this expectation belongs in a named example",
                "esta expectativa va dentro de un bloque 'Ejemplo \"...\":'",
                teach_key="example",
            )

    def _expected_text(self) -> Expression:
        text = self.expression()
        if self.type_of(text) != "text":
            self.fail("expected text here", "se esperaba texto aquí", teach_key="text_only")
        return text

    def _expected_value(self, left: Expression, negated: bool, start_tok: Token) -> ExpectValue:
        right = self.expression()
        if self.type_of(left) != self.type_of(right):
            self.fail(
                "a comparison requires values of the same type",
                "una comparación requiere valores del mismo tipo",
                teach_key="compare_kinds",
            )
        return self.mark(ExpectValue(left, right, negated), start_tok)

    def _check_list_target(self, target: Expression, *, require_mutable: bool = False) -> str:
        target_type = self.type_of(target)
        elem = list_element_type(target_type)
        if elem is None:
            self.fail("expected a list here", "se esperaba una lista aquí", teach_key="list")
        if require_mutable:
            self._check_mutable_collection(target)
        return elem

    def _check_collection_target(self, target: Expression, *, require_mutable: bool = False) -> tuple[str, str]:
        target_type = self.type_of(target)
        elem = list_element_type(target_type)
        if elem is not None:
            if require_mutable:
                self._check_mutable_collection(target)
            return "list", elem
        elem = set_element_type(target_type)
        if elem is not None:
            if require_mutable:
                self._check_mutable_collection(target)
            return "set", elem
        self.fail("expected a list or set here", "se esperaba una lista o un conjunto aquí", teach_key="list")

    def _check_map_target(self, target: Expression, *, require_mutable: bool = False) -> tuple[str, str]:
        kv = map_key_value_types(self.type_of(target))
        if kv is None:
            self.fail("expected a map here", "se esperaba un mapa aquí", teach_key="types")
        if require_mutable:
            self._check_mutable_collection(target)
        return kv

    def _check_mutable_collection(self, target: Expression):
        if isinstance(target, Name):
            if key_of(target.value) not in self.names:
                self.fail(
                    "only a variable or field can be changed",
                    "solo se puede modificar una variable o una propiedad guardada",
                    teach_key="changeable",
                )
        elif isinstance(target, FieldRead):
            info = self._owner_info(target.instance)
            if info is None or not info[2]:
                self.fail(
                    f"record '{target.instance}' is immutable and its fields cannot be changed",
                    f"el registro '{target.instance}' es inmutable y sus campos no pueden cambiarse",
                    teach_key="changeable",
                )
        else:
            self.fail(
                "only a variable or field can be changed",
                "solo se puede modificar una variable o una propiedad guardada",
                teach_key="changeable",
            )

    def _export_symbols(self) -> dict:
        allowed = None if self.chapter_shares is None else {key_of(n) for n in self.chapter_shares}

        def shared(name: str) -> bool:
            return allowed is None or key_of(name) in allowed

        exported_kinds = {k: v for k, v in self.kinds.items() if shared(v[0])}
        exported_records = {k: v for k, v in self.records.items() if shared(v[0])}
        exported_adjs = {}
        for kkey, bucket in self.adjectives.items():
            kept = {akey: val for akey, val in bucket.items() if shared(val[0])}
            if kept:
                exported_adjs[kkey] = kept
        exported_instances = {k: v for k, v in self.instances.items() if shared(v[0])}
        exported_verbs = {k: v for k, v in self.verbs.items() if shared(v[0])}
        exported_workouts = {k: v for k, v in self.worked_out.items() if shared(v[0])}
        exported_names = {k: v for k, v in self.names.items() if k in self.top_names and shared(v)}
        exported_vtypes = {k: self.variable_types[k] for k in exported_names}
        return {
            "kinds": exported_kinds,
            "records": exported_records,
            "adjectives": exported_adjs,
            "instances": exported_instances,
            "verbs": exported_verbs,
            "worked_out": exported_workouts,
            "names": exported_names,
            "variable_types": exported_vtypes,
            "noun_grammar": dict(self.noun_grammar),
        }

    def _import_chapter(self, chapter_name: str, book: str | None, start_tok: Token):
        if self.folder is None:
            return
        stem = chapter_name.lower().replace(" ", "_")
        if book:
            path = self.folder / book.lower().replace(" ", "_") / f"{stem}.english"
        else:
            path = self.folder / f"{stem}.english"
        resolved = str(path.resolve())
        if resolved in self.loading_chapters:
            self.fail(
                f"chapter '{chapter_name}' imports itself in a cycle",
                f"el capítulo '{chapter_name}' se importa a sí mismo en un ciclo",
                token=start_tok,
                teach_key="chapter",
            )
        text = None
        if self.read is not None:
            text = self.read(path)
        if text is None:
            if not path.is_file():
                self.fail(
                    f"chapter '{chapter_name}' was not found at {path}",
                    f"no se encontró el capítulo '{chapter_name}' en {path}",
                    token=start_tok,
                    teach_key="chapter",
                )
            text = path.read_text(encoding="utf-8")
        chap_lang = detect_language(text) or "en"
        from . import get_parser
        parser_cls = get_parser(chap_lang)
        sub = parser_cls(
            text,
            self.glossary,
            fill_ins=self.fill_ins,
            folder=path.parent,
            read=self.read,
            loading_chapters=self.loading_chapters | {resolved},
        )
        result = sub.parse_program()
        exports = result.exports or {}
        for k, v in exports.get("kinds", {}).items():
            self.kinds[k] = v
            self._register_type_plural(v[0])
            self.all_fields.update(v[1].keys())
        for k, v in exports.get("records", {}).items():
            self.records[k] = v
            self._register_type_plural(v[0])
            self.all_fields.update(v[1].keys())
        for k, bucket in exports.get("adjectives", {}).items():
            self.adjectives.setdefault(k, {}).update(bucket)
        for k, v in exports.get("instances", {}).items():
            self.instances[k] = v
        for k, v in exports.get("verbs", {}).items():
            self.verbs[k] = v
        for k, v in exports.get("worked_out", {}).items():
            self.worked_out[k] = v
        for k, v in exports.get("names", {}).items():
            self.names[k] = v
            self.top_names.add(k)
        for k, v in exports.get("variable_types", {}).items():
            self.variable_types[k] = v
        for k, v in exports.get("noun_grammar", {}).items():
            self.noun_grammar.setdefault(k, v)

    def parse_program(self) -> ParseResult:
        statements: list[Statement] = []
        offsets: list[int] = []
        while self.token.kind != "end":
            if self.token.indent != 0:
                self.fail(
                    "this line should not be indented",
                    "sangría inesperada en el nivel superior",
                    teach_key="stray_indent",
                )
            self._count_statement()
            offsets.append(self.token.position)
            stmt = self.statement(in_block=False)
            statements.append(stmt)
            self._expect_statement_terminator(stmt, allow_eof=True)
        return ParseResult(
            program=Program(tuple(statements)),
            offsets=tuple(offsets),
            spans=self.spans,
            language=self.language,
            had_header=self.had_header,
            learned_grammar=dict(self.noun_grammar),
            exports=self._export_symbols(),
            tokens=(*self.tokens, *self.filled_tokens),
        )

    def _parse_primary(self, *, allow_unparenthesized_record: bool, allow_list_literal: bool, leading_es_el: bool) -> Expression:
        raise NotImplementedError

    def _prior_value_ahead(self) -> bool:
        raise NotImplementedError

    def _consume_prior_value(self):
        raise NotImplementedError

    def _join_ahead(self) -> bool:
        raise NotImplementedError

    def _consume_join(self):
        raise NotImplementedError

    def _try_parse_membership(self, left: Expression, start_tok: Token) -> Membership | None:
        raise NotImplementedError

    def _try_parse_adjective_condition(self, left: Expression, start_tok: Token) -> HasAdjective | None:
        raise NotImplementedError

    def _parse_comparator(self, left: Expression) -> str:
        raise NotImplementedError

    def _promise_ahead(self, *, for_workout: bool = False) -> bool:
        raise NotImplementedError

    def _parse_promise(self, *, for_workout: bool = False) -> VerbPromise:
        raise NotImplementedError

    def _invariant_ahead(self) -> bool:
        raise NotImplementedError

    def _parse_invariant(self) -> Condition:
        raise NotImplementedError

    def statement(self, in_block: bool = False) -> Statement:
        raise NotImplementedError
