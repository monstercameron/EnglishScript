"""Spanish controlled-grammar front end and canonical Spanish printer."""
from __future__ import annotations

import json

from .base import (
    ES_CALLED,
    ES_CALLED_TOKENS,
    ES_DEF,
    ES_DEF_TOKENS,
    ES_INDEF,
    ES_INDEF_TOKENS,
    ES_OF_DEF,
    ES_WHOSE,
    ES_WHOSE_TOKENS,
    LANGUAGE_HEADERS,
    ROLE_PREPS_ES,
    ROLE_PREP_WORDS,
    Token,
    cap_first,
    es_adj_form,
    es_pluralize,
    glossary_es_grammar,
    grammar_label_es,
    key_of,
    read_name,
    require_es_grammar,
    shown_name,
    validate_glossary,
)
from .en import validate_logical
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


_ES_OPERATOR_WORDS = {"+": "más", "-": "menos", "*": "por", "/": "entre"}
_ES_SCALAR_TYPES = {
    "number_type": "number",
    "money_type": "money",
    "text_type": "text",
    "date_type": "date",
}
_ES_PLURAL_SCALARS = {
    "números": "number",
    "dinero": "money",
    "texto": "text",
    "fechas": "date",
}


class SpanishParser(BaseParser):
    language = "es"

    def _register_es_grammar(self, canonical: str, gn: tuple[str, str]):
        declared = glossary_es_grammar(canonical, self.glossary)
        key = key_of(canonical)
        existing = self.noun_grammar.get(key)
        expected = declared if declared is not None else existing
        if expected is not None and expected != gn:
            shown = shown_name(canonical, "es", self.glossary)
            self.fail(
                f"Spanish gender/number mismatch for '{shown}'",
                f"el artículo o adjetivo de '{shown}' debe ser {grammar_label_es(expected)}, no {grammar_label_es(gn)}",
                teach_key="article",
            )
        self.noun_grammar[key] = gn

    def _check_es_grammar(self, canonical: str, gn: tuple[str, str]):
        key = key_of(canonical)
        expected = self.noun_grammar.get(key) or glossary_es_grammar(canonical, self.glossary)
        if expected is None:
            shown = shown_name(canonical, "es", self.glossary)
            self.fail(
                f"unknown Spanish gender for '{shown}'",
                f"se desconoce el género gramatical de '{shown}'",
                teach_key="article",
            )
        if expected != gn:
            shown = shown_name(canonical, "es", self.glossary)
            self.fail(
                f"Spanish gender/number mismatch for '{shown}'",
                f"concordancia incorrecta para '{shown}': se esperaba {grammar_label_es(expected)}, no {grammar_label_es(gn)}",
                teach_key="article",
            )

    def _es_grammar_of(self, canonical: str) -> tuple[str, str]:
        key = key_of(canonical)
        found = self.noun_grammar.get(key) or glossary_es_grammar(canonical, self.glossary)
        if found is None:
            shown = shown_name(canonical, "es", self.glossary)
            self.fail(
                f"unknown Spanish gender for '{shown}'",
                f"se desconoce el género gramatical de '{shown}'",
                teach_key="article",
            )
        return found

    def _take_es_indef(self) -> tuple[str, str]:
        if self.token.kind not in ES_INDEF_TOKENS:
            self.fail("expected an indefinite article", "se esperaba un artículo indefinido ('un', 'una', 'unos' o 'unas')", teach_key="article")
        gn = ES_INDEF_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_def(self) -> tuple[str, str]:
        if self.token.kind not in ES_DEF_TOKENS:
            self.fail("expected a definite article", "se esperaba un artículo definido ('el', 'la', 'los' o 'las')", teach_key="article")
        gn = ES_DEF_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_whose(self) -> tuple[str, str]:
        if self.token.kind not in ES_WHOSE_TOKENS:
            self.fail("expected 'whose'", "se esperaba 'cuyo', 'cuya', 'cuyos' o 'cuyas'", teach_key="thing_form")
        gn = ES_WHOSE_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_called(self) -> tuple[str, str]:
        if self.token.kind not in ES_CALLED_TOKENS:
            self.fail("expected 'called'", "se esperaba 'llamado', 'llamada', 'llamados' o 'llamadas'", teach_key="thing_form")
        gn = ES_CALLED_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_is(self, number: str):
        expected = "is_p" if number == "p" else "is_s"
        if self.token.kind != expected:
            self.fail(
                "expected 'is'",
                "se esperaba 'son' para un sujeto plural" if number == "p" else "se esperaba 'es' para un sujeto singular",
                teach_key="is_are",
            )
        self.i += 1

    def _prior_value_ahead(self) -> bool:
        return (
            self.token.kind == "as_word"
            and self.is_word_text("era", offset=1)
            and self.is_word_text("antes", offset=2)
        )

    def _consume_prior_value(self):
        self.i += 3

    def _join_ahead(self) -> bool:
        return self.is_word_text("unido") and self.peek().kind == "with"

    def _consume_join(self):
        self.i += 2

    def _es_plural_for_kind(self, canon_kind: str) -> str:
        entry = self.glossary.get(canon_kind, {})
        if "plural" in entry:
            return entry["plural"]
        return es_pluralize(shown_name(canon_kind, "es", self.glossary))

    def _match_es_plural_kind(self, word: str) -> str | None:
        low = word.casefold()
        for canon_kind, _fields in self.kinds.values():
            if key_of(self._es_plural_for_kind(canon_kind)) == low:
                return canon_kind
        return None

    def _parse_plural_element_type(self) -> str:
        word = self.token.value.casefold()
        if word in _ES_PLURAL_SCALARS:
            self.i += 1
            return _ES_PLURAL_SCALARS[word]
        if self.token.kind == "word":
            found = self._match_es_plural_kind(self.token.value)
            if found is not None:
                self.i += 1
                return found
        self.fail(
            "expected a list or set element type",
            "se esperaba un tipo de elemento como 'números', 'dinero', 'texto', 'fechas' o el plural de un tipo",
            teach_key="types",
        )

    def declared_type(self) -> str:
        if self.token.kind in _ES_SCALAR_TYPES:
            result = _ES_SCALAR_TYPES[self.token.kind]
            self.i += 1
            return result
        if self.token.kind == "yes_lit" and self.peek().kind == "or" and self.peek(2).kind == "not":
            self.i += 3
            return "yes or no"
        if self.is_word_text("lista") and self.peek().kind == "of":
            self.i += 2
            return list_type(self._parse_plural_element_type())
        if self.is_word_text("conjunto") and self.peek().kind == "of":
            self.i += 2
            return set_type(self._parse_plural_element_type())
        if self.is_word_text("mapa") and self.peek().kind == "of":
            self.i += 2
            key_t = self.declared_type()
            if not self._is_valid_map_key_type(key_t):
                self.fail(f"a map key cannot be {key_t}", "este tipo no puede usarse como clave de un mapa", teach_key="types")
            self.take("a_prep", "expected 'a' after map key type", "se esperaba 'a' después del tipo de clave del mapa", teach_key="types")
            val_t = self.declared_type()
            return map_type(key_t, val_t)
        if self.token.kind == "word":
            candidate = read_name(self.token.value, "es", self.glossary)
            key = key_of(candidate)
            if key in self.kinds:
                self.i += 1
                return self.kinds[key][0]
            if key in self.records:
                self.i += 1
                return self.records[key][0]
        self.fail(
            "expected type",
            "se esperaba el tipo 'número', 'dinero', 'texto', 'fecha', 'sí o no', 'lista de ...', 'conjunto de ...', 'mapa de ... a ...' o un tipo o registro declarado",
            teach_key="types",
        )

    def _parse_property_list(self) -> tuple[Property, ...]:
        fields = []
        while True:
            gn = self._take_es_indef()
            field = self.name()
            self._register_es_grammar(field, gn)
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
        while self.token.kind in ES_WHOSE_TOKENS:
            whose_gn = self._take_es_whose()
            field = self.name()
            field_key = key_of(field)
            if field_key not in fields_schema:
                self.fail(f"kind '{type_name}' has no field '{field}'", f"el tipo '{type_name}' no tiene el campo '{field}'", teach_key="unknown_property")
            canon_field, expected = fields_schema[field_key]
            self._check_es_grammar(canon_field, whose_gn)
            if field_key in values:
                self.fail(f"field '{canon_field}' is given twice", f"el campo '{canon_field}' está repetido", teach_key="thing_form")
            self._take_es_is(whose_gn[1])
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
            if self.peek().kind not in ES_WHOSE_TOKENS:
                break
            self.i += 1
        missing = set(fields_schema) - set(values)
        if missing:
            missing_name = fields_schema[sorted(missing)[0]][0]
            self.fail(f"instance is missing field '{missing_name}'", f"a la instancia le falta el campo '{missing_name}'", teach_key="thing_form")
        return tuple(ordered)

    def _parse_es_target_value(self, *, allow_list_literal: bool = False) -> Expression:
        if self.token.kind == "to_def_ms":
            self.i += 1
            return self.expression(leading_es_el=True, allow_list_literal=allow_list_literal)
        self.take("a_prep", "expected 'a' before the value", "se esperaba 'a' antes del valor", teach_key="linking_word")
        if self.token.kind == "def_ms":
            self.fail("Spanish 'a el' must contract to 'al'", "en español 'a el' debe contraerse a 'al'", teach_key="contraction")
        return self.expression(allow_list_literal=allow_list_literal)

    def _parse_es_of_primary(self) -> Expression:
        if self.token.kind == "of_def_ms":
            self.i += 1
            return self.expression(primary_only=True, leading_es_el=True)
        self.take("of", "expected 'de'", "se esperaba 'de'", teach_key="linking_word")
        if self.token.kind == "def_ms":
            self.fail("Spanish 'de el' must contract to 'del'", "en español 'de el' debe contraerse a 'del'", teach_key="contraction")
        return self.expression(primary_only=True)

    def _parse_es_owner_after_of(self) -> tuple[str, bool]:
        if self.token.kind == "of_def_ms":
            self.i += 1
            owner = self.name()
            self._check_es_grammar(owner, ("m", "s"))
            return owner, True
        self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo", teach_key="sentence_form")
        if self.token.kind == "def_ms":
            self.fail("Spanish 'de el' must contract to 'del'", "en español 'de el' debe contraerse a 'del'", teach_key="contraction")
        if self.token.kind in ES_DEF_TOKENS:
            gn = self._take_es_def()
            owner = self.name()
            self._check_es_grammar(owner, gn)
            return owner, True
        owner = self.name()
        return owner, False

    def _parse_o_si_no(self, elem_type: str) -> Expression:
        self.take("or", "expected 'o si no' with a fallback value", "se esperaba 'o si no' con un valor alternativo", teach_key="maybe_nothing")
        self.take("if", "expected 'o si no'", "se esperaba 'si no' después de 'o'", teach_key="maybe_nothing")
        self.take("not", "expected 'o si no'", "se esperaba 'no' después de 'o si'", teach_key="maybe_nothing")
        fallback = self.expression(primary_only=True, allow_unparenthesized_record=False)
        if self.type_of(fallback) != elem_type:
            self.fail(
                f"fallback value must be {elem_type}",
                f"el valor alternativo después de 'o si no' debe ser de tipo {elem_type}",
                at=fallback,
                teach_key="fit",
            )
        return fallback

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
            self.fail(
                "lists and sets hold simple values or things",
                "las listas y conjuntos contienen números, dinero, texto, fechas o cosas",
                teach_key="list",
            )
        items.append(first)
        while self.token.kind == ",":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item must have the same type", "cada elemento de la colección debe tener el mismo tipo", teach_key="list")
            items.append(item)
        if self.token.kind == "and":
            self.i += 1
            item = self.expression(allow_unparenthesized_record=False, allow_list_literal=False)
            if self.type_of(item) != elem_type:
                self.fail("every item must have the same type", "cada elemento de la colección debe tener el mismo tipo", teach_key="list")
            items.append(item)
        return tuple(items)

    def _parse_es_field_or_workout_or_loop(
        self, start_tok: Token, art_gn: tuple[str, str], allow_date: bool = True
    ) -> Expression:
        if allow_date and self.token.kind == "date_type":
            if art_gn != ("f", "s"):
                self.fail("date literals use feminine singular 'la fecha'", "las fechas deben escribirse con 'la fecha'", teach_key="article")
            self.i += 1
            tok = self.take("text", "expected an ISO date in quotes", "se esperaba una fecha ISO entre comillas", teach_key="quotes")
            return self.mark(self._make_date(tok.value, tok), start_tok)
        if art_gn == ("f", "s") and self.token.kind == "answer":
            if not self.in_workout_by_end:
                self.fail(
                    "'the answer' can be used only inside 'By the end,'",
                    "'la respuesta' solo puede usarse dentro de una promesa 'Al final,' de un cálculo",
                    teach_key="answer_place",
                )
            self.i += 1
            return self.mark(AnswerRef(), start_tok)
        if art_gn == ("m", "s") and self.is_word_text("problema") and self.in_try_handler and key_of("problema") not in self.names:
            self.i += 1
            return self.mark(ProblemText(), start_tok)
        if art_gn == ("f", "s") and self.is_word_text("cantidad") and self.peek().kind == "of":
            if self.is_word_text("elementos", offset=2) and self.peek(3).kind == "in":
                self.i += 4
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self._check_collection_target(target)
                return self.mark(ListLength(target), start_tok)
            if self.is_word_text("entradas", offset=2) and self.peek(3).kind == "in":
                self.i += 4
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self._check_map_target(target)
                return self.mark(MapLength(target), start_tok)
            saved = self.i
            self.i += 2
            if self.token.kind == "word":
                plural_kind = self._match_es_plural_kind(self.token.value)
                if plural_kind is not None:
                    self.i += 1
                    adj_filter = None
                    if self.token.kind == "word":
                        raw_adj = read_name(self.token.value, "es", self.glossary)
                        found_adj = self._lookup_adjective(plural_kind, raw_adj)
                        if found_adj is not None:
                            self.i += 1
                            adj_filter = found_adj[0]
                    return self.mark(CountKind(plural_kind, adj_filter), start_tok)
            self.i = saved
        if art_gn == ("f", "s") and self.is_word_text("entrada") and self.peek().kind == "to":
            self.i += 2
            key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
            self.take("in", "expected 'en'", "se esperaba 'en' antes del mapa", teach_key="sentence_form")
            target = self.expression(primary_only=True, allow_unparenthesized_record=False)
            key_t, val_t = self._check_map_target(target)
            if self.type_of(key_expr) != key_t:
                self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
            fallback = self._parse_o_si_no(val_t)
            return self.mark(MapGet(key_expr, target, fallback), start_tok)
        if art_gn == ("f", "p") and self.is_word_text("claves") and self.peek().kind in ("of", "of_def_ms"):
            self.i += 1
            target = self._parse_es_of_primary()
            self._check_map_target(target)
            return self.mark(MapKeys(target), start_tok)
        if art_gn == ("m", "p") and self.is_word_text("valores") and self.peek().kind in ("of", "of_def_ms"):
            self.i += 1
            target = self._parse_es_of_primary()
            self._check_map_target(target)
            return self.mark(MapValues(target), start_tok)
        if art_gn == ("m", "s") and self.is_word_text("elemento") and key_of("elemento") not in self.names:
            saved = self.i
            self.i += 1
            index_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
            if self.token.kind in ("of", "of_def_ms"):
                if self.type_of(index_expr) != "number":
                    self.fail("list index must be a number", "el índice de la lista debe ser un número", teach_key="fit", at=index_expr)
                target = self._parse_es_of_primary()
                elem = self._check_list_target(target)
                fallback = self._parse_o_si_no(elem)
                return self.mark(ListItem(index_expr, target, fallback), start_tok)
            self.i = saved
        if art_gn == ("m", "s") and self.is_word_text("primero") and self.peek().kind in ("of", "of_def_ms"):
            saved = self.i
            self.i += 1
            target = self._parse_es_of_primary()
            elem = list_element_type(self.type_of(target))
            if elem is not None:
                fallback = self._parse_o_si_no(elem)
                return self.mark(ListFirst(target, fallback), start_tok)
            self.i = saved
        if art_gn == ("m", "s") and self.is_word_text("último") and self.peek().kind in ("of", "of_def_ms"):
            saved = self.i
            self.i += 1
            target = self._parse_es_of_primary()
            elem = list_element_type(self.type_of(target))
            if elem is not None:
                fallback = self._parse_o_si_no(elem)
                return self.mark(ListLast(target, fallback), start_tok)
            self.i = saved
        if art_gn == ("m", "s") and self.is_word_text("total") and self.peek().kind in ("of", "of_def_ms"):
            saved = self.i
            self.i += 1
            try:
                target = self._parse_es_of_primary()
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
                    return self.mark(ListTotal(target), start_tok)
                self.i = saved

        target_name = self.name()
        target_key = key_of(target_name)
        if self.token.kind not in ("of", "of_def_ms"):
            for loop_kind in reversed(self.loop_kinds):
                if key_of(loop_kind) == target_key:
                    self._check_es_grammar(loop_kind, art_gn)
                    return self.mark(Name(loop_kind), start_tok)
            self.fail("expected 'of' after the value name", "se esperaba 'de' después del nombre", teach_key="sentence_form")
        if target_key in self.worked_out:
            canon_work, _ret_type, param_type, extra_roles = self.worked_out[target_key]
            self._check_es_grammar(canon_work, art_gn)
            argument = self._parse_es_of_primary()
            if self.type_of(argument) != param_type:
                self.fail(
                    f"worked-out value requires a {param_type}",
                    "el cálculo requiere un argumento del tipo declarado",
                    at=argument,
                    teach_key="fit",
                )
            extra_args: list[tuple[str, Expression]] = []
            for role in extra_roles:
                expected_word = ROLE_PREP_WORDS["es"][role.preposition]
                if self.token.kind not in ROLE_PREPS_ES or ROLE_PREPS_ES[self.token.kind] != role.preposition:
                    self.fail(
                        f"expected '{expected_word}'",
                        f"se esperaba '{expected_word}' antes del siguiente argumento de '{shown_name(canon_work, 'es', self.glossary)}'",
                        teach_key="verb_roles",
                    )
                self.i += 1
                arg = self.expression(primary_only=True)
                if self.type_of(arg) != role.type_name:
                    self.fail(
                        f"worked-out value '{canon_work}' received wrong type",
                        f"el cálculo '{shown_name(canon_work, 'es', self.glossary)}' recibió un argumento de tipo incorrecto",
                        at=arg,
                        teach_key="fit",
                    )
                extra_args.append((role.preposition, arg))
            return self.mark(WorkOut(canon_work, argument, tuple(extra_args)), start_tok)
        owner, had_article = self._parse_es_owner_after_of()
        canon_owner, canon_prop, _ftype, _mut, is_loop = self._resolve_field(owner, target_name)
        self._check_es_grammar(canon_prop, art_gn)
        if is_loop and not had_article:
            gn = self._es_grammar_of(canon_owner)
            expected_phrase = ES_OF_DEF[gn].strip()
            self.fail(
                f"expected '{expected_phrase} {canon_owner}'",
                f"use '{expected_phrase} {shown_name(canon_owner, 'es', self.glossary)}' para el elemento del bucle",
                teach_key="article",
            )
        if not is_loop and had_article:
            self.fail(
                "do not use a definite article before a named instance or variable",
                "no use artículo definido antes de un nombre propio o variable",
                teach_key="article",
            )
        return self.mark(FieldRead(canon_owner, canon_prop), start_tok)

    def _parse_primary(
        self, *, allow_unparenthesized_record: bool, allow_list_literal: bool, leading_es_el: bool
    ) -> Expression:
        tok = self.token
        if leading_es_el:
            return self._parse_es_field_or_workout_or_loop(tok, ("m", "s"), allow_date=False)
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
        if tok.kind == "not":
            self.i += 1
            return self.mark(BoolLiteral(False), tok, tok)
        if tok.kind == "text":
            self.i += 1
            return self._parse_text_literal(tok)
        if self.is_word_text("su", "sus") and self.loop_kinds and key_of(tok.value) not in self.names:
            wanted_num = "p" if tok.value.casefold() == "sus" else "s"
            self.i += 1
            prop = self.name()
            canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(self.loop_kinds[-1], prop)
            prop_gn = self._es_grammar_of(canon_prop)
            if prop_gn[1] != wanted_num:
                self.fail(
                    "possessive number mismatch",
                    f"use '{'sus' if prop_gn[1] == 'p' else 'su'}' para concordar en número con '{shown_name(canon_prop, 'es', self.glossary)}'",
                    teach_key="article",
                )
            return self.mark(FieldRead(canon_owner, canon_prop), tok)
        if tok.kind in ES_INDEF_TOKENS:
            if tok.kind == "indef_fs" and self.is_word_text("lista", offset=1):
                if self.peek(2).kind == "of":
                    if not allow_list_literal:
                        self.fail(
                            "a list written out may appear only as a full value",
                            "una lista escrita solo puede aparecer como valor completo de Sea, Fije, cuyo o La respuesta es",
                            teach_key="list",
                        )
                    self.i += 3
                    return self.mark(ListLiteral(self._parse_collection_items()), tok)
                if self.is_word_text("vacía", offset=2) and self.peek(3).kind == "of":
                    self.i += 4
                    elem = self._parse_plural_element_type()
                    return self.mark(EmptyList(elem), tok)
            if tok.kind == "indef_ms" and self.is_word_text("conjunto", offset=1):
                if self.peek(2).kind == "of":
                    if not allow_list_literal:
                        self.fail(
                            "a set written out may appear only as a full value",
                            "un conjunto escrito solo puede aparecer como valor completo de Sea, Fije, cuyo o La respuesta es",
                            teach_key="list",
                        )
                    self.i += 3
                    return self.mark(SetLiteral(self._parse_collection_items()), tok)
                if self.is_word_text("vacío", offset=2) and self.peek(3).kind == "of":
                    self.i += 4
                    elem = self._parse_plural_element_type()
                    return self.mark(EmptySet(elem), tok)
            if (
                tok.kind == "indef_ms"
                and self.is_word_text("mapa", offset=1)
                and self.is_word_text("vacío", offset=2)
                and self.peek(3).kind == "of"
            ):
                self.i += 4
                key_t = self.declared_type()
                if not self._is_valid_map_key_type(key_t):
                    self.fail(f"a map key cannot be {key_t}", "este tipo no puede usarse como clave de un mapa", teach_key="types")
                self.take("a_prep", "expected 'a' after map key type", "se esperaba 'a' después del tipo de clave del mapa", teach_key="types")
                val_t = self.declared_type()
                return self.mark(EmptyMap(key_t, val_t), tok)
            if not allow_unparenthesized_record:
                self.fail(
                    "wrap nested record values in parentheses",
                    "envuelva los valores de registro anidados entre paréntesis",
                    teach_key="brackets",
                )
            art_gn = self._take_es_indef()
            rec_name = self.name()
            rec_key = key_of(rec_name)
            if rec_key not in self.records:
                self.fail(f"record '{rec_name}' is not declared", f"el registro '{rec_name}' no está declarado", teach_key="unknown_kind")
            canon_rec, rec_fields = self.records[rec_key]
            self._check_es_grammar(canon_rec, art_gn)
            fields = self._parse_whose_fields(canon_rec, rec_fields)
            return self.mark(RecordValue(canon_rec, fields), tok)
        if tok.kind == "word":
            value = self.name()
            key = key_of(value)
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
        if tok.kind in ES_DEF_TOKENS:
            art_gn = self._take_es_def()
            return self._parse_es_field_or_workout_or_loop(tok, art_gn, allow_date=True)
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

    def _expr_es_number(self, expr: Expression) -> str:
        if isinstance(expr, FieldRead):
            return self._es_grammar_of(expr.property)[1]
        if isinstance(expr, WorkOut):
            return self._es_grammar_of(expr.name)[1]
        if isinstance(expr, PriorValue):
            return self._expr_es_number(expr.target)
        if isinstance(expr, Name) and any(key_of(k) == key_of(expr.value) for k in self.loop_kinds):
            return self._es_grammar_of(expr.value)[1]
        return "s"

    def _try_parse_membership(self, left: Expression, start_tok: Token) -> Membership | None:
        es_num = self._expr_es_number(left)
        expected_loc = "in_loc_p" if es_num == "p" else "in_loc_s"
        negated = False
        if self.token.kind == expected_loc and self.peek().kind == "in":
            self.i += 2
        elif self.token.kind == "not" and self.peek().kind == expected_loc and self.peek(2).kind == "in":
            self.i += 3
            negated = True
        elif self.token.kind in ("in_loc_s", "in_loc_p") or (
            self.token.kind == "not" and self.peek().kind in ("in_loc_s", "in_loc_p")
        ):
            self.fail(
                "Spanish verb 'está/están' does not agree in number",
                "use 'están en' para sujetos plurales y 'está en' para sujetos singulares",
                teach_key="is_are",
            )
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
                "membership item type mismatch",
                "el elemento debe coincidir con el tipo de la colección o clave del mapa",
                teach_key="compare_kinds",
            )
        return self.mark(Membership(left, container, negated), start_tok)

    def _try_parse_adjective_condition(self, left: Expression, start_tok: Token) -> HasAdjective | None:
        left_type = self.type_of(left)
        if key_of(left_type) not in self.kinds:
            return None
        es_num = self._expr_es_number(left)
        expected_is = "is_p" if es_num == "p" else "is_s"
        offset = 0
        negated = False
        if self.token.kind == "not":
            negated = True
            offset = 1
        if self.peek(offset).kind != expected_is:
            return None
        cand_tok = self.peek(offset + 1)
        if cand_tok.kind != "word":
            return None
        raw_adj = read_name(cand_tok.value, "es", self.glossary)
        found = self._lookup_adjective(left_type, raw_adj)
        if found is None:
            return None
        self.i += offset + 2
        return self.mark(HasAdjective(left, found[0], negated), start_tok)

    def _parse_comparator(self, left: Expression) -> str:
        es_number = self._expr_es_number(left)
        if self.token.kind == "not":
            self.i += 1
            self._take_es_is(es_number)
            return "!="
        self._take_es_is(es_number)
        return self._comparator_words(left)

    is_kinds = ("is_s", "is_p")

    def _comparator_starts(self, offset: int) -> bool:
        first, second = self.peek(offset).kind, self.peek(offset + 1).kind
        return (first in ("greater_s", "greater_p", "less_s", "less_p")
                or (first, second) in (("to_def_ms", "minus_word"), ("as_word", "most")))

    def _comparator_words(self, left: Expression) -> str:
        es_number = self._expr_es_number(left)
        greater_tok = "greater_p" if es_number == "p" else "greater_s"
        less_tok = "less_p" if es_number == "p" else "less_s"
        if self.token.kind == greater_tok:
            self.i += 1
            self.take("than", "expected 'than'", "se esperaba 'que' después de 'mayor'", teach_key="comparison")
            return ">"
        if self.token.kind == less_tok:
            self.i += 1
            self.take("than", "expected 'than'", "se esperaba 'que' después de 'menor'", teach_key="comparison")
            return "<"
        if self.token.kind in ("greater_s", "greater_p", "less_s", "less_p"):
            self.fail(
                "Spanish comparator does not agree in number",
                "el adjetivo comparativo no concuerda en número con el sujeto",
                teach_key="number_agreement",
            )
        if self.token.kind == "to_def_ms" and self.peek().kind == "minus_word":
            self.i += 2
            return ">="
        if self.token.kind == "as_word" and self.peek().kind == "most":
            self.i += 2
            return "<="
        return "=="

    def _promise_ahead(self, *, for_workout: bool = False) -> bool:
        if for_workout:
            if self.token.kind == "this" and self.is_word_text("valor", offset=1):
                return True
            if self.token.kind == "to_def_ms" and self.is_word_text("final", offset=1):
                return True
            return False
        if self.token.kind == "this" and self.peek().kind == "verb":
            return True
        if self.token.kind == "to_def_ms" and (self.peek().kind == "have" or self.is_word_text("final", offset=1)):
            return True
        return False

    def _parse_promise(self, *, for_workout: bool = False) -> VerbPromise:
        start_tok = self.token
        if self.token.kind == "to_def_ms" and self.is_word_text("final", offset=1):
            self.i += 2
            self.take(",", "expected ',' after 'Al final'", "se esperaba ',' después de 'Al final'", teach_key="promise_form")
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
            self.take("this", "expected 'Este valor solo funciona cuando'", "se esperaba 'Este valor solo funciona cuando'", teach_key="promise_form")
            self.take_word_text("valor", "expected 'valor'", "se esperaba 'valor' después de 'Este'", teach_key="promise_form")
            self.take("only", "expected 'solo'", "se esperaba 'solo funciona cuando'", teach_key="promise_form")
            self.take("works", "expected 'funciona'", "se esperaba 'funciona' después de 'solo'", teach_key="promise_form")
            self.take("when", "expected 'cuando'", "se esperaba 'cuando'", teach_key="promise_form")
            return self.mark(VerbPromise("value_requires", self.condition()), start_tok)
        if self.token.kind == "this":
            self.i += 1
            self.take("verb", "expected 'verb' after 'this'", "se esperaba 'verbo' después de 'este'", teach_key="promise_form")
            if self.token.kind == "never":
                self.i += 1
                self.take("fails", "expected 'fails' after 'never'", "se esperaba 'falla' después de 'nunca'", teach_key="promise_form")
                return self.mark(VerbPromise("never_fails"), start_tok)
            if self.token.kind == "not":
                self.i += 1
                if self.is_word_text("cambia"):
                    self.i += 1
                    self.take_word_text("nada", "expected 'nada'", "se esperaba 'nada' después de 'no cambia'", teach_key="promise_form")
                    return self.mark(VerbPromise("changes_nothing"), start_tok)
                self.take("produces", "expected 'produces'", "se esperaba 'produce' después de 'no'", teach_key="promise_form")
                self.take("effects", "expected 'effects'", "se esperaba 'efectos externos'", teach_key="promise_form")
                self.take("external", "expected 'external'", "se esperaba 'externos' después de 'efectos'", teach_key="promise_form")
                return self.mark(VerbPromise("no_external"), start_tok)
            if self.token.kind == "only":
                self.i += 1
                self.take("works", "expected 'works'", "se esperaba 'funciona' después de 'solo'", teach_key="promise_form")
                self.take("when", "expected 'when'", "se esperaba 'cuando'", teach_key="promise_form")
                return self.mark(VerbPromise("requires", self.condition()), start_tok)
            self.fail(
                "unsupported verb promise",
                "promesa de verbo no admitida; use 'nunca falla', 'no produce efectos externos', 'no cambia nada' o 'solo funciona cuando'",
                teach_key="promise_form",
            )
        self.take("to_def_ms", "expected 'Al tener éxito,'", "se esperaba 'Al tener éxito,'", teach_key="promise_form")
        self.take("have", "expected 'Al tener éxito,'", "se esperaba 'Al tener éxito,'", teach_key="promise_form")
        self.take("success", "expected 'Al tener éxito,'", "se esperaba 'Al tener éxito,'", teach_key="promise_form")
        self.take(",", "expected ',' after 'Al tener éxito'", "se esperaba ',' después de 'Al tener éxito'", teach_key="promise_form")
        return self.mark(VerbPromise("ensures", self.condition()), start_tok)

    def _invariant_ahead(self) -> bool:
        return (
            self.token.kind == "in"
            and self.peek().kind == "each"
            and self.is_word_text("ronda", offset=2)
        )

    def _parse_invariant(self) -> Condition:
        self.i += 3
        self.take(",", "expected ',' after 'En cada ronda'", "se esperaba ',' después de 'En cada ronda'", teach_key="promise_form")
        return self.condition()

    def _finish_kind_rule(self, start_tok: Token, kind: str, prop: str, prop_num: str) -> KindRule:
        kind_key = key_of(kind)
        if kind_key not in self.kinds:
            self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
        canon_kind, fields = self.kinds[kind_key]
        prop_key = key_of(prop)
        if prop_key not in fields:
            self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
        canon_prop, expected = fields[prop_key]
        always = False
        if self.token.kind == "always":
            self.i += 1
            always = True
            self._take_es_is(prop_num)
            if self.token.kind == "to_def_ms" and self.peek().kind == "minus_word":
                self.i += 2
                relation = "at_least"
            elif self.token.kind == "as_word" and self.peek().kind == "most":
                self.i += 2
                relation = "at_most"
            else:
                self.fail(
                    "expected 'at least' or 'at most' after 'always'",
                    "se esperaba 'al menos' o 'como máximo' después de 'siempre es'",
                    teach_key="rule_form",
                )
        else:
            self.take("never", "expected 'nunca es' or 'siempre es'", "se esperaba 'nunca es' o 'siempre es'", teach_key="rule_form")
            self._take_es_is(prop_num)
            less_tok = "less_p" if prop_num == "p" else "less_s"
            greater_tok = "greater_p" if prop_num == "p" else "greater_s"
            if self.token.kind == less_tok:
                self.i += 1
                self.take("than", "expected 'than'", "se esperaba 'que' después de 'menor'", teach_key="rule_form")
                relation = "at_least"
            elif self.token.kind == greater_tok:
                self.i += 1
                self.take("than", "expected 'than'", "se esperaba 'que' después de 'mayor'", teach_key="rule_form")
                relation = "at_most"
            else:
                self.fail(
                    "expected 'less than' or 'more than' after 'never'",
                    "se esperaba 'menor que'/'menores que' o 'mayor que'/'mayores que' acorde al número",
                    teach_key="rule_form",
                )
        bound = self.expression()
        if not is_constant_expr(bound):
            self.fail("kind rule bound must be constant", "el límite de una regla de tipo debe ser un valor constante", teach_key="rule_reads")
        if expected not in ("number", "money", "date") or self.type_of(bound) != expected:
            self.fail(f"kind rule bound must be {expected}", f"el límite de la regla debe ser {expected}", teach_key="fit", at=bound)
        return self.mark(KindRule(canon_kind, canon_prop, relation, bound, always), start_tok)

    def _parse_verb_roles(self, *, require_leading_prep: bool = False) -> tuple[VerbRole, ...]:
        roles: list[VerbRole] = []
        used_preps: set[str] = set()
        used_names: set[str] = set()
        while True:
            prep: str | None = None
            if roles or require_leading_prep:
                if self.token.kind not in ROLE_PREPS_ES:
                    if self.token.kind != "end" and self.peek().kind in ES_INDEF_TOKENS:
                        word = self.token.value
                        joining = ", ".join(f"«{ROLE_PREP_WORDS['es'][prep]}»" for prep in ROLE_PREPS_ES.values())
                        self.fail(f"'{word}' cannot join a role",
                                  f"«{word}» no puede unir un papel a un verbo; las palabras que lo hacen son {joining}",
                                  teach_key="verb_form")
                    break
                prep = ROLE_PREPS_ES[self.token.kind]
                if prep in used_preps:
                    self.fail(
                        f"role preposition '{prep}' is used twice",
                        f"la preposición de rol '{ROLE_PREP_WORDS['es'][prep]}' está repetida en el mismo verbo",
                        teach_key="verb_form",
                    )
                used_preps.add(prep)
                self.i += 1
            param_gn = self._take_es_indef()
            param = self.name()
            self._register_es_grammar(param, param_gn)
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

        if self.token.kind == "this" and self.is_word_text("capítulo", offset=1):
            if in_block:
                self.fail("chapter sharing belongs at top level", "la lista compartida del capítulo pertenece al nivel superior", teach_key="top_level")
            self.i += 2
            if self.token.kind == "not":
                self.i += 1
                self.take_word_text("comparte", "expected 'comparte'", "se esperaba 'comparte nada' después de 'no'", teach_key="shares_form")
                self.take_word_text("nada", "expected 'nada'", "se esperaba 'nada' después de 'no comparte'", teach_key="shares_form")
                self.chapter_shares = ()
                return self.mark(ChapterShares(()), start_tok)
            self.take_word_text("comparte", "expected 'comparte solo' or 'no comparte nada'", "se esperaba 'comparte solo' o 'no comparte nada'", teach_key="shares_form")
            self.take("only", "expected 'solo'", "se esperaba 'solo' después de 'comparte'", teach_key="shares_form")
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
                self.fail("chapter imports belong at top level", "las importaciones de capítulos pertenecen al nivel superior", teach_key="top_level")
            self.i += 1
            self.take("def_ms", "expected 'el capítulo'", "se esperaba 'el capítulo <nombre>' después de 'Use'", teach_key="use_form")
            self.take_word_text("capítulo", "expected 'capítulo'", "se esperaba 'capítulo' después de 'Use el'", teach_key="use_form")
            chap_name = self.name()
            book = None
            if self.token.kind == "of_def_ms":
                self.i += 1
                self.take_word_text("libro", "expected 'libro'", "se esperaba 'libro' después de 'del'", teach_key="use_form")
                book = self.name()
            self._import_chapter(chap_name, book, start_tok)
            return self.mark(UseChapter(chap_name, book), start_tok)

        if self.token.kind == "now":
            self.i += 1
            target = self.expression(primary_only=True)
            target_type = self.type_of(target)
            if key_of(target_type) not in self.kinds:
                self.fail("'Now' sets an adjective on a thing", "'Ahora' solo cambia un adjetivo de una cosa", teach_key="props_of")
            es_num = self._expr_es_number(target)
            negated = False
            if self.token.kind == "not":
                self.i += 1
                negated = True
            self._take_es_is(es_num)
            raw_adj = self.name()
            found = self._lookup_adjective(target_type, raw_adj)
            if found is None:
                self.fail(
                    f"adjective '{raw_adj}' is not defined",
                    f"el adjetivo '{raw_adj}' no está definido para '{shown_name(target_type, 'es', self.glossary)}'",
                    teach_key="unknown_adjective",
                )
            canon_adj, is_stored = found
            if not is_stored:
                self.fail(
                    f"adjective '{canon_adj}' is computed",
                    f"el adjetivo '{shown_name(canon_adj, 'es', self.glossary)}' se calcula con 'cuando' y no puede cambiarse con 'Ahora'",
                    teach_key="adjective_form",
                )
            return self.mark(SetAdjective(target, canon_adj, negated), start_tok)

        if self.token.kind == "when":
            if in_block:
                self.fail("reactions belong at top level", "las reacciones 'Cuando' pertenecen al nivel superior", teach_key="top_level")
            self._ensure_line_start(start_tok)
            self.i += 1
            if self.token.kind in ES_DEF_TOKENS:
                prop_gn = self._take_es_def()
                prop = self.name()
                self.take("of", "expected 'de'", "se esperaba 'de' después de la propiedad", teach_key="reaction_form")
                if self.token.kind in ES_INDEF_TOKENS:
                    kind_gn = self._take_es_indef()
                    kind = self.name()
                    kind_key = key_of(kind)
                    if kind_key not in self.kinds:
                        self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
                    canon_kind, fields = self.kinds[kind_key]
                    self._check_es_grammar(canon_kind, kind_gn)
                    target_inst = None
                else:
                    inst_name = self.name()
                    ikey = key_of(inst_name)
                    if ikey not in self.instances:
                        self.fail(f"thing '{inst_name}' is not declared", f"la cosa '{inst_name}' no está declarada aún", teach_key="unknown")
                    target_inst, canon_kind = self.instances[ikey]
                    fields = self.kinds[key_of(canon_kind)][1]
                if key_of(prop) not in fields:
                    self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
                canon_prop = fields[key_of(prop)][0]
                self._check_es_grammar(canon_prop, prop_gn)
                change_word = "cambian" if prop_gn[1] == "p" else "cambia"
                self.take_word_text(change_word, "expected 'cambia'", f"se esperaba '{change_word}' después del sujeto", teach_key="reaction_form")
                colon = self.take(":", "expected ':'", "se esperaba ':' después de la condición de 'Cuando'", teach_key="colon")
                self.loop_kinds.append(canon_kind)
                prev_v = self.in_verb
                self.in_verb = True
                try:
                    _, _, body = self._parse_block(header_indent, colon.line)
                finally:
                    self.in_verb = prev_v
                    self.loop_kinds.pop()
                self.consumed_terminator = True
                return self.mark(WheneverStmt(canon_kind, target_inst, "changes", canon_prop, body), start_tok)
            if self.token.kind in ES_INDEF_TOKENS:
                kind_gn = self._take_es_indef()
                kind = self.name()
                kind_key = key_of(kind)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
                canon_kind = self.kinds[kind_key][0]
                self._check_es_grammar(canon_kind, kind_gn)
                target_inst = None
            else:
                inst_name = self.name()
                ikey = key_of(inst_name)
                if ikey not in self.instances:
                    self.fail(
                        f"thing '{inst_name}' is not declared",
                        f"después de 'Cuando' escriba un tipo ('un ...'), una cosa declarada o una propiedad ('el ... de ...'); '{inst_name}' no está declarado",
                        teach_key="reaction_form",
                    )
                target_inst, canon_kind = self.instances[ikey]
            if self.is_word_text("se"):
                self.i += 1
                self.take_word_text("vuelve", "expected 'vuelve'", "se esperaba 'vuelve' después de 'se'", teach_key="reaction_form")
                trigger = "becomes"
            elif self.is_word_text("deja"):
                self.i += 1
                self.take("of", "expected 'de ser'", "se esperaba 'de ser' después de 'deja'", teach_key="reaction_form")
                self.take_word_text("ser", "expected 'ser'", "se esperaba 'ser' después de 'deja de'", teach_key="reaction_form")
                trigger = "becomes_not"
            else:
                self.fail(
                    "expected 'se vuelve <adj>' or 'deja de ser <adj>'",
                    "se esperaba 'se vuelve <adjetivo>' o 'deja de ser <adjetivo>'",
                    teach_key="reaction_form",
                )
            raw_adj = self.name()
            found = self._lookup_adjective(canon_kind, raw_adj)
            if found is None:
                self.fail(
                    f"adjective '{raw_adj}' is not defined",
                    f"el adjetivo '{raw_adj}' no está definido para '{shown_name(canon_kind, 'es', self.glossary)}'",
                    teach_key="unknown_adjective",
                )
            colon = self.take(":", "expected ':'", "se esperaba ':' después del disparador de 'Cuando'", teach_key="colon")
            self.loop_kinds.append(canon_kind)
            prev_v = self.in_verb
            self.in_verb = True
            try:
                _, _, body = self._parse_block(header_indent, colon.line)
            finally:
                self.in_verb = prev_v
                self.loop_kinds.pop()
            self.consumed_terminator = True
            return self.mark(WheneverStmt(canon_kind, target_inst, trigger, found[0], body), start_tok)

        if self.token.kind == "def_fs" and self.peek().kind == "answer":
            if not self.in_workout:
                self.fail(
                    "'The answer is' can be used only inside 'To work out'",
                    "'La respuesta es' solo puede usarse dentro de 'Para calcular'",
                    teach_key="answer_place",
                )
            self.i += 2
            self.take("is_s", "expected 'es'", "se esperaba 'es' después de 'La respuesta'", teach_key="workout_form")
            val = self.expression(allow_list_literal=self._allows_collection_literal(self.workout_return_type or ""))
            if self.type_of(val) != self.workout_return_type:
                self.fail(
                    f"the answer must be {self.workout_return_type}",
                    f"la respuesta debe ser del tipo declarado ({self.workout_return_type})",
                    at=val,
                    teach_key="fit",
                )
            return self.mark(ReturnAnswer(val), start_tok)

        if self.token.kind in ES_DEF_TOKENS:
            if in_block:
                self.fail("kind rules belong at the top level", "las reglas de tipo pertenecen al nivel superior", teach_key="top_level")
            prop_gn = self._take_es_def()
            prop = self.name()
            self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo", teach_key="rule_form")
            kind_gn = self._take_es_indef()
            kind = self.name()
            kind_key = key_of(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
            canon_kind, fields = self.kinds[kind_key]
            self._check_es_grammar(canon_kind, kind_gn)
            prop_key = key_of(prop)
            if prop_key not in fields:
                self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'", teach_key="unknown_property")
            canon_prop = fields[prop_key][0]
            self._check_es_grammar(canon_prop, prop_gn)
            return self._finish_kind_rule(start_tok, canon_kind, canon_prop, prop_gn[1])

        if self.token.kind in ES_INDEF_TOKENS:
            if in_block:
                self.fail(
                    "kind, adjective, and record declarations belong at the top level",
                    "las declaraciones de tipos, adjetivos y registros pertenecen al nivel superior",
                    teach_key="top_level",
                )
            noun_gn = self._take_es_indef()
            name = self.name()
            if self.is_word_text("puede", "pueden"):
                kind_key = key_of(name)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{name}' is not declared", f"el tipo '{name}' no está declarado", teach_key="unknown_kind")
                canon_kind = self.kinds[kind_key][0]
                self._check_es_grammar(canon_kind, noun_gn)
                expected_can = "pueden" if noun_gn[1] == "p" else "puede"
                self.take_word_text(expected_can, "expected 'puede'", f"se esperaba '{expected_can} ser'", teach_key="adjective_form")
                self.take_word_text("ser", "expected 'ser'", "se esperaba 'ser' después de 'puede'", teach_key="adjective_form")
                adj = self.name()
                self._register_adjective(canon_kind, adj, stored=True)
                return self.mark(AdjectiveStoredDecl(canon_kind, adj), start_tok)
            if (
                self.token.kind == ("is_p" if noun_gn[1] == "p" else "is_s")
                and self.peek().kind == "word"
                and key_of(name) in self.kinds
            ):
                canon_kind = self.kinds[key_of(name)][0]
                self._check_es_grammar(canon_kind, noun_gn)
                self.i += 1
                adj = self.name()
                self.take("when", "expected 'cuando'", "se esperaba 'cuando' después del adjetivo", teach_key="adjective_form")
                self.loop_kinds.append(canon_kind)
                try:
                    cond = self.condition()
                finally:
                    self.loop_kinds.pop()
                self._register_adjective(canon_kind, adj, stored=False)
                return self.mark(AdjectiveComputedDecl(canon_kind, adj, cond), start_tok)
            self._register_es_grammar(name, noun_gn)
            self._check_top_name_free(name)
            is_kind = self.token.kind == ("is_p" if noun_gn[1] == "p" else "is_s")
            has_kind = self.token.kind == ("has_p" if noun_gn[1] == "p" else "has_s")
            if is_kind:
                self.i += 1
                self.take("indef_ms", "expected 'un'", "se esperaba 'un' antes de 'tipo' o 'registro'", teach_key="kind_form")
                if self.token.kind == "record":
                    self.i += 1
                    self.take("with", "expected 'con'", "se esperaba 'con' después de 'registro'", teach_key="kind_form")
                    properties = self._parse_property_list()
                    self.records[key_of(name)] = (name, {key_of(item.name): (item.name, item.type_name) for item in properties})
                    self._register_type_plural(name)
                    self.all_fields.update(key_of(item.name) for item in properties)
                    return self.mark(RecordDecl(name, properties), start_tok)
                self.take("kind", "expected 'tipo de cosa'", "se esperaba 'tipo de cosa'", teach_key="kind_form")
                self.take("of", "expected 'de cosa'", "se esperaba 'de cosa'", teach_key="kind_form")
                self.take("thing", "expected 'cosa'", "se esperaba 'cosa'", teach_key="kind_form")
                properties = ()
            elif has_kind:
                self.i += 1
                properties = self._parse_property_list()
            else:
                self.fail(
                    "expected kind or record declaration",
                    "se esperaba 'es un tipo de cosa', 'es un registro con', 'tiene un campo tipado', 'puede ser <adjetivo>' o 'es <adjetivo> cuando'",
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
            kind_gn = self._take_es_indef()
            kind = self.name()
            kind_key = key_of(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado", teach_key="unknown_kind")
            canon_kind, kind_fields = self.kinds[kind_key]
            self._check_es_grammar(canon_kind, kind_gn)
            called_gn = self._take_es_called()
            if called_gn != kind_gn:
                self.fail(
                    "Spanish 'llamado/llamada' must agree with the kind",
                    f"se esperaba '{ES_CALLED[kind_gn]}' para concordar con '{shown_name(canon_kind, 'es', self.glossary)}'",
                    teach_key="article",
                )
            instance = self.name()
            self._check_top_name_free(instance)
            fields = self._parse_whose_fields(canon_kind, kind_fields)
            self.instances[key_of(instance)] = (instance, canon_kind)
            return self.mark(InstanceDecl(canon_kind, instance, fields), start_tok)

        if self.token.kind == "*" and self.is_word_text("ejemplo", offset=1):
            self.i += 2
            if self.token.kind == ",":
                self.i += 1
            cond = self.condition()
            return self.mark(ExampleStmt(cond), start_tok)

        if self.token.kind == "to" and self.peek().kind == "each":
            self._ensure_line_start(start_tok)
            self.i += 2
            item_or_kind = self.name()
            if self.token.kind == "in":
                self.i += 1
                target = self.expression()
                _, elem_type = self._check_collection_target(target)
                item_key = key_of(item_or_kind)
                if item_key in self.names or item_key in self.kinds or item_key in self.records or item_key in self.instances:
                    self.fail(f"'{item_or_kind}' is already in scope", f"'{item_or_kind}' ya está definido en este ámbito", teach_key="taken")
                colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Para cada <elemento> en <colección>'", teach_key="colon")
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
                self.fail(f"kind '{item_or_kind}' is not declared", f"el tipo '{item_or_kind}' no está declarado", teach_key="unknown_kind")
            canon_kind = self.kinds[kind_key][0]
            if self._es_grammar_of(canon_kind)[1] == "p":
                self.fail(
                    "Spanish 'Para cada' requires a singular kind",
                    "en español 'Para cada' requiere un tipo en singular",
                    teach_key="number_agreement",
                )
            adj_filter: str | None = None
            if self.token.kind == "word":
                raw_adj = self.name()
                found_adj = self._lookup_adjective(canon_kind, raw_adj)
                if found_adj is None:
                    self.fail(
                        f"adjective '{raw_adj}' is not defined",
                        f"el adjetivo '{raw_adj}' no está definido para '{shown_name(canon_kind, 'es', self.glossary)}'",
                        teach_key="unknown_adjective",
                    )
                adj_filter = found_adj[0]
            if any(key_of(active) == kind_key for active in self.loop_kinds) or kind_key in self.names:
                self.fail(
                    f"there is already a '{canon_kind}' in scope",
                    f"ya hay un '{shown_name(canon_kind, 'es', self.glossary)}' en este ámbito",
                    teach_key="taken",
                )
            colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Para cada <tipo>'", teach_key="colon")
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
                self.fail("'Repeat' requires a number", "'Repita' requiere un número de veces", teach_key="count")
            if count == Integer(1) and self.is_word_text("vez"):
                self.i += 1
            else:
                self.take_word_text("veces", "expected 'veces'", "se esperaba 'veces' después de la cantidad", teach_key="loop_form")
            colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Repita <n> veces'", teach_key="colon")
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
            colon = self.take(":", "expected ':'", "se esperaba ':' después de la condición de 'Mientras'", teach_key="colon")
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
            colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Intente'", teach_key="colon")
            _, _, try_body = self._parse_block(header_indent, colon.line)
            if not (
                self.token.kind == "if"
                and self.is_word_text("eso", offset=1)
                and self.peek(2).kind == "fails"
                and self.token.indent == header_indent
            ):
                self.fail(
                    "a 'Try:' block must be followed by 'If that fails:'",
                    "un bloque 'Intente:' debe ir seguido de 'Si eso falla:' con la misma sangría",
                    teach_key="try",
                )
            fails_tok = self.token
            self.i += 3
            fail_colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Si eso falla'", teach_key="colon")
            prev_try = self.in_try_handler
            self.in_try_handler = True
            try:
                _, _, fail_body = self._parse_block(header_indent, fail_colon.line)
            finally:
                self.in_try_handler = prev_try
            always_body: tuple[Statement, ...] = ()
            always_tok = self.token
            if (
                self.token.kind == "of"
                and self.is_word_text("cualquier", offset=1)
                and self.is_word_text("manera", offset=2)
                and self.token.indent == header_indent
            ):
                self.i += 3
                always_colon = self.take(":", "expected ':'", "se esperaba ':' después de 'De cualquier manera'", teach_key="colon")
                _, _, always_body = self._parse_block(header_indent, always_colon.line)
            self.consumed_terminator = True
            made = self.mark(TryStmt(try_body, fail_body, always_body), start_tok)
            return self.mark_part(self.mark_part(made, "fails", fails_tok), "always", always_tok)

        if self.token.kind == "fail":
            self.i += 1
            self.take("because", "expected 'porque'", "se esperaba 'porque' después de 'Falle'", teach_key="fail_form")
            reason = self.expression()
            if self.type_of(reason) != "text":
                self.fail("'Fail because' requires text", "'Falle porque' requiere texto", teach_key="text_only")
            return self.mark(FailStmt(reason), start_tok)

        if self.token.kind == "stop":
            self.i += 1
            if not self.in_verb:
                self.fail("'Stop.' can be used only inside a verb or reaction", "'Deténgase.' solo puede usarse dentro de un verbo o reacción", teach_key="place")
            return self.mark(ControlStmt("stop"), start_tok)

        if self.token.kind == "leave_word":
            self.i += 1
            self.take("of", "expected 'Deje de repetir.'", "se esperaba 'de repetir' después de 'Deje'", teach_key="leaving_form")
            self.take_word_text("repetir", "expected 'Deje de repetir.'", "se esperaba 'repetir' después de 'Deje de'", teach_key="leaving_form")
            if self.loop_depth == 0:
                self.fail("'Stop repeating' requires a loop", "'Deje de repetir' solo puede usarse dentro de un bucle", teach_key="place")
            return self.mark(ControlStmt("stop_repeating"), start_tok)

        if self.token.kind == "skip":
            self.i += 1
            self.take_word_text("esta", "expected 'Salte esta ronda.'", "se esperaba 'esta ronda' después de 'Salte'", teach_key="leaving_form")
            self.take_word_text("ronda", "expected 'Salte esta ronda.'", "se esperaba 'ronda' después de 'Salte esta'", teach_key="leaving_form")
            if self.loop_depth == 0:
                self.fail("'Skip this round' requires a loop", "'Salte esta ronda' solo puede usarse dentro de un bucle", teach_key="place")
            return self.mark(ControlStmt("skip_round"), start_tok)

        if self.token.kind == "add":
            self.i += 1
            item = self.expression()
            target = self._parse_es_target_value()
            _, elem = self._check_collection_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail("collection item type mismatch", "el elemento no coincide con el tipo de la colección", teach_key="fit", at=item)
            return self.mark(ListAdd(item, target), start_tok)

        if self.token.kind == "remove":
            self.i += 1
            if self.token.kind == "def_fs" and self.is_word_text("entrada", offset=1) and self.peek(2).kind == "to":
                self.i += 3
                key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                target = self._parse_es_of_primary()
                key_t, _val_t = self._check_map_target(target, require_mutable=True)
                if self.type_of(key_expr) != key_t:
                    self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
                return self.mark(MapRemoveEntry(key_expr, target), start_tok)
            item = self.expression()
            target = self._parse_es_of_primary()
            _, elem = self._check_collection_target(target, require_mutable=True)
            if self.type_of(item) != elem:
                self.fail("collection item type mismatch", "el elemento no coincide con el tipo de la colección", teach_key="fit", at=item)
            return self.mark(ListRemove(item, target), start_tok)

        if self.token.kind == "if":
            self._ensure_line_start(start_tok)
            self.i += 1
            cond = self.condition()
            colon = self.take(":", "expected ':'", "se esperaba ':' después de la condición", teach_key="colon")
            _, _, then_body = self._parse_block(header_indent, colon.line)
            else_body: tuple[Statement, ...] = ()
            else_tok = self.token
            if self.token.kind == "if" and self.peek().kind == "not" and self.token.indent == header_indent:
                self.i += 2
                else_colon = self.take(":", "expected ':'", "se esperaba ':' después de 'Si no'", teach_key="colon")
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
                    f"'{name}' already names something else",
                    f"'{name}' ya nombra un tipo, registro, instancia o cálculo",
                    teach_key="taken",
                )
            self.take("(", "expected a type", "se esperaba un tipo después del nombre", teach_key="let_form")
            value_type = self.declared_type()
            self.take(")", "expected ')'", "se esperaba ')' después del tipo", teach_key="brackets")
            self.take("be", "expected 'igual a'", "se esperaba 'igual a'", teach_key="let_form")
            value = self._parse_es_target_value(allow_list_literal=self._allows_collection_literal(value_type))
            if self.type_of(value) != value_type:
                self.fail("type mismatch", "el valor no coincide con el tipo declarado", teach_key="fit", at=value)
            self.names[key] = name
            self.variable_types[key] = value_type
            if not in_block:
                self.top_names.add(key)
            return self.mark(Let(name, value, value_type), start_tok)

        if self.token.kind == "set":
            self.i += 1
            if self.token.kind == "def_fs" and self.is_word_text("entrada", offset=1) and self.peek(2).kind == "to":
                self.i += 3
                key_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                self.take("in", "expected 'en'", "se esperaba 'en' antes del mapa", teach_key="sentence_form")
                target = self.expression(primary_only=True, allow_unparenthesized_record=False)
                key_t, val_t = self._check_map_target(target, require_mutable=True)
                if self.type_of(key_expr) != key_t:
                    self.fail(f"map key must be {key_t}", f"la clave del mapa debe ser {key_t}", teach_key="fit", at=key_expr)
                val = self._parse_es_target_value(allow_list_literal=self._allows_collection_literal(val_t))
                if self.type_of(val) != val_t:
                    self.fail(f"map entry requires {val_t}", f"el valor de la entrada requiere {val_t}", teach_key="fit", at=val)
                return self.mark(MapSetEntry(key_expr, target, val), start_tok)
            if self.token.kind == "def_ms" and self.is_word_text("elemento", offset=1) and key_of("elemento") not in self.names:
                saved = self.i
                self.i += 2
                idx_expr = self.expression(primary_only=True, allow_unparenthesized_record=False)
                if self.token.kind in ("of", "of_def_ms"):
                    if self.type_of(idx_expr) != "number":
                        self.fail("list index must be a number", "el índice de la lista debe ser un número", teach_key="fit", at=idx_expr)
                    target = self._parse_es_of_primary()
                    elem = self._check_list_target(target, require_mutable=True)
                    val = self._parse_es_target_value()
                    if self.type_of(val) != elem:
                        self.fail("list item type mismatch", f"el elemento requiere {elem}", teach_key="fit", at=val)
                    return self.mark(ListSetItem(idx_expr, target, val), start_tok)
                self.i = saved
            if self.token.kind in ES_DEF_TOKENS:
                prop_gn = self._take_es_def()
                prop = self.name()
                owner, had_article = self._parse_es_owner_after_of()
                canon_owner, canon_prop, expected, mutable, is_loop = self._resolve_field(owner, prop)
                self._check_es_grammar(canon_prop, prop_gn)
                if is_loop and not had_article:
                    gn = self._es_grammar_of(canon_owner)
                    expected_phrase = ES_OF_DEF[gn].strip()
                    self.fail(
                        f"expected '{expected_phrase} {canon_owner}'",
                        f"use '{expected_phrase} {shown_name(canon_owner, 'es', self.glossary)}' para el elemento del bucle",
                        teach_key="article",
                    )
                if not is_loop and had_article:
                    self.fail(
                        "do not use a definite article before a named instance or variable",
                        "no use artículo definido antes de un nombre propio o variable",
                        teach_key="article",
                    )
                if not mutable:
                    self.fail(
                        f"record '{canon_owner}' is immutable",
                        f"el registro '{canon_owner}' es inmutable y sus campos no pueden cambiarse",
                        teach_key="changeable",
                    )
                value = self._parse_es_target_value(allow_list_literal=self._allows_collection_literal(expected))
                if self.type_of(value) != expected:
                    self.fail(f"field '{canon_prop}' requires {expected}", f"el campo '{canon_prop}' requiere {expected}", teach_key="fit", at=value)
                return self.mark(SetField(canon_owner, canon_prop, value), start_tok)
            var_name = self.name()
            key = key_of(var_name)
            if key not in self.names:
                self.fail(f"variable '{var_name}' is undefined", f"la variable '{var_name}' se usa antes de definirse", teach_key="unknown_variable")
            expected = self.variable_types[key]
            value = self._parse_es_target_value(allow_list_literal=self._allows_collection_literal(expected))
            if self.type_of(value) != expected:
                self.fail("type mismatch", "el valor no coincide con el tipo declarado", teach_key="fit", at=value)
            return self.mark(SetVar(self.names[key], value), start_tok)

        if self.token.kind == "say":
            self.i += 1
            if self.token.kind in (".", "end") or self.token.line != start_tok.line:
                self.fail(
                    "'Say' needs a value",
                    "falta el valor que 'Diga' debe mostrar: escriba texto entre comillas (con o sin '{...}'), un número, dinero, una variable o un cálculo entre paréntesis",
                    teach_key="value_needed",
                )
            val = self.expression()
            vtype = self.type_of(val)
            if list_element_type(vtype) is not None or set_element_type(vtype) is not None or map_key_value_types(vtype) is not None:
                self.fail(
                    "a list, set, or map cannot be said directly",
                    "una lista, conjunto o mapa no puede decirse directamente; use 'unido con' para listas o muestre sus elementos",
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
            self.take("every", "expected 'todos los casos'", "se esperaba 'todos los casos'", teach_key="promise_form")
            self.take("def_mp", "expected 'todos los casos'", "se esperaba 'todos los casos'", teach_key="promise_form")
            self.take("case", "expected 'todos los casos'", "se esperaba 'todos los casos'", teach_key="promise_form")
            self.take(",", "expected ','", "se esperaba ',' después de 'todos los casos'", teach_key="promise_form")
            cond = self.condition()
            if isinstance(cond, Comparison) and cond.operator == "==":
                return self.mark(AssertEqual(cond.left, cond.right), start_tok)
            return self.mark(AssertCondition(cond), start_tok)

        if self.token.kind == "word" and key_of(read_name(self.token.value, "es", self.glossary)) in self.verbs:
            raw_name = self.name()
            canon_verb, roles = self.verbs[key_of(raw_name)]
            args = []
            for index, role in enumerate(roles):
                prep = None
                if index > 0:
                    expected_word = ROLE_PREP_WORDS["es"][role.preposition]
                    if self.token.kind not in ROLE_PREPS_ES or ROLE_PREPS_ES[self.token.kind] != role.preposition:
                        self.fail(
                            f"expected '{expected_word}'",
                            f"se esperaba '{expected_word}' antes del siguiente argumento de '{shown_name(canon_verb, 'es', self.glossary)}'",
                            teach_key="verb_roles",
                        )
                    prep = role.preposition
                    self.i += 1
                arg = self.expression()
                if self.type_of(arg) != role.type_name:
                    self.fail(
                        f"verb '{canon_verb}' argument type mismatch",
                        f"el verbo '{shown_name(canon_verb, 'es', self.glossary)}' recibió un argumento de tipo incorrecto",
                        at=arg,
                        teach_key="fit",
                    )
                args.append((prep, arg))
            return self.mark(VerbCall(canon_verb, tuple(args)), start_tok)

        if self.is_word_text("ejemplo"):
            return self._parse_named_example(start_tok, in_block)

        if self.is_word_text("espere"):
            self.i += 1
            self.take("than", "expected 'Espere que'", "se esperaba 'que' después de 'Espere'", teach_key="example")
            if self.is_word_text("eso") and self.peek().kind == "fail":
                self._require_example()
                self.i += 2
                reason = None
                if self.token.kind == "because":
                    self.i += 1
                    reason = self._expected_text()
                return self.mark(ExpectFailure(reason), start_tok)
            said = self.is_word_text("lo") and self.is_word_text("dicho", offset=1)
            if said:
                self._require_example()
                self.i += 2
            else:
                left = self.expression()
            negated = self.token.kind == "not"
            if negated:
                self.i += 1
            if said and self.is_word_text("contenga"):
                self.i += 1
                return self.mark(ExpectSaid(self._expected_text(), True, negated), start_tok)
            verb = "sean" if not said and self._expr_es_number(left) == "p" else "sea"
            wanted = "'sea' o 'contenga'" if said else f"'{verb}'"
            self.take_word_text(verb, "expected 'sea' after what is expected", f"se esperaba {wanted} después de lo que se comprueba", teach_key="example")
            if said:
                return self.mark(ExpectSaid(self._expected_text(), False, negated), start_tok)
            return self._expected_value(left, negated, start_tok)

        self.fail(
            "expected Let, Say, or an assertion",
            "se esperaba Sea, Diga o una afirmación; una llamada debe nombrar un verbo declarado",
            teach_key="sentence_form",
        )

    def _parse_to_declaration(self, start_tok: Token, in_block: bool, header_indent: int) -> Statement:
        if in_block:
            self.fail("verb declarations belong at the top level", "las declaraciones de verbos pertenecen al nivel superior", teach_key="top_level")
        self._ensure_line_start(start_tok)
        self.i += 1
        if self.token.kind == "calculate":
            self.i += 1
            work_gn = self._take_es_def()
            name = self.name()
            self._register_es_grammar(name, work_gn)
            self._check_top_name_free(name)
            if key_of(name) in self.all_fields:
                self.fail(
                    f"calculated value '{name}' conflicts with field",
                    f"el cálculo '{name}' no puede compartir nombre con un campo",
                    teach_key="taken",
                )
            self.take("(", "expected result type", "se esperaba el tipo del resultado entre paréntesis", teach_key="workout_form")
            return_type = self.declared_type()
            self.take(")", "expected ')'", "se esperaba ')' después del tipo del resultado", teach_key="brackets")
            self.take("of", "expected 'de'", "se esperaba 'de un' antes del parámetro", teach_key="workout_form")
            param_gn = self._take_es_indef()
            parameter = self.name()
            self._register_es_grammar(parameter, param_gn)
            self.take("(", "expected parameter type", "se esperaba el tipo del parámetro entre paréntesis", teach_key="workout_form")
            parameter_type = self.declared_type()
            self.take(")", "expected ')'", "se esperaba ')' después del tipo del parámetro", teach_key="brackets")
            extra_roles = self._parse_verb_roles(require_leading_prep=True)
            colon = self.take(":", "expected ':'", "se esperaba ':' antes de la respuesta", teach_key="colon")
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
                    self.take("def_fs", "expected 'La respuesta es'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    self.take("answer", "expected 'La respuesta es'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    self.take("is_s", "expected 'La respuesta es'", "se esperaba 'La respuesta es'", teach_key="workout_form")
                    answer = self.expression(allow_list_literal=self._allows_collection_literal(return_type))
                    if self.type_of(answer) != return_type:
                        self.fail("answer type mismatch", "la respuesta no coincide con el tipo declarado", teach_key="fit", at=answer)
                    self.take(".", "expected '.'", "se esperaba '.' después de la respuesta", teach_key="period")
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
        colon = self.take(":", "expected ':'", "se esperaba ':' antes del cuerpo del verbo", teach_key="colon")
        if self.token.line == colon.line:
            if not self.fill_ins and len(roles) != 1:
                self.fail("expected an indented block", "se esperaba un bloque con sangría en la siguiente línea", teach_key="colon")
            say_tok = self.take("say", "expected Say", "el cuerpo de un verbo en una línea debe empezar con 'Diga'", teach_key="verb_form")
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
                    self.fail("must say parameter", "el cuerpo de un verbo tipado debe decir su parámetro", teach_key="verb_form")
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


def _es_attach_a(rendered_val: str) -> str:
    if rendered_val.startswith("el "):
        return "al " + rendered_val[3:]
    return "a " + rendered_val


def _es_attach_de(rendered_val: str) -> str:
    if rendered_val.startswith("el "):
        return "del " + rendered_val[3:]
    return "de " + rendered_val


def _es_plural_type(elem_type: str, glossary: dict) -> str:
    if elem_type == "number":
        return "números"
    if elem_type == "money":
        return "dinero"
    if elem_type == "text":
        return "texto"
    if elem_type == "date":
        return "fechas"
    entry = glossary.get(elem_type, {})
    if "plural" in entry:
        return entry["plural"]
    return es_pluralize(shown_name(elem_type, "es", glossary))


def _es_type(type_name: str, glossary: dict) -> str:
    elem = list_element_type(type_name)
    if elem is not None:
        return f"lista de {_es_plural_type(elem, glossary)}"
    selem = set_element_type(type_name)
    if selem is not None:
        return f"conjunto de {_es_plural_type(selem, glossary)}"
    kv = map_key_value_types(type_name)
    if kv is not None:
        return f"mapa de {_es_type(kv[0], glossary)} a {_es_type(kv[1], glossary)}"
    return {
        "number": "número",
        "money": "dinero",
        "text": "texto",
        "date": "fecha",
        "yes or no": "sí o no",
    }.get(type_name, shown_name(type_name, "es", glossary))


def _escape_es_str(text: str, fill_ins: bool) -> str:
    if fill_ins:
        text = text.replace("{", "{{").replace("}", "}}")
    return json.dumps(text, ensure_ascii=False)


def _escape_es_segment(text: str) -> str:
    dumped = json.dumps(text.replace("{", "{{").replace("}", "}}"), ensure_ascii=False)
    return dumped[1:-1]


class _SpanishPrinter:
    def __init__(self, glossary: dict, *, learned: dict | None = None, fill_ins: bool = True):
        self.glossary = glossary
        self.learned = learned or {}
        self.fill_ins = fill_ins

    def show(self, name: str) -> str:
        return shown_name(name, "es", self.glossary)

    def gn(self, name: str) -> tuple[str, str]:
        return require_es_grammar(name, self.glossary, self.learned)

    def _adj_for(self, adj: str, gender: str, number: str) -> str:
        return es_adj_form(self.show(adj), gender, number)

    def expr_number(self, expr: Expression, loop_kinds: frozenset) -> str:
        if isinstance(expr, FieldRead):
            return self.gn(expr.property)[1]
        if isinstance(expr, WorkOut):
            return self.gn(expr.name)[1]
        if isinstance(expr, PriorValue):
            return self.expr_number(expr.target, loop_kinds)
        if isinstance(expr, Name) and key_of(expr.value) in loop_kinds:
            return self.gn(expr.value)[1]
        return "s"

    def render_expr(self, expr: Expression, parent: int = 0, loop_kinds: frozenset = frozenset()) -> str:
        if isinstance(expr, Integer):
            return str(expr.value)
        if isinstance(expr, Decimal):
            return expr.value
        if isinstance(expr, Money):
            return f"${expr.value // 100}.{expr.value % 100:02d}"
        if isinstance(expr, DateLiteral):
            return f'la fecha "{expr.value}"'
        if isinstance(expr, BoolLiteral):
            return "sí" if expr.value else "no"
        if isinstance(expr, ProblemText):
            return "el problema"
        if isinstance(expr, AnswerRef):
            return "la respuesta"
        if isinstance(expr, PriorValue):
            return f"{self.render_expr(expr.target, 0, loop_kinds)} como era antes"
        if isinstance(expr, Text):
            return _escape_es_str(expr.value, self.fill_ins)
        if isinstance(expr, Template):
            pieces = []
            for part in expr.parts:
                if isinstance(part, str):
                    pieces.append(_escape_es_segment(part))
                else:
                    pieces.append("{" + self.render_expr(part, 0, loop_kinds) + "}")
            return '"' + "".join(pieces) + '"'
        if isinstance(expr, Negate):
            inner = self.render_expr(expr.operand, 0, loop_kinds)
            if isinstance(expr.operand, (Integer, Decimal, Money, Name)) and not (
                isinstance(expr.operand, Name) and key_of(expr.operand.value) in loop_kinds
            ):
                return f"-{inner}"
            return f"-({inner})"
        if isinstance(expr, FieldRead):
            prop_gn = self.gn(expr.property)
            prop_art = ES_DEF[prop_gn]
            owner_shown = self.show(expr.instance)
            if key_of(expr.instance) in loop_kinds:
                owner_gn = self.gn(expr.instance)
                return f"{prop_art} {self.show(expr.property)} {ES_OF_DEF[owner_gn]}{owner_shown}"
            return f"{prop_art} {self.show(expr.property)} de {owner_shown}"
        if isinstance(expr, RecordValue):
            rname = self.show(expr.record)
            rgn = self.gn(expr.record)
            rendered_fields = []
            for fkey, fval in expr.fields:
                val_text = self.render_expr(fval, 0, loop_kinds)
                if isinstance(fval, RecordValue):
                    val_text = f"({val_text})"
                fgn = self.gn(fkey)
                verb = "son" if fgn[1] == "p" else "es"
                rendered_fields.append(f"{ES_WHOSE[fgn]} {self.show(fkey)} {verb} {val_text}")
            return f"{ES_INDEF[rgn]} {rname} " + " y ".join(rendered_fields)
        if isinstance(expr, ListLiteral):
            items = [self.render_expr(item, 0, loop_kinds) for item in expr.items]
            if len(items) == 1:
                return f"una lista de {items[0]}"
            return f"una lista de {', '.join(items[:-1])} y {items[-1]}"
        if isinstance(expr, EmptyList):
            return f"una lista vacía de {_es_plural_type(expr.element_type, self.glossary)}"
        if isinstance(expr, SetLiteral):
            items = [self.render_expr(item, 0, loop_kinds) for item in expr.items]
            if len(items) == 1:
                return f"un conjunto de {items[0]}"
            return f"un conjunto de {', '.join(items[:-1])} y {items[-1]}"
        if isinstance(expr, EmptySet):
            return f"un conjunto vacío de {_es_plural_type(expr.element_type, self.glossary)}"
        if isinstance(expr, EmptyMap):
            return f"un mapa vacío de {_es_type(expr.key_type, self.glossary)} a {_es_type(expr.value_type, self.glossary)}"
        if isinstance(expr, ListLength):
            return f"la cantidad de elementos en {self.render_expr(expr.target, 0, loop_kinds)}"
        if isinstance(expr, MapLength):
            return f"la cantidad de entradas en {self.render_expr(expr.target, 0, loop_kinds)}"
        if isinstance(expr, MapKeys):
            return f"las claves {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))}"
        if isinstance(expr, MapValues):
            return f"los valores {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))}"
        if isinstance(expr, MapGet):
            key_str = self._render_primary_arg(expr.key, loop_kinds)
            return (
                f"la entrada para {key_str} en {self.render_expr(expr.target, 0, loop_kinds)} "
                f"o si no {self.render_expr(expr.fallback, 0, loop_kinds)}"
            )
        if isinstance(expr, CountKind):
            kgn = self.gn(expr.kind)
            plural_k = _es_plural_type(expr.kind, self.glossary)
            if expr.adjective:
                adj_text = self._adj_for(expr.adjective, kgn[0], "p")
                return f"la cantidad de {plural_k} {adj_text}"
            return f"la cantidad de {plural_k}"
        if isinstance(expr, ListTotal):
            return f"el total {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))}"
        if isinstance(expr, ListFirst):
            return (
                f"el primero {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))} "
                f"o si no {self.render_expr(expr.fallback, 0, loop_kinds)}"
            )
        if isinstance(expr, ListLast):
            return (
                f"el último {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))} "
                f"o si no {self.render_expr(expr.fallback, 0, loop_kinds)}"
            )
        if isinstance(expr, ListItem):
            idx = self._render_primary_arg(expr.index, loop_kinds)
            return (
                f"el elemento {idx} {_es_attach_de(self.render_expr(expr.target, 0, loop_kinds))} "
                f"o si no {self.render_expr(expr.fallback, 0, loop_kinds)}"
            )
        if isinstance(expr, ListJoin):
            return (
                f"{self.render_expr(expr.target, 0, loop_kinds)} unido con "
                f"{self.render_expr(expr.separator, 0, loop_kinds)}"
            )
        if isinstance(expr, Name):
            owner = self.show(expr.value)
            if key_of(expr.value) in loop_kinds:
                gn = self.gn(expr.value)
                return f"{ES_DEF[gn]} {owner}"
            return owner
        if isinstance(expr, WorkOut):
            wgn = self.gn(expr.name)
            arg = self._render_primary_arg(expr.argument, loop_kinds)
            base = f"{ES_DEF[wgn]} {self.show(expr.name)} {_es_attach_de(arg)}"
            for prep, extra_arg in expr.extra_arguments:
                base += f" {ROLE_PREP_WORDS['es'][prep]} {self._render_primary_arg(extra_arg, loop_kinds)}"
            return base
        precedence = 10 if expr.operator in "+-" else 20
        left_text = self.render_expr(expr.left, precedence, loop_kinds)
        right_text = self.render_expr(expr.right, precedence + 1, loop_kinds)
        result = f"{left_text} {_ES_OPERATOR_WORDS[expr.operator]} {right_text}"
        return f"({result})" if precedence < parent else result

    def _render_primary_arg(self, arg: Expression, loop_kinds: frozenset) -> str:
        rendered = self.render_expr(arg, 0, loop_kinds)
        if isinstance(arg, (Arithmetic, Negate, FieldRead, WorkOut, ListFirst, ListLast, ListItem, ListJoin, MapGet)):
            return f"({rendered})"
        return rendered

    def render_condition(self, cond: Condition, loop_kinds: frozenset = frozenset()) -> str:
        validate_logical(cond)
        if isinstance(cond, Logical):
            joiner = "y" if cond.operator == "and" else "o"
            return f"{self.render_condition(cond.left, loop_kinds)} {joiner} {self.render_condition(cond.right, loop_kinds)}"
        if isinstance(cond, Membership):
            num = self.expr_number(cond.item, loop_kinds)
            verb = "están" if num == "p" else "está"
            phrase = f"no {verb} en" if cond.negated else f"{verb} en"
            return f"{self.render_expr(cond.item, 0, loop_kinds)} {phrase} {self.render_expr(cond.container, 0, loop_kinds)}"
        if isinstance(cond, HasAdjective):
            num = self.expr_number(cond.target, loop_kinds)
            verb = "son" if num == "p" else "es"
            phrase = f"no {verb}" if cond.negated else verb
            return f"{self.render_expr(cond.target, 0, loop_kinds)} {phrase} {self.show(cond.adjective)}"
        left = self.render_expr(cond.left, 0, loop_kinds)
        right = self.render_expr(cond.right, 0, loop_kinds)
        num = self.expr_number(cond.left, loop_kinds)
        if num == "p":
            ops = {
                "==": "son",
                "!=": "no son",
                ">": "son mayores que",
                "<": "son menores que",
                ">=": "son al menos",
                "<=": "son como máximo",
            }
        else:
            ops = {
                "==": "es",
                "!=": "no es",
                ">": "es mayor que",
                "<": "es menor que",
                ">=": "es al menos",
                "<=": "es como máximo",
            }
        return f"{left} {ops[cond.operator]} {right}"

    def render_promise(self, promise: VerbPromise, loop_kinds: frozenset) -> str:
        if promise.kind == "never_fails":
            return "Este verbo nunca falla."
        if promise.kind == "no_external":
            return "Este verbo no produce efectos externos."
        if promise.kind == "changes_nothing":
            return "Este verbo no cambia nada."
        if promise.kind == "requires":
            return f"Este verbo solo funciona cuando {self.render_condition(promise.condition, loop_kinds)}."
        if promise.kind == "value_requires":
            return f"Este valor solo funciona cuando {self.render_condition(promise.condition, loop_kinds)}."
        if promise.kind == "ensures":
            return f"Al tener éxito, {self.render_condition(promise.condition, loop_kinds)}."
        if promise.kind == "by_end":
            return f"Al final, {self.render_condition(promise.condition, loop_kinds)}."
        raise TypeError(f"unsupported promise: {promise.kind}")

    def _render_props(self, properties: tuple[Property, ...]) -> str:
        parts = []
        for prop in properties:
            pgn = self.gn(prop.name)
            parts.append(f"{ES_INDEF[pgn]} {self.show(prop.name)} ({_es_type(prop.type_name, self.glossary)})")
        return " y ".join(parts)

    def _render_roles(self, roles: tuple[VerbRole, ...], *, leading_prep: bool = False) -> str:
        parts = []
        for idx, role in enumerate(roles):
            rgn = self.gn(role.name)
            piece = f"{ES_INDEF[rgn]} {self.show(role.name)} ({_es_type(role.type_name, self.glossary)})"
            if idx > 0 or leading_prep:
                piece = f"{ROLE_PREP_WORDS['es'][role.preposition]} {piece}"
            parts.append(piece)
        return " ".join(parts)

    def emit_statement(self, stmt: Statement, indent: int = 0, loop_kinds: frozenset = frozenset()) -> list[str]:
        pad = " " * indent
        if isinstance(stmt, ChapterShares):
            if not stmt.names:
                return [f"{pad}Este capítulo no comparte nada."]
            shown = [self.show(n) for n in stmt.names]
            joined = shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} y {shown[-1]}"
            return [f"{pad}Este capítulo comparte solo {joined}."]
        if isinstance(stmt, UseChapter):
            cname = self.show(stmt.name)
            if stmt.book:
                return [f"{pad}Use el capítulo {cname} del libro {self.show(stmt.book)}."]
            return [f"{pad}Use el capítulo {cname}."]
        if isinstance(stmt, AdjectiveStoredDecl):
            kgn = self.gn(stmt.kind)
            art = cap_first(ES_INDEF[kgn])
            can_word = "pueden" if kgn[1] == "p" else "puede"
            return [f"{pad}{art} {self.show(stmt.kind)} {can_word} ser {self.show(stmt.name)}."]
        if isinstance(stmt, AdjectiveComputedDecl):
            kgn = self.gn(stmt.kind)
            art = cap_first(ES_INDEF[kgn])
            verb = "son" if kgn[1] == "p" else "es"
            inner_loops = loop_kinds | {key_of(stmt.kind)}
            cond_text = self.render_condition(stmt.condition, inner_loops)
            return [f"{pad}{art} {self.show(stmt.kind)} {verb} {self.show(stmt.name)} cuando {cond_text}."]
        if isinstance(stmt, SetAdjective):
            num = self.expr_number(stmt.target, loop_kinds)
            verb = "son" if num == "p" else "es"
            phrase = f"no {verb}" if stmt.negated else verb
            return [f"{pad}Ahora {self.render_expr(stmt.target, 0, loop_kinds)} {phrase} {self.show(stmt.adjective)}."]
        if isinstance(stmt, WheneverStmt):
            inner_loops = loop_kinds | {key_of(stmt.subject_kind)}
            if stmt.trigger == "changes":
                pgn = self.gn(stmt.name)
                change_word = "cambian" if pgn[1] == "p" else "cambia"
                if stmt.target_name is None:
                    kgn = self.gn(stmt.subject_kind)
                    owner = f"{ES_INDEF[kgn]} {self.show(stmt.subject_kind)}"
                else:
                    owner = self.show(stmt.target_name)
                head = f"{pad}Cuando {ES_DEF[pgn]} {self.show(stmt.name)} de {owner} {change_word}:"
            else:
                if stmt.target_name is None:
                    kgn = self.gn(stmt.subject_kind)
                    subj = f"{ES_INDEF[kgn]} {self.show(stmt.subject_kind)}"
                else:
                    subj = self.show(stmt.target_name)
                action = "deja de ser" if stmt.trigger == "becomes_not" else "se vuelve"
                head = f"{pad}Cuando {subj} {action} {self.show(stmt.name)}:"
            out = [head]
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, inner_loops))
            return out
        if isinstance(stmt, Let):
            tname = _es_type(stmt.type_name, self.glossary)
            val = self.render_expr(stmt.value, 0, loop_kinds)
            return [f"{pad}Sea {self.show(stmt.name)} ({tname}) igual {_es_attach_a(val)}."]
        if isinstance(stmt, SetVar):
            val = self.render_expr(stmt.value, 0, loop_kinds)
            return [f"{pad}Fije {self.show(stmt.name)} {_es_attach_a(val)}."]
        if isinstance(stmt, SetField):
            pgn = self.gn(stmt.property)
            owner_shown = self.show(stmt.instance)
            if key_of(stmt.instance) in loop_kinds:
                ogn = self.gn(stmt.instance)
                target = f"{ES_DEF[pgn]} {self.show(stmt.property)} {ES_OF_DEF[ogn]}{owner_shown}"
            else:
                target = f"{ES_DEF[pgn]} {self.show(stmt.property)} de {owner_shown}"
            val = self.render_expr(stmt.value, 0, loop_kinds)
            return [f"{pad}Fije {target} {_es_attach_a(val)}."]
        if isinstance(stmt, ListAdd):
            item = self.render_expr(stmt.item, 0, loop_kinds)
            target = self.render_expr(stmt.target, 0, loop_kinds)
            return [f"{pad}Agregue {item} {_es_attach_a(target)}."]
        if isinstance(stmt, ListRemove):
            item = self.render_expr(stmt.item, 0, loop_kinds)
            target = self.render_expr(stmt.target, 0, loop_kinds)
            return [f"{pad}Quite {item} {_es_attach_de(target)}."]
        if isinstance(stmt, ListSetItem):
            idx = self._render_primary_arg(stmt.index, loop_kinds)
            target = self.render_expr(stmt.target, 0, loop_kinds)
            val = self.render_expr(stmt.value, 0, loop_kinds)
            return [f"{pad}Fije el elemento {idx} {_es_attach_de(target)} {_es_attach_a(val)}."]
        if isinstance(stmt, MapSetEntry):
            key_str = self._render_primary_arg(stmt.key, loop_kinds)
            target = self.render_expr(stmt.target, 0, loop_kinds)
            val = self.render_expr(stmt.value, 0, loop_kinds)
            return [f"{pad}Fije la entrada para {key_str} en {target} {_es_attach_a(val)}."]
        if isinstance(stmt, MapRemoveEntry):
            key_str = self._render_primary_arg(stmt.key, loop_kinds)
            target = self.render_expr(stmt.target, 0, loop_kinds)
            return [f"{pad}Quite la entrada para {key_str} {_es_attach_de(target)}."]
        if isinstance(stmt, Say):
            return [f"{pad}Diga {self.render_expr(stmt.value, 0, loop_kinds)}."]
        if isinstance(stmt, AssertEqual):
            verb = "son" if self.expr_number(stmt.left, loop_kinds) == "p" else "es"
            return [
                f"{pad}En todos los casos, {self.render_expr(stmt.left, 0, loop_kinds)} {verb} "
                f"{self.render_expr(stmt.right, 0, loop_kinds)}."
            ]
        if isinstance(stmt, AssertCondition):
            return [f"{pad}En todos los casos, {self.render_condition(stmt.condition, loop_kinds)}."]
        if isinstance(stmt, ExampleStmt):
            return [f"{pad}Por ejemplo, {self.render_condition(stmt.condition, loop_kinds)}."]
        if isinstance(stmt, NamedExample):
            out = [f"{pad}Ejemplo {self.render_expr(stmt.title, 0, loop_kinds)}:"]
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, ExpectValue):
            verb = "sean" if self.expr_number(stmt.left, loop_kinds) == "p" else "sea"
            return [
                f"{pad}Espere que {self.render_expr(stmt.left, 0, loop_kinds)} {'no ' if stmt.negated else ''}{verb} "
                f"{self.render_expr(stmt.right, 0, loop_kinds)}."
            ]
        if isinstance(stmt, ExpectSaid):
            verb = "contenga" if stmt.contains else "sea"
            return [
                f"{pad}Espere que lo dicho {'no ' if stmt.negated else ''}{verb} "
                f"{self.render_expr(stmt.text, 0, loop_kinds)}."
            ]
        if isinstance(stmt, ExpectFailure):
            reason = "" if stmt.reason is None else f" porque {self.render_expr(stmt.reason, 0, loop_kinds)}"
            return [f"{pad}Espere que eso falle{reason}."]
        if isinstance(stmt, KindDecl):
            kgn = self.gn(stmt.name)
            art = cap_first(ES_INDEF[kgn])
            shown = self.show(stmt.name)
            if stmt.properties:
                verb = "tienen" if kgn[1] == "p" else "tiene"
                return [f"{pad}{art} {shown} {verb} {self._render_props(stmt.properties)}."]
            verb = "son" if kgn[1] == "p" else "es"
            return [f"{pad}{art} {shown} {verb} un tipo de cosa."]
        if isinstance(stmt, RecordDecl):
            rgn = self.gn(stmt.name)
            art = cap_first(ES_INDEF[rgn])
            verb = "son" if rgn[1] == "p" else "es"
            return [f"{pad}{art} {self.show(stmt.name)} {verb} un registro con {self._render_props(stmt.properties)}."]
        if isinstance(stmt, InstanceDecl):
            kgn = self.gn(stmt.kind)
            rendered_fields = []
            for fkey, fval in stmt.fields:
                val_text = self.render_expr(fval, 0, loop_kinds)
                if isinstance(fval, RecordValue):
                    val_text = f"({val_text})"
                fgn = self.gn(fkey)
                verb = "son" if fgn[1] == "p" else "es"
                rendered_fields.append(f"{ES_WHOSE[fgn]} {self.show(fkey)} {verb} {val_text}")
            suffix = " " + " y ".join(rendered_fields) if rendered_fields else ""
            return [f"{pad}Hay {ES_INDEF[kgn]} {self.show(stmt.kind)} {ES_CALLED[kgn]} {self.show(stmt.name)}{suffix}."]
        if isinstance(stmt, KindRule):
            bound = self.render_expr(stmt.bound, 0, loop_kinds)
            pgn = self.gn(stmt.property)
            kgn = self.gn(stmt.kind)
            verb = "son" if pgn[1] == "p" else "es"
            if stmt.always:
                rel = "al menos" if stmt.relation == "at_least" else "como máximo"
                clause = f"siempre {verb} {rel}"
            else:
                if pgn[1] == "p":
                    rel = "menores que" if stmt.relation == "at_least" else "mayores que"
                else:
                    rel = "menor que" if stmt.relation == "at_least" else "mayor que"
                clause = f"nunca {verb} {rel}"
            return [
                f"{pad}{cap_first(ES_DEF[pgn])} {self.show(stmt.property)} de "
                f"{ES_INDEF[kgn]} {self.show(stmt.kind)} {clause} {bound}."
            ]
        if isinstance(stmt, IfStmt):
            out = [f"{pad}Si {self.render_condition(stmt.condition, loop_kinds)}:"]
            for inner in stmt.then_body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            if stmt.else_body:
                out.append(f"{pad}Si no:")
                for inner in stmt.else_body:
                    out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, RepeatStmt):
            out = [f"{pad}Repita {self.render_expr(stmt.count, 0, loop_kinds)} {'vez' if stmt.count == Integer(1) else 'veces'}:"]
            for inv in stmt.invariants:
                out.append(f"{' ' * (indent + 2)}En cada ronda, {self.render_condition(inv, loop_kinds)}.")
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, WhileStmt):
            out = [f"{pad}Mientras {self.render_condition(stmt.condition, loop_kinds)}:"]
            for inv in stmt.invariants:
                out.append(f"{' ' * (indent + 2)}En cada ronda, {self.render_condition(inv, loop_kinds)}.")
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, ForEach):
            inner_loops = loop_kinds | {key_of(stmt.kind)}
            if stmt.adjective:
                kgn = self.gn(stmt.kind)
                adj_text = self._adj_for(stmt.adjective, kgn[0], "s")
                out = [f"{pad}Para cada {self.show(stmt.kind)} {adj_text}:"]
            else:
                out = [f"{pad}Para cada {self.show(stmt.kind)}:"]
            for inv in stmt.invariants:
                out.append(f"{' ' * (indent + 2)}En cada ronda, {self.render_condition(inv, inner_loops)}.")
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, inner_loops))
            return out
        if isinstance(stmt, ForEachInList):
            out = [f"{pad}Para cada {self.show(stmt.item_name)} en {self.render_expr(stmt.target, 0, loop_kinds)}:"]
            for inv in stmt.invariants:
                out.append(f"{' ' * (indent + 2)}En cada ronda, {self.render_condition(inv, loop_kinds)}.")
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, TryStmt):
            out = [f"{pad}Intente:"]
            for inner in stmt.try_body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            out.append(f"{pad}Si eso falla:")
            for inner in stmt.fail_body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            if stmt.always_body:
                out.append(f"{pad}De cualquier manera:")
                for inner in stmt.always_body:
                    out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, FailStmt):
            return [f"{pad}Falle porque {self.render_expr(stmt.reason, 0, loop_kinds)}."]
        if isinstance(stmt, ReturnAnswer):
            return [f"{pad}La respuesta es {self.render_expr(stmt.value, 0, loop_kinds)}."]
        if isinstance(stmt, ControlStmt):
            text = {"stop": "Deténgase.", "stop_repeating": "Deje de repetir.", "skip_round": "Salte esta ronda."}[stmt.kind]
            return [f"{pad}{text}"]
        if isinstance(stmt, VerbDecl):
            if not stmt.roles or not stmt.body:
                raise ValueError("VerbDecl requires at least one role and at least one body statement")
            out = [f"{pad}Para {self.show(stmt.name)} {self._render_roles(stmt.roles)}:"]
            for promise in stmt.promises:
                out.append(" " * (indent + 2) + self.render_promise(promise, loop_kinds))
            for inner in stmt.body:
                out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            return out
        if isinstance(stmt, VerbCall):
            if not stmt.arguments:
                raise ValueError("VerbCall requires at least one argument")
            parts = [cap_first(self.show(stmt.name))]
            for idx, (prep, arg) in enumerate(stmt.arguments):
                if idx > 0:
                    if prep not in ROLE_PREP_WORDS["es"]:
                        raise ValueError(f"unsupported role preposition: {prep}")
                    parts.append(ROLE_PREP_WORDS["es"][prep])
                parts.append(self.render_expr(arg, 0, loop_kinds))
            return [f"{pad}{' '.join(parts)}."]
        if isinstance(stmt, WorkOutDecl):
            wgn = self.gn(stmt.name)
            pgn = self.gn(stmt.parameter)
            ret_t = _es_type(stmt.return_type, self.glossary)
            param_t = _es_type(stmt.parameter_type, self.glossary)
            extra = (" " + self._render_roles(stmt.extra_roles, leading_prep=True)) if stmt.extra_roles else ""
            out = [
                f"{pad}Para calcular {ES_DEF[wgn]} {self.show(stmt.name)} ({ret_t}) de "
                f"{ES_INDEF[pgn]} {self.show(stmt.parameter)} ({param_t}){extra}:"
            ]
            for promise in stmt.promises:
                out.append(" " * (indent + 2) + self.render_promise(promise, loop_kinds))
            if stmt.body:
                for inner in stmt.body:
                    out.extend(self.emit_statement(inner, indent + 2, loop_kinds))
            else:
                out.append(f"{pad}  La respuesta es {self.render_expr(stmt.answer, 0, loop_kinds)}.")
            return out
        raise TypeError(f"unsupported statement: {type(stmt).__name__}")


def render_spanish(
    program: Program,
    glossary=None,
    *,
    learned_grammar: dict | None = None,
    header: bool = False,
    fill_ins: bool = True,
) -> str:
    normalized = validate_glossary(glossary)
    printer = _SpanishPrinter(normalized, learned=learned_grammar, fill_ins=fill_ins)
    lines: list[str] = []
    if header:
        lines.append(LANGUAGE_HEADERS["es"])
    for stmt in program.statements:
        lines.extend(printer.emit_statement(stmt))
    return "\n".join(lines) + ("\n" if lines else "")
