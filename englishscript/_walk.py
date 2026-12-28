from __future__ import annotations

from dataclasses import fields, is_dataclass

from . import prover


EXPRESSIONS = tuple(getattr(prover, name) for name in """
    SConst SVar SField SAdj SOldVar SOldField SAnswer SBin SNeg SAbs SMinMax SWhether SOrElse SCmp SIntervalRange
    SIntervalCondition SBetween SIn SBool SNot SIsNone SIsKind SWorkout SUnknown SMethodOrigin SHasOrigin SRowOf
    SReadAs SRecord SRecordCopy STagged SCond SRound SMustSucceed SCollLen SCollFirst SListLit SSetLit SMapLit SInColl
    SMapGet SStrLen SAllowanceAmount STextTest SStrTrim SStrSlice SStrFirstLast SStrConcat SIsWhole SAttributedValue
    SKnowledgeValue SKnowledgeCheck SQuant SFilter SOrdered SIsOrdered SThingGroup SEachValue
""".split())


def is_node(value):
    name = type(value).__name__
    return name[:1] == "S" and name[1:2].isupper() and is_dataclass(value)


def walk(value, visit):
    if is_node(value):
        visit(value)
        for field in fields(value):
            walk(getattr(value, field.name), visit)
    elif isinstance(value, dict):
        for item in value.values():
            walk(item, visit)
    elif isinstance(value, (tuple, list, set, frozenset)):
        for item in value:
            walk(item, visit)


def identity(value):
    if is_node(value):
        return (type(value), *(identity(getattr(value, field.name)) for field in fields(value) if field.compare))
    if isinstance(value, (tuple, list)):
        return tuple(identity(item) for item in value)
    try:
        hash(value)
    except TypeError:
        return id(value)
    return value


def walk_statements(steps, visit):
    walk(steps, lambda node: None if isinstance(node, EXPRESSIONS) else visit(node))
