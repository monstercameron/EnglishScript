from __future__ import annotations


def authority_rules_for(compiler, verb_name):
    rules = getattr(compiler, "authority_rules", ()) or ()
    if hasattr(rules, "get"):
        direct = rules.get(verb_name)
        if direct is not None:
            return tuple(direct)
        wanted = str(verb_name).lower()
        return tuple(
            rule
            for key, values in rules.items()
            if str(key).lower() == wanted
            for rule in values
        )
    return tuple(
        rule
        for rule in rules
        if str(getattr(rule, "verb_key", getattr(rule, "verb", ""))).lower() == str(verb_name).lower()
    )


def authority_rule_metadata(rule):
    kind = getattr(rule, "kind", "")
    actor_kinds = tuple(getattr(rule, "actor_kinds", ()) or ())
    actor_kind = getattr(rule, "actor_kind", None)
    actor_name = getattr(rule, "actor_name", None)
    conditional = getattr(rule, "cond_fn", None) is not None
    private = bool(getattr(rule, "has_private_dep", False))
    text = getattr(rule, "text", "")
    return {
        "kind": kind,
        "actors": list(actor_kinds or ((actor_kind,) if actor_kind else ())),
        "actor_name": actor_name,
        "conditional": conditional,
        "condition": ("withheld" if private else getattr(rule, "cond_text", "")) if conditional else None,
        "private_condition": private,
        "rule": ("withheld" if private else text),
    }


def actor_may_call(compiler, actor_key, verb_name):
    rules = authority_rules_for(compiler, verb_name)
    if not rules:
        return False
    ancestors = set()
    cur = actor_key
    seen = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        ancestors.add(str(cur).lower())
        kind = getattr(compiler, "kinds", {}).get(cur)
        if kind is None:
            break
        ancestors.add(str(kind.word).lower())
        cur = kind.parent
    only_rules = [rule for rule in rules if getattr(rule, "kind", None) == "only"]
    if only_rules and not any(
        ancestors.intersection(str(name).lower() for name in (getattr(rule, "actor_kinds", ()) or ()))
        for rule in only_rules
    ):
        return False
    allow_rules = [rule for rule in rules if getattr(rule, "kind", None) == "allow"]
    if allow_rules:
        if not any(
            getattr(rule, "actor_kind", None) is not None
            and str(rule.actor_kind).lower() in ancestors
            for rule in allow_rules
        ):
            return False
    elif not only_rules:
        return False
    if any(getattr(rule, "kind", None) == "deny_all" and getattr(rule, "cond_fn", None) is None for rule in rules):
        return False
    return True
