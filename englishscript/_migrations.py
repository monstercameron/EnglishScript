from __future__ import annotations

import ast
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import hashlib
import math
import re

from .lexer import EnglishError


_HEADER = re.compile(
    r'^Upgrade ([a-z][a-z0-9 _-]*) from version ([0-9]+(?:\.[0-9]+)*) to version ([0-9]+(?:\.[0-9]+)*) pinned "(sha256:[0-9a-f]{64})":$',
    re.I,
)
_FIELD = re.compile(
    r'^([a-z][a-z0-9 _-]*) \((text|number|money|yes or no|text, if any|number, if any|money, if any|yes or no, if any|list of text|list of numbers|list of money|list of yes or no)\)$',
    re.I,
)
_COPY = re.compile(r'^  Copy the previous "([^"]+)" to the migrated "([^"]+)"\.$', re.I)
_COPY_DEFAULT = re.compile(
    r'^  Copy the previous "([^"]+)" to the migrated "([^"]+)", or (.+) if nothing\.$',
    re.I,
)
_DEFAULT = re.compile(r'^  Default the migrated "([^"]+)" to (.+)\.$', re.I)
_COND_CALC = re.compile(
    r'^  Calculate the migrated "([^"]+)" as (.+?) if (.+?), otherwise (.+)\.$',
    re.I,
)
_CALCULATE = re.compile(r'^  Calculate the migrated "([^"]+)" as (.+)\.$', re.I)
_INVARIANT = re.compile(r'^  By the end, the migrated "([^"]+)" is the previous "([^"]+)"\.$', re.I)
_TOTAL_INVARIANT = re.compile(
    r'^  By the end, the total migrated "([^"]+)" is the total previous "([^"]+)"(?:\s*\*\s*([0-9]+(?:\.[0-9]+)?))?\.$',
    re.I,
)
_DEFAULT_EMPTY_INVARIANT = re.compile(
    r'^  By the end, the migrated "([^"]+)" has 0 items\.$',
    re.I,
)
_LIFT_INVARIANT = re.compile(
    r'^  By the end, if the previous "([^"]+)" is (not )?nothing, the migrated "([^"]+)" has (at least )?([01]) items?\.$',
    re.I,
)
_OPT_DEFAULT_PRESENT_INV = re.compile(
    r'^  By the end, if the previous "([^"]+)" is not nothing, the migrated "([^"]+)" is the previous "([^"]+)"\.$',
    re.I,
)
_COND_INVARIANT = re.compile(
    r'^  By the end, if (.+?), the migrated "([^"]+)" is (.+)\.$',
    re.I,
)
_CALC_INVARIANT = re.compile(r'^  By the end, the migrated "([^"]+)" is (.+)\.$', re.I)
_COND_CLAUSE = re.compile(
    r'^the previous "([^"]+)" is (?:(at least|at most|more than|less than|not)\s+)?(.+)$',
    re.I,
)


class MigrationError(EnglishError, ValueError):
    def __init__(self, message, line=None):
        self.line_number = line if isinstance(line, int) else None
        if self.line_number is not None:
            message = f"{message.rstrip('.')} (upgrade starts at line {self.line_number})."
            line = None
        EnglishError.__init__(self, message, line=line)


def _find_migration_chain(entity_upgrades, dataset, to_version):
    direct = [
        upgrade for upgrade in entity_upgrades
        if upgrade.from_version == dataset.version
        and (to_version is None or upgrade.to_version == to_version)
    ]
    if direct:
        if len(direct) != 1:
            raise MigrationError("More than one compiled migration matches this entity and version; specify an unambiguous target version.")
        return (direct[0],)
    if to_version is None:
        return ()
    paths = []

    def search(current_version, current_pin, visited, trail):
        if len(paths) > 1:
            return
        for upgrade in entity_upgrades:
            if upgrade.from_version != current_version or upgrade.old_pin != current_pin:
                continue
            if upgrade.to_version in visited:
                continue
            next_trail = trail + (upgrade,)
            if upgrade.to_version == to_version:
                paths.append(next_trail)
                if len(paths) > 1:
                    return
            else:
                next_pin = schema_pin(_schema_sentence("Now", upgrade.entity, upgrade.new_fields))
                search(upgrade.to_version, next_pin, visited | {upgrade.to_version}, next_trail)

    search(dataset.version, dataset.schema_pin, {dataset.version}, ())
    if len(paths) > 1:
        raise MigrationError("More than one compiled migration path matches this entity and target version.")
    return paths[0] if paths else ()


def migrate_program(program, dataset, to_version=None):
    """Apply the one compiled upgrade or unique pinned chain matching a Dataset."""
    if not isinstance(dataset, Dataset):
        raise MigrationError("Migration input must be a Dataset with an entity, version, schema pin, and records.")
    if (not isinstance(dataset.entity, str) or not isinstance(dataset.version, str)
            or not isinstance(dataset.schema_pin, str) or not isinstance(dataset.records, (tuple, list))):
        raise MigrationError("The Dataset needs text entity/version/schema pin fields and a sequence of records.")
    if to_version is not None and not isinstance(to_version, str):
        raise MigrationError("The destination version must be text.")
    migrations = getattr(program.compiler, "migrations_by_unit", {})
    entity_upgrades = [
        upgrade for upgrades in migrations.values() for upgrade in upgrades
        if upgrade.entity == dataset.entity.casefold()
    ]
    chain = _find_migration_chain(entity_upgrades, dataset, to_version)
    if not chain:
        target = f" to version {to_version}" if to_version is not None else ""
        raise MigrationError(f"No compiled migration matches {dataset.entity} version {dataset.version}{target}.")
    current = dataset
    for upgrade in chain:
        current = upgrade.apply(current)
    return current


def schema_pin(schema_sentence: str) -> str:
    normalized = " ".join(schema_sentence.split()).casefold()
    normalized = re.sub(r"^(?:previously|now),\s*", "", normalized)
    normalized = re.sub(r"^an?\s+(.+?)\s+(?:had|has)\s+", r"a \1 fields ", normalized)
    canonical = normalized.encode("utf-8")
    return "sha256:" + hashlib.sha256(b"EnglishScript schema v1\0" + canonical).hexdigest()


@dataclass(frozen=True)
class Field:
    name: str
    kind: str


@dataclass(frozen=True)
class Dataset:
    entity: str
    version: str
    schema_pin: str
    records: tuple[dict, ...]


@dataclass(frozen=True)
class _Literal:
    value: object
    kind: str
    english: str


@dataclass(frozen=True)
class _Condition:
    field: str
    operator: str
    rhs_value: object
    rhs_field: str | None
    rhs_english: str


@dataclass(frozen=True)
class _ConditionalCalc:
    target: str
    condition: _Condition
    yes_expr: str
    no_expr: str


@dataclass(frozen=True)
class _TotalConservation:
    source: str
    target: str
    factor: Fraction


@dataclass(frozen=True)
class Upgrade:
    entity: str
    from_version: str
    to_version: str
    old_fields: tuple[Field, ...]
    new_fields: tuple[Field, ...]
    old_pin: str
    mappings: tuple[tuple[str, str], ...]
    proof: tuple[tuple[str, str], ...]
    calculations: tuple[tuple[str, str], ...] = ()
    defaults: tuple[tuple[str, _Literal], ...] = ()
    optional_defaults: tuple[tuple[str, str, _Literal], ...] = ()
    conditional_calculations: tuple[_ConditionalCalc, ...] = ()
    total_conservations: tuple[_TotalConservation, ...] = ()

    def apply(self, dataset: Dataset) -> Dataset:
        if (dataset.entity.casefold(), dataset.version, dataset.schema_pin) != (
                self.entity, self.from_version, self.old_pin):
            raise MigrationError("The data does not match the pinned entity schema and source version.")
        old_types = {field.name: field.kind for field in self.old_fields}
        new_types = {field.name: field.kind for field in self.new_fields}
        completed = []
        for index, record in enumerate(dataset.records):
            if not isinstance(record, dict) or set(record) != set(old_types):
                raise MigrationError(f"Record {index + 1} does not match the old schema.")
            if any(not _has_type(record[name], kind) for name, kind in old_types.items()):
                raise MigrationError(f"Record {index + 1} has a value of the wrong type.")
            migrated = {}
            for source, target in self.mappings:
                value = record[source]
                old_kind = old_types[source]
                new_kind = new_types[target]
                if old_kind.endswith(", if any") and new_kind.startswith("list of "):
                    migrated[target] = [] if value is None else [value]
                elif isinstance(value, list):
                    migrated[target] = list(value)
                else:
                    migrated[target] = value
            for source, target, literal in self.optional_defaults:
                value = record[source]
                migrated[target] = _copy_literal(literal.value) if value is None else value
            for target, literal in self.defaults:
                migrated[target] = _copy_literal(literal.value)
            for target, expression in self.calculations:
                migrated[target] = _evaluate_calculation(expression, record, self.old_fields, new_types[target])
            for cond_calc in self.conditional_calculations:
                chosen = (cond_calc.yes_expr if _evaluate_condition(cond_calc.condition, record, old_types)
                          else cond_calc.no_expr)
                migrated[cond_calc.target] = _evaluate_value_expr(
                    chosen, record, self.old_fields, new_types[cond_calc.target]
                )
            if set(migrated) != set(new_types) or any(not _has_type(migrated[name], kind) for name, kind in new_types.items()):
                raise MigrationError(f"Record {index + 1} does not satisfy the new schema.")
            completed.append(migrated)
        for conservation in self.total_conservations:
            old_total = sum((_as_fraction(rec[conservation.source]) for rec in dataset.records), Fraction(0))
            new_total = sum((_as_fraction(rec[conservation.target]) for rec in completed), Fraction(0))
            if new_total != old_total * conservation.factor:
                raise MigrationError(
                    f'Aggregate conservation failed for "{conservation.target}"; the whole migration was refused.'
                )
        return Dataset(
            self.entity,
            self.to_version,
            schema_pin(_schema_sentence("Now", self.entity, self.new_fields)),
            tuple(completed),
        )


def _copy_literal(value):
    return list(value) if isinstance(value, list) else value


def _as_fraction(value):
    if isinstance(value, Fraction):
        return value
    if isinstance(value, (float, Decimal)):
        return Fraction(str(value))
    return Fraction(value)


def _list_kind_for(scalar_kind):
    return "list of numbers" if scalar_kind == "number" else f"list of {scalar_kind}"


def _list_item_kind(list_kind):
    item = list_kind[8:]
    return "number" if item == "numbers" else item


def _has_type(value, kind):
    if kind.endswith(", if any"):
        return value is None or _has_type(value, kind.removesuffix(", if any"))
    if kind.startswith("list of "):
        item_kind = _list_item_kind(kind)
        return isinstance(value, list) and all(_has_type(item, item_kind) for item in value)
    if kind == "text":
        return isinstance(value, str)
    if kind in ("number", "money"):
        if isinstance(value, bool):
            return False
        if isinstance(value, Decimal):
            return value.is_finite()
        return (isinstance(value, (int, float, Fraction))
                and (not isinstance(value, float) or math.isfinite(value)))
    return isinstance(value, bool)


def _parse_literal(raw: str, expected_kind: str) -> _Literal:
    text = raw.strip()
    if expected_kind.endswith(", if any"):
        if text.casefold() == "nothing":
            return _Literal(None, expected_kind, "nothing")
        inner = _parse_literal(text, expected_kind.removesuffix(", if any"))
        return _Literal(inner.value, expected_kind, inner.english)
    if expected_kind.startswith("list of "):
        item_plural = expected_kind[8:]
        if re.fullmatch(rf"an empty list of {re.escape(item_plural)}", text, re.I):
            return _Literal([], expected_kind, f"an empty list of {item_plural}")
        raise MigrationError(f'Default value for "{expected_kind}" must be "an empty list of {item_plural}".')
    if expected_kind == "text":
        match = re.fullmatch(r'"([^"\\\r\n]*)"', text)
        if not match:
            raise MigrationError("Text literals must be plain double-quoted strings without escapes.")
        return _Literal(match.group(1), "text", f'"{match.group(1)}"')
    if expected_kind == "yes or no":
        low = text.casefold()
        if low == "yes":
            return _Literal(True, "yes or no", "yes")
        if low == "no":
            return _Literal(False, "yes or no", "no")
        raise MigrationError('Yes or no literals must be "yes" or "no".')
    if expected_kind == "money":
        match = re.fullmatch(r'(-?)\$([0-9]+(?:\.[0-9]+)?)', text)
        if not match:
            raise MigrationError("Money literals must use a dollar amount such as $0 or $10.50.")
        sign = -1 if match.group(1) else 1
        frac = sign * Fraction(match.group(2))
        rendered = f"-${match.group(2)}" if sign < 0 else f"${match.group(2)}"
        return _Literal(int(frac) if frac.denominator == 1 else frac, "money", rendered)
    if expected_kind == "number":
        match = re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', text)
        if not match:
            raise MigrationError("Number literals must be plain finite numbers.")
        frac = Fraction(text)
        return _Literal(int(frac) if frac.denominator == 1 else frac, "number", text)
    raise MigrationError(f'Unsupported literal type "{expected_kind}".')


def _parse_condition(raw: str, old_fields) -> _Condition:
    text = raw.strip()
    match = _COND_CLAUSE.fullmatch(text)
    if not match:
        raise MigrationError("Conditional clauses must compare a declared previous field.")
    field_name = match.group(1).casefold()
    op_word = (match.group(2) or "").casefold()
    rhs_raw = match.group(3).strip()
    old_types = {field.name: field.kind for field in old_fields}
    if field_name not in old_types:
        raise MigrationError(f'Condition references unknown previous field "{field_name}".')
    field_kind = old_types[field_name]
    op_map = {
        "at least": ">=",
        "at most": "<=",
        "more than": ">",
        "less than": "<",
        "": "==",
        "not": "!=",
    }
    op = op_map[op_word]
    if op in (">=", "<=", ">", "<") and field_kind not in ("number", "money"):
        raise MigrationError("Ordered comparisons require a previous number or money field.")
    prev_match = re.fullmatch(r'the previous "([^"]+)"', rhs_raw, re.I)
    if prev_match:
        rhs_field = prev_match.group(1).casefold()
        if rhs_field not in old_types or old_types[rhs_field] != field_kind:
            raise MigrationError("Condition field comparisons must use two previous fields of the same type.")
        return _Condition(field_name, op, None, rhs_field, rhs_raw)
    if rhs_raw.casefold() == "nothing":
        if not field_kind.endswith(", if any") or op not in ("==", "!="):
            raise MigrationError('"nothing" comparisons require an optional previous field and equality.')
        return _Condition(field_name, op, None, None, "nothing")
    literal = _parse_literal(rhs_raw, field_kind)
    return _Condition(field_name, op, literal.value, None, literal.english)


def _evaluate_condition(cond: _Condition, record, old_types) -> bool:
    left = record[cond.field]
    right = record[cond.rhs_field] if cond.rhs_field is not None else cond.rhs_value
    kind = old_types[cond.field]
    if kind in ("number", "money") and left is not None and right is not None:
        left = _as_fraction(left)
        right = _as_fraction(right)
    if cond.operator == ">=":
        return left >= right
    if cond.operator == "<=":
        return left <= right
    if cond.operator == ">":
        return left > right
    if cond.operator == "<":
        return left < right
    if cond.operator == "==":
        return left == right
    return left != right


def _render_condition_english(cond: _Condition, old_symbols) -> str:
    op_text = {
        ">=": "is at least",
        "<=": "is at most",
        ">": "is more than",
        "<": "is less than",
        "==": "is",
        "!=": "is not",
    }[cond.operator]
    rhs = f"the old's {old_symbols[cond.rhs_field]}" if cond.rhs_field is not None else cond.rhs_english
    return f"the old's {old_symbols[cond.field]} {op_text} {rhs}"


def _calculation(expression, old_fields, target_kind="number"):
    if len(expression) > 512:
        raise MigrationError("A calculation is too long.")
    if target_kind not in ("number", "money"):
        raise MigrationError("Calculated arithmetic fields must have the number or money type.")
    fields = {field.name: field for field in old_fields}
    python_expression = expression
    allowed_names = {}
    unreferenced = expression
    for field in re.findall(r'the previous "([^"]+)"', expression, re.I):
        key = field.casefold()
        if key not in fields or fields[key].kind not in ("number", "money"):
            raise MigrationError("Calculations may read only declared previous number or money fields.")
        if target_kind == "number" and fields[key].kind != "number":
            raise MigrationError("Calculations may read only declared previous number fields.")
        name = f"old_{list(fields).index(key)}"
        allowed_names[name] = fields[key].kind
        unreferenced = re.sub(rf'the previous "{re.escape(field)}"', "", unreferenced, flags=re.I)
        python_expression = re.sub(
            rf'the previous "{re.escape(field)}"', name,
            python_expression, flags=re.I)
    money_literals = {}
    if target_kind == "money":
        def replace_money(match):
            key = f"money_lit_{len(money_literals)}"
            money_literals[key] = match.group(1)
            return key
        python_expression = re.sub(r'\$([0-9]+(?:\.[0-9]+)?)', replace_money, python_expression)
        unreferenced = re.sub(r'\$([0-9]+(?:\.[0-9]+)?)', "", unreferenced)
    if (re.search(r'[^\w\s.+*/()\-]', python_expression)
            or re.search(r'\b[A-Za-z_]\w*\b', unreferenced)
            or re.search(r'[^\w\s.+*/()\-]', unreferenced)):
        raise MigrationError("A calculation needs number literals, previous number fields, and arithmetic only.")
    try:
        tree = ast.parse(python_expression, mode="eval")
    except SyntaxError:
        raise MigrationError("A calculation has invalid arithmetic syntax.") from None

    def check(node):
        nonlocal node_count
        node_count += 1
        if node_count > 128:
            raise MigrationError("A calculation is too complex.")
        if isinstance(node, ast.Expression):
            return check(node.body)
        if isinstance(node, ast.Constant):
            if (isinstance(node.value, bool) or not isinstance(node.value, (int, float))
                    or isinstance(node.value, float) and not math.isfinite(node.value)):
                raise MigrationError("A calculation may contain only number literals.")
            return "number"
        if isinstance(node, ast.Name):
            if node.id in money_literals:
                return "money"
            if node.id not in allowed_names:
                raise MigrationError("A calculation may read only declared previous number fields.")
            return allowed_names[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left_kind = check(node.left)
            right_kind = check(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                if left_kind != right_kind:
                    raise MigrationError("Addition and subtraction require matching number or money types.")
                return left_kind
            if isinstance(node.op, ast.Mult):
                if left_kind == "money" and right_kind == "money":
                    raise MigrationError("Money cannot be multiplied by money.")
                return "money" if "money" in (left_kind, right_kind) else "number"
            if right_kind == "money":
                raise MigrationError("Division by money is not supported in migrations.")
            return left_kind
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return check(node.operand)
        raise MigrationError("A calculation supports only pure arithmetic.")

    node_count = 0
    result_kind = check(tree)
    if result_kind != target_kind:
        raise MigrationError(f'Calculation result type "{result_kind}" does not match target type "{target_kind}".')
    return python_expression, tree, money_literals


def _evaluate_calculation(expression, record, old_fields, target_kind="number"):
    _, tree, money_literals = _calculation(expression, old_fields, target_kind)
    slots = {f"old_{index}": record[field.name] for index, field in enumerate(old_fields)}

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant):
            return Fraction(str(node.value))
        if isinstance(node, ast.Name):
            if node.id in money_literals:
                return Fraction(money_literals[node.id])
            return _as_fraction(slots[node.id])
        if isinstance(node, ast.UnaryOp):
            value = visit(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        left, right = visit(node.left), visit(node.right)
        if isinstance(node.op, ast.Add):
            result = left + right
        elif isinstance(node.op, ast.Sub):
            result = left - right
        elif isinstance(node.op, ast.Mult):
            result = left * right
        else:
            if right == 0:
                raise MigrationError("A calculation divided by zero; the whole migration was refused.")
            result = left / right
        if result.numerator.bit_length() > 16384 or result.denominator.bit_length() > 16384:
            raise MigrationError("A calculated value exceeded the migration limit.")
        return result

    try:
        result = visit(tree)
    except (ArithmeticError, KeyError, TypeError, ValueError):
        raise MigrationError("A calculation could not be applied to this record.") from None
    return int(result) if result.denominator == 1 else result


def _render_value_expr_english(raw: str, old_fields, old_symbols, target_kind: str) -> str:
    text = raw.strip()
    prev_match = re.fullmatch(r'the previous "([^"]+)"', text, re.I)
    if prev_match:
        key = prev_match.group(1).casefold()
        old_types = {field.name: field.kind for field in old_fields}
        if key not in old_types or old_types[key] != target_kind:
            raise MigrationError("Branch value must match the migrated field type.")
        return f"the old's {old_symbols[key]}"
    if target_kind in ("number", "money"):
        _calculation(text, old_fields, target_kind)
        rendered = text
        for field in old_fields:
            rendered = re.sub(
                rf'the previous "{re.escape(field.name)}"',
                f"the old's {old_symbols[field.name]}",
                rendered,
                flags=re.I,
            )
        return rendered
    return _parse_literal(text, target_kind).english


def _evaluate_value_expr(raw: str, record, old_fields, target_kind: str):
    text = raw.strip()
    prev_match = re.fullmatch(r'the previous "([^"]+)"', text, re.I)
    if prev_match:
        return record[prev_match.group(1).casefold()]
    if target_kind in ("number", "money"):
        return _evaluate_calculation(text, record, old_fields, target_kind)
    return _copy_literal(_parse_literal(text, target_kind).value)


def _fields(text):
    parts = re.split(r"\s+and\s+", text, flags=re.I)
    parsed = []
    for part in parts:
        match = _FIELD.fullmatch(part.strip())
        if not match:
            raise MigrationError("Schema fields need a name and a supported scalar type.")
        parsed.append(Field(match.group(1).casefold(), match.group(2).casefold()))
    if len({item.name for item in parsed}) != len(parsed):
        raise MigrationError("A schema cannot declare the same field twice.")
    return tuple(parsed)


def _schema_sentence(which, entity, fields):
    declaration = " and ".join(f"{field.name} ({field.kind})" for field in fields)
    verb = "had" if which == "Previously" else "has"
    return f"{which}, a {entity} {verb} {declaration}."


def _prove_mapping(
    mapping_lines,
    invariant_lines,
    lift_invariants,
    calc_lines,
    default_lines,
    opt_default_lines,
    cond_calcs,
    cond_invariants,
    total_conservations,
    old_fields,
    new_fields,
):
    from . import prove_source

    old_types = {field.name: field.kind for field in old_fields}
    new_types = {field.name: field.kind for field in new_fields}
    old_symbols = {field.name: f"slot{index}" for index, field in enumerate(old_fields, 1)}
    new_symbols = {field.name: f"result{index}" for index, field in enumerate(new_fields, 1)}
    source_fields = " and ".join(
        f"{'some' if field.kind.startswith('list of ') else 'a'} {old_symbols[field.name]} ({field.kind})"
        for field in old_fields)
    target_fields = " and ".join(
        f"{'some' if field.kind.startswith('list of ') else 'a'} {new_symbols[field.name]} ({field.kind})"
        for field in new_fields)

    lift_by_target = {}
    for source, target, present, at_least in lift_invariants:
        lift_by_target.setdefault(target, {})[present] = (source, at_least)

    obligations = []
    mapping_by_target = {target: source for source, target in mapping_lines}
    for source, target in invariant_lines:
        if new_types[target].startswith("list of "):
            if mapping_by_target.get(target) != source:
                raise MigrationError("System 3 could not prove a field-copy mapping; the upgrade is refused.")
            obligations.append(
                f"    By the end, the number of items in the answer's {new_symbols[target]} is the number of items in the old's {old_symbols[source]}."
            )
        else:
            obligations.append(
                f"    By the end, the answer's {new_symbols[target]} is the old's {old_symbols[source]}."
            )
    preamble = []
    assignments = {}

    for target, expression in calc_lines:
        english_expression = _render_value_expr_english(expression, old_fields, old_symbols, new_types[target])
        assignments[target] = f"whose {new_symbols[target]} is {english_expression}"
        obligations.append(f"    By the end, the answer's {new_symbols[target]} is {english_expression}.")

    for index, (target, literal) in enumerate(default_lines, 1):
        kind = new_types[target]
        if kind.startswith("list of "):
            list_name = f"defaultlist{index}"
            preamble.append(f"    Let {list_name} be {literal.english}.")
            assignments[target] = f"whose {new_symbols[target]} are {list_name}"
            obligations.append(f"    By the end, the number of items in the answer's {new_symbols[target]} is 0.")
        else:
            assignments[target] = f"whose {new_symbols[target]} is {literal.english}"
            obligations.append(f"    By the end, the answer's {new_symbols[target]} is {literal.english}.")

    for index, (source, target, literal) in enumerate(opt_default_lines, 1):
        var_name = f"resolved{index}"
        kind = new_types[target]
        preamble.extend((
            f"    Let {var_name} ({kind}) be {literal.english}.",
            f"    If the old's {old_symbols[source]} is not nothing:",
            f"        Set {var_name} to the old's {old_symbols[source]}.",
        ))
        assignments[target] = f"whose {new_symbols[target]} is {var_name}"
        obligations.extend((
            f"    By the end, if the old's {old_symbols[source]} is not nothing, the answer's {new_symbols[target]} is the old's {old_symbols[source]}.",
            f"    By the end, if the old's {old_symbols[source]} is nothing, the answer's {new_symbols[target]} is {literal.english}.",
        ))

    for index, cond_calc in enumerate(cond_calcs, 1):
        var_name = f"derived{index}"
        kind = new_types[cond_calc.target]
        cond_eng = _render_condition_english(cond_calc.condition, old_symbols)
        yes_eng = _render_value_expr_english(cond_calc.yes_expr, old_fields, old_symbols, kind)
        no_eng = _render_value_expr_english(cond_calc.no_expr, old_fields, old_symbols, kind)
        preamble.extend((
            f"    Let {var_name} ({kind}) be {no_eng}.",
            f"    If {cond_eng}:",
            f"        Set {var_name} to {yes_eng}.",
        ))
        assignments[cond_calc.target] = f"whose {new_symbols[cond_calc.target]} is {var_name}"

    for cond, target, expr_raw in cond_invariants:
        cond_eng = _render_condition_english(cond, old_symbols)
        val_eng = _render_value_expr_english(expr_raw, old_fields, old_symbols, new_types[target])
        obligations.append(f"    By the end, if {cond_eng}, the answer's {new_symbols[target]} is {val_eng}.")

    for conservation in total_conservations:
        if conservation.factor == 1:
            obligations.append(
                f"    By the end, the answer's {new_symbols[conservation.target]} is the old's {old_symbols[conservation.source]}."
            )
        else:
            factor_text = (str(conservation.factor.numerator) if conservation.factor.denominator == 1
                           else str(float(conservation.factor)))
            obligations.append(
                f"    By the end, the answer's {new_symbols[conservation.target]} is the old's {old_symbols[conservation.source]} * {factor_text}."
            )

    for index, (source, target) in enumerate(mapping_lines, 1):
        old_kind = old_types[source]
        new_kind = new_types[target]
        if old_kind.endswith(", if any") and new_kind.startswith("list of "):
            item_kind = old_kind.removesuffix(", if any")
            if new_kind != _list_kind_for(item_kind):
                raise MigrationError("An optional scalar can only be lifted to a list of the same scalar type.")
            branches = lift_by_target.get(target)
            if not branches or set(branches) != {True, False} or any(src != source for src, _ in branches.values()):
                raise MigrationError("An optional-to-list lift needs both presence-branch invariants.")
            present_at_least = branches[True][1]
            present_clause = "at least 1" if present_at_least else "1"
            list_name = f"migratedlist{index}"
            list_plural = _list_kind_for(item_kind)[8:]
            obligations.extend((
                f"    By the end, if the old's {old_symbols[source]} is not nothing, the number of items in the answer's {new_symbols[target]} is {present_clause}.",
                f"    By the end, if the old's {old_symbols[source]} is nothing, the number of items in the answer's {new_symbols[target]} is 0.",
            ))
            preamble.extend((
                f"    Let {list_name} be an empty list of {list_plural}.",
                f"    If the old's {old_symbols[source]} is not nothing:",
                f"        Add the old's {old_symbols[source]} to {list_name}.",
            ))
            assignments[target] = f"whose {new_symbols[target]} are {list_name}"
        elif new_kind.startswith("list of "):
            assignments[target] = f"whose {new_symbols[target]} are the old's {old_symbols[source]}"
        else:
            assignments[target] = f"whose {new_symbols[target]} is the old's {old_symbols[source]}"

    expected_results = len(obligations)
    body_lines = "\n".join(obligations + preamble)
    assign_text = " and ".join(assignments[target] for target in new_symbols)
    proof_source = (
        "EnglishScript 1.24.\n"
        f"A migration source is a record with {source_fields}.\n"
        f"A migration target is a record with {target_fields}.\n"
        "To work out the migrated row (migration target) for an old (migration source):\n"
        f"{body_lines}\n"
        f"    The answer is a migration target {assign_text}.\n"
    )
    try:
        results, _, _ = prove_source(proof_source)
    except EnglishError:
        raise MigrationError("System 3 could not prove a migration mapping; the upgrade is refused.") from None
    if len(results) != expected_results or any(result.status != "holds" for result in results):
        raise MigrationError("System 3 could not prove a field-copy mapping; the upgrade is refused.")
    return tuple(
        [(f'"{source}" -> "{target}" ({old_types[source]})', "holds") for source, target in mapping_lines]
        + [(f'"{source}" -> "{target}" (default {literal.english})', "holds") for source, target, literal in opt_default_lines]
        + [(f'default "{target}" = {literal.english}', "holds") for target, literal in default_lines]
        + [(f'calculated "{target}" as {expression}', "holds") for target, expression in calc_lines]
        + [(f'conditional "{item.target}"', "holds") for item in cond_calcs]
        + [(f'total "{item.target}" conserved from "{item.source}"', "holds") for item in total_conservations]
    )


def parse_upgrade(source: str) -> Upgrade:
    try:
        return _parse_upgrade(source)
    except MigrationError as error:
        raise MigrationError(error.message, getattr(error, "line", None)) from None


def _parse_upgrade(source: str) -> Upgrade:
    lines = source.splitlines()
    if len(lines) < 5:
        raise MigrationError("An upgrade is incomplete.")
    header = _HEADER.fullmatch(lines[0])
    previous = re.fullmatch(r"  Previously, an? ([a-z][a-z0-9 _-]*) had (.+)\.", lines[1], re.I)
    current = re.fullmatch(r"  Now, an? ([a-z][a-z0-9 _-]*) has (.+)\.", lines[2], re.I)
    if not header or not previous or not current:
        raise MigrationError("An upgrade needs a pinned version and explicit old and new schemas.")
    entity = header.group(1).casefold()
    if previous.group(1).casefold() != entity or current.group(1).casefold() != entity:
        raise MigrationError("The upgrade and both schema declarations must name the same entity.")
    old_fields, new_fields = _fields(previous.group(2)), _fields(current.group(2))
    old_schema = _schema_sentence("Previously", entity, old_fields)
    if header.group(4) != schema_pin(old_schema):
        raise MigrationError("The upgrade pin does not match its declared old schema.")
    if header.group(2) == header.group(3):
        raise MigrationError("An upgrade must change the schema version.")

    old_types = {field.name: field.kind for field in old_fields}
    new_types = {field.name: field.kind for field in new_fields}

    mapping_lines = []
    opt_default_lines = []
    default_lines = []
    calc_lines = []
    cond_calcs = []

    invariant_lines = []
    lift_invariants = []
    calc_invariants = []
    default_empty_invariants = []
    opt_present_invariants = []
    cond_invariants = []
    total_conservations = []

    mode = "mapping"
    for line in lines[3:]:
        if not line:
            continue
        copy = _COPY.fullmatch(line)
        copy_default = _COPY_DEFAULT.fullmatch(line)
        default_match = _DEFAULT.fullmatch(line)
        cond_calc = _COND_CALC.fullmatch(line)
        calc = _CALCULATE.fullmatch(line)
        total_inv = _TOTAL_INVARIANT.fullmatch(line)
        invariant = _INVARIANT.fullmatch(line)
        default_empty = _DEFAULT_EMPTY_INVARIANT.fullmatch(line)
        lift_invariant = _LIFT_INVARIANT.fullmatch(line)
        opt_present = _OPT_DEFAULT_PRESENT_INV.fullmatch(line)
        cond_inv = _COND_INVARIANT.fullmatch(line)
        calc_invariant = _CALC_INVARIANT.fullmatch(line)

        if copy and mode == "mapping":
            mapping_lines.append((copy.group(1).casefold(), copy.group(2).casefold()))
        elif copy_default and mode == "mapping":
            src = copy_default.group(1).casefold()
            dst = copy_default.group(2).casefold()
            if dst not in new_types:
                raise MigrationError(f'Unknown migrated field "{dst}".')
            opt_default_lines.append((src, dst, _parse_literal(copy_default.group(3), new_types[dst])))
        elif default_match and mode == "mapping":
            dst = default_match.group(1).casefold()
            if dst not in new_types:
                raise MigrationError(f'Unknown migrated field "{dst}".')
            default_lines.append((dst, _parse_literal(default_match.group(2), new_types[dst])))
        elif cond_calc and mode == "mapping":
            dst = cond_calc.group(1).casefold()
            if dst not in new_types:
                raise MigrationError(f'Unknown migrated field "{dst}".')
            cond_calcs.append(_ConditionalCalc(
                dst,
                _parse_condition(cond_calc.group(3), old_fields),
                cond_calc.group(2).strip(),
                cond_calc.group(4).strip(),
            ))
        elif calc and mode == "mapping":
            calc_lines.append((calc.group(1).casefold(), calc.group(2)))
        elif total_inv:
            mode = "invariant"
            dst = total_inv.group(1).casefold()
            src = total_inv.group(2).casefold()
            factor = Fraction(total_inv.group(3)) if total_inv.group(3) else Fraction(1)
            if src not in old_types or dst not in new_types:
                raise MigrationError("Total conservation invariants must name declared previous and migrated fields.")
            if old_types[src] not in ("number", "money") or new_types[dst] not in ("number", "money"):
                raise MigrationError("Total conservation invariants apply only to number or money fields.")
            if old_types[src] != new_types[dst]:
                raise MigrationError("Total conservation invariants require matching field types.")
            total_conservations.append(_TotalConservation(src, dst, factor))
        elif invariant:
            mode = "invariant"
            dst = invariant.group(1).casefold()
            src = invariant.group(2).casefold()
            if dst in {target for target, _ in calc_lines}:
                calc_invariants.append((dst, f'the previous "{src}"'))
            else:
                invariant_lines.append((src, dst))
        elif default_empty:
            mode = "invariant"
            default_empty_invariants.append(default_empty.group(1).casefold())
        elif lift_invariant:
            mode = "invariant"
            present = bool(lift_invariant.group(2))
            at_least = bool(lift_invariant.group(4))
            count = int(lift_invariant.group(5))
            if count != (1 if present else 0) or (at_least and not present):
                raise MigrationError("An optional-to-list lift needs one item when present and no items when absent.")
            lift_invariants.append((
                lift_invariant.group(1).casefold(),
                lift_invariant.group(3).casefold(),
                present,
                at_least,
            ))
        elif opt_present:
            mode = "invariant"
            if opt_present.group(1).casefold() != opt_present.group(3).casefold():
                raise MigrationError("Optional-to-required presence invariant must preserve the same previous field.")
            opt_present_invariants.append((opt_present.group(1).casefold(), opt_present.group(2).casefold()))
        elif cond_inv:
            mode = "invariant"
            dst = cond_inv.group(2).casefold()
            if dst not in new_types:
                raise MigrationError(f'Unknown migrated field "{dst}".')
            cond_invariants.append((
                _parse_condition(cond_inv.group(1), old_fields),
                dst,
                cond_inv.group(3).strip(),
            ))
        elif calc_invariant:
            mode = "invariant"
            calc_invariants.append((calc_invariant.group(1).casefold(), calc_invariant.group(2).strip()))
        else:
            raise MigrationError("Only pure field copies with explicit end-state invariants are supported.")

    mapping_targets = [target for _, target in mapping_lines]
    opt_targets = [target for _, target, _ in opt_default_lines]
    default_targets = [target for target, _ in default_lines]
    calc_targets = [target for target, _ in calc_lines]
    cond_targets = [item.target for item in cond_calcs]
    all_targets = mapping_targets + opt_targets + default_targets + calc_targets + cond_targets

    retained_sources = [source for source, _ in mapping_lines] + [source for source, _, _ in opt_default_lines]
    if (not retained_sources
            or len(set(all_targets)) != len(all_targets)
            or len(set(retained_sources)) != len(retained_sources)
            or set(all_targets) != set(new_types)
            or set(retained_sources) != set(old_types)):
        raise MigrationError("Every old field must be retained by one copy, and every new field needs one copy or calculation.")

    def is_lift(source, target):
        old_kind, new_kind = old_types.get(source), new_types.get(target)
        return (old_kind is not None and new_kind is not None and old_kind.endswith(", if any")
                and new_kind.startswith("list of ")
                and new_kind == _list_kind_for(old_kind.removesuffix(", if any")))

    if any(old_types.get(source) != new_types.get(target) and not is_lift(source, target)
           for source, target in mapping_lines):
        raise MigrationError("A copied field must keep its declared type, unless it is a proved optional-to-list lift.")

    for source, target, _ in opt_default_lines:
        old_kind, new_kind = old_types.get(source), new_types.get(target)
        if not old_kind or not old_kind.endswith(", if any") or old_kind.removesuffix(", if any") != new_kind:
            raise MigrationError("Optional-to-required copies require an optional source field and its matching non-optional target type.")

    lift_targets = {target for _, target, _, _ in lift_invariants}
    copied_targets = {target for _, target in invariant_lines}
    calc_inv_map = {}
    for target, expr in calc_invariants:
        if target in calc_inv_map:
            raise MigrationError(f'Duplicate end-state invariant for "{target}".')
        calc_inv_map[target] = expr

    default_scalar_targets = {t for t, lit in default_lines if not new_types[t].startswith("list of ")}
    default_list_targets = {t for t, lit in default_lines if new_types[t].startswith("list of ")}

    if set(default_empty_invariants) != default_list_targets or len(default_empty_invariants) != len(default_list_targets):
        raise MigrationError("Every empty-list default field needs a matching 0-items end-state invariant.")

    for target, literal in default_lines:
        if target in default_scalar_targets:
            if target not in calc_inv_map or _parse_literal(calc_inv_map[target], new_types[target]).value != literal.value:
                raise MigrationError(f'Default field "{target}" needs a matching end-state value invariant.')

    for target, expression in calc_lines:
        if new_types.get(target) not in ("number", "money"):
            raise MigrationError("Calculated fields must have the number or money type.")
        _calculation(expression, old_fields, new_types[target])
        if calc_inv_map.get(target) != expression:
            raise MigrationError("A calculation needs an identical end-state arithmetic invariant.")

    if set(calc_inv_map) != (set(calc_targets) | default_scalar_targets):
        raise MigrationError("Every calculated or default field needs one matching end-state invariant.")

    opt_present_map = {}
    for src, dst in opt_present_invariants:
        if dst in opt_present_map:
            raise MigrationError(f'Duplicate presence invariant for "{dst}".')
        opt_present_map[dst] = src

    opt_absent_targets = set()
    filtered_cond_invariants = []
    for cond, target, expr_raw in cond_invariants:
        if target in opt_targets:
            expected_src = next(src for src, dst, _ in opt_default_lines if dst == target)
            expected_lit = next(lit for _, dst, lit in opt_default_lines if dst == target)
            if (cond.field == expected_src and cond.operator == "==" and cond.rhs_field is None
                    and cond.rhs_english == "nothing"
                    and _parse_literal(expr_raw, new_types[target]).value == expected_lit.value):
                opt_absent_targets.add(target)
                continue
            raise MigrationError(f'Absent-branch invariant for "{target}" must match its declared default value.')
        if target not in cond_targets:
            raise MigrationError(f'Conditional invariant names "{target}", which has no conditional calculation.')
        filtered_cond_invariants.append((cond, target, expr_raw))

    if set(opt_present_map) != set(opt_targets) or opt_absent_targets != set(opt_targets):
        raise MigrationError("Every optional-to-required copy needs both present and absent end-state invariants.")
    for src, dst, _ in opt_default_lines:
        if opt_present_map.get(dst) != src:
            raise MigrationError(f'Presence invariant for "{dst}" must match its source field "{src}".')

    for cond_calc in cond_calcs:
        matching_invs = [item for item in filtered_cond_invariants if item[1] == cond_calc.target]
        if len(matching_invs) < 2:
            raise MigrationError(f'Conditional calculation for "{cond_calc.target}" needs end-state invariants for both branches.')

    plain_mapping_targets = {target for source, target in mapping_lines if not is_lift(source, target)}
    if (len(invariant_lines) != len(copied_targets)
            or copied_targets != plain_mapping_targets
            or lift_targets != (set(mapping_targets) - plain_mapping_targets)):
        raise MigrationError("Every copied field needs the matching end-state invariant.")
    if any(old_types.get(source) != new_types.get(target) for source, target in invariant_lines):
        raise MigrationError("An invariant must compare fields of the same declared type.")
    if any(not is_lift(source, target) for source, target, _, _ in lift_invariants):
        raise MigrationError("Presence-branch invariants are only valid for an optional scalar to matching list lift.")
    if any(target in copied_targets for _, target, _, _ in lift_invariants):
        raise MigrationError("A migrated field cannot have both copy and lift invariants.")

    lift_branches = {}
    for source, target, present, _ in lift_invariants:
        if lift_branches.setdefault(target, (source, set()))[0] != source:
            raise MigrationError("Both lift branches must name the same previous field.")
        lift_branches[target][1].add(present)
    if any(branches != {True, False} for _, branches in lift_branches.values()):
        raise MigrationError("Every optional-to-list lift needs present and absent branch invariants.")
    if any(not is_lift(source, target) for source, target in mapping_lines if target in lift_targets):
        raise MigrationError("A lift invariant must match its field mapping.")

    proof = _prove_mapping(
        mapping_lines,
        invariant_lines,
        lift_invariants,
        calc_lines,
        default_lines,
        opt_default_lines,
        cond_calcs,
        filtered_cond_invariants,
        total_conservations,
        old_fields,
        new_fields,
    )
    return Upgrade(
        entity,
        header.group(2),
        header.group(3),
        old_fields,
        new_fields,
        header.group(4),
        tuple(mapping_lines),
        proof,
        tuple(calc_lines),
        tuple(default_lines),
        tuple(opt_default_lines),
        tuple(cond_calcs),
        tuple(total_conservations),
    )


def extract_upgrades(source: str):
    marker = re.compile(r"(?m)^Upgrade [^\n]*:\n(?:[ \t].*\n?)*")
    upgrades = []
    while True:
        match = marker.search(source)
        if match is None:
            break
        line = source.count("\n", 0, match.start()) + 1
        try:
            upgrades.append(parse_upgrade(match.group(0).rstrip("\n")))
        except MigrationError as error:
            raise MigrationError(error.message, line) from None
        erased = "".join("\n" if char == "\n" else " " for char in match.group(0))
        source = source[:match.start()] + erased + source[match.end():]
    return source, tuple(upgrades)
