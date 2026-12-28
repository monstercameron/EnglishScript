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
    AdjectiveComputedDecl,
    AdjectiveStoredDecl,
    AnswerRef,
    Arithmetic,
    AssertCondition,
    AssertEqual,
    BoolLiteral,
    ChapterShares,
    Comparison,
    Condition,
    ControlStmt,
    CountKind,
    DateLiteral,
    Decimal,
    EmptyList,
    EmptyMap,
    EmptySet,
    ExampleStmt,
    ExpectFailure,
    ExpectSaid,
    ExpectValue,
    Expression,
    FailStmt,
    FieldRead,
    ForEach,
    ForEachInList,
    HasAdjective,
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
    MapGet,
    MapKeys,
    MapLength,
    MapRemoveEntry,
    MapSetEntry,
    MapValues,
    Membership,
    Money,
    Name,
    NamedExample,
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
    SetAdjective,
    SetField,
    SetLiteral,
    SetVar,
    Statement,
    Template,
    Text,
    TryStmt,
    UseChapter,
    VerbCall,
    VerbDecl,
    VerbPromise,
    VerbRole,
    WheneverStmt,
    WhileStmt,
    WorkOut,
    WorkOutDecl,
    list_element_type,
    list_type,
    map_key_value_types,
    map_type,
    set_element_type,
    set_type,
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

    def _match_plural_kind(self, word: str) -> str | None:
        low = word.casefold()
        for canon_kind, _fields in self.kinds.values():
            shown_kind = shown_name(canon_kind, "en", self.glossary)
            if key_of(pluralize(shown_kind)) == low or key_of(pluralize(canon_kind)) == low:
                return canon_kind
        return None

    def _parse_plural_element_type(self) -> str:
        word = self.token.value.casefold()
        if word in _EN_PLURAL_SCALARS:
            self.i += 1
            return _EN_PLURAL_SCALARS[word]
        if self.token.kind == "word":
            found = self._match_plural_kind(self.token.value)
            if found is not None:
                self.i += 1
                return found
        self.fail(
            "expected a list or set element type such as 'numbers', 'money', 'text', 'dates', or a kind plural",
            "se esperaba un tipo de elemento",
            teach_key="types",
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
        if self.token.kind == "set" and self.peek().kind == "of":
            self.i += 2
            return set_type(self._parse_plural_element_type())
        if self.is_word_text("map") and self.peek().kind == "from":
            self.i += 2
            key_t = self.declared_type()
            if not self._is_valid_map_key_type(key_t):
                self.fail(f"a map key cannot be {key_t}", "tipo de clave de mapa no admitido", teach_key="types")
            self.take("to", "expected 'to' after map key type", "se esperaba 'a'", teach_key="types")
            val_t = self.declared_type()
            return map_type(key_t, val_t)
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
            "expected type 'number', 'money', 'text', 'date', 'yes or no', 'list of ...', 'set of ...', 'map from ... to ...', or a declared kind or record",
            "se esperaba un tipo válido",
            teach_key="types",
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
                    teach_key="taken",
                )
            self.take("(", "expected a field type", "se esperaba el tipo del campo", teach_key="kind_form")
            field_type = self.declared_type()
            self.take(")", "expected ')' after the field type", "se esperaba ')' después del tipo", teach_key="brackets")
            if any(key_of(item.name) == key_of(field) for item in fields):
                self.fail(f"field '{field}' is declared twice", f"el campo '{field}' está declarado dos veces", teach_key="taken")
            fields.append(Property(field, field_type))
            if self.token.kind != "and":
                break
            self.i += 1
        return tuple(fields)

    def _allows_collection_literal(self, expected_type: str) -> bool:
        return (
            list_element_type(expected_type) is not None
            or set_element_type(expected_type) is not None
            or map_key_value_types(expected_type) is not None
        )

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
                self.fail(f"kind '{type_name}' has no field '{field}'", f"el tipo '{type_name}' no tiene el campo '{field}'", teach_key="unknown_property")
            canon_field, expected = fields_schema[field_key]
            if field_key in values:
                self.fail(f"field '{canon_field}' is given twice", f"el campo '{canon_field}' está repetido", teach_key="thing_form")
            self.take("is", "expected 'is' before the field value", "se esperaba 'es' antes del valor", teach_key="thing_form")
            value = self.expression(
                allow_unparenthesized_record=False,
                allow_list_literal=self._allows_collection_literal(expected),
            )
            if self.type_of(value) != expected:
                self.fail(f"field '{canon_field}' requires {expected}", f"el campo '{canon_field}' requiere {expected}", teach_key="fit", at=value)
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
            self.fail(f"instance is missing field '{missing_name}'", f"a la instancia le falta el campo '{missing_name}'", teach_key="thing_form")
        return tuple(ordered)

    def _parse_collection_items(self) -> tuple[Expression, ...]:
        items: list[Expression] = []
        first = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
        elem_type = self.type_of(first)
        if (
            list_element_type(elem_type) is not None
            or set_element_type(elem_type) is not None
            or map_key_value_types(elem_type) is not None
            or key_of(elem_type) in self.records
        ):
            self.fail("lists and sets hold numbers, money, text, dates, or things", "las listas y conjuntos contienen valores simples o cosas", teach_key="list")
        items.append(first)
        while self.token.kind == ",":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item must have the same type", "cada elemento debe tener el mismo tipo", teach_key="list")
            items.append(item)
        if self.token.kind == "and":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item must have the same type", "cada elemento debe tener el mismo tipo", teach_key="list")
            items.append(item)
        return tuple(items)

    def _parse_or_else(self, elem_type: str) -> Expression:
        self.take("or", "expected 'or else' with a fallback value", "se esperaba 'o si no'", teach_key="maybe_nothing")
        self.take_word_text("else", "expected 'else' after 'or'", "se esperaba 'si no'", teach_key="maybe_nothing")
        fallback = self.expression(primary_only=True, allow_unparenthesized_record=False)
        if self.type_of(fallback) != elem_type:
            self.fail(
                f"the fallback value after 'or else' must be {elem_type}",
                f"el valor alternativo debe ser {elem_type}",
                at=fallback,
                teach_key="fit",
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
                self.fail("negation requires a number or money", "la negación requiere un número o dinero", teach_key="arith")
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
        if tok.kind == "its":
            if not self.loop_kinds:
                self.fail("'its' can be used only when a single thing is in view", "'su' solo puede usarse cuando hay una cosa en ámbito", teach_key="pronoun")
            self.i += 1
            prop = self.name()
            canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(self.loop_kinds[-1], prop)
            return self.mark(FieldRead(canon_owner, canon_prop), tok)
        if tok.kind == "a":
            if self.is_word_text("list", offset=1) and self.peek(2).kind == "of":
                if not allow_list_literal:
                    self.fail(
                        "a list written out may appear only as the whole value of Let, Set, whose, or The answer is",
                        "una lista escrita solo puede aparecer como valor completo",
                        teach_key="list",
                    )
                self.i += 3
                return self.mark(ListLiteral(self._parse_collection_items()), tok)
            if self.peek().kind == "set" and self.peek(2).kind == "of":
                if not allow_list_literal:
                    self.fail(
                        "a set written out may appear only as the whole value of Let, Set, whose, or The answer is",
                        "un conjunto escrito solo puede aparecer como valor completo",
                        teach_key="list",
                    )
                self.i += 3
                return self.mark(SetLiteral(self._parse_collection_items()), tok)
            if self.is_word_text("empty", offset=1):
                if self.is_word_text("list", offset=2) and self.peek(3).kind == "of":
                    self.i += 4
                    elem = self._parse_plural_element_type()
                    return self.mark(EmptyList(elem), tok)
                if self.peek(2).kind == "set" and self.peek(3).kind == "of":
                    self.i += 4
                    elem = self._parse_plural_element_type()
                    return self.mark(EmptySet(elem), tok)
                if self.is_word_text("map", offset=2) and self.peek(3).kind == "from":
                    self.i += 4
                    key_t = self.declared_type()
                    if not self._is_valid_map_key_type(key_t):
                        self.fail(f"a map key cannot be {key_t}", "tipo de clave de mapa no admitido", teach_key="types")
                    self.take("to", "expected 'to' after map key type", "se esperaba 'a'", teach_key="types")
                    val_t = self.declared_type()
                    return self.mark(EmptyMap(key_t, val_t), tok)
            if not allow_unparenthesized_record:
                self.fail("wrap nested record values in parentheses", "envuelva los registros anidados entre paréntesis", teach_key="brackets")
            self.i += 1
            rec_name = self.name()
            rec_key = key_of(rec_name)
            if rec_key not in self.records:
                self.fail(f"record '{rec_name}' is not declared", f"el registro '{rec_name}' no está declarado", teach_key="unknown_kind")
            canon_rec, rec_fields = self.records[rec_key]
            fields = self._parse_whose_fields(canon_rec, rec_fields)
            return self.mark(RecordValue(canon_rec, fields), tok)
        if self.is_word_text("item") and key_of("item") not in self.names and key_of("item") not in self.instances:
            saved = self.i
            self.i += 1
            index_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.token.kind == "of":
                if self.type_of(index_expr) != "number":
                    self.fail("list index must be a number", "el índice de la lista debe ser un número", teach_key="fit", at=index_expr)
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
                    teach_key="unknown_variable",
                )
            return self.mark(Name(loop_match), tok, tok)
        if tok.kind == "the":
            return self._parse_the_expression(tok)
        if tok.kind == "(":
            self.i += 1
            if self.token.kind == ")":
                self.fail(
                    "expected a value or calculation inside '()'",
                    "falta un valor o cálculo dentro de los paréntesis '()'",
                    teach_key="brackets",
                )
            inner = self.expression(allow_unparenthesized_record=True, allow_list_literal=False)
            self.take(")", "expected ')' to close the parentheses", "falta cerrar el paréntesis ')'", teach_key="brackets")
            return self.mark(inner, tok)
        self.fail(
            "write a whole number, a name, or a calculation in parentheses",
            "escriba un número entero, un nombre o un cálculo entre paréntesis",
            teach_key="value_needed",
        )

    def _parse_the_expression(self, tok: Token) -> Expression:
        self.i += 1
        if self.token.kind == "date_type":
            self.i += 1
            lit = self.take("text", "expected an ISO date in quotes", "se esperaba una fecha ISO entre comillas", teach_key="quotes")
            return self.mark(self._make_date(lit.value, lit), tok)
        if self.token.kind == "answer":
            if not self.in_workout_by_end:
                self.fail(
                    "'the answer' can be used only inside a worked-out value's 'By the end,' promise",
                    "'la respuesta' solo puede usarse dentro de 'Al final,'",
                    teach_key="answer_place",
                )
            self.i += 1
            return self.mark(AnswerRef(), tok)
        if self.is_word_text("problem") and self.in_try_handler and key_of("problem") not in self.names:
            self.i += 1
            return self.mark(ProblemText(), tok)
        if self.token.kind == "number_type" and self.peek().kind == "of":
            if self.is_word_text("items", offset=2) and self.peek(3).kind == "in":
                self.i += 4
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self._check_collection_target(target)
                return self.mark(ListLength(target), tok)
            if self.is_word_text("entries", offset=2) and self.peek(3).kind == "in":
                self.i += 4
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self._check_map_target(target)
                return self.mark(MapLength(target), tok)
            saved = self.i
            self.i += 2
            if self.token.kind == "word":
                direct_kind = self._match_plural_kind(self.token.value)
                if direct_kind is not None:
                    self.i += 1
                    return self.mark(CountKind(direct_kind), tok)
                if self.peek().kind == "word":
                    adj_kind = self._match_plural_kind(self.peek().value)
                    if adj_kind is not None:
                        raw_adj = read_name(self.token.value, "en", self.glossary)
                        found_adj = self._lookup_adjective(adj_kind, raw_adj)
                        if found_adj is not None:
                            self.i += 2
                            return self.mark(CountKind(adj_kind, found_adj[0]), tok)
            self.i = saved
        if self.is_word_text("entry") and self.peek().kind == "for":
            self.i += 2
            key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
            self.take("in", "expected 'in' before the map", "se esperaba 'en' antes del mapa", teach_key="sentence_form")
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            key_t, val_t = self._check_map_target(target)
            if self.type_of(key_expr) != key_t:
                self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
            fallback = self._parse_or_else(val_t)
            return self.mark(MapGet(key_expr, target, fallback), tok)
        if self.is_word_text("keys") and self.peek().kind == "of":
            self.i += 2
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            self._check_map_target(target)
            return self.mark(MapKeys(target), tok)
        if self.is_word_text("values") and self.peek().kind == "of":
            self.i += 2
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            self._check_map_target(target)
            return self.mark(MapValues(target), tok)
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
                            teach_key="list",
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
                        at=argument,
                        teach_key="fit",
                    )
                extra_args: list[tuple[str, Expression]] = []
                for role in extra_roles:
                    expected_word = ROLE_PREP_WORDS["en"][role.preposition]
                    if self.token.kind not in ROLE_PREPS_EN or ROLE_PREPS_EN[self.token.kind] != role.preposition:
                        self.fail(
                            f"expected '{expected_word}' before the next argument of '{canon_work}'",
                            f"se esperaba '{expected_word}'",
                            teach_key="verb_roles",
                        )
                    self.i += 1
                    arg = self.expression(primary_only=True)
                    if self.type_of(arg) != role.type_name:
                        self.fail(
                            f"worked-out value '{canon_work}' received an argument of the wrong type",
                            f"el cálculo '{canon_work}' recibió un argumento de tipo incorrecto",
                            at=arg,
                            teach_key="fit",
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
            self.fail("expected 'of' or \"'s\" after 'the <name>'", "se esperaba 'de' después del nombre", teach_key="sentence_form")
        return self.mark(Name(loop_match), tok)

    def _try_parse_membership(self, left: Expression, start_tok: Token) -> Membership | None:
        if self.token.kind != "is":
            return None
        negated = False
        if self.peek().kind == "in":
            self.i += 2
        elif self.peek().kind == "not" and self.peek(2).kind == "in":
            self.i += 3
            negated = True
        else:
            return None
        container = self.expression()
        ctype = self.type_of(container)
        kv = map_key_value_types(ctype)
        if kv is not None:
            expected_item = kv[0]
        else:
            _, expected_item = self._check_collection_target(container)
        if self.type_of(left) != expected_item:
            self.fail(
                "a membership test requires a value matching the collection's element or key type",
                "el elemento debe coincidir con el tipo de la colección",
                teach_key="compare_kinds",
            )
        return self.mark(Membership(left, container, negated), start_tok)

    def _try_parse_adjective_condition(self, left: Expression, start_tok: Token) -> HasAdjective | None:
        left_type = self.type_of(left)
        if key_of(left_type) not in self.kinds:
            return None
        if self.token.kind != "is":
            return None
        offset = 1
        negated = False
        if self.peek(offset).kind == "not":
            negated = True
            offset += 1
        cand_tok = self.peek(offset)
        if cand_tok.kind != "word":
            return None
        raw_adj = read_name(cand_tok.value, "en", self.glossary)
        found = self._lookup_adjective(left_type, raw_adj)
        if found is None:
            return None
        self.i += offset + 1
        return self.mark(HasAdjective(left, found[0], negated), start_tok)

    def _parse_comparator(self, left: Expression) -> str:
        self.take("is", "expected a comparison starting with 'is'", "se esperaba una comparación", teach_key="comparison")
        if self.token.kind == "not":
            self.i += 1
            return "!="
        return self._comparator_words(left)

    is_kinds = ("is",)

    def _comparator_starts(self, offset: int) -> bool:
        return self.peek(offset).kind in ("greater", "more", "less", "at")

    def _comparator_words(self, left: Expression) -> str:
        if self.token.kind in ("greater", "more"):
            self.i += 1
            self.take("than", "expected 'than' after 'greater' or 'more'", "se esperaba 'que'", teach_key="comparison")
            return ">"
        if self.token.kind == "less":
            self.i += 1
            self.take("than", "expected 'than' after 'less'", "se esperaba 'que'", teach_key="comparison")
            return "<"
        if self.token.kind == "at":
            self.i += 1
            if self.token.kind == "least":
                self.i += 1
                return ">="
            if self.token.kind == "most":
                self.i += 1
                return "<="
            self.fail("expected 'least' or 'most' after 'at'", "se esperaba 'menos' o 'máximo'", teach_key="comparison")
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
            self.take("the", "expected 'By the end,'", "se esperaba 'Al final,'", teach_key="promise_form")
            self.take_word_text("end", "expected 'By the end,'", "se esperaba 'Al final,'", teach_key="promise_form")
            self.take(",", "expected ',' after 'By the end'", "se esperaba ',' después de 'Al final'", teach_key="promise_form")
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
            self.take("this", "expected 'This value works only when'", "se esperaba 'Este valor solo funciona cuando'", teach_key="promise_form")
            self.take_word_text("value", "expected 'value' after 'This'", "se esperaba 'valor'", teach_key="promise_form")
            self.take("works", "expected 'works only when'", "se esperaba 'solo funciona cuando'", teach_key="promise_form")
            self.take("only", "expected 'only when'", "se esperaba 'solo cuando'", teach_key="promise_form")
            self.take("when", "expected 'when'", "se esperaba 'cuando'", teach_key="promise_form")
            return self.mark(VerbPromise("value_requires", self.condition()), start_tok)
        if self.token.kind == "this":
            self.i += 1
            self.take("verb", "expected 'verb' after 'this'", "se esperaba 'verbo' después de 'este'", teach_key="promise_form")
            if self.token.kind == "never":
                self.i += 1
                self.take("fails", "expected 'fails' after 'never'", "se esperaba 'falla' después de 'nunca'", teach_key="promise_form")
                return self.mark(VerbPromise("never_fails"), start_tok)
            if self.token.kind == "produces":
                self.i += 1
                self.take("no", "expected 'no external effects'", "se esperaba 'no produce efectos externos'", teach_key="promise_form")
                self.take("external", "expected 'external effects'", "se esperaba 'efectos externos'", teach_key="promise_form")
                self.take("effects", "expected 'effects'", "se esperaba 'efectos'", teach_key="promise_form")
                return self.mark(VerbPromise("no_external"), start_tok)
            if self.is_word_text("changes"):
                self.i += 1
                self.take_word_text("nothing", "expected 'nothing' after 'changes'", "se esperaba 'nada'", teach_key="promise_form")
                return self.mark(VerbPromise("changes_nothing"), start_tok)
            if self.token.kind == "works":
                self.i += 1
                self.take("only", "expected 'only when'", "se esperaba 'solo funciona cuando'", teach_key="promise_form")
                self.take("when", "expected 'when'", "se esperaba 'cuando'", teach_key="promise_form")
                return self.mark(VerbPromise("requires", self.condition()), start_tok)
            self.fail(
                "unsupported verb promise; use 'never fails', 'produces no external effects', 'changes nothing', or 'works only when'",
                "promesa de verbo no admitida",
                teach_key="promise_form",
            )
        self.take("on", "expected 'On success,'", "se esperaba 'Al tener éxito,'", teach_key="promise_form")
        self.take("success", "expected 'On success,'", "se esperaba 'Al tener éxito,'", teach_key="promise_form")
        self.take(",", "expected ',' after 'On success'", "se esperaba ',' después de 'Al tener éxito'", teach_key="promise_form")
        return self.mark(VerbPromise("ensures", self.condition()), start_tok)

    def _invariant_ahead(self) -> bool:
        return (
            self.token.kind == "each"
            and self.is_word_text("time", offset=1)
            and self.is_word_text("round", offset=2)
        )

    def _parse_invariant(self) -> Condition:
        self.i += 3
        self.take(",", "expected ',' after 'Each time round'", "se esperaba ',' después de 'En cada ronda'", teach_key="promise_form")
        return self.condition()

    def _finish_kind_rule(self, start_tok: Token, kind: str, prop: str) -> KindRule:
        kind_key = key_of(kind)
        if kind_key not in self.kinds:
            self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
        canon_kind, fields = self.kinds[kind_key]
        prop_key = key_of(prop)
        if prop_key not in fields:
            self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
        canon_prop, expected = fields[prop_key]
        self.take("is", "expected 'is never' or 'is always'", "se esperaba 'nunca es' o 'siempre es'", teach_key="rule_form")
        always = False
        if self.token.kind == "always":
            self.i += 1
            always = True
            self.take("at", "expected 'at least' or 'at most' after 'always'", "se esperaba 'al menos' o 'como máximo'", teach_key="rule_form")
            if self.token.kind == "least":
                self.i += 1
                relation = "at_least"
            elif self.token.kind == "most":
                self.i += 1
                relation = "at_most"
            else:
                self.fail("expected 'least' or 'most' after 'at'", "se esperaba 'menos' o 'máximo'", teach_key="rule_form")
        else:
            self.take("never", "expected 'never'", "se esperaba 'nunca'", teach_key="rule_form")
            if self.token.kind == "less":
                self.i += 1
                self.take("than", "expected 'than' after 'less'", "se esperaba 'que'", teach_key="rule_form")
                relation = "at_least"
            elif self.token.kind in ("greater", "more"):
                self.i += 1
                self.take("than", "expected 'than' after 'more'", "se esperaba 'que'", teach_key="rule_form")
                relation = "at_most"
            else:
                self.fail("expected 'less than' or 'more than' after 'never'", "se esperaba 'menor que' o 'mayor que'", teach_key="rule_form")
        bound = self.expression()
        if not is_constant_expr(bound):
            self.fail("kind rule bound must be a constant value", "el límite de una regla debe ser constante", teach_key="rule_reads")
        if expected not in ("number", "money", "date") or self.type_of(bound) != expected:
            self.fail(f"kind rule bound must be {expected}", f"el límite de la regla debe ser {expected}", teach_key="fit", at=bound)
        return self.mark(KindRule(canon_kind, canon_prop, relation, bound, always), start_tok)

    def _finish_set_field(self, start_tok: Token, owner: str, prop: str) -> SetField:
        canon_owner, canon_prop, expected, mutable, _is_loop = self._resolve_field(owner, prop)
        if not mutable:
            self.fail(
                f"record '{canon_owner}' is immutable and its fields cannot be changed",
                f"el registro '{canon_owner}' es inmutable y sus campos no pueden cambiarse",
                teach_key="changeable",
            )
        self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor", teach_key="linking_word")
        value = self.expression(allow_list_literal=self._allows_collection_literal(expected))
        if self.type_of(value) != expected:
            self.fail(f"field '{canon_prop}' requires {expected}", f"el campo '{canon_prop}' requiere {expected}", teach_key="fit", at=value)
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
                        teach_key="verb_form",
                    )
                used_preps.add(prep)
                self.i += 1
            self.take("a", "expected 'a' or 'an' before the parameter", "se esperaba 'un' o 'una' antes del parámetro", teach_key="article")
            param = self.name()
            param_key = key_of(param)
            if param_key in self.names or param_key in used_names or param_key in self.instances or param_key in self.worked_out or param_key in self.kind_plurals:
                self.fail(f"parameter '{param}' is already defined", f"el parámetro '{param}' ya está definido", teach_key="taken")
            self.take("(", "expected a parameter type", "se esperaba un tipo de parámetro", teach_key="verb_form")
            param_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro", teach_key="brackets")
            used_names.add(param_key)
            roles.append(VerbRole(prep, param, param_type))
        return tuple(roles)

    def statement(self, in_block: bool = False) -> Statement:
        self.consumed_terminator = False
        start_tok = self.token
        header_indent = start_tok.indent

        if self.token.kind == "this" and self.peek().kind == "chapter":
            if in_block:
                self.fail("chapter sharing belongs at the top level", "la lista compartida va en el nivel superior", teach_key="top_level")
            self.i += 2
            self.take("shares", "expected 'shares' after 'This chapter'", "se esperaba 'comparte'", teach_key="shares_form")
            if self.is_word_text("nothing"):
                self.i += 1
                self.chapter_shares = ()
                return self.mark(ChapterShares(()), start_tok)
            self.take("only", "expected 'only' or 'nothing' after 'This chapter shares'", "se esperaba 'solo' o 'nada'", teach_key="shares_form")
            names: list[str] = [self.name()]
            while self.token.kind == ",":
                self.i += 1
                names.append(self.name())
            if self.token.kind == "and":
                self.i += 1
                names.append(self.name())
            self.chapter_shares = tuple(names)
            return self.mark(ChapterShares(self.chapter_shares), start_tok)

        if self.token.kind == "use":
            if in_block:
                self.fail("chapter imports belong at the top level", "las importaciones de capítulos van en el nivel superior", teach_key="top_level")
            self.i += 1
            self.take("the", "expected 'Use the <name> chapter.'", "se esperaba 'Use el capítulo <nombre>.'", teach_key="use_form")
            chap_name = self.name()
            self.take("chapter", "expected 'chapter' after the chapter name", "se esperaba 'capítulo'", teach_key="use_form")
            book = None
            if self.token.kind == "of":
                self.i += 1
                self.take("the", "expected 'the <book> book'", "se esperaba 'del libro <libro>'", teach_key="use_form")
                book = self.name()
                self.take_word_text("book", "expected 'book' after the book name", "se esperaba 'libro'", teach_key="use_form")
            self._import_chapter(chap_name, book, start_tok)
            return self.mark(UseChapter(chap_name, book), start_tok)

        if self.token.kind == "now":
            self.i += 1
            target = self.expression(primary_only=True)
            target_type = self.type_of(target)
            if key_of(target_type) not in self.kinds:
                self.fail("'Now' sets an adjective on a thing", "'Ahora' cambia un adjetivo de una cosa", teach_key="props_of")
            self.take("is", "expected 'is' after the thing", "se esperaba 'es'", teach_key="adjective_form")
            negated = False
            if self.token.kind == "not":
                self.i += 1
                negated = True
            raw_adj = self.name()
            found = self._lookup_adjective(target_type, raw_adj)
            if found is None:
                self.fail(f"adjective '{raw_adj}' is not defined for '{target_type}'", f"el adjetivo '{raw_adj}' no está definido", teach_key="unknown_adjective")
            canon_adj, is_stored = found
            if not is_stored:
                self.fail(
                    f"adjective '{canon_adj}' is worked out with 'when' and cannot be changed with 'Now'",
                    f"el adjetivo '{canon_adj}' es calculado y no puede cambiarse con 'Ahora'",
                    teach_key="adjective_form",
                )
            return self.mark(SetAdjective(target, canon_adj, negated), start_tok)

        if self.token.kind == "whenever":
            if in_block:
                self.fail("'Whenever' reactions belong at the top level", "las reacciones 'Cuando' pertenecen al nivel superior", teach_key="top_level")
            self._ensure_line_start(start_tok)
            self.i += 1
            if self.token.kind == "a":
                self.i += 1
                kind = self.name()
                kind_key = key_of(kind)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
                canon_kind, fields = self.kinds[kind_key]
                if self.token.kind == "'s":
                    self.i += 1
                    prop = self.name()
                    if key_of(prop) not in fields:
                        self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
                    canon_prop = fields[key_of(prop)][0]
                    self.take_word_text("changes", "expected 'changes' after the property", "se esperaba 'cambia'", teach_key="reaction_form")
                    colon = self.take(":", "expected ':' after 'changes'", "se esperaba ':'", teach_key="colon")
                    self.loop_kinds.append(canon_kind)
                    prev_v = self.in_verb
                    self.in_verb = True
                    try:
                        _, _, body = self._parse_block(header_indent, colon.line)
                    finally:
                        self.in_verb = prev_v
                        self.loop_kinds.pop()
                    self.consumed_terminator = True
                    return self.mark(WheneverStmt(canon_kind, None, "changes", canon_prop, body), start_tok)
                self.take("becomes", "expected 'becomes' or \"'s <property> changes\"", "se esperaba 'se vuelve' o 'deja de ser'", teach_key="reaction_form")
                trigger = "becomes"
                if self.token.kind == "not":
                    self.i += 1
                    trigger = "becomes_not"
                raw_adj = self.name()
                found = self._lookup_adjective(canon_kind, raw_adj)
                if found is None:
                    self.fail(f"adjective '{raw_adj}' is not defined for '{canon_kind}'", f"el adjetivo '{raw_adj}' no está definido", teach_key="unknown_adjective")
                colon = self.take(":", "expected ':' after the reaction trigger", "se esperaba ':'", teach_key="colon")
                self.loop_kinds.append(canon_kind)
                prev_v = self.in_verb
                self.in_verb = True
                try:
                    _, _, body = self._parse_block(header_indent, colon.line)
                finally:
                    self.in_verb = prev_v
                    self.loop_kinds.pop()
                self.consumed_terminator = True
                return self.mark(WheneverStmt(canon_kind, None, trigger, found[0], body), start_tok)
            inst_name = self.name()
            ikey = key_of(inst_name)
            if ikey not in self.instances:
                self.fail(f"thing '{inst_name}' is not declared yet", f"la cosa '{inst_name}' no está declarada aún", teach_key="unknown")
            canon_inst, canon_kind = self.instances[ikey]
            fields = self.kinds[key_of(canon_kind)][1]
            if self.token.kind == "'s":
                self.i += 1
                prop = self.name()
                if key_of(prop) not in fields:
                    self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
                canon_prop = fields[key_of(prop)][0]
                self.take_word_text("changes", "expected 'changes' after the property", "se esperaba 'cambia'", teach_key="reaction_form")
                colon = self.take(":", "expected ':' after 'changes'", "se esperaba ':'", teach_key="colon")
                self.loop_kinds.append(canon_kind)
                prev_v = self.in_verb
                self.in_verb = True
                try:
                    _, _, body = self._parse_block(header_indent, colon.line)
                finally:
                    self.in_verb = prev_v
                    self.loop_kinds.pop()
                self.consumed_terminator = True
                return self.mark(WheneverStmt(canon_kind, canon_inst, "changes", canon_prop, body), start_tok)
            self.take("becomes", "expected 'becomes' or \"'s <property> changes\"", "se esperaba 'se vuelve'", teach_key="reaction_form")
            trigger = "becomes"
            if self.token.kind == "not":
                self.i += 1
                trigger = "becomes_not"
            raw_adj = self.name()
            found = self._lookup_adjective(canon_kind, raw_adj)
            if found is None:
                self.fail(f"adjective '{raw_adj}' is not defined for '{canon_kind}'", f"el adjetivo '{raw_adj}' no está definido", teach_key="unknown_adjective")
            colon = self.take(":", "expected ':' after the reaction trigger", "se esperaba ':'", teach_key="colon")
            self.loop_kinds.append(canon_kind)
            prev_v = self.in_verb
            self.in_verb = True
            try:
                _, _, body = self._parse_block(header_indent, colon.line)
            finally:
                self.in_verb = prev_v
                self.loop_kinds.pop()
            self.consumed_terminator = True
            return self.mark(WheneverStmt(canon_kind, canon_inst, trigger, found[0], body), start_tok)

        if self.token.kind == "the":
            if self.peek().kind == "answer":
                if not self.in_workout:
                    self.fail(
                        "'The answer is' can be used only inside 'To work out'",
                        "'La respuesta es' solo puede usarse dentro de 'Para calcular'",
                        teach_key="answer_place",
                    )
                self.i += 2
                self.take("is", "expected 'is' after 'The answer'", "se esperaba 'es'", teach_key="workout_form")
                val = self.expression(allow_list_literal=self._allows_collection_literal(self.workout_return_type or ""))
                if self.type_of(val) != self.workout_return_type:
                    self.fail(
                        f"the answer must be {self.workout_return_type}",
                        f"la respuesta debe ser de tipo {self.workout_return_type}",
                        at=val,
                        teach_key="fit",
                    )
                return self.mark(ReturnAnswer(val), start_tok)
            if in_block:
                self.fail("kind rules belong at the top level", "las reglas de tipo pertenecen al nivel superior", teach_key="top_level")
            self.i += 1
            prop = self.name()
            self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo", teach_key="rule_form")
            self.take("a", "expected 'a' before kind name", "se esperaba 'un' o 'una' antes del tipo", teach_key="article")
            kind = self.name()
            return self._finish_kind_rule(start_tok, kind, prop)

        if self.token.kind == "a":
            if in_block:
                self.fail(
                    "kind, adjective, and record declarations belong at the top level",
                    "las declaraciones de tipos, adjetivos y registros pertenecen al nivel superior",
                    teach_key="top_level",
                )
            if self.peek(2).kind == "'s":
                self.i += 1
                kind = self.name()
                self.take("'s", "expected \"'s\" after kind name", "se esperaba posesión", teach_key="rule_form")
                prop = self.name()
                return self._finish_kind_rule(start_tok, kind, prop)
            self.i += 1
            name = self.name()
            if self.token.kind == "can":
                kind_key = key_of(name)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{name}' is not declared", f"el tipo '{name}' no está declarado", teach_key="unknown_kind")
                canon_kind = self.kinds[kind_key][0]
                self.i += 1
                self.take("be", "expected 'can be <adjective>'", "se esperaba 'puede ser <adjetivo>'", teach_key="adjective_form")
                adj = self.name()
                self._register_adjective(canon_kind, adj, stored=True)
                return self.mark(AdjectiveStoredDecl(canon_kind, adj), start_tok)
            if self.token.kind == "is" and self.peek().kind == "word" and key_of(name) in self.kinds:
                canon_kind = self.kinds[key_of(name)][0]
                self.i += 1
                adj = self.name()
                self.take("when", "expected 'when' after the adjective name", "se esperaba 'cuando'", teach_key="adjective_form")
                self.loop_kinds.append(canon_kind)
                try:
                    cond = self.condition()
                finally:
                    self.loop_kinds.pop()
                self._register_adjective(canon_kind, adj, stored=False)
                return self.mark(AdjectiveComputedDecl(canon_kind, adj, cond), start_tok)
            self._check_top_name_free(name)
            if self.token.kind == "is":
                self.i += 1
                self.take("a", "expected 'a kind of thing' or 'a record with'", "se esperaba 'un tipo de cosa' o 'un registro con'", teach_key="kind_form")
                if self.token.kind == "record":
                    self.i += 1
                    self.take("with", "expected 'with' after 'record'", "se esperaba 'con' después de 'registro'", teach_key="kind_form")
                    properties = self._parse_property_list()
                    self.records[key_of(name)] = (name, {key_of(item.name): (item.name, item.type_name) for item in properties})
                    self._register_type_plural(name)
                    self.all_fields.update(key_of(item.name) for item in properties)
                    return self.mark(RecordDecl(name, properties), start_tok)
                self.take("kind", "expected 'kind of thing'", "se esperaba 'tipo de cosa'", teach_key="kind_form")
                self.take("of", "expected 'of thing'", "se esperaba 'de cosa'", teach_key="kind_form")
                self.take("thing", "expected 'thing'", "se esperaba 'cosa'", teach_key="kind_form")
                properties = ()
            elif self.token.kind == "has":
                self.i += 1
                properties = self._parse_property_list()
            else:
                self.fail(
                    "expected 'is a kind of thing', 'is a record with', 'has a typed field', 'can be <adjective>', or 'is <adjective> when'",
                    "se esperaba declaración de tipo, adjetivo o registro",
                    teach_key="definition_form",
                )
            self.kinds[key_of(name)] = (name, {key_of(item.name): (item.name, item.type_name) for item in properties})
            self._register_type_plural(name)
            self.all_fields.update(key_of(item.name) for item in properties)
            return self.mark(KindDecl(name, properties), start_tok)

        if self.token.kind == "there":
            if in_block:
                self.fail("named instances belong at the top level", "las instancias con nombre pertenecen al nivel superior", teach_key="top_level")
            self.i += 1
            self.take("is", "expected 'There is'", "se esperaba 'Hay'", teach_key="thing_form")
            self.take("a", "expected an instance kind", "se esperaba el tipo de instancia", teach_key="thing_form")
            kind = self.name()
            kind_key = key_of(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
            canon_kind, kind_fields = self.kinds[kind_key]
            self.take("called", "expected 'called' and an instance name", "se esperaba 'llamado' y un nombre", teach_key="thing_form")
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
            self.take("each", "expected 'each' after 'For'", "se esperaba 'cada' después de 'Para'", teach_key="loop_form")
            first_word = self.name()
            among = self.is_word_text("among")
            if among or self.token.kind == "in":
                self.i += 1
                start = self.token
                target = self.mark(ListLiteral(self._parse_collection_items()), start) if among else self.expression()
                _, elem_type = self._check_collection_target(target)
                item_key = key_of(first_word)
                if item_key in self.names or item_key in self.kinds or item_key in self.records or item_key in self.instances:
                    self.fail(f"'{first_word}' is already in scope here", f"'{first_word}' ya está definido aquí", teach_key="taken")
                colon = self.take(":", "expected ':' after 'For each <item> in <collection>'", "se esperaba ':'", teach_key="colon")
                self.names[item_key] = first_word
                self.variable_types[item_key] = elem_type
                self.loop_depth += 1
                try:
                    _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
                finally:
                    self.loop_depth -= 1
                    self.names.pop(item_key, None)
                    self.variable_types.pop(item_key, None)
                self.consumed_terminator = True
                return self.mark(ForEachInList(first_word, target, body, invariants), start_tok)
            adj_filter: str | None = None
            kind_name = first_word
            if self.token.kind == "word":
                cand_kind = self.name()
                ckey = key_of(cand_kind)
                if ckey not in self.kinds:
                    self.fail(f"kind '{cand_kind}' is not declared", f"el tipo '{cand_kind}' no está declarado", teach_key="unknown_kind")
                found_adj = self._lookup_adjective(self.kinds[ckey][0], first_word)
                if found_adj is None:
                    self.fail(
                        f"adjective '{first_word}' is not defined for '{self.kinds[ckey][0]}'",
                        f"el adjetivo '{first_word}' no está definido",
                        teach_key="unknown_adjective",
                    )
                adj_filter = found_adj[0]
                kind_name = cand_kind
            kind_key = key_of(kind_name)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind_name}' is not declared", f"el tipo '{kind_name}' no está declarado", teach_key="unknown_kind")
            canon_kind = self.kinds[kind_key][0]
            if any(key_of(active) == kind_key for active in self.loop_kinds) or kind_key in self.names:
                self.fail(f"there is already a '{canon_kind}' in scope here", f"ya hay un '{canon_kind}' en este ámbito", teach_key="taken")
            colon = self.take(":", "expected ':' after 'For each <kind>'", "se esperaba ':'", teach_key="colon")
            self.loop_kinds.append(canon_kind)
            self.loop_depth += 1
            try:
                _, invariants, body = self._parse_block(header_indent, colon.line, allow_invariants=True)
            finally:
                self.loop_depth -= 1
                self.loop_kinds.pop()
            self.consumed_terminator = True
            return self.mark(ForEach(canon_kind, body, invariants, adj_filter), start_tok)

        if self.token.kind == "repeat":
            self._ensure_line_start(start_tok)
            self.i += 1
            count = self.expression()
            if self.type_of(count) != "number":
                self.fail("'Repeat' requires a number of times", "'Repita' requiere un número de veces", teach_key="count")
            if count == Integer(1) and self.is_word_text("time"):
                self.i += 1
            else:
                self.take_word_text("times", "expected 'times' after the repeat count", "se esperaba 'veces'", teach_key="loop_form")
            colon = self.take(":", "expected ':' after 'Repeat <n> times'", "se esperaba ':'", teach_key="colon")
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
            colon = self.take(":", "expected ':' after 'While' condition", "se esperaba ':'", teach_key="colon")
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
            colon = self.take(":", "expected ':' after 'Try'", "se esperaba ':' después de 'Intente'", teach_key="colon")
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
                    teach_key="try",
                )
            fails_tok = self.token
            self.i += 3
            fail_colon = self.take(":", "expected ':' after 'If that fails'", "se esperaba ':'", teach_key="colon")
            prev_try = self.in_try_handler
            self.in_try_handler = True
            try:
                _, _, fail_body = self._parse_block(header_indent, fail_colon.line)
            finally:
                self.in_try_handler = prev_try
            always_body: tuple[Statement, ...] = ()
            always_tok = self.token
            if self.is_word_text("either") and self.is_word_text("way", offset=1) and self.token.indent == header_indent:
                self.i += 2
                always_colon = self.take(":", "expected ':' after 'Either way'", "se esperaba ':'", teach_key="colon")
                _, _, always_body = self._parse_block(header_indent, always_colon.line)
            self.consumed_terminator = True
            made = self.mark(TryStmt(try_body, fail_body, always_body), start_tok)
            return self.mark_part(self.mark_part(made, "fails", fails_tok), "always", always_tok)

        if self.token.kind == "fail":
            self.i += 1
            self.take("because", "expected 'because' after 'Fail'", "se esperaba 'porque'", teach_key="fail_form")
            reason = self.expression()
            if self.type_of(reason) != "text":
                self.fail("'Fail because' requires text", "'Falle porque' requiere texto", teach_key="text_only")
            return self.mark(FailStmt(reason), start_tok)

        if self.token.kind == "stop":
            self.i += 1
            if self.is_word_text("repeating"):
                if self.loop_depth == 0:
                    self.fail("'Stop repeating' can be used only inside a loop", "'Deje de repetir' solo puede usarse dentro de un bucle", teach_key="place")
                self.i += 1
                return self.mark(ControlStmt("stop_repeating"), start_tok)
            if not self.in_verb:
                self.fail("'Stop.' can be used only inside a verb or reaction", "'Deténgase.' solo puede usarse dentro de un verbo o reacción", teach_key="place")
            return self.mark(ControlStmt("stop"), start_tok)

        if self.token.kind == "skip":
            self.i += 1
            self.take("this", "expected 'Skip this round.'", "se esperaba 'Salte esta ronda.'", teach_key="leaving_form")
            self.take_word_text("round", "expected 'Skip this round.'", "se esperaba 'Salte esta ronda.'", teach_key="leaving_form")
            if self.loop_depth == 0:
                self.fail("'Skip this round' can be used only inside a loop", "'Salte esta ronda' solo puede usarse dentro de un bucle", teach_key="place")
            return self.mark(ControlStmt("skip_round"), start_tok)

        if self.token.kind == "add":
            self.i += 1
            item = self.expression()
            self.take("to", "expected 'to' after the item to add", "se esperaba 'a'", teach_key="linking_word")
            target = self.expression()
            _, elem = self._check_collection_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail(f"cannot add {self.type_of(item)} to a collection of {elem}", "el elemento no coincide con el tipo de la colección", teach_key="fit", at=item)
            return self.mark(ListAdd(item, target), start_tok)

        if self.token.kind == "remove":
            self.i += 1
            if self.token.kind == "the" and self.is_word_text("entry", offset=1) and self.peek(2).kind == "for":
                self.i += 3
                key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self.take("from", "expected 'from' before the map", "se esperaba 'de'", teach_key="linking_word")
                target = self.expression()
                key_t, _val_t = self._check_map_target(target, require_mutable=True)
                if self.type_of(key_expr) != key_t:
                    self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
                return self.mark(MapRemoveEntry(key_expr, target), start_tok)
            item = self.expression()
            self.take("from", "expected 'from' after the item to remove", "se esperaba 'de'", teach_key="linking_word")
            target = self.expression()
            _, elem = self._check_collection_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail(f"cannot remove {self.type_of(item)} from a collection of {elem}", "el elemento no coincide con el tipo de la colección", teach_key="fit", at=item)
            return self.mark(ListRemove(item, target), start_tok)

        if self.token.kind == "if":
            self._ensure_line_start(start_tok)
            self.i += 1
            cond = self.condition()
            colon = self.take(":", "expected ':' after condition", "se esperaba ':' después de la condición", teach_key="colon")
            _, _, then_body = self._parse_block(header_indent, colon.line)
            else_body: tuple[Statement, ...] = ()
            else_tok = self.token
            if self.token.kind == "otherwise" and self.token.indent == header_indent:
                self.i += 1
                else_colon = self.take(":", "expected ':' after 'Otherwise'", "se esperaba ':' después de 'Si no'", teach_key="colon")
                _, _, else_body = self._parse_block(header_indent, else_colon.line)
            self.consumed_terminator = True
            return self.mark_part(self.mark(IfStmt(cond, then_body, else_body), start_tok), "otherwise", else_tok)

        if self.token.kind == "to":
            return self._parse_to_declaration(start_tok, in_block, header_indent)

        if self.token.kind == "let":
            self.i += 1
            name = self.name()
            self.one_word_name(name)
            key = key_of(name)
            if key in self.names:
                self.fail(f"variable '{name}' is already defined", f"la variable '{name}' ya está definida", teach_key="taken")
            if key in self.kinds or key in self.records or key in self.kind_plurals or key in self.instances or key in self.worked_out:
                self.fail(
                    f"'{name}' already names a kind, record, instance, or calculation",
                    f"'{name}' ya nombra un tipo, registro, instancia o cálculo",
                    teach_key="taken",
                )
            self.take("(", "expected a value type after the variable name", "se esperaba un tipo después del nombre", teach_key="let_form")
            value_type = self.declared_type()
            self.take(")", "expected ')' after the type", "se esperaba ')' después del tipo", teach_key="brackets")
            self.take("be", "expected 'be'", "se esperaba 'igual a'", teach_key="let_form")
            value = self.expression(allow_list_literal=self._allows_collection_literal(value_type))
            if self.type_of(value) != value_type:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado", teach_key="fit", at=value)
            self.names[key] = name
            self.variable_types[key] = value_type
            if not in_block:
                self.top_names.add(key)
            return self.mark(Let(name, value, value_type), start_tok)

        if self.token.kind == "set":
            self.i += 1
            if self.token.kind == "the" and self.is_word_text("entry", offset=1) and self.peek(2).kind == "for":
                self.i += 3
                key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self.take("in", "expected 'in' before the map", "se esperaba 'en'", teach_key="sentence_form")
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                key_t, val_t = self._check_map_target(target, require_mutable=True)
                if self.type_of(key_expr) != key_t:
                    self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
                self.take("to", "expected 'to' before the entry value", "se esperaba 'a'", teach_key="linking_word")
                val = self.expression(allow_list_literal=self._allows_collection_literal(val_t))
                if self.type_of(val) != val_t:
                    self.fail(f"map entry requires {val_t}", f"el valor de la entrada requiere {val_t}", teach_key="fit", at=val)
                return self.mark(MapSetEntry(key_expr, target, val), start_tok)
            if self.is_word_text("item") and key_of("item") not in self.names:
                saved = self.i
                self.i += 1
                idx_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                if self.token.kind == "of":
                    if self.type_of(idx_expr) != "number":
                        self.fail("list index must be a number", "el índice de la lista debe ser un número", teach_key="fit", at=idx_expr)
                    self.i += 1
                    target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                    elem = self._check_list_target(target, require_mutable=True)
                    self.take("to", "expected 'to' before the new value", "se esperaba 'a'", teach_key="linking_word")
                    val = self.expression()
                    if self.type_of(val) != elem:
                        self.fail(f"list item requires {elem}", f"el elemento requiere {elem}", teach_key="fit", at=val)
                    return self.mark(ListSetItem(idx_expr, target, val), start_tok)
                self.i = saved
            if self.token.kind == "the":
                self.i += 1
                first = self.name()
                if self.token.kind == "'s":
                    self.i += 1
                    return self._finish_set_field(start_tok, first, self.name())
                self.take("of", "expected 'of' or \"'s\" in field assignment", "se esperaba 'de'", teach_key="sentence_form")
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
                self.fail(f"variable '{var_name}' is used before it is defined", f"la variable '{var_name}' se usa antes de definirse", teach_key="unknown_variable")
            self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor", teach_key="linking_word")
            expected = self.variable_types[key]
            value = self.expression(allow_list_literal=self._allows_collection_literal(expected))
            if self.type_of(value) != expected:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado", teach_key="fit", at=value)
            return self.mark(SetVar(self.names[key], value), start_tok)

        if self.token.kind == "say":
            self.i += 1
            if self.token.kind in (".", "end") or self.token.line != start_tok.line:
                self.fail(
                    "'Say' needs a value to display: quoted text (with optional '{...}' fill-ins), a number, money, a variable, or a calculation in parentheses",
                    "falta el valor que 'Diga' debe mostrar",
                    teach_key="value_needed",
                )
            val = self.expression()
            vtype = self.type_of(val)
            if list_element_type(vtype) is not None or set_element_type(vtype) is not None or map_key_value_types(vtype) is not None:
                self.fail(
                    "a list, set, or map cannot be said directly; use 'joined with' for lists or say individual items",
                    "una lista, conjunto o mapa no puede decirse directamente",
                    teach_key="list",
                )
            return self.mark(Say(val), start_tok)

        if self.token.kind == "in":
            if self.loop_kinds:
                self.fail(
                    "'In every case' cannot appear inside a 'For each' loop",
                    "'En todos los casos' no puede aparecer dentro de un bucle 'Para cada'",
                    teach_key="place",
                )
            self.i += 1
            self.take("every", "expected 'every case'", "se esperaba 'todos los casos'", teach_key="promise_form")
            self.take("case", "expected 'every case'", "se esperaba 'todos los casos'", teach_key="promise_form")
            self.take(",", "expected ',' after 'every case'", "se esperaba ',' después de 'todos los casos'", teach_key="promise_form")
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
                            teach_key="verb_roles",
                        )
                    prep = role.preposition
                    self.i += 1
                arg = self.expression()
                if self.type_of(arg) != role.type_name:
                    self.fail(
                        f"verb '{canon_verb}' received an argument of the wrong type",
                        f"el verbo '{canon_verb}' recibió un argumento de tipo incorrecto",
                        at=arg,
                        teach_key="fit",
                    )
                args.append((prep, arg))
            return self.mark(VerbCall(canon_verb, tuple(args)), start_tok)

        if self.is_word_text("example"):
            return self._parse_named_example(start_tok, in_block)

        if self.is_word_text("expect"):
            self.i += 1
            if self.is_word_text("that") and self.peek().kind == "to" and self.peek(2).kind == "fail":
                self._require_example()
                self.i += 3
                reason = None
                if self.token.kind == "because":
                    self.i += 1
                    reason = self._expected_text()
                return self.mark(ExpectFailure(reason), start_tok)
            said = self.is_word_text("what") and self.peek().kind == "is" and self.is_word_text("said", offset=2)
            if said:
                self._require_example()
                self.i += 3
            else:
                left = self.expression()
            negated = self.token.kind == "not"
            if negated:
                self.i += 1
            self.take("to", "expected 'to be' after what is expected", "se esperaba 'sea'", teach_key="example")
            if said and self.is_word_text("contain"):
                self.i += 1
                return self.mark(ExpectSaid(self._expected_text(), True, negated), start_tok)
            self.take("be", "expected 'to be' after what is expected", "se esperaba 'sea'", teach_key="example")
            if said:
                return self.mark(ExpectSaid(self._expected_text(), False, negated), start_tok)
            return self._expected_value(left, negated, start_tok)

        self.fail(
            "expected Let, Say, or an assertion; a declared verb call must name a declared verb",
            "se esperaba Sea, Diga o una afirmación; una llamada debe nombrar un verbo declarado",
            teach_key="sentence_form",
        )

    def _parse_to_declaration(self, start_tok: Token, in_block: bool, header_indent: int) -> Statement:
        if in_block:
            self.fail("verb declarations belong at the top level", "las declaraciones de verbos pertenecen al nivel superior", teach_key="top_level")
        self._ensure_line_start(start_tok)
        self.i += 1
        if self.token.kind == "work":
            self.i += 1
            self.take("out", "expected 'work out'", "se esperaba 'calcular'", teach_key="workout_form")
            if self.token.kind == "the":
                self.i += 1
            name = self.name()
            self._check_top_name_free(name)
            if key_of(name) in self.all_fields:
                self.fail(
                    f"calculated value '{name}' cannot share a name with a field",
                    f"el cálculo '{name}' no puede compartir nombre con un campo",
                    teach_key="taken",
                )
            self.take("(", "expected a result type in parentheses", "se esperaba el tipo del resultado", teach_key="workout_form")
            return_type = self.declared_type()
            self.take(")", "expected ')' after the result type", "se esperaba ')' después del tipo del resultado", teach_key="brackets")
            self.take("of", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro", teach_key="workout_form")
            self.take("a", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro", teach_key="article")
            parameter = self.name()
            self.take("(", "expected a parameter type in parentheses", "se esperaba el tipo del parámetro", teach_key="workout_form")
            parameter_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro", teach_key="brackets")
            extra_roles = self._parse_verb_roles(require_leading_prep=True)
            colon = self.take(":", "expected ':' before the answer", "se esperaba ':' antes de la respuesta", teach_key="colon")
            pkey = key_of(parameter)
            if pkey in self.names or pkey in self.instances or any(key_of(r.name) == pkey for r in extra_roles):
                self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido", teach_key="taken")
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
                    self.take("the", "expected 'The answer is'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    self.take("answer", "expected 'The answer is'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    self.take("is", "expected 'The answer is'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    answer = self.expression(allow_list_literal=self._allows_collection_literal(return_type))
                    if self.type_of(answer) != return_type:
                        self.fail(f"the answer must be {return_type}", f"la respuesta debe ser {return_type}", teach_key="fit", at=answer)
                    self.take(".", "expected '.' after the answer", "se esperaba '.' después de la respuesta", teach_key="period")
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
            self.fail(f"verb '{name}' is already defined", f"el verbo '{name}' ya está definido", teach_key="taken")
        roles = self._parse_verb_roles()
        colon = self.take(":", "expected ':' before the verb body", "se esperaba ':' antes del cuerpo del verbo", teach_key="colon")
        if self.token.line == colon.line:
            if not self.fill_ins and len(roles) != 1:
                self.fail("expected an indented block on the next line", "se esperaba un bloque con sangría en la siguiente línea", teach_key="colon")
            say_tok = self.take("say", "a single-line verb body must start with 'Say'", "el cuerpo de un verbo en una línea debe empezar con 'Diga'", teach_key="verb_form")
            for role in roles:
                rkey = key_of(role.name)
                self.names[rkey] = role.name
                self.variable_types[rkey] = role.type_name
            try:
                body_expr = self.expression()
            finally:
                for role in roles:
                    rkey = key_of(role.name)
                    self.names.pop(rkey, None)
                    self.variable_types.pop(rkey, None)
            if not self.fill_ins:
                role = roles[0]
                if not isinstance(body_expr, Name) or key_of(body_expr.value) != key_of(role.name):
                    self.fail("a typed verb body must say its actual parameter", "el cuerpo de un verbo tipado debe decir su parámetro", teach_key="verb_form")
            say_stmt = self.mark(Say(body_expr), say_tok)
            self._expect_statement_terminator(say_stmt, allow_eof=False)
            self.verbs[key_of(name)] = (name, roles)
            self.consumed_terminator = True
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
    selem = set_element_type(type_name)
    if selem is not None:
        return f"set of {_en_plural_type(selem, glossary, native)}"
    kv = map_key_value_types(type_name)
    if kv is not None:
        return f"map from {_en_type(kv[0], glossary, native)} to {_en_type(kv[1], glossary, native)}"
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

    def span_of_part(self, node, part: str, fallback: SourceSpan | None = None) -> SourceSpan | None:
        return self.spans.get((id(node), part), fallback)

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
        if isinstance(expr, SetLiteral):
            self.emit("a set of ", sp)
            n = len(expr.items)
            for idx, item in enumerate(expr.items):
                if idx > 0:
                    self.emit(" and " if idx == n - 1 else ", ", sp)
                self.emit_expr(item, 0, loop_kinds, sp)
            return
        if isinstance(expr, EmptySet):
            self.emit(f"an empty set of {_en_plural_type(expr.element_type, self.glossary, self.native)}", sp)
            return
        if isinstance(expr, EmptyMap):
            self.emit(
                f"an empty map from {_en_type(expr.key_type, self.glossary, self.native)} "
                f"to {_en_type(expr.value_type, self.glossary, self.native)}",
                sp,
            )
            return
        if isinstance(expr, ListLength):
            self.emit("the number of items in ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, MapLength):
            self.emit("the number of entries in ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, MapKeys):
            self.emit("the keys of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, MapValues):
            self.emit("the values of ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            return
        if isinstance(expr, MapGet):
            self.emit("the entry for ", sp)
            self._emit_primary_arg(expr.key, loop_kinds, sp)
            self.emit(" in ", sp)
            self.emit_expr(expr.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" or else ", sp)
            self.emit_expr(expr.fallback, 0, loop_kinds, sp)
            return
        if isinstance(expr, CountKind):
            plural_k = pluralize(self.show(expr.kind))
            if expr.adjective:
                self.emit(f"the number of {self.show(expr.adjective)} {plural_k}", sp)
            else:
                self.emit(f"the number of {plural_k}", sp)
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
        needs_parens = isinstance(
            arg, (Arithmetic, Negate, FieldRead, WorkOut, ListFirst, ListLast, ListItem, ListJoin, MapGet)
        )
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
        if isinstance(cond, HasAdjective):
            self.emit_expr(cond.target, 0, loop_kinds, sp)
            self.emit(" is not " if cond.negated else " is ", sp)
            self.emit(self.show(cond.adjective), sp)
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
        if isinstance(stmt, ChapterShares):
            if not stmt.names:
                self.emit(f"{pad}This chapter shares nothing.\n", sp)
            else:
                shown = [self.show(n) for n in stmt.names]
                joined = shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"
                self.emit(f"{pad}This chapter shares only {joined}.\n", sp)
            return
        if isinstance(stmt, UseChapter):
            cname = self.show(stmt.name)
            if stmt.book:
                self.emit(f"{pad}Use the {cname} chapter of the {self.show(stmt.book)} book.\n", sp)
            else:
                self.emit(f"{pad}Use the {cname} chapter.\n", sp)
            return
        if isinstance(stmt, AdjectiveStoredDecl):
            kshown = self.show(stmt.kind)
            self.emit(f"{pad}{en_article(kshown, capitalized=True)} {kshown} can be {self.show(stmt.name)}.\n", sp)
            return
        if isinstance(stmt, AdjectiveComputedDecl):
            kshown = self.show(stmt.kind)
            inner_loops = loop_kinds | {key_of(stmt.kind)}
            self.emit(f"{pad}{en_article(kshown, capitalized=True)} {kshown} is {self.show(stmt.name)} when ", sp)
            self.emit_condition(stmt.condition, inner_loops, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, SetAdjective):
            self.emit(f"{pad}Now ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp)
            self.emit(" is not " if stmt.negated else " is ", sp)
            self.emit(f"{self.show(stmt.adjective)}.\n", sp)
            return
        if isinstance(stmt, WheneverStmt):
            inner_loops = loop_kinds | {key_of(stmt.subject_kind)}
            if stmt.target_name is None:
                kshown = self.show(stmt.subject_kind)
                subj = f"{en_article(kshown)} {kshown}"
            else:
                subj = self.show(stmt.target_name)
            if stmt.trigger == "changes":
                self.emit(f"{pad}Whenever {subj}'s {self.show(stmt.name)} changes:\n", sp)
            elif stmt.trigger == "becomes_not":
                self.emit(f"{pad}Whenever {subj} becomes not {self.show(stmt.name)}:\n", sp)
            else:
                self.emit(f"{pad}Whenever {subj} becomes {self.show(stmt.name)}:\n", sp)
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, inner_loops)
            return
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
        if isinstance(stmt, MapSetEntry):
            self.emit(f"{pad}Set the entry for ", sp)
            self._emit_primary_arg(stmt.key, loop_kinds, sp)
            self.emit(" in ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(" to ", sp)
            self.emit_expr(stmt.value, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, MapRemoveEntry):
            self.emit(f"{pad}Remove the entry for ", sp)
            self._emit_primary_arg(stmt.key, loop_kinds, sp)
            self.emit(" from ", sp)
            self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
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
        if isinstance(stmt, NamedExample):
            self.emit(f"{pad}Example ", sp)
            self.emit_expr(stmt.title, 0, loop_kinds, sp)
            self.emit(":\n", sp)
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, ExpectValue):
            self.emit(f"{pad}Expect ", sp)
            self.emit_expr(stmt.left, 0, loop_kinds, sp)
            self.emit(" not to be " if stmt.negated else " to be ", sp)
            self.emit_expr(stmt.right, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ExpectSaid):
            wanted = "to contain" if stmt.contains else "to be"
            self.emit(f"{pad}Expect what is said {'not ' if stmt.negated else ''}{wanted} ", sp)
            self.emit_expr(stmt.text, 0, loop_kinds, sp)
            self.emit(".\n", sp)
            return
        if isinstance(stmt, ExpectFailure):
            self.emit(f"{pad}Expect that to fail", sp)
            if stmt.reason is not None:
                self.emit(" because ", sp)
                self.emit_expr(stmt.reason, 0, loop_kinds, sp)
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
                self.emit(f"{pad}Otherwise:\n", self.span_of_part(stmt, "otherwise", sp))
                for inner in stmt.else_body:
                    self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, RepeatStmt):
            self.emit(f"{pad}Repeat ", sp)
            self.emit_expr(stmt.count, 0, loop_kinds, sp)
            self.emit(" time:\n" if stmt.count == Integer(1) else " times:\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of_part(inv, "line", sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of_part(inv, "line", sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, WhileStmt):
            self.emit(f"{pad}While ", sp)
            self.emit_condition(stmt.condition, loop_kinds, sp)
            self.emit(":\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of_part(inv, "line", sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of_part(inv, "line", sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, ForEach):
            inner_loops = loop_kinds | {key_of(stmt.kind)}
            if stmt.adjective:
                self.emit(f"{pad}For each {self.show(stmt.adjective)} {self.show(stmt.kind)}:\n", sp)
            else:
                self.emit(f"{pad}For each {self.show(stmt.kind)}:\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of_part(inv, "line", sp))
                self.emit_condition(inv, inner_loops, sp)
                self.emit(".\n", self.span_of_part(inv, "line", sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, inner_loops)
            return
        if isinstance(stmt, ForEachInList):
            if isinstance(stmt.target, ListLiteral):
                self.emit(f"{pad}For each {self.show(stmt.item_name)} among ", sp)
                for idx, item in enumerate(stmt.target.items):
                    if idx > 0:
                        self.emit(" and " if idx == len(stmt.target.items) - 1 else ", ", sp)
                    self.emit_expr(item, 0, loop_kinds, sp)
            else:
                self.emit(f"{pad}For each {self.show(stmt.item_name)} in ", sp)
                self.emit_expr(stmt.target, 0, loop_kinds, sp, with_article_for_var=self.native)
            self.emit(":\n", sp)
            for inv in stmt.invariants:
                self.emit(f"{' ' * (indent + 2)}Each time round, ", self.span_of_part(inv, "line", sp))
                self.emit_condition(inv, loop_kinds, sp)
                self.emit(".\n", self.span_of_part(inv, "line", sp))
            for inner in stmt.body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            return
        if isinstance(stmt, TryStmt):
            self.emit(f"{pad}Try:\n", sp)
            for inner in stmt.try_body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            self.emit(f"{pad}If that fails:\n", self.span_of_part(stmt, "fails", sp))
            for inner in stmt.fail_body:
                self.emit_statement(inner, indent + 2, loop_kinds)
            if stmt.always_body:
                self.emit(f"{pad}Either way:\n", self.span_of_part(stmt, "always", sp))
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
    tokens: tuple = (),
    glossary=None,
) -> tuple[str, LanguageSourceMap]:
    emitter = MappedEmitter(original_source, language, tokens, glossary)
    printer = _EnglishPrinter({}, native=True, fill_ins=True, spans=spans, emitter=emitter)
    for stmt in program.statements:
        printer.emit_statement(stmt)
    return emitter.build()
