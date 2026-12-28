import re

from .lexer import EnglishError, read_source


_QUESTION = re.compile(r"^(?P<indent>[ \t]*)Who (?P<phrase>.+)\?\s*$", re.IGNORECASE)
_ANSWER = re.compile(
    r"^(?P<indent>[ \t]+)Answer with (?P<type>.+?)\.\s*$", re.IGNORECASE
)
_PARAMETER = re.compile(
    r"(?P<connector>\b(?:about|against|as|at|by|for|from|into|of|on|onto|over|through|to|toward|towards|under|upon|with)\s+)"
    r"(?P<article>a|an|the) (?P<name>[A-Za-z][A-Za-z0-9 ]*?) "
    r"\((?P<type>[^()]*)\)(?P<suffix>(?: [^()]*)*)$",
    re.IGNORECASE,
)
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_VALUE = re.compile(r"\b(?:a|an|the) [A-Za-z][A-Za-z0-9 ]*? \([^()]*\)", re.IGNORECASE)


def _starts_with_link(tail):
    return _PARAMETER.match(tail) is not None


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
        role_first = re.search(r"(?:^| )(?:a|an) ", prefix, re.IGNORECASE)
        call_prefix = verb if role_first else f"{verb} {prefix}".strip()
        call_replacement = f"the {_result_name(call_prefix)}" + (" of" if role_first else "")
        signature_tail = f"{prefix} {connector}{binder}" if role_first else f"{connector}{binder}"
    elif _VALUE.search(tail):
        raise ValueError('A value given to a "Who" question follows a linking word, such as "for", "with" or "from".')
    else:
        call_prefix = f"{verb} {tail}"
        call_replacement = f"the {_result_name(call_prefix)}"
        signature_tail = ""
    return signature_tail, call_prefix, call_replacement


def _replace_call(text, old, new):
    pattern = re.compile(r"\bwhoever\s+" + re.escape(old) + r"(?=\b|\s|[.,;!?])", re.IGNORECASE)
    return pattern.sub(lambda m: new, text)


def asks(line):
    """Is this line a "Who ...?" question whose answer is described under it?"""
    return (line.question and line.tokens[0].is_word("who") and bool(line.children)
            and line.children[0].text.strip().lower().startswith("answer with "))


def _phrase(line):
    return line.text.strip()[len("who "):].rstrip(".").strip()


class Questions:
    """The questions a file may put with "whoever", its own and those of the files it uses."""

    def __init__(self, own, used=()):
        self.calls = {}
        for line in (line for line in own if asks(line)):
            try:
                _, old, new = _parse_question(_phrase(line))
            except ValueError as error:
                raise EnglishError(str(error), line) from error
            if any(old.casefold() == seen.casefold() or _result_name(old) == _result_name(seen) for seen in self.calls):
                raise EnglishError(f"Ambiguous Who declaration for {old!r}.", line)
            self.calls[old] = new
        for line in (line for line in used if asks(line)):
            _, old, new = _parse_question(_phrase(line))
            if not any(old.casefold() == seen.casefold() for seen in self.calls):
                self.calls[old] = new

    def header(self, line):
        """The "To work out" sentence that a question stands for."""
        answer = _ANSWER.match("  " + line.children[0].text.strip())
        try:
            answer_type, _ = _split_type(answer["type"])
            tail, old, _ = _parse_question(_phrase(line))
        except ValueError as error:
            raise EnglishError(str(error), line) from error
        role = f" {tail}" if _starts_with_link(tail) else f" of {tail}" if tail else ""
        return f"To work out the {_result_name(old)} ({answer_type}){role}:"

    def _longest_first(self):
        return sorted(self.calls.items(), key=lambda call: -len(call[0]))

    def sentence(self, text):
        for old, new in self._longest_first():
            text = _outside_quotes(text, lambda part, old=old, new=new: _replace_call(part, old, new))
        return text

    def shared(self, text):
        """A "This chapter shares only" sentence with its questions named."""
        for old, _ in self._longest_first():
            text = _replace_call(text, old, _result_name(old))
        return text


def shares_named(lines):
    """`lines` with each question a "shares" sentence lists written by the name it is shared under."""
    questions = Questions(lines)
    for line in lines:
        if questions.calls and line.text.strip().startswith("This chapter shares only "):
            named = questions.shared(line.text)
            if named != line.text:
                line.text, line.tokens = named, read_source(named.strip(), unit=line.unit)[0].tokens
    return lines
