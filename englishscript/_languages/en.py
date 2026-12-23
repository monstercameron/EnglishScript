"""English controlled-grammar front end and canonical core-English printer."""
from __future__ import annotations

import json

from .._source_map import SourceSpan
from ..compiler import pluralize
from .base import (
    LANGUAGE_HEADERS,
    LanguageSourceMap,
    MappedEmitter,
    ROLE_PREPS_EN,
    ROLE_PREP_WORDS,
    Token,
    cap_first,
    en_article,
    key_of,
    read_name,
    shown_name,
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
from .parser_core import BaseParser, is_constant_expr


_EN_OPERATOR_WORDS = {"+": "plus", "-": "minus", "*": "times", "/": "divided by"}
_OPERATOR_SYMBOLS = {"+": "+", "-": "-", "*": "*", "/": "/"}
_EN_COMPARATORS = {
    "==": "is",
    "!=": "is not",
    ">": "is greater than",
    "<": "is less than",
    ">=": "is at least",
    "<=": "is at most",
}
_EN_SCALAR_TYPES = {
    "number_type": "number",
    "money_type": "money",
    "text_type": "text",
    "date_type": "date",
}
_EN_PLURAL_SCALARS = {
    "numbers": "number",
    "money": "money",
    "text": "text",
    "dates": "date",
}


class EnglishParser(BaseParser):
    language = "en"

    def _prior_value_ahead(self) -> bool:
        return (
            self.is_word_text("as")
            and self.is_word_text("it", offset=1)
            and self.is_word_text("was", offset=2)
        )

    def _consume_prior_value(self):
        self.i += 3

    def _join_ahead(self) -> bool:
        return self.is_word_text("joined") and self.peek().kind == "with"

    def _consume_join(self):
        self.i += 2

    def _parse_plural_element_type(self) -> str:
        word = self.token.value.casefold()
        if word in _EN_PLURAL_SCALARS:
            self.i += 1
            return _EN_PLURAL_SCALARS[word]
        if self.token.kind == "word":
            for canon_kind, _fields in self.kinds.values():
                shown_kind = shown_name(canon_kind, "en", self.glossary)
                if key_of(pluralize(shown_kind)) == word or key_of(pluralize(canon_kind)) == word:
                    self.i += 1
                    return canon_kind
        self.fail(
            "expected a list element type such as 'numbers', 'money', 'text', 'dates', or a kind plural",
            "se esperaba un tipo de elemento de lista",
        )

    def declared_type(self) -> str:
        if self.token.kind in _EN_SCALAR_TYPES:
            result = _EN_SCALAR_TYPES[self.token.kind]
            self.i += 1
            return result
        if self.token.kind == "yes_lit" and self.peek().kind == "or" and self.peek(2).kind == "no":
            self.i += 3
            return "yes or no"
        if self.is_word_text("list") and self.peek().kind == "of":
            self.i += 2
            return list_type(self._parse_plural_element_type())
        if self.token.kind == "word":
            candidate = read_name(self.token.value, "en", self.glossary)
            key = key_of(candidate)
            if key in self.kinds:
                self.i += 1
                return self.kinds[key][0]
            if key in self.records:
                self.i += 1
                return self.records[key][0]
        self.fail(
            "expected type 'number', 'money', 'text', 'date', 'yes or no', 'list of ...', or a declared kind or record",
            "se esperaba un tipo válido",
        )

    def _parse_property_list(self) -> tuple[Property, ...]:
        fields = []
        while True:
            if self.token.kind == "a" or self.is_word_text("some"):
                self.i += 1
            field = self.name()
            if key_of(field) in self.worked_out:
                self.fail(
                    f"field '{field}' cannot share the name of a calculated value",
                    f"el campo '{field}' no puede compartir nombre con un cálculo",
                )
            self.take("(", "expected a field type", "se esperaba el tipo del campo")
            field_type = self.declared_type()
            self.take(")", "expected ')' after the field type", "se esperaba ')' después del tipo")
            if any(key_of(item.name) == key_of(field) for item in fields):
                self.fail(f"field '{field}' is declared twice", f"el campo '{field}' está declarado dos veces")
            fields.append(Property(field, field_type))
            if self.token.kind != "and":
                break
            self.i += 1
        return tuple(fields)

    def _parse_whose_fields(
        self, type_name: str, fields_schema: dict[str, tuple[str, str]]
    ) -> tuple[tuple[str, Expression], ...]:
        values = {}
        ordered = []
        while self.token.kind == "whose":
            self.i += 1
            field = self.name()
            field_key = key_of(field)
            if field_key not in fields_schema:
                self.fail(f"kind '{type_name}' has no field '{field}'", f"el tipo '{type_name}' no tiene el campo '{field}'")
            canon_field, expected = fields_schema[field_key]
            if field_key in values:
                self.fail(f"field '{canon_field}' is given twice", f"el campo '{canon_field}' está repetido")
            self.take("is", "expected 'is' before the field value", "se esperaba 'es' antes del valor")
            value = self.expression(
                allow_unparenthesized_record=False,
                allow_list_literal=list_element_type(expected) is not None,
            )
            if self.type_of(value) != expected:
                self.fail(f"field '{canon_field}' requires {expected}", f"el campo '{canon_field}' requiere {expected}")
            values[field_key] = value
            ordered.append((canon_field, value))
            if self.token.kind != "and":
                break
            if self.peek().kind != "whose":
                break
            self.i += 1
        missing = set(fields_schema) - set(values)
        if missing:
            missing_name = fields_schema[sorted(missing)[0]][0]
            self.fail(f"instance is missing field '{missing_name}'", f"a la instancia le falta el campo '{missing_name}'")
        return tuple(ordered)

    def _parse_list_literal(self, start_tok: Token) -> ListLiteral:
        items: list[Expression] = []
        first = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
        elem_type = self.type_of(first)
        if list_element_type(elem_type) is not None or key_of(elem_type) in self.records:
            self.fail("lists hold numbers, money, text, dates, or things", "las listas contienen valores simples o cosas")
        items.append(first)
        while self.token.kind == ",":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item in a list must have the same type", "cada elemento de la lista debe tener el mismo tipo")
            items.append(item)
        if self.token.kind == "and":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item in a list must have the same type", "cada elemento de la lista debe tener el mismo tipo")
            items.append(item)
        return self.mark(ListLiteral(tuple(items)), start_tok)

    def _parse_or_else(self, elem_type: str) -> Expression:
        self.take("or", "expected 'or else' with a fallback value", "se esperaba 'o si no'")
        self.take_word_text("else", "expected 'else' after 'or'", "se esperaba 'si no'")
        fallback = self.expression(primary_only=True, allow_unparenthesized_record=False)
        if self.type_of(fallback) != elem_type:
            self.fail(
                f"the fallback value after 'or else' must be {elem_type}",
                f"el valor alternativo debe ser {elem_type}",
            )
        return fallback

    def _parse_primary(
        self, *, allow_unparenthesized_record: bool, allow_list_literal: bool, leading_es_el: bool
    ) -> Expression:
        tok = self.token
        if tok.kind == "-":
            self.i += 1
            operand = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.type_of(operand) not in ("number", "money"):
                self.fail("negation requires a number or money", "la negación requiere un número o dinero")
            self._count_operation()
            return self.mark(Negate(operand), tok)
        if tok.kind == "integer":
            self.i += 1
            return self.mark(Integer(int(tok.value)), tok, tok)
        if tok.kind == "decimal":
            self.i += 1
            return self.mark(Decimal(tok.value), tok, tok)
        if tok.kind == "money":
            self.i += 1
            return self.mark(Money(int(tok.value)), tok, tok)
        if tok.kind == "yes_lit":
            self.i += 1
            return self.mark(BoolLiteral(True), tok, tok)
        if tok.kind == "no":
            self.i += 1
            return self.mark(BoolLiteral(False), tok, tok)
        if tok.kind == "text":
            self.i += 1
            return self._parse_text_literal(tok)
        if tok.kind == "a":
            if self.is_word_text("list", offset=1) and self.peek(2).kind == "of":
                if not allow_list_literal:
                    self.fail(
                        "a list written out may appear only as the whole value of Let, Set, whose, or The answer is",
                        "una lista escrita solo puede aparecer como valor completo",
                    )
                self.i += 3
                return self._parse_list_literal(tok)
            if self.is_word_text("empty", offset=1) and self.is_word_text("list", offset=2) and self.peek(3).kind == "of":
                self.i += 4
                elem = self._parse_plural_element_type()
                return self.mark(EmptyList(elem), tok)
            if not allow_unparenthesized_record:
                self.fail("wrap nested record values in parentheses", "envuelva los registros anidados entre paréntesis")
            self.i += 1
            rec_name = self.name()
            rec_key = key_of(rec_name)
            if rec_key not in self.records:
                self.fail(f"record '{rec_name}' is not declared", f"el registro '{rec_name}' no está declarado")
            canon_rec, rec_fields = self.records[rec_key]
            fields = self._parse_whose_fields(canon_rec, rec_fields)
            return self.mark(RecordValue(canon_rec, fields), tok)
        if self.is_word_text("item") and key_of("item") not in self.names and key_of("item") not in self.instances:
            saved = self.i
            self.i += 1
            index_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.token.kind == "of":
                if self.type_of(index_expr) != "number":
                    self.fail("list index must be a number", "el índice de la lista debe ser un número")
                self.i += 1
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                elem = self._check_list_target(target)
                fallback = self._parse_or_else(elem)
                return self.mark(ListItem(index_expr, target, fallback), tok)
            self.i = saved
        if tok.kind == "word":
            value = self.name()
            key = key_of(value)
            if self.token.kind == "'s":
                self.i += 1
                prop = self.name()
                canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(value, prop)
                return self.mark(FieldRead(canon_owner, canon_prop), tok)
            if key in self.names:
                return self.mark(Name(self.names[key]), tok, tok)
            if key in self.instances:
                return self.mark(Name(self.instances[key][0]), tok, tok)
            loop_match = next((k for k in reversed(self.loop_kinds) if key_of(k) == key), None)
            if loop_match is None:
                self.fail(
                    f"variable '{value}' is used before it is defined",
                    f"la variable '{value}' se usa antes de definirse",
                    token=tok,
                )
            return self.mark(Name(loop_match), tok, tok)
        if tok.kind == "the":
            return self._parse_the_expression(tok)
        if tok.kind == "(":
            self.i += 1
            inner = self.expression(allow_unparenthesized_record=True, allow_list_literal=False)
            self.take(")", "expected ')'", "se esperaba ')'")
            return self.mark(inner, tok)
        self.fail(
            "write a whole number, a name, or a calculation in parentheses",
            "escriba un número entero, un nombre o un cálculo entre paréntesis",
        )

    def _parse_the_expression(self, tok: Token) -> Expression:
        self.i += 1
        if self.token.kind == "date_type":
            self.i += 1
            lit = self.take("text", "expected an ISO date in quotes", "se esperaba una fecha ISO entre comillas")
            return self.mark(self._make_date(lit.value, lit), tok)
        if self.token.kind == "answer":
            if not self.in_workout_by_end:
                self.fail(
                    "'the answer' can be used only inside a worked-out value's 'By the end,' promise",
                    "'la respuesta' solo puede usarse dentro de 'Al final,'",
                )
            self.i += 1
            return self.mark(AnswerRef(), tok)
        if self.is_word_text("problem") and self.in_try_handler and key_of("problem") not in self.names:
            self.i += 1
            return self.mark(ProblemText(), tok)
        if (
            self.token.kind == "number_type"
            and self.peek().kind == "of"
            and self.is_word_text("items", offset=2)
            and self.peek(3).kind == "in"
        ):
            self.i += 4
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            self._check_list_target(target)
            return self.mark(ListLength(target), tok)
        if self.is_word_text("first") and self.peek().kind == "of":
            saved = self.i
            self.i += 2
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            elem = list_element_type(self.type_of(target))
            if elem is not None:
                fallback = self._parse_or_else(elem)
                return self.mark(ListFirst(target, fallback), tok)
            self.i = saved
        if self.is_word_text("last") and self.peek().kind == "of":
            saved = self.i
            self.i += 2
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            elem = list_element_type(self.type_of(target))
            if elem is not None:
                fallback = self._parse_or_else(elem)
                return self.mark(ListLast(target, fallback), tok)
            self.i = saved
        if self.is_word_text("total") and self.peek().kind == "of":
            saved = self.i
            self.i += 2
            try:
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            except Exception:
                self.i = saved
            else:
                elem = list_element_type(self.type_of(target))
                if elem is not None:
                    if elem not in ("number", "money"):
                        self.fail(
                            "'the total of' requires a list of numbers or money",
                            "'el total de' requiere una lista de números o dinero",
                        )
                    return self.mark(ListTotal(target), tok)
                self.i = saved
        head = self.name()
        head_key = key_of(head)
        if self.token.kind == "'s":
            self.i += 1
            prop = self.name()
            canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(head, prop)
            return self.mark(FieldRead(canon_owner, canon_prop), tok)
        if self.token.kind == "of":
            self.i += 1
            if head_key in self.worked_out:
                canon_work, _ret_type, param_type, extra_roles = self.worked_out[head_key]
                argument = self.expression(primary_only=True)
                if self.type_of(argument) != param_type:
                    self.fail(
                        f"worked-out value requires a {param_type}",
                        f"el cálculo requiere un valor de tipo {param_type}",
                    )
                extra_args: list[tuple[str, Expression]] = []
                for role in extra_roles:
                    expected_word = ROLE_PREP_WORDS["en"][role.preposition]
                    if self.token.kind not in ROLE_PREPS_EN or ROLE_PREPS_EN[self.token.kind] != role.preposition:
                        self.fail(
                            f"expected '{expected_word}' before the next argument of '{canon_work}'",
                            f"se esperaba '{expected_word}'",
                        )
                    self.i += 1
                    arg = self.expression(primary_only=True)
                    if self.type_of(arg) != role.type_name:
                        self.fail(
                            f"worked-out value '{canon_work}' received an argument of the wrong type",
                            f"el cálculo '{canon_work}' recibió un argumento de tipo incorrecto",
                        )
                    extra_args.append((role.preposition, arg))
                return self.mark(WorkOut(canon_work, argument, tuple(extra_args)), tok)
            if self.token.kind == "the":
                self.i += 1
            owner = self.name()
            canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(owner, head)
            return self.mark(FieldRead(canon_owner, canon_prop), tok)
        loop_match = next((k for k in reversed(self.loop_kinds) if key_of(k) == head_key), None)
        if loop_match is None:
            self.fail("expected 'of' or \"'s\" after 'the <name>'", "se esperaba 'de' después del nombre")
        return self.mark(Name(loop_match), tok)

    def _try_parse_membership(self, left: Expression, start_tok: Token) -> Membership | None:
        if self.token.kind != "is":
            return None
        if self.peek().kind == "in":
            self.i += 2
            container = self.expression()
            elem = self._check_list_target(container)
            if self.type_of(left) != elem:
                self.fail("a membership test requires an item of the list's type", "el elemento debe tener el mismo tipo que la lista")
            return self.mark(Membership(left, container, False), start_tok)
        if self.peek().kind == "not" and self.peek(2).kind == "in":
            self.i += 3
            container = self.expression()
            elem = self._check_list_target(container)
            if self.type_of(left) != elem:
                self.fail("a membership test requires an item of the list's type", "el elemento debe tener el mismo tipo que la lista")
            return self.mark(Membership(left, container, True), start_tok)
        return None

    def _parse_comparator(self, left: Expression) -> str:
        self.take("is", "expected a comparison starting with 'is'", "se esperaba una comparación")
        if self.token.kind == "not":
            self.i += 1
            return "!="
        if self.token.kind in ("greater", "more"):
            self.i += 1
            self.take("than", "expected 'than' after 'greater' or 'more'", "se esperaba 'que'")
            return ">"
        if self.token.kind == "less":
            self.i += 1
            self.take("than", "expected 'than' after 'less'", "se esperaba 'que'")
            return "<"
        if self.token.kind == "at":
            self.i += 1
            if self.token.kind == "least":
                self.i += 1
                return ">="
            if self.token.kind == "most":
                self.i += 1
                return "<="
            self.fail("expected 'least' or 'most' after 'at'", "se esperaba 'menos' o 'máximo'")
        return "=="

    def _promise_ahead(self, *, for_workout: bool = False) -> bool:
        if for_workout:
            if self.token.kind == "this" and self.is_word_text("value", offset=1):
                return True
            if self.token.kind == "by" and self.peek().kind == "the" and self.is_word_text("end", offset=2):
                return True
            return False
        if self.token.kind == "this" and self.peek().kind == "verb":
            return True
        if self.token.kind == "on" and self.peek().kind == "success":
            return True
        if self.token.kind == "by" and self.peek().kind == "the" and self.is_word_text("end", offset=2):
            return True
        return False

    def _parse_promise(self, *, for_workout: bool = False) -> VerbPromise:
        start_tok = self.token
        if self.token.kind == "by":
            self.i += 1
            self.take("the", "expected 'By the end,'", "se esperaba 'Al final,'")
            self.take_word_text("end", "expected 'By the end,'", "se esperaba 'Al final,'")
            self.take(",", "expected ',' after 'By the end'", "se esperaba ',' después de 'Al final'")
            if for_workout:
                self.in_workout_by_end = True
            else:
                self.in_verb_by_end = True
            try:
                cond = self.condition()
            finally:
                self.in_workout_by_end = False
                self.in_verb_by_end = False
            return self.mark(VerbPromise("by_end", cond), start_tok)
        if for_workout:
            self.take("this", "expected 'This value works only when'", "se esperaba 'Este valor solo funciona cuando'")
            self.take_word_text("value", "expected 'value' after 'This'", "se esperaba 'valor'")
            self.take("works", "expected 'works only when'", "se esperaba 'solo funciona cuando'")
            self.take("only", "expected 'only when'", "se esperaba 'solo cuando'")
            self.take("when", "expected 'when'", "se esperaba 'cuando'")
            return self.mark(VerbPromise("value_requires", self.condition()), start_tok)
        if self.token.kind == "this":
            self.i += 1
            self.take("verb", "expected 'verb' after 'this'", "se esperaba 'verbo' después de 'este'")
            if self.token.kind == "never":
                self.i += 1
                self.take("fails", "expected 'fails' after 'never'", "se esperaba 'falla' después de 'nunca'")
                return self.mark(VerbPromise("never_fails"), start_tok)
            if self.token.kind == "produces":
                self.i += 1
                self.take("no", "expected 'no external effects'", "se esperaba 'no produce efectos externos'")
                self.take("external", "expected 'external effects'", "se esperaba 'efectos externos'")
                self.take("effects", "expected 'effects'", "se esperaba 'efectos'")
                return self.mark(VerbPromise("no_external"), start_tok)
            if self.is_word_text("changes"):
                self.i += 1
                self.take_word_text("nothing", "expected 'nothing' after 'changes'", "se esperaba 'nada'")
                return self.mark(VerbPromise("changes_nothing"), start_tok)
            if self.token.kind == "works":
                self.i += 1
                self.take("only", "expected 'only when'", "se esperaba 'solo funciona cuando'")
                self.take("when", "expected 'when'", "se esperaba 'cuando'")
                return self.mark(VerbPromise("requires", self.condition()), start_tok)
            self.fail(
                "unsupported verb promise; use 'never fails', 'produces no external effects', 'changes nothing', or 'works only when'",
                "promesa de verbo no admitida",
            )
        self.take("on", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
        self.take("success", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
        self.take(",", "expected ',' after 'On success'", "se esperaba ',' después de 'Al tener éxito'")
        return self.mark(VerbPromise("ensures", self.condition()), start_tok)

    def _invariant_ahead(self) -> bool:
        return (
            self.token.kind == "each"
            and self.is_word_text("time", offset=1)
            and self.is_word_text("round", offset=2)
        )

    def _parse_invariant(self) -> Condition:
        self.i += 3
        self.take(",", "expected ',' after 'Each time round'", "se esperaba ',' después de 'En cada ronda'")
        return self.condition()

    def _finish_kind_rule(self, start_tok: Token, kind: str, prop: str) -> KindRule:
        kind_key = key_of(kind)
        if kind_key not in self.kinds:
            self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
        canon_kind, fields = self.kinds[kind_key]
        prop_key = key_of(prop)
        if prop_key not in fields:
            self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'")
        canon_prop, expected = fields[prop_key]
        self.take("is", "expected 'is never' or 'is always'", "se esperaba 'nunca es' o 'siempre es'")
        always = False
        if self.token.kind == "always":
            self.i += 1
            always = True
            self.take("at", "expected 'at least' or 'at most' after 'always'", "se esperaba 'al menos' o 'como máximo'")
            if self.token.kind == "least":
                self.i += 1
                relation = "at_least"
            elif self.token.kind == "most":
                self.i += 1
                relation = "at_most"
            else:
                self.fail("expected 'least' or 'most' after 'at'", "se esperaba 'menos' o 'máximo'")
        else:
            self.take("never", "expected 'never'", "se esperaba 'nunca'")
            if self.token.kind == "less":
                self.i += 1
                self.take("than", "expected 'than' after 'less'", "se esperaba 'que'")
                relation = "at_least"
            elif self.token.kind in ("greater", "more"):
                self.i += 1
                self.take("than", "expected 'than' after 'more'", "se esperaba 'que'")
                relation = "at_most"
            else:
                self.fail("expected 'less than' or 'more than' after 'never'", "se esperaba 'menor que' o 'mayor que'")
        bound = self.expression()
        if not is_constant_expr(bound):
            self.fail("kind rule bound must be a constant value", "el límite de una regla debe ser constante")
        if expected not in ("number", "money", "date") or self.type_of(bound) != expected:
            self.fail(f"kind rule bound must be {expected}", f"el límite de la regla debe ser {expected}")
        return self.mark(KindRule(canon_kind, canon_prop, relation, bound, always), start_tok)

    def _finish_set_field(self, start_tok: Token, owner: str, prop: str) -> SetField:
        canon_owner, canon_prop, expected, mutable, _is_loop = self._resolve_field(owner, prop)
        if not mutable:
            self.fail(
                f"record '{canon_owner}' is immutable and its fields cannot be changed",
                f"el registro '{canon_owner}' es inmutable y sus campos no pueden cambiarse",
            )
        self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor")
        value = self.expression(allow_list_literal=list_element_type(expected) is not None)
        if self.type_of(value) != expected:
            self.fail(f"field '{canon_prop}' requires {expected}", f"el campo '{canon_prop}' requiere {expected}")
        return self.mark(SetField(canon_owner, canon_prop, value), start_tok)

    def _parse_verb_roles(self, *, require_leading_prep: bool = False) -> tuple[VerbRole, ...]:
        roles: list[VerbRole] = []
        used_preps: set[str] = set()
        used_names: set[str] = set()
        while True:
            prep: str | None = None
            if roles or require_leading_prep:
                if self.token.kind not in ROLE_PREPS_EN:
                    break
                prep = ROLE_PREPS_EN[self.token.kind]
                if prep in used_preps:
                    self.fail(
                        f"role preposition '{prep}' is used twice in the same verb",
                        f"la preposición de rol '{prep}' está repetida",
                    )
                used_preps.add(prep)
                self.i += 1
            self.take("a", "expected 'a' or 'an' before the parameter", "se esperaba 'un' o 'una' antes del parámetro")
            param = self.name()
            param_key = key_of(param)
            if param_key in self.names or param_key in used_names or param_key in self.worked_out or param_key in self.kind_plurals:
                self.fail(f"parameter '{param}' is already defined", f"el parámetro '{param}' ya está definido")
            self.take("(", "expected a parameter type", "se esperaba un tipo de parámetro")
            param_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
            used_names.add(param_key)
            roles.append(VerbRole(prep, param, param_type))
        return tuple(roles)

    def statement(self, in_block: bool = False) -> Statement:
        self.consumed_terminator = False
        start_tok = self.token
        header_indent = start_tok.indent

        if self.token.kind == "the":
            if self.peek().kind == "answer":
                if not self.in_workout:
                    self.fail(
                        "'The answer is' can be used only inside 'To work out'",
                        "'La respuesta es' solo puede usarse dentro de 'Para calcular'",
                    )
                self.i += 2
                self.take("is", "expected 'is' after 'The answer'", "se esperaba 'es'")
                val = self.expression(allow_list_literal=list_element_type(self.workout_return_type or "") is not None)
                if self.type_of(val) != self.workout_return_type:
                    self.fail(
                        f"the answer must be {self.workout_return_type}",
                        f"la respuesta debe ser de tipo {self.workout_return_type}",
                    )
                return self.mark(ReturnAnswer(val), start_tok)
            if in_block:
                self.fail("kind rules belong at the top level", "las reglas de tipo pertenecen al nivel superior")
            self.i += 1
            prop = self.name()
            self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo")
            self.take("a", "expected 'a' before kind name", "se esperaba 'un' o 'una' antes del tipo")
            kind = self.name()
            return self._finish_kind_rule(start_tok, kind, prop)

        if self.token.kind == "a":
            if in_block:
                self.fail(
                    "kind and record declarations belong at the top level",
                    "las declaraciones de tipos y registros pertenecen al nivel superior",
                )
            if self.peek(2).kind == "'s":
                self.i += 1
                kind = self.name()
                self.take("'s", "expected \"'s\" after kind name", "se esperaba posesión")
                prop = self.name()
                return self._finish_kind_rule(start_tok, kind, prop)
            self.i += 1
            name = self.name()
            self._check_top_name_free(name)
            if self.token.kind == "is":
                self.i += 1
                self.take("a", "expected 'a kind of thing' or 'a record with'", "se esperaba 'un tipo de cosa' o 'un registro con'")
                if self.token.kind == "record":
                    self.i += 1
                    self.take("with", "expected 'with' after 'record'", "se esperaba 'con' después de 'registro'")
                    properties = self._parse_property_list()
                    self.records[key_of(name)] = (name, {key_of(item.name): (item.name, item.type_name) for item in properties})
                    self._register_type_plural(name)
                    self.all_fields.update(key_of(item.name) for item in properties)
                    return self.mark(RecordDecl(name, properties), start_tok)
                self.take("kind", "expected 'kind of thing'", "se esperaba 'tipo de cosa'")
                self.take("of", "expected 'of thing'", "se esperaba 'de cosa'")
                self.take("thing", "expected 'thing'", "se esperaba 'cosa'")
                properties = ()
            elif self.token.kind == "has":
                self.i += 1
                properties = self._parse_property_list()
            else:
                self.fail(
                    "expected 'is a kind of thing', 'is a record with', or 'has a typed field'",
                    "se esperaba declaración de tipo o registro",
                )
            self.kinds[key_of(name)] = (name, {key_of(item.name): (item.name, item.type_name) for item in properties})
            self._register_type_plural(name)
            self.all_fields.update(key_of(item.name) for item in properties)
            return self.mark(KindDecl(name, properties), start_tok)

        if self.token.kind == "there":
            if in_block:
                self.fail("named instances belong at the top level", "las instancias con nombre pertenecen al nivel superior")
            self.i += 1
            self.take("is", "expected 'There is'", "se esperaba 'Hay'")
            self.take("a", "expected an instance kind", "se esperaba el tipo de instancia")
            kind = self.name()
            kind_key = key_of(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
            canon_kind, kind_fields = self.kinds[kind_key]
            self.take("called", "expected 'called' and an instance name", "se esperaba 'llamado' y un nombre")
            instance = self.name()
            self._check_top_name_free(instance)
            fields = self._parse_whose_fields(canon_kind, kind_fields)
            self.instances[key_of(instance)] = (instance, canon_kind)
            return self.mark(InstanceDecl(canon_kind, instance, fields), start_tok)

        if self.token.kind == "for":
            if self.is_word_text("example", offset=1):
                self.i += 2
                if self.token.kind == ",":
                    self.i += 1
                cond = self.condition()
                return self.mark(ExampleStmt(cond), start_tok)
            self._ensure_line_start(start_tok)
            self.i += 1
            self.take("each", "expected 'each' after 'For'", "se esperaba 'cada' después de 'Para'")
            item_or_kind = self.name()
            if self.token.kind == "in":
                self.i += 1
                target = self.expression()
                elem_type = self._check_list_target(target)
                item_key = key_of(item_or_kind)
                if item_key in self.names or item_key in self.kinds or item_key in self.records or item_key in self.instances:
                    self.fail(f"'{item_or_kind}' is already in scope here", f"'{item_or_kind}' ya está definido aquí")
                colon = self.take(":", "expected ':' after 'For each <item> in <list>'", "se esperaba ':'")
                self.names[item_key] = item_or_kind
                self.variable_types[item_key] = elem_type
                self.loop_depth += 1
                try:
                    _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
                finally:
                    self.loop_depth -= 1
                    self.names.pop(item_key, None)
                    self.variable_types.pop(item_key, None)
                self.consumed_terminator = True
                return self.mark(ForEachInList(item_or_kind, target, body, invariants), start_tok)
            kind_key = key_of(item_or_kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{item_or_kind}' is not declared", f"el tipo '{item_or_kind}' no está declarado")
            canon_kind = self.kinds[kind_key][0]
            if any(key_of(active) == kind_key for active in self.loop_kinds) or kind_key in self.names:
                self.fail(f"there is already a '{canon_kind}' in scope here", f"ya hay un '{canon_kind}' en este ámbito")
            colon = self.take(":", "expected ':' after 'For each <kind>'", "se esperaba ':'")
            self.loop_kinds.append(canon_kind)
            self.loop_depth += 1
            try:
                _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
            finally:
                self.loop_depth -= 1
                self.loop_kinds.pop()
            self.consumed_terminator = True
            return self.mark(ForEach(canon_kind, body, invariants), start_tok)

        if self.token.kind == "repeat":
            self._ensure_line_start(start_tok)
            self.i += 1
            count = self.expression()
            if self.type_of(count) != "number":
                self.fail("'Repeat' requires a number of times", "'Repita' requiere un número de veces")
            self.take_word_text("times", "expected 'times' after the repeat count", "se esperaba 'veces'")
            colon = self.take(":", "expected ':' after 'Repeat <n> times'", "se esperaba ':'")
            self.loop_depth += 1
            try:
                _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
            finally:
                self.loop_depth -= 1
            self.consumed_terminator = True
            return self.mark(RepeatStmt(count, body, invariants), start_tok)

        if self.token.kind == "while":
            self._ensure_line_start(start_tok)
            self.i += 1
            cond = self.condition()
            colon = self.take(":", "expected ':' after 'While' condition", "se esperaba ':'")
            self.loop_depth += 1
            try:
                _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
            finally:
                self.loop_depth -= 1
            self.consumed_terminator = True
            return self.mark(WhileStmt(cond, body, invariants), start_tok)

        if self.token.kind == "try":
            self._ensure_line_start(start_tok)
            self.i += 1
            colon = self.take(":", "expected ':' after 'Try'", "se esperaba ':' después de 'Intente'")
            _, _, try_body = self._parse_block(header_indent, colon.line)
            if not (
                self.token.kind == "if"
                and self.is_word_text("that", offset=1)
                and self.peek(2).kind == "fails"
                and self.token.indent == header_indent
            ):
                self.fail(
                    "a 'Try:' block must be followed by 'If that fails:' at the same indent",
                    "un bloque 'Intente:' debe ir seguido de 'Si eso falla:'",
                )
            self.i += 3
            fail_colon = self.take(":", "expected ':' after 'If that fails'", "se esperaba ':'")
            prev_try = self.in_try_handler
            self.in_try_handler = True
            try:
                _, _, fail_body = self._parse_block(header_indent, fail_colon.line)
            finally:
                self.in_try_handler = prev_try
            always_body: tuple[Statement, ...] = ()
            if self.is_word_text("either") and self.is_word_text("way", offset=1) and self.token.indent == header_indent:
                self.i += 2
                always_colon = self.take(":", "expected ':' after 'Either way'", "se esperaba ':'")
                _, _, always_body = self._parse_block(header_indent, always_colon.line)
            self.consumed_terminator = True
            return self.mark(TryStmt(try_body, fail_body, always_body), start_tok)

        if self.token.kind == "fail":
            self.i += 1
            self.take("because", "expected 'because' after 'Fail'", "se esperaba 'porque'")
            reason = self.expression()
            if self.type_of(reason) != "text":
                self.fail("'Fail because' requires text", "'Falle porque' requiere texto")
            return self.mark(FailStmt(reason), start_tok)

        if self.token.kind == "stop":
            self.i += 1
            if self.is_word_text("repeating"):
                if self.loop_depth == 0:
                    self.fail("'Stop repeating' can be used only inside a loop", "'Deje de repetir' solo puede usarse dentro de un bucle")
                self.i += 1
                return self.mark(ControlStmt("stop_repeating"), start_tok)
            if not self.in_verb:
                self.fail("'Stop.' can be used only inside a verb", "'Deténgase.' solo puede usarse dentro de un verbo")
            return self.mark(ControlStmt("stop"), start_tok)

        if self.token.kind == "skip":
            self.i += 1
            self.take("this", "expected 'Skip this round.'", "se esperaba 'Salte esta ronda.'")
            self.take_word_text("round", "expected 'Skip this round.'", "se esperaba 'Salte esta ronda.'")
            if self.loop_depth == 0:
                self.fail("'Skip this round' can be used only inside a loop", "'Salte esta ronda' solo puede usarse dentro de un bucle")
            return self.mark(ControlStmt("skip_round"), start_tok)

        if self.token.kind == "add":
            self.i += 1
            item = self.expression()
            self.take("to", "expected 'to' after the item to add", "se esperaba 'a'")
            target = self.expression()
            elem = self._check_list_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail(f"cannot add {self.type_of(item)} to a list of {elem}", "el elemento no coincide con el tipo de la lista")
            return self.mark(ListAdd(item, target), start_tok)

        if self.token.kind == "remove":
            self.i += 1
            item = self.expression()
            self.take("from", "expected 'from' after the item to remove", "se esperaba 'de'")
            target = self.expression()
            elem = self._check_list_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail(f"cannot remove {self.type_of(item)} from a list of {elem}", "el elemento no coincide con el tipo de la lista")
            return self.mark(ListRemove(item, target), start_tok)

        if self.token.kind == "if":
            self._ensure_line_start(start_tok)
            self.i += 1
            cond = self.condition()
            colon = self.take(":", "expected ':' after condition", "se esperaba ':' después de la condición")
            _, _, then_body = self._parse_block(header_indent, colon.line)
            else_body: tuple[Statement, ...] = ()
            if self.token.kind == "otherwise" and self.token.indent == header_indent:
                self.i += 1
                else_colon = self.take(":", "expected ':' after 'Otherwise'", "se esperaba ':' después de 'Si no'")
                _, _, else_body = self._parse_block(header_indent, else_colon.line)
            self.consumed_terminator = True
            return self.mark(IfStmt(cond, then_body, else_body), start_tok)

        if self.token.kind == "to":
            return self._parse_to_declaration(start_tok, in_block, header_indent)

        if self.token.kind == "let":
            self.i += 1
            name = self.name()
            key = key_of(name)
            if key in self.names:
                self.fail(f"variable '{name}' is already defined", f"la variable '{name}' ya está definida")
            if key in self.kinds or key in self.records or key in self.kind_plurals or key in self.instances or key in self.worked_out:
                self.fail(
                    f"'{name}' already names a kind, record, instance, or calculation",
                    f"'{name}' ya nombra un tipo, registro, instancia o cálculo",
                )
            self.take("(", "expected a value type after the variable name", "se esperaba un tipo después del nombre")
            value_type = self.declared_type()
            self.take(")", "expected ')' after the type", "se esperaba ')' después del tipo")
            self.take("be", "expected 'be'", "se esperaba 'igual a'")
            value = self.expression(allow_list_literal=list_element_type(value_type) is not None)
            if self.type_of(value) != value_type:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
            self.names[key] = name
            self.variable_types[key] = value_type
            if not in_block:
                self.top_names.add(key)
            return self.mark(Let(name, value, value_type), start_tok)

        if self.token.kind == "set":
            self.i += 1
            if self.is_word_text("item") and key_of("item") not in self.names:
                saved = self.i
                self.i += 1
                idx_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                if self.token.kind == "of":
                    if self.type_of(idx_expr) != "number":
                        self.fail("list index must be a number", "el índice de la lista debe ser un número")
                    self.i += 1
                    target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                    elem = self._check_list_target(target, require_mutable=True)
                    self.take("to", "expected 'to' before the new value", "se esperaba 'a'")
                    val = self.expression()
                    if self.type_of(val) != elem:
                        self.fail(f"list item requires {elem}", f"el elemento requiere {elem}")
                    return self.mark(ListSetItem(idx_expr, target, val), start_tok)
                self.i = saved
            if self.token.kind == "the":
                self.i += 1
                first = self.name()
                if self.token.kind == "'s":
                    self.i += 1
                    return self._finish_set_field(start_tok, first, self.name())
                self.take("of", "expected 'of' or \"'s\" in field assignment", "se esperaba 'de'")
                if self.token.kind == "the":
                    self.i += 1
                return self._finish_set_field(start_tok, self.name(), first)
            if self.token.kind == "word" and self.peek().kind == "'s":
                owner = self.name()
                self.i += 1
                return self._finish_set_field(start_tok, owner, self.name())
            var_name = self.name()
            key = key_of(var_name)
            if key not in self.names:
                self.fail(f"variable '{var_name}' is used before it is defined", f"la variable '{var_name}' se usa antes de definirse")
            self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor")
            expected = self.variable_types[key]
            value = self.expression(allow_list_literal=list_element_type(expected) is not None)
            if self.type_of(value) != expected:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
            return self.mark(SetVar(self.names[key], value), start_tok)

        if self.token.kind == "say":
            self.i += 1
            val = self.expression()
            if list_element_type(self.type_of(val)) is not None:
                self.fail(
                    "a list cannot be said directly; use 'joined with'",
                    "una lista no puede decirse directamente; use 'unido con'",
                )
            return self.mark(Say(val), start_tok)

        if self.token.kind == "in":
            if self.loop_kinds:
                self.fail(
                    "'In every case' cannot appear inside a 'For each' loop",
                    "'En todos los casos' no puede aparecer dentro de un bucle 'Para cada'",
                )
            self.i += 1
            self.take("every", "expected 'every case'", "se esperaba 'todos los casos'")
            self.take("case", "expected 'every case'", "se esperaba 'todos los casos'")
            self.take(",", "expected ',' after 'every case'", "se esperaba ',' después de 'todos los casos'")
            cond = self.condition()
            if isinstance(cond, Comparison) and cond.operator == "==":
                return self.mark(AssertEqual(cond.left, cond.right), start_tok)
            return self.mark(AssertCondition(cond), start_tok)

        if self.token.kind == "word" and key_of(read_name(self.token.value, "en", self.glossary)) in self.verbs:
            raw_name = self.name()
            canon_verb, roles = self.verbs[key_of(raw_name)]
            args = []
            for index, role in enumerate(roles):
                prep = None
                if index > 0:
                    expected_word = ROLE_PREP_WORDS["en"][role.preposition]
                    if self.token.kind not in ROLE_PREPS_EN or ROLE_PREPS_EN[self.token.kind] != role.preposition:
                        self.fail(
                            f"expected '{expected_word}' before the next argument of '{canon_verb}'",
                            f"se esperaba '{expected_word}'",
                        )
                    prep = role.preposition
                    self.i += 1
                arg = self.expression()
                if self.type_of(arg) != role.type_name:
                    self.fail(
                        f"verb '{canon_verb}' received an argument of the wrong type",
                        f"el verbo '{canon_verb}' recibió un argumento de tipo incorrecto",
                    )
                args.append((prep, arg))
            return self.mark(VerbCall(canon_verb, tuple(args)), start_tok)

        self.fail(
            "expected Let, Say, or an assertion; a declared verb call must name a declared verb",
            "se esperaba Sea, Diga o una afirmación; una llamada debe nombrar un verbo declarado",
        )

    def _parse_to_declaration(self, start_tok: Token, in_block: bool, header_indent: int) -> Statement:
        if in_block:
            self.fail("verb declarations belong at the top level", "las declaraciones de verbos pertenecen al nivel superior")
        self._ensure_line_start(start_tok)
        self.i += 1
        if self.token.kind == "work":
            self.i += 1
            self.take("out", "expected 'work out'", "se esperaba 'calcular'")
            if self.token.kind == "the":
                self.i += 1
            name = self.name()
            self._check_top_name_free(name)
            if key_of(name) in self.all_fields:
                self.fail(
                    f"calculated value '{name}' cannot share a name with a field",
                    f"el cálculo '{name}' no puede compartir nombre con un campo",
                )
            self.take("(", "expected a result type in parentheses", "se esperaba el tipo del resultado")
            return_type = self.declared_type()
            self.take(")", "expected ')' after the result type", "se esperaba ')' después del tipo del resultado")
            self.take("of", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
            self.take("a", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
            parameter = self.name()
            self.take("(", "expected a parameter type in parentheses", "se esperaba el tipo del parámetro")
            parameter_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
            extra_roles = self._parse_verb_roles(require_leading_prep=True)
            colon = self.take(":", "expected ':' before the answer", "se esperaba ':' antes de la respuesta")
            pkey = key_of(parameter)
            if pkey in self.names:
                self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido")
            if any(key_of(r.name) == pkey for r in extra_roles):
                self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido")
            self.names[pkey] = parameter
            self.variable_types[pkey] = parameter_type
            for role in extra_roles:
                rkey = key_of(role.name)
                self.names[rkey] = role.name
                self.variable_types[rkey] = role.type_name
            prev_in_w = self.in_workout
            prev_ret = self.workout_return_type
            self.in_workout = True
            self.workout_return_type = return_type
            try:
                if self.token.line == colon.line:
                    self.take("the", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("answer", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("is", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    answer = self.expression(allow_list_literal=list_element_type(return_type) is not None)
                    if self.type_of(answer) != return_type:
                        self.fail(f"the answer must be {return_type}", f"la respuesta debe ser {return_type}")
                    self.take(".", "expected '.' after the answer", "se esperaba '.' después de la respuesta")
                    promises: tuple[VerbPromise, ...] = ()
                    body: tuple[Statement, ...] = ()
                else:
                    promises, _, body = self._parse_block(header_indent, colon.line, allow_workout_promises=True)
                    if (
                        not promises
                        and len(body) == 1
                        and isinstance(body[0], ReturnAnswer)
                        and return_type == "number"
                        and parameter_type == "number"
                        and not extra_roles
                    ):
                        answer = body[0].value
                        body = ()
                    else:
                        answer = None
            finally:
                self.in_workout = prev_in_w
                self.workout_return_type = prev_ret
                self.names.pop(pkey, None)
                self.variable_types.pop(pkey, None)
                for role in extra_roles:
                    rkey = key_of(role.name)
                    self.names.pop(rkey, None)
                    self.variable_types.pop(rkey, None)
            self.worked_out[key_of(name)] = (name, return_type, parameter_type, extra_roles)
            self.consumed_terminator = True
            return self.mark(
                WorkOutDecl(name, parameter, answer, return_type, parameter_type, extra_roles, promises, body),
                start_tok,
            )

        name = self.name()
        if key_of(name) in self.verbs:
            self.fail(f"verb '{name}' is already defined", f"el verbo '{name}' ya está definido")
        roles = self._parse_verb_roles()
        colon = self.take(":", "expected ':' before the verb body", "se esperaba ':' antes del cuerpo del verbo")
        if self.token.line == colon.line:
            if len(roles) != 1:
                self.fail("expected an indented block on the next line", "se esperaba un bloque con sangría en la siguiente línea")
            role = roles[0]
            key = key_of(role.name)
            say_tok = self.take("say", "a typed verb body must say its parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
            self.names[key] = role.name
            self.variable_types[key] = role.type_name
            try:
                body_expr = self.expression()
            finally:
                self.names.pop(key, None)
                self.variable_types.pop(key, None)
            if not isinstance(body_expr, Name) or key_of(body_expr.value) != key:
                self.fail("a typed verb body must say its actual parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
            self.take(".", "expected '.' after the verb body", "se esperaba '.' después del cuerpo del verbo")
            self.verbs[key_of(name)] = (name, roles)
            self.consumed_terminator = True
            say_stmt = self.mark(Say(Name(role.name)), say_tok)
            return self.mark(VerbDecl(name, roles, (), (say_stmt,)), start_tok)
        for role in roles:
            rkey = key_of(role.name)
            self.names[rkey] = role.name
            self.variable_types[rkey] = role.type_name
        prev_in_v = self.in_verb
        self.in_verb = True
        try:
            promises, _, body = self._parse_block(header_indent, colon.line, allow_promises=True)
        finally:
            self.in_verb = prev_in_v
            for role in roles:
                rkey = key_of(role.name)
                self.names.pop(rkey, None)
                self.variable_types.pop(rkey, None)
        self.verbs[key_of(name)] = (name, roles)
        self.consumed_terminator = True
        return self.mark(VerbDecl(name, roles, promises, body), start_tok)


def validate_logical(cond: Condition, outer_op: str | None = None):
    if isinstance(cond, Logical):
        if cond.operator not in ("and", "or"):
            raise ValueError(f"unsupported logical operator: {cond.operator}")
        if outer_op is not None and cond.operator != outer_op:
            raise ValueError("cannot mix 'and' and 'or' in one condition")
        if isinstance(cond.right, Logical):
            raise ValueError("Logical conditions must be left-associated")
        validate_logical(cond.left, cond.operator)


def _en_plural_type(elem_type: str, glossary: dict, native: bool) -> str:
    if elem_type == "number":
        return "numbers"
    if elem_type in ("money", "text"):
        return elem_type
    if elem_type == "date":
        return "dates"
    shown = elem_type if native else shown_name(elem_type, "en", glossary)
    return pluralize(shown)


def _en_type(type_name: str, glossary: dict, native: bool) -> str:
    elem = list_element_type(type_name)
    if elem is not None:
        return f"list of {_en_plural_type(elem, glossary, native)}"
    if type_name in ("number", "money", "text", "date", "yes or no"):
        return type_name
    return type_name if native else shown_name(type_name, "en", glossary)


def _escape_controlled_str(text: str, fill_ins: bool) -> str:
    if fill_ins:
        text = text.replace("{", "{{").replace("}", "}}")
    return json.dumps(text, ensure_ascii=False)


def _escape_native_str(text: str) -> str:
    return text.replace('"', '""').replace("{", "{{").replace("}", "}}")


def _escape_controlled_segment(text: str) -> str:
    dumped = json.dumps(text.replace("{", "{{").replace("}", "}}"), ensure_ascii=False)
    return dumped[1:-1]


class _EnglishPrinter:
    def __init__(
        self,
        glossary: dict,
        *,
        native: bool,
        fill_ins: bool,
        spans: dict[int, SourceSpan] | None = None,
        emitter: MappedEmitter | None = None,
    ):
        self.glossary = glossary
        self.native = native
        self.fill_ins = fill_ins
        self.spans = spans or {}
        self.emitter = emitter
        self.operators = _OPERATOR_SYMBOLS if native else _EN_OPERATOR_WORDS
        self._buf: list[str] = []

    def show(self, name: str) -> str:
        return name if self.native else shown_name(name, "en", self.glossary)

    def span_of(self, node, fallback: SourceSpan | None = None) -> SourceSpan | None:
        return self.spans.get(id(node), fallback)

    def emit(self, text: str, span: SourceSpan | None = None):
        if self.emitter is not None:
            self.emitter.write(text, span)
        else:
            self._buf.append(text)

    def emit_expr(
        self,
        expr: Expression,
        parent: int = 0,
        loop_kinds: frozenset = frozenset(),
        fallback_span: SourceSpan | None = None,
        with_article_for_var: bool = False,
    ):
        sp = self.span_of(expr, fallback_span)
        if isinstance(expr, Integer):
            self.emit(str(expr.value), sp)
            return
        if isinstance(expr, Decimal):
            self.emit(expr.value, sp)
            return
        if isinstance(expr, Money):
            self.emit(f"${expr.value // 100}.{expr.value % 100:02d}", sp)
            return
        if isinstance(expr, DateLiteral):
            self.emit(f'the date "{expr.value}"', sp)
            return
        if isinstance(expr, BoolLiteral):
            self.emit("yes" if expr.value else "no", sp)
            return
        if isinstance(expr, ProblemText):
            self.emit("the problem", sp)
            return
        if isinstance(expr, AnswerRef):
            self.emit("the answer", sp)
            return
        if isinstance(expr, PriorValue):
            self.emit_expr(expr.target, 0, loop_kinds, sp)
            self.emit(" as it was", sp)
            return
        if isinstance(expr, Text):
            if self.native:
                self.emit('"' + _escape_native_str(expr.value) + '"', sp)
            else:
                self.emit(_escape_controlled_str(expr.value, self.fill_ins), sp)
            return
        if isinstance(expr, Template):
            self.emit('"', sp)
            for part in expr.parts:
                if isinstance(part, str):
                    self.emit(_escape_native_str(part) if self.native else _escape_controlled_segment(part), sp)
                else:
                    self.emit("{", self.span_of(part, sp))
                    self.emit_expr(part, 0, loop_kinds, sp)
                    self.emit("}", self.span_of(part, sp))
            self.emit('"', sp)
            return
        if isinstance(expr, Negate):
            self.emit("-", sp)
            simple = isinstance(expr.operand, (Integer, Decimal, Money, Name)) and not (
                isinstance(expr.operand, Name) and key_of(expr.operand.value) in loop_kinds
            )
            if not simple:
                self.emit("(", sp)
            self.emit_expr(expr.operand, 0, loop_kinds, sp)
            if not simple:
                self.emit(")", sp)
            return
        if isinstance(expr, FieldRead):
            owner_shown = self.show(expr.instance)
            owner = f"the {owner_shown}" if key_of(expr.instance) in loop_kinds else owner_shown
            self.emit(f"{owner}'s {self.show(expr.property)}", sp)
            return
        if isinstance(expr, RecordValue):
            rname = self.show(expr.record)
            self.emit(f"{en_article(rname)} {rname} ", sp)
            for idx, (fkey, fval) in enumerate(expr.fields):
                if idx > 0:
                    self.emit(" and ", sp)
                self.emit(f"whose {self.show(fkey)} is ", sp)
                if isinstance(fval, RecordValue):
                    self.emit("(", sp)
                    self.emit_expr(fval, 0, loop_kinds, sp)
                    self.emit(")", sp)
                else:
                    self.emit_expr(fval, 0, loop_kinds, sp)
            return
        if isinstance(expr, ListLiteral):
            self.emit("a list of ", sp)
            n = len(expr.items)
            for idx, item in enumerate(expr.items):
                if idx > 0:
                    self.emit(" and " if idx == n - 1 else ", ", sp)
                self.emit_expr(item, 0, loop_kinds, sp)
            return
        if isinstance(expr, EmptyList):
            self.emit(f"an empty list of {_en_plural_type(expr.element_type, self.glossary, self.native)}", sp)
            return
        if isinstance(expr, ListLength):
            self.emit("the number of items in ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, ListTotal):
            self.emit("the total of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, ListFirst):
            self.emit("the first of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" or else ", sp)
            self.emit_expr(expr.fallback, 0, loop_kinds, sp)
            return
        if isinstance(expr, ListLast):
            self.emit("the last of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" or else ", sp)
            self.emit_expr(expr.fallback, 0, loop_kinds, sp)
            return
        if isinstance(expr, ListItem):
            self.emit("item ", sp)
            self._emit_primary_arg(expr.index, loop_kinds, sp)
            self.emit(" of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" or else ", sp)
            self.emit_expr(expr.fallback, 0, loop_kinds, sp)
            return
        if isinstance(expr, ListJoin):
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" joined with ", sp)
            self.emit_expr(expr.separator, 0, loop_kinds, sp)
            return
        if isinstance(expr, Name):
            owner = self.show(expr.value)
            if key_of(expr.value) in loop_kinds or with_article_for_var:
                self.emit(f"the {owner}", sp)
            else:
                self.emit(owner, sp)
            return
        if isinstance(expr, WorkOut):
            self.emit(f"the {self.show(expr.name)} of ", sp)
            self._emit_primary_arg(expr.argument, loop_kinds, sp)
            for prep, arg in expr.extra_arguments:
                self.emit(f" {ROLE_PREP_WORDS['en'][prep]} ", sp)
                self._emit_primary_arg(arg, loop_kinds, sp)
            return
        precedence = 10 if expr.operator in "+-" else 20
        wrap = precedence < parent
        if wrap:
            self.emit("(", sp)
        self.emit_expr(expr.left, precedence, loop_kinds, sp)
        self.emit(f" {self.operators[expr.operator]} ", sp)
        need_right_parens = self.native and isinstance(expr.right, Negate) and expr.operator == "-"
        if need_right_parens:
            self.emit("(", sp)
        self.emit_expr(expr.right, precedence + 1, loop_kinds, sp)
        if need_right_parens:
            self.emit(")", sp)
        if wrap:
            self.emit(")", sp)

    def _emit_primary_arg(self, arg: Expression, loop_kinds: frozenset, sp: SourceSpan | None):
        needs_parens = isinstance(arg, (Arithmetic, Negate, FieldRead, WorkOut, ListFirst, ListLast, ListItem, ListJoin))
        if needs_parens:
            self.emit("(", sp)
        self.emit_expr(arg, 0, loop_kinds, sp)
        if needs_parens:
            self.emit(")", sp)

    def emit_condition(self, cond: Condition, loop_kinds: frozenset = frozenset(), fallback_span: SourceSpan | None = None):
        validate_logical(cond)
        sp = self.span_of(cond, fallback_span)
        if isinstance(cond, Logical):
            self.emit_condition(cond.left, loop_kinds, sp)
            self.emit(f" {cond.operator} ", sp)
            self.emit_condition(cond.right, loop_kinds, sp)
            return
        if isinstance(cond, Membership):
            self.emit_expr(cond.item, 0, loop_kinds, sp)
            self.emit(" is not in " if cond.negated else " is in ", sp)
            self.emit_expr(cond.container, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        self.emit_expr(cond.left, 0, loop_kinds, sp)
        self.emit(f" {_EN_COMPARATORS[cond.operator]} ", sp)
        self.emit_expr(cond.right, 0, loop_kinds, sp)

    def emit_promise(self, promise: VerbPromise, indent: int, loop_kinds: frozenset, fallback_span: SourceSpan | None):
        sp = self.span_of(promise, fallback_span)
        pad = " " * indent
        if promise.kind == "never_fails":
            self.emit(f"{pad}This verb never fails.\n", sp)
            return
        if promise.kind == "no_external":
            self.emit(f"{pad}This verb produces no external effects.\n", sp)
            return
        if promise.kind == "changes_nothing":
            self.emit(f"{pad}This verb changes nothing.\n", sp)
            return
        if promise.kind == "requires":
            self.emit(f"{pad}This verb works only when ", sp)
            self.emit_condition(promise.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if promise.kind == "value_requires":
            self.emit(f"{pad}This value works only when ", sp)
            self.emit_condition(promise.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if promise.kind == "ensures":
            self.emit(f"{pad}On success, ", sp)
            self.emit_condition(promise.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if promise.kind == "by_end":
            self.emit(f"{pad}By the end, ", sp)
            self.emit_condition(promise.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        raise TypeError(f"unsupported promise: {promise.kind}")

    def _props_text(self, properties: tuple[Property, ...]) -> str:
        parts = []
        for prop in properties:
            shown = self.show(prop.name)
            tname = _en_type(prop.type_name, self.glossary, self.native)
            parts.append(f"{en_article(shown)} {shown} ({tname})")
        return " and ".join(parts)

    def _roles_text(self, roles: tuple[VerbRole, ...], *, leading_prep: bool = False) -> str:
        parts = []
        for idx, role in enumerate(roles):
            shown = self.show(role.name)
            tname = _en_type(role.type_name, self.glossary, self.native)
            piece = f"{en_article(shown)} {shown} ({tname})"
            if idx > 0 or leading_prep:
                piece = f"{ROLE_PREP_WORDS['en'][role.preposition]} {piece}"
            parts.append(piece)
        return " ".join(parts)

    def emit_statement(self, stmt: Statement, indent: int = 0, loop_kinds: frozenset = frozenset()):
        sp = self.span_of(stmt)
        pad = " " * indent
        if isinstance(stmt, Let):
            shown_type = _en_type(stmt.type_name, self.glossary, self.native)
            if self.native:
                self.emit(f"{pad}Let the {stmt.name} ({shown_type}) be ", sp)
            else:
                self.emit(f"{pad}Let {self.show(stmt.name)} ({shown_type}) be ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, SetVar):
            if self.native:
                self.emit(f"{pad}Set the {stmt.name} to ", sp)
            else:
                self.emit(f"{pad}Set {self.show(stmt.name)} to ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, SetField):
            owner_shown = self.show(stmt.instance)
            owner = f"the {owner_shown}" if key_of(stmt.instance) in loop_kinds else owner_shown
            self.emit(f"{pad}Set {owner}'s {self.show(stmt.property)} to ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ListAdd):
            self.emit(f"{pad}Add ", sp)
            self.emit_expr(stmt.item, 0, loop_kinds, sp)
            self.emit(" to ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ListRemove):
            self.emit(f"{pad}Remove ", sp)
            self.emit_expr(stmt.item, 0, loop_kinds, sp)
            self.emit(" from ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ListSetItem):
            self.emit(f"{pad}Set item ", sp)
            self._emit_primary_arg(stmt.index, loop_kinds, sp)
            self.emit(" of ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" to ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, Say):
            self.emit(f"{pad}Say ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, AssertEqual):
            self.emit(f"{pad}In every case, ", sp)
            self.emit_expr(stmt.left, 0, loop_kinds, sp)
            self.emit(" is ", sp)
            self.emit_expr(stmt.right, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, AssertCondition):
            self.emit(f"{pad}In every case, ", sp)
            self.emit_condition(stmt.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ExampleStmt):
            self.emit(f"{pad}For example, ", sp)
            self.emit_condition(stmt.condition, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, KindDecl):
            shown = self.show(stmt.name)
            art = en_article(shown, capitalized=True)
            if stmt.properties:
                self.emit(f"{pad}{art} {shown} has {self._props_text(stmt.properties)}.\n", sp)
            else:
                self.emit(f"{pad}{art} {shown} is a kind of thing.\n", sp)
            return
        if isinstance(stmt, RecordDecl):
            shown = self.show(stmt.name)
            art = en_article(shown, capitalized=True)
            self.emit(f"{pad}{art} {shown} is a record with {self._props_text(stmt.properties)}.\n", sp)
            return
        if isinstance(stmt, InstanceDecl):
            kshown = self.show(stmt.kind)
            ishown = self.show(stmt.name)
            self.emit(f"{pad}There is {en_article(kshown)} {kshown} called {ishown}", sp)
            if stmt.fields:
                self.emit(" ", sp)
                for idx, (fkey, fval) in enumerate(stmt.fields):
                    if idx > 0:
                        self.emit(" and ", sp)
                    self.emit(f"whose {self.show(fkey)} is ", sp)
                    if isinstance(fval, RecordValue):
                        self.emit("(", sp)
                        self.emit_expr(fval, 0, loop_kinds, sp)
                        self.emit(")", sp)
                    else:
                        self.emit_expr(fval, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, KindRule):
            kshown = self.show(stmt.kind)
            pshown = self.show(stmt.property)
            art = en_article(kshown, capitalized=True)
            if stmt.always:
                rel = "always at least" if stmt.relation == "at_least" else "always at most"
            else:
                rel = "never less than" if stmt.relation == "at_least" else "never more than"
            self.emit(f"{pad}{art} {kshown}'s {pshown} is {rel} ", sp)
            self.emit_expr(stmt.bound, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, IfStmt):
            self.emit(f"{pad}If ", sp)
            self.emit_condition(stmt.condition, loop_kinds, sp)
            self.emit(":\n", sp)
            for inner in stmt.then_body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            if stmt.else_body:
                self.emit(f"{pad}Otherwise:\n", sp)
                for inner in stmt.else_body:
                    self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, RepeatStmt):
            self.emit(f"{pad}Repeat ", sp)
            self.emit_expr(stmt.count, 0, loop_kinds, sp)
            self.emit(" times:\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of(inv, sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of(inv, sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, WhileStmt):
            self.emit(f"{pad}While ", sp)
            self.emit_condition(stmt.condition, loop_kinds, sp)
            self.emit(":\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of(inv, sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of(inv, sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, ForEach):
            inner_loops = loop_kinds | {key_of(stmt.kind)}
            self.emit(f"{pad}For each {self.show(stmt.kind)}:\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of(inv, sp))
                self.emit_condition(inv, inner_loops, sp)
                self.emit(".\n", self.span_of(inv, sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, inner_loops)
            return
        if isinstance(stmt, ForEachInList):
            self.emit(f"{pad}For each {self.show(stmt.item_name)} in ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(":\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of(inv, sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of(inv, sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, TryStmt):
            self.emit(f"{pad}Try:\n", sp)
            for inner in stmt.try_body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            self.emit(f"{pad}If that fails:\n", sp)
            for inner in stmt.fail_body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            if stmt.always_body:
                self.emit(f"{pad}Either way:\n", sp)
                for inner in stmt.always_body:
                    self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, FailStmt):
            self.emit(f"{pad}Fail because ", sp)
            self.emit_expr(stmt.reason, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ReturnAnswer):
            self.emit(f"{pad}The answer is ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ControlStmt):
            text = {"stop": "Stop.", "stop_repeating": "Stop repeating.", "skip_round": "Skip this round."}[stmt.kind]
            self.emit(f"{pad}{text}\n", sp)
            return
        if isinstance(stmt, VerbDecl):
            if not stmt.roles or not stmt.body:
                raise ValueError("VerbDecl requires at least one role and at least one body statement")
            roles_str = self._roles_text(stmt.roles)
            self.emit(f"{pad}To {self.show(stmt.name)} {roles_str}:\n", sp)
            for promise in stmt.promises:
                self.emit_promise(promise, indent + 2, loop_kinds, sp)
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, VerbCall):
            if not stmt.arguments:
                raise ValueError("VerbCall requires at least one argument")
            self.emit(f"{pad}{cap_first(self.show(stmt.name))}", sp)
            for idx, (prep, arg) in enumerate(stmt.arguments):
                if idx > 0:
                    if prep not in ROLE_PREP_WORDS["en"]:
                        raise ValueError(f"unsupported role preposition: {prep}")
                    self.emit(f" {ROLE_PREP_WORDS['en'][prep]}", sp)
                self.emit(" ", sp)
                self.emit_expr(arg, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, WorkOutDecl):
            p = self.show(stmt.parameter)
            ret_t = _en_type(stmt.return_type, self.glossary, self.native)
            param_t = _en_type(stmt.parameter_type, self.glossary, self.native)
            extra = (" " + self._roles_text(stmt.extra_roles, leading_prep=True)) if stmt.extra_roles else ""
            self.emit(
                f"{pad}To work out the {self.show(stmt.name)} ({ret_t}) of {en_article(p)} {p} ({param_t}){extra}:\n",
                sp,
            )
            for promise in stmt.promises:
                self.emit_promise(promise, indent + 2, loop_kinds, sp)
            if stmt.body:
                for inner in stmt.body:
                    self.emit_statement(inner, indent + 2, loop_kinds)
            else:
                self.emit(f"{pad}  The answer is ", sp)
                self.emit_expr(stmt.answer, 0, loop_kinds, sp)
                self.emit(".\n", sp)
            return
        raise TypeError(f"unsupported statement: {type(stmt).__name__}")

    def text(self) -> str:
        return "".join(self._buf)


def render_english(program: Program, glossary=None, *, header: bool = False, fill_ins: bool = True) -> str:
    normalized = validate_glossary(glossary)
    printer = _EnglishPrinter(normalized, native=False, fill_ins=fill_ins)
    if header:
        printer.emit(LANGUAGE_HEADERS["en"] + "\n")
    for stmt in program.statements:
        printer.emit_statement(stmt)
    return printer.text()


def lower_to_english(
    program: Program,
    spans: dict[int, SourceSpan] | None = None,
    original_source: str = "",
    language: str = "en",
) -> tuple[str, LanguageSourceMap]:
    emitter = MappedEmitter(original_source, language)
    printer = _EnglishPrinter({}, native=True, fill_ins=True, spans=spans, emitter=emitter)
    for stmt in program.statements:
        printer.emit_statement(stmt)
    return emitter.build()
