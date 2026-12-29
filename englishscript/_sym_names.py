"""What each step and value of a proof holds, so that a body can be proved under other names.

Every field of every node says what it is:
- `part`: nodes, or tuples that may hold nodes, and plain words.
- `name`: the slot of a variable. `names`: a tuple of them.
- `aim`: what a sentence changes: a slot, ("var", slot, ...), ("field", node, ...) or a node.
- `first`: tuples that begin with a slot, as in ((slot, type), ...).
- `shut`: something that holds names in a form that can't be followed here.
- `data`: never the name of a variable.

A node or a field that says nothing can't be followed: the whole step is then one that the proof can't tell about."""
from __future__ import annotations

import copy
from dataclasses import fields, is_dataclass


def _holds(part="", name="", names="", aim="", first="", shut="", data=""):
    said = dict(part=part, name=name, names=names, aim=aim, first=first, shut=shut, data=data)
    return {field: how for how, listed in said.items() for field in listed.split()}


NODES = {
    "SAbs": _holds(part="inner", data="type_"),
    "SAdj": _holds(part="target", data="adj kind"),
    "SAllowanceAmount": _holds(data="label limit capped_by"),
    "SAnswer": _holds(data="type_"),
    "SAsk": _holds(name="slot", part="where_sym", data="name source type_ line prompt cset optional tool_procs origin"),
    "SAssign": _holds(aim="target", part="expr", data="target_kind prop line thing_kind name val_type expr_text "
                                                     "lifecycle_spec origin"),
    "SAtomic": _holds(part="body", data="line"),
    "SAttributedClaim": _holds(part="speaker subject value", data="member_kind member line"),
    "SAttributedValue": _holds(part="speaker subject", data="member_kind member type_ present"),
    "SAugAssign": _holds(aim="target", part="expr", data="op target_kind prop line thing_kind"),
    "SBetween": _holds(part="val lo hi"),
    "SBin": _holds(part="left right", data="op type_"),
    "SBool": _holds(part="parts", data="op"),
    "SCall": _holds(part="args", name="ret_slot", aim="ret_target", data="proc line ret_name ret_type"),
    "SCmp": _holds(part="left right", data="op"),
    "SCollFirst": _holds(part="target", data="item_type line"),
    "SCollLen": _holds(part="target"),
    "SCollUpdate": _holds(part="target arg1 arg2", data="op type_ line"),
    "SCompareResult": _holds(part="left right", name="target_slot", data="target_type"),
    "SCond": _holds(part="cond then_expr else_expr", data="type_"),
    "SConsider": _holds(part="branches score_expr provided_cond none_body", data="has_none line"),
    "SConst": _holds(data="value type_"),
    "SConvert": _holds(part="amount rate", data="target_type line"),
    "SCreate": _holds(part="fields", name="slot", data="kind thing_key adjs line display var_name"),
    "SDetached": _holds(part="steps", data="line"),
    "SDrawChance": _holds(name="ret_slot", aim="ret_target", data="ret_name line ret_type"),
    "SDrawInt": _holds(part="lo hi", name="ret_slot", aim="ret_target", data="ret_name line ret_type"),
    "SEachValue": _holds(part="source cond body", name="var_slot", data="form type_ item_type line"),
    "SExtract": _holds(name="slot", part="source", data="name result_type fields line"),
    "SFail": _holds(part="message", data="kind line"),
    "SField": _holds(part="target", data="prop type_"),
    "SFilter": _holds(part="source cond", name="var_slot", data="type_ line"),
    "SFind": _holds(first="vars", part="constraints none_body", data="has_none line certain"),
    "SHasOrigin": _holds(name="slot", data="origin"),
    "SIf": _holds(part="branches else_steps", data="line"),
    "SIn": _holds(part="val options"),
    "SInColl": _holds(part="needle container"),
    "SIndirectCall": _holds(part="args", name="ret_slot", aim="ret_target",
                            data="label pure line ret_name ret_type"),
    "SIntervalCondition": _holds(part="value threshold", data="mode op line"),
    "SIntervalRange": _holds(part="low high", data="type_ line"),
    "SIsKind": _holds(part="target", data="kind"),
    "SIsNone": _holds(part="target"),
    "SIsOrdered": _holds(part="target", data="keys"),
    "SIsPermutation": _holds(part="left right"),
    "SIsWhole": _holds(part="target"),
    "SItemAt": _holds(part="target index", data="item_type line"),
    "SJudge": _holds(name="slot lslot", part="question_expr subject_expr",
                     data="name lname question_text subject_text cset scale line may_abstain canonical_choices"),
    "SJudgeScope": _holds(part="steps"),
    "SKnowledgeCheck": _holds(part="value expected", data="wanted assumption negated"),
    "SKnowledgeValue": _holds(part="value", data="tag ttl"),
    "SListLit": _holds(part="items", data="type_"),
    "SLoop": _holds(part="cond invariant body count_expr inv_clauses decreases_exprs source", name="item_slot",
                    data="kind inv_line line loop_id"),
    "SLoopCtrl": _holds(data="kind loop_id line"),
    "SMapGet": _holds(part="mapping key", data="val_type"),
    "SMapLit": _holds(data="type_"),
    "SMayFail": _holds(data="reason line"),
    "SMaybeField": _holds(part="target", data="prop type_"),
    "SMethodOrigin": _holds(name="copied", part="parts", data="origins optional"),
    "SMinMax": _holds(part="left right", data="op type_"),
    "SMustSucceed": _holds(part="inner", data="type_ line"),
    "SMutate": _holds(aim="target", part="exprs", data="kind prop thing_kind line"),
    "SNeg": _holds(part="inner", data="type_"),
    "SNoop": _holds(part="exprs", data="line"),
    "SNot": _holds(part="inner"),
    "SOldField": _holds(part="target", data="prop type_"),
    "SOldVar": _holds(name="slot", data="name type_"),
    "SOpaque": _holds(part="exprs loop", data="reason line"),
    "SOrElse": _holds(part="left right", data="type_"),
    "SOrdered": _holds(part="source", data="type_ keys"),
    "SOutput": _holds(part="exprs", data="line value_type to_error"),
    "SPaired": _holds(part="steps"),
    "SPanelCountInputs": _holds(names="slots", data="labels perspective_count mandatory_vote_count judge_count line"),
    "SPatchApply": _holds(shut="changes", data="patch_id world_id inverse conflict_checked atomic authority_key "
                                               "failure_kind line"),
    "SPatchValue": _holds(name="slot before_snapshot_slot", shut="changes",
                          data="patch_id source_world_id immutable line before_snapshot_id"),
    "SPatchWorldSame": _holds(name="snapshot_slot", data="world_id line"),
    "SPause": _holds(part="exprs length until", data="reason line"),
    "SPick": _holds(part="source", name="ret_slot", aim="ret_target", data="item_type ret_name line ret_type"),
    "SPositions": _holds(part="low high body", name="var_slot", data="quant low_included high_included label line"),
    "SPromise": _holds(part="cond", data="line text assumptions"),
    "SProposalFallback": _holds(name="slot", data="line unreadable"),
    "SProposalReadable": _holds(name="slot", data="line"),
    "SQuant": _holds(part="coll_sym body_cond eq_expr", name="var_slot",
                     data="quant domain kind_name prop adjs eq_prop line"),
    "SQuantifiedPair": _holds(part="coll_sym body_cond", name="left_slot right_slot", data="line"),
    "SRace": _holds(part="steps", data="line"),
    "SRank": _holds(part="exprs loop source", name="target_slot", data="reason line target_type"),
    "SReadAs": _holds(part="inner", data="type_"),
    "SRealCall": _holds(part="inner", data="name type_"),
    "SRealRound": _holds(part="inner", data="step how type_"),
    "SRecognize": _holds(name="slot likelihood_slot",
                         data="name result_type choices threshold margin multi_label line"),
    "SRecord": _holds(part="fields", data="kind"),
    "SRecordCopy": _holds(part="source updates", data="kind"),
    "SRefinementCheck": _holds(part="val_sym", data="ref_name sym_fn rule_text ref_desc expr_text line optional"),
    "SRemove": _holds(part="target", data="line"),
    "SReturn": _holds(part="expr", data="line is_stop"),
    "SRevisionAction": _holds(data="target revision line"),
    "SRevisionRead": _holds(data="target line"),
    "SRound": _holds(part="inner", data="how type_"),
    "SRowOf": _holds(part="keys", data="rows columns kind complete"),
    "SScaleAssess": _holds(name="slot", data="name low high question subject line"),
    "SSeedRandom": _holds(part="val", data="line"),
    "SSemanticFilter": _holds(part="source pure_conds", name="var_slot", data="type_ max_length judge_limit line"),
    "SSeq": _holds(part="steps"),
    "SSetAdj": _holds(part="target", data="adj value line"),
    "SSetLit": _holds(part="items", data="type_"),
    "SShuffle": _holds(aim="target", data="line"),
    "SSnapshotCapture": _holds(name="slot", data="world_id line"),
    "SSnapshotRead": _holds(name="slot", shut="atom", data="line"),
    "SSnapshotRestore": _holds(name="slot", data="world_id authority_key line"),
    "SStrConcat": _holds(part="parts"),
    "SStrFirstLast": _holds(part="count expr", data="which line"),
    "SStrLen": _holds(part="expr"),
    "SStrSlice": _holds(part="expr start end", data="line"),
    "SStrTrim": _holds(part="expr"),
    "SSuppose": _holds(part="body", name="return_slot", first="params", data="return_name return_type line"),
    "STagged": _holds(part="fields", data="choice_set variant"),
    "STemporalCheck": _holds(data="kind choice_set start goals max_steps line"),
    "STemporalOnce": _holds(data="kind choice_set trigger forbidden line"),
    "STextTest": _holds(part="left right", data="op"),
    "SThingGroup": _holds(data="type_"),
    "STry": _holds(part="body handlers always_steps retry_count_sym retry_wait_sym",
                   data="line caught_names implicit_failures"),
    "SUnderstood": _holds(name="slot", data="reason line required rules"),
    "SUndoStep": _holds(data="line step_name"),
    "SUnknown": _holds(part="nested", data="type_ reason"),
    "SVar": _holds(name="slot", data="name type_"),
    "SWhether": _holds(part="cond"),
    "SWordCount": _holds(part="expr"),
    "SWorkout": _holds(part="args", data="workout line"),
}


class Unnamed(Exception):
    """A node or a field that doesn't say what it holds."""


def renamed(node, roles):
    """`node` with each variable that `roles` names under its new name."""
    if isinstance(node, tuple):
        return tuple(renamed(each, roles) for each in node)
    if isinstance(node, (list, dict, set)):
        raise Unnamed(type(node).__name__)
    if not is_dataclass(node) or isinstance(node, type):
        return node
    said = NODES.get(type(node).__name__)
    if said is None:
        raise Unnamed(type(node).__name__)
    made = copy.copy(node)
    for field in fields(node):
        how = said.get(field.name)
        value = getattr(node, field.name)
        if how is None or (how == "shut" and value):
            raise Unnamed(f"{type(node).__name__}.{field.name}")
        if how == "part":
            value = renamed(value, roles)
        elif how == "name":
            value = roles.get(value, value)
        elif how == "names":
            value = tuple(roles.get(each, each) for each in value)
        elif how == "aim":
            value = _aimed(value, roles)
        elif how == "first" and value is not None:
            value = tuple((roles.get(each[0], each[0]), *renamed(tuple(each[1:]), roles)) for each in value)
        object.__setattr__(made, field.name, value)
    if type(node).__name__ in ("SVar", "SOldVar") and node.slot in roles:
        object.__setattr__(made, "name", made.slot)
    if "detail" in getattr(node, "__dict__", ()):
        object.__setattr__(made, "detail", {key: _detail(key, value, roles) for key, value in node.detail.items()})
    return made


def _aimed(value, roles):
    if isinstance(value, str):
        return roles.get(value, value)
    if isinstance(value, tuple) and value and value[0] == "var":
        return ("var", roles.get(value[1], value[1]), *value[2:])
    return renamed(value, roles)


def _detail(key, value, roles):
    """What a backend or a proof keeps beside a node: the nodes in it are renamed, and the slots it lists."""
    if key == "chosen":
        return tuple((roles.get(slot, slot), renamed(cond, roles)) for slot, cond in value)
    if key == "position":
        return roles.get(value, value)
    if isinstance(value, tuple):
        return tuple(_detail(None, each, roles) for each in value)
    if is_dataclass(value) and type(value).__name__ in NODES:
        return renamed(value, roles)
    return value
