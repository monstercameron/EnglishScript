from __future__ import annotations

from dataclasses import replace

from . import _closed_policy


def _marker(tokens, words, start=0):
    lows = [token.low for token in tokens]
    size = len(words)
    return next((index for index in range(start, len(tokens) - size + 1)
                 if lows[index:index + size] == list(words)), None)


def _parts(line):
    tokens = line.tokens[:-1]
    follows = _marker(tokens, ("follows",))
    except_at = _marker(tokens, ("except", "that"), (follows or 0) + 1)
    if follows is None or except_at is None or except_at <= follows + 1:
        return None
    if not tokens[except_at - 1].is_punct(",") or except_at + 2 != len(tokens):
        return None
    return tokens, follows, except_at


def derivation_ahead(s):
    if s.line.terminator != ":" or not s.at_words("policy", "for"):
        return False
    return _parts(s.line) is not None


def _sentence(line, tokens):
    from .compiler import Sentence, Token

    end = tokens[-1].end if tokens else len(line.text.rstrip(":"))
    return Sentence(line, list(tokens) + [Token("END", "", end)])


def _base_name(s, tokens):
    if not tokens or any(token.kind != "WORD" for token in tokens):
        s.fail('After "follows" name one previously declared closed Policy.', tokens[0] if tokens else s.peek(),
               teach="policy")
    return " ".join(token.low for token in tokens)


def _declared_edges(c):
    from .compiler import Sentence

    edges = {}
    for line in getattr(c, "analogy_unit_lines", {}).get(c.unit, ()):
        if not derivation_ahead(Sentence(line)):
            continue
        parsed = _parts(line)
        if parsed is None:
            continue
        tokens, follows, except_at = parsed
        header = _sentence(line, tokens[:follows])
        name, _, _, _, predicate = _closed_policy.policy_header(c, header)
        if not predicate:
            continue
        base = " ".join(token.low for token in tokens[follows + 1:except_at - 1]
                        if token.kind == "WORD")
        if base:
            edges[name] = base
    return edges


def _cycle_relevant(c, target, base):
    current = base
    visited = set()
    edges = _declared_edges(c)
    while current in edges:
        if current == target or current in visited:
            return True
        visited.add(current)
        current = edges[current]
    return current == target


def _replace_default_ahead(line):
    tokens = line.tokens[:-1]
    return line.terminator == ":" and [token.low for token in tokens] == ["replace", "the", "default", "rule", "with"]


def _fail(s, message, token=None):
    s.fail(message, token, teach="policy")


def stmt_policy_derivation(c, s):
    from .compiler import Effects, Sentence, Workout, _Answer

    if "policy" in c.procs:
        s.fail('This could be your verb "policy" or a closed Policy derivation. Rename the verb so the sentence reads one way.',
               s.peek(), teach="ambiguous_name")
    parsed = _parts(s.line)
    if parsed is None:
        return _closed_policy.stmt_policy(c, s)
    tokens, follows, except_at = parsed
    target_header = _sentence(s.line, tokens[:follows])
    target_name, return_type, params, name_tokens, predicate = _closed_policy.policy_header(c, target_header)
    if not predicate or return_type != "yes or no":
        _fail(s, 'Only a yes-or-no policy can follow another policy.', tokens[follows])
    base_name = _base_name(s, tokens[follows + 1:except_at - 1])
    if target_name == base_name or _cycle_relevant(c, target_name, base_name):
        _fail(s, "This closed Policy derivation forms a cycle.", tokens[follows])
    base_workout = c.workouts.get(base_name)
    base_policy = getattr(base_workout, "closed_policy", None) if base_workout is not None else None
    if base_policy is None:
        _fail(s, f'The source "{base_name}" is not an already declared closed Policy. Forward derivations are not allowed.', tokens[follows])
    depth = getattr(base_policy, "analogy_depth", 0) + 1
    if depth > 2:
        _fail(s, "A closed Policy derivation can be at most two levels deep. Derive the variant directly from its original Policy.", tokens[follows])
    target_roles = tuple((param.name, param.type, param.prep, param.by_kind) for param in params)
    source_roles = tuple((param.name, param.type, param.prep, param.by_kind) for param in base_policy.params)
    if target_roles != source_roles:
        _fail(s, "A derived Policy must keep the source Policy's role names, kinds, and linking words so its proof applies to the same inputs.", tokens[follows])
    _closed_policy.validate_policy(base_policy, _closed_policy.Verifier(c))
    c.name_is_new(s, target_name, name_tokens[0])
    c.check_new_name(s, name_tokens, "a name")
    scope = c.role_scope(s, params, name_tokens[0])
    workout = Workout(target_name, base_policy.return_type, list(params), s.line, unit=c.unit)
    workout.effects = Effects(scope)
    for attribute in ("pre_sym", "pre_line", "pre_clauses", "pre_fns", "post_sym", "post_line",
                      "post_clauses", "fail_sym", "fail_line", "fail_clauses", "decreases_sym",
                      "decreases_line", "decreases_role", "never_fails_line"):
        setattr(workout, attribute, getattr(base_workout, attribute, None))
    _closed_policy.inherit_marks(workout, base_workout)
    workout.effects.merge(base_workout.effects, s.line)
    c.workouts[target_name] = workout
    c.declare("value", target_name, s.line,
              (name_tokens[0].col, name_tokens[-1].end - name_tokens[0].col),
              lambda: workout.used, type_=base_policy.return_type,
              roles=[(param.prep, param.name, param.type) for param in params])
    policy = replace(base_policy, name=target_name, params=tuple(params), rules=list(base_policy.rules),
                     line=s.line, effects=workout.effects, unit=c.unit)
    policy.analogy_depth = depth
    saved_scope = c.scope
    c.scope = scope
    replaced_default = False
    changed = False
    try:
        with c.fresh(workout=workout), c.recording(workout.effects):
            for child in s.line.children:
                c.line = child
                if _replace_default_ahead(child):
                    if replaced_default:
                        Sentence(child).fail("Replace the default rule only once.", teach="policy")
                    if len(child.children) != 1:
                        Sentence(child).fail('Replacing the default rule needs exactly one indented "Normally" rule.', teach="policy")
                    replacement = _closed_policy._parse_rule(c, child.children[0], workout)
                    if replacement is None or replacement.tier != _closed_policy.DEFAULT:
                        Sentence(child.children[0]).fail('Replace the default rule with one "Normally" answer.', teach="policy")
                    default_index = next((index for index, rule in enumerate(policy.rules)
                                          if rule.tier == _closed_policy.DEFAULT), None)
                    if default_index is None:
                        Sentence(child).fail("The source Policy has no default rule to replace.", teach="policy")
                    policy.rules[default_index] = replacement
                    replaced_default = True
                    changed = True
                    continue
                rule = _closed_policy._parse_rule(c, child, workout)
                if rule is None:
                    continue
                if rule.tier == _closed_policy.DEFAULT:
                    Sentence(child).fail('Use "Replace the default rule with:" to change the inherited default.', teach="policy")
                policy.rules.append(rule)
                changed = True
    finally:
        c.scope = saved_scope
    if not changed:
        _fail(s, 'Add a rule or write "Replace the default rule with:".', tokens[follows])
    verifier = _closed_policy.Verifier(c)
    _closed_policy.validate_policy(policy, verifier)
    workout.closed_policy = policy
    workout.sym_body = policy.sym_body
    verifier.verify_workout(workout)
    failed_proof = next((result for result in verifier.results if result.status != "holds"), None)
    if failed_proof is not None:
        from .lexer import EnglishError
        raise EnglishError(failed_proof.message, failed_proof.line, hint=failed_proof.hint,
                           teach=failed_proof.teach)

    def step(env):
        raise _Answer(_closed_policy.run_policy(policy, env))

    step.answers = step.leaves = True
    step.sym = policy.sym_body
    workout.body = [step]
    return None
