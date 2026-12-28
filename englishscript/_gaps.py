from __future__ import annotations

from . import _inventory as inv
from ._settle import CHECK_LIMIT, Checker, Edit, Trial
from .compiler import article
from .prover import SCmp, SConst

_STOPPED = ("frozen", "closed", "cancelled", "canceled", "blocked", "locked", "suspended", "disabled", "inactive",
            "archived", "expired", "deleted")


def _verbs(inventory):
    return [action for action in inventory.actions if action.sort == "verb"]


def _kind_of(inventory, type_):
    name = inv.base_type(type_)
    return name if name in inventory.compiler.kinds else None


def _ancestors(inventory, kind):
    while kind in inventory.compiler.kinds:
        yield inventory.compiler.kinds[kind]
        kind = inventory.compiler.kinds[kind].parent


def _role(action, kind, inventory):
    for param in action.params:
        found = _kind_of(inventory, param.type)
        if found and any(record.name == kind for record in _ancestors(inventory, found)):
            return param.name
    return None


def _word(inventory, kind):
    record = inventory.compiler.kinds.get(kind)
    return record.word if record else kind


def rule_edit(inventory, kind, action, sentence):
    line = inventory.compiler.kinds[kind].line
    if line is None or line.library:
        return Edit("before", sentence, action.path, action.line)
    return Edit("after", sentence, inv.source_path(inventory.compiler, line), inv.number_of(line))


def _item(action, category, detail, question, answers):
    return {
        "key": f"{category}|{action.file}|{action.name}|{detail}",
        "category": category,
        "verb": action.name,
        "file": action.file,
        "line": action.line,
        "question": question,
        "evidence": "checked statically",
        "answers": answers,
    }


def _answer(means, *edits):
    return {"means": means, "edits": list(edits)}


def _choices(inventory, shape):
    return [choice for choice in getattr(inventory.compiler, "choices", ()) if choice.shape == shape]


def _even_when(inventory, action, *conditions):
    wanted = {condition.casefold() for condition in conditions}
    return any(choice.owner is action.shape and choice.condition.casefold() in wanted
               for choice in _choices(inventory, "even"))


def _may_be(inventory, kind, prop, shape):
    names = [record.name for record in _ancestors(inventory, kind)]
    return any(choice.kind in names and choice.prop == prop for choice in _choices(inventory, shape))


def _sign_items(inventory, action):
    compiler = inventory.compiler
    used, stated = inv.used_params(action), inv.constrained_params(action)
    for param in action.params:
        if not inv.is_numeric(compiler, param.type) or param.name not in used or param.name in stated:
            continue
        if inv.base_type(param.type) in getattr(compiler, "refinements", {}):
            continue
        floor = inv.zero(compiler, param.type)
        if _even_when(inventory, action, f"the {param.name} is at most {floor}", f"the {param.name} is less than {floor}"):
            continue
        yield _item(action, "may_be_negative", param.name,
                    f'May the {param.name} given to "{action.name}" be negative or zero?',
                    [_answer("No, it must be more than nothing.",
                             Edit("precondition", f"This verb works only when the {param.name} is more than {floor}.")),
                     _answer("Zero is fine but negative is not.",
                             Edit("precondition", f"This verb works only when the {param.name} is at least {floor}.")),
                     _answer("Yes, either is meant.",
                             Edit("precondition", f"This verb works even when the {param.name} is at most {floor}."))])


def _floor_items(inventory, action):
    compiler = inventory.compiler
    numeric_input = any(inv.is_numeric(compiler, p.type) and p.name in inv.used_params(action) for p in action.params)
    for write in sorted(action.direct):
        if write.scope != "field" or write.how not in ("decrease", "set"):
            continue
        record = compiler.kinds.get(write.kind)
        if record is None or (write.how == "set" and not numeric_input):
            continue
        type_ = next((r.fields[write.name] for r in _ancestors(inventory, write.kind) if write.name in r.fields), None)
        if not inv.is_numeric(compiler, type_) or inv.bounded_below(inventory, write.kind, write.name):
            continue
        floor = inv.zero(compiler, type_)
        if _may_be(inventory, write.kind, write.name, "below"):
            continue
        word = record.word
        role = _role(action, write.kind, inventory)
        owner = f"the {role}'s" if role else f"{article(word)}'s"
        rule = f"{article(word).capitalize()}'s {write.name} is never less than {floor}."
        yield _item(action, "may_go_below_zero", f"{write.kind}.{write.name}",
                    f'May {owner} {write.name} go below {floor}? "{action.name}" can lower it.',
                    [_answer("No, never.", rule_edit(inventory, write.kind, action, rule)),
                     _answer("Yes, that is meant.", rule_edit(
                         inventory, write.kind, action,
                         f"{article(word).capitalize()}'s {write.name} may be less than {floor}."))])


def _state_items(inventory, action):
    compiler = inventory.compiler
    adjectives, fields = inv.referenced_adjectives(action), inv.referenced_fields(action)
    changed_kinds = {w.kind for w in action.writes if w.scope in ("field", "adjective", "thing")}
    set_here = {w.name for w in action.direct if w.scope == "adjective"}
    written = {w.name for w in action.direct if w.scope == "field"}
    for param in action.params:
        kind = _kind_of(inventory, param.type)
        if kind is None or not any(record.name in changed_kinds for record in _ancestors(inventory, kind)):
            continue
        for record in _ancestors(inventory, kind):
            for adjective in record.adjectives.values():
                word = adjective.mark
                if not adjective.stored or adjective.name in adjectives or word in adjectives \
                        or adjective.name in set_here or word in set_here \
                        or _even_when(inventory, action, f"the {param.name} is {word}"):
                    continue
                yield _item(action, "used_in_any_state", f"{param.name}.{word}",
                            f'May "{action.name}" be used when the {param.name} is {word}?',
                            [_answer(f"No, not when it is {word}.",
                                     Edit("precondition", f"This verb works only when the {param.name} is not {word}.")),
                             _answer("Yes, even then.",
                                     Edit("precondition", f"This verb works even when the {param.name} is {word}."))])
            for name, type_ in record.fields.items():
                choices = compiler.choice_sets.get(inv.base_type(type_))
                if choices is None or name in fields or name in written:
                    continue
                for choice in choices.choices:
                    if choice not in _STOPPED or _even_when(
                            inventory, action, f"the {param.name}'s {name} is {choice}"):
                        continue
                    yield _item(action, "used_in_any_state", f"{param.name}.{name}.{choice}",
                                f'May "{action.name}" be used when the {param.name}\'s {name} is {choice}?',
                                [_answer(f"No, not when it is {choice}.", Edit(
                                    "precondition",
                                    f"This verb works only when the {param.name}'s {name} is not {choice}.")),
                                 _answer("Yes, even then.", Edit(
                                     "precondition",
                                     f"This verb works even when the {param.name}'s {name} is {choice}."))])


def change_targets(inventory, action):
    targets = []
    for write in sorted(action.writes):
        if write.scope == "field":
            role = _role(action, write.kind, inventory)
            target = f"the {role}'s {write.name}" if role else f"each {_word(inventory, write.kind)}'s {write.name}"
        elif write.scope == "global":
            target = f"the {write.name}"
        else:
            continue
        if target not in targets:
            targets.append(target)
    return targets


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _record_items(inventory, action):
    shape = action.shape
    if getattr(shape, "changes_only", None) is not None or action.unfollowed:
        return
    if any(w.how == "append" or w.scope in ("record", "thing") for w in action.writes):
        return
    targets = change_targets(inventory, action)
    if not targets:
        return
    answers = [_answer("No record is needed: these are all it changes.",
                       Edit("changes", f"This verb changes only {_join(targets)}."))]
    amount = next((p for p in action.params if inv.is_numeric(inventory.compiler, p.type)), None)
    owner = next((p for p in action.params if _kind_of(inventory, p.type)), None)
    if amount is not None and owner is not None:
        kind = inventory.compiler.kinds[_kind_of(inventory, owner.type)]
        wanted = f"list of {inv.base_type(amount.type)}"
        existing = next((name for name, type_ in kind.fields.items() if type_ == wanted), None)
        add = Edit("body-end", f"Add the {amount.name} to the {owner.name}'s {existing or 'log'}.")
        edits = [add] if existing else [
            Edit("before", f"{article(kind.word).capitalize()} also has a log ({wanted})."), add]
        answers.append(_answer("Yes, keep what was done.", *edits))
    yield _item(action, "nothing_records_it", "record",
                f'"{action.name}" changes things and keeps no record of it. Must it be recorded?', answers)


def _actor_kinds(inventory):
    found = []
    rules = getattr(inventory.compiler, "authority_rules", {}) or {}
    for values in rules.values():
        for rule in values:
            for kind in (*getattr(rule, "actor_kinds", ()), getattr(rule, "actor_kind", None)):
                record = inventory.compiler.kinds.get(kind)
                if record and record.word not in found:
                    found.append(record.word)
    return sorted(found)


def _who_items(inventory, action):
    if inv.authority(inventory, action) or getattr(action.shape, "needs_actor", False) or not action.writes:
        return
    if any(choice.verb.verb == action.name for choice in _choices(inventory, "anyone")):
        return
    verb = action.name
    kinds = _actor_kinds(inventory)
    if kinds:
        answers = [_answer(f"Only {article(word)} may.", Edit("after", f"Only {article(word)} may {verb}."))
                   for word in kinds]
    else:
        answers = [_answer(
            "Only one kind of actor may. Use whichever role is right; \"supervisor\" is a stand-in.",
            Edit("before", "A supervisor has a badge (text)."),
            Edit("after", f"Only a supervisor may {verb}."))]
    answers.append(_answer("Anyone, on purpose.", Edit("after", f"Anyone may {verb}.")))
    yield _item(action, "anyone_may_do_it", "who", f'Who may {verb}? Nothing limits it.', answers)


def detect(inventory):
    items = []
    for action in _verbs(inventory):
        if not action.writes:
            continue
        for source in (_sign_items, _floor_items, _state_items, _record_items, _who_items):
            items.extend(source(inventory, action))
    return items


def _render_edits(edits, rule_after_kind=False):
    where = {"precondition": "at the start of the verb", "changes": "at the head of the verb",
             "before": "above the verb", "after": "below the verb", "body-end": "at the end of the verb"}
    if rule_after_kind:
        where["after"] = "below the kind's description"
    return [{"where": where[edit.place], "sentence": edit.sentence} for edit in edits]


def _guard(inventory, action, item):
    kind, prop = item["key"].rsplit("|", 1)[1].split(".", 1)
    role = _role(action, kind, inventory)
    amounts = [p.name for p in action.params if inv.is_numeric(inventory.compiler, p.type)]
    lowered = any(w.scope == "field" and w.name == prop and w.how == "decrease" for w in action.direct)
    if not (role and lowered and len(amounts) == 1):
        return None
    return Edit("precondition", f"This verb works only when the {role}'s {prop} is at least the {amounts[0]}.")


def _proof_of(inventory, action, edits, sentence, history=False):
    proved, message = Trial(inventory, action.path, action.line, edits).prove()
    if proved is None:
        return "unestablished", message
    text = sentence.rstrip(".")
    kinds = proved.compiler.kinds.values()
    rule = next((r for k in kinds for r in (k.history_rules if history else k.rules)
                 if r.text.rstrip(".") == text), None)
    if rule is None:
        return "unestablished", None
    status = inv.rule_status(proved, rule)
    if status == "checked while running":
        status = "not proved"
    failure = next((r.message for r in proved.results if r.rule_text == rule.text and r.status != "holds"), None)
    return status, failure


def _settle(inventory, action, item, checker):
    answers = []
    path, line = action.path, action.line
    floor = item["category"] == "may_go_below_zero"
    for answer in item["answers"]:
        edits = answer["edits"]
        result = checker.check(item["key"], path, line, edits)
        entry = {"means": answer["means"], "add": _render_edits(edits, floor), **result}
        if item["category"] == "anyone_may_do_it" and result.get("compiles") is False:
            also = checker.check_acting(item["key"], path, line, edits, _stand_in(inventory, edits))
            if also is not None:
                entry["also_needed"] = also
                entry["compiles_with_those"] = entry["settles_with_those"] = True
        if floor and result.get("settles") and " never " in edits[0].sentence:
            status, failure = _proof_of(inventory, action, edits, edits[0].sentence)
            entry["proof"] = status
            guard = _guard(inventory, action, item) if status != "proved" else None
            if failure and status != "proved":
                entry["note"] = failure
            if guard is not None and _proof_of(inventory, action, [*edits, guard], edits[0].sentence)[0] == "proved":
                entry["to_prove_it_also_add"] = _render_edits([guard])
        answers.append(entry)
    return answers


def _stand_in(inventory, edits):
    word = edits[-1].sentence.split(" may ")[0].split()[-1]
    for thing in inventory.compiler.globals.names.values():
        kind = _kind_of(inventory, thing.type)
        if kind and _word(inventory, kind) == word:
            return None, thing.name
    record = next((k for k in inventory.compiler.kinds.values() if k.word == word), None)
    fields = dict(record.fields) if record else {"badge": "text"}
    given = [f'{name} is "{name} 1"' if inv.base_type(type_) == "text" else
             f"{name} is {inv.zero(inventory.compiler, type_)}"
             for name, type_ in fields.items() if not type_.endswith("?")]
    whose = " whose " + _join(given) if given else ""
    return f"Let standin be a new {word}{whose}.", "standin"


def unestablished(inventory):
    found = []
    for name, kind in sorted(inventory.kinds.items()):
        for rule in [*kind.rules, *kind.history_rules]:
            if rule.line is None or rule.line.library:
                continue
            status = inv.rule_status(inventory, rule)
            if status != "proved":
                found.append({"claim": rule.text, "file": inv.location(inventory.name, rule.line),
                              "line": inv.number_of(rule.line), "status": status,
                              "evidence": "unestablished" if status == "broken" else "checked while running"})
    for result in inventory.results:
        if result.status == "holds" or result.rule_text is not None or result.line is None:
            continue
        found.append({"claim": result.line.text.strip(), "file": inv.location(inventory.name, result.line),
                      "line": inv.number_of(result.line),
                      "status": "broken" if result.status == "fails" else "not proved",
                      "evidence": "unestablished", "detail": result.message})
    return sorted(found, key=lambda entry: (entry["file"], entry["line"], entry["claim"]))


def missing_guarantees(source, *, folder=None, name=None, limit=CHECK_LIMIT):
    inventory = inv.load(source, folder=folder, name=name)
    checker = Checker(inventory, detect, limit)
    actions = {(a.name, a.file, a.line): a for a in _verbs(inventory)}
    items = []
    for item in detect(inventory):
        action = actions[(item["verb"], item["file"], item["line"])]
        item["answers"] = _settle(inventory, action, item, checker)
        item.pop("key")
        items.append(item)
    return {"report": "missing-guarantees", "file": inventory.name, "questions": items,
            "said_but_not_proved": unestablished(inventory),
            "verbs_looked_at": sum(1 for a in _verbs(inventory) if a.writes)}


def changeable_state(inventory):
    state = {}
    for action in inventory.actions:
        for write in action.direct:
            if write.scope in ("field", "global"):
                state.setdefault((write.scope, write.kind, write.name), []).append(action)
    return state


def guards_on(inventory, scope, kind, name):
    guards = []
    if scope != "field":
        return guards
    record = inventory.compiler.kinds.get(kind)
    if record is None:
        return guards
    for rule in inv.rules_of(inventory, kind, name):
        guards.append({"rule": rule.text, "status": inv.rule_status(inventory, rule)})
    type_ = next((r.fields[name] for r in _ancestors(inventory, kind) if name in r.fields), "")
    refinement = getattr(inventory.compiler, "refinements", {}).get(inv.base_type(type_))
    if refinement is not None:
        guards.append({"rule": refinement.rule_text or f"It is always {article(refinement.word)}.",
                       "status": "checked while running"})
    choices = inventory.compiler.choice_sets.get(inv.base_type(type_))
    if choices is not None and getattr(choices, "lifecycle", None) is not None:
        guards.append({"rule": f"The {choices.word} lifecycle limits how it moves.", "status": "checked while running"})
    return guards


def unprotected_state(source, *, folder=None, name=None, limit=CHECK_LIMIT):
    inventory = inv.load(source, folder=folder, name=name)
    compiler = inventory.compiler
    tried = 0
    entries = []
    for (scope, kind, prop), actions in sorted(changeable_state(inventory).items()):
        if guards_on(inventory, scope, kind, prop) or scope == "field" and _may_be(inventory, kind, prop, "below"):
            continue
        record = compiler.kinds.get(kind)
        label = f"{article(record.word)}'s {prop}" if record else f"the {prop}"
        entry = {"state": label, "changed_by": sorted({a.name for a in actions}),
                 "open_to_anyone": sorted({a.name for a in actions if a.sort == "verb"
                                           and not inv.authority(inventory, a)
                                           and not getattr(a.shape, "needs_actor", False)}),
                 "evidence": "checked statically", "add": None}
        type_ = next((r.fields[prop] for r in _ancestors(inventory, kind) if prop in r.fields), None)
        if record and inv.is_numeric(compiler, type_):
            floor = inv.zero(compiler, type_)
            sentence = f"{article(record.word).capitalize()}'s {prop} is never less than {floor}."
            edit = rule_edit(inventory, kind, actions[0], sentence)
            entry["add"] = {"sentence": sentence, **_position(inventory, edit)}
            if tried < limit:
                tried += 1
                status, failure = _proof_of(inventory, actions[0], [edit], sentence)
                entry["add"]["proof"] = status
                if failure and status != "proved":
                    entry["add"]["note"] = failure
        else:
            entry["note"] = ("Rules are about the properties of kinds, so only a verb's promise can speak for this."
                             if scope == "global" else
                             "No rule sentence suggests itself: say what must stay true with a never or always rule.")
        entries.append(entry)
    return {"report": "unprotected-state", "file": inventory.name, "unprotected": entries,
            "changeable": len(changeable_state(inventory))}


def _constants(inventory, prop):
    found = set()

    def visit(node):
        if isinstance(node, SCmp):
            for one, other in ((node.left, node.right), (node.right, node.left)):
                if type(one).__name__ == "SField" and one.prop == prop and isinstance(other, SConst):
                    found.add((other.value, other.type_))

    for action in inventory.actions:
        conditions = [cond for cond, _ in getattr(action.shape, "pre_clauses", ()) or ()]
        inv.walk((action.shape.sym_body, tuple(conditions)), visit)
    return sorted(found, key=str)


def _amount(compiler, value, type_):
    if value.denominator != 1:
        return None
    zero = inv.zero(compiler, type_)
    return zero.replace("0", str(value.numerator), 1)


def _position(inventory, edit):
    file = inventory.name
    if edit.path != str(inventory.compiler.main.path or ""):
        file = next((unit.file for unit in getattr(inventory.compiler, "chapters", {}).values()
                     if str(unit.path) == edit.path), edit.path)
    return {"where": "below the kind's description" if edit.place == "after" else "above the verb",
            "file": file, "line": edit.line}


def candidates(inventory):
    compiler = inventory.compiler
    found = []
    for (scope, kind, prop), actions in sorted(changeable_state(inventory).items()):
        record = compiler.kinds.get(kind)
        if scope != "field" or record is None:
            continue
        type_ = next((r.fields[prop] for r in _ancestors(inventory, kind) if prop in r.fields), None)
        if not inv.is_numeric(compiler, type_):
            continue
        stated = {rule.text.rstrip(".").casefold() for rule in inv.rules_of(inventory, kind, prop)}
        owner = f"{article(record.word).capitalize()}'s {prop}"
        sentences = [] if _may_be(inventory, kind, prop, "below") else [
            f"{owner} is never less than {inv.zero(compiler, type_)}."]
        for value, _ in [] if _may_be(inventory, kind, prop, "above") else _constants(inventory, prop):
            written = _amount(compiler, value, type_) if hasattr(value, "denominator") else None
            if written and value > 0:
                sentences.append(f"{owner} is never more than {written}.")
        sentences += [f"{owner} may provably never decrease.", f"{owner} may provably never increase."]
        for sentence in sentences:
            if sentence.rstrip(".").casefold() not in stated:
                found.append((sentence, kind, actions[0]))
    return found


def suggest_invariants(source, *, folder=None, name=None, limit=CHECK_LIMIT):
    from ._loop_suggestions import suggest_loop_promises
    inventory = inv.load(source, folder=folder, name=name)
    unfinished = any(getattr(a.shape, "unfinished_line", None) is not None for a in inventory.actions)
    holding, rejected, untried = [], [], []
    for number, (sentence, kind, action) in enumerate(candidates(inventory)):
        edit = rule_edit(inventory, kind, action, sentence)
        where = {"sentence": sentence, **_position(inventory, edit)}
        if number >= limit:
            untried.append(where)
            continue
        status, failure = _proof_of(inventory, action, [edit], sentence, history=" may provably never " in sentence)
        if status == "proved" and not unfinished:
            holding.append({**where, "evidence": "proved"})
        else:
            reason = failure or ("Some bodies are unfinished." if unfinished else "The prover could not show it.")
            rejected.append({**where, "evidence": "unestablished", "reason": reason})
    return {"report": "suggest-invariants", "file": inventory.name, "proved": holding, "not_proved": rejected,
            "not_tried": untried, "loops": suggest_loop_promises(source, folder, name, limit=limit)}
