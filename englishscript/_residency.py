from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from math import isfinite
import re
from types import MappingProxyType

_EXACT = re.compile(r"-?[0-9]{1,4000}/[1-9][0-9]{0,3999}")


def _tokens(line):
    return list(line.tokens[:-1])


def _marker(tokens, words, start=0):
    lows = [token.low if token.kind == "WORD" else None for token in tokens]
    size = len(words)
    return next((index for index in range(start, len(tokens) - size + 1)
                 if lows[index:index + size] == list(words)), None)


def _sentence(line, tokens):
    from .compiler import Sentence, Token

    end = tokens[-1].end if tokens else len(line.text.rstrip("."))
    return Sentence(line, list(tokens) + [Token("END", "", end)])


def _location(tokens):
    values = list(tokens)
    if values and values[0].is_word("the"):
        values = values[1:]
    if not values or any(token.kind != "WORD" for token in values):
        return None
    return " ".join(token.text.casefold() for token in values).strip()


def _kind(c, line, tokens):
    if not tokens:
        return None
    stream = _sentence(line, tokens)
    kind = c.read_kind(stream)
    if stream.peek().kind != "END":
        return None
    return kind


def declaration_ahead(c, s):
    tokens = _tokens(s.line)
    if s.line.terminator != "." or not tokens or not tokens[0].is_word("a", "an"):
        return False
    forms = (
        (("lives", "on"), ("for", "a", "transfer", "plan")),
        (("may", "never", "leave"), ("in", "a", "transfer", "plan")),
        (("may", "travel", "from"), ("in", "a", "transfer", "plan")),
    )
    for marker_words, suffix_words in forms:
        marker = _marker(tokens, marker_words)
        suffix = _scope_suffix(tokens, suffix_words)
        if marker is None or suffix is None or suffix <= marker + len(marker_words):
            continue
        if any(token.kind not in ("WORD", "STRING") for token in tokens[marker + len(marker_words):suffix]):
            continue
        try:
            if _kind(c, s.line, tokens[1:marker]) is not None:
                return True
        except Exception:
            continue
    return False


def transfer_ahead(s):
    return s.line.terminator == "." and s.at_words("the", "transfer", "plan", "for")


def _registry(c):
    registry = getattr(c, "residency_specs", None)
    if registry is None:
        registry = {}
        c.residency_specs = registry
    return registry


def _at_top_level(c, s, purpose):
    if c.scope is not c.globals or s.line.indent != 0:
        s.fail(f"A residency {purpose} must be at the top level; this checker does not model branches or user verbs.",
               s.peek())


def _scope_suffix(tokens, phrase):
    at = _marker(tokens, phrase)
    return at if at is not None and at + len(phrase) == len(tokens) else None


def declaration(c, s):
    _at_top_level(c, s, "declaration")
    tokens = _tokens(s.line)
    lives = _marker(tokens, ("lives", "on"))
    never = _marker(tokens, ("may", "never", "leave"))
    travel = _marker(tokens, ("may", "travel", "from"))
    marker = next((item for item in (lives, never, travel) if item is not None), None)
    kind = _kind(c, s.line, tokens[1:marker])
    if kind is None:
        s.fail("A residency declaration must name one known kind.", tokens[0])
    registry = _registry(c)
    if lives is not None:
        scope_at = _scope_suffix(tokens, ("for", "a", "transfer", "plan"))
        if scope_at is None:
            s.fail('Limit this declaration to transfer plans by ending it "for a transfer plan".', tokens[lives],)
        location = _location(tokens[lives + 2:scope_at])
        if location is None:
            s.fail('After "lives on" name one location.', tokens[lives + 2] if lives + 2 < scope_at else tokens[lives + 1])
        if kind.name in registry:
            s.fail(f'The kind "{c.word_of(kind.name)}" already has a residency declaration.', tokens[0])
        registry[kind.name] = {"location": location, "line": s.line, "never": False, "transfers": set()}
        return None
    spec = registry.get(kind.name)
    if spec is None:
        s.fail(f'Declare where "{c.word_of(kind.name)}" lives for a transfer plan before limiting or permitting transfers.', tokens[0])
    if never is not None:
        scope_at = _scope_suffix(tokens, ("in", "a", "transfer", "plan"))
        if scope_at is None:
            s.fail('Limit this no-leave rule to transfer plans by ending it "in a transfer plan".', tokens[never])
        location = _location(tokens[never + 3:scope_at])
        if location is None:
            s.fail('After "may never leave" name one location.', tokens[never + 3] if never + 3 < scope_at else tokens[never + 2])
        if location != spec["location"]:
            s.fail(f'The no-leave location must match where "{c.word_of(kind.name)}" lives.', tokens[never])
        if spec["never"]:
            s.fail(f'"{c.word_of(kind.name)}" already has a no-leave declaration.', tokens[never])
        if any(source != destination for source, destination in spec["transfers"]):
            s.fail(f'A no-leave rule conflicts with a transfer-plan permission for "{c.word_of(kind.name)}".', tokens[never])
        spec["never"] = True
        return None
    source_at = travel + 3
    to_at = _marker(tokens, ("to",), source_at + 1)
    scope_at = _scope_suffix(tokens, ("in", "a", "transfer", "plan"))
    if to_at is None or scope_at is None or to_at <= source_at or scope_at <= to_at + 1:
        s.fail('Write a permission as "may travel from one location to another in a transfer plan".', tokens[travel])
    source = _location(tokens[source_at:to_at])
    destination = _location(tokens[to_at + 1:scope_at])
    if source is None or destination is None:
        s.fail("A transfer-plan permission must name both locations.", tokens[travel])
    if source != spec["location"]:
        s.fail(f'A transfer-plan permission must start where "{c.word_of(kind.name)}" lives.', tokens[travel])
    if spec["never"] and source != destination:
        s.fail(f'"{c.word_of(kind.name)}" may never leave {spec["location"]} in a transfer plan.', tokens[travel])
    edge = (source, destination)
    if edge in spec["transfers"]:
        s.fail("This exact transfer-plan permission is already declared.", tokens[travel])
    spec["transfers"].add(edge)
    return None


def _nested_kinds(c, type_):
    from .compiler import (
        base, is_known_type, is_list, is_map, is_set, is_verified_type, item_type,
        map_types, set_item_type, unwrap_known, unwrap_verified,
    )

    plain = base(type_)
    if is_known_type(plain):
        return _nested_kinds(c, unwrap_known(plain))
    if is_verified_type(plain):
        return _nested_kinds(c, unwrap_verified(plain))
    if is_list(plain):
        return _nested_kinds(c, item_type(plain))
    if is_set(plain):
        return _nested_kinds(c, set_item_type(plain))
    if is_map(plain):
        key_type, value_type = map_types(plain)
        return _nested_kinds(c, key_type) + _nested_kinds(c, value_type)
    refinement = getattr(c, "refinements", {}).get(plain)
    if refinement is not None:
        return _nested_kinds(c, refinement.base_type)
    return (plain,) if plain in c.kinds else ()


def _check_resident_type(c, kind, source, destination, line, seen, inspect_subtypes=False):
    state = (kind, inspect_subtypes)
    if state in seen:
        return
    seen.add(state)
    registry = _registry(c)
    chain = [ancestor for ancestor in c.ancestors(kind) if ancestor in registry]
    if not chain or kind not in registry:
        raise _residency_error(c, f'The exact kind "{c.word_of(kind)}" needs its own transfer-plan residency declaration.', line)
    locations = {registry[ancestor]["location"] for ancestor in chain}
    if len(locations) != 1:
        raise _residency_error(c, f'The inherited transfer-plan residences for "{c.word_of(kind)}" disagree.', line)
    if source not in locations:
        raise _residency_error(c, f'This thing lives on {next(iter(locations))}, not {source}.', line)
    if c.type_contains_protected(kind) and source != destination:
        raise _residency_error(c, f'The transfer plan cannot export protected data inside "{c.word_of(kind)}"; no declassification rule is implemented.', line)
    for ancestor in chain:
        spec = registry[ancestor]
        if source != destination:
            if spec["never"]:
                raise _residency_error(c, f'The kind "{c.word_of(ancestor)}" may never leave {source} in a transfer plan.', line)
            if (source, destination) not in spec["transfers"]:
                raise _residency_error(c, f'No explicit transfer-plan permission moves "{c.word_of(ancestor)}" from {source} to {destination}.', line)
    for ancestor in c.ancestors(kind):
        K = c.kinds.get(ancestor)
        if K is None:
            continue
        for field_type in K.fields.values():
            for nested in _nested_kinds(c, field_type):
                _check_resident_type(c, nested, source, destination, line, seen, True)
    K = c.kinds.get(kind)
    if inspect_subtypes and K is not None:
        for child in K.children:
            _check_resident_type(c, child, source, destination, line, seen, True)


def _residency_error(c, message, line):
    from .lexer import EnglishError

    raise EnglishError(message, line, teach="privacy")


def _close_schema(schema):
    result = deepcopy(schema)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in result:
            result[key] = [_close_schema(branch) for branch in result[key]]
    if "properties" in result:
        result["properties"] = {
            name: _close_schema(child) for name, child in result["properties"].items()
        }
    if "properties" in result:
        result["additionalProperties"] = False
    for key in ("items", "additionalProperties"):
        child = result.get(key)
        if isinstance(child, dict):
            result[key] = _close_schema(child)
    return result


_MAX_TRANSFER_DEPTH = 64
_MAX_TRANSFER_CELLS = 10000


def _freeze_schema(schema):
    if isinstance(schema, dict):
        return MappingProxyType({key: _freeze_schema(value) for key, value in schema.items()})
    if isinstance(schema, list):
        return tuple(_freeze_schema(value) for value in schema)
    return schema


def _check_schema_supported(schema, depth=0, budget=None):
    if budget is None:
        budget = [_MAX_TRANSFER_CELLS]
    if depth > _MAX_TRANSFER_DEPTH or budget[0] <= 0:
        raise ValueError("schema exceeds transfer adapter complexity limits")
    budget[0] -= 1
    if not isinstance(schema, dict):
        raise ValueError("schema branch is not a supported object")
    allowed = {
        "type", "enum", "anyOf", "oneOf", "allOf", "properties", "required",
        "additionalProperties", "items", "uniqueItems", "minimum", "maximum",
        "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
        "x-length-values", "format", "title", "description", "x-approximate",
        "x-currency", "x-unit",
    }
    unsupported = set(schema) - allowed
    if unsupported:
        raise ValueError(f"unsupported transfer schema constraint: {sorted(unsupported)[0]}")
    if "patternDescription" in schema or "pattern" in schema:
        raise ValueError("pattern-constrained strings are unsupported in transfer adapters")
    branches = sum(key in schema for key in ("anyOf", "oneOf", "allOf"))
    if branches:
        if branches != 1 or not isinstance(schema[next(key for key in ("anyOf", "oneOf", "allOf") if key in schema)], list):
            raise ValueError("malformed transfer schema alternatives")
        for branch in schema[next(key for key in ("anyOf", "oneOf", "allOf") if key in schema)]:
            _check_schema_supported(branch, depth + 1, budget)
        return
    kind = schema.get("type")
    if kind not in ("object", "array", "string", "number", "integer", "boolean", "null"):
        raise ValueError("transfer schema is missing a supported type")
    if kind == "object":
        properties = schema.get("properties")
        additional = schema.get("additionalProperties")
        if properties is None and additional is None:
            raise ValueError("open object schemas are unsupported in transfer adapters")
        if properties is not None:
            if not isinstance(properties, dict):
                raise ValueError("malformed transfer object properties")
            for child in properties.values():
                _check_schema_supported(child, depth + 1, budget)
            required = schema.get("required", [])
            if not isinstance(required, list) or any(name not in properties for name in required):
                raise ValueError("malformed transfer object requirements")
        if isinstance(additional, dict):
            _check_schema_supported(additional, depth + 1, budget)
        elif additional not in (None, False):
            raise ValueError("malformed transfer additional-properties rule")
    elif kind == "array":
        if not isinstance(schema.get("items"), dict):
            raise ValueError("untyped transfer arrays are unsupported")
        _check_schema_supported(schema["items"], depth + 1, budget)
    if "format" in schema and schema["format"] != "date":
        raise ValueError("unsupported transfer string format")
    if kind not in ("number", "integer") and any(
        key in schema for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum")
    ):
        raise ValueError("numeric bounds on a nonnumeric transfer type are unsupported")
    if kind != "string" and any(key in schema for key in ("minLength", "maxLength", "x-length-values", "format")):
        raise ValueError("string constraints on a nonstring transfer type are unsupported")


def _bounded_payload(value, depth=0, budget=None):
    if budget is None:
        budget = [_MAX_TRANSFER_CELLS]
    if depth > _MAX_TRANSFER_DEPTH:
        raise ValueError("transfer payload exceeds the maximum nesting depth")
    budget[0] -= 1
    if budget[0] < 0:
        raise ValueError("transfer payload exceeds the maximum cell count")
    if type(value) is dict:
        if any(type(key) is not str for key in value):
            raise ValueError("transfer object keys must be text")
        for item in value.values():
            _bounded_payload(item, depth + 1, budget)
    elif type(value) is list:
        for item in value:
            _bounded_payload(item, depth + 1, budget)
    elif value is not None and type(value) not in (str, int, float, bool):
        raise ValueError("transfer payload contains a non-JSON value")


def _matches_schema(value, schema):
    if "anyOf" in schema:
        return any(_matches_schema(value, branch) for branch in schema["anyOf"])
    if "oneOf" in schema:
        return sum(_matches_schema(value, branch) for branch in schema["oneOf"]) == 1
    if "allOf" in schema:
        return all(_matches_schema(value, branch) for branch in schema["allOf"])
    if "enum" in schema and value not in schema["enum"]:
        return False
    kind = schema.get("type")
    if kind == "object":
        if type(value) is not dict:
            return False
        properties = schema.get("properties", {})
        if any(name not in value for name in schema.get("required", ())):
            return False
        if schema.get("additionalProperties") is False and any(name not in properties for name in value):
            return False
        for name, item in value.items():
            if name in properties and not _matches_schema(item, properties[name]):
                return False
            if name not in properties and isinstance(schema.get("additionalProperties"), dict):
                if not _matches_schema(item, schema["additionalProperties"]):
                    return False
        return True
    if kind == "array":
        if not isinstance(value, list) or not all(
            _matches_schema(item, schema.get("items", {})) for item in value
        ):
            return False
        return not schema.get("uniqueItems") or all(
            value[left] != value[right]
            for left in range(len(value))
            for right in range(left + 1, len(value))
        )
    if kind == "string":
        if not isinstance(value, str):
            return False
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            return False
        if "x-length-values" in schema and len(value) not in schema["x-length-values"]:
            return False
        if schema.get("format") == "date":
            try:
                return date.fromisoformat(value).isoformat() == value
            except ValueError:
                return False
        return True
    if kind == "number":
        if isinstance(value, str):
            return bool(_EXACT.fullmatch(value)) and _within_bounds(Fraction(value), schema)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        try:
            if not isfinite(value):
                return False
        except OverflowError:
            return False
        return _within_bounds(value, schema)
    if kind == "integer":
        if isinstance(value, str):
            return bool(_EXACT.fullmatch(value)) and value.endswith("/1") and _within_bounds(Fraction(value), schema)
        return isinstance(value, int) and not isinstance(value, bool) and _within_bounds(value, schema)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    return True


def _within_bounds(value, schema):
    return all((key not in schema or value >= schema[key]) for key in ("minimum",)) and all(
        key not in schema or value > schema[key] for key in ("exclusiveMinimum",)
    ) and all(key not in schema or value <= schema[key] for key in ("maximum",)) and all(
        key not in schema or value < schema[key] for key in ("exclusiveMaximum",)
    )


@dataclass(frozen=True)
class TransferAdapter:
    kind: str
    source: str
    destination: str
    schema: dict

    def encode(self, value):
        _bounded_payload(value)
        if not _matches_schema(value, self.schema):
            raise ValueError(f"{self.kind} transfer payload does not match its public {self.source}-to-{self.destination} schema")
        return deepcopy(value)

    def decode(self, value):
        _bounded_payload(value)
        if not _matches_schema(value, self.schema):
            raise ValueError(f"{self.kind} transfer payload does not match its public {self.destination}-from-{self.source} schema")
        return deepcopy(value)


def _make_adapter(c, kind, source, destination, line):
    from .describe import _type_to_json_schema

    schema = _close_schema(_type_to_json_schema(c, kind, for_public_response=True))
    try:
        _check_schema_supported(schema)
    except ValueError as error:
        raise _residency_error(c, f"Cannot create a checked transfer adapter: {error}.", line) from error
    return TransferAdapter(kind, source, destination, _freeze_schema(schema))


def transfer(c, s):
    _at_top_level(c, s, "transfer-plan check")
    tokens = _tokens(s.line)
    from_at = _marker(tokens, ("from",), 4)
    to_at = _marker(tokens, ("to",), (from_at or 0) + 1)
    if from_at is None or to_at is None or to_at <= from_at + 1:
        s.fail('Write "The transfer plan for <thing> from <source> to <destination> is permitted."', tokens[0])
    if _scope_suffix(tokens, ("is", "permitted")) is None:
        s.fail('End a transfer-plan check with "is permitted".', tokens[-1])
    if _location(tokens[from_at + 1:to_at]) is None or _location(tokens[to_at + 1:-2]) is None:
        s.fail("A transfer-plan check must name both locations.", tokens[from_at])
    pending = getattr(c, "residency_pending_plans", None)
    if pending is None:
        pending = []
        c.residency_pending_plans = pending
    pending.append((c.unit, s.line))
    return None


def _evaluate_plan(c, line):
    tokens = _tokens(line)
    from_at = _marker(tokens, ("from",), 4)
    to_at = _marker(tokens, ("to",), (from_at or 0) + 1)
    saved_scope, saved_line = c.scope, getattr(c, "line", None)
    saved_rule = getattr(c, "rule_for", None)
    try:
        c.scope = c.globals
        c.line = line
        c.rule_for = None
        stream = _sentence(line, tokens[4:from_at])
        value = c.expr(stream)
        if stream.peek().kind != "END" or not value.key or value.key[0] != "thing":
            raise _residency_error(c, "A transfer plan needs one directly named thing; computed values and control-flow joins are unsupported.", line)
        source = _location(tokens[from_at + 1:to_at])
        destination = _location(tokens[to_at + 1:-2])
        if source == destination:
            chain = [ancestor for ancestor in c.ancestors(value.type) if ancestor in _registry(c)]
            if not chain or value.type not in _registry(c):
                raise _residency_error(c, f'The exact kind "{c.word_of(value.type)}" needs its own transfer-plan residency declaration.', line)
            if {_registry(c)[ancestor]["location"] for ancestor in chain} != {source}:
                raise _residency_error(c, f'This thing does not live on {source}.', line)
        else:
            _check_resident_type(c, value.type, source, destination, line, set())
            adapters = getattr(c, "residency_adapters", None)
            if adapters is None:
                adapters = {}
                c.residency_adapters = adapters
            key = (value.type, source, destination)
            adapters.setdefault(key, _make_adapter(c, value.type, source, destination, line))
    finally:
        c.scope, c.line, c.rule_for = saved_scope, saved_line, saved_rule


def finalize(c):
    original_unit = c.unit
    try:
        for unit, line in getattr(c, "residency_pending_plans", ()):
            c.unit = unit
            _evaluate_plan(c, line)
    finally:
        c.unit = original_unit
