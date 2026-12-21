import re


_QUESTION = re.compile(r"^(?P<indent>[ \t]*)Who (?P<phrase>.+)\?\s*$", re.IGNORECASE)
_ANSWER = re.compile(
    r"^(?P<indent>[ \t]+)Answer with (?P<type>.+?)\.\s*$", re.IGNORECASE
)
_PARAMETER = re.compile(
    r"(?P<connector>\b(?:for|at|by|with|from|to|of|on|in)\s+)"
    r"(?P<article>a|an|the) (?P<name>[A-Za-z][A-Za-z0-9 ]*?) "
    r"\((?P<type>[^()]*)\)(?P<suffix>(?: [^()]*)*)$",
    re.IGNORECASE,
)
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")


def _outside_quotes(text, transform):
    parts = []
    quoted = False
    outside_start = 0
    index = 0
    while index < len(text):
        if not quoted and text[index] == '"':
            parts.append(transform(text[outside_start:index]))
            parts.append('"')
            quoted = True
            index += 1
            outside_start = index
            continue
        if quoted and text[index] == "\\":
            index += 2
            continue
        if quoted and text[index] == "{":
            end = text.find("}", index + 1)
            if end != -1:
                parts.append(text[outside_start:index + 1])
                parts.append(transform(text[index + 1:end]))
                parts.append("}")
                index = end + 1
                outside_start = index
                continue
        if quoted and text[index] == '"':
            parts.append(text[outside_start:index + 1])
            quoted = False
            index += 1
            outside_start = index
            continue
        index += 1
    if quoted:
        parts.append(text[outside_start:])
    else:
        parts.append(transform(text[outside_start:]))
    return "".join(parts)


def _result_name(phrase):
    return "question_" + "_".join(_WORD.findall(phrase.casefold()))


def _split_type(answer_type):
    value = answer_type.strip()
    if value.endswith("."):
        value = value[:-1].rstrip()
    optional = re.search(r",\s*if any\s*$", value, re.IGNORECASE)
    if optional:
        value = value[:optional.start()].rstrip() + ", if any"
        core = value[:-len(", if any")].rstrip()
    else:
        core = value
    core = re.sub(r"^(?:a|an)\s+", "", core, flags=re.IGNORECASE)
    if not core or "\n" in core:
        raise ValueError("Answer with needs a result type.")
    suffix = ", if any" if optional else ""
    return core + suffix, core


def _parse_question(phrase):
    match = _WORD.match(phrase)
    if not match:
        raise ValueError("Who needs a question phrase beginning with a verb.")
    verb = match.group()
    tail = phrase[match.end():].strip()
    if not tail:
        raise ValueError("Who needs words after its verb.")
    slot = _PARAMETER.search(tail)
    if slot:
        prefix = tail[:slot.start()].rstrip()
        connector = slot.group("connector")
        suffix = slot.group("suffix") or ""
        binder = f"{slot.group('article')} {slot.group('name')} ({slot.group('type')}){suffix}"
        call_prefix = verb
        call_replacement = f"the {_result_name(call_prefix)} of"
        signature_tail = f"{prefix} {connector}{binder}".strip()
    else:
        call_prefix = f"{verb} {tail}"
        call_replacement = f"the {_result_name(call_prefix)}"
        signature_tail = ""
    return signature_tail, call_prefix, call_replacement


def _replace_call(text, old, new):
    pattern = re.compile(r"\bwhoever\s+" + re.escape(old) + r"(?=\b|\s|[.,;!?])", re.IGNORECASE)
    return pattern.sub(lambda m: new, text)


def lower(source: str, declarations="") -> str:
    """Lower the proposed Who / Answer with form to existing worked-out values."""
    lines = source.splitlines(keepends=True)
    questions = []
    for index, line in enumerate(lines):
        content = line.rstrip("\r\n")
        question = _QUESTION.match(content)
        if not question:
            continue
        next_index = index + 1
        if next_index >= len(lines):
            raise ValueError("Who must be followed by an indented Answer with line.")
        answer = _ANSWER.match(lines[next_index].rstrip("\r\n"))
        if not answer or len(answer.group("indent")) <= len(question.group("indent")):
            raise ValueError("Who must be followed by an indented Answer with line.")
        answer_type, _ = _split_type(answer.group("type"))
        signature_tail, call_old, call_new = _parse_question(question.group("phrase").strip())
        indent = question.group("indent")
        newline = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        workout = f"{indent}To work out the {_result_name(call_old)} ({answer_type})"
        if signature_tail:
            workout += f" of {signature_tail}"
        lines[index] = f"{workout}:{newline}"
        lines[next_index] = ""
        questions.append((call_old, call_new, _result_name(call_old)))

    for index, (old, _, result_name) in enumerate(questions):
        for prior_old, _, prior_name in questions[:index]:
            if old.lower() == prior_old.lower() or result_name == prior_name:
                raise ValueError(f"Ambiguous Who declaration for {old!r}.")

    for line in declarations.splitlines():
        question = _QUESTION.match(line)
        if question:
            _, old, new = _parse_question(question.group("phrase").strip())
            if not any(o.casefold() == old.casefold() for o, _, _ in questions):
                questions.append((old, new, _result_name(old)))

    result = "".join(lines)
    for old, new, name in sorted(questions, key=lambda q: -len(q[0])):
        result = re.sub(r"(?im)^This chapter shares only .+$",
                        lambda m: _replace_call(m[0], old, name), result)
        result = _outside_quotes(result, lambda part, o=old, n=new: _replace_call(part, o, n))
    return result
