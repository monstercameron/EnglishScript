"""Shared deterministic parser core for controlled-grammar front ends."""
from __future__ import annotations

from datetime import date as _calendar_date
import re

from .._source_map import SourceSpan
from ..compiler import pluralize
from .base import (
    ControlledLanguageError,
    ParseResult,
    RESERVED,
    Token,
    key_of,
    lex_source,
    read_name,
    shown_name,
    span_for_tokens,
    validate_glossary,
)
from .ir import (
    AnswerRef,
    Arithmetic,
    AssertCondition,
    AssertEqual,
    BoolLiteral,
    Comparison,
    Condition,
    ControlStmt,
    DateLiteral,
    Decimal,
    EmptyList,
    ExampleStmt,
    Expression,
    FailStmt,
    FieldRead,
    ForEach,
    ForEachInList,
    IfStmt,
    InstanceDecl,
    Integer,
    KindDecl,
    KindRule,
    Let,
    ListAdd,
    ListFirst,
    ListItem,
    ListJoin,
    ListLast,
    ListLength,
    ListLiteral,
    ListRemove,
    ListSetItem,
    ListTotal,
    Logical,
    Membership,
    Money,
    Name,
    Negate,
    PriorValue,
    ProblemText,
    Program,
    Property,
    RecordDecl,
    RecordValue,
    RepeatStmt,
    ReturnAnswer,
    Say,
    SetField,
    SetVar,
    Statement,
    Template,
    Text,
    TryStmt,
    VerbCall,
    VerbDecl,
    VerbPromise,
    VerbRole,
    WhileStmt,
    WorkOut,
    WorkOutDecl,
    list_element_type,
    list_type,
)


_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_PRINTABLE_SCALARS = frozenset({"number", "money", "text", "date", "yes or no"})
_JOINABLE_ELEMENTS = frozenset({"number", "money", "text"})
_ORDERABLE_TYPES = frozenset({"number", "money", "date"})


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
    ):
        self.source = source
        self.fill_ins = fill_ins
        self.max_statements = max_statements
        self.max_operations = max_operations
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
        self.kind_plurals: set[str] = set()
        self.all_fields: set[str] = set()
        self.instances: dict[str, tuple[str, str]] = {}
        self.verbs: dict[str, tuple[str, tuple[VerbRole, ...]]] = {}
        self.worked_out: dict[str, tuple[str, str, str, tuple[VerbRole, ...]]] = {}
        self.loop_kinds: list[str] = []
        self.loop_depth: int = 0
        self.in_verb: bool = False
        self.in_workout: bool = False
        self.workout_return_type: str | None = None
        self.in_try_handler: bool = False
        self.in_verb_by_end: bool = False
        self.in_workout_by_end: bool = False
        self.noun_grammar: dict[str, tuple[str, str]] = {}
        self.glossary = validate_glossary(glossary)
        self.consumed_terminator = False
        self.depth = 0
        self.operation_count = 0
        self.statement_count = 0
        self.spans: dict[int, SourceSpan] = {}

    @property
    def token(self) -> Token:
        return self.tokens[self.i]

    def peek(self, offset: int = 1) -> Token:
        index = self.i + offset
        return self.tokens[index] if index < len(self.tokens) else self.tokens[-1]

    def prev_token(self) -> Token:
        return self.tokens[self.i - 1] if self.i > 0 else self.tokens[0]

    def mark(self, node, start_tok: Token, end_tok: Token | None = None):
        self.spans[id(node)] = span_for_tokens(start_tok, end_tok or self.prev_token())
        return node

    def fail(self, english: str, spanish: str, *, token: Token | None = None, hint_en: str = "", hint_es: str = ""):
        tok = self.token if token is None else token
        msg = spanish if self.language == "es" else english
        hint = hint_es if self.language == "es" else hint_en
        raise ControlledLanguageError(
            self.language,
            tok.position,
            msg,
            line=tok.line,
            column=tok.column,
            width=tok.width,
            hint=hint,
        )

    def take(self, kind: str, english: str, spanish: str) -> Token:
        if self.token.kind != kind:
            self.fail(english, spanish)
        token = self.token
        self.i += 1
        return token

    def is_word_text(self, *words: str, offset: int = 0) -> bool:
        tok = self.peek(offset) if offset else self.token
        return tok.kind != "end" and tok.value.casefold() in words

    def take_word_text(self, expected: str, english: str, spanish: str) -> Token:
        if self.token.kind == "end" or self.token.value.casefold() != expected:
            self.fail(english, spanish)
        tok = self.token
        self.i += 1
        return tok

    def name(self) -> str:
        if self.token.kind != "word":
            self.fail("reserved words cannot be variable names", "las palabras reservadas no pueden ser nombres de variable")
        token = self.token
        if not token.value.isalpha() or token.value.casefold() in RESERVED or token.value.startswith("__"):
            self.fail(
                "variable names must contain only core-supported letters and cannot be reserved",
                "los nombres solo pueden contener letras admitidas y no reservadas",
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
            self.fail(f"'{name}' is already defined", f"'{name}' ya está definido")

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
                )
            self.kind_plurals.add(pl)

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
            self.fail(f"instance '{owner}' is not defined", f"la instancia '{owner}' no está definida")
        canon_owner, owner_type, mutable, is_loop = info
        fields = self._fields_for_type(owner_type) or {}
        prop_key = key_of(prop)
        if prop_key not in fields:
            self.fail(f"instance '{owner}' has no field '{prop}'", f"la instancia '{owner}' no tiene el campo '{prop}'")
        canon_prop, field_type = fields[prop_key]
        return canon_owner, canon_prop, field_type, mutable, is_loop

    def _make_date(self, raw: str, token: Token) -> DateLiteral:
        if not _DATE_RE.match(raw):
            self.fail("expected a date in YYYY-MM-DD format", "se esperaba una fecha con formato AAAA-MM-DD", token=token)
        try:
            _calendar_date.fromisoformat(raw)
        except ValueError:
            self.fail(f"'{raw}' is not a valid calendar date", f"'{raw}' no es una fecha válida del calendario", token=token)
        return DateLiteral(raw)

    def _ensure_line_start(self, start_token: Token):
        if start_token.column != start_token.indent:
            self.fail(
                "a sentence that opens a block starts on its own line",
                "las instrucciones con bloque deben comenzar en su propia línea",
                token=start_token,
            )

    def _can_be_printed(self, type_name: str) -> bool:
        return type_name in _PRINTABLE_SCALARS or key_of(type_name) in self.kinds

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
                        "llave '{' sin cerrar en el texto; ciérrela con '}' o escriba '{{' para una llave literal",
                        token=tok,
                    )
                inner = val[idx + 1:end]
                if "{" in inner:
                    self.fail(
                        "nested '{' is not allowed inside a fill-in",
                        "no se permiten llaves '{' anidadas dentro de una sustitución",
                        token=tok,
                    )
                if not inner.strip():
                    self.fail(
                        "empty '{}' fill-in in quoted text",
                        "sustitución '{}' vacía en el texto",
                        token=tok,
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
                        )
                    self.fail(
                        "this value cannot be filled into text directly",
                        "este valor no se puede insertar directamente en texto",
                        token=tok,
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
                    "llave '}' sin abrir en el texto; escriba '}}' para una llave literal",
                    token=tok,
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
        )
        sub.names = dict(self.names)
        sub.top_names = set(self.top_names)
        sub.variable_types = dict(self.variable_types)
        sub.kinds = dict(self.kinds)
        sub.records = dict(self.records)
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
                "a fill-in holds one value, so take out the extra words",
                "palabras inesperadas dentro de una sustitución de texto",
            )
        self.spans.update(sub.spans)
        return expr

    def type_of(self, expression: Expression) -> str:
        if isinstance(expression, (Integer, Decimal, ListLength)):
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
        if isinstance(expression, ListTotal):
            return list_element_type(self.type_of(expression.target)) or "unknown"
        if isinstance(expression, (ListFirst, ListLast, ListItem)):
            return self.type_of(expression.fallback)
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
        if self.token.kind in {"+", "-", "*", "/"}:
            return self.token.kind
        if self.token.kind == "minus_word":
            return "-"
        if self.token.kind == "divided" and self.peek().kind == "by":
            return "/"
        return None

    def consume_operator(self, operator: str):
        if operator == "/" and self.token.kind == "divided":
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
            if isinstance(left, (ListLiteral, EmptyList)):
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
                    self.fail("arithmetic requires numbers", "la aritmética requiere números")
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
                )
            if not (isinstance(left, FieldRead) or (isinstance(left, Name) and key_of(left.value) in self.top_names)):
                self.fail(
                    "'as it was' applies only to a stored property or top-level variable",
                    "'como era antes' solo se aplica a una propiedad guardada o una variable superior",
                )
            self._consume_prior_value()
            left = self.mark(PriorValue(left), start_tok)
        if self._join_ahead():
            elem = list_element_type(self.type_of(left))
            if elem not in _JOINABLE_ELEMENTS:
                self.fail(
                    "'joined with' requires a list of text, numbers, or money",
                    "'unido con' requiere una lista de texto, números o dinero",
                )
            self._consume_join()
            sep = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.type_of(sep) != "text":
                self.fail(
                    "the separator after 'joined with' must be text",
                    "el separador después de 'unido con' debe ser texto",
                )
            left = self.mark(ListJoin(left, sep), start_tok)
        return left

    def condition(self) -> Condition:
        start_tok = self.token
        left = self._atomic_condition()
        op = None
        while self.token.kind in ("and", "or"):
            current = self.token.kind
            if op is not None and current != op:
                self.fail(
                    "do not mix 'and' with 'or' in one condition",
                    "no mezcle 'y' con 'o' en la misma condición",
                )
            op = current
            self.i += 1
            right = self._atomic_condition()
            left = self.mark(Logical(current, left, right), start_tok)
        return left

    def _atomic_condition(self) -> Condition:
        start_tok = self.token
        left = self.expression()
        membership = self._try_parse_membership(left, start_tok)
        if membership is not None:
            return membership
        operator = self._parse_comparator(left)
        right = self.expression()
        lt = self.type_of(left)
        rt = self.type_of(right)
        if lt != rt:
            self.fail("a comparison requires values of the same type", "una comparación requiere valores del mismo tipo")
        if operator in (">", "<", ">=", "<=") and lt not in _ORDERABLE_TYPES:
            self.fail(
                "ordering comparisons require numbers, money, or dates",
                "las comparaciones de orden requieren números, dinero o fechas",
            )
        return self.mark(Comparison(operator, left, right), start_tok)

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
            self.fail("expected an indented block on the next line", "se esperaba un bloque con sangría en la siguiente línea")
        if self.token.indent <= header_indent:
            self.fail("expected an indented block", "se esperaba un bloque con sangría")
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
                    self.fail("this line is indented further than its block", "sangría inesperada dentro del bloque")
                if (allow_promises or allow_workout_promises) and not body and self._promise_ahead(for_workout=allow_workout_promises):
                    promises.append(self._parse_promise(for_workout=allow_workout_promises))
                    self.take(".", "expected '.' after promise", "se esperaba '.' después de la promesa")
                    continue
                if allow_invariants and not body and self._invariant_ahead():
                    invariants.append(self._parse_invariant())
                    self.take(".", "expected '.' after loop invariant", "se esperaba '.' después del invariante del bucle")
                    continue
                self._count_statement()
                stmt = self.statement(in_block=True)
                body.append(stmt)
                if self.consumed_terminator:
                    continue
                self.take(".", "put a period between instructions", "ponga un punto entre instrucciones")
        finally:
            self.names = saved_names
            self.variable_types = saved_types
        if not body:
            self.fail("expected at least one instruction inside the block", "se esperaba al menos una instrucción dentro del bloque")
        return tuple(promises), tuple(invariants), tuple(body)

    def _check_list_target(self, target: Expression, *, require_mutable: bool = False) -> str:
        target_type = self.type_of(target)
        elem = list_element_type(target_type)
        if elem is None:
            self.fail("expected a list here", "se esperaba una lista aquí")
        if require_mutable:
            if isinstance(target, Name):
                if key_of(target.value) not in self.names:
                    self.fail("only a list variable or field can be changed", "solo se puede modificar una variable o campo de lista")
            elif isinstance(target, FieldRead):
                info = self._owner_info(target.instance)
                if info is None or not info[2]:
                    self.fail(
                        f"record '{target.instance}' is immutable and its fields cannot be changed",
                        f"el registro '{target.instance}' es inmutable y sus campos no pueden cambiarse",
                    )
            else:
                self.fail("only a list variable or field can be changed", "solo se puede modificar una variable o campo de lista")
        return elem

    def parse_program(self) -> ParseResult:
        statements: list[Statement] = []
        offsets: list[int] = []
        while self.token.kind != "end":
            if self.token.indent != 0:
                self.fail("this line should not be indented", "sangría inesperada en el nivel superior")
            self._count_statement()
            offsets.append(self.token.position)
            stmt = self.statement(in_block=False)
            statements.append(stmt)
            if self.consumed_terminator:
                continue
            if self.token.kind == ".":
                self.i += 1
            elif self.token.kind != "end":
                self.fail("put a period between instructions", "ponga un punto entre instrucciones")
        return ParseResult(
            program=Program(tuple(statements)),
            offsets=tuple(offsets),
            spans=self.spans,
            language=self.language,
            had_header=self.had_header,
            learned_grammar=dict(self.noun_grammar),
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
