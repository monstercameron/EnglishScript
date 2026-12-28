"""Authority rules for structured field writes."""

from dataclasses import dataclass

from .lexer import EnglishError


def _key(text):
    return " ".join(text.lower().split())


def _article(text):
    return ("an " if text[:1].lower() in "aeiou" else "a ") + text


@dataclass
class WriterRule:
    owner: str
    field: str
    verb: str
    unit: object
    kind_identity: int = None


def writer_rule(line):
    """(verb, kind, property) of "Only <verb> may change a <kind>'s <property> after creation.", or None."""
    words = line.tokens[:-1]
    if (line.terminator != "." or line.children or len(words) < 9 or not words[0].is_word("only")
            or not (words[-2].is_word("after") and words[-1].is_word("creation"))):
        return None
    for may in range(2, len(words) - 5):
        if words[may].is_word("may") and words[may + 1].is_word("change") and words[may + 2].is_word("a", "an"):
            break
    else:
        return None
    verb, rest = words[1:may], words[may + 3:-2]
    owner = next((k for k, token in enumerate(rest) if token.kind == "POS"), 0)
    kind, field = rest[:owner], rest[owner + 1:]
    if not kind or not field or any(token.kind != "WORD" for token in [*verb, *kind, *field]):
        return None
    return tuple(" ".join(token.text for token in part) for part in (verb, kind, field))


class WriterGuard:
    def __init__(self):
        self.rules = {}

    def add(self, kind, field, verb, unit):
        kind, field, verb = _key(kind), _key(field), _key(verb)
        key = (unit, kind, field)
        rule = WriterRule(kind, field, verb, unit)
        existing = self.rules.get(key)
        if existing is not None:
            if existing.verb != verb:
                raise EnglishError(
                    f'Conflicting writers for {kind}\'s {field}: '
                    f'"{existing.verb}" and "{verb}".'
                )
            raise EnglishError(f'Duplicate writer rule for {kind}\'s {field}.')
        self.rules[key] = rule

    def _matching(self, kinds, field):
        kinds = (kinds,) if not isinstance(kinds, (tuple, list)) else tuple(kinds)
        field = _key(field)
        matches = []
        rules = tuple(self.rules.values())
        for kind in kinds:
            name = _key(getattr(kind, "word", kind))
            identity = id(kind) if not isinstance(kind, str) else None
            for rule in rules:
                if rule.field != field:
                    continue
                if rule.kind_identity is not None and identity is not None:
                    if rule.kind_identity == identity:
                        matches.append(rule)
                elif identity is not None:
                    kind_unit = getattr(kind, "unit", None)
                    if rule.owner == name and (
                        kind_unit is rule.unit or
                        (kind_unit is not None and kind_unit.shares_name(rule.owner))
                    ):
                        matches.append(rule)
                elif rule.owner == name:
                    matches.append(rule)
        return tuple(matches)

    def check(self, kind, field, unit, verb):
        rules = self._matching(kind, field)
        if not rules:
            return None
        name = _key(getattr(verb, "verb", verb) or "")
        shapes = getattr(verb, "shapes", None)
        ambiguous = shapes is not None and len(shapes) > 1
        if not ambiguous and all(unit is rule.unit and name == rule.verb for rule in rules):
            return None
        return rules[0]

    def authorize(self, kind, field, unit, verb, target, span, fail_span):
        rules = self._matching(kind, field)
        if not rules:
            return
        first_kind = kind[0] if isinstance(kind, (tuple, list)) else kind
        actual_kind = _key(getattr(first_kind, "word", first_kind))
        name = _key(getattr(verb, "verb", verb) or "")
        shapes = getattr(verb, "shapes", None)
        ambiguous = shapes is not None and len(shapes) > 1
        identities = {(rule.verb, id(rule.unit)) for rule in rules}
        if len(identities) > 1:
            declarations = ", ".join(f'{_article(rule.owner)}\'s {rule.field} is limited to "{rule.verb}"'
                                     for rule in rules)
            fail_span(
                f'Conflicting writer rules apply here: {declarations}. A subtype rule cannot replace its inherited rule.',
                span,
                teach="promise_form",
            )
        if name == rules[0].verb and ambiguous:
            fail_span(
                f'The writer "{rules[0].verb}" has multiple forms, so it cannot have sole authority to change {target}.',
                span,
                teach="promise_form",
            )
        if unit is not rules[0].unit or name != rules[0].verb or ambiguous:
            rule = rules[0]
            if actual_kind != rule.owner:
                message = (
                    f'Only "{rule.verb}" may change {_article(rule.owner)}\'s {rule.field}; '
                    f'the target here is {target}.'
                )
            else:
                message = f'Only "{rule.verb}" may change {target}.'
            fail_span(message, span, teach="promise_form")

    def validate(self, kinds, procedures):
        procedures = tuple(procedures)
        raw_kinds = tuple(kind for _, kind in kinds.every()) if hasattr(kinds, "every") else tuple(kinds.values())
        all_kinds = tuple({id(kind): kind for kind in raw_kinds}.values())
        for rule in self.rules.values():
            candidates = [kind for kind in all_kinds if _key(kind.word) == rule.owner and (
                kind.unit is rule.unit or
                (kind.unit is not None and kind.unit.shares_name(rule.owner))
            )]
            if not candidates:
                raise EnglishError(
                    f'Writer rule for "{rule.verb}" names unknown kind "{rule.owner}".'
                )
            if len(candidates) > 1:
                raise EnglishError(
                    f'Writer rule for "{rule.verb}" names "{rule.owner}", which is ambiguous across chapters.'
                )
            kind = candidates[0]
            rule.kind_identity = id(kind)
            lineage = self._kind_lineage(kind, all_kinds)
            if not any(rule.field in getattr(entry, "fields", {}) for entry in lineage):
                raise EnglishError(
                    f'Writer rule for "{rule.verb}" names no stored field "{rule.field}" '
                    f'on {_article(rule.owner)} or its ancestors.'
                )
            matches = [proc for proc in procedures
                       if _key(getattr(proc, "verb", "")) == rule.verb and proc.unit is rule.unit]
            if not matches:
                raise EnglishError(
                    f'Writer rule for "{rule.verb}" names no verb "{rule.verb}" in its chapter.'
                )
            if any(len(getattr(proc, "shapes", ()) or ()) > 1 for proc in matches):
                raise EnglishError(
                    f'The writer "{rule.verb}" has multiple forms, so it cannot have sole authority '
                    f'to change {_article(rule.owner)}\'s {rule.field}.'
                )

        rules = tuple(self.rules.values())
        by_target = {}
        for rule in rules:
            key = (rule.kind_identity, rule.field)
            earlier = by_target.get(key)
            if earlier is not None and (earlier.verb != rule.verb or earlier.unit is not rule.unit):
                raise EnglishError(
                    f'Conflicting writer rules declare authority over {_article(rule.owner)}\'s {rule.field} '
                    f'in more than one chapter.'
                )
            by_target[key] = rule
        kinds_by_identity = {id(kind): kind for kind in all_kinds}
        for child in rules:
            for parent in rules:
                if child.field != parent.field or child.kind_identity == parent.kind_identity:
                    continue
                child_kind = kinds_by_identity.get(child.kind_identity)
                parent_kind = kinds_by_identity.get(parent.kind_identity)
                if child_kind is not None and parent_kind is not None and any(
                    kind is parent_kind for kind in self._kind_lineage(child_kind, all_kinds)
                ):
                    if child.verb != parent.verb or child.unit is not parent.unit:
                        raise EnglishError(
                            f'Conflicting writer rules apply to {_article(parent.owner)}\'s {parent.field} '
                            f'and {_article(child.owner)}\'s {child.field}. '
                            'A subtype rule cannot replace its inherited rule.'
                        )

    @staticmethod
    def _kind_lineage(kind, all_kinds):
        lineage = []
        current = kind
        while current is not None and all(current is not entry for entry in lineage):
            lineage.append(current)
            parent_name = getattr(current, "parent", None)
            if parent_name is None:
                break
            current = next((candidate for candidate in all_kinds
                            if _key(candidate.word) == _key(parent_name) and (
                                candidate.unit is current.unit or
                                (candidate.unit is not None and candidate.unit.shares_name(_key(parent_name)))
                            )), None)
        return lineage
