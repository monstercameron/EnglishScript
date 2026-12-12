"""Expand named typed relationship aliases."""

import re

from .compiler import article, pluralize
from .lexer import EnglishError


_RELATION = re.compile(
    r"^(?:A|An) (?P<subject>[a-z][a-z ]*?) (?P<verb>[a-z][a-z ]*?) an? "
    r"(?P<object>[a-z][a-z ]*?) when the (?P=subject) is the (?P=object)'s "
    r"(?P<field>[a-z][a-z ]*?)\.$",
    re.IGNORECASE,
)
_COUNT_PREFIX = re.compile(r"\bthe number of (?P<kind>[a-z][a-z ]*?)\s+", re.IGNORECASE)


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


def _entity_kinds(text):
    entities = {}
    pattern = re.compile(
        r"^There is (?:a|an) (?:new )?(?P<kind>[a-z][a-z ]*?) called (?P<tail>.+)$",
        re.IGNORECASE,
    )
    for line in text.splitlines():
        match = pattern.match(line.strip())
        if match:
            tail = match["tail"].strip()
            if tail.startswith('"') and '"' in tail[1:]:
                name = tail[1:tail.index('"', 1)]
            else:
                name = re.split(r"\s+whose\b|[,\.]", tail, maxsplit=1, flags=re.IGNORECASE)[0]
            entities[_name(name)] = _name(match["kind"])
    return entities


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
                rf"the number of|more than|less than|at least|at most)\b|[),.;:?}}]|$)",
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


def _visible_names(text):
    names, verbs, workouts = set(), set(), set()
    for line in text.splitlines():
        sentence = line.strip()
        variable = re.match(r'Let (?:the )?([a-z][a-z ]*?)(?: \([^)]*\))?(?: always)? be\b',
                            sentence, re.IGNORECASE)
        verb = re.match(r'To (?!work out\b)([a-z][a-z ]*?)(?=\s+(?:a|an|the|with|for|to|from|on|at|by)\b|:)',
                        sentence, re.IGNORECASE)
        if variable:
            names.add(_name(variable[1]))
        if verb:
            verbs.add(_name(verb[1]))
        workout = re.match(r'To work out the ([a-z][a-z ]*?) \(', sentence, re.IGNORECASE)
        if workout:
            workouts.add(_name(workout[1]))
        if sentence.casefold().startswith('to '):
            for parameter in re.finditer(r'\b(?:a|an) ([a-z][a-z ]*?) \(', sentence, re.IGNORECASE):
                names.add(_name(parameter[1]))
    return names, verbs, workouts


def _direct_conditions(line, relationships, entity_kinds, visible_names, visible_verbs, workouts):
    header = re.fullmatch(r'(?P<indent> *)If (?P<body>.+):', line, re.IGNORECASE)
    if not header or '"' in header['body'] or '(' in header['body'] or ')' in header['body']:
        return line
    pieces = re.split(r'(\s+\b(?:and|or)\b\s+)', header['body'], flags=re.IGNORECASE)
    changed = False
    changed_parts = []
    for index in range(0, len(pieces), 2):
        clause = pieces[index].strip()
        if clause.casefold().startswith(('the number of ', 'there is ')):
            changed_parts.append(False)
            continue
        candidates = []
        for (target, verb), (field, _) in relationships.items():
            if len(list(re.finditer(rf'\s+{re.escape(verb)}\s+', clause, re.IGNORECASE))) > 1:
                raise EnglishError('This relationship condition has more than one possible reading. Use explicit properties.')
            candidate = re.fullmatch(
                rf'(?P<subject>.+?) {re.escape(verb)} (?P<object>.+)', clause, re.IGNORECASE,
            )
            if (candidate and entity_kinds.get(_name(candidate['object']), target) == target):
                candidates.append((candidate, target, verb, field))
        if not candidates:
            changed_parts.append(False)
            continue
        normalized = _name(clause)
        if (normalized in entity_kinds or normalized in visible_names
                or any(normalized == verb or normalized.startswith(verb + ' ') for verb in visible_verbs)):
            raise EnglishError('This condition is also a named thing or value or verb. Use an explicit property comparison.')
        readings = {(target, field, _name(candidate['subject']), _name(candidate['object']))
                    for candidate, target, _, field in candidates}
        if len(readings) > 1:
            choices = '; '.join(f"{target}'s {field}" for target, field, _, _ in sorted(readings))
            candidate, _, verb, _ = candidates[0]
            raise EnglishError(
                f'The condition "{candidate["subject"]} {verb} {candidate["object"]}" has more than one '
                f'reading: {choices}. Choose one with "whose <property> is".'
            )
        candidate, target, _, field = candidates[0]
        target_expr = candidate['object'].strip()
        if not re.fullmatch(r'[a-z][a-z ]*', target_expr, re.IGNORECASE):
            raise EnglishError('Use a named thing or variable as the relationship target.')
        target_name = _name(target_expr)
        if target_name.startswith('the '):
            target_name = target_name[4:]
        if any(target_name == workout or target_name.startswith(workout + ' ') for workout in workouts):
            raise EnglishError('Use a stored thing or variable as the relationship target, not a worked-out value.')
        if target_name not in entity_kinds and target_name not in visible_names and target_name != target:
            raise EnglishError('The relationship target must be a named thing or a declared variable.')
        pieces[index] = (f'({target_expr} is {article(target)} and '
                         f'{target_expr}\'s {field} is {candidate["subject"]})')
        changed = True
        changed_parts.append(True)
    if not changed:
        return line
    if len(pieces) > 1:
        for index, rewritten in zip(range(0, len(pieces), 2), changed_parts):
            if not rewritten and not re.search(r'\b(?:is|are|has|have|does|do|there)\b', pieces[index], re.IGNORECASE):
                raise EnglishError('Write each combined relationship condition in full.')
    return f'{header["indent"]}If {"".join(pieces)}:'


def expand(source: str, declarations: str) -> str:
    relationships = _declarations(declarations)
    if not relationships:
        return source
    entity_kinds = _entity_kinds(declarations + "\n" + source)
    visible_names, visible_verbs, workouts = _visible_names(declarations + "\n" + source)

    output = []
    for line in source.splitlines():
        if _RELATION.fullmatch(line.strip()):
            output.append("")
            continue
        for (target, verb), (field, subject_kind) in relationships.items():
            loop = re.fullmatch(
                rf"(?P<indent> *)For each (?P<item>{re.escape(target)}) (?:that )?(?P<subject>.+?) {re.escape(verb)}:",
                line, re.IGNORECASE,
            )
            if loop:
                subject = loop["subject"].strip()
                if subject.casefold() in {"the " + subject_kind, "a " + subject_kind, "an " + subject_kind}:
                    subject = subject[subject.find(" ") + 1:]
                line = f'{loop["indent"]}For each {loop["item"]} whose {field} is {subject}:'
                break
        line = _direct_conditions(line, relationships, entity_kinds, visible_names, visible_verbs, workouts)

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

        line = _map_english(line, replace_code)
        output.append(line)
    result = "\n".join(output)
    return result + ("\n" if source.endswith(("\n", "\r")) else "")
