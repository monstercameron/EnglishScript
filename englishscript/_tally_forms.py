"""Lower tally wording to ordinary EnglishScript maps."""

import re


_TALLY = re.compile(r"\btally of ([a-z][a-z0-9 -]*?)\b", re.IGNORECASE)
_COUNT = re.compile(
    r"\bthe count of ((?:(?!\bis\b|\bare\b).)+?) in (.+?)(?=\s+(?:is|are|was|were|equals?|is at least|is at most|is more than|is less than|is greater than)\b|[?.!,;:)}\"]|$)",
    re.IGNORECASE,
)
_SET_COUNT = re.compile(r"^(\s*)Set the count of (.+?) in (.+?) to (.+?)\.(\s*)$", re.IGNORECASE)
_ADD_COUNT = re.compile(r"^(\s*)Add (.+?) to the count of (.+?) in (.+?)\.(\s*)$", re.IGNORECASE)
_SUB_COUNT = re.compile(r"^(\s*)Subtract (.+?) from the count of (.+?) in (.+?)\.(\s*)$", re.IGNORECASE)


def _singular(item):
    """Turn ordinary plural enum names into their map-key spelling."""
    words = item.strip().split()
    if not words:
        return item.strip()
    last = words[-1]
    lower = last.lower()
    if lower.endswith("ies") and len(last) > 3:
        words[-1] = last[:-3] + ("y" if last[-3:].islower() else "Y")
    elif lower.endswith("ses") or lower.endswith("xes") or lower.endswith("zes") or lower.endswith("ches") or lower.endswith("shes"):
        words[-1] = last[:-2]
    elif lower.endswith("s") and not lower.endswith("ss"):
        words[-1] = last[:-1]
    return " ".join(words)


def _entry(item, mapping):
    return f"the entry for {_singular(item)} in {mapping.strip()}"


def _mask_literals(source):
    literals = []

    def lower_expression(expression):
        pieces = []
        start = 0
        quoted = False
        escaped = False
        for index, char in enumerate(expression):
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
                    pieces.append(expression[start:index + 1])
                    start = index + 1
            elif char == '"':
                code = expression[start:index]
                pieces.append(_COUNT.sub(
                    lambda count: f"{_entry(count.group(1), count.group(2))} or else 0", code
                ))
                pieces.append(char)
                start = index + 1
                quoted = True
        tail = expression[start:]
        if not quoted:
            tail = _COUNT.sub(
                lambda count: f"{_entry(count.group(1), count.group(2))} or else 0", tail
            )
        pieces.append(tail)
        return "".join(pieces)

    def lower_interpolations(value):
        pieces = []
        start = 0
        index = 0
        while index < len(value):
            if value[index] != "{":
                index += 1
                continue
            end = index + 1
            quoted = False
            escaped = False
            while end < len(value):
                char = value[end]
                if quoted:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        quoted = False
                elif char == '"':
                    quoted = True
                elif char == "}":
                    break
                end += 1
            if end == len(value):
                index += 1
                continue
            expression = value[index + 1:end]
            lowered = lower_expression(expression)
            pieces.extend((value[start:index + 1], lowered, "}"))
            start = end + 1
            index = start
        pieces.append(value[start:])
        return "".join(pieces)

    def mask_string(value):
        value = lower_interpolations(value)
        marker = f"\x00TALLY_LITERAL_{len(literals)}\x00"
        literals.append((marker, value))
        return marker

    pieces = []
    start = 0
    index = 0
    while index < len(source):
        if source[index] != '"':
            index += 1
            continue
        end = index + 1
        escaped = False
        while end < len(source):
            char = source[end]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                break
            end += 1
        if end == len(source):
            break
        pieces.append(source[start:index])
        pieces.append(mask_string(source[index:end + 1]))
        start = end + 1
        index = start
    pieces.append(source[start:])
    return "".join(pieces), literals


def _restore_literals(source, literals):
    for marker, value in literals:
        source = source.replace(marker, value)
    return source


def _fresh_name(source, stem):
    name = stem
    index = 2
    ordinals = (
        "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
        "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth",
        "eighteenth", "nineteenth", "twentieth",
    )
    while re.search(rf"\b{re.escape(name)}\b", source, re.IGNORECASE):
        ordinal = ordinals[index - 2] if index - 2 < len(ordinals) else "next " * (index - len(ordinals) - 1) + "total"
        name = f"{stem} {ordinal}"
        index += 1
    return name


def _checked_assignment(indent, entry, value, source):
    temporary = _fresh_name(source, "pending value")
    return (
        f"{indent}Let the {temporary} be ({value}).\n"
        f'{indent}If the {temporary} is less than 0:\n'
        f'{indent}  Fail because "Tally values must be nonnegative whole numbers.".\n'
        f'{indent}If the {temporary} is not a whole number:\n'
        f'{indent}  Fail because "Tally values must be nonnegative whole numbers.".\n'
        f"{indent}Set {entry} to the {temporary}."
    )


def lower(source: str) -> str:
    """Translate tally declarations and count reads/writes into map forms.

    A tally is a map whose missing keys read as zero. Decrements check that
    the current value can cover the requested amount before writing the new
    value, so each count stays nonnegative.
    """
    source, literals = _mask_literals(source)
    source = _TALLY.sub(lambda m: f"map from {_singular(m.group(1))} to number", source)

    lines = []
    for line in source.splitlines(keepends=True):
        ending = "\n" if line.endswith("\n") else ""
        body = line[:-1] if ending else line

        match = _SET_COUNT.match(body)
        if match:
            indent, item, mapping, value, tail = match.groups()
            entry = _entry(item, mapping)
            context = source + "".join(lines)
            body = _checked_assignment(indent, entry, value.strip(), context) + tail
        else:
            match = _ADD_COUNT.match(body)
            if match:
                indent, amount, item, mapping, tail = match.groups()
                entry = _entry(item, mapping)
                next_count = f"({entry} or else 0) + ({amount.strip()})"
                context = source + "".join(lines)
                body = _checked_assignment(indent, entry, next_count, context) + tail
            else:
                match = _SUB_COUNT.match(body)
                if match:
                    indent, amount, item, mapping, tail = match.groups()
                    entry = _entry(item, mapping)
                    amount = amount.strip()
                    next_count = _fresh_name(source + "".join(lines), "remaining value")
                    body = (
                        f"{indent}If ({entry} or else 0) is less than ({amount}):\n"
                        f'{indent}  Fail because "Tally underflow: cannot subtract {amount} from {item.strip()}.".\n'
                        f"{indent}Let the {next_count} be ({entry} or else 0) - ({amount}).\n"
                        f'{indent}If the {next_count} is less than 0:\n'
                        f'{indent}  Fail because "Tally values must be nonnegative whole numbers.".\n'
                        f'{indent}If the {next_count} is not a whole number:\n'
                        f'{indent}  Fail because "Tally values must be nonnegative whole numbers.".\n'
                        f"{indent}Set {entry} to the {next_count}.{tail}"
                    )

        body = _COUNT.sub(lambda m: f"{_entry(m.group(1), m.group(2))} or else 0", body)
        lines.append(body + ending)
    return _restore_literals("".join(lines), literals)
