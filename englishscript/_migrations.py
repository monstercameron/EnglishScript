from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import hashlib
import math
import re
import ast

from .lexer import EnglishError


_HEADER = re.compile(r'^Upgrade ([a-z][a-z0-9 _-]*) from version ([0-9]+(?:\.[0-9]+)*) to version ([0-9]+(?:\.[0-9]+)*) pinned "(sha256:[0-9a-f]{64})":$', re.I)
_FIELD = re.compile(r'^([a-z][a-z0-9 _-]*) \((text|number|yes or no|text, if any|number, if any|yes or no, if any|list of text|list of numbers)\)$', re.I)
_COPY = re.compile(r'^  Copy the previous "([^"]+)" to the migrated "([^"]+)"\.$', re.I)
_CALCULATE = re.compile(r'^  Calculate the migrated "([^"]+)" as (.+)\.$', re.I)
_INVARIANT = re.compile(r'^  By the end, the migrated "([^"]+)" is the previous "([^"]+)"\.$', re.I)
_CALC_INVARIANT = re.compile(r'^  By the end, the migrated "([^"]+)" is (.+)\.$', re.I)
_LIFT_INVARIANT = re.compile(r'^  By the end, if the previous "([^"]+)" is (not )?nothing, the migrated "([^"]+)" has ([01]) items?\.$', re.I)
class MigrationError(EnglishError, ValueError):
    def __init__(self, message, line=None):
        self.line_number = line if isinstance(line, int) else None
        if self.line_number is not None:
            message = f"{message.rstrip('.')} (upgrade starts at line {self.line_number})."
            line = None
        EnglishError.__init__(self, message, line=line)


def migrate_program(program, dataset, to_version=None):
    """Apply the one compiled upgrade matching a Dataset and optional destination version."""
    if not isinstance(dataset, Dataset):
        raise MigrationError("Migration input must be a Dataset with an entity, version, schema pin, and records.")
    if (not isinstance(dataset.entity, str) or not isinstance(dataset.version, str)
            or not isinstance(dataset.schema_pin, str) or not isinstance(dataset.records, (tuple, list))):
        raise MigrationError("The Dataset needs text entity/version/schema pin fields and a sequence of records.")
    if to_version is not None and not isinstance(to_version, str):
        raise MigrationError("The destination version must be text.")
    migrations = getattr(program.compiler, "migrations_by_unit", {})
    matches = [upgrade for upgrades in migrations.values() for upgrade in upgrades
               if upgrade.entity == dataset.entity.casefold()
               and upgrade.from_version == dataset.version
               and (to_version is None or upgrade.to_version == to_version)]
    if not matches:
        target = f" to version {to_version}" if to_version is not None else ""
        raise MigrationError(f"No compiled migration matches {dataset.entity} version {dataset.version}{target}.")
    if len(matches) != 1:
        raise MigrationError("More than one compiled migration matches this entity and version; specify an unambiguous target version.")
    return matches[0].apply(dataset)


def schema_pin(schema_sentence: str) -> str:
    normalized = " ".join(schema_sentence.split()).casefold()
    normalized = re.sub(r"^(?:previously|now),\s*", "", normalized)
    normalized = re.sub(r"^(a\s+.+?)\s+(?:had|has)\s+", r"\1 fields ", normalized)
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
                migrated[target] = ([] if value is None else [value]) if (
                    old_kind.endswith(", if any") and new_kind.startswith("list of ")) else value
            for target, expression in self.calculations:
                migrated[target] = _evaluate_calculation(expression, record, self.old_fields)
            if set(migrated) != set(new_types) or any(not _has_type(migrated[name], kind) for name, kind in new_types.items()):
                raise MigrationError(f"Record {index + 1} does not satisfy the new schema.")
            completed.append(migrated)
        return Dataset(self.entity, self.to_version, schema_pin(_schema_sentence("Now", self.entity, self.new_fields)),
                       tuple(completed))


def _has_type(value, kind):
    if kind.endswith(", if any"):
        return value is None or _has_type(value, kind.removesuffix(", if any"))
    if kind.startswith("list of "):
        item_kind = kind[8:]
        if item_kind == "numbers":
            item_kind = "number"
        return isinstance(value, list) and all(_has_type(item, item_kind) for item in value)
    if kind == "text":
        return isinstance(value, str)
    if kind == "number":
        return (isinstance(value, (int, float, Fraction)) and not isinstance(value, bool)
                and (not isinstance(value, float) or math.isfinite(value)))
    return isinstance(value, bool)


def _calculation(expression, old_fields):
    if len(expression) > 512:
        raise MigrationError("A calculation is too long.")
    fields = {field.name: field for field in old_fields}
    python_expression = expression
    allowed_names = set()
    unreferenced = expression
    for field in re.findall(r'the previous "([^"]+)"', expression, re.I):
        key = field.casefold()
        if key not in fields or fields[key].kind != "number":
            raise MigrationError("Calculations may read only declared previous number fields.")
        name = f'old_{list(fields).index(key)}'
        allowed_names.add(name)
        unreferenced = re.sub(rf'the previous "{re.escape(field)}"', '', unreferenced, flags=re.I)
        python_expression = re.sub(
            rf'the previous "{re.escape(field)}"', name,
            python_expression, flags=re.I)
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
            check(node.body)
        elif isinstance(node, ast.Constant):
            if (isinstance(node.value, bool) or not isinstance(node.value, (int, float))
                    or isinstance(node.value, float) and not math.isfinite(node.value)):
                raise MigrationError("A calculation may contain only number literals.")
        elif isinstance(node, ast.Name):
            if node.id not in allowed_names:
                raise MigrationError("A calculation may read only declared previous number fields.")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            check(node.left)
            check(node.right)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            check(node.operand)
        else:
            raise MigrationError("A calculation supports only pure arithmetic.")
    node_count = 0
    check(tree)
    return python_expression, tree


def _evaluate_calculation(expression, record, old_fields):
    python_expression, tree = _calculation(expression, old_fields)
    slots = {f"old_{index}": record[field.name] for index, field in enumerate(old_fields)}
    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant):
            return Fraction(str(node.value))
        if isinstance(node, ast.Name):
            value = slots[node.id]
            return Fraction(str(value)) if isinstance(value, float) else Fraction(value)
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


def _prove_mapping(mapping_lines, invariant_lines, lift_invariants, calc_lines, old_fields, new_fields):
    from . import prove_source
    old_types = {field.name: field.kind for field in old_fields}
    old_symbols = {field.name: f"slot{index}" for index, field in enumerate(old_fields, 1)}
    new_symbols = {field.name: f"result{index}" for index, field in enumerate(new_fields, 1)}
    source_fields = " and ".join(
        f"a {old_symbols[field.name]} ({field.kind})" for field in old_fields)
    target_fields = " and ".join(
        f"{'some' if field.kind.startswith('list of ') else 'a'} {new_symbols[field.name]} ({field.kind})"
        for field in new_fields)
    lift_pairs = {target: source for source, target, _ in lift_invariants}
    obligations = [
        f"    By the end, the answer's {new_symbols[target]} is the old's {old_symbols[source]}."
        for source, target in invariant_lines]
    preamble = []
    assignments = {}
    for target, expression in calc_lines:
        _calculation(expression, old_fields)
        english_expression = expression
        for index, field in enumerate(old_fields):
            english_expression = re.sub(
                rf'the previous "{re.escape(field.name)}"', f"the old's {old_symbols[field.name]}",
                english_expression, flags=re.I)
        assignments[target] = f"whose {new_symbols[target]} is {english_expression}"
        obligations.append(f"    By the end, the answer's {new_symbols[target]} is {english_expression}.")
    for index, (source, target) in enumerate(mapping_lines, 1):
        old_kind = old_types[source]
        new_kind = next(field.kind for field in new_fields if field.name == target)
        if old_kind.endswith(", if any") and new_kind.startswith("list of "):
            item_kind = old_kind.removesuffix(", if any")
            if new_kind != f"list of {item_kind if item_kind != 'number' else 'numbers'}":
                raise MigrationError("An optional scalar can only be lifted to a list of the same scalar type.")
            if lift_pairs.get(target) != source:
                raise MigrationError("An optional-to-list lift needs both presence-branch invariants.")
            list_name = f"migratedlist{index}"
            preamble.extend((
                f"    By the end, if the old's {old_symbols[source]} is not nothing, the number of items in the answer's {new_symbols[target]} is 1.",
                f"    By the end, if the old's {old_symbols[source]} is nothing, the number of items in the answer's {new_symbols[target]} is 0.",
                f"    Let {list_name} be an empty list of {item_kind if item_kind != 'number' else 'numbers'}.",
                f"    If the old's {old_symbols[source]} is not nothing:",
                f"        Add the old's {old_symbols[source]} to {list_name}.",
            ))
            assignments[target] = f"whose {new_symbols[target]} are {list_name}"
        else:
            assignments[target] = f"whose {new_symbols[target]} is the old's {old_symbols[source]}"
    obligations = "\n".join(obligations + preamble)
    assignments = " and ".join(assignments[target] for target in new_symbols)
    proof_source = (
        "EnglishScript 1.24.\n"
        f"A migration source is a record with {source_fields}.\n"
        f"A migration target is a record with {target_fields}.\n"
        "To work out the migrated row (migration target) for an old (migration source):\n"
        f"{obligations}\n"
        f"    The answer is a migration target {assignments}.\n")
    results, _, _ = prove_source(proof_source)
    expected_results = len(invariant_lines) + 2 * len(lift_pairs) + len(calc_lines)
    if len(results) != expected_results or any(result.status != "holds" for result in results):
        raise MigrationError("System 3 could not prove a field-copy mapping; the upgrade is refused.")
    return tuple(
        [(f'"{source}" -> "{target}" ({old_types[source]})', "holds")
         for source, target in mapping_lines]
        + [(f'calculated "{target}" as {expression}', "holds") for target, expression in calc_lines])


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
    previous = re.fullmatch(r"  Previously, a ([a-z][a-z0-9 _-]*) had (.+)\.", lines[1], re.I)
    current = re.fullmatch(r"  Now, a ([a-z][a-z0-9 _-]*) has (.+)\.", lines[2], re.I)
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
    mapping_lines = []
    invariant_lines = []
    lift_invariants = []
    calc_lines = []
    calc_invariants = []
    mode = "mapping"
    for line in lines[3:]:
        if not line:
            continue
        copy = _COPY.fullmatch(line)
        invariant = _INVARIANT.fullmatch(line)
        calc = _CALCULATE.fullmatch(line)
        calc_invariant = _CALC_INVARIANT.fullmatch(line)
        lift_invariant = _LIFT_INVARIANT.fullmatch(line)
        if copy and mode == "mapping":
            mapping_lines.append((copy.group(1).casefold(), copy.group(2).casefold()))
        elif calc and mode == "mapping":
            calc_lines.append((calc.group(1).casefold(), calc.group(2)))
        elif invariant:
            mode = "invariant"
            invariant_lines.append((invariant.group(2).casefold(), invariant.group(1).casefold()))
        elif calc_invariant:
            mode = "invariant"
            calc_invariants.append((calc_invariant.group(1).casefold(), calc_invariant.group(2)))
        elif lift_invariant:
            mode = "invariant"
            present = bool(lift_invariant.group(2))
            if int(lift_invariant.group(4)) != (1 if present else 0):
                raise MigrationError("An optional-to-list lift needs one item when present and no items when absent.")
            lift_invariants.append((lift_invariant.group(1).casefold(), lift_invariant.group(3).casefold(),
                                    present))
        else:
            raise MigrationError("Only pure field copies with explicit end-state invariants are supported.")
    old_types = {field.name: field.kind for field in old_fields}
    new_types = {field.name: field.kind for field in new_fields}
    mapping_targets = {target for _, target in mapping_lines}
    calc_targets = {target for target, _ in calc_lines}
    if (not mapping_lines or len({target for _, target in mapping_lines}) != len(mapping_lines)
            or len({source for source, _ in mapping_lines}) != len(mapping_lines)
            or mapping_targets & calc_targets or len(calc_targets) != len(calc_lines)
            or mapping_targets | calc_targets != set(new_types)
            or {source for source, _ in mapping_lines} != set(old_types)):
        raise MigrationError("Every old field must be retained by one copy, and every new field needs one copy or calculation.")
    def is_lift(source, target):
        old_kind, new_kind = old_types.get(source), new_types.get(target)
        return (old_kind is not None and new_kind is not None and old_kind.endswith(", if any")
                and new_kind.startswith("list of ")
                and new_kind == f"list of {old_kind.removesuffix(', if any') if old_kind.removesuffix(', if any') != 'number' else 'numbers'}")

    if any(old_types.get(source) != new_types.get(target) and not is_lift(source, target)
           for source, target in mapping_lines):
        raise MigrationError("A copied field must keep its declared type, unless it is a proved optional-to-list lift.")
    lift_targets = {target for _, target, _ in lift_invariants}
    copied_targets = {target for _, target in invariant_lines}
    if (len(invariant_lines) != len(copied_targets)
            or len(calc_invariants) != len(calc_lines)
            or {target for target, _ in calc_invariants} != calc_targets
            or len(copied_targets) + len(lift_targets) + len(calc_targets) != len(new_types)
            or copied_targets & lift_targets
            or (copied_targets | lift_targets | calc_targets) != set(new_types)
            or {source for source, _ in invariant_lines} | {source for source, _, _ in lift_invariants} != set(old_types)):
        raise MigrationError("Every copied field needs the matching end-state invariant.")
    if any(old_types.get(source) != new_types.get(target) for source, target in invariant_lines):
        raise MigrationError("An invariant must compare fields of the same declared type.")
    if any(not is_lift(source, target) for source, target, _ in lift_invariants):
        raise MigrationError("Presence-branch invariants are only valid for an optional scalar to matching list lift.")
    if any(target in copied_targets for _, target, _ in lift_invariants):
        raise MigrationError("A migrated field cannot have both copy and lift invariants.")
    if any(new_types.get(target) != "number" for target, _ in calc_lines):
        raise MigrationError("Calculated fields must have the number type.")
    for _, expression in calc_lines:
        _calculation(expression, old_fields)
    invariant_calcs = {target: expression for target, expression in calc_invariants}
    if any(invariant_calcs[target] != expression for target, expression in calc_lines):
        raise MigrationError("A calculation needs an identical end-state arithmetic invariant.")
    lift_branches = {}
    for source, target, present in lift_invariants:
        if lift_branches.setdefault(target, (source, set()))[0] != source:
            raise MigrationError("Both lift branches must name the same previous field.")
        lift_branches[target][1].add(present)
    if any(branches != {True, False} for _, branches in lift_branches.values()):
        raise MigrationError("Every optional-to-list lift needs present and absent branch invariants.")
    if any(not is_lift(source, target) for source, target in mapping_lines if target in lift_targets):
        raise MigrationError("A lift invariant must match its field mapping.")
    proof = _prove_mapping(mapping_lines, invariant_lines, lift_invariants, calc_lines, old_fields, new_fields)
    return Upgrade(entity, header.group(2), header.group(3), old_fields, new_fields, header.group(4),
                   tuple(mapping_lines), proof, tuple(calc_lines))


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
