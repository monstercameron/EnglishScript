from __future__ import annotations

from . import _inventory as inv
from ._gaps import changeable_state, guards_on
from .compiler import article


def _status(inventory, line):
    found = [r for r in inventory.results if r.line is line and r.rule_text is None]
    if not found:
        return "unestablished"
    if any(r.status == "fails" for r in found):
        return "broken"
    if all(r.status == "holds" for r in found):
        marks = {inv.qualified(r) for r in found}
        return next((mark for mark in ("checked approximately", "proved under an assumption") if mark in marks),
                    "proved")
    return "unestablished"


def _promises(inventory, action):
    shape = action.shape
    found = []

    def add(line, evidence):
        if line is not None:
            found.append({"sentence": line.text.strip(), "line": line.number, "evidence": evidence})

    for _, line in getattr(shape, "pre_clauses", ()) or ():
        add(line, "checked while running")
    add(getattr(shape, "changes_line", None), "checked statically")
    for _, line in getattr(shape, "post_clauses", ()) or ():
        add(line, _status(inventory, line))
    for _, line in getattr(shape, "fail_clauses", ()) or ():
        add(line, _status(inventory, line))
    for line in (getattr(shape, "never_fails_line", None), getattr(shape, "decreases_line", None)):
        if line is not None:
            add(line, _status(inventory, line))
    for rule in inv.authority(inventory, action):
        line = getattr(rule, "line", None)
        if line is not None:
            add(line, "checked statically")
    return found


def semantic_coverage(source, *, folder=None, name=None):
    inventory = inv.load(source, folder=folder, name=name)
    actions = []
    for action in inventory.actions:
        promises = _promises(inventory, action)
        changes = sorted({
            f"{w.kind + '.' if w.kind else ''}{w.name}".strip(".") + f" ({w.how})" for w in action.writes})
        outcome = any(p["evidence"] == "proved" for p in promises)
        actions.append({"name": action.name, "sort": action.sort, "file": action.file, "line": action.line,
                        "changes": changes, "guarantees": promises, "has_proved_promise": outcome,
                        "not_fully_followed": action.unfollowed})
    state = []
    for (scope, kind, prop), writers in sorted(changeable_state(inventory).items()):
        record = inventory.compiler.kinds.get(kind)
        state.append({"state": f"{article(record.word)}'s {prop}" if record else f"the {prop}",
                      "changed_by": sorted({a.name for a in writers}),
                      "rules": guards_on(inventory, scope, kind, prop)})
    changing = [a for a in actions if a["changes"]]
    totals = {
        "actions": len(actions),
        "actions_that_change_state": len(changing),
        "changing_actions_with_a_proved_promise": sum(a["has_proved_promise"] for a in changing),
        "changing_actions_with_nothing_said": sum(not a["guarantees"] for a in changing),
        "changeable_state": len(state),
        "state_with_a_proved_rule": sum(any(r["status"] == "proved" for r in s["rules"]) for s in state),
        "state_with_only_unproved_rules": sum(
            bool(s["rules"]) and not any(r["status"] == "proved" for r in s["rules"]) for s in state),
        "state_with_no_rule": sum(not s["rules"] for s in state),
    }
    return {"report": "semantic-coverage", "file": inventory.name, "totals": totals, "actions": actions,
            "state": state,
            "note": "This counts what has been said and what was proved of it. It does not measure whether "
                    "the sentences say the right things, and state changed only by top-level sentences or by "
                    "libraries is not listed."}
