"""Expand named typed relationship aliases."""

import re
from copy import copy

from ._relations import _opposites
from .compiler import Expr, base, pluralize
from .lexer import EnglishError
from .prover import SBool, SIsKind


_RELATION = re.compile(
    r"^(?:A|An) (?P<subject>[a-z][a-z ]*?) (?P<verb>[a-z][a-z ]*?) an? "
    r"(?P<object>[a-z][a-z ]*?) when the (?P=subject) is the (?P=object)'s "
    r"(?P<field>[a-z][a-z ]*?)\.$",
    re.IGNORECASE,
)
_COUNT_PREFIX = re.compile(r"\b(?:the number of(?: all)?|all) (?!all\b)(?P<kind>[a-z][a-z ]*?)\s+", re.IGNORECASE)


def _name(value):
    return " ".join(value.casefold().split())


def _split_fields(text):
    parts = []
    start = depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and (char == "," or text[index:index + 5].casefold() == " and "):
            parts.append(text[start:index].strip())
            start = index + (5 if text[index:index + 5].casefold() == " and " else 1)
    parts.append(text[start:].strip())
    return parts


def _declarations(text):
    fields = {}
    for line in text.splitlines():
        match = re.fullmatch(r"(?:A|An) (?P<kind>[a-z][a-z ]*?) (?:also )?has (?P<fields>.+)\.", line.strip(), re.IGNORECASE)
        if not match:
            continue
        for part in _split_fields(match["fields"]):
            property_match = re.fullmatch(
                r"(?:(?:a|an|some) )?(?:private |confidential )?(?P<field>[a-z][a-z ]*?) "
                r"\((?P<type>[^()]+)\)", part, re.IGNORECASE,
            )
            if property_match:
                field_type = re.sub(r", if any$", "", property_match["type"], flags=re.IGNORECASE)
                fields[_name(match["kind"]), _name(property_match["field"])] = _name(field_type)
    relationships = {}
    for line in text.splitlines():
        match = _RELATION.fullmatch(line.strip())
        if not match:
            continue
        subject, verb, target, field = map(_name, match.group("subject", "verb", "object", "field"))
        field_type = fields.get((target, field))
        if field_type is None:
            raise EnglishError(
                f'The relationship "{verb}" names {target}\'s {field}, but that property is not declared.'
            )
        if field_type != subject:
            raise EnglishError(
                f'The relationship "{verb}" needs {target}\'s {field} to refer to {subject}, '
                f'but it refers to {field_type}.'
            )
        key = target, verb
        prior = relationships.get(key)
        if prior and prior != (field, subject):
            first = f"{prior[0]} ({prior[1]})"
            second = f"{field} ({subject})"
            raise EnglishError(
                f'The relationship phrase "{verb}" for {target} has two readings: {first} and {second}. '
                f'Choose a distinct relationship name.'
            )
        relationships[key] = (field, subject)
    return relationships


def named_inverse_phrases(source, target, links, subject_kind, subject_text):
    target = _name(target)
    fields = {_name(field) for field in links}
    subject_kind = _name(subject_kind)
    phrases = []
    for (related_target, verb), (related_field, related_subject) in _declarations(source).items():
        if related_target == target and related_field in fields and related_subject == subject_kind:
            phrases.append(f"{pluralize(target)} {subject_text} {verb}")
    return tuple(dict.fromkeys(phrases))


def _replace_counts(text, relationships):
    output = []
    cursor = 0
    prefixes = list(_COUNT_PREFIX.finditer(text))
    for position, prefix in enumerate(prefixes):
        if prefix.start() < cursor:
            continue
        output.append(text[cursor:prefix.end()])
        search_end = prefixes[position + 1].start() if position + 1 < len(prefixes) else len(text)
        target_plural = _name(prefix["kind"])
        candidates = []
        for (target, verb), (field, _) in relationships.items():
            if target_plural != _name(pluralize(target)):
                continue
            verb_pattern = re.compile(
                rf"\s+(?P<verb>{re.escape(verb)})(?=\s+(?:is|are|and|or|plus|minus|times|divided|"
                rf"the number of|more than|less than|at least|at most|where|whose|that\s+is|that\s+are)\b|[),.;:?}}]|$)",
                re.IGNORECASE,
            )
            for match in verb_pattern.finditer(text, prefix.end(), search_end):
                subject = text[prefix.end():match.start()].strip()
                if subject:
                    candidates.append((match.end(), len(verb), field, subject))
        if not candidates:
            cursor = prefix.end()
            continue
        nearest_end = min(candidate[0] for candidate in candidates)
        at_end = [candidate for candidate in candidates if candidate[0] == nearest_end]
        longest = max(candidate[1] for candidate in at_end)
        meanings = {(field, subject) for _, size, field, subject in at_end if size == longest}
        if len(meanings) > 1:
            options = sorted(f"whose {field} is {subject}" for field, subject in meanings)
            raise EnglishError(
                f'The relationship phrase after "the number of {prefix["kind"]}" has more than one reading: '
                f'{"; ".join(options)}. Choose one with "whose <property> is".'
            )
        field, subject = next(iter(meanings))
        output.append(f'whose {field} is {subject}')
        if re.match(r"\s+whose\b", text[nearest_end:], re.IGNORECASE):
            output.append(" and")
        cursor = nearest_end
    output.append(text[cursor:])
    return "".join(output)


def _map_english(text, transform):
    output = []
    code_start = 0
    index = 0
    while index < len(text):
        if text[index] != '"':
            index += 1
            continue
        output.append(transform(text[code_start:index]))
        quote_start = index
        index += 1
        literal_start = index
        quoted = []
        while index < len(text):
            if text[index] == "\\":
                index += 2
                continue
            if text[index] == '"':
                quoted.append(text[literal_start:index])
                index += 1
                break
            if text[index] == "{":
                end = text.find("}", index + 1)
                if end != -1:
                    quoted.append(text[literal_start:index])
                    quoted.append("{")
                    quoted.append(transform(text[index + 1:end]))
                    quoted.append("}")
                    index = end + 1
                    literal_start = index
                    continue
            index += 1
        if index > len(text) or (index == len(text) and (not quoted or text[index - 1] != '"')):
            output.append(text[quote_start:])
            return "".join(output)
        output.append('"' + "".join(quoted) + '"')
        code_start = index
    output.append(transform(text[code_start:]))
    return "".join(output)


def _visible_verbs(text):
    verbs = set()
    for line in text.splitlines():
        verb = re.match(r'To (?!work out\b)([a-z][a-z ]*?)(?=\s+(?:a|an|the|with|for|to|from|on|at|by)\b|:)',
                        line.strip(), re.IGNORECASE)
        if verb:
            verbs.add(_name(verb[1]))
    return verbs


def _declared(c):
    return getattr(c.layer and c.layer.relations, "relationships", None) or {}


def _phrase_ahead(s, relationships):
    """The longest declared phrase that stands here, as (its verb, its written words, whether it is negated)."""
    found = None
    for verb in dict.fromkeys(verb for _, verb in relationships):
        words = tuple(verb.split())
        for written, negated in [(words, False), *((other, True) for other in _opposites(words))]:
            if s.at_words(*written) and (found is None or len(written) > len(found[1])):
                found = verb, written, negated
    return found


def condition(c, s, left):
    """"Alice owns Tablet" and "Alice does not own Tablet", once Alice has been read, as a test of Tablet's owner."""
    relationships = _declared(c)
    found = _phrase_ahead(s, relationships) if relationships else None
    if found is None:
        return None
    verb, written, negated = found
    phrase = " ".join(written)
    c.need(s, left)
    for _ in written:
        s.next()
    right = c.expr(s)
    c.need(s, right)
    span = (left.span[0], right.span[1])
    clause = _name(s.line.text[span[0]:span[1]])
    if _is_name(c, clause) or any(clause == name or clause.startswith(name + " ") for name in c.layer.relations.verbs):
        s.fail_span("This condition is also a named thing or value or verb. Use an explicit property comparison.", span,
                    teach="ambiguous_name")
    kinds = {c.kind_word(target): field for (target, name), (field, _) in relationships.items() if name == verb}
    kinds.pop(None, None)
    held = base(right.type)
    fits = [(kind, field) for kind, field in kinds.items() if c.is_subkind(held, kind)]
    checked = not fits
    fits = fits or [(kind, field) for kind, field in kinds.items() if c.is_subkind(kind, held)]
    if not fits:
        wanted = " or ".join(c.describe(kind) for kind in kinds)
        s.fail_span(f'"{phrase}" needs {wanted} after it, and {right.text} is {c.describe(right.type)}.', right.span,
                    teach="relation")
    if len(fits) > 1:
        choices = "; ".join(sorted(f"{c.kinds[kind].word}'s {field}" for kind, field in fits))
        s.fail_span(f'The condition "{s.line.text[span[0]:span[1]]}" has more than one reading: {choices}. '
                    "Compare the property itself.", span, teach="ambiguous_name")
    kind, field = fits[0]
    if checked:
        if right.key is None:
            s.fail_span("Use a stored thing or variable as the relationship target, not a worked-out value.",
                        right.span, teach="relation")
        right = copy(right)
        right.type = kind
    c.rule_member(s, right, field, right.span)
    result = c.compare(s, "=", left, c.stamp(s, c.member_expr(right, field), right.span[0]))
    if checked:
        result = _of_kind(c, right, kind, result)
    _in_full(c, s, phrase)
    return c.negate(result) if negated else result


def _of_kind(c, right, kind, test):
    held, holds = right.fn, test.fn
    result = Expr("truth", lambda env: env.world.is_kind(held(env), kind) and holds(env))
    c.propagate_privacy(result, right, test)
    if right.sym is not None and test.sym is not None:
        result.sym = SBool("and", (SIsKind(right.sym, kind), test.sym))
    return result


def _is_name(c, words):
    name = words.removeprefix("the ")
    return bool(name) and (name in c.names or c.scope.find(name) is not None)


def _in_full(c, s, phrase):
    """Refuse "Alice owns Tablet or Phone", where the second test is a name alone."""
    if not s.at_word("and", "or"):
        return
    at, words = 1, []
    while s.peek(at).kind == "WORD" and not s.peek(at).is_word("and", "or"):
        words.append(s.peek(at).low)
        at += 1
    if _is_name(c, " ".join(words)):
        s.fail("Write each combined relationship condition in full.", s.peek(1),
               hint=f'Say who or what "{phrase}" it, as before the "{s.peek().text}".', teach="comparison")


def named_alike(c, s, left):
    """Refuse a name such as "Alice owns Tablet" standing where the relationship itself could be meant."""
    text = _name(left.text)
    for verb in dict.fromkeys(verb for _, verb in _declared(c)):
        before, _, after = text.partition(f" {verb} ")
        if not after or not _is_name(c, before) or not _is_name(c, after):
            continue
        s.fail_span("This condition is also a named thing or value or verb. Use an explicit property comparison.",
                    left.span, teach="ambiguous_name")


def reader(declarations: str):
    """A function that writes one line's relationship phrases out as properties, or None if no file declares one."""
    relationships = _declarations(declarations)
    if not relationships:
        return None

    def rewrite(line):
        if _RELATION.fullmatch(line.strip()):
            return ""
        for (target, verb), (field, subject_kind) in relationships.items():
            loop = re.fullmatch(
                rf"(?P<indent> *)For each (?P<item>{re.escape(target)}) (?:that )?(?P<subject>.+?) {re.escape(verb)}"
                rf"(?P<filter> +(?:that +(?:is|are)|where|whose) .+)?:",
                line, re.IGNORECASE,
            )
            if loop:
                subject = loop["subject"].strip()
                if subject.casefold() in {"the " + subject_kind, "a " + subject_kind, "an " + subject_kind}:
                    subject = subject[subject.find(" ") + 1:]
                kept = loop["filter"] or ""
                if kept.lstrip().casefold().startswith("whose "):
                    kept = " and" + kept
                line = f'{loop["indent"]}For each {loop["item"]} whose {field} is {subject}{kept}:'
                break

        def replace_code(text):
            text = _replace_counts(text, relationships)
            for (target, verb), (field, _) in relationships.items():
                query = re.compile(
                    rf"\bthere is (?:(?P<negative>no)|(?:a|an)) {re.escape(target)} "
                    rf"(?P<subject>.+?) {re.escape(verb)}(?=\b|[?:.,;]|$)", re.IGNORECASE,
                )
                text = query.sub(
                    lambda match: f"there is {'no' if match['negative'] else 'a'} {target} whose {field} is {match['subject'].strip()}",
                    text,
                )
            return text

        return _map_english(line, replace_code)

    rewrite.relationships = relationships
    rewrite.verbs = _visible_verbs(declarations)
    return rewrite
