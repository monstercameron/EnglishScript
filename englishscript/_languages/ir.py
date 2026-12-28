"""Language-agnostic typed syntax tree shared by all controlled front ends."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _calendar_date
import re
from typing import TypeAlias


_DECIMAL_RE = re.compile(r"^[0-9]+\.[0-9]+$")
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
LIST_PREFIX = "list:"
SET_PREFIX = "set:"
MAP_PREFIX = "map:"


def list_type(element_type: str) -> str:
    return LIST_PREFIX + element_type


def list_element_type(type_name: str) -> str | None:
    if type_name.startswith(LIST_PREFIX):
        return type_name[len(LIST_PREFIX):]
    return None


def set_type(element_type: str) -> str:
    return SET_PREFIX + element_type


def set_element_type(type_name: str) -> str | None:
    if type_name.startswith(SET_PREFIX):
        return type_name[len(SET_PREFIX):]
    return None


def map_type(key_type: str, value_type: str) -> str:
    return f"{MAP_PREFIX}{key_type}:{value_type}"


def map_key_value_types(type_name: str) -> tuple[str, str] | None:
    if not type_name.startswith(MAP_PREFIX):
        return None
    rest = type_name[len(MAP_PREFIX):]
    if ":" not in rest:
        return None
    key_t, val_t = rest.split(":", 1)
    return key_t, val_t


@dataclass(frozen=True)
class Integer:
    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
            raise ValueError("Integer requires a non-negative int; use Negate for negative values")


@dataclass(frozen=True)
class Decimal:
    value: str

    def __post_init__(self):
        if not isinstance(self.value, str) or not _DECIMAL_RE.match(self.value):
            raise ValueError("Decimal requires a non-negative decimal string like '1.5'; use Negate for negative values")


@dataclass(frozen=True)
class Money:
    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
            raise ValueError("Money requires non-negative integer cents; use Negate for negative amounts")


@dataclass(frozen=True)
class DateLiteral:
    value: str

    def __post_init__(self):
        if not isinstance(self.value, str) or not _DATE_RE.match(self.value):
            raise ValueError("DateLiteral requires an ISO date string YYYY-MM-DD")
        _calendar_date.fromisoformat(self.value)


@dataclass(frozen=True)
class BoolLiteral:
    value: bool

    def __post_init__(self):
        if not isinstance(self.value, bool):
            raise ValueError("BoolLiteral requires a bool")


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Template:
    parts: tuple[str | Expression, ...]

    def __post_init__(self):
        if not self.parts or not any(not isinstance(part, str) for part in self.parts):
            raise ValueError("Template requires at least one interpolated expression")


@dataclass(frozen=True)
class Name:
    value: str


@dataclass(frozen=True)
class Negate:
    operand: Expression


@dataclass(frozen=True)
class Arithmetic:
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class WorkOut:
    name: str
    argument: Expression
    extra_arguments: tuple[tuple[str, Expression], ...] = ()


@dataclass(frozen=True)
class FieldRead:
    instance: str
    property: str


@dataclass(frozen=True)
class RecordValue:
    record: str
    fields: tuple[tuple[str, Expression], ...]


@dataclass(frozen=True)
class ListLiteral:
    items: tuple[Expression, ...]

    def __post_init__(self):
        if not self.items:
            raise ValueError("ListLiteral requires at least one item; use EmptyList for an empty list")


@dataclass(frozen=True)
class EmptyList:
    element_type: str


@dataclass(frozen=True)
class SetLiteral:
    items: tuple[Expression, ...]

    def __post_init__(self):
        if not self.items:
            raise ValueError("SetLiteral requires at least one item; use EmptySet for an empty set")


@dataclass(frozen=True)
class EmptySet:
    element_type: str


@dataclass(frozen=True)
class EmptyMap:
    key_type: str
    value_type: str


@dataclass(frozen=True)
class ListLength:
    target: Expression


@dataclass(frozen=True)
class ListTotal:
    target: Expression


@dataclass(frozen=True)
class ListFirst:
    target: Expression
    fallback: Expression


@dataclass(frozen=True)
class ListLast:
    target: Expression
    fallback: Expression


@dataclass(frozen=True)
class ListItem:
    index: Expression
    target: Expression
    fallback: Expression


@dataclass(frozen=True)
class ListJoin:
    target: Expression
    separator: Expression


@dataclass(frozen=True)
class MapGet:
    key: Expression
    target: Expression
    fallback: Expression


@dataclass(frozen=True)
class MapLength:
    target: Expression


@dataclass(frozen=True)
class MapKeys:
    target: Expression


@dataclass(frozen=True)
class MapValues:
    target: Expression


@dataclass(frozen=True)
class CountKind:
    kind: str
    adjective: str | None = None


@dataclass(frozen=True)
class ProblemText:
    pass


@dataclass(frozen=True)
class AnswerRef:
    pass


@dataclass(frozen=True)
class PriorValue:
    target: Expression


Expression: TypeAlias = (
    Integer | Decimal | Money | DateLiteral | BoolLiteral | Text | Template | Name
    | Negate | Arithmetic | WorkOut | FieldRead | RecordValue | ListLiteral
    | EmptyList | SetLiteral | EmptySet | EmptyMap | ListLength | ListTotal
    | ListFirst | ListLast | ListItem | ListJoin | MapGet | MapLength | MapKeys
    | MapValues | CountKind | ProblemText | AnswerRef | PriorValue
)


@dataclass(frozen=True)
class Comparison:
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class Membership:
    item: Expression
    container: Expression
    negated: bool = False


@dataclass(frozen=True)
class HasAdjective:
    target: Expression
    adjective: str
    negated: bool = False


@dataclass(frozen=True)
class Logical:
    operator: str
    left: Condition
    right: Condition


Condition: TypeAlias = Comparison | Membership | HasAdjective | Logical


@dataclass(frozen=True)
class Let:
    name: str
    value: Expression
    type_name: str = "number"


@dataclass(frozen=True)
class SetVar:
    name: str
    value: Expression


@dataclass(frozen=True)
class SetField:
    instance: str
    property: str
    value: Expression


@dataclass(frozen=True)
class SetAdjective:
    target: Expression
    adjective: str
    negated: bool = False


@dataclass(frozen=True)
class ListAdd:
    item: Expression
    target: Expression


@dataclass(frozen=True)
class ListRemove:
    item: Expression
    target: Expression


@dataclass(frozen=True)
class ListSetItem:
    index: Expression
    target: Expression
    value: Expression


@dataclass(frozen=True)
class MapSetEntry:
    key: Expression
    target: Expression
    value: Expression


@dataclass(frozen=True)
class MapRemoveEntry:
    key: Expression
    target: Expression


@dataclass(frozen=True)
class Say:
    value: Expression


@dataclass(frozen=True)
class AssertEqual:
    left: Expression
    right: Expression


@dataclass(frozen=True)
class AssertCondition:
    condition: Condition


@dataclass(frozen=True)
class ExampleStmt:
    condition: Condition


@dataclass(frozen=True)
class NamedExample:
    title: Text
    body: tuple[Statement, ...]


@dataclass(frozen=True)
class ExpectValue:
    left: Expression
    right: Expression
    negated: bool = False


@dataclass(frozen=True)
class ExpectSaid:
    text: Expression
    contains: bool = False
    negated: bool = False


@dataclass(frozen=True)
class ExpectFailure:
    reason: Expression | None = None


@dataclass(frozen=True)
class Property:
    name: str
    type_name: str


@dataclass(frozen=True)
class KindDecl:
    name: str
    properties: tuple[Property, ...] = ()


@dataclass(frozen=True)
class RecordDecl:
    name: str
    properties: tuple[Property, ...]


@dataclass(frozen=True)
class AdjectiveStoredDecl:
    kind: str
    name: str


@dataclass(frozen=True)
class AdjectiveComputedDecl:
    kind: str
    name: str
    condition: Condition


@dataclass(frozen=True)
class InstanceDecl:
    kind: str
    name: str
    fields: tuple[tuple[str, Expression], ...]


@dataclass(frozen=True)
class KindRule:
    kind: str
    property: str
    relation: str
    bound: Expression
    always: bool = False


@dataclass(frozen=True)
class VerbPromise:
    kind: str
    condition: Condition | None = None


@dataclass(frozen=True)
class VerbRole:
    preposition: str | None
    name: str
    type_name: str


@dataclass(frozen=True)
class VerbDecl:
    name: str
    roles: tuple[VerbRole, ...]
    promises: tuple[VerbPromise, ...] = ()
    body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class VerbCall:
    name: str
    arguments: tuple[tuple[str | None, Expression], ...]


@dataclass(frozen=True)
class ReturnAnswer:
    value: Expression


@dataclass(frozen=True)
class WorkOutDecl:
    name: str
    parameter: str
    answer: Expression | None = None
    return_type: str = "number"
    parameter_type: str = "number"
    extra_roles: tuple[VerbRole, ...] = ()
    promises: tuple[VerbPromise, ...] = ()
    body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class WheneverStmt:
    subject_kind: str
    target_name: str | None
    trigger: str
    name: str
    body: tuple[Statement, ...]

    def __post_init__(self):
        if self.trigger not in ("becomes", "becomes_not", "changes"):
            raise ValueError(f"unsupported Whenever trigger: {self.trigger}")


@dataclass(frozen=True)
class ChapterShares:
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class UseChapter:
    name: str
    book: str | None = None


@dataclass(frozen=True)
class IfStmt:
    condition: Condition
    then_body: tuple[Statement, ...]
    else_body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class RepeatStmt:
    count: Expression
    body: tuple[Statement, ...]
    invariants: tuple[Condition, ...] = ()


@dataclass(frozen=True)
class WhileStmt:
    condition: Condition
    body: tuple[Statement, ...]
    invariants: tuple[Condition, ...] = ()


@dataclass(frozen=True)
class ForEach:
    kind: str
    body: tuple[Statement, ...]
    invariants: tuple[Condition, ...] = ()
    adjective: str | None = None


@dataclass(frozen=True)
class ForEachInList:
    item_name: str
    target: Expression
    body: tuple[Statement, ...]
    invariants: tuple[Condition, ...] = ()


@dataclass(frozen=True)
class TryStmt:
    try_body: tuple[Statement, ...]
    fail_body: tuple[Statement, ...]
    always_body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class FailStmt:
    reason: Expression


@dataclass(frozen=True)
class ControlStmt:
    kind: str

    def __post_init__(self):
        if self.kind not in ("stop", "stop_repeating", "skip_round"):
            raise ValueError(f"unsupported control statement: {self.kind}")


Statement: TypeAlias = (
    Let | SetVar | SetField | SetAdjective | ListAdd | ListRemove | ListSetItem
    | MapSetEntry | MapRemoveEntry | Say | AssertEqual | AssertCondition
    | ExampleStmt | KindDecl | RecordDecl | AdjectiveStoredDecl
    | AdjectiveComputedDecl | InstanceDecl | KindRule | VerbDecl | VerbCall
    | WorkOutDecl | ReturnAnswer | WheneverStmt | ChapterShares | UseChapter
    | IfStmt | RepeatStmt | WhileStmt | ForEach | ForEachInList | TryStmt
    | FailStmt | ControlStmt | NamedExample | ExpectValue | ExpectSaid | ExpectFailure
)


@dataclass(frozen=True)
class Program:
    statements: tuple[Statement, ...]
